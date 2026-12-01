"""Dashboard derived from academic records, with a private resumable SSE stream."""
import asyncio
import json
import os
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.academic import institution
from app.core.db import engine, get_db
from app.core.models import AcademicEvent, Activity, Attempt, Certificate, Cohort, CohortMember, Course, Enrollment, Lesson, LessonProgress, Notification, Profile, StudySession
from app.core.security import get_current_profile

router = APIRouter(tags=["dashboard"])
NAMES = {
    "course_created": "Curso creado", "course_published": "Curso publicado", "enrolled": "Nueva matrícula",
    "lesson_completed": "Lección completada", "assessment_passed": "Evaluación aprobada",
    "assessment_failed": "Evaluación respondida", "path_created": "Ruta creada",
    "assessment_submitted": "Actividad enviada para revisión", "cohort_enrolled": "Cohorte matriculada",
    "certificate_issued": "Certificado emitido", "certificate_revoked": "Certificado anulado",
    "certificate_reissued": "Certificado reemitido", "path_published": "Ruta publicada",
    "course_completed": "Curso completado",
    "study_session_completed": "Sesion de estudio registrada",
    "path_assigned": "Ruta asignada", "path_exception_granted": "Excepcion de ruta autorizada",
}


def visible_courses(db: Session, profile: Profile) -> list[Course]:
    stmt = select(Course).where(Course.institution_id == institution(profile))
    if profile.role == "teacher":
        stmt = stmt.where(Course.teacher_id == profile.id)
    elif profile.role == "student":
        stmt = stmt.where(Course.published.is_(True))
    return list(db.scalars(stmt))


def event_query(profile: Profile, course_ids: list, after: int = 0):
    stmt = select(AcademicEvent).where(AcademicEvent.institution_id == institution(profile), AcademicEvent.id > after)
    if profile.role == "student":
        delivered = select(Notification.event_id).where(Notification.recipient_id == profile.id, Notification.institution_id == profile.institution_id)
        stmt = stmt.where(or_(AcademicEvent.actor_id == profile.id, AcademicEvent.id.in_(delivered)))
    elif profile.role == "teacher":
        stmt = stmt.where(AcademicEvent.course_id.in_(course_ids))
    return stmt


def event_data(event: AcademicEvent) -> dict:
    return {"id": event.id, "kind": event.kind, "title": NAMES.get(event.kind, "Actividad académica"), "course_id": event.course_id, "occurred_at": event.occurred_at.isoformat(), "schema_version": event.schema_version, "correlation_id": str(event.correlation_id)}


