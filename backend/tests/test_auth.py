from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import settings
from app.main import app
from app.models.database import AuthSessionRow, OtpRow, SecurityAuditRow, UserRow
from app.services.auth import now, stamp


def test_admin_login_rate_limit(monkeypatch):
    from fastapi import HTTPException
    from app.services.auth_rate_limit import limit
    import pytest
    monkeypatch.setattr(settings, "auth_secret", "a" * 48)
    key = "admin-test:" + str(uuid4())
    with TestClient(app) as client:
        factory = client.app.state.database.factory
        for _ in range(3):
            limit(factory, "test", key, 3, 60)
        with pytest.raises(HTTPException) as error:
            limit(factory, "test", key, 3, 60)
        assert error.value.status_code == 429
        assert int(error.value.headers["Retry-After"]) > 0
    with TestClient(app) as client:
        with pytest.raises(HTTPException):
            limit(client.app.state.database.factory, "test", key, 3, 60)


def test_public_viewer_registration_and_admin_password_only(monkeypatch):
    from app.services.auth import hash_password
    monkeypatch.setattr(settings, "auth_enabled", True)
    monkeypatch.setattr(settings, "auth_secret", "a" * 48)
    monkeypatch.setattr(settings, "smtp_host", "example.invalid")
    monkeypatch.setattr(settings, "smtp_from_email", "noreply@example.invalid")
    monkeypatch.setattr(settings, "public_viewer_registration", True)
    sent = []
    monkeypatch.setattr("app.api.auth.send_otp", lambda email, code: sent.append((email, code)))
    origin = {"Origin": settings.cors_origins[0]}
    with TestClient(app) as client:
        factory = client.app.state.database.factory
        with factory.begin() as db:
            db.add(UserRow(user_id=str(uuid4()), full_name="Owner", email="owner@example.com", username="owner",
                           password_hash=hash_password("A distinct long owner passphrase 2026"), role="ADMIN",
                           auth_method="ADMIN_PASSWORD", email_verified=False, active=True,
                           created_at=stamp(now()), updated_at=stamp(now())))
        admin_otp = client.post("/api/auth/request-otp", json={"email": "owner@example.com"}, headers=origin)
        assert admin_otp.status_code == 200 and not sent
        request = client.post("/api/auth/request-otp", json={"email": "new@example.com"}, headers=origin)
        challenge = request.json()["challenge_id"]
        with factory() as db:
            pending = db.scalar(select(UserRow).where(UserRow.email == "new@example.com"))
            assert pending and not pending.active and pending.role == "PENDING"
        assert client.post("/api/auth/verify-otp", json={"challenge_id": challenge, "code": sent[-1][1]}, headers=origin).json()["user"]["role"] == "VIEWER"
        assert client.get("/api/system/status").status_code == 200
        assert client.get("/api/hardware/ports").status_code == 403
        assert client.post("/api/hardware/disconnect", headers=origin).status_code == 403
        assert client.post("/api/system/physical-temperature-advisory", json={}, headers=origin).status_code == 403
        assert client.post("/api/auth/admin/login", json={"username": "owner", "password": "wrong"}, headers=origin).status_code == 401
        logged_in = client.post("/api/auth/admin/login", json={"username": "owner", "password": "A distinct long owner passphrase 2026"}, headers=origin)
        assert logged_in.status_code == 200 and logged_in.json()["user"]["role"] == "ADMIN"
        assert client.get("/api/auth/users").status_code == 200
        csrf = client.cookies.get("edgegraph_csrf")
        changed = client.post("/api/auth/admin/change-password", json={"current_password": "A distinct long owner passphrase 2026", "new_password": "An even longer new owner passphrase 2026"}, headers={**origin, "X-CSRF-Token": csrf})
        assert changed.status_code == 200 and client.get("/api/auth/me").status_code == 401


def test_secure_otp_digest_and_expiry(monkeypatch):
    from app.services.auth import digest
    monkeypatch.setattr(settings, "auth_secret", "b" * 48)
    assert len(digest("challenge:123456")) == 64
    assert "123456" not in digest("challenge:123456")


