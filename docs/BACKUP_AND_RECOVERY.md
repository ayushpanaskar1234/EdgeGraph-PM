# Backup and recovery

EdgeGraph-PM stores completed backups under `backend/data/backups/<backup-id>/`. Each directory contains `database.sqlite` and `manifest.json`. Project data backups also contain available synthetic and experimental physical model artifacts/metadata and `configuration.json` with a short allowlist of non-secret sampling settings. The manifest records the backup ID, UTC creation time, type, payload byte size, application/schema versions, table counts, model identifiers where metadata exists, SHA-256 checksums, and verification status. Backups contain accounts and audit history and must be treated as sensitive. Checksums detect accidental change; they do not prove an external backup is trustworthy.

The backup service uses SQLite's online backup API, which captures a consistent snapshot even with WAL mode and active writes. It writes to a temporary directory, runs SQLite `integrity_check`, verifies checksums/counts, then atomically renames the directory. A failed backup is not listed as complete. The API starts one backup at a time and reports progress/failure. The acquisition and processing workers continue running. Backup creation needs roughly twice the database file size plus 16 MiB free on the backup drive; additional storage may be needed for models and filesystem overhead. Large databases can take time to check and download.

## Manual backup and download

1. Start the local app, sign in as an administrator, and open **System Settings → Backup & Recovery**.
2. Choose **Create Database Backup** or **Create Project Data Backup**. Watch progress until completed, then use **Verify**. The history shows a completed backup ID, size and status. The database backup includes all SQLite monitoring, physical annotations, accounts and security records. A project backup adds model files if present. Missing model files are listed as absent; they are not invented.
3. Download the completed ZIP from the administrator-only page. Keep its `manifest.json` with the backup. Copy it to a secured external drive. Several copies on the same drive do not protect against drive failure.
4. Set the automatic schedule to Disabled, 6 hours, 12 hours, 24 hours or 7 days. Disabled is the default. The schedule is saved in `backend/data/backups/schedule.json`. A due run creates a database backup, never deletes older ones. The page shows the next due time, last successful backup and last error. Retention is preview-only; deletion of one backup needs an explicit confirmation.

To make a separate offline SQLite snapshot from PowerShell without starting the app, use SQLite's backup API, not `Copy-Item` on an active WAL database:

```powershell
cd C:\Users\asus\OneDrive\Desktop\EDI\backend
@'
from contextlib import closing
from pathlib import Path
import sqlite3
from uuid import uuid4
from app.services.backups import readonly_uri
source = Path('data/edgegraph.db').resolve()
if not source.is_file():
    raise FileNotFoundError('Recorded database is unavailable')
target = Path(f'data/manual-snapshot-{uuid4()}.sqlite').resolve()
with closing(sqlite3.connect(readonly_uri(source), uri=True)) as live:
    with closing(sqlite3.connect(target)) as snapshot:
        live.backup(snapshot)
print('Snapshot created:', target)
'@ | .\.venv\Scripts\python.exe -
```

This simple snapshot is outside the managed backup inventory; use the app's backup controls for a manifest, checksums and verification.

## Offline restoration

Restoration is **never** a live API action. Verify the backup before stopping services. Review its schema version and source. The utility restores only the database; it never loads Joblib files from an archive. A backup from a newer or unknown schema is rejected. Schema v5 and v6 are supported by the current application; a v5 restore will migrate on the next backend startup, so create and retain a pre-migration backup.

```powershell
cd C:\Users\asus\OneDrive\Desktop\EDI
.\scripts\stop.ps1
cd .\backend
$target = (Resolve-Path .\data).Path + '\edgegraph.db'
.\.venv\Scripts\python.exe scripts\restore_backup.py 7d0d3f9f-f4a9-4bf8-b5f8-7d8d6d5bd4ab --destination "$target" --services-stopped --confirm-destination "$target"
```

Replace the example ID with the verified backup ID you intend to restore. Ensure any separately started backend or writer is also stopped. The utility requires the exact resolved destination repeated as confirmation; refuses symbolic-link destinations and existing `-wal`/`-shm` sidecars; verifies checksums, SQLite integrity and schema; creates a `*.pre-restore-<id>.sqlite` safety copy of an existing destination; validates a temporary restored file; revokes restored login sessions; and only then atomically replaces the destination. It leaves the original database unchanged if validation fails. Do not remove WAL/SHM sidecars while services are running. If sidecars remain after a clean stop, checkpoint the database with SQLite tools before restoring, keeping a separate safety copy.

After restoration, start the app and sign in again. Confirm session and sensor counts, reports, model availability and graph metadata. The backup's model files are not installed automatically; only copy verified, trusted artifacts after a separate provenance review. Do not use this procedure to restore over an active service or to import an untrusted external archive.

## Migration protection and privacy

Before any version upgrade, make and verify a managed database backup and move a copy to an external drive. Test the migration on an isolated SQLite copy first. The application migration uses transactional schema changes and does not replace the database file; a failed migration reports an error. It may still change the original on the next successful app startup, so retain the pre-migration backup. `backend/.env`, `AUTH_SECRET`, SMTP passwords, virtual environments, `node_modules`, build caches and Git internals are excluded. Backup directories and downloads must be protected with local filesystem permissions and not committed or shared publicly.
