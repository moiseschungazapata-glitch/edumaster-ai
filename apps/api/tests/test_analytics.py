import csv
import io
import uuid
import zipfile
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.db import get_db
from app.core.models import AcademicEvent, AuditRecord, Base, Cohort, CohortMember, Course, Enrollment, Institution, Profile
from app.core.security import get_identity
from app.dataset import build_dataset, csv_bytes, write_dataset
from app.dataset_features import build_features, write_features
from app.main import app


def test_dataset_is_deterministic_and_rejects_bad_input(tmp_path):
    course = str(uuid.uuid4())
    actor = str(uuid.uuid4())
    good = {"id": 1, "kind": "enrolled", "actor_id": actor, "course_id": course,
            "occurred_at": "2026-01-01T10:00:00+00:00"}
    second = {**good, "id": 2, "kind": "lesson_completed"}
    rows, quality, _ = build_dataset([second, good])
    assert rows == [{"date": "2026-01-01", "course_id": course, "enrollments": 1,
                     "lesson_completions": 1, "assessment_passes": 0,
                     "assessment_failures": 0, "active_actors": 1}]
    assert actor not in csv_bytes(rows).decode()
    first = write_dataset([second, good], tmp_path / "one", "synthetic-demo")
    repeated = write_dataset([good, second], tmp_path / "two", "synthetic-demo")
    assert first == repeated
    assert (tmp_path / "one" / "daily_course_features.csv").read_bytes() == (tmp_path / "two" / "daily_course_features.csv").read_bytes()
    with pytest.raises(ValueError, match="Quality gate"):
        write_dataset([good, good], tmp_path / "invalid", "synthetic-demo")
    assert not (tmp_path / "invalid").exists()
    invalid, quality, _ = build_dataset([{**good, "occurred_at": "2026-01-01T10:00:00"}])
    assert invalid == [] and quality["rejected"] == 1
    pending_rows, pending_quality, _ = build_dataset([good, {**good, "id": 3, "kind": "assessment_submitted"}])
    assert pending_quality["accepted"] == 2 and pending_quality["rejected"] == 0
    assert pending_rows[0]["assessment_failures"] == 0
    graded_by_teacher = {**good, "id": 4, "kind": "assessment_passed",
                         "actor_id": str(uuid.uuid4()), "subject_id": actor}
    rows, _, _ = build_dataset([good, graded_by_teacher])
    assert rows[0]["assessment_passes"] == 1 and rows[0]["active_actors"] == 1


def test_candidate_features_use_past_only_and_temporal_embargo(tmp_path):
    org, student, course_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    course = SimpleNamespace(id=course_id, institution_id=org, level="beginner")
    dates = [datetime(2025, month, 1, tzinfo=timezone.utc) for month in (1, 4, 7, 10)]
    dates.append(datetime(2026, 1, 1, tzinfo=timezone.utc))
    enrollments = [SimpleNamespace(id=uuid.uuid4(), course_id=course_id,
                                   student_id=student if index == 0 else uuid.uuid4(), created_at=date)
                   for index, date in enumerate(dates)]
    lesson = SimpleNamespace(id=uuid.uuid4(), course_id=course_id)
    activity = SimpleNamespace(id=uuid.uuid4(), course_id=course_id, passing_score=70, due_at=None)
    events = [SimpleNamespace(institution_id=org, actor_id=student, subject_id=student, course_id=course_id,
                              kind="course_completed", occurred_at=dates[0] + timedelta(days=20))]
    # A future lesson completion cannot enter the snapshot on day 14.
    progress = [SimpleNamespace(enrollment_id=enrollments[0].id, lesson_id=lesson.id,
                                created_at=dates[0] + timedelta(days=20))]
    attempts = [SimpleNamespace(id=uuid.uuid4(), enrollment_id=enrollments[0].id, activity_id=activity.id,
                                score=100, created_at=dates[0] + timedelta(days=1),
                                graded_at=dates[0] + timedelta(days=20))]
    kwargs = {"as_of": datetime(2026, 3, 1, tzinfo=timezone.utc),
              "history_start": datetime(2025, 1, 1, tzinfo=timezone.utc), "salt": b"test-private-key-of-at-least-32-bytes"}
    rows, quality = build_features(org, [course], enrollments, [lesson], [activity], progress, attempts, [], events, **kwargs)
    assert quality["split_counts"] == {"train": 3, "validation": 1, "test": 1}
    assert quality["excluded_temporal_embargo"] == 0
    assert rows[0]["completion_ratio"] == 0
    assert rows[0]["assessment_mean"] is None
    assert rows[0]["target_completion_30d"] == 1
    assert str(student) not in str(rows) and str(course_id) not in str(rows)
    metadata = write_features(rows, quality, tmp_path / "candidate", institution_id=org,
                              history_start=kwargs["history_start"], as_of=kwargs["as_of"],
                              approval_reference="DATA-123")
    assert metadata["status"] == "candidate_not_approved"
    assert str(student) not in (tmp_path / "candidate" / "enrollment_features.csv").read_text()


