"""SQLite initialization, compatibility check, and static graph metadata."""

from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import create_engine, event, inspect, select, update, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.graph.config import GRAPH_VERSION
from app.graph.engine import DependencyGraph
from app.models.database import (Base, EdgeRow, EventRow, MachineRow, NotificationRow, OperatingStateRow,
                                 PhysicalSessionRow, SchemaVersion, SessionRow, TemperatureReferenceRow)

SCHEMA_VERSION = 6
V2_TABLES = {PhysicalSessionRow.__tablename__, OperatingStateRow.__tablename__, TemperatureReferenceRow.__tablename__}
ADDED_TABLES = V2_TABLES | {NotificationRow.__tablename__}
AUTH_TABLES = {"auth_users", "auth_otp_challenges", "auth_sessions", "security_audit_logs"}
RATE_TABLE = "auth_rate_limits"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def create_database(config: Settings, graph: DependencyGraph) -> tuple[Engine, sessionmaker[Session]]:
    path = Path(config.database_path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(f"sqlite:///{path.as_posix()}", connect_args={"timeout": 5}, future=True)

    @event.listens_for(engine, "connect")
    def configure_sqlite(connection, _record):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.close()

    factory = sessionmaker(engine, expire_on_commit=False)
    try:
        existing = set(inspect(engine).get_table_names())
        if existing and "schema_version" not in existing:
            raise RuntimeError("Existing database has no recognized schema version")
        if existing:
            with factory() as session:
                version = session.scalar(select(SchemaVersion.version))
                added = (ADDED_TABLES | AUTH_TABLES | {RATE_TABLE} if version == 1 else
                         {NotificationRow.__tablename__} | AUTH_TABLES | {RATE_TABLE} if version == 2 else
                         AUTH_TABLES | {RATE_TABLE} if version == 3 else
                         {RATE_TABLE} if version in (4, 5) else set())
                required = set(Base.metadata.tables) - added
                if version not in (1, 2, 3, 4, 5, SCHEMA_VERSION) or not required.issubset(existing):
                    raise RuntimeError(f"Incompatible database schema version: {version}")
            if version in (1, 2, 3, 4, 5):
                with engine.begin() as connection:
                    for name in sorted(added):
                        Base.metadata.tables[name].create(connection, checkfirst=True)
                    if version == 4:
                        for column in ("username VARCHAR(80)", "password_hash VARCHAR(255)",
                                       "auth_method VARCHAR(32) NOT NULL DEFAULT 'EMAIL_OTP'",
                                       "email_verified BOOLEAN NOT NULL DEFAULT 1"):
                            connection.execute(text(f"ALTER TABLE auth_users ADD COLUMN {column}"))
                        connection.execute(text("CREATE UNIQUE INDEX ix_auth_users_username ON auth_users(username)"))
                        connection.execute(text("ALTER TABLE auth_otp_challenges ADD COLUMN email VARCHAR(254)"))
                        connection.execute(text("CREATE INDEX ix_auth_otp_challenges_email ON auth_otp_challenges(email)"))
                        connection.execute(text("UPDATE auth_users SET role='VIEWER' WHERE role IN ('ENGINEER','OPERATOR')"))
                        connection.execute(text("UPDATE auth_users SET auth_method='LEGACY_ADMIN_PENDING' WHERE role='ADMIN'"))
                        connection.execute(text("UPDATE auth_sessions SET revoked=1 WHERE user_id IN (SELECT user_id FROM auth_users WHERE role='ADMIN')"))
                    connection.execute(update(SchemaVersion).values(version=SCHEMA_VERSION))
        else:
            Base.metadata.create_all(engine)
        with factory.begin() as session:
            if not existing:
                session.add(SchemaVersion(version=SCHEMA_VERSION))
            for machine in graph.machines.values():
                row = session.get(MachineRow, machine.machine_id)
                expected = (machine.name, machine.category, machine.machine_type, machine.monitoring_capability)
                if row is None:
                    session.add(MachineRow(machine_id=machine.machine_id, name=machine.name, category=machine.category,
                                           machine_type=machine.machine_type, monitoring_capability=machine.monitoring_capability))
                elif (row.name, row.category, row.machine_type, row.monitoring_capability) != expected:
                    raise RuntimeError("Stored machine metadata conflicts with graph configuration")
            session.flush()
            stored = {(row.source_machine_id, row.target_machine_id): row.dependency_weight
                      for row in session.scalars(select(EdgeRow).where(EdgeRow.graph_version == GRAPH_VERSION))}
            expected_edges = {(edge.source, edge.target): edge.weight for edge in graph.edges()}
            if stored and stored != expected_edges:
                raise RuntimeError("Stored graph edges conflict with configuration")
            if not stored:
                for edge in graph.edges():
                    session.add(EdgeRow(source_machine_id=edge.source, target_machine_id=edge.target,
                                        dependency_weight=edge.weight, graph_version=GRAPH_VERSION))
            now = utc_now()
            session.execute(update(SessionRow).where(SessionRow.status == "RUNNING")
                            .values(status="INTERRUPTED", ended_at=now, termination_reason="Process restart; exact end time unknown"))
            for row in session.scalars(select(EventRow).where(EventRow.status == "ACTIVE")):
                row.status = "ENDED"
                row.last_updated_at = now
                row.payload = {**row.payload, "status": "ENDED", "last_updated_at": now,
                               "resolution_reason": "Process restart; event no longer current"}
        return engine, factory
    except Exception:
        engine.dispose()
        raise
