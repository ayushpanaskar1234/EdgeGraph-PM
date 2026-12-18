"""Authentication and administrator-owned account management."""
import re
import secrets
from datetime import timedelta
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select, update
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.core.config import settings
from app.models.database import AuthSessionRow, OtpRow, SecurityAuditRow, UserRow
from app.services.auth import (COOKIE, CSRF_COOKIE, DUMMY_ADMIN_HASH, ROLE_PERMISSIONS, audit, current_user,
                               digest, hash_password, issue_session, normalize, now, send_otp, stamp, verify_password)
from app.services.auth_rate_limit import limit

router = APIRouter(prefix="/api/auth", tags=["authentication"])
def factory(request: Request):
    value = request.app.state.database.factory
    if value is None:
        raise HTTPException(503, "Database unavailable")
    return value


def actor(request: Request):
    with factory(request)() as db:
        user = current_user(db, request.cookies.get(COOKIE))
        if not user:
            raise HTTPException(401, "Authentication required")
        return user


def admin(request: Request):
    user = actor(request)
    if user.role != "ADMIN":
        raise HTTPException(403, "Administrator access required")
    return user


class EmailInput(BaseModel):
    email: str = Field(min_length=3, max_length=254)

    @field_validator("email")
    @classmethod
    def email_format(cls, value: str):
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ValueError("Valid email required")
        return value


class VerifyInput(BaseModel):
    challenge_id: str = Field(min_length=36, max_length=36)
    code: str = Field(pattern=r"^[0-9]{6}$")
    remember_me: bool = False  # Accepted for older clients; fresh-launch policy ignores it.