@router.get("/dashboard")
def dashboard(days: int = Query(default=30, ge=1, le=90), course_id: uuid.UUID | None = None,
              cohort_id: uuid.UUID | None = None, profile: Profile = Depends(get_current_profile), db: Session = Depends(get_db)):
    if days not in (7, 30, 90):
        raise HTTPException(422, "Elige 7, 30 o 90 días")
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=days)
    previous_cutoff = cutoff - timedelta(days=days)
    cohort_members = None
    if cohort_id:
        cohort = db.get(Cohort, cohort_id)
        if cohort is None or cohort.institution_id != institution(profile):
            raise HTTPException(404, "Cohorte no encontrada")
        cohort_members = set(db.scalars(select(CohortMember.student_id).where(CohortMember.cohort_id == cohort_id)))
        if profile.role == "student" and profile.id not in cohort_members:
            raise HTTPException(404, "Cohorte no encontrada")
        if profile.role == "teacher" and cohort_id not in {row["id"] for row in dashboard_cohorts(profile, db)}:
            raise HTTPException(404, "Cohorte no encontrada")
    courses = visible_courses(db, profile)
    if course_id is not None:
        courses = [course for course in courses if course.id == course_id]
        if not courses:
            raise HTTPException(404, "Curso no encontrado")
    course_ids = [c.id for c in courses]
    # A new institution has no courses yet. Avoid a dozen empty round trips to Postgres.
    if not course_ids:
        return {
            "source": "PostgreSQL: courses, enrollments, lesson_progress, attempts, certificates, study_sessions, academic_events",
            "generated_at": now.isoformat(), "period_days": days,
            "metrics": {"published_courses": 0, "enrollments": 0, "students": 0, "completed_lessons": 0,
                        "passed_assessments": 0, "completion_percent": 0, "completed_enrollments": 0,
                        "certificates": 0, "active_students": 0, "learning_hours": 0},
            "comparisons": {},
            "series": [{"start": (cutoff + timedelta(seconds=days * 86400 * index / 7)).isoformat(),
                        "enrollments": 0, "lessons": 0, "passed_assessments": 0} for index in range(7)],
            "course_progress": [],
            "recent_events": [],
            "cursor": db.scalar(select(AcademicEvent.id).where(AcademicEvent.institution_id == institution(profile)).order_by(AcademicEvent.id.desc()).limit(1)) or 0,
        }
    enrollment_query = select(Enrollment).where(Enrollment.course_id.in_(course_ids), *((Enrollment.student_id == profile.id,) if profile.role == "student" else ()))
    if cohort_members is not None:
        enrollment_query = enrollment_query.where(Enrollment.student_id.in_(cohort_members))
    all_enrollments = list(db.scalars(enrollment_query))
    enrollments = [entry for entry in all_enrollments if entry.created_at.replace(tzinfo=entry.created_at.tzinfo or timezone.utc) >= cutoff]
    enrollment_ids = [e.id for e in all_enrollments]
    lessons = list(db.scalars(select(Lesson).where(Lesson.course_id.in_(course_ids))))
    activities = list(db.scalars(select(Activity).where(Activity.course_id.in_(course_ids))))
    progress = list(db.scalars(select(LessonProgress).where(LessonProgress.enrollment_id.in_(enrollment_ids))))
    attempts = list(db.scalars(select(Attempt).where(Attempt.enrollment_id.in_(enrollment_ids))))
    certificates = list(db.scalars(select(Certificate).where(Certificate.enrollment_id.in_(enrollment_ids), Certificate.status == "issued")))
    sessions = list(db.scalars(select(StudySession).where(StudySession.enrollment_id.in_(enrollment_ids), StudySession.ended_at.is_not(None))))
    passing = {activity.id: activity.passing_score for activity in activities}
    done = {(p.enrollment_id, p.lesson_id) for p in progress}
    passed = {(a.enrollment_id, a.activity_id) for a in attempts if a.score >= passing.get(a.activity_id, 101)}
    total_by_course = {c.id: sum(lesson.course_id == c.id for lesson in lessons) + sum(activity.course_id == c.id for activity in activities) for c in courses}
    completed_ids = {entry.id for entry in enrollments if bool(total_by_course[entry.course_id]) and
                     sum((entry.id, lesson.id) in done for lesson in lessons if lesson.course_id == entry.course_id) +
                     sum((entry.id, activity.id) in passed for activity in activities if activity.course_id == entry.course_id) == total_by_course[entry.course_id]}
    finished = len(completed_ids)
    course_progress = []
    for course in courses:
        scoped = [entry for entry in enrollments if entry.course_id == course.id]
        completed_count = sum(entry.id in completed_ids for entry in scoped)
        course_progress.append({"id": course.id, "title": course.title, "enrollments": len(scoped),
                                "completed": completed_count,
                                "completion_percent": round(100 * completed_count / len(scoped)) if scoped else 0})
    # One query supplies recent events and the seven chart buckets.
    events_query = event_query(profile, course_ids).where(AcademicEvent.occurred_at >= previous_cutoff, AcademicEvent.occurred_at < now, AcademicEvent.course_id.in_(course_ids))
    if cohort_members is not None:
        events_query = events_query.where(or_(AcademicEvent.actor_id.in_(cohort_members), AcademicEvent.subject_id.in_(cohort_members)))
    period_events = list(db.scalars(events_query.order_by(AcademicEvent.id.desc())))
    events = [event for event in period_events if event.occurred_at.replace(tzinfo=event.occurred_at.tzinfo or timezone.utc) >= cutoff]
    earlier_events = [event for event in period_events if event.occurred_at.replace(tzinfo=event.occurred_at.tzinfo or timezone.utc) < cutoff]
    def comparison(current: float | int, previous: float | int) -> dict:
        return {"previous": previous, "change_percent": round(100 * (current - previous) / previous) if previous else None}
    previous_enrollments = [entry for entry in all_enrollments if previous_cutoff <= entry.created_at.replace(tzinfo=entry.created_at.tzinfo or timezone.utc) < cutoff]
    current_certificates = sum(cutoff <= certificate.issued_at.replace(tzinfo=certificate.issued_at.tzinfo or timezone.utc) < now for certificate in certificates)
    previous_certificates = sum(previous_cutoff <= certificate.issued_at.replace(tzinfo=certificate.issued_at.tzinfo or timezone.utc) < cutoff for certificate in certificates)
    def in_window(value: datetime, start: datetime, end: datetime) -> bool:
        return start <= value.replace(tzinfo=value.tzinfo or timezone.utc) < end
    current_lessons = sum(in_window(item.created_at, cutoff, now) for item in progress)
    previous_lessons = sum(in_window(item.created_at, previous_cutoff, cutoff) for item in progress)
    current_passes = sum(item.score >= passing.get(item.activity_id, 101) and in_window(item.graded_at or item.created_at, cutoff, now) for item in attempts)
    previous_passes = sum(item.score >= passing.get(item.activity_id, 101) and in_window(item.graded_at or item.created_at, previous_cutoff, cutoff) for item in attempts)
    current_hours = round(sum(item.duration_seconds or 0 for item in sessions if item.ended_at and in_window(item.ended_at, cutoff, now)) / 3600, 1)
    previous_hours = round(sum(item.duration_seconds or 0 for item in sessions if item.ended_at and in_window(item.ended_at, previous_cutoff, cutoff)) / 3600, 1)
    enrolled_students = {entry.student_id for entry in all_enrollments}
    activity_kinds = {"enrolled", "lesson_completed", "study_session_completed", "assessment_submitted", "assessment_passed", "assessment_failed"}
    current_students = {event.actor_id for event in events if event.kind in activity_kinds and event.actor_id in enrolled_students}
    previous_students = {event.actor_id for event in earlier_events if event.kind in activity_kinds and event.actor_id in enrolled_students}
    buckets = []
    for index in range(7):
        start = cutoff + timedelta(seconds=days * 86400 * index / 7)
        end = cutoff + timedelta(seconds=days * 86400 * (index + 1) / 7)
        bucket_events = [event for event in events if start <= event.occurred_at.replace(tzinfo=event.occurred_at.tzinfo or timezone.utc) < end]
        buckets.append({"start": start.isoformat(), "enrollments": sum(e.kind == "enrolled" for e in bucket_events), "lessons": sum(e.kind == "lesson_completed" for e in bucket_events), "passed_assessments": sum(e.kind == "assessment_passed" for e in bucket_events)})
    return {
        "source": "PostgreSQL: courses, enrollments, lesson_progress, attempts, certificates, study_sessions, academic_events",
        "generated_at": now.isoformat(), "period_days": days,
        "metrics": {
            "published_courses": sum(c.published for c in courses),
            "enrollments": len(enrollments),
            "students": len({e.student_id for e in enrollments}),
            "completed_lessons": current_lessons,
            "passed_assessments": current_passes,
            "completion_percent": round(100 * finished / len(enrollments)) if enrollments else 0,
            "completed_enrollments": finished,
            "certificates": current_certificates,
            "active_students": len(current_students),
            "learning_hours": current_hours,
        },
        "comparisons": {
            "enrollments": comparison(len(enrollments), len(previous_enrollments)),
            "students": comparison(len({e.student_id for e in enrollments}), len({e.student_id for e in previous_enrollments})),
            "completed_lessons": comparison(current_lessons, previous_lessons),
            "passed_assessments": comparison(current_passes, previous_passes),
            "certificates": comparison(current_certificates, previous_certificates),
            "active_students": comparison(len(current_students), len(previous_students)),
            "learning_hours": comparison(current_hours, previous_hours),
        },
        "series": buckets, "course_progress": course_progress,
        "recent_events": [event_data(e) for e in events[:15]],
        "cursor": db.scalar(select(AcademicEvent.id).where(AcademicEvent.institution_id == institution(profile)).order_by(AcademicEvent.id.desc()).limit(1)) or 0,
    }


