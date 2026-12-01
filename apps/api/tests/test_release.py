import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from sqlalchemy.pool import NullPool

from app.core.config import allowed_origins, validate_production_settings
from app.core.db import get_db
from app.core.models import Base
from app.main import app
from scripts.smoke_release import endpoint, run


def test_production_requires_https_tls_and_explicit_cors(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SUPABASE_URL", "https://demo.supabase.co")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:password@db.example.com:5432/postgres?sslmode=require")
    monkeypatch.setenv("CORS_ORIGINS", "https://app.example.com")
    validate_production_settings()

    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:5173")
    with pytest.raises(RuntimeError, match="CORS_ORIGINS"):
        validate_production_settings()

    monkeypatch.setenv("CORS_ORIGINS", "https://app.example.com")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:password@db.example.com/postgres")
    with pytest.raises(RuntimeError, match="sslmode"):
        validate_production_settings()


def test_release_smoke_rejects_insecure_or_credential_urls():
    assert endpoint("https://api.example.com/") == "https://api.example.com"
    with pytest.raises(ValueError):
        endpoint("http://api.example.com")
    with pytest.raises(ValueError):
        endpoint("https://user:password@api.example.com")
    assert endpoint("http://127.0.0.1:8000", insecure_local=True) == "http://127.0.0.1:8000"


def test_vercel_uses_short_lived_database_connections(monkeypatch):
    from app.core import db

    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setattr(db, "database_url", lambda: "postgresql+psycopg://user:password@localhost/postgres")
    create_engine = db.create_engine
    seen = {}

    def observe(url, **options):
        seen.update(options)
        return create_engine(url, **options)

    monkeypatch.setattr(db, "create_engine", observe)
    db.engine.cache_clear()
    try:
        instance = db.engine()
        assert isinstance(instance.pool, NullPool)
        assert seen["connect_args"]["prepare_threshold"] is None
        instance.dispose()
    finally:
        db.engine.cache_clear()


def test_single_project_disables_cross_origin_requests(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SAME_ORIGIN_ONLY", "1")
    monkeypatch.setenv("SUPABASE_URL", "https://demo.supabase.co")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:password@db.example.com/postgres?sslmode=require")
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    validate_production_settings()
    assert allowed_origins() == []
    monkeypatch.setenv("CORS_ORIGINS", "https://example.com")
    with pytest.raises(RuntimeError, match="CORS_ORIGINS"):
        validate_production_settings()


def test_readiness_checks_latest_schema_and_reports_deployed_revision(monkeypatch):
    db_engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(db_engine)
    with db_engine.begin() as connection:
        connection.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(64))"))
        connection.execute(text("INSERT INTO alembic_version VALUES ('0008_notifications')"))

    def session_override():
        with Session(db_engine) as db:
            yield db

    app.dependency_overrides[get_db] = session_override
    monkeypatch.setattr("app.main.supabase_url", lambda: "https://example.supabase.co")
    monkeypatch.setattr("app.main.database_url", lambda: "postgresql+psycopg://example")
    monkeypatch.setenv("VERCEL_GIT_COMMIT_SHA", "a" * 40)
    try:
        with TestClient(app) as client:
            assert client.get("/health/ready").status_code == 503
            with db_engine.begin() as connection:
                connection.execute(text("UPDATE alembic_version SET version_num = '0009_shared_rate_limit'"))
            response = client.get("/health/ready")
            assert response.status_code == 200
            assert response.json() == {"status": "ready", "schema": "0009_shared_rate_limit", "revision": "a" * 40}
    finally:
        app.dependency_overrides.clear()
        db_engine.dispose()


def test_release_smoke_rejects_wrong_commit(monkeypatch):
    def fake_request(url, token=None):
        if url.endswith("/health/ready"):
            return 200, {"status": "ready", "schema": "0009_shared_rate_limit", "revision": "b" * 40}
        return 200, None

    monkeypatch.setattr("scripts.smoke_release.request", fake_request)
    with pytest.raises(RuntimeError, match="commit publicado"):
        run("https://api.example.com", "https://web.example.com", None, "a" * 7)


def test_release_smoke_accepts_matching_revision_and_real_web_markup(monkeypatch):
    def fake_request(url, token=None):
        if url.endswith("/health/ready"):
            return 200, {"status": "ready", "schema": "0009_shared_rate_limit", "revision": "a" * 40}
        if url.endswith("/api/v1/me"):
            return 401, {"detail": "No autorizado"}
        return 200, '<!doctype html><title>EduMaster.ai</title><div id="root"></div>'

    monkeypatch.setattr("scripts.smoke_release.request", fake_request)
    run("https://api.example.com", "https://web.example.com", None, "a" * 7)
