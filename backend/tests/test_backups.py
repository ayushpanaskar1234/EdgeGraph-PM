"""Backup, recovery, authorization and failure handling use isolated databases."""
from datetime import timedelta
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4
import sqlite3
import threading

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import settings
from app.database.engine import create_database
from app.graph.engine import DependencyGraph
from app.main import app
from app.models.database import AuthSessionRow, UserRow
from app.services.auth import issue_session, now, stamp
from app.services.backups import BackupManager, sha256, table_counts, utc
from scripts.restore_backup import restore_database


def setup_manager(tmp_path):
    config = settings.model_copy(update={"database_path": tmp_path / "data.db",
        "backup_directory": tmp_path / "backups", "model_directory": tmp_path / "models"})
    engine, factory = create_database(config, DependencyGraph())
    return config, engine, factory, BackupManager(config, factory)


def finished(manager: BackupManager, kind="DATABASE"):
    started = manager.create(kind)
    manager._worker.join(timeout=10)
    assert manager.operation["state"] == "COMPLETED", manager.operation
    return started["backup_id"]


def test_online_backup_models_checksum_corruption_and_restore(tmp_path):
    config, engine, factory, manager = setup_manager(tmp_path)
    try:
        with factory.begin() as db:
            user = UserRow(user_id=str(uuid4()), full_name="Owner", username="owner", role="ADMIN",
                auth_method="ADMIN_PASSWORD", active=True, email_verified=False,
                created_at=stamp(now()), updated_at=stamp(now()))
            db.add(user); db.flush(); issue_session(db, user)
        model_file = config.model_directory / "isolation_forest.joblib"
        model_file.parent.mkdir(parents=True)
        model_file.write_bytes(b"untrusted-model-bytes-never-loaded")
        # A concurrent SQLite writer commits while the online backup runs.
        write_done = threading.Event()
        def write():
            with factory.begin() as db:
                db.get(UserRow, user.user_id).full_name = "Owner Updated"
            write_done.set()
        writer = threading.Thread(target=write)
        writer.start()
        backup_id = finished(manager, "PROJECT_DATA")
        writer.join(timeout=5)
        assert write_done.is_set()
        manifest = manager.details(backup_id)
        assert manifest["verification_status"] == "VERIFIED"
        assert manifest["schema_version"] == 6
        assert "models/isolation_forest.joblib" in manifest["files"]
        assert len(manifest["files"]["database.sqlite"]["sha256"]) == 64
        assert manager.verify(backup_id)["verification_status"] == "VERIFIED"
        assert BackupManager(config).stats()["latest_integrity_check"] == "VERIFIED"
        original_counts = manifest["all_table_counts"]
        destination = tmp_path / "restored.sqlite"
        result = restore_database(backup_id, destination, config=config, services_stopped=True,
                                  confirmed_destination=str(destination.resolve()))
        assert result["table_counts_preserved"]
        with closing(sqlite3.connect(destination)) as db:
            assert table_counts(db) == original_counts
            assert db.execute("SELECT count(*) FROM auth_sessions WHERE revoked=0").fetchone()[0] == 0
        # An existing destination gets a pre-restore safety copy; a failed restore leaves it intact.
        safety = restore_database(backup_id, destination, config=config, services_stopped=True,
                                  confirmed_destination=str(destination.resolve()))
        assert Path(safety["pre_restore_safety_backup"]).is_file()
        saved = destination.read_bytes()
        (config.backup_directory / backup_id / "database.sqlite").write_bytes(b"corrupt")
        assert manager.verify(backup_id)["verification_status"] == "VERIFICATION_FAILED"
        with pytest.raises(ValueError):
            restore_database(backup_id, destination, config=config, services_stopped=True,
                             confirmed_destination=str(destination.resolve()))
        assert destination.read_bytes() == saved
    finally:
        engine.dispose()


def test_backup_failures_concurrency_schedule_and_missing_models(tmp_path, monkeypatch):
    config, engine, factory, manager = setup_manager(tmp_path)
    try:
        assert manager.schedule["interval"] == "DISABLED"
        backup_id = finished(manager, "PROJECT_DATA")
        assert manager.details(backup_id)["models"] == []
        assert manager._lock.acquire(blocking=False)
        with pytest.raises(RuntimeError): manager.create("DATABASE")
        manager._lock.release()
        with monkeypatch.context() as patch:
            patch.setattr("app.services.backups.shutil.disk_usage", lambda _path: SimpleNamespace(free=0))
            manager.create("DATABASE"); manager._worker.join(timeout=10)
            assert manager.operation["state"] == "FAILED"
            assert len(manager.list()) == 1
        manager.set_schedule("6_HOURS")
        manager.schedule["next_run_at"] = (utc() - timedelta(seconds=1)).isoformat()
        manager.tick_schedule(); manager._worker.join(timeout=10)
        assert manager.operation["state"] == "COMPLETED"
        assert BackupManager(config).schedule["interval"] == "6_HOURS"
        assert manager.retention_preview(1)["deletion_performed"] is False
        old_manifest = config.backup_directory / backup_id / "manifest.json"
        import json
        old = json.loads(old_manifest.read_text(encoding="utf-8"))
        old["created_at"] = (utc() - timedelta(days=2)).isoformat()
        old_manifest.write_text(json.dumps(old), encoding="utf-8")
        assert manager.retention_preview(1)["eligible_count"] == 1
        incomplete_id = str(uuid4())
        (config.backup_directory / incomplete_id).mkdir()
        assert manager.details(incomplete_id)["verification_status"] == "INCOMPLETE"
        assert manager.verify(incomplete_id)["verification_status"] == "INCOMPLETE"
        with pytest.raises(ValueError): manager.details("../data.db")
    finally:
        engine.dispose()


