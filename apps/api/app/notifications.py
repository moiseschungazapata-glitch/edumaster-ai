"""Persistent, recipient-scoped academic notifications."""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.academic import institution
from app.core.db import get_db
from app.core.models import AcademicEvent, Notification, NotificationSetting, Profile
from app.core.security import get_current_profile
from app.dashboard import NAMES

router = APIRouter(prefix="/notifications", tags=["notifications"])


class SettingsInput(BaseModel):
    muted: bool


@router.get("")
def list_notifications(limit: int = Query(default=20, ge=1, le=100),
                       kind: str | None = Query(default=None, max_length=40),
                       unread_only: bool = False,
                       days: int = Query(default=90, ge=1, le=90),
                       profile: Profile = Depends(get_current_profile), db: Session = Depends(get_db)):
    org = institution(profile)
    owned = (Notification.recipient_id == profile.id, Notification.institution_id == org)
    stmt = select(Notification, AcademicEvent).join(AcademicEvent, Notification.event_id == AcademicEvent.id).where(*owned, Notification.created_at >= datetime.now(timezone.utc) - timedelta(days=days))
    if kind:
        stmt = stmt.where(AcademicEvent.kind == kind)
    if unread_only:
        stmt = stmt.where(Notification.read_at.is_(None))
    rows = db.execute(stmt.order_by(Notification.id.desc()).limit(limit)).all()
    unread = db.scalar(select(func.count(Notification.id)).where(*owned, Notification.read_at.is_(None))) or 0
    return {"unread_count": unread, "items": [{"id": item.id, "event_id": event.id,
            "kind": event.kind, "title": NAMES.get(event.kind, "Actividad academica"),
            "course_id": event.course_id, "occurred_at": event.occurred_at,
            "read_at": item.read_at} for item, event in rows]}


@router.post("/read-all")
def read_all(profile: Profile = Depends(get_current_profile), db: Session = Depends(get_db)):
    db.execute(update(Notification).where(Notification.institution_id == institution(profile),
                 Notification.recipient_id == profile.id, Notification.read_at.is_(None))
               .values(read_at=datetime.now(timezone.utc)))
    db.commit()
    return {"status": "read"}


@router.post("/{notification_id}/read")
def mark_read(notification_id: int, profile: Profile = Depends(get_current_profile), db: Session = Depends(get_db)):
    item = db.scalar(select(Notification).where(Notification.id == notification_id,
                     Notification.institution_id == institution(profile), Notification.recipient_id == profile.id))
    if item is None:
        raise HTTPException(404, "Notificacion no encontrada")
    if item.read_at is None:
        item.read_at = datetime.now(timezone.utc)
        db.commit()
    return {"status": "read"}


@router.get("/settings")
def get_settings(profile: Profile = Depends(get_current_profile), db: Session = Depends(get_db)):
    institution(profile)
    settings = db.get(NotificationSetting, profile.id)
    return {"muted": bool(settings and settings.muted)}


@router.patch("/settings")
def update_settings(data: SettingsInput, profile: Profile = Depends(get_current_profile), db: Session = Depends(get_db)):
    institution(profile)
    settings = db.get(NotificationSetting, profile.id)
    if settings is None:
        db.add(NotificationSetting(user_id=profile.id, muted=data.muted))
    else:
        settings.muted = data.muted
    db.commit()
    return {"muted": data.muted}
