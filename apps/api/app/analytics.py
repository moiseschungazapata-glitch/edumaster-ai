"""Read-only, role-scoped analytics and export from saved academic events."""
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.models import AcademicEvent, Activity, Attempt, Certificate, Cohort, CohortMember, Course, Enrollment, Lesson, LessonProgress, Profile, StudySession
from app.core.security import get_current_profile
from app.dataset import build_dataset, database_stamp, manifest
from app.analytics_exports import report_csv_bytes, xlsx_bytes, pdf_bytes
from app.audit import record as audit_record

router = APIRouter(prefix="/analytics", tags=["analytics"])
READERS = {"superadmin", "admin", "coordinator", "teacher", "student", "analyst", "auditor"}


def report_data(db: Session, profile: Profile, days: int, course_id: uuid.UUID | None,
                cohort_id: uuid.UUID | None = None):
    if profile.role not in READERS or profile.institution_id is None:
        raise HTTPException(403, "No tienes acceso a la analítica de una institución")
    stmt = select(Course).where(Course.institution_id == profile.institution_id)
    if profile.role == "teacher":
        stmt = stmt.where(Course.teacher_id == profile.id)
    elif profile.role == "student":
        stmt = stmt.join(Enrollment, Enrollment.course_id == Course.id).where(Enrollment.student_id == profile.id)
    courses = list(db.scalars(stmt.order_by(Course.title)))
    if course_id and all(c.id != course_id for c in courses):
        raise HTTPException(404, "Curso no encontrado")
    visible = [c for c in courses if not course_id or c.id == course_id]
    members = None
    if cohort_id:
        cohort = db.get(Cohort, cohort_id)
        if not cohort or cohort.institution_id != profile.institution_id:
            raise HTTPException(404, "Cohorte no encontrada")
        members = set(db.scalars(select(CohortMember.student_id).where(CohortMember.cohort_id == cohort_id)))
        if profile.role == "student" and profile.id not in members:
            raise HTTPException(404, "Cohorte no encontrada")
        if profile.role == "teacher" and not db.scalar(select(Enrollment.id).where(
                Enrollment.course_id.in_([c.id for c in visible]), Enrollment.student_id.in_(members)).limit(1)):
            raise HTTPException(404, "Cohorte no encontrada")
    now = datetime.now(timezone.utc)
    stmt = select(AcademicEvent).where(
        AcademicEvent.institution_id == profile.institution_id,
        AcademicEvent.course_id.in_([c.id for c in visible]),
        AcademicEvent.occurred_at >= now - timedelta(days=days),
        AcademicEvent.occurred_at < now,
    )
    if profile.role == "student":
        # A teacher can record the grade; the learner is then the subject.
        stmt = stmt.where(or_(AcademicEvent.actor_id == profile.id,
                              AcademicEvent.subject_id == profile.id))
    elif members is not None:
        # An event whose actor is a teacher may still describe a student's grade.
        stmt = stmt.where(or_(AcademicEvent.actor_id.in_(members), AcademicEvent.subject_id.in_(members)))
    events = db.scalars(stmt.order_by(AcademicEvent.id)).all() if visible else []
    records = [{"id": event.id, "kind": event.kind, "actor_id": event.actor_id,
                "subject_id": event.subject_id,
                "course_id": event.course_id, "occurred_at": database_stamp(event.occurred_at)}
               for event in events]
    rows, quality, latest = build_dataset(records)
    metadata = manifest(rows, quality, latest, "academic_events")
    totals = {name: sum(row[name] for row in rows) for name in
              ("enrollments", "lesson_completions", "assessment_passes", "assessment_failures")}
    course_ids = [c.id for c in visible]
    enroll_stmt = select(Enrollment).where(Enrollment.course_id.in_(course_ids))
    if profile.role == "student":
        enroll_stmt = enroll_stmt.where(Enrollment.student_id == profile.id)
    if members is not None:
        enroll_stmt = enroll_stmt.where(Enrollment.student_id.in_(members))
    enrollments = list(db.scalars(enroll_stmt)) if course_ids else []
    enrollment_ids = [e.id for e in enrollments]
    lessons = list(db.scalars(select(Lesson).where(Lesson.course_id.in_(course_ids)))) if course_ids else []
    activities = list(db.scalars(select(Activity).where(Activity.course_id.in_(course_ids)))) if course_ids else []
    progress = list(db.scalars(select(LessonProgress).where(LessonProgress.enrollment_id.in_(enrollment_ids)))) if enrollment_ids else []
    attempts = list(db.scalars(select(Attempt).where(Attempt.enrollment_id.in_(enrollment_ids)))) if enrollment_ids else []
    sessions = list(db.scalars(select(StudySession).where(StudySession.enrollment_id.in_(enrollment_ids), StudySession.ended_at.is_not(None)))) if enrollment_ids else []
    certificates = list(db.scalars(select(Certificate).where(Certificate.enrollment_id.in_(enrollment_ids), Certificate.status == "issued"))) if enrollment_ids else []
    cutoff = now - timedelta(days=days)
    within = lambda value: value is not None and cutoff <= database_stamp(value) < now
    passing_scores = {activity.id: activity.passing_score for activity in activities}
    required_lessons = {course: set() for course in course_ids}
    required_activities = {course: set() for course in course_ids}
    for lesson in lessons:
        required_lessons[lesson.course_id].add(lesson.id)
    for activity in activities:
        required_activities[activity.course_id].add(activity.id)
    passed = {(attempt.enrollment_id, attempt.activity_id) for attempt in attempts
              if attempt.score >= passing_scores.get(attempt.activity_id, 101)}
    done = {(p.enrollment_id, p.lesson_id) for p in progress}
    completed = sum(bool(required_lessons[e.course_id] or required_activities[e.course_id]) and
                    all((e.id, lesson_id) in done for lesson_id in required_lessons[e.course_id]) and
                    all((e.id, activity_id) in passed for activity_id in required_activities[e.course_id])
                    for e in enrollments)
    enrolled_students = {entry.student_id for entry in enrollments}
    participation = {e.actor_id for e in events if e.actor_id in enrolled_students and e.kind in
                     {"enrolled", "lesson_completed", "study_session_completed", "assessment_submitted", "assessment_passed", "assessment_failed"}}
    indicators = {"enrolled_students": len(enrolled_students),
                  "active_students": len(participation),
                  "study_hours": round(sum(s.duration_seconds or 0 for s in sessions if within(s.ended_at)) / 3600, 1),
                  "attempts": sum(within(a.created_at) for a in attempts),
                  "submitted": sum(within(a.created_at) and a.score == -1 for a in attempts),
                  "completed_enrollments": completed,
                  "completion_percent": round(100 * completed / len(enrollments)) if enrollments else 0,
                  "issued_certificates": sum(within(c.issued_at) for c in certificates)}
    cohort_stmt = select(Cohort).where(Cohort.institution_id == profile.institution_id)
    if profile.role == "student":
        cohort_stmt = cohort_stmt.join(CohortMember, CohortMember.cohort_id == Cohort.id).where(CohortMember.student_id == profile.id)
    if profile.role == "teacher":
        cohort_stmt = cohort_stmt.join(CohortMember, CohortMember.cohort_id == Cohort.id).join(Enrollment, Enrollment.student_id == CohortMember.student_id).where(Enrollment.course_id.in_(course_ids)).distinct()
    return {
        "source": "PostgreSQL academic_events, enrollments, lesson_progress, attempts, study_sessions, certificates", "schema": metadata["schema"],
        "version": metadata["version"], "generated_at": now.isoformat(),
        "as_of": metadata["as_of"], "period_days": days,
        "quality": quality, "totals": totals,
        "courses": [{"id": str(c.id), "title": c.title} for c in courses],
        "cohorts": [{"id": str(c.id), "name": c.name} for c in db.scalars(cohort_stmt.order_by(Cohort.name))],
        "filters": {"days": days, "course_id": str(course_id) if course_id else None,
                    "cohort_id": str(cohort_id) if cohort_id else None},
        "indicators": indicators,
        "rows": rows,
    }