def test_backup_api_is_admin_only_and_download_is_id_scoped(monkeypatch):
    monkeypatch.setattr(settings, "auth_enabled", True)
    monkeypatch.setattr(settings, "auth_secret", "b" * 48)
    monkeypatch.setattr(settings, "smtp_host", "example.invalid")
    monkeypatch.setattr(settings, "smtp_from_email", "noreply@example.invalid")
    origin = {"Origin": settings.cors_origins[0], "X-CSRF-Token": "test-csrf"}
    with TestClient(app) as client:
        assert client.get("/api/backups/statistics").status_code == 401
        factory = client.app.state.database.factory
        with factory.begin() as db:
            viewer = UserRow(user_id=str(uuid4()), full_name="Viewer", email="viewer@example.invalid",
                role="VIEWER", auth_method="EMAIL_OTP", active=True, email_verified=True,
                created_at=stamp(now()), updated_at=stamp(now()))
            admin = UserRow(user_id=str(uuid4()), full_name="Admin", username="admin", role="ADMIN",
                auth_method="ADMIN_PASSWORD", active=True, email_verified=False,
                created_at=stamp(now()), updated_at=stamp(now()))
            db.add_all([viewer, admin])
        with factory() as db:
            viewer_token = issue_session(db, db.get(UserRow, viewer.user_id))
        with factory() as db:
            admin_token = issue_session(db, db.get(UserRow, admin.user_id))
        client.cookies.set("edgegraph_session", viewer_token); client.cookies.set("edgegraph_csrf", "test-csrf")
        assert client.get("/api/backups/statistics").status_code == 403
        assert client.post("/api/backups", json={"backup_type": "DATABASE"}, headers=origin).status_code == 403
        assert client.get("/api/backups/../data.db/download").status_code != 200
        client.cookies.set("edgegraph_session", admin_token)
        assert client.get("/api/backups/statistics").status_code == 200
        started = client.post("/api/backups", json={"backup_type": "DATABASE"}, headers=origin)
        assert started.status_code == 200
        manager = client.app.state.backups
        manager._worker.join(timeout=10)
        backup_id = started.json()["backup_id"]
        assert client.get(f"/api/backups/{backup_id}").status_code == 200
        client.cookies.set("edgegraph_session", viewer_token)
        assert client.get(f"/api/backups/{backup_id}/download").status_code == 403
        client.cookies.set("edgegraph_session", admin_token)
        assert client.get(f"/api/backups/{backup_id}/download").status_code == 200
        assert client.post(f"/api/backups/{backup_id}/delete", json={"confirm_backup_id": "wrong"}, headers=origin).status_code == 400
        assert client.post(f"/api/backups/{backup_id}/delete", json={"confirm_backup_id": backup_id}, headers=origin).status_code == 200
        assert client.get(f"/api/backups/{backup_id}").status_code == 404


def test_interrupted_backup_leaves_no_completed_files(tmp_path, monkeypatch):
    config, engine, _factory, manager = setup_manager(tmp_path)
    try:
        with monkeypatch.context() as patch:
            patch.setattr("app.services.backups.validate_database", lambda _path: (_ for _ in ()).throw(OSError("interrupted")))
            manager.create("DATABASE"); manager._worker.join(timeout=10)
        assert manager.operation["state"] == "FAILED"
        assert manager.list() == []
        assert not list(config.backup_directory.glob(".p-*"))
    finally:
        engine.dispose()


def test_incompatible_schema_is_distinct_from_corruption(tmp_path):
    import json
    config, engine, _factory, manager = setup_manager(tmp_path)
    try:
        backup_id = finished(manager)
        folder = config.backup_directory / backup_id
        database = folder / "database.sqlite"
        with closing(sqlite3.connect(database)) as db:
            db.execute("UPDATE schema_version SET version=999")
            db.commit()
        path = folder / "manifest.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        manifest["schema_version"] = 999
        manifest["files"]["database.sqlite"]["sha256"] = sha256(database)
        path.write_text(json.dumps(manifest), encoding="utf-8")
        assert manager.verify(backup_id)["verification_status"] == "INCOMPATIBLE"
        destination = tmp_path / "destination.sqlite"
        with pytest.raises(ValueError):
            restore_database(backup_id, destination, config=config, services_stopped=True,
                             confirmed_destination=str(destination.resolve()))
        assert not destination.exists()
    finally:
        engine.dispose()
