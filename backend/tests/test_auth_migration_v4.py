from uuid import uuid4

from sqlalchemy import select, text

from app.core.config import Settings
from app.database.engine import SCHEMA_VERSION, create_database
from app.graph.engine import DependencyGraph
from app.models.database import AuthSessionRow, SchemaVersion, UserRow
from app.services.auth import now, stamp


def test_v4_accounts_migrate_without_promotion_or_session_reuse(tmp_path):
    config = Settings(database_path=tmp_path / "legacy.db")
    graph = DependencyGraph()
    engine, factory = create_database(config, graph)
    admin_id, operator_id = str(uuid4()), str(uuid4())
    with factory.begin() as db:
        db.add(UserRow(user_id=admin_id, full_name="Old Admin", email="old@example.com", role="ADMIN",
                       auth_method="EMAIL_OTP", active=True, created_at=stamp(now()), updated_at=stamp(now())))
        db.add(UserRow(user_id=operator_id, full_name="Old Operator", email="operator@example.com", role="OPERATOR",
                       auth_method="EMAIL_OTP", active=True, created_at=stamp(now()), updated_at=stamp(now())))
    with factory.begin() as db:
        db.add(AuthSessionRow(session_id=str(uuid4()), user_id=admin_id, token_digest="f" * 64,
                              created_at=stamp(now()), expires_at="2999-01-01T00:00:00+00:00",
                              last_activity_at=stamp(now()), revoked=False))
    with engine.begin() as conn:
        conn.execute(text("DROP INDEX ix_auth_users_username"))
        for name in ("username", "password_hash", "auth_method", "email_verified"):
            conn.execute(text(f"ALTER TABLE auth_users DROP COLUMN {name}"))
        conn.execute(text("DROP INDEX ix_auth_otp_challenges_email"))
        conn.execute(text("ALTER TABLE auth_otp_challenges DROP COLUMN email"))
        conn.execute(text("UPDATE schema_version SET version=4"))
    engine.dispose()
    upgraded, factory = create_database(config, graph)
    try:
        with factory() as db:
            assert db.scalar(select(SchemaVersion.version)) == SCHEMA_VERSION
            admin = db.get(UserRow, admin_id)
            operator = db.get(UserRow, operator_id)
            assert admin.role == "ADMIN" and admin.auth_method == "LEGACY_ADMIN_PENDING"
            assert operator.role == "VIEWER" and operator.email == "operator@example.com"
            assert db.scalar(select(AuthSessionRow)).revoked is True
    finally:
        upgraded.dispose()
