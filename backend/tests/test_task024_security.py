"""Focused authentication hardening regression checks."""
from datetime import timedelta
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text

from app.core.config import settings
from app.database.engine import SCHEMA_VERSION, create_database
from app.graph.engine import DependencyGraph
from app.main import app
from app.models.database import AuthRateLimitRow, SecurityAuditRow, UserRow
from app.services.auth import hash_password, issue_session, now, stamp


def test_rate_limit_http_retention_and_redacted_audit(monkeypatch):
    monkeypatch.setattr(settings, "auth_enabled", True)
    monkeypatch.setattr(settings, "auth_secret", "s" * 48)
    monkeypatch.setattr(settings, "smtp_host", "example.invalid")
    monkeypatch.setattr(settings, "smtp_from_email", "noreply@example.invalid")
    monkeypatch.setattr(settings, "auth_admin_name_limit", 2)
    origin = {"Origin": settings.cors_origins[0]}
    password = "A uniquely chosen owner passphrase 2026"
    with TestClient(app) as client:
        factory = client.app.state.database.factory
        with factory.begin() as db:
            db.add(UserRow(user_id=str(uuid4()), full_name="Owner", username="owner", email=None,
                           password_hash=hash_password(password), auth_method="ADMIN_PASSWORD",
                           email_verified=False, role="ADMIN", active=True,
                           created_at=stamp(now()), updated_at=stamp(now())))
            db.add(SecurityAuditRow(event_id=str(uuid4()), user_id=None, event_type="OLD",
                                    timestamp=stamp(now() - timedelta(days=200)), result="SUCCESS", metadata_json={}))
        for _ in range(2):
            assert client.post("/api/auth/admin/login", json={"username": "owner", "password": "wrong"}, headers=origin).status_code == 401
        blocked = client.post("/api/auth/admin/login", json={"username": "owner", "password": password}, headers=origin)
        assert blocked.status_code == 429 and int(blocked.headers["Retry-After"]) > 0
        assert "Retry-After" in blocked.headers["Access-Control-Expose-Headers"]
        assert blocked.headers["X-Content-Type-Options"] == "nosniff"
        with factory() as db:
            assert db.scalar(select(func.count()).select_from(AuthRateLimitRow)) >= 2
            logs = list(db.scalars(select(SecurityAuditRow)))
            assert "wrong" not in str([row.metadata_json for row in logs])
            assert password not in str([row.metadata_json for row in logs])
            assert any(row.event_type == "AUTH_RATE_LIMIT" for row in logs)
        assert client.get("/api/auth/audit/retention-preview").status_code == 401
        # A different name has its own limit; a legitimate login still respects the per-IP budget.
        monkeypatch.setattr(settings, "auth_admin_name_limit", 10)
        monkeypatch.setattr(settings, "auth_admin_ip_limit", 10)
        # The existing window remains at 2 attempts for this name, so use a fresh client IP via header-independent DB reset.
        with factory.begin() as db:
            db.execute(text("DELETE FROM auth_rate_limits"))
        assert client.post("/api/auth/admin/login", json={"username": "owner", "password": password}, headers=origin).status_code == 200
        preview = client.get("/api/auth/audit/retention-preview")
        assert preview.status_code == 200
        assert preview.json()["eligible_count"] == 1
        assert preview.json()["deletion_performed"] is False


def test_v5_migration_preserves_rows_and_adds_rate_table(tmp_path):
    path = tmp_path / "migration.db"
    config = settings.model_copy(update={"database_path": path})
    engine, factory = create_database(config, DependencyGraph())
    with factory.begin() as db:
        db.add(SecurityAuditRow(event_id=str(uuid4()), user_id=None, event_type="PRESERVED",
                                timestamp=stamp(now()), result="SUCCESS", metadata_json={}))
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE auth_rate_limits"))
        connection.execute(text("UPDATE schema_version SET version=5"))
    engine.dispose()
    migrated, sessions = create_database(config, DependencyGraph())
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(SecurityAuditRow)) == 1
        assert db.scalar(select(func.count()).select_from(AuthRateLimitRow)) == 0
        assert db.execute(text("SELECT version FROM schema_version")).scalar_one() == SCHEMA_VERSION
    migrated.dispose()


def test_viewer_route_permissions_and_deactivation(monkeypatch):
    monkeypatch.setattr(settings, "auth_enabled", True)
    monkeypatch.setattr(settings, "auth_secret", "v" * 48)
    monkeypatch.setattr(settings, "smtp_host", "example.invalid")
    monkeypatch.setattr(settings, "smtp_from_email", "noreply@example.invalid")
    with TestClient(app) as client:
        factory = client.app.state.database.factory
        with factory.begin() as db:
            user = UserRow(user_id=str(uuid4()), full_name="Viewer", email="viewer@example.invalid",
                           auth_method="EMAIL_OTP", email_verified=True, role="VIEWER", active=True,
                           created_at=stamp(now()), updated_at=stamp(now()))
            db.add(user)
            db.flush()
            token = issue_session(db, user)
        client.cookies.set("edgegraph_session", token)
        client.cookies.set("edgegraph_csrf", "test-csrf")
        assert client.get("/api/replay/status").status_code == 200
        assert client.get("/api/analytics/compare", params={"session_id": "missing", "baseline_id": "missing"}).status_code != 401
        assert client.get("/api/reports/missing/condition.pdf").status_code != 401
        assert client.get("/api/auth/audit/retention-preview").status_code == 403
        headers = {"Origin": settings.cors_origins[0], "X-CSRF-Token": "test-csrf"}
        for path, body in (("/api/replay/select", {"session_id": "missing"}),
                           ("/api/simulation/start", {"scenario": "NORMAL"}),
                           ("/api/system/physical-temperature-advisory", {}),
                           ("/api/auth/users", {})):
            denied = client.post(path, json=body, headers=headers)
            assert denied.status_code == 403
            assert denied.headers["Access-Control-Allow-Origin"] == settings.cors_origins[0]
        with factory() as db:
            assert db.scalar(select(func.count()).select_from(SecurityAuditRow).where(
                SecurityAuditRow.event_type == "AUTHORIZATION", SecurityAuditRow.result == "DENIED")) >= 4
        with factory.begin() as db:
            db.get(UserRow, user.user_id).active = False
        assert client.get("/api/replay/status").status_code == 401
