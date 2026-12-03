import uuid
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.db import get_db
from app.core.models import Base, Cohort, CohortMember, Institution, Profile, StudySession
from app.core.security import get_identity
from app.main import app


def test_dashboard_uses_saved_events_and_isolates_institutions():
    db_engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(db_engine)
    institution_a, institution_b = uuid.uuid4(), uuid.uuid4()
    teacher, student, outsider = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    with Session(db_engine) as db:
        db.add_all([Institution(id=institution_a, name="A"), Institution(id=institution_b, name="B")])
        db.add_all([Profile(id=teacher, email="teacher@a.test", role="teacher", institution_id=institution_a), Profile(id=student, email="student@a.test", role="student", institution_id=institution_a), Profile(id=outsider, email="student@b.test", role="student", institution_id=institution_b)])
        db.commit()

    current = {"id": teacher}
    def session_override():
        with Session(db_engine) as db:
            yield db

    app.dependency_overrides[get_db] = session_override
    app.dependency_overrides[get_identity] = lambda: {"sub": str(current["id"]), "role": "authenticated"}
    try:
        with TestClient(app) as client:
            assert client.get("/api/v1/dashboard?days=8").status_code == 422
            response = client.post("/api/v1/courses", json={"title": "Estadística"})
            assert response.status_code == 201
            course_id = response.json()["id"]
            lesson_id = client.post(f"/api/v1/courses/{course_id}/lessons", json={"title": "Primera lección", "content": "Materia"}).json()["id"]
            activity_id = client.post(f"/api/v1/courses/{course_id}/activities", json={"title": "Prueba", "question": "Elige B", "options": ["A", "B"], "correct_index": 1}).json()["id"]
            client.post(f"/api/v1/courses/{course_id}/publish")
            current["id"] = student
            client.post(f"/api/v1/courses/{course_id}/enroll")
            study_path = f"/api/v1/courses/{course_id}/lessons/{lesson_id}/study"
            assert client.post(f"{study_path}/start").status_code == 201
            assert client.post(f"{study_path}/start").status_code == 409
            assert client.get(f"/api/v1/courses/{course_id}").json()["lessons"][0]["active_study"] is True
            with Session(db_engine) as db:
                session = db.query(StudySession).one()
                session.started_at = datetime.now(timezone.utc) - timedelta(hours=1)
                db.commit()
            assert client.post(f"{study_path}/stop").json()["duration_seconds"] >= 3600
            assert client.post(f"{study_path}/stop").status_code == 404
            client.post(f"/api/v1/courses/{course_id}/lessons/{lesson_id}/complete")
            client.post(f"/api/v1/courses/{course_id}/activities/{activity_id}/attempts", json={"selected_index": 1})
            own = client.get(f"/api/v1/dashboard?days=7&course_id={course_id}").json()
            assert own["metrics"]["published_courses"] == 1
            assert own["metrics"]["enrollments"] == 1
            assert own["metrics"]["completed_lessons"] == 1
            assert own["metrics"]["passed_assessments"] == 1
            assert own["metrics"]["completion_percent"] == 100
            assert len(own["series"]) == 7
            assert {"enrolled", "lesson_completed", "assessment_passed", "certificate_issued"} <= {e["kind"] for e in own["recent_events"]}
            assert sum(point["lessons"] for point in own["series"]) == 1
            assert own["metrics"]["certificates"] == 1
            assert own["metrics"]["learning_hours"] == 1.0
            assert own["metrics"]["active_students"] == 1
            assert own["course_progress"][0]["completion_percent"] == 100
            assert own["recent_events"][0]["schema_version"] == 1
            assert uuid.UUID(own["recent_events"][0]["correlation_id"])
            assert own["comparisons"]["enrollments"]["previous"] == 0
            assert own["comparisons"]["enrollments"]["change_percent"] is None
            own_notifications = client.get("/api/v1/notifications").json()
            assert own_notifications["unread_count"] >= 2
            first_notification = own_notifications["items"][0]["id"]
            assert client.post(f"/api/v1/notifications/{first_notification}/read").status_code == 200
            assert client.get("/api/v1/notifications").json()["unread_count"] == own_notifications["unread_count"] - 1
            with Session(db_engine) as db:
                cohort = Cohort(institution_id=institution_a, name="Grupo 1")
                db.add(cohort)
                db.flush()
                db.add(CohortMember(cohort_id=cohort.id, student_id=student))
                db.commit()
                cohort_id = cohort.id
            assert client.get(f"/api/v1/dashboard?cohort_id={cohort_id}").json()["metrics"]["enrollments"] == 1
            filtered_events = client.get(f"/api/v1/dashboard/events?cohort_id={cohort_id}&kind=lesson_completed").json()
            assert [item["kind"] for item in filtered_events["items"]] == ["lesson_completed"]
            first_page = client.get("/api/v1/dashboard/events?limit=1").json()
            assert len(first_page["items"]) == 1 and first_page["next_before"]
            second_page = client.get(f"/api/v1/dashboard/events?limit=1&before={first_page['next_before']}").json()
            assert second_page["items"][0]["id"] < first_page["items"][0]["id"]
            current["id"] = outsider
            assert client.post(f"{study_path}/start").status_code == 404
            assert client.get(f"/api/v1/dashboard?course_id={course_id}").status_code == 404
            assert client.get(f"/api/v1/dashboard?cohort_id={cohort_id}").status_code == 404
            assert client.get(f"/api/v1/dashboard/events?course_id={course_id}").status_code == 404
            assert client.post(f"/api/v1/notifications/{first_notification}/read").status_code == 404
            other = client.get("/api/v1/dashboard").json()
            assert other["metrics"]["published_courses"] == 0
            assert other["recent_events"] == []
            current["id"] = teacher
            teacher_view = client.get("/api/v1/dashboard").json()
            assert teacher_view["metrics"]["completion_percent"] == 100
            assert any(e["kind"] == "enrolled" for e in teacher_view["recent_events"])
            teacher_notifications = client.get("/api/v1/notifications").json()
            assert any(item["kind"] == "assessment_passed" for item in teacher_notifications["items"])
            assert client.patch("/api/v1/notifications/settings", json={"muted": True}).json()["muted"]
            assert client.get("/api/v1/notifications/settings").json()["muted"]
            assert client.post("/api/v1/notifications/read-all").status_code == 200
            assert client.get("/api/v1/notifications").json()["unread_count"] == 0
            count_before = len(client.get("/api/v1/notifications").json()["items"])
            current["id"] = student
            assert client.post(f"/api/v1/courses/{course_id}/activities/{activity_id}/attempts", json={"selected_index": 0}).status_code == 409
            current["id"] = teacher
            assert len(client.get("/api/v1/notifications").json()["items"]) == count_before
    finally:
        app.dependency_overrides.clear()
        db_engine.dispose()