@router.get("/report")
def report(days: int = Query(default=30, ge=1, le=90),
           course_id: uuid.UUID | None = None,
           cohort_id: uuid.UUID | None = None,
           profile: Profile = Depends(get_current_profile),
           db: Session = Depends(get_db)):
    if days not in (7, 30, 90):
        raise HTTPException(422, "Elige 7, 30 o 90 días")
    return report_data(db, profile, days, course_id, cohort_id)


@router.get("/export.csv")
def export_csv(days: int = Query(default=30, ge=1, le=90),
               course_id: uuid.UUID | None = None,
               cohort_id: uuid.UUID | None = None,
               profile: Profile = Depends(get_current_profile),
               db: Session = Depends(get_db)):
    if days not in (7, 30, 90):
        raise HTTPException(422, "Elige 7, 30 o 90 días")
    data = report_data(db, profile, days, course_id, cohort_id)
    if data["quality"]["rejected"] or data["quality"]["duplicate_ids"]:
        raise HTTPException(409, "La exportación se detuvo por errores de calidad en los eventos")
    audit_record(db, profile, "analytics_export_csv", "course" if course_id else "institution", course_id)
    db.commit()
    return Response(content=report_csv_bytes(data), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="edumaster-analytics.csv"',
                             "X-Dataset-Version": data["version"], "Cache-Control": "no-store"})


def export_report(format: str, days: int, course_id: uuid.UUID | None, cohort_id: uuid.UUID | None,
                  profile: Profile, db: Session):
    if days not in (7, 30, 90):
        raise HTTPException(422, "Elige 7, 30 o 90 dias")
    data = report_data(db, profile, days, course_id, cohort_id)
    if data["quality"]["rejected"] or data["quality"]["duplicate_ids"]:
        raise HTTPException(409, "La exportacion se detuvo por errores de calidad en los eventos")
    payload = xlsx_bytes(data) if format == "xlsx" else pdf_bytes(data)
    audit_record(db, profile, f"analytics_export_{format}", "course" if course_id else "institution", course_id)
    db.commit()
    media = ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" if format == "xlsx"
             else "application/pdf")
    return Response(content=payload, media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="edumaster-analytics.{format}"',
                             "X-Dataset-Version": data["version"], "Cache-Control": "no-store"})


@router.get("/export.xlsx")
def export_xlsx(days: int = Query(default=30, ge=1, le=90), course_id: uuid.UUID | None = None,
                cohort_id: uuid.UUID | None = None, profile: Profile = Depends(get_current_profile),
                db: Session = Depends(get_db)):
    return export_report("xlsx", days, course_id, cohort_id, profile, db)


@router.get("/export.pdf")
def export_pdf(days: int = Query(default=30, ge=1, le=90), course_id: uuid.UUID | None = None,
               cohort_id: uuid.UUID | None = None, profile: Profile = Depends(get_current_profile),
               db: Session = Depends(get_db)):
    return export_report("pdf", days, course_id, cohort_id, profile, db)