@router.get("/dashboard/cohorts")
def dashboard_cohorts(profile: Profile = Depends(get_current_profile), db: Session = Depends(get_db)):
    stmt = select(Cohort).where(Cohort.institution_id == institution(profile))
    if profile.role == "student":
        stmt = stmt.join(CohortMember, CohortMember.cohort_id == Cohort.id).where(CohortMember.student_id == profile.id)
    elif profile.role == "teacher":
        stmt = stmt.join(CohortMember, CohortMember.cohort_id == Cohort.id).join(Enrollment, Enrollment.student_id == CohortMember.student_id).join(Course, Course.id == Enrollment.course_id).where(Course.teacher_id == profile.id).distinct()
    return [{"id": cohort.id, "name": cohort.name} for cohort in db.scalars(stmt.order_by(Cohort.name))]


@router.get("/dashboard/events")
def dashboard_events(days: int = Query(default=30, ge=1, le=90), course_id: uuid.UUID | None = None,
                     cohort_id: uuid.UUID | None = None, kind: str | None = Query(default=None, max_length=40),
                     before: int | None = Query(default=None, ge=1), limit: int = Query(default=30, ge=1, le=100),
                     profile: Profile = Depends(get_current_profile), db: Session = Depends(get_db)):
    if days not in (7, 30, 90):
        raise HTTPException(422, "Elige 7, 30 o 90 dias")
    courses = visible_courses(db, profile)
    if course_id:
        courses = [course for course in courses if course.id == course_id]
        if not courses:
            raise HTTPException(404, "Curso no encontrado")
    stmt = event_query(profile, [course.id for course in courses]).where(
        AcademicEvent.course_id.in_([course.id for course in courses]),
        AcademicEvent.occurred_at >= datetime.now(timezone.utc) - timedelta(days=days))
    if cohort_id:
        if cohort_id not in {row["id"] for row in dashboard_cohorts(profile, db)}:
            raise HTTPException(404, "Cohorte no encontrada")
        members = select(CohortMember.student_id).where(CohortMember.cohort_id == cohort_id)
        recipient_events = select(Notification.event_id).where(Notification.institution_id == institution(profile), Notification.recipient_id.in_(members))
        stmt = stmt.where(or_(AcademicEvent.subject_id.in_(members), AcademicEvent.actor_id.in_(members), AcademicEvent.id.in_(recipient_events)))
    if kind:
        stmt = stmt.where(AcademicEvent.kind == kind)
    if before:
        stmt = stmt.where(AcademicEvent.id < before)
    rows = list(db.scalars(stmt.order_by(AcademicEvent.id.desc()).limit(limit + 1)))
    return {"items": [event_data(event) for event in rows[:limit]],
            "next_before": rows[limit - 1].id if len(rows) > limit else None}


