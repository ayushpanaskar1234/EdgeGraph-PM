"""Exercise the interactive CLI against foreign-key-enforcing temporary SQLite."""
import sys
from pathlib import Path

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.database.engine import create_database
from app.graph.engine import DependencyGraph
from app.models.database import SecurityAuditRow, UserRow
from app.services.auth import verify_password
from scripts import create_admin


def inputs(monkeypatch):
    values = iter(("Local Owner", "local_owner", ""))
    monkeypatch.setattr("builtins.input", lambda prompt="": next(values))
    monkeypatch.setattr(create_admin.getpass, "getpass", lambda prompt="": "A private test passphrase 2026")
    monkeypatch.setattr(sys, "argv", ["create_admin.py"])


def test_bootstrap_persists_admin_and_audit_atomically(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(settings, "database_path", tmp_path / "bootstrap.db")
    monkeypatch.setattr(settings, "auth_secret", "test-only-secret-" * 3)
    inputs(monkeypatch)
    create_admin.main()
    capsys.readouterr()  # Do not include the single-use test recovery code in test output.
    engine, factory = create_database(settings, DependencyGraph())
    try:
        with engine.connect() as connection:
            assert connection.execute(text("PRAGMA foreign_keys")).scalar_one() == 1
        with factory() as db:
            admin = db.scalar(select(UserRow).where(UserRow.username == "local_owner"))
            assert admin is not None and admin.role == "ADMIN" and admin.email is None
            assert admin.password_hash != "A private test passphrase 2026"
            assert verify_password(admin.password_hash, "A private test passphrase 2026")
            audit = db.scalar(select(SecurityAuditRow).where(SecurityAuditRow.event_type == "ADMIN_BOOTSTRAP"))
            assert audit is not None and audit.user_id == admin.user_id and audit.result == "SUCCESS"
        assert Path(settings.database_path).with_suffix(".recovery").exists()
    finally:
        engine.dispose()


def test_bootstrap_rolls_back_parent_if_audit_fk_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "database_path", tmp_path / "rollback.db")
    monkeypatch.setattr(settings, "auth_secret", "test-only-secret-" * 3)
    inputs(monkeypatch)
    original_audit = create_admin.audit

    def bad_audit(db, event, result, user_id):
        original_audit(db, event, result, "missing-user")

    monkeypatch.setattr(create_admin, "audit", bad_audit)
    with pytest.raises(IntegrityError):
        create_admin.main()
    engine, factory = create_database(settings, DependencyGraph())
    try:
        with engine.connect() as connection:
            assert connection.execute(text("PRAGMA foreign_keys")).scalar_one() == 1
        with factory() as db:
            assert db.scalar(select(func.count()).select_from(UserRow)) == 0
            assert db.scalar(select(func.count()).select_from(SecurityAuditRow)) == 0
        assert not Path(settings.database_path).with_suffix(".recovery").exists()
    finally:
        engine.dispose()
