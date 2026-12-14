"""Explicit, session-scoped safety and state gate for experimental physical inference."""

from datetime import datetime, timezone
from threading import RLock
from typing import Literal

import numpy as np
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker, Session

from app.machine_learning.model_store import PhysicalModelStore
from app.machine_learning.physical_vibration import vibration_vector
from app.models.database import OperatingStateRow
from app.schemas.machine_learning import ModelState
from app.schemas.processing import FeatureWindow, ProcessingState
from app.schemas.sensor import DataSource, Freshness
from app.services.acquisition import AcquisitionManager
from app.services.physical_dataset import state_for_window


class HardwareVerification(BaseModel):
    """Values checked and entered by the user; never inferred from sensor readings."""

    motor_rated_min_v: float = Field(gt=0, le=24)
    motor_rated_max_v: float = Field(gt=0, le=24)
    measured_supply_v: float = Field(gt=0, le=24)
    motor_max_current_a: float = Field(gt=0, le=20)
    power_connection_type: Literal["DIRECT_BATTERY", "RATED_SWITCH", "MOTOR_DRIVER"]
    switch_or_driver_rating_a: float | None = Field(default=None, gt=0, le=50)
    battery_holder_checked: bool = False
    battery_wiring_checked: bool = False
    battery_current_compatible: bool = False
    electrical_protection_checked: bool = False
    electrical_protection_description: str | None = None
    current_evidence: str = Field(min_length=8, max_length=200)
    measured_supply_instrument: str = Field(min_length=3, max_length=100)
    motor_securely_fixed: Literal[True]
    sensor_mounting_checked: Literal[True]
    wiring_insulated: Literal[True]
    supply_independent_of_esp32_usb: Literal[True]
    user_confirms_checks: Literal[True]

    @model_validator(mode="after")
    def check_ratings(self) -> "HardwareVerification":
        values = (self.motor_rated_min_v, self.motor_rated_max_v, self.measured_supply_v,
                  self.motor_max_current_a)
        if not all(np.isfinite(value) for value in values):
            raise ValueError("Electrical measurements and ratings must be finite")
        if not self.motor_rated_min_v <= self.measured_supply_v <= self.motor_rated_max_v:
            raise ValueError("Measured supply must be inside the motor's verified voltage range")
        if self.power_connection_type == "DIRECT_BATTERY":
            if not all((self.battery_holder_checked, self.battery_wiring_checked,
                        self.battery_current_compatible, self.electrical_protection_checked)):
                raise ValueError("Direct battery connection requires holder, wiring, current compatibility and electrical protection checks")
            if not self.electrical_protection_description or len(self.electrical_protection_description.strip()) < 8:
                raise ValueError("Describe the verified electrical protection for the direct battery connection")
        elif self.switch_or_driver_rating_a is None:
            raise ValueError("Switch or driver current rating is required for the selected connection")
        elif not np.isfinite(self.switch_or_driver_rating_a) or self.switch_or_driver_rating_a < self.motor_max_current_a:
            raise ValueError("Switch or driver current rating must cover documented motor maximum current")
        return self


