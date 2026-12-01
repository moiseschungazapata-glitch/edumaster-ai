import json
import logging
import os
import time
import uuid

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.config import allowed_origins, database_url, supabase_url, validate_production_settings
from app.core.db import get_db
from app.core.models import Profile
from app.core.security import get_current_profile, require_roles
from app.core.rate_limit import limiter, shared_limiter
from app.academic import router as academic_router
from app.dashboard import router as dashboard_router
from app.analytics import router as analytics_router
from app.guidance import router as guidance_router
from app.audit import router as audit_router
from app.notifications import router as notifications_router

logger = logging.getLogger("edumaster.api")
logging.basicConfig(level=logging.INFO, format="%(message)s")

validate_production_settings()
app = FastAPI(title="EduMaster.ai API", version="0.1.0",
              docs_url=None if os.getenv("APP_ENV") == "production" else "/docs",
              redoc_url=None if os.getenv("APP_ENV") == "production" else "/redoc",
              openapi_url=None if os.getenv("APP_ENV") == "production" else "/openapi.json")
app.add_middleware(CORSMiddleware, allow_origins=allowed_origins(), allow_credentials=False, allow_methods=["GET", "POST", "PATCH", "DELETE"], allow_headers=["Authorization", "Content-Type", "X-Request-ID"])
app.include_router(academic_router, prefix="/api/v1")
app.include_router(dashboard_router, prefix="/api/v1")
app.include_router(analytics_router, prefix="/api/v1")
app.include_router(guidance_router, prefix="/api/v1")
app.include_router(audit_router, prefix="/api/v1")
app.include_router(notifications_router, prefix="/api/v1")


@app.middleware("http")
async def request_log(request: Request, call_next):
    request_id = str(uuid.uuid4())
    start = time.monotonic()
    try:
        wait = 0
        unavailable = False
        if request.url.path.startswith("/api/v1/"):
            key = f"{request.client.host if request.client else 'unknown'}:{request.method}"
            if os.getenv("SHARED_RATE_LIMIT") == "1":
                try:
                    wait = await run_in_threadpool(shared_limiter.check, key)
                except (RuntimeError, SQLAlchemyError):
                    logger.exception(json.dumps({"request_id": request_id, "event": "rate_limit_unavailable"}))
                    unavailable = True
            else:
                wait = limiter.check(key)
        if unavailable:
            response = JSONResponse({"detail": "Control de solicitudes no disponible"}, status_code=503,
                                    headers={"Retry-After": "30"})
        elif wait:
            response = JSONResponse({"detail": "Demasiadas solicitudes"}, status_code=429,
                                    headers={"Retry-After": str(wait)})
        else:
            response = await call_next(request)
    except Exception:
        logger.exception(json.dumps({"request_id": request_id, "path": request.url.path, "event": "unhandled_error"}))
        raise
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if request.url.path.startswith("/api/v1/"):
        response.headers["Cache-Control"] = "no-store"
    if request.url.scheme == "https":
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    logger.info(json.dumps({"request_id": request_id, "method": request.method, "path": request.url.path, "status": response.status_code, "duration_ms": round((time.monotonic() - start) * 1000, 2)}))
    return response


@app.get("/health/live")
def liveness():
    return {"status": "ok"}


@app.get("/health/ready")
def readiness(db: Session = Depends(get_db)):
    try:
        supabase_url()
        database_url()
        db.execute(text("SELECT 1"))
        db.execute(text("SELECT code FROM courses LIMIT 0"))
        db.execute(text("SELECT id FROM path_versions LIMIT 0"))
        db.execute(text("SELECT id FROM notifications LIMIT 0"))
        db.execute(text("SELECT bucket FROM request_rate_limits LIMIT 0"))
        if os.getenv("SHARED_RATE_LIMIT") == "1":
            db.execute(text("SELECT bucket FROM request_rate_limits LIMIT 0"))
        db.execute(text("SELECT id FROM study_sessions LIMIT 0"))
        db.execute(text("SELECT schema_version, correlation_id FROM academic_events LIMIT 0"))
        migration = db.execute(text("SELECT version_num FROM alembic_version")).scalar_one_or_none()
        if migration != "0009_shared_rate_limit":
            raise RuntimeError("Migración pendiente")
    except (RuntimeError, SQLAlchemyError) as exc:
        raise HTTPException(status_code=503, detail="Servicio o esquema académico no preparado") from exc
    return {"status": "ready", "revision": os.getenv("VERCEL_GIT_COMMIT_SHA", "").strip() or None,
            "schema": migration}


@app.get("/api/v1/me")
def me(profile: Profile = Depends(get_current_profile)):
    return {"id": profile.id, "email": profile.email, "role": profile.role, "institution_id": profile.institution_id}


@app.get("/api/v1/admin/ping")
def admin_ping(profile: Profile = Depends(require_roles("superadmin", "admin"))):
    return {"status": "ok", "role": profile.role}
