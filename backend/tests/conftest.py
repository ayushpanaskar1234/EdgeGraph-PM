"""Every API lifespan in tests uses an isolated SQLite file."""

import pytest

from app.core.config import settings


@pytest.fixture(autouse=True)
def isolated_database(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "database_path", tmp_path / "test-edgegraph.db")
    monkeypatch.setattr(settings, "backup_directory", tmp_path / "backups")
    monkeypatch.setattr(settings, "auth_enabled", False)
