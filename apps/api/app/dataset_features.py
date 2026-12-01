"""Candidate learning features from authorized academic records, never raw identities.

Snapshots use only observations available at the cut-off. Completion labels are
created only after a full 30-day outcome window and an explicit history boundary.
"""
import argparse
import csv
import hashlib
import hmac
import io
import json
import os
import uuid
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import engine
from app.core.models import AcademicEvent, Activity, Attempt, Course, Enrollment, Lesson, LessonProgress, StudySession
from app.dataset import database_stamp

PIPELINE_VERSION = "enrollment-features-v1"
FIELDS = ["student_key", "course_key", "snapshot_at", "split", "active_days_14d", "sessions_14d",
          "completion_ratio", "assessment_mean", "assessment_trend", "late_submissions_30d",
          "content_engagement", "days_since_last_activity", "course_level", "target_completion_30d"]
ACTION_KINDS = {"lesson_completed", "study_session_completed", "assessment_submitted", "assessment_passed", "assessment_failed"}
STRUCTURE_KINDS = {"course_updated", "lesson_created", "lesson_updated", "lesson_restored", "unit_created",
                   "activity_created", "assessment_copied", "course_unpublished", "course_published"}


def stamp(value):
    return database_stamp(value).astimezone(timezone.utc)


def pseudonym(salt: bytes, institution_id, value) -> str:
    return hmac.new(salt, f"{institution_id}:{value}".encode(), hashlib.sha256).hexdigest()[:32]


