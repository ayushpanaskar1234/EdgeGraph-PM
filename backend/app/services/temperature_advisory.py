"""Unique-sample hysteresis; no model classification or graph effects."""

from datetime import datetime, timezone
from threading import RLock
import math

from app.core.config import Settings
from app.schemas.sensor import DataSource, Freshness
from app.schemas.temperature_advisory import TemperatureAdvisory
from app.services.acquisition import AcquisitionManager


class TemperatureAdvisoryService:
    def __init__(self, acquisition: AcquisitionManager, config: Settings):
        self.acquisition = acquisition
        self.config = config
        self._lock = RLock()
        self._session: str | None = None
        self._last_record: str | None = None
        self._warning = False
        self._evaluated_at: datetime | None = None
        self._physical_warning_c: float | None = None
        self._physical_clear_c: float | None = None
        self._physical_enabled_session: str | None = None

    def physical_configuration(self) -> dict:
        session = self.acquisition.session_id
        return {"enabled": self._physical_enabled_session == session and self.acquisition.running and
                self.acquisition.ingestion.source_for(session) == DataSource.LIVE_HARDWARE and session is not None,
                "warning_threshold_c": self._physical_warning_c,
                "clear_threshold_c": self._physical_clear_c,
                "provenance": "EXPERIMENTAL — UNCALIBRATED TEMPERATURE"}

    def configure_physical(self, warning_c: float, clear_c: float, enabled: bool) -> dict:
        if not all(math.isfinite(value) for value in (warning_c, clear_c)) or clear_c >= warning_c:
            raise ValueError("Warning clearance temperature must be lower than warning temperature")
        manager = self.acquisition
        if enabled and (manager.active_source != DataSource.LIVE_HARDWARE or not manager.hardware.running or
                        manager.hardware.info is None or not manager.session_id):
            raise ValueError("Connect and identify an active physical device before enabling the advisory")
        with self._lock:
            self._physical_warning_c, self._physical_clear_c = warning_c, clear_c
            self._physical_enabled_session = manager.session_id if enabled else None
            self._warning, self._last_record, self._evaluated_at = False, None, None
        return self.physical_configuration()

    def latest(self) -> TemperatureAdvisory:
        manager = self.acquisition
        session = manager.session_id
        source = manager.ingestion.source_for(session)
        running = manager.running
        with self._lock:
            if session != self._session:
                self._session, self._last_record = session, None
                self._warning, self._evaluated_at = False, None
            if not running or not session:
                return TemperatureAdvisory(state="NOT_EVALUATED", session_id=session, source=source,
                                           reason="Acquisition stopped")
            if source == DataSource.LIVE_HARDWARE and self.physical_configuration()["enabled"]:
                common = dict(session_id=session, source=source,
                              warning_threshold_c=self._physical_warning_c,
                              clear_threshold_c=self._physical_clear_c,
                              configuration_provenance="EXPERIMENTAL — UNCALIBRATED TEMPERATURE")
                record = manager.ingestion.latest(session, "temperature")
                if record is None or not math.isfinite(record.temp_c):
                    return TemperatureAdvisory(state="NOT_EVALUATED", reason="No valid physical temperature reading", **common)
                if manager.ingestion.freshness(session, "temperature") != Freshness.FRESH:
                    return TemperatureAdvisory(state="STALE", reason="Physical temperature reading is stale", **common)
                if record.record_id != self._last_record:
                    self._last_record = record.record_id
                    if not self._warning and record.temp_c >= self._physical_warning_c:
                        self._warning = True
                    elif self._warning and record.temp_c < self._physical_clear_c:
                        self._warning = False
                    self._evaluated_at = datetime.now(timezone.utc)
                return TemperatureAdvisory(state="WARNING" if self._warning else "BELOW_THRESHOLD",
                    latest_temperature_c=record.temp_c, evaluated_at=self._evaluated_at,
                    suggested_inspection="Experimental uncalibrated temperature warning; inspect the setup and compare with a reference thermometer." if self._warning else None,
                    **common)
            if source != DataSource.SIMULATED:
                record = manager.ingestion.latest(session, "temperature")
                fresh = manager.ingestion.freshness(session, "temperature") == Freshness.FRESH
                return TemperatureAdvisory(state="NOT_CONFIGURED", session_id=session, source=source,
                                           latest_temperature_c=record.temp_c if record and fresh else None,
                                           evaluated_at=datetime.now(timezone.utc) if record and fresh else None,
                                           reason="No physical temperature threshold configured for this source")
            common = dict(session_id=session, source=source,
                          warning_threshold_c=self.config.simulated_temperature_warning_c,
                          clear_threshold_c=self.config.simulated_temperature_clear_c,
                          configuration_provenance="SYNTHETIC_DEMONSTRATION")
            record = manager.ingestion.latest(session, "temperature")
            if record is None:
                return TemperatureAdvisory(state="NOT_EVALUATED", reason="No temperature reading yet", **common)
            if manager.ingestion.freshness(session, "temperature") != Freshness.FRESH:
                return TemperatureAdvisory(state="STALE", latest_temperature_c=record.temp_c,
                                           evaluated_at=self._evaluated_at, reason="Temperature reading is stale", **common)
            if record.record_id != self._last_record:
                self._last_record = record.record_id
                if not self._warning and record.temp_c >= self.config.simulated_temperature_warning_c:
                    self._warning = True
                elif self._warning and record.temp_c < self.config.simulated_temperature_clear_c:
                    self._warning = False
                self._evaluated_at = datetime.now(timezone.utc)
            return TemperatureAdvisory(state="WARNING" if self._warning else "BELOW_THRESHOLD",
                                       latest_temperature_c=record.temp_c, evaluated_at=self._evaluated_at,
                                       suggested_inspection="Inspect the synthetic temperature trend and configured threshold." if self._warning else None,
                                       **common)