@router.get("/dashboard/stream")
async def dashboard_stream(after: int = Query(default=0, ge=0), profile: Profile = Depends(get_current_profile)):
    org_id = institution(profile)
    role, user_id = profile.role, profile.id

    async def stream():
        cursor = after
        # Keep streams shorter than the Vercel function's 60-second limit.
        # The browser reconnects with its last cursor; other hosts can stream
        # for five minutes as before.
        for tick in range(45 if os.getenv("VERCEL") else 300):
            try:
                with Session(engine()) as db:
                    stmt = select(AcademicEvent).where(AcademicEvent.institution_id == org_id, AcademicEvent.id > cursor)
                    if role == "student":
                        delivered = select(Notification.event_id).where(Notification.recipient_id == user_id, Notification.institution_id == org_id)
                        stmt = stmt.where(or_(AcademicEvent.actor_id == user_id, AcademicEvent.id.in_(delivered)))
                    elif role == "teacher":
                        delivered = select(Notification.event_id).where(Notification.recipient_id == user_id, Notification.institution_id == org_id)
                        own_courses = select(Course.id).where(Course.institution_id == org_id, Course.teacher_id == user_id)
                        stmt = stmt.where(or_(AcademicEvent.course_id.in_(own_courses), AcademicEvent.id.in_(delivered)))
                    events = list(db.scalars(stmt.order_by(AcademicEvent.id).limit(100)))
                for event in events:
                    cursor = event.id
                    payload = {"event_id": cursor, "event_type": event.kind, "occurred_at": event.occurred_at.isoformat(),
                               "organization_id": str(event.institution_id), "actor_id": str(event.actor_id),
                               "subject_id": str(event.subject_id) if event.subject_id else None,
                               "aggregate_id": str(event.course_id) if event.course_id else None,
                               "schema_version": event.schema_version, "correlation_id": str(event.correlation_id), "payload": {}}
                    yield f"id: {cursor}\nevent: update\ndata: {json.dumps(payload)}\n\n"
                if tick % 15 == 0:
                    yield ": heartbeat\n\n"
            except asyncio.CancelledError:
                raise
            await asyncio.sleep(1)

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