def test_expired_challenge_and_disabled_user(monkeypatch):
    from datetime import timedelta
    monkeypatch.setattr(settings, "auth_enabled", True)
    monkeypatch.setattr(settings, "auth_secret", "a" * 48)
    monkeypatch.setattr(settings, "smtp_host", "example.invalid")
    monkeypatch.setattr(settings, "smtp_from_email", "noreply@example.invalid")
    delivered = []
    monkeypatch.setattr("app.api.auth.send_otp", lambda email, code: delivered.append(code))
    origin = {"Origin": settings.cors_origins[0]}
    with TestClient(app) as client:
        preflight = client.options("/api/simulation/start", headers={"Origin": settings.cors_origins[0], "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type,x-csrf-token"})
        assert preflight.status_code == 200
        factory = client.app.state.database.factory
        user_id = str(uuid4())
        with factory.begin() as db:
            db.add(UserRow(user_id=user_id, full_name="Test Operator", email="operator@example.com",
                           role="OPERATOR", active=True, created_at=stamp(now()), updated_at=stamp(now())))
        challenge = client.post("/api/auth/request-otp", json={"email": "operator@example.com"}, headers=origin).json()["challenge_id"]
        with factory.begin() as db:
            db.get(OtpRow, challenge).expires_at = stamp(now() - timedelta(seconds=1))
        assert client.post("/api/auth/verify-otp", json={"challenge_id": challenge, "code": delivered[0]}, headers=origin).status_code == 400
        with factory.begin() as db:
            db.get(UserRow, user_id).active = False
        assert client.post("/api/auth/request-otp", json={"email": "operator@example.com"}, headers=origin).status_code == 200
        assert len(delivered) == 1


def test_otp_login_roles_and_revocation(monkeypatch):
    monkeypatch.setattr(settings, "auth_enabled", True)
    monkeypatch.setattr(settings, "auth_secret", "a" * 48)
    monkeypatch.setattr(settings, "smtp_host", "example.invalid")
    monkeypatch.setattr(settings, "smtp_from_email", "noreply@example.invalid")
    monkeypatch.setattr(settings, "public_viewer_registration", False)
    delivered = []
    monkeypatch.setattr("app.api.auth.send_otp", lambda email, code: delivered.append((email, code)))
    origin = {"Origin": settings.cors_origins[0]}
    with TestClient(app) as client:
        factory = client.app.state.database.factory
        with factory.begin() as db:
            user = UserRow(user_id=str(uuid4()), full_name="Test Viewer", email="viewer@example.com",
                           role="VIEWER", active=True, created_at=stamp(now()), updated_at=stamp(now()))
            db.add(user)
        assert client.get("/api/system/status").status_code == 401
        unknown = client.post("/api/auth/request-otp", json={"email": "missing@example.com"}, headers=origin)
        assert unknown.status_code == 200 and unknown.json()["challenge_id"]
        assert not delivered
        requested = client.post("/api/auth/request-otp", json={"email": "VIEWER@example.com"}, headers=origin)
        challenge = requested.json()["challenge_id"]
        assert delivered[0][0] == "viewer@example.com"
        bad = client.post("/api/auth/verify-otp", json={"challenge_id": challenge, "code": "000000"}, headers=origin)
        assert bad.status_code == 400
        good = client.post("/api/auth/verify-otp", json={"challenge_id": challenge, "code": delivered[0][1]}, headers=origin)
        assert good.status_code == 200 and good.json()["user"]["role"] == "VIEWER"
        assert client.post("/api/auth/verify-otp", json={"challenge_id": challenge, "code": delivered[0][1]}, headers=origin).status_code == 400
        assert client.get("/api/auth/me").status_code == 200
        assert client.get("/api/reports/no-such-session/condition.pdf").status_code != 401
        assert client.post("/api/simulation/start", json={"scenario": "NORMAL"}, headers=origin).status_code == 403
        csrf = client.cookies.get("edgegraph_csrf")
        assert client.post("/api/auth/logout", headers=origin).status_code == 403
        assert client.post("/api/auth/logout", headers={**origin, "X-CSRF-Token": csrf}).status_code == 200
        assert client.get("/api/auth/me").status_code == 401
        with factory() as db:
            assert db.scalar(select(OtpRow).where(OtpRow.challenge_id == challenge)).consumed
            assert db.scalar(select(AuthSessionRow)).revoked
            assert db.scalar(select(SecurityAuditRow)) is not None


