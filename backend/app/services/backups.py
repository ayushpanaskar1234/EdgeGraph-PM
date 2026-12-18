"""Local, ID-addressed online SQLite backups. Never reads environment secrets."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
import json
import logging
import os
from pathlib import Path, PurePosixPath
import shutil
import sqlite3
import tempfile
import threading
from uuid import UUID, uuid4
import zipfile
from urllib.parse import quote

from app.core.config import Settings
from app.database.engine import SCHEMA_VERSION
from app.services.auth import audit

INTERVAL_HOURS = {"DISABLED": None, "6_HOURS": 6, "12_HOURS": 12, "24_HOURS": 24, "7_DAYS": 168}
COUNT_QUERIES = {
    "sessions": "SELECT count(*) FROM monitoring_sessions",
    "vibration_readings": "SELECT count(*) FROM sensor_readings WHERE record_type='vibration'",
    "temperature_readings": "SELECT count(*) FROM sensor_readings WHERE record_type='temperature'",
    "feature_windows": "SELECT count(*) FROM feature_windows",
    "inference_results": "SELECT count(*) FROM inference_results",
    "anomaly_events": "SELECT count(*) FROM anomaly_events",
    "notifications": "SELECT count(*) FROM notification_events",
    "impact_snapshots": "SELECT count(*) FROM impact_snapshots",
}
MODEL_FILES = (
    "isolation_forest.joblib", "isolation_forest.metadata.json",
    "physical_vibration/isolation_forest_v1.joblib",
    "physical_vibration/isolation_forest_v1.metadata.json",
)
logger = logging.getLogger(__name__)


class IncompatibleBackupError(ValueError):
    pass


def utc() -> datetime:
    return datetime.now(timezone.utc)


def readonly_uri(path: Path) -> str:
    return f"file:{quote(path.resolve().as_posix(), safe='/:')}?mode=ro"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def database_counts(connection: sqlite3.Connection) -> dict[str, int]:
    return {key: connection.execute(query).fetchone()[0] for key, query in COUNT_QUERIES.items()}


def table_counts(connection: sqlite3.Connection) -> dict[str, int]:
    names = [row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    return {name: connection.execute(f'SELECT count(*) FROM "{name}"').fetchone()[0] for name in names}


def validate_database(path: Path) -> tuple[int, dict[str, int], dict[str, int]]:
    with closing(sqlite3.connect(readonly_uri(path), uri=True, timeout=5)) as db:
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("SQLite integrity check failed")
        version = db.execute("SELECT version FROM schema_version").fetchone()[0]
        if version not in (5, SCHEMA_VERSION):
            raise IncompatibleBackupError("Database schema is incompatible")
        return version, database_counts(db), table_counts(db)


class BackupManager:
    def __init__(self, config: Settings, factory=None):
        self.config, self.factory = config, factory
        self.root = config.backup_directory.resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._worker: threading.Thread | None = None
        self._scheduler: threading.Thread | None = None
        self.operation = {"state": "IDLE", "progress_percent": 0, "backup_id": None, "error": None}
        self.last_successful_backup: str | None = None
        self.last_error: str | None = None
        self.latest_integrity_check: str | None = None
        self.schedule = self._load_schedule()

    def _load_schedule(self) -> dict:
        path = self.root / "schedule.json"
        if path.exists() and not path.is_symlink():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if data.get("interval") in INTERVAL_HOURS:
                    return {"interval": data["interval"], "next_run_at": data.get("next_run_at")}
            except (OSError, ValueError):
                pass
        return {"interval": "DISABLED", "next_run_at": None}

    def _save_schedule(self):
        temporary = self.root / f".schedule-{uuid4()}.tmp"
        temporary.write_text(json.dumps(self.schedule), encoding="utf-8")
        os.replace(temporary, self.root / "schedule.json")

    def set_schedule(self, interval: str) -> dict:
        if interval not in INTERVAL_HOURS:
            raise ValueError("Unsupported backup interval")
        hours = INTERVAL_HOURS[interval]
        self.schedule = {"interval": interval, "next_run_at": (utc() + timedelta(hours=hours)).isoformat() if hours else None}
        self._save_schedule()
        return self.schedule_status()

    def schedule_status(self) -> dict:
        return {**self.schedule, "last_successful_backup": self.last_successful_backup, "last_error": self.last_error}

    def start(self):
        if self._scheduler is not None:
            return
        self._scheduler = threading.Thread(target=self._schedule_loop, name="backup-scheduler", daemon=True)
        self._scheduler.start()

    def shutdown(self):
        self._stop.set()
        if self._scheduler:
            self._scheduler.join(timeout=3)
        if self._worker:
            self._worker.join(timeout=30)

    def _schedule_loop(self):
        while not self._stop.wait(5):
            try:
                self.tick_schedule()
            except (ValueError, OSError) as exc:
                self.last_error = f"Scheduler error: {type(exc).__name__}"

    def tick_schedule(self):
        due = self.schedule.get("next_run_at")
        if not due or self.schedule["interval"] == "DISABLED" or datetime.fromisoformat(due) > utc():
            return
        hours = INTERVAL_HOURS[self.schedule["interval"]]
        self.schedule["next_run_at"] = (utc() + timedelta(hours=hours)).isoformat()
        self._save_schedule()
        try:
            self.create("DATABASE", automated=True)
        except RuntimeError:
            self.last_error = "Scheduled backup overlapped an active backup"

    def create(self, kind: str, automated: bool = False) -> dict:
        if kind not in ("DATABASE", "PROJECT_DATA"):
            raise ValueError("Unsupported backup type")
        if not self._lock.acquire(blocking=False):
            raise RuntimeError("A backup operation is already running")
        backup_id = str(uuid4())
        self.operation = {"state": "RUNNING", "progress_percent": 0, "backup_id": backup_id, "error": None}
        self._worker = threading.Thread(target=self._create_worker, args=(backup_id, kind, automated), daemon=True)
        self._worker.start()
        return dict(self.operation)

    def _create_worker(self, backup_id: str, kind: str, automated: bool):
        try:
            manifest = self._create(backup_id, kind)
            self.operation = {"state": "COMPLETED", "progress_percent": 100, "backup_id": backup_id, "error": None}
            self.last_successful_backup = manifest["created_at"]
            self.last_error = None
            if self.factory:
                with self.factory.begin() as db:
                    audit(db, "BACKUP_CREATE", "SUCCESS", metadata={"backup_id": backup_id, "type": kind, "automated": automated})
        except Exception as exc:
            logger.exception("Backup creation failed")
            self.last_error = f"Backup failed: {type(exc).__name__}"
            self.operation = {"state": "FAILED", "progress_percent": 0, "backup_id": backup_id, "error": self.last_error}
            if self.factory:
                with self.factory.begin() as db:
                    audit(db, "BACKUP_CREATE", "FAILED", metadata={"backup_id": backup_id, "type": kind})
        finally:
            self._lock.release()

    def _create(self, backup_id: str, kind: str) -> dict:
        source = self.config.database_path.resolve()
        if not source.is_file():
            raise FileNotFoundError("Database unavailable")
        required = source.stat().st_size * 2 + 16 * 1024 * 1024
        if shutil.disk_usage(self.root).free < required:
            raise OSError("Insufficient disk space for a consistent backup")
        with tempfile.TemporaryDirectory(prefix=".p-", dir=self.root) as folder:
            stage = Path(folder)
            db_path = stage / "database.sqlite"
            with closing(sqlite3.connect(readonly_uri(source), uri=True, timeout=5)) as source_db:
                with closing(sqlite3.connect(db_path, timeout=5)) as target_db:
                    def progress(_status, remaining, total):
                        self.operation["progress_percent"] = min(85, int(85 * (total - remaining) / max(total, 1)))
                    source_db.backup(target_db, pages=256, progress=progress, sleep=.05)
            version, counts, all_counts = validate_database(db_path)
            self.latest_integrity_check = "VERIFIED"
            files = {"database.sqlite": {"size_bytes": db_path.stat().st_size, "sha256": sha256(db_path)}}
            models = []
            if kind == "PROJECT_DATA":
                for relative in MODEL_FILES:
                    model_source = self.config.model_directory / relative
                    if (not model_source.is_file() or model_source.is_symlink() or
                            not model_source.resolve().is_relative_to(self.config.model_directory.resolve())):
                        continue
                    model_target = stage / "models" / relative
                    model_target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(model_source, model_target)
                    files[f"models/{relative}"] = {"size_bytes": model_target.stat().st_size, "sha256": sha256(model_target)}
                    if relative.endswith(".metadata.json"):
                        try:
                            metadata = json.loads(model_target.read_text(encoding="utf-8"))
                            models.append({"file": relative, "model_id": metadata.get("model_id"), "model_version": metadata.get("model_version")})
                        except (OSError, ValueError):
                            models.append({"file": relative, "model_id": None, "model_version": None})
                configuration = {"app_version": self.config.app_version, "vibration_hz": self.config.vibration_hz,
                                 "temperature_hz": self.config.temperature_hz, "processing_window_seconds": self.config.processing_window_seconds}
                config_path = stage / "configuration.json"
                config_path.write_text(json.dumps(configuration, indent=2), encoding="utf-8")
                files["configuration.json"] = {"size_bytes": config_path.stat().st_size, "sha256": sha256(config_path)}
            manifest = {"backup_id": backup_id, "created_at": utc().isoformat(), "backup_type": kind,
                        "backup_size_bytes": sum(item["size_bytes"] for item in files.values()),
                        "application_version": self.config.app_version, "schema_version": version,
                        "counts": counts, "all_table_counts": all_counts, "models": models,
                        "files": files, "verification_status": "VERIFIED"}
            (stage / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
            self.operation["progress_percent"] = 95
            self._verify_directory(stage, expected_id=backup_id)
            os.replace(stage, self.root / backup_id)
            return manifest

    def _directory(self, backup_id: str) -> Path:
        try:
            if str(UUID(backup_id)) != backup_id:
                raise ValueError
        except ValueError as exc:
            raise ValueError("Invalid backup ID") from exc
        path = self.root / backup_id
        if path.is_symlink() or path.resolve().parent != self.root or not path.is_dir():
            raise FileNotFoundError("Backup not found")
        return path

    def _manifest(self, folder: Path, expected_id: str | None = None) -> dict:
        path = folder / "manifest.json"
        if path.is_symlink():
            raise ValueError("Unsafe manifest")
        manifest = json.loads(path.read_text(encoding="utf-8"))
        if manifest.get("backup_id") != (expected_id or folder.name) or manifest.get("backup_type") not in ("DATABASE", "PROJECT_DATA"):
            raise ValueError("Invalid backup manifest")
        if manifest.get("verification_status") not in ("VERIFIED", "VERIFICATION_FAILED", "INCOMPATIBLE"):
            manifest["verification_status"] = "NOT_YET_VERIFIED"
        return manifest

    def _incomplete(self, folder: Path) -> dict:
        return {"backup_id": folder.name, "created_at": datetime.fromtimestamp(folder.stat().st_mtime, timezone.utc).isoformat(),
                "backup_type": "UNKNOWN", "backup_size_bytes": None, "application_version": None,
                "schema_version": None, "counts": {}, "all_table_counts": {}, "models": [], "files": {},
                "verification_status": "INCOMPLETE"}

    def _verify_directory(self, folder: Path, expected_id: str | None = None) -> dict:
        manifest = self._manifest(folder, expected_id)
        files = manifest.get("files")
        if not isinstance(files, dict) or "database.sqlite" not in files or len(files) > 12:
            raise ValueError("Invalid backup file inventory")
        for name, expected in files.items():
            relative = PurePosixPath(name)
            if relative.is_absolute() or ".." in relative.parts or name not in {"database.sqlite", "configuration.json", *(f"models/{part}" for part in MODEL_FILES)}:
                raise ValueError("Unsafe backup file name")
            path = folder.joinpath(*relative.parts)
            if path.is_symlink() or not path.is_file() or path.resolve().is_relative_to(folder.resolve()) is False:
                raise ValueError("Missing or unsafe backup file")
            if path.stat().st_size != expected.get("size_bytes") or sha256(path) != expected.get("sha256"):
                raise ValueError("Backup checksum failed")
        version, counts, all_counts = validate_database(folder / "database.sqlite")
        if version != manifest.get("schema_version") or counts != manifest.get("counts") or all_counts != manifest.get("all_table_counts"):
            raise ValueError("Backup database contents differ from manifest")
        self.latest_integrity_check = "VERIFIED"
        return manifest

    def verify(self, backup_id: str) -> dict:
        folder = self._directory(backup_id)
        try:
            manifest = self._verify_directory(folder)
            status = "VERIFIED"
        except IncompatibleBackupError:
            manifest = self._manifest(folder)
            status = "INCOMPATIBLE"
            self.latest_integrity_check = status
        except (OSError, ValueError, sqlite3.DatabaseError):
            try:
                manifest = self._manifest(folder)
            except (OSError, ValueError):
                return self._incomplete(folder)
            status = "VERIFICATION_FAILED"
            self.latest_integrity_check = status
        manifest["verification_status"] = status
        temporary = folder / ".manifest.tmp"
        temporary.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        os.replace(temporary, folder / "manifest.json")
        return manifest

    def details(self, backup_id: str) -> dict:
        folder = self._directory(backup_id)
        try:
            return self._manifest(folder)
        except (OSError, ValueError):
            return self._incomplete(folder)

    def _entries(self) -> list[dict]:
        result = []
        for folder in self.root.iterdir():
            try:
                result.append(self.details(folder.name))
            except (OSError, ValueError):
                continue
        return sorted(result, key=lambda row: row["created_at"], reverse=True)

    def list(self) -> list[dict]:
        return self._entries()[:100]

    def retention_preview(self, days: int) -> dict:
        cutoff = utc() - timedelta(days=days)
        candidates = [row for row in self._entries() if datetime.fromisoformat(row["created_at"]) < cutoff]
        return {"retention_days": days, "eligible_count": len(candidates), "eligible_backup_ids": [row["backup_id"] for row in candidates[:100]],
                "ids_truncated": len(candidates) > 100,
                "eligible_size_bytes": sum(row["backup_size_bytes"] or 0 for row in candidates), "deletion_performed": False}

    def delete(self, backup_id: str):
        if not self._lock.acquire(blocking=False):
            raise RuntimeError("A backup operation is already running")
        try:
            folder = self._directory(backup_id)
            shutil.rmtree(folder)
        finally:
            self._lock.release()

    def download_archive(self, backup_id: str) -> Path:
        folder = self._directory(backup_id)
        manifest = self._verify_directory(folder)
        handle = tempfile.NamedTemporaryFile(prefix=".download-", suffix=".zip", dir=self.root, delete=False)
        path = Path(handle.name)
        handle.close()
        try:
            with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_STORED) as archive:
                for relative in ("manifest.json", *manifest["files"]):
                    archive.write(folder / relative, relative)
            return path
        except Exception:
            path.unlink(missing_ok=True)
            raise

    def stats(self) -> dict:
        source = self.config.database_path.resolve()
        result = {"available": source.is_file(), "schema_version": None, "database_size_bytes": None,
                  "wal_size_bytes": None, "counts": None, "oldest_recording": None, "latest_recording": None}
        if source.is_file():
            result["database_size_bytes"] = source.stat().st_size
            wal = Path(str(source) + "-wal")
            result["wal_size_bytes"] = wal.stat().st_size if wal.is_file() else 0
            with closing(sqlite3.connect(readonly_uri(source), uri=True, timeout=5)) as db:
                result["schema_version"] = db.execute("SELECT version FROM schema_version").fetchone()[0]
                result["counts"] = database_counts(db)
                result["oldest_recording"], result["latest_recording"] = db.execute(
                    "SELECT min(started_at), max(started_at) FROM monitoring_sessions").fetchone()
        backups = self._entries()
        completed = [backup for backup in backups if backup["verification_status"] == "VERIFIED"]
        result.update({"backup_count": len(backups), "backup_storage_bytes": sum((b["backup_size_bytes"] or 0) for b in backups),
                       "last_successful_backup": self.last_successful_backup or (completed[0]["created_at"] if completed else None),
                       "available_disk_bytes": shutil.disk_usage(self.root).free,
                       "latest_integrity_check": self.latest_integrity_check or (backups[0]["verification_status"] if backups else None)})
        return result