def test_analytics_respects_institution_role_and_export():
    db_engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(db_engine)
    org, other = uuid.uuid4(), uuid.uuid4()
    teacher, student, outsider, analyst = (uuid.uuid4() for _ in range(4))
    course, foreign = uuid.uuid4(), uuid.uuid4()
    with Session(db_engine) as db:
        db.add_all([Institution(id=org, name="A"), Institution(id=other, name="B")])
        db.add_all([
            Profile(id=teacher, email="teacher@example.com", role="teacher", institution_id=org),
            Profile(id=student, email="student@example.com", role="student", institution_id=org),
            Profile(id=outsider, email="other@example.com", role="student", institution_id=other),
            Profile(id=analyst, email="analyst@example.com", role="analyst", institution_id=org),
        ])
        db.add_all([Course(id=course, institution_id=org, teacher_id=teacher, title="Local", description="", published=True),
                    Course(id=foreign, institution_id=other, teacher_id=teacher, title="Foreign", description="", published=True)])
        db.flush()
        group = Cohort(institution_id=org, name="Grupo")
        db.add(group)
        db.flush()
        db.add_all([CohortMember(cohort_id=group.id, student_id=student),
                    Enrollment(course_id=course, student_id=student)])
        group_id = group.id
        timestamp = datetime.now(timezone.utc)
        db.add_all([
            AcademicEvent(institution_id=org, actor_id=student, course_id=course, kind="enrolled", occurred_at=timestamp),
            AcademicEvent(institution_id=org, actor_id=student, course_id=course, kind="lesson_completed", occurred_at=timestamp),
            AcademicEvent(institution_id=org, actor_id=teacher, subject_id=student, course_id=course,
                          kind="assessment_passed", occurred_at=timestamp),
            AcademicEvent(institution_id=other, actor_id=outsider, course_id=foreign, kind="enrolled", occurred_at=timestamp),
        ])
        db.commit()

    current = {"id": student}
    def session_override():
        with Session(db_engine) as db:
            yield db

    app.dependency_overrides[get_db] = session_override
    app.dependency_overrides[get_identity] = lambda: {"sub": str(current["id"]), "role": "authenticated"}
    try:
        with TestClient(app) as client:
            assert client.get("/api/v1/analytics/report?days=8").status_code == 422
            assert client.get(f"/api/v1/analytics/report?course_id={foreign}").status_code == 404
            report = client.get("/api/v1/analytics/report").json()
            assert report["totals"]["enrollments"] == 1
            assert report["totals"]["lesson_completions"] == 1
            assert report["totals"]["assessment_passes"] == 1
            assert report["quality"]["accepted"] == 3
            assert report["rows"][0]["active_actors"] == 1
            assert report["indicators"]["enrolled_students"] == 1
            assert client.get(f"/api/v1/analytics/report?cohort_id={group_id}").json()["indicators"]["enrolled_students"] == 1
            exported = client.get("/api/v1/analytics/export.csv")
            assert exported.status_code == 200
            assert exported.headers["x-dataset-version"] == report["version"]
            exported_rows = list(csv.DictReader(io.StringIO(exported.text)))
            assert exported_rows[0]["course_id"] == str(course)
            assert exported_rows[0]["generated_at"] and exported_rows[0]["period_days"] == "30"
            assert str(student) not in exported.text
            workbook = client.get(f"/api/v1/analytics/export.xlsx?cohort_id={group_id}")
            assert workbook.status_code == 200
            with zipfile.ZipFile(io.BytesIO(workbook.content)) as archive:
                assert b"enrollments" in archive.read("xl/worksheets/sheet1.xml")
            pdf = client.get(f"/api/v1/analytics/export.pdf?cohort_id={group_id}")
            assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF-1.4")
            with Session(db_engine) as db:
                assert {entry.action for entry in db.query(AuditRecord).all()} >= {
                    "analytics_export_csv", "analytics_export_xlsx", "analytics_export_pdf"}
            current["id"] = outsider
            assert client.get(f"/api/v1/analytics/report?cohort_id={group_id}").status_code == 404
            assert client.get(f"/api/v1/analytics/export.pdf?cohort_id={group_id}").status_code == 404
            assert client.get(f"/api/v1/analytics/export.csv?course_id={course}").status_code == 404
            assert client.get("/api/v1/analytics/report").json()["totals"]["enrollments"] == 0
            current["id"] = analyst
            assert client.get("/api/v1/analytics/report").json()["totals"]["enrollments"] == 1
            current["id"] = teacher
            assert client.get("/api/v1/analytics/report").json()["totals"]["enrollments"] == 1
    finally:
        app.dependency_overrides.clear()
        db_engine.dispose()
