"""Application-owned database state; live monitoring survives storage errors."""

import logging

from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.database.engine import create_database
from app.database.writer import PersistenceWriter
from app.graph.engine import DependencyGraph

logger = logging.getLogger(__name__)


class DatabaseRuntime:
    def __init__(self, config: Settings, graph: DependencyGraph):
        self.engine: Engine | None = None
        self.factory: sessionmaker[Session] | None = None
        self.error: str | None = None
        try:
            self.engine, self.factory = create_database(config, graph)
        except Exception as exc:
            self.error = f"Database initialization failed: {type(exc).__name__}"
            logger.exception("Database initialization failed")
        self.writer = PersistenceWriter(config, self.factory, graph)
        self.writer.start()

    def status(self) -> dict:
        return self.writer.status(self.factory is not None, self.error)

    def shutdown(self) -> None:
        self.writer.shutdown()
        if self.engine:
            self.engine.dispose()
