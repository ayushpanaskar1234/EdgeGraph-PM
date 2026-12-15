"""Back up the existing DB and test auth migration without touching the original."""
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.core.config import Settings
from app.database.engine import create_database
from app.graph.engine import DependencyGraph


def counts(db):
    names = [row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    return {name: db.execute(f'SELECT count(*) FROM "{name}"').fetchone()[0] for name in names if name != "schema_version"}


source = Settings().database_path
if not source.exists():
    raise SystemExit("No existing database to verify")
with tempfile.TemporaryDirectory() as directory:
    target = Path(directory) / "migration-copy.db"
    with closing(sqlite3.connect(source)) as original, closing(sqlite3.connect(target)) as copy:
        original.backup(copy)
        before = counts(copy)
    engine, factory = create_database(Settings(database_path=target), DependencyGraph())
    engine.dispose()
    with closing(sqlite3.connect(target)) as copy:
        after = counts(copy)
        version = copy.execute("SELECT version FROM schema_version").fetchone()[0]
    if version != 5 or any(after.get(name) != count for name, count in before.items()):
        raise SystemExit("Migration validation failed: previous row counts changed")
    print(f"PASS: schema v{version}; {len(before)} existing table counts preserved")