def build_features(institution_id, courses, enrollments, lessons, activities, progress, attempts,
                   sessions, events, *, as_of: datetime, history_start: datetime, salt: bytes):
    if len(salt) < 32 or not salt.strip() or history_start.tzinfo is None or as_of.tzinfo is None or history_start >= as_of:
        raise ValueError("A private salt of at least 32 bytes and timezone-aware boundaries are required")
    by_course = {c.id: c for c in courses if c.institution_id == institution_id}
    lesson_ids = defaultdict(set)
    activity_ids = defaultdict(set)
    for lesson in lessons:
        if lesson.course_id in by_course:
            lesson_ids[lesson.course_id].add(lesson.id)
    for activity in activities:
        if activity.course_id in by_course:
            activity_ids[activity.course_id].add(activity.id)
    activity_by_id = {a.id: a for a in activities}
    progress_by_enrollment = defaultdict(list)
    attempts_by_enrollment = defaultdict(list)
    sessions_by_enrollment = defaultdict(list)
    events_by_student_course = defaultdict(list)
    structure_changes = defaultdict(list)
    for item in progress:
        progress_by_enrollment[item.enrollment_id].append(item)
    for item in attempts:
        attempts_by_enrollment[item.enrollment_id].append(item)
    for item in sessions:
        sessions_by_enrollment[item.enrollment_id].append(item)
    for event in events:
        if event.institution_id == institution_id:
            events_by_student_course[(event.subject_id or event.actor_id, event.course_id)].append(event)
            if event.kind in STRUCTURE_KINDS:
                structure_changes[event.course_id].append(stamp(event.occurred_at))

    in_scope = [e for e in enrollments if e.course_id in by_course]
    complete = [e for e in in_scope if e.id and e.student_id and e.created_at and
                e.created_at.tzinfo is not None]
    critical_completeness = len(complete) / len(in_scope) if in_scope else 1.0
    if critical_completeness < 0.98:
        raise ValueError("Critical fields below 98% completeness")
    if len({e.id for e in complete}) != len(complete):
        raise ValueError("Duplicate enrollment id")
    candidates = sorted((e for e in complete if
                         stamp(e.created_at) >= history_start and
                         stamp(e.created_at) + timedelta(days=44) <= as_of),
                        key=lambda e: (stamp(e.created_at), str(e.id)))
    # Distinct chronological cohorts are necessary for honest train/validation/test.
    dates = sorted({stamp(e.created_at).date() for e in candidates})
    if len(dates) < 3:
        raise ValueError("At least three distinct enrollment dates with complete outcome windows are required")
    first = dates[max(1, len(dates) * 6 // 10)]
    second = dates[max(2, len(dates) * 8 // 10)]
    if first >= second:
        raise ValueError("Temporal split cannot be formed from available dates")
    rows = []
    excluded_precompleted = 0
    excluded_embargo = 0
    excluded_course_changed = 0
    seen_enrollments = set()
    for enrollment in candidates:
        if enrollment.id in seen_enrollments:
            raise ValueError("Duplicate enrollment id")
        seen_enrollments.add(enrollment.id)
        snapshot = stamp(enrollment.created_at) + timedelta(days=14)
        outcome_end = snapshot + timedelta(days=30)
        window_start = snapshot - timedelta(days=14)
        outcomes = [ev for ev in events_by_student_course[(enrollment.student_id, enrollment.course_id)]
                    if ev.kind == "course_completed"]
        if any(stamp(ev.occurred_at) <= snapshot for ev in outcomes):
            excluded_precompleted += 1
            continue
        # The schema does not preserve historical course-level/required-item snapshots.
        # A later structural edit could leak today's curriculum into past features.
        if any(snapshot < changed <= as_of for changed in structure_changes[enrollment.course_id]):
            excluded_course_changed += 1
            continue
        day = stamp(enrollment.created_at).date()
        first_boundary = datetime.combine(first, datetime.min.time(), tzinfo=timezone.utc)
        second_boundary = datetime.combine(second, datetime.min.time(), tzinfo=timezone.utc)
        if day < first and outcome_end <= first_boundary:
            split = "train"
        elif day >= first and day < second and outcome_end <= second_boundary:
            split = "validation"
        elif day >= second:
            split = "test"
        else:
            excluded_embargo += 1
            continue
        relevant_progress = [p for p in progress_by_enrollment[enrollment.id]
                             if p.lesson_id in lesson_ids[enrollment.course_id] and stamp(p.created_at) <= snapshot]
        relevant_attempts = [a for a in attempts_by_enrollment[enrollment.id]
                             if a.activity_id in activity_ids[enrollment.course_id] and stamp(a.created_at) <= snapshot]
        scored_before_snapshot = [a for a in relevant_attempts if
                                  a.graded_at is None or stamp(a.graded_at) <= snapshot]
        if any(a.score < -1 or a.score > 100 for a in attempts_by_enrollment[enrollment.id]):
            raise ValueError("Assessment score outside allowed range")
        if any(s.duration_seconds is not None and not 0 <= s.duration_seconds <= 14400
               for s in sessions_by_enrollment[enrollment.id]):
            raise ValueError("Study duration outside allowed range")
        relevant_sessions = [s for s in sessions_by_enrollment[enrollment.id] if
                             s.ended_at and window_start <= stamp(s.ended_at) <= snapshot and
                             s.duration_seconds is not None and 0 <= s.duration_seconds <= 14400]
        relevant_events = [ev for ev in events_by_student_course[(enrollment.student_id, enrollment.course_id)]
                           if ev.actor_id == enrollment.student_id and ev.kind in ACTION_KINDS and
                           window_start <= stamp(ev.occurred_at) <= snapshot]
        scored_attempts = sorted((a for a in scored_before_snapshot if 0 <= a.score <= 100),
                                 key=lambda a: (stamp(a.created_at), str(a.id)))
        scores = [a.score / 100 for a in scored_attempts]
        valid_passes = {a.activity_id for a in scored_before_snapshot if 0 <= a.score <= 100 and
                        a.score >= activity_by_id[a.activity_id].passing_score}
        required = len(lesson_ids[enrollment.course_id]) + len(activity_ids[enrollment.course_id])
        observed = len({p.lesson_id for p in relevant_progress}) + len(valid_passes)
        late = sum(bool(activity_by_id[a.activity_id].due_at) and
                   stamp(a.created_at) > stamp(activity_by_id[a.activity_id].due_at)
                   for a in relevant_attempts)
        last = max((stamp(ev.occurred_at) for ev in relevant_events), default=None)
        rows.append({"student_key": pseudonym(salt, institution_id, enrollment.student_id),
                     "course_key": pseudonym(salt, institution_id, enrollment.course_id),
                     "snapshot_at": snapshot.isoformat(),
                     "split": split,
                     "active_days_14d": len({stamp(ev.occurred_at).date() for ev in relevant_events}),
                     "sessions_14d": len(relevant_sessions),
                     "completion_ratio": round(observed / required, 4) if required else None,
                     "assessment_mean": round(sum(scores) / len(scores), 4) if scores else None,
                     "assessment_trend": round(scores[-1] - scores[0], 4) if len(scores) >= 2 else None,
                     "late_submissions_30d": late,
                     "content_engagement": len(relevant_progress) + len(relevant_sessions),
                     "days_since_last_activity": (snapshot.date() - last.date()).days if last else None,
                     "course_level": by_course[enrollment.course_id].level,
                     "target_completion_30d": int(any(snapshot < stamp(ev.occurred_at) <= snapshot + timedelta(days=30)
                                                         for ev in outcomes))})
    rows.sort(key=lambda row: (row["snapshot_at"], row["student_key"], row["course_key"]))
    return rows, {"eligible": len(candidates), "excluded_precompleted": excluded_precompleted,
                  "excluded_course_changed": excluded_course_changed,
                  "excluded_temporal_embargo": excluded_embargo,
                  "critical_completeness": round(critical_completeness, 4),
                  "duplicate_enrollment_ids": 0,
                  "feature_rows": len(rows), "split_counts": {split: sum(r["split"] == split for r in rows)
                                                         for split in ("train", "validation", "test")},
                  "label_counts": {str(label): sum(r["target_completion_30d"] == label for r in rows)
                                   for label in (0, 1)},
                  "missing_optional": {field: sum(row[field] is None for row in rows)
                                       for field in ("completion_ratio", "assessment_mean", "assessment_trend", "days_since_last_activity")}}


def write_features(rows, quality, out: Path, *, institution_id, history_start, as_of, approval_reference):
    if not rows or not all(quality["split_counts"].values()):
        raise ValueError("No usable train, validation and test cohorts; candidate not written")
    if quality["critical_completeness"] < 0.98 or quality["duplicate_enrollment_ids"]:
        raise ValueError("Critical quality gate failed")
    if any(row["completion_ratio"] is not None and not 0 <= row["completion_ratio"] <= 1 for row in rows):
        raise ValueError("Completion ratio outside [0, 1]")
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=FIELDS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    payload = output.getvalue().encode("utf-8")
    version = hashlib.sha256(payload).hexdigest()
    manifest = {"schema": PIPELINE_VERSION, "status": "candidate_not_approved", "source": "institution-database",
                "institution_id": str(institution_id), "version": version, "checksum_sha256": version,
                "history_start": history_start.isoformat(), "as_of": as_of.isoformat(),
                "approval_reference": approval_reference, "quality": quality, "columns": FIELDS,
                "limitations": ["Completion is observable only since history_start; verify event coverage before training.",
                                "No mastery or dropout target without approved operational definitions.",
                                "Missing assessments remain null, not zero; no training imputation has been applied."]}
    out.mkdir(parents=True, exist_ok=True)
    (out / "enrollment_features.csv").write_bytes(payload)
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def main():
    parser = argparse.ArgumentParser(description="Build a private, unapproved candidate dataset from one institution")
    parser.add_argument("--institution", type=uuid.UUID, required=True)
    parser.add_argument("--history-start", type=datetime.fromisoformat, required=True,
                        help="UTC date when complete academic event capture was verified")
    parser.add_argument("--approval-reference", required=True, help="Data owner's access approval reference")
    parser.add_argument("--salt-env", default="DATASET_PSEUDONYM_KEY", help="Name of private environment variable")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    salt = os.environ.get(args.salt_env, "").encode()
    now = datetime.now(timezone.utc)
    with Session(engine()) as db:
        courses = list(db.scalars(select(Course).where(Course.institution_id == args.institution)))
        ids = [c.id for c in courses]
        enrollments = list(db.scalars(select(Enrollment).where(Enrollment.course_id.in_(ids))))
        enrollment_ids = [e.id for e in enrollments]
        rows, quality = build_features(args.institution, courses, enrollments,
            list(db.scalars(select(Lesson).where(Lesson.course_id.in_(ids)))),
            list(db.scalars(select(Activity).where(Activity.course_id.in_(ids)))),
            list(db.scalars(select(LessonProgress).where(LessonProgress.enrollment_id.in_(enrollment_ids)))),
            list(db.scalars(select(Attempt).where(Attempt.enrollment_id.in_(enrollment_ids)))),
            list(db.scalars(select(StudySession).where(StudySession.enrollment_id.in_(enrollment_ids)))),
            list(db.scalars(select(AcademicEvent).where(AcademicEvent.institution_id == args.institution))),
            as_of=now, history_start=args.history_start, salt=salt)
    result = write_features(rows, quality, args.out, institution_id=args.institution,
                            history_start=args.history_start, as_of=now, approval_reference=args.approval_reference)
    print(json.dumps({"version": result["version"], "status": result["status"], "quality": quality}))


if __name__ == "__main__":
    main()
