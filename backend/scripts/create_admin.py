"""Local administrator creation, legacy migration, and recovery."""
import argparse
import getpass
import re
import secrets
import sys
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import func, select, update, text
from app.core.config import settings
from app.database.engine import create_database
from app.graph.engine import DependencyGraph
from app.models.database import AuthSessionRow, UserRow
from app.services.auth import audit, digest, hash_password, normalize, now, stamp


def password_hash():
    first = getpass.getpass("New administrator password (15+ characters): ")
    second = getpass.getpass("Confirm password: ")
    if not secrets.compare_digest(first, second):
        raise SystemExit("Passwords do not match")
    try:
        return hash_password(first)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc


def username_input():
    value = input("Administrator username: ").strip().casefold()
    if not re.fullmatch(r"[a-z][a-z0-9._-]{2,79}", value):
        raise SystemExit("Username must be 3–80 lowercase letters, digits, dots, hyphens or underscores")
    return value


def recovery_path():
    return Path(settings.database_path).with_suffix(".recovery")


def check_recovery():
    path = recovery_path()
    if not path.exists():
        raise SystemExit("Recovery digest file missing")
    code = getpass.getpass("Single-use recovery code: ")
    if not secrets.compare_digest(path.read_text().strip(), digest("recovery:" + code)):
        raise SystemExit("Invalid recovery code")


def rotate_recovery():
    code = secrets.token_urlsafe(32)
    recovery_path().write_text(digest("recovery:" + code))
    print("Save this new single-use recovery code offline; it will not be shown again:", code)


def main():
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--migrate-admin", action="store_true")
    group.add_argument("--reset-password", action="store_true")
    group.add_argument("--recover", action="store_true")
    args = parser.parse_args()
    if len(settings.auth_secret) < 32:
        raise SystemExit("Set AUTH_SECRET to at least 32 random characters first")
    engine, factory = create_database(settings, DependencyGraph())
    try:
        if args.reset_password or args.recover:
            check_recovery()
        if args.migrate_admin or args.reset_password:
            identifier = input("Existing administrator email or username: ").strip().casefold()
            with factory.begin() as db:
                user = db.scalar(select(UserRow).where((UserRow.email == identifier) | (UserRow.username == identifier)))
                if not user or user.role != "ADMIN":
                    raise SystemExit("Administrator account not found")
                if args.migrate_admin and user.auth_method != "LEGACY_ADMIN_PENDING":
                    raise SystemExit("Account is not a legacy OTP administrator")
                if args.migrate_admin:
                    user.username = username_input()
                    if db.scalar(select(UserRow).where(UserRow.username == user.username, UserRow.user_id != user.user_id)):
                        raise SystemExit("Username already exists")
                user.password_hash = password_hash()
                user.auth_method = "ADMIN_PASSWORD"
                user.updated_at = stamp(now())
                db.execute(update(AuthSessionRow).where(AuthSessionRow.user_id == user.user_id).values(revoked=True))
                audit(db, "ADMIN_CREDENTIAL_SETUP" if args.migrate_admin else "ADMIN_PASSWORD_RESET", "SUCCESS", user.user_id)
            if args.reset_password:
                rotate_recovery()
            print("Administrator credentials updated")
            return
        with factory.begin() as db:
            admins = db.scalar(select(func.count()).select_from(UserRow).where(UserRow.role == "ADMIN", UserRow.active.is_(True)))
            if admins and not args.recover:
                raise SystemExit("Administrator exists; use --migrate-admin for legacy credentials")
            name = input("Administrator full name: ").strip()
            username = username_input()
            email = normalize(input("Administrator email (optional): ")) or None
            if email is None:
                with engine.connect() as connection:
                    legacy_email_required = next(row[3] for row in connection.execute(text("PRAGMA table_info(auth_users)")) if row[1] == "email")
                if legacy_email_required:
                    email = f"{username}@admin.local.invalid"
            if len(name) < 2 or db.scalar(select(UserRow).where(UserRow.username == username)):
                raise SystemExit("Invalid name or username already exists")
            user = UserRow(user_id=str(uuid4()), full_name=name, email=email, username=username,
                           password_hash=password_hash(), role="ADMIN", auth_method="ADMIN_PASSWORD",
                           email_verified=False, active=True, created_at=stamp(now()), updated_at=stamp(now()))
            db.add(user)
            db.flush()  # Persist the FK parent before the audit insert; both remain in this transaction.
            audit(db, "ADMIN_BOOTSTRAP", "SUCCESS", user.user_id)
        rotate_recovery()
        print("Administrator created")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
