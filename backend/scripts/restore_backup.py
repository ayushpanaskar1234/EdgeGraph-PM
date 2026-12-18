"""Offline database recovery. Stop backend and writer before invoking this CLI."""
import argparse
from contextlib import closing
import os
from pathlib import Path
import shutil
import sqlite3
import sys
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.core.config import settings
from app.services.backups import BackupManager, readonly_uri, validate_database


def restore_database(backup_id: str, destination: Path, *, config=settings,
                     services_stopped: bool = False, confirmed_destination: str = "") -> dict:
    destination = destination.resolve()
    if not services_stopped or confirmed_destination != str(destination):
        raise ValueError("Stop all application services and confirm the exact resolved destination")
    if not destination.parent.is_dir():
        raise ValueError("Destination parent does not exist")
    if destination.is_symlink():
        raise ValueError("Refusing a symbolic-link destination")
    manager = BackupManager(config)
    folder = manager._directory(backup_id)
    manifest = manager._verify_directory(folder)
    if manifest.get("verification_status") != "VERIFIED":
        raise ValueError("Backup is not marked verified")
    for suffix in ("-wal", "-shm"):
        if Path(str(destination) + suffix).exists():
            raise ValueError("Destination SQLite sidecar is present; stop services and checkpoint before restore")
    source = folder / "database.sqlite"
    version, _, expected_counts = validate_database(source)
    temporary = destination.parent / f".{destination.name}.restore-{uuid4()}.sqlite"
    safety = None
    try:
        if destination.exists():
            # SQLite backup is used even offline, so a late writer cannot produce a torn safety copy.
            safety = destination.parent / f"{destination.name}.pre-restore-{uuid4()}.sqlite"
            with closing(sqlite3.connect(readonly_uri(destination), uri=True)) as old:
                with closing(sqlite3.connect(safety)) as protected:
                    old.backup(protected)
            validate_database(safety)
        shutil.copyfile(source, temporary)
        with closing(sqlite3.connect(temporary)) as restored:
            restored.execute("PRAGMA foreign_keys=ON")
            if restored.execute("SELECT count(*) FROM sqlite_master WHERE type='table' AND name='auth_sessions'").fetchone()[0]:
                restored.execute("UPDATE auth_sessions SET revoked=1 WHERE revoked=0")
            restored.commit()
        restored_version, _, restored_counts = validate_database(temporary)
        if restored_version != version or restored_counts != expected_counts:
            raise ValueError("Restored table counts differ from the verified backup")
        os.replace(temporary, destination)
        return {"restored": True, "destination": str(destination), "schema_version": version,
                "table_counts_preserved": True, "pre_restore_safety_backup": str(safety) if safety else None,
                "sessions_invalidated": True}
    finally:
        temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description="Restore a verified EdgeGraph-PM database while services are stopped")
    parser.add_argument("backup_id")
    parser.add_argument("--destination", required=True, type=Path)
    parser.add_argument("--services-stopped", action="store_true")
    parser.add_argument("--confirm-destination", required=True)
    args = parser.parse_args()
    result = restore_database(args.backup_id, args.destination, services_stopped=args.services_stopped,
                              confirmed_destination=args.confirm_destination)
    print("Restored verified database to", result["destination"])
    print("Previous database safety copy:", result["pre_restore_safety_backup"] or "No previous database")
    print("Authentication sessions invalidated; schema version", result["schema_version"])


if __name__ == "__main__":
    main()