class UserInput(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str
    role: str = Field(pattern="^VIEWER$")

    @field_validator("email")
    @classmethod
    def email_format(cls, value: str):
        return EmailInput(email=value).email


class UserChange(BaseModel):
    role: str | None = Field(default=None, pattern="^VIEWER$")
    active: bool | None = None


class AdminLoginInput(BaseModel):
    username: str = Field(min_length=3, max_length=80)
    password: str = Field(min_length=1, max_length=1024)
    remember_me: bool = False  # Accepted for older clients; fresh-launch policy ignores it.


class PasswordChangeInput(BaseModel):
    current_password: str
    new_password: str = Field(min_length=15, max_length=1024)


def set_session_cookies(response: Response, token: str):
    csrf = secrets.token_urlsafe(32)
    secure = settings.auth_cookie_secure or settings.environment == "production"
    response.set_cookie(COOKIE, token, httponly=True, secure=secure, samesite="lax", path="/")
    response.set_cookie(CSRF_COOKIE, csrf, httponly=False, secure=secure, samesite="lax", path="/")


def revoke_presented_session(db, request: Request):
    token = request.cookies.get(COOKIE)
    if token:
        db.execute(update(AuthSessionRow).where(AuthSessionRow.token_digest == digest(token)).values(revoked=True))


def public_user(user: UserRow):
    return {"user_id": user.user_id, "full_name": user.full_name, "email": user.email,
            "username": user.username, "role": user.role, "active": user.active,
            "created_at": user.created_at, "last_login_at": user.last_login_at}


@router.post("/request-otp")
@router.post("/resend-otp")
def request_otp(payload: EmailInput, request: Request, background: BackgroundTasks):
    email = normalize(str(payload.email))
    store = factory(request)
    limit(store, "otp-ip", request.client.host if request.client else "unknown", settings.auth_otp_ip_limit, 3600)
    limit(store, "otp-email", email, settings.auth_otp_email_limit, 3600)
    generic = {"message": "If eligible, a verification code will be sent.", "challenge_id": str(uuid4()),
               "cooldown_seconds": settings.auth_otp_cooldown_seconds}
    with store() as db:
        user = db.scalar(select(UserRow).where(UserRow.email == email))
        if not user and settings.public_viewer_registration:
            user_id = str(uuid4())
            db.execute(sqlite_insert(UserRow).values(user_id=user_id, full_name=email.split('@')[0][:120], email=email,
                        username=None, password_hash=None, role="PENDING", auth_method="EMAIL_OTP_PENDING",
                        email_verified=False, active=False, created_at=stamp(now()), updated_at=stamp(now()))
                       .on_conflict_do_nothing(index_elements=["email"]))
            db.commit()
            user = db.scalar(select(UserRow).where(UserRow.email == email))
        if not user or user.role == "ADMIN" or user.auth_method not in ("EMAIL_OTP", "EMAIL_OTP_PENDING") or (not user.active and user.auth_method != "EMAIL_OTP_PENDING") or (user.auth_method == "EMAIL_OTP_PENDING" and not settings.public_viewer_registration):
            audit(db, "OTP_REQUEST", "NOT_SENT")
            db.commit()
            return generic
        latest = db.scalar(select(OtpRow).where(OtpRow.user_id == user.user_id).order_by(OtpRow.created_at.desc()).limit(1))
        if latest and latest.created_at > stamp(now() - timedelta(seconds=settings.auth_otp_cooldown_seconds)):
            audit(db, "OTP_REQUEST", "COOLDOWN", user.user_id)
            db.commit()
            return generic
        db.execute(update(OtpRow).where(OtpRow.user_id == user.user_id, OtpRow.consumed.is_(False)).values(revoked=True))
        code = f"{secrets.randbelow(1_000_000):06d}"
        challenge_id = str(uuid4())
        row = OtpRow(challenge_id=challenge_id, user_id=user.user_id, email=email,
                     digest=digest(challenge_id + ":" + code), created_at=stamp(now()),
                     expires_at=stamp(now() + timedelta(minutes=5)), failed_attempts=0,
                     consumed=False, revoked=False)
        db.add(row)
        audit(db, "OTP_REQUEST", "ACCEPTED", user.user_id)
        db.commit()
        mail_factory = factory(request)
        def deliver():
            try:
                send_otp(email, code)
                with mail_factory.begin() as mail_db:
                    audit(mail_db, "OTP_DELIVERY", "SUCCESS", user.user_id)
            except Exception:
                with mail_factory.begin() as mail_db:
                    mail_db.execute(update(OtpRow).where(OtpRow.challenge_id == challenge_id).values(revoked=True))
                    audit(mail_db, "OTP_DELIVERY", "FAILED", user.user_id)
        background.add_task(deliver)
        return {**generic, "challenge_id": challenge_id}


@router.post("/verify-otp")
def verify_otp(payload: VerifyInput, request: Request, response: Response):
    store = factory(request)
    limit(store, "verify-ip", request.client.host if request.client else "unknown", settings.auth_verify_ip_limit, 3600)
    limit(store, "verify-challenge", payload.challenge_id, settings.auth_verify_challenge_limit, 300)
    with factory(request)() as db:
        row = db.get(OtpRow, payload.challenge_id)
        if not row or row.consumed or row.revoked or row.expires_at <= stamp(now()) or row.failed_attempts >= 5:
            audit(db, "OTP_VERIFY", "FAILED")
            db.commit()
            raise HTTPException(400, "Invalid or expired verification code")
        user = db.get(UserRow, row.user_id)
        if not user or user.role == "ADMIN" or user.auth_method not in ("EMAIL_OTP", "EMAIL_OTP_PENDING") or (not user.active and user.auth_method != "EMAIL_OTP_PENDING") or (user.auth_method == "EMAIL_OTP_PENDING" and not settings.public_viewer_registration):
            audit(db, "OTP_VERIFY", "FAILED")
            db.commit()
            raise HTTPException(400, "Invalid or expired verification code")
        if not secrets.compare_digest(row.digest, digest(row.challenge_id + ":" + payload.code)):
            row.failed_attempts += 1
            audit(db, "OTP_VERIFY", "FAILED", user.user_id)
            db.commit()
            raise HTTPException(400, "Invalid or expired verification code")
        result = db.execute(update(OtpRow).where(OtpRow.challenge_id == row.challenge_id,
                          OtpRow.consumed.is_(False), OtpRow.revoked.is_(False)).values(consumed=True))
        if result.rowcount != 1:
            audit(db, "OTP_VERIFY", "FAILED", user.user_id)
            db.commit()
            raise HTTPException(400, "Invalid or expired verification code")
        if user.auth_method == "EMAIL_OTP_PENDING":
            user.role = "VIEWER"
            user.auth_method = "EMAIL_OTP"
            user.active = True
            user.updated_at = stamp(now())
            audit(db, "VIEWER_REGISTER", "SUCCESS", user.user_id)
        user.email_verified = True
        audit(db, "OTP_VERIFY", "SUCCESS", user.user_id)
        revoke_presented_session(db, request)
        token = issue_session(db, user)
        set_session_cookies(response, token)
        return {"user": public_user(user)}


@router.post("/admin/login")
def admin_login(payload: AdminLoginInput, request: Request, response: Response):
    username = payload.username.strip().casefold()
    store = factory(request)
    limit(store, "admin-ip", request.client.host if request.client else "unknown", settings.auth_admin_ip_limit, 900)
    limit(store, "admin-name", username, settings.auth_admin_name_limit, 900)
    with factory(request)() as db:
        user = db.scalar(select(UserRow).where(UserRow.username == username))
        valid = verify_password(user.password_hash if user and user.role == "ADMIN" and user.auth_method == "ADMIN_PASSWORD" and user.active else DUMMY_ADMIN_HASH, payload.password)
        if not user or user.role != "ADMIN" or user.auth_method != "ADMIN_PASSWORD" or not user.active or not valid:
            audit(db, "ADMIN_LOGIN", "FAILED", user.user_id if user else None)
            db.commit()
            raise HTTPException(401, "Invalid username or password")
        revoke_presented_session(db, request)
        token = issue_session(db, user)
        set_session_cookies(response, token)
        audit(db, "ADMIN_LOGIN", "SUCCESS", user.user_id)
        db.commit()
        return {"user": public_user(user)}


@router.post("/admin/change-password")
def change_password(payload: PasswordChangeInput, request: Request, response: Response):
    admin_user = admin(request)
    with factory(request).begin() as db:
        user = db.get(UserRow, admin_user.user_id)
        if not verify_password(user.password_hash, payload.current_password):
            raise HTTPException(400, "Current password is incorrect")
        try:
            user.password_hash = hash_password(payload.new_password)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        user.updated_at = stamp(now())
        db.execute(update(AuthSessionRow).where(AuthSessionRow.user_id == user.user_id).values(revoked=True))
        audit(db, "ADMIN_PASSWORD_CHANGE", "SUCCESS", user.user_id)
    response.delete_cookie(COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")
    return {"ok": True}


@router.get("/me")
def me(request: Request):
    return {"user": public_user(actor(request))}


@router.post("/logout")
def logout(request: Request, response: Response):
    user = actor(request)
    with factory(request).begin() as db:
        db.execute(update(AuthSessionRow).where(AuthSessionRow.token_digest == digest(request.cookies[COOKIE])).values(revoked=True))
        audit(db, "LOGOUT", "SUCCESS", user.user_id)
    response.delete_cookie(COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")
    return {"ok": True}


@router.post("/logout-all")
def logout_all(request: Request, response: Response):
    user = actor(request)
    with factory(request).begin() as db:
        db.execute(update(AuthSessionRow).where(AuthSessionRow.user_id == user.user_id).values(revoked=True))
        audit(db, "LOGOUT_ALL", "SUCCESS", user.user_id)
    response.delete_cookie(COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")
    return {"ok": True}


@router.get("/users")
def users(request: Request):
    admin(request)
    with factory(request)() as db:
        return {"users": [public_user(u) for u in db.scalars(select(UserRow).order_by(UserRow.email))]}


@router.post("/users")
def create_user(payload: UserInput, request: Request):
    creator = admin(request)
    email = normalize(str(payload.email))
    with factory(request).begin() as db:
        if db.scalar(select(UserRow).where(UserRow.email == email)):
            raise HTTPException(409, "Account already exists")
        user = UserRow(user_id=str(uuid4()), full_name=payload.full_name.strip(), email=email,
                       role="VIEWER", auth_method="EMAIL_OTP", email_verified=False,
                       active=True, created_at=stamp(now()), updated_at=stamp(now()))
        db.add(user)
        audit(db, "ACCOUNT_CREATE", "SUCCESS", creator.user_id, {"target_user_id": user.user_id})
        return public_user(user)


@router.patch("/users/{user_id}")
def change_user(user_id: str, payload: UserChange, request: Request):
    creator = admin(request)
    with factory(request).begin() as db:
        user = db.get(UserRow, user_id)
        if not user:
            raise HTTPException(404, "Account not found")
        if user.role == "ADMIN" and payload.role is not None:
            raise HTTPException(403, "Administrator role changes require local recovery")
        if user.role == "ADMIN" and (payload.role not in (None, "ADMIN") or payload.active is False):
            others = db.scalar(select(func.count()).select_from(UserRow).where(UserRow.role == "ADMIN", UserRow.auth_method == "ADMIN_PASSWORD", UserRow.active.is_(True)))
            if others <= 1:
                raise HTTPException(409, "Cannot remove the final active administrator")
        if payload.role is not None:
            user.role = payload.role
        if payload.active is not None:
            event = "ACCOUNT_ACTIVATE" if payload.active else "ACCOUNT_DEACTIVATE"
            user.active = payload.active
            if not user.active:
                db.execute(update(AuthSessionRow).where(AuthSessionRow.user_id == user_id).values(revoked=True))
                audit(db, "SESSION_REVOCATION", "SUCCESS", creator.user_id, {"target_user_id": user_id})
            audit(db, event, "SUCCESS", creator.user_id, {"target_user_id": user_id})
        user.updated_at = stamp(now())
        audit(db, "ACCOUNT_CHANGE", "SUCCESS", creator.user_id, {"target_user_id": user_id})
        return public_user(user)


@router.post("/users/{user_id}/revoke-sessions")
def revoke_sessions(user_id: str, request: Request):
    creator = admin(request)
    with factory(request).begin() as db:
        if not db.get(UserRow, user_id):
            raise HTTPException(404, "Account not found")
        db.execute(update(AuthSessionRow).where(AuthSessionRow.user_id == user_id).values(revoked=True))
        audit(db, "SESSION_REVOCATION", "SUCCESS", creator.user_id, {"target_user_id": user_id})
    return {"ok": True}


@router.get("/audit")
def audit_log(request: Request, limit: int = 100, offset: int = 0):
    admin(request)
    with factory(request)() as db:
        rows = db.scalars(select(SecurityAuditRow).order_by(SecurityAuditRow.timestamp.desc()).offset(max(0, offset)).limit(min(200, max(1, limit))))
        return {"events": [{"event_id": r.event_id, "user_id": r.user_id, "event_type": r.event_type,
                            "timestamp": r.timestamp, "result": r.result, "metadata": r.metadata_json} for r in rows]}


@router.get("/audit/retention-preview")
def audit_retention_preview(request: Request):
    admin(request)
    cutoff = stamp(now() - timedelta(days=settings.auth_audit_retention_days))
    with factory(request)() as db:
        eligible = db.scalar(select(func.count()).select_from(SecurityAuditRow).where(SecurityAuditRow.timestamp < cutoff))
    return {"retention_days": settings.auth_audit_retention_days, "cutoff": cutoff,
            "eligible_count": eligible, "deletion_performed": False}
