"""Read-only, bounded playback of one saved sensor session.

The playback clock controls delivery only. Signal processing always receives the
original device timestamps, so changing speed cannot change FFT frequencies.
"""

import asyncio
import time
from collections import deque
from uuid import uuid4

import numpy as np
from fastapi import HTTPException
from sqlalchemy import func, or_, select

from app.graph.impact import propagate
from app.models.database import OperatingStateRow, PhysicalSessionRow, ReadingRow, SessionRow
from app.schemas.processing import ProcessingState
from app.schemas.sensor import DataSource, TemperatureRecord, VibrationRecord
from app.signal_processing.pipeline import process_window

SPEEDS = (0.5, 1, 2, 5, 10)


class ReplayService:
    def __init__(self, acquisition, factory, config, synthetic_store, physical_store, graph):
        self.acquisition, self.factory, self.config = acquisition, factory, config
        self.synthetic_store, self.physical_store, self.graph = synthetic_store, physical_store, graph
        self._lock = asyncio.Lock()
        self._task = None
        self._clear()

    def _clear(self):
        self.original_id = None
        self.playback_id = None
        self.original_source = None
        self.machine_id = None
        self.first_ms = self.last_ms = 0
        self.position_ms = 0
        self.speed = 1
        self.state = "STOPPED"
        self.reason = None
        self._anchor_clock = 0.0
        self._anchor_position = 0
        self._cursor = (-1, "")
        self._vibration = deque(maxlen=min(self.config.vibration_buffer_size, 6000))
        self._temperature = deque(maxlen=min(self.config.temperature_buffer_size, 300))
        self._annotations = []
        self._scenario = None
        self.feature = self.fft = self.assessment = None
        self.impact = []
        self._last_window_end = None
        self._anomaly_run = self._normal_run = 0
        self._confirmed = False
        self.delivered = 0
        self.target_rate_hz = None
        self.candidate_normal = None

    def detail(self, session_id):
        if self.factory is None:
            raise HTTPException(503, "Saved session database is unavailable")
        with self.factory() as db:
            row = db.get(SessionRow, session_id)
            if row is None:
                raise HTTPException(404, "Unknown saved session")
            if row.status == "RUNNING":
                raise HTTPException(409, "Recording is still active and cannot be replayed")
            if row.source not in ("SIMULATED", "LIVE_HARDWARE") or row.machine_id != "M01":
                raise HTTPException(422, "Recording source or machine is incompatible with replay")
            counts = {kind: db.scalar(select(func.count()).select_from(ReadingRow).where(
                ReadingRow.session_id == session_id, ReadingRow.record_type == kind)) or 0 for kind in ("vibration", "temperature")}
            first = db.scalar(select(func.min(ReadingRow.source_timestamp_ms)).where(ReadingRow.session_id == session_id))
            last = db.scalar(select(func.max(ReadingRow.source_timestamp_ms)).where(ReadingRow.session_id == session_id))
            physical = db.get(PhysicalSessionRow, session_id)
            annotations = list(db.scalars(select(OperatingStateRow).where(OperatingStateRow.session_id == session_id)
                .order_by(OperatingStateRow.effective_ts_ms, OperatingStateRow.annotated_at_utc)))
            if not counts["vibration"] or first is None or last is None or last <= first:
                raise HTTPException(422, "Recording has no usable vibration duration")
            return {"session_id": session_id, "original_source": row.source, "machine_id": row.machine_id,
                "started_at": row.started_at, "ended_at": row.ended_at, "status": row.status,
                "duration_ms": last - first, "first_ts_ms": first, "last_ts_ms": last,
                "vibration_count": counts["vibration"], "temperature_count": counts["temperature"],
                "initial_scenario": row.initial_scenario,
                "sampling_configuration": (physical.sensor_config or {}) if physical else {"target_vibration_hz": self.config.vibration_hz,
                    "target_temperature_hz": self.config.temperature_hz, "source": "SIMULATED"},
                "calibration_status": physical.calibration_status if physical else "NOT_APPLICABLE",
                "temperature_sensor": physical.temperature_sensor if physical else None,
                "candidate_normal": physical.candidate_normal if physical else None,
                "model": "SYNTHETIC_DEMONSTRATION" if row.source == "SIMULATED" else "EXPERIMENTAL_PHYSICAL_VIBRATION",
                "annotations": [{"state": a.state, "effective_ts_ms": a.effective_ts_ms, "note": a.note} for a in annotations]}

    def _reset_analysis(self):
        self._vibration.clear(); self._temperature.clear()
        self.feature = self.fft = self.assessment = None
        self.impact = []
        self._last_window_end = None
        self._anomaly_run = self._normal_run = 0
        self._confirmed = False
        self._scenario = None

    async def select(self, session_id):
        detail = self.detail(session_id)
        async with self._lock:
            if self.acquisition.simulation.running or self.acquisition.hardware.running:
                raise HTTPException(409, "Stop current acquisition before selecting replay")
            if self.state in ("PLAYING", "PAUSED"):
                raise HTTPException(409, "Stop current replay before selecting another recording")
            self._clear()
            self.original_id = session_id
            self.acquisition.selected_source = DataSource.REPLAYED
            self.playback_id = str(uuid4())
            self.original_source = detail["original_source"]
            self.machine_id = detail["machine_id"]
            self.first_ms, self.last_ms = detail["first_ts_ms"], detail["last_ts_ms"]
            self.position_ms = self.first_ms
            self._annotations = detail["annotations"]
            self.target_rate_hz = detail["sampling_configuration"].get("vibration_target_hz") or self.config.vibration_hz
            self.candidate_normal = detail["candidate_normal"]
            self.state = "READY"
            return self.status()

    async def command(self, action, *, position_ms=None, speed=None):
        async with self._lock:
            if self.original_id is None:
                raise HTTPException(409, "Select a saved session first")
            if action == "speed":
                if speed not in SPEEDS:
                    raise HTTPException(422, "Unsupported replay speed")
                if self.state == "PLAYING":
                    self.position_ms = min(self.last_ms, self._clock_position())
                self.speed = speed
                self._anchor_position, self._anchor_clock = self.position_ms, time.monotonic()
            elif action in ("seek", "restart"):
                target = self.first_ms if action == "restart" else position_ms
                if target is None or not self.first_ms <= target <= self.last_ms:
                    raise HTTPException(422, "Seek position is outside the recording")
                self.position_ms = target
                self._cursor = (target - 1, "")
                self._reset_analysis()
                self._anchor_position, self._anchor_clock = target, time.monotonic()
                if self.state == "ENDED": self.state = "READY"
            elif action in ("play", "resume"):
                if self.acquisition.simulation.running or self.acquisition.hardware.running:
                    raise HTTPException(409, "Stop current acquisition before playing replay")
                if self.state not in ("READY", "PAUSED"):
                    raise HTTPException(409, "Replay is not ready to play or resume")
                self.state = "PLAYING"
                self._anchor_position, self._anchor_clock = self.position_ms, time.monotonic()
                if self._task is None or self._task.done():
                    self._task = asyncio.create_task(self._run())
            elif action == "pause":
                if self.state != "PLAYING": raise HTTPException(409, "Replay is not playing")
                self.position_ms = min(self.last_ms, self._clock_position())
                self.state = "PAUSED"
            elif action == "stop":
                self.state = "STOPPED"
                self._reset_analysis()
            else:
                raise HTTPException(422, "Unknown replay command")
            return self.status()

    def _clock_position(self):
        return self._anchor_position + int((time.monotonic() - self._anchor_clock) * 1000 * self.speed)

    async def _run(self):
        while self.state == "PLAYING":
            try:
                async with self._lock:
                    if self.state != "PLAYING": break
                    target = min(self.last_ms, self._clock_position())
                    with self.factory() as db:
                        rows = list(db.scalars(select(ReadingRow).where(ReadingRow.session_id == self.original_id,
                            or_(ReadingRow.source_timestamp_ms > self._cursor[0],
                                (ReadingRow.source_timestamp_ms == self._cursor[0]) & (ReadingRow.record_id > self._cursor[1])),
                            ReadingRow.source_timestamp_ms <= target).order_by(
                                ReadingRow.source_timestamp_ms, ReadingRow.record_id).limit(256)))
                    for row in rows:
                        self._deliver(row)
                    if rows:
                        await asyncio.to_thread(self._process)
                    if len(rows) < 256:
                        self.position_ms = target
                        if target >= self.last_ms:
                            self.state = "ENDED"
                            self._confirmed = False; self.impact = []
                    # A full batch is drained on the next tick; position never advances past undelivered rows.
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.state, self.reason = "ERROR", f"Replay interrupted: {type(exc).__name__}"
                self._reset_analysis()
                break
            await asyncio.sleep(0.05)

    def _deliver(self, row):
        self._cursor = row.source_timestamp_ms, row.record_id
        if row.source != self.original_source or row.machine_id != self.machine_id:
            return
        values = dict(version=row.protocol_version, machine_id=row.machine_id,
            session_id=self.playback_id, source=DataSource.REPLAYED,
            ts_ms=row.source_timestamp_ms, scenario=None, record_id=row.record_id,
            host_received_at=row.host_timestamp_utc)
        try:
            if row.record_type == "vibration":
                record = VibrationRecord(**values, type="vibration", ax_g=row.ax_g, ay_g=row.ay_g, az_g=row.az_g)
                if self.original_source == "SIMULATED" and row.scenario != self._scenario:
                    self._reset_analysis()
                    self._scenario = row.scenario
                self._vibration.append(record)
            else:
                record = TemperatureRecord(**values, type="temperature", temp_c=row.temp_c)
                self._temperature.append(record)
            self.delivered += 1
        except ValueError:
            pass  # A malformed historical row is skipped, never rewritten.

    def operating_state(self, timestamp=None):
        target = self.position_ms if timestamp is None else timestamp
        return next((row["state"] for row in reversed(self._annotations) if row["effective_ts_ms"] <= target), "UNKNOWN")

    def _process(self):
        if not self._vibration:
            return
        if self._last_window_end is not None and self._vibration[-1].ts_ms - self._last_window_end < 1000:
            return
        target_rate = self.target_rate_hz
        window, fft = process_window(list(self._vibration), list(self._temperature), self.config, target_rate_hz=target_rate)
        if window is None or window.end_ts_ms == self._last_window_end:
            return
        self._last_window_end = window.end_ts_ms
        self.feature, self.fft = window, fft
        self.assessment = {"state": "UNAVAILABLE", "reason": window.reason or "Waiting for sufficient original-time data",
            "provenance": "REPLAY_DERIVED", "historical": True}
        if window.status != ProcessingState.READY:
            self._anomaly_run = self._normal_run = 0
            self._confirmed = False; self.impact = []
            return
        if self.original_source == "LIVE_HARDWARE":
            if self.candidate_normal is not True:
                self.assessment["reason"] = "Recorded physical session lacks confirmed candidate-normal metadata"
                self._anomaly_run = self._normal_run = 0; self._confirmed = False; self.impact = []
                return
            if (self.operating_state(window.start_ts_ms) != "STEADY_RUNNING" or
                self.operating_state(window.end_ts_ms) != "STEADY_RUNNING" or
                any(window.start_ts_ms < a["effective_ts_ms"] <= window.end_ts_ms and a["state"] != "STEADY_RUNNING" for a in self._annotations)):
                self.assessment["reason"] = "Window is not wholly within recorded STEADY_RUNNING state"
                self._anomaly_run = self._normal_run = 0
                self._confirmed = False; self.impact = []
                return
            store = self.physical_store
            values = window.model_feature_values[:9] if window.model_feature_values else None
            model_id = "EXPERIMENTAL_PHYSICAL_VIBRATION"
            model_version = "physical-vibration-1"
        else:
            if self._scenario not in ("NORMAL", "ABNORMAL_VIBRATION", "ELEVATED_TEMPERATURE"):
                self.assessment["reason"] = "Recorded simulation scenario is unavailable"
                self._anomaly_run = self._normal_run = 0; self._confirmed = False; self.impact = []
                return
            store = self.synthetic_store
            values = window.model_feature_values
            model_id = "SYNTHETIC_DEMONSTRATION"
            model_version = store.metadata.model_version if store.metadata else None
        if store.model is None or not values or any(value is None for value in values):
            self.assessment["reason"] = "Compatible model or required features unavailable"
            self._anomaly_run = self._normal_run = 0
            self._confirmed = False; self.impact = []
            return
        vector = np.asarray([values], dtype=float)
        prediction = int(store.model.predict(vector)[0])
        score = float(store.model.decision_function(vector)[0])
        if prediction == -1:
            self._anomaly_run += 1; self._normal_run = 0
            if self._anomaly_run >= 2: self._confirmed = True
        else:
            self._anomaly_run = 0
            if self._confirmed:
                self._normal_run += 1
                if self._normal_run >= 3: self._confirmed = False; self._normal_run = 0
        self.impact = propagate(self.graph, "M01") if self._confirmed else []
        self.assessment = {"state": "READY", "classification": "ANOMALY" if prediction == -1 else "NORMAL",
            "decision_score": score, "model_id": model_id, "model_version": model_version, "provenance": "REPLAY_DERIVED",
            "historical": True, "confirmed": self._confirmed, "reason": None}

    def status(self):
        return {"source": "REPLAYED" if self.original_id else None, "original_session_id": self.original_id,
            "playback_id": self.playback_id, "original_source": self.original_source,
            "state": self.state, "reason": self.reason, "speed": self.speed,
            "position_ms": self.position_ms, "elapsed_ms": max(0, self.position_ms - self.first_ms),
            "duration_ms": max(0, self.last_ms - self.first_ms), "recorded_operating_state": self.operating_state(),
            "delivered_readings": self.delivered, "analysis_state": self.feature.status.value if self.feature else "WAITING_FOR_DATA",
            "feature": self.feature.model_dump(mode="json") if self.feature else None,
            "fft": self.fft.model_dump(mode="json") if self.fft else None,
            "assessment": self.assessment, "impact": self.impact,
            "vibration": [r.model_dump(mode="json") for r in list(self._vibration)[-200:]],
            "temperature": [r.model_dump(mode="json") for r in list(self._temperature)[-60:]]}

    def latest_record(self, record_type):
        buffer = self._vibration if record_type == "vibration" else self._temperature
        return buffer[-1] if buffer else None

    def history_records(self, record_type, limit):
        buffer = self._vibration if record_type == "vibration" else self._temperature
        return list(buffer)[-limit:]

    async def shutdown(self):
        self.state = "STOPPED"
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
        self._reset_analysis()
