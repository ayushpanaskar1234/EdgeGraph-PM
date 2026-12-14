"""Bounded ordered queue; SQLite transactions run in one writer thread."""

import logging
import queue
import sqlite3
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.database.engine import SCHEMA_VERSION
from app.graph.config import GRAPH_VERSION
from app.graph.impact import propagate
from app.graph.engine import DependencyGraph
from app.models.database import EventRow, FeatureRow, ImpactRow, InferenceRow, NotificationRow, ReadingRow, SessionRow
from app.schemas.machine_learning import AnomalyEvent, AnomalyResult
from app.schemas.processing import FeatureWindow
from app.schemas.sensor import SensorRecord

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class WriteOperation:
    kind: str
    data: dict[str, Any]


class PersistenceWriter:
    def __init__(self, config: Settings, factory: sessionmaker[Session] | None, graph: DependencyGraph):
        self.config, self.factory, self.graph = config, factory, graph
        self.queue: queue.Queue[WriteOperation] = queue.Queue(maxsize=config.persistence_queue_capacity)
        self.thread: threading.Thread | None = None
        self.persisted_sensor_records = 0
        self.persisted_operations = 0
        self.failed_operations = 0
        self.dropped_records = 0
        self.write_batches = 0
        self.maximum_queue_depth = 0
        self.last_successful_write: str | None = None
        self.last_error: str | None = None
        self._lock = threading.Lock()
        self._stop = threading.Event()

    def start(self) -> None:
        if self.factory is None or self.thread is not None:
            return
        self.thread = threading.Thread(target=self._run, name="sqlite-writer", daemon=True)
        self.thread.start()

    def submit(self, kind: str, data: dict[str, Any]) -> bool:
        if self.factory is None:
            with self._lock:
                self.dropped_records += 1
                self.last_error = "Database unavailable; operation not saved"
            return False
        try:
            if kind == "sensor" and self.queue.qsize() >= self.config.persistence_sensor_limit:
                raise queue.Full
            self.queue.put_nowait(WriteOperation(kind, data))
            with self._lock:
                self.maximum_queue_depth = max(self.maximum_queue_depth, self.queue.qsize())
            return True
        except queue.Full:
            with self._lock:
                self.dropped_records += 1
                self.last_error = "Persistence queue full; operation not saved"
            logger.error("Persistence queue overflow: %s", kind)
            return False

    def sensor(self, record: SensorRecord) -> bool:
        return self.submit("sensor", record.model_dump(mode="json"))

    def feature(self, window: FeatureWindow) -> bool:
        return self.submit("feature", window.model_dump(mode="json"))

    def inference(self, result: AnomalyResult) -> bool:
        return self.submit("inference", result.model_dump(mode="json"))

    def anomaly_event(self, event: AnomalyEvent, snapshot: bool = False) -> bool:
        data = event.model_dump(mode="json")
        ok = self.submit("event", data)
        if ok and snapshot:
            entries = propagate(self.graph, event.machine_id) if event.status == "ACTIVE" else []
            self.submit("impact", {"snapshot_id": f"{event.event_id}:{event.status}", "event_id": event.event_id,
                "session_id": event.session_id, "source_machine_id": event.machine_id, "source": event.source.value,
                "graph_version": GRAPH_VERSION, "evaluated_at": datetime.now(timezone.utc).isoformat(),
                "impact_state": event.status, "payload": {"affected": entries,
                    "reason": event.resolution_reason, "historical": event.historical or event.status != "ACTIVE"}})
        return ok

    def _apply(self, session: Session, operation: WriteOperation) -> bool:
        d = operation.data
        if operation.kind == "session_start":
            if session.get(SessionRow, d["session_id"]) is None:
                session.add(SessionRow(**d))
        elif operation.kind == "session_end":
            row = session.get(SessionRow, d["session_id"])
            if row is None:
                raise ValueError("Session end has no start row")
            row.status, row.ended_at, row.termination_reason = d["status"], d["ended_at"], d["termination_reason"]
        elif operation.kind == "sensor":
            if session.get(ReadingRow, d["record_id"]) is None:
                session.add(ReadingRow(record_id=d["record_id"], session_id=d["session_id"], machine_id=d["machine_id"],
                    record_type=d["type"], source=d["source"], source_timestamp_ms=d["ts_ms"],
                    host_timestamp_utc=d["host_received_at"], ax_g=d.get("ax_g"), ay_g=d.get("ay_g"),
                    az_g=d.get("az_g"), temp_c=d.get("temp_c"), protocol_version=d["version"], scenario=d.get("scenario")))
                return True
        elif operation.kind == "feature":
            if session.get(FeatureRow, d["window_id"]) is None:
                quality = d["quality"]
                session.add(FeatureRow(window_id=d["window_id"], session_id=d["session_id"], machine_id=d["machine_id"],
                    source=d["source"], feature_schema_version=d["feature_schema_version"], start_ts_ms=d["start_ts_ms"],
                    end_ts_ms=d["end_ts_ms"], processed_at=d["processed_at"], status=d["status"], feature_ready=d["feature_ready"],
                    observed_rate_hz=quality["effective_rate_hz"], fft_rate_hz=quality["fft_rate_hz"],
                    sample_count=quality["sample_count"], resampled=quality["resampled"],
                    combined_dynamic_rms_g=d["combined_dynamic_rms_g"], temperature_c=d["temperature_c"], payload=d))
        elif operation.kind == "inference":
            key = f"{d['window_id']}:{d['model_version']}"
            if session.get(InferenceRow, key) is None:
                session.add(InferenceRow(inference_id=key, window_id=d["window_id"], session_id=d["session_id"],
                    machine_id=d["machine_id"], source=d["source"], model_id=d["model_id"], model_version=d["model_version"],
                    inferred_at=d["inferred_at"], classification=d["classification"],
                    decision_function_score=d["decision_function_score"], payload=d))
        elif operation.kind == "event":
            row = session.get(EventRow, d["event_id"])
            if row is None:
                session.add(EventRow(event_id=d["event_id"], session_id=d["session_id"], machine_id=d["machine_id"],
                    source=d["source"], status=d["status"], confirmed_at=d["confirmed_at"],
                    last_updated_at=d["last_updated_at"], payload=d))
            else:
                row.status, row.last_updated_at, row.payload = d["status"], d["last_updated_at"], d
        elif operation.kind == "impact":
            if session.get(ImpactRow, d["snapshot_id"]) is None:
                session.add(ImpactRow(**d))
        elif operation.kind == "notification":
            if session.get(NotificationRow, d["event_id"]) is None:
                session.add(NotificationRow(event_id=d["event_id"], session_id=d.get("session_id"),
                    event_type=d["event_type"], severity=d["severity"], source=d.get("source"),
                    status=d["status"], occurred_at=d["occurred_at"], payload=d))
        else:
            raise ValueError("Unsupported persistence operation")
        return False

    def _commit_batch(self, batch: list[WriteOperation]) -> None:
        if self.factory is None:
            return
        for attempt in range(3):
            try:
                with self.factory.begin() as session:
                    inserted_sensors = 0
                    for operation in batch:
                        inserted = self._apply(session, operation)
                        if operation.kind == "sensor" and inserted:
                            inserted_sensors += 1
                        session.flush()  # Parent rows are visible to later operations in this transaction.
                with self._lock:
                    self.persisted_operations += len(batch)
                    self.persisted_sensor_records += inserted_sensors
                    self.write_batches += 1
                    self.last_successful_write = datetime.now(timezone.utc).isoformat()
                return
            except OperationalError as exc:
                if "locked" in str(exc).lower() and attempt < 2:
                    time.sleep(.1 * (attempt + 1))
                    continue
                reason = type(exc).__name__
                break
            except Exception as exc:
                reason = type(exc).__name__
                break
        with self._lock:
            self.failed_operations += len(batch)
            self.last_error = f"Database write failed: {reason}"
        logger.error("Persistence batch failed; %d operations not saved: %s", len(batch), reason)

    def _run(self) -> None:
        while not self._stop.is_set() or not self.queue.empty():
            try:
                first = self.queue.get(timeout=self.config.persistence_flush_seconds)
            except queue.Empty:
                continue
            batch = [first]
            deadline = time.monotonic() + self.config.persistence_flush_seconds
            while len(batch) < self.config.persistence_batch_size:
                try:
                    if self._stop.is_set():
                        batch.append(self.queue.get_nowait())
                    else:
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            break
                        batch.append(self.queue.get(timeout=remaining))
                except queue.Empty:
                    break
            self._commit_batch(batch)
            for _ in batch:
                self.queue.task_done()

    def shutdown(self, timeout: float = 6.0) -> None:
        self._stop.set()
        thread = self.thread
        if thread:
            thread.join(timeout)
        if thread and thread.is_alive():
            with self._lock:
                self.last_error = f"Writer shutdown timed out with {self.queue.qsize()} pending operations"
        if not thread or not thread.is_alive():
            self.thread = None

    def status(self, available: bool, initialization_error: str | None) -> dict[str, Any]:
        with self._lock:
            pending = self.queue.qsize()
            return {"state": "UNAVAILABLE" if not available else "DEGRADED" if self.last_error or self.failed_operations or self.dropped_records else "AVAILABLE",
                    "available": available, "initialized": available, "schema_version": SCHEMA_VERSION if available else None,
                    "writer_running": bool(self.thread and self.thread.is_alive()), "pending_operations": pending,
                    "persisted_sensor_records": self.persisted_sensor_records, "persisted_operations": self.persisted_operations,
                    "failed_operations": self.failed_operations, "dropped_records": self.dropped_records,
                    "write_batches": self.write_batches, "maximum_queue_depth": self.maximum_queue_depth,
                    "last_successful_write": self.last_successful_write,
                    "last_error": initialization_error or self.last_error}