def test_websocket_rejects_unauthenticated(monkeypatch):
    monkeypatch.setattr(settings, "auth_enabled", True)
    monkeypatch.setattr(settings, "auth_secret", "a" * 48)
    monkeypatch.setattr(settings, "smtp_host", "example.invalid")
    monkeypatch.setattr(settings, "smtp_from_email", "noreply@example.invalid")
    with TestClient(app) as client:
        from starlette.websockets import WebSocketDisconnect
        import pytest
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/api/notifications/ws", headers={"Origin": settings.cors_origins[0]}):
                pass


def test_fresh_backend_launch_revokes_prior_browser_session(monkeypatch):
    """Refresh and navigation keep a login; restarting the API revokes it."""
    from app.services.auth import hash_password
    from starlette.websockets import WebSocketDisconnect
    import pytest

    monkeypatch.setattr(settings, "auth_enabled", True)
    monkeypatch.setattr(settings, "auth_secret", "launch-test-secret-" * 3)
    monkeypatch.setattr(settings, "smtp_host", "example.invalid")
    monkeypatch.setattr(settings, "smtp_from_email", "noreply@example.invalid")
    origin = {"Origin": settings.cors_origins[0]}
    with TestClient(app) as first:
        factory = first.app.state.database.factory
        with factory.begin() as db:
            db.add(UserRow(user_id=str(uuid4()), full_name="Launch Owner", username="launch-owner",
                           password_hash=hash_password("A unique launch test passphrase 2026"),
                           role="ADMIN", auth_method="ADMIN_PASSWORD", email_verified=False,
                           active=True, created_at=stamp(now()), updated_at=stamp(now())))
        login = first.post("/api/auth/admin/login", json={"username": "launch-owner",
                           "password": "A unique launch test passphrase 2026", "remember_me": True}, headers=origin)
        assert login.status_code == 200
        assert all("max-age" not in cookie.lower() and "expires=" not in cookie.lower()
                   for cookie in login.headers.get_list("set-cookie"))
        token = first.cookies.get("edgegraph_session")
        assert first.get("/api/auth/me").status_code == 200  # page refresh
        assert first.get("/api/system/status").status_code == 200  # internal navigation
        with factory() as db:
            assert not db.scalar(select(AuthSessionRow).where(AuthSessionRow.token_digest.is_not(None))).revoked
    with TestClient(app) as relaunched:
        relaunched.cookies.set("edgegraph_session", token)
        assert relaunched.get("/api/auth/me").status_code == 401
        assert relaunched.get("/api/system/status").status_code == 401
        with pytest.raises(WebSocketDisconnect):
            with relaunched.websocket_connect("/api/notifications/ws", headers=origin):
                pass
        with relaunched.app.state.database.factory() as db:
            assert db.scalar(select(UserRow).where(UserRow.username == "launch-owner")) is not None
            assert db.scalar(select(AuthSessionRow)).revoked


def test_logout_closes_protected_notification_stream(monkeypatch):
    from app.services.auth import issue_session
    from starlette.websockets import WebSocketDisconnect
    import pytest

    monkeypatch.setattr(settings, "auth_enabled", True)
    monkeypatch.setattr(settings, "auth_secret", "stream-test-secret-" * 3)
    monkeypatch.setattr(settings, "smtp_host", "example.invalid")
    monkeypatch.setattr(settings, "smtp_from_email", "noreply@example.invalid")
    with TestClient(app) as client:
        with client.app.state.database.factory.begin() as db:
            db.add(UserRow(user_id=str(uuid4()), full_name="Stream Viewer", email="stream@example.invalid",
                           role="VIEWER", auth_method="EMAIL_OTP", email_verified=True,
                           active=True, created_at=stamp(now()), updated_at=stamp(now())))
        with client.app.state.database.factory() as db:
            user = db.scalar(select(UserRow).where(UserRow.email == "stream@example.invalid"))
            token = issue_session(db, user)
        client.cookies.set("edgegraph_session", token)
        client.cookies.set("edgegraph_csrf", "test-csrf")
        origin = {"Origin": settings.cors_origins[0]}
        with client.websocket_connect("/api/notifications/ws", headers=origin) as stream:
            assert client.post("/api/auth/logout", headers={**origin, "X-CSRF-Token": "test-csrf"}).status_code == 200
            with pytest.raises(WebSocketDisconnect):
                stream.receive_json()
