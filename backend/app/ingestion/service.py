"""Shared validation and bounded in-memory ingestion."""

import logging
import time
from collections.abc import Callable
from datetime import datetime, timezone
from threading import RLock
from typing import Any
from uuid import uuid4

from pydantic import ValidationError

from app.core.config import Settings
from app.ingestion.buffer import SessionBuffer
from app.schemas.sensor import (
    DataSource, Freshness, SensorRecord, TemperatureRecord, VibrationRecord,
    sensor_input_adapter,
)

logger = logging.getLogger(__name__)


class IngestionService:
    def __init__(
        self,
        config: Settings,
        *,
        monotonic: Callable[[], float] = time.monotonic,
        utc_now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        on_accepted: Callable[[SensorRecord], bool] | None = None,
    ) -> None:
        self.config = config
        self._monotonic = monotonic
        self._utc_now = utc_now
        self._on_accepted = on_accepted
        self._lock = RLock()
        self._buffer = SessionBuffer(config.vibration_buffer_size, config.temperature_buffer_size, config.retained_sessions)
        self._updated: dict[tuple[str, str], float] = {}
        self.accepted_count = 0
        self.rejected_count = 0
        self.last_rejection: str | None = None

    def begin_session(self, session_id: str, source: DataSource) -> None:
        with self._lock:
            self._buffer.begin(session_id, source)
            # Old freshness timestamps can be dropped even when sessions are retained.
            self._updated = {key: value for key, value in self._updated.items() if self._buffer.source_for(key[0]) is not None}

    def ingest(self, payload: dict[str, Any]) -> bool:
        """Reject malformed readings without polluting latest valid data."""
        try:
            reading = sensor_input_adapter.validate_python(payload)
            if reading.machine_id != "M01":
                raise ValueError("unknown machine_id")
            if reading.type == "vibration":
                if any(abs(value) > self.config.acceleration_limit_g for value in (reading.ax_g, reading.ay_g, reading.az_g)):
                    raise ValueError("acceleration outside configured range")
            elif not self.config.temperature_min_c <= reading.temp_c <= self.config.temperature_max_c:
                raise ValueError("temperature outside configured range")
            with self._lock:
                if self._buffer.source_for(reading.session_id) != reading.source:
                    raise ValueError("unknown session or source mismatch")
                host_time = self._utc_now()
                if host_time.tzinfo is None or host_time.utcoffset() is None:
                    raise ValueError("host clock must return UTC-aware time")
                values = reading.model_dump()
                values.update(record_id=str(uuid4()), host_received_at=host_time.astimezone(timezone.utc))
                record: SensorRecord = VibrationRecord(**values) if reading.type == "vibration" else TemperatureRecord(**values)
                self._buffer.append(record)
                self._updated[(reading.session_id, reading.type)] = self._monotonic()
                self.accepted_count += 1
            if self._on_accepted:
                try:
                    self._on_accepted(record)
                except Exception:
                    logger.exception("Persistence submission failed after accepted ingestion")
            return True
        except (ValidationError, ValueError, TypeError) as exc:
            with self._lock:
                self.rejected_count += 1
                self.last_rejection = str(exc).splitlines()[0]
            logger.warning("Rejected sensor record: %s", self.last_rejection)
            return False

    def latest(self, session_id: str | None, record_type: str) -> SensorRecord | None:
        with self._lock:
            return self._buffer.latest(session_id, record_type)

    def history(self, session_id: str | None, record_type: str, limit: int) -> list[SensorRecord]:
        with self._lock:
            return self._buffer.history(session_id, record_type, limit)

    def source_for(self, session_id: str | None) -> DataSource | None:
        with self._lock:
            return self._buffer.source_for(session_id or "")

    def freshness(self, session_id: str | None, record_type: str) -> Freshness:
        with self._lock:
            updated = self._updated.get((session_id or "", record_type))
            if updated is None:
                return Freshness.NO_DATA
            threshold = self.config.vibration_stale_seconds if record_type == "vibration" else self.config.temperature_stale_seconds
            return Freshness.STALE if self._monotonic() - updated > threshold else Freshness.FRESH