class PhysicalLiveGate:
    def __init__(self, acquisition: AcquisitionManager, model_store: PhysicalModelStore,
                 factory: sessionmaker[Session] | None):
        self.acquisition, self.store, self.factory = acquisition, model_store, factory
        self._lock = RLock()
        self.verification: HardwareVerification | None = None
        self.verified_session: str | None = None
        self.verified_boot: str | None = None
        self.checked_at: str | None = None
        self.enabled_session: str | None = None

    def annotations(self, session_id: str) -> list[dict]:
        if self.factory is None:
            return []
        with self.factory() as db:
            return [{"state": row.state, "effective_ts_ms": row.effective_ts_ms,
                     "annotated_at_utc": row.annotated_at_utc}
                    for row in db.scalars(select(OperatingStateRow).where(
                        OperatingStateRow.session_id == session_id).order_by(
                        OperatingStateRow.effective_ts_ms, OperatingStateRow.annotated_at_utc))]

    def current_state(self, session_id: str | None) -> str:
        rows = self.annotations(session_id) if session_id else []
        return rows[-1]["state"] if rows else "UNKNOWN"

    def record_verification(self, evidence: HardwareVerification) -> dict:
        manager = self.acquisition
        if (manager.active_source != DataSource.LIVE_HARDWARE or not manager.hardware.running or
                not manager.hardware.info or not manager.session_id):
            raise ValueError("Connect and identify the physical device before recording setup checks")
        with self._lock:
            self.verification = evidence
            self.verified_session = manager.session_id
            self.verified_boot = manager.hardware.info.boot_id
            self.checked_at = datetime.now(timezone.utc).isoformat()
            self.enabled_session = None
        return self.status()

    def reason(self, session_id: str | None = None, require_mode: bool = True) -> str | None:
        manager = self.acquisition
        session_id = session_id or manager.session_id
        if manager.active_source != DataSource.LIVE_HARDWARE or not manager.hardware.running or not session_id:
            return "No connected LIVE_HARDWARE session"
        info = manager.hardware.info
        if not info or not info.adxl345_ok or not info.temperature_sensor_ok:
            return "ESP32 sensor device is not identified and healthy"
        if info.firmware_version != "0.2.0" or info.temperature_sensor != "NTC_THERMISTOR":
            return "Physical model requires firmware 0.2.0 with ADXL345 and NTC metadata"
        if self.store.state != ModelState.READY or self.store.model is None:
            return self.store.reason or "Compatible physical model is unavailable"
        if (self.verification is None or self.verified_session != session_id or
                self.verified_boot != info.boot_id):
            return "Motor electrical ratings, measured supply, fixed mounting and wiring checks have not been confirmed for this session"
        if require_mode and self.enabled_session != session_id:
            return "Experimental live physical inference is disabled"
        state = self.current_state(session_id)
        if state != "STEADY_RUNNING":
            return f"Operating state {state} is not STEADY_RUNNING"
        if manager.ingestion.freshness(session_id, "vibration") != Freshness.FRESH:
            return "Physical vibration data is not fresh"
        return None

    def set_enabled(self, enabled: bool) -> dict:
        if not enabled:
            with self._lock:
                self.enabled_session = None
            return self.status()
        reason = self.reason(require_mode=False)
        if reason:
            raise ValueError(reason)
        with self._lock:
            self.enabled_session = self.acquisition.session_id
        return self.status()

    def check_window(self, window: FeatureWindow) -> tuple[np.ndarray | None, str | None]:
        reason = self.reason(window.session_id)
        if reason:
            return None, reason
        manager = self.acquisition
        if (window.source != DataSource.LIVE_HARDWARE or window.session_id != manager.session_id or
                window.machine_id != "M01" or window.scenario is not None):
            return None, "Physical feature source or session mismatch"
        if window.status != ProcessingState.READY:
            return None, window.reason or "Physical vibration window is not READY"
        state, crossing = state_for_window(window.start_ts_ms, window.end_ts_ms,
                                           self.annotations(window.session_id))
        if crossing:
            return None, "Feature window crosses an operating-state transition"
        if state != "STEADY_RUNNING":
            return None, f"Feature window is {state}, not STEADY_RUNNING"
        try:
            vector = vibration_vector(window, window.session_id, window.machine_id,
                                      float(manager.hardware.info.vibration_target_hz))
        except ValueError as exc:
            return None, str(exc)
        return vector, None

    def status(self) -> dict:
        session_id = self.acquisition.session_id
        connected = self.acquisition.active_source == DataSource.LIVE_HARDWARE and self.acquisition.hardware.running
        enabled = connected and self.enabled_session == session_id and session_id is not None
        return {"enabled": enabled, "verification_status": "USER_CONFIRMED" if self.verification and
                connected and self.verified_session == session_id and self.verified_boot ==
                getattr(self.acquisition.hardware.info, "boot_id", None) else "UNVERIFIED",
                "checked_at": self.checked_at if self.verified_session == session_id else None,
                "session_id": session_id, "operating_state": self.current_state(session_id),
                "reason": self.reason(session_id, require_mode=enabled),
                "limitations": "User-entered setup checks are not independently measured by this application"}
