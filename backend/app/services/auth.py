"""Passwordless authentication primitives. No plaintext credential is persisted."""
import hashlib
import hmac
import secrets
import smtplib
import ssl
from argon2 import PasswordHasher, Type
from argon2.exceptions import VerifyMismatchError, VerificationError
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select, update

from app.core.config import settings
from app.models.database import AuthSessionRow, OtpRow, SecurityAuditRow, UserRow

COOKIE = "edgegraph_session"
CSRF_COOKIE = "edgegraph_csrf"
PASSWORD_HASHER = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4, type=Type.ID)
COMMON_PASSWORDS = {"password", "password123", "letmein", "admin123", "qwerty123", "123456789012345", "correcthorsebatterystaple"}


def hash_password(password: str) -> str:
    if len(password) < 15 or password.casefold().replace(" ", "") in COMMON_PASSWORDS:
        raise ValueError("Use a unique passphrase of at least 15 characters")
    return PASSWORD_HASHER.hash(password)


def verify_password(stored: str | None, supplied: str) -> bool:
    if not stored:
        return False
    try:
        return PASSWORD_HASHER.verify(stored, supplied)
    except (VerifyMismatchError, VerificationError):
        return False


DUMMY_ADMIN_HASH = PASSWORD_HASHER.hash(secrets.token_urlsafe(32))


def now() -> datetime:
    return datetime.now(timezone.utc)


def stamp(value: datetime) -> str:
    return value.isoformat()


def digest(value: str) -> str:
    return hmac.new(settings.auth_secret.encode(), value.encode(), hashlib.sha256).hexdigest()


def normalize(email: str) -> str:
    return email.strip().casefold()


def audit(db, event: str, result: str, user_id: str | None = None, metadata: dict | None = None):
    db.add(SecurityAuditRow(event_id=str(uuid4()), user_id=user_id, event_type=event,
                            timestamp=stamp(now()), result=result, metadata_json=metadata or {}))


def send_otp(email: str, code: str):
    if not all((settings.smtp_host, settings.smtp_from_email)):
        raise RuntimeError("SMTP configuration incomplete")
    if settings.smtp_security_mode.upper() not in {"STARTTLS", "TLS"}:
        raise RuntimeError("SMTP security mode must be STARTTLS or TLS")
    msg = EmailMessage()
    msg["Subject"] = "Your EdgeGraph-PM verification code"
    msg["From"] = f"{settings.smtp_from_name} <{settings.smtp_from_email}>"
    msg["To"] = email
    msg.set_content(f"EdgeGraph-PM verification code: {code}\nExpires in five minutes. One-time use. Do not share this code. Ignore this email if you did not request it.")
    msg.add_alternative(f"<h1>EdgeGraph-PM</h1><p>Your verification code is <strong>{code}</strong>.</p><p>Expires in five minutes; one-time use. Do not share it. Ignore this email if you did not request it.</p>", subtype="html")
    context = ssl.create_default_context()
    cls = smtplib.SMTP_SSL if settings.smtp_security_mode.upper() == "TLS" else smtplib.SMTP
    with cls(settings.smtp_host, settings.smtp_port, timeout=10, context=context) if cls is smtplib.SMTP_SSL else cls(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
        if cls is smtplib.SMTP:
            smtp.starttls(context=context)
        if settings.smtp_username:
            smtp.login(settings.smtp_username, settings.smtp_password)
        smtp.send_message(msg)


def current_user(db, token: str | None):
    if not token:
        return None
    row = db.scalar(select(AuthSessionRow).where(AuthSessionRow.token_digest == digest(token)))
    if not row or row.revoked or row.expires_at <= stamp(now()) or row.last_activity_at <= stamp(now() - timedelta(hours=2)):
        return None
    user = db.get(UserRow, row.user_id)
    if not user or not user.active or (user.role == "ADMIN" and user.auth_method != "ADMIN_PASSWORD"):
        return None
    if row.last_activity_at < stamp(now() - timedelta(seconds=30)):
        row.last_activity_at = stamp(now())
        db.commit()
    return user


def issue_session(db, user: UserRow, remember: bool):
    token = secrets.token_urlsafe(48)
    duration = timedelta(days=7) if remember else timedelta(hours=8)
    db.add(AuthSessionRow(session_id=str(uuid4()), user_id=user.user_id,
                          token_digest=digest(token), created_at=stamp(now()),
                          expires_at=stamp(now() + duration), last_activity_at=stamp(now()), revoked=False))
    user.last_login_at = stamp(now())
    audit(db, "LOGIN", "SUCCESS", user.user_id)
    db.commit()
    return token, int(duration.total_seconds())


ROLE_PERMISSIONS = {
    "ADMIN": {"read", "write", "users", "audit", "reports"},
    "VIEWER": {"read", "reports"},
}


def permission(path: str, method: str) -> str:
    if method == "GET":
        if path in ("/api/hardware/ports", "/api/hardware/status", "/api/model/physical/experimental-mode"):
            return "write"
        return "reports" if path.startswith("/api/reports/") else "read"
    return "write"
