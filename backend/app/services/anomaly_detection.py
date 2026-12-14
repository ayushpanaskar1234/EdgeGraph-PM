"""Single-consumer inference and bounded in-memory anomaly events."""

import asyncio
from collections import deque
from datetime import datetime, timezone
from threading import RLock
from uuid import uuid4
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.database.writer import PersistenceWriter

from app.core.config import Settings
from app.machine_learning.explanations import describe
from app.machine_learning.feature_vector import extract_vector
from app.machine_learning.model_store import ModelStore, PhysicalModelStore
from app.machine_learning.physical_vibration import PHYSICAL_VIBRATION_SCHEMA
from app.schemas.machine_learning import (
    AlertsResponse, AnomalyEvent, AnomalyHistory, AnomalyLatest, AnomalyResult, EvaluationState, ModelState,
)
from app.schemas.processing import FeatureWindow, ProcessingState
from app.schemas.sensor import DataSource, Freshness
from app.services.acquisition import AcquisitionManager
from app.services.physical_live_gate import PhysicalLiveGate
import math


class AnomalyDetectionService:
    def __init__(self, acquisition: AcquisitionManager, model_store: ModelStore, config: Settings,
                 writer: "PersistenceWriter | None" = None,
                 physical_store: PhysicalModelStore | None = None,
                 physical_gate: PhysicalLiveGate | None = None):
        self.acquisition, self.store, self.config = acquisition, model_store, config
        self.physical_store, self.physical_gate = physical_store, physical_gate
        self.writer = writer
        self._lock = RLock()
        self._results: deque[AnomalyResult] = deque(maxlen=config.ml_result_history_size)
        self._events: deque[AnomalyEvent] = deque(maxlen=config.ml_event_history_size)
        self._seen: deque[tuple[str, str]] = deque(maxlen=config.ml_result_history_size)
        self._session: str | None = None
        self._model_identity: tuple[str, str] | None = None
        self._anomalies = 0
        self._normals = 0
        self._first_anomaly_at: datetime | None = None
        self._active_event: AnomalyEvent | None = None
        self._state = EvaluationState.NOT_EVALUATED
        self._reason: str | None = "Acquisition stopped"

    def _end_event(self, reason: str) -> None:
        if self._active_event:
            self._active_event.status = "ENDED"
            self._active_event.resolution_reason = reason
            self._active_event.last_updated_at = datetime.now(timezone.utc)
            if self.writer:
                self.writer.anomaly_event(self._active_event, snapshot=True)
            self._active_event = None
        self._reset_counters()

    def _reset_counters(self) -> None:
        self._anomalies = self._normals = 0
        self._first_anomaly_at = None

    def unavailable(self, state: EvaluationState, reason: str, end_event: bool = False) -> None:
        with self._lock:
            if end_event or self._active_event is not None or state in (EvaluationState.NOT_EVALUATED, EvaluationState.STALE,
                         EvaluationState.MODEL_UNAVAILABLE, EvaluationState.INCOMPATIBLE_SOURCE, EvaluationState.ERROR):
                self._end_event(reason)
            elif state in (EvaluationState.WAITING_FOR_DATA, EvaluationState.INVALID_FEATURES):
                self._reset_counters()
            self._state, self._reason = state, reason

    async def consume(self, window: FeatureWindow) -> None:
        with self._lock:
            if window.session_id != self._session:
                self._end_event("Acquisition session changed")
                self._session = window.session_id
            physical = window.source == DataSource.LIVE_HARDWARE
            if physical:
                if self.physical_store is None or self.physical_gate is None:
                    self.unavailable(EvaluationState.MODEL_UNAVAILABLE, "Physical inference service unavailable", end_event=True)
                    return
                vector, reason = self.physical_gate.check_window(window)
                if reason:
                    state = EvaluationState.INVALID_FEATURES if window.status != ProcessingState.READY or reason in (
                        "invalid_sampling", "missing_vibration_features", "nonfinite_vibration_features",
                        "invalid_vibration_features", "stored_feature_mismatch", "incompatible_stored_schema") else EvaluationState.NOT_EVALUATED
                    self.unavailable(state, reason, end_event=True)
                    return
                model = self.physical_store.model
                model_id, model_version = "EXPERIMENTAL_PHYSICAL_VIBRATION", PHYSICAL_VIBRATION_SCHEMA
                provenance = "EXPERIMENTAL_PHYSICAL_VIBRATION"
                deviations, action = [], "Review physical vibration and mounting; experimental model only"
            elif window.source == DataSource.SIMULATED:
                if window.status != ProcessingState.READY or not window.feature_ready:
                    self.unavailable(EvaluationState.INVALID_FEATURES, window.reason or "Feature window is not ready")
                    return
                if self.store.state != ModelState.READY or self.store.model is None or self.store.metadata is None:
                    self.unavailable(EvaluationState.MODEL_UNAVAILABLE, self.store.reason or "Model unavailable")
                    return
                try:
                    vector = extract_vector(window)
                except ValueError as exc:
                    self.unavailable(EvaluationState.INVALID_FEATURES, str(exc))
                    return
                model = self.store.model
                model_id, model_version = self.store.metadata.model_id, self.store.metadata.model_version
                provenance = "SYNTHETIC_DEMONSTRATION"
                deviations, action = describe(vector, self.store.metadata)
            else:
                self.unavailable(EvaluationState.INCOMPATIBLE_SOURCE, "No compatible model for this source")
                return
            identity = (model_id, model_version)
            if identity != self._model_identity:
                self._end_event("Applicable model changed")
                self._model_identity = identity
            key = (window.window_id, model_version)
            if key in self._seen:
                return
        try:
            prediction, score = await asyncio.to_thread(
                lambda: (int(model.predict(vector.reshape(1, -1))[0]), float(model.decision_function(vector.reshape(1, -1))[0])))
        except Exception as exc:
            self.unavailable(EvaluationState.ERROR, f"Model inference failed: {type(exc).__name__}")
            return
        if (not self.acquisition.running or self.acquisition.session_id != window.session_id or
            self.acquisition.ingestion.source_for(window.session_id) != window.source):
            return
        if self.acquisition.ingestion.freshness(window.session_id, "vibration") != Freshness.FRESH:
            self.unavailable(EvaluationState.STALE, "Vibration data became stale during inference")
            return
        if physical and self.physical_gate:
            _, reason = self.physical_gate.check_window(window)
            if reason:
                self.unavailable(EvaluationState.NOT_EVALUATED, reason, end_event=True)
                return
        if prediction not in (1, -1) or not math.isfinite(score):
            self.unavailable(EvaluationState.ERROR, "Unexpected model prediction")
            return
        now = datetime.now(timezone.utc)
        result = AnomalyResult(window_id=window.window_id, machine_id=window.machine_id, session_id=window.session_id,
            source=window.source, feature_schema_version=window.feature_schema_version, inferred_at=now,
            model_id=model_id, model_version=model_version, model_provenance=provenance,
            raw_prediction=prediction,
            classification="NORMAL" if prediction == 1 else "ANOMALY", decision_function_score=score,
            deviations=deviations, suggested_inspection=action if prediction == -1 else None)
        changed_event: AnomalyEvent | None = None
        snapshot_event = False
        with self._lock:
            if key in self._seen:
                return
            self._seen.append(key)
            self._state, self._reason = EvaluationState.READY, None
            if prediction == -1:
                self._anomalies += 1
                self._normals = 0
                self._first_anomaly_at = self._first_anomaly_at or now
                if self._active_event:
                    self._active_event.last_updated_at = now
                    self._active_event.latest_score = score
                    self._active_event.observed_issues = [d.feature for d in deviations]
                    self._active_event.suggested_inspection = action
                    result.event_status, result.event_id = "CONTINUING", self._active_event.event_id
                    changed_event = self._active_event
                elif self._anomalies >= self.config.ml_confirm_anomalies:
                    event = AnomalyEvent(event_id=str(uuid4()), machine_id=window.machine_id,
                        session_id=window.session_id, source=window.source,
                        first_detected_at=self._first_anomaly_at, confirmed_at=now, last_updated_at=now,
                        model_id=model_id, model_version=model_version,
                        model_provenance=provenance, status="ACTIVE",
                        latest_score=score, observed_issues=[d.feature for d in deviations], suggested_inspection=action)
                    self._events.append(event)
                    self._active_event = event
                    result.event_status, result.event_id = "CONFIRMED", event.event_id
                    changed_event, snapshot_event = event, True
                else:
                    result.event_status = "PENDING"
            else:
                self._anomalies = 0
                self._first_anomaly_at = None
                if self._active_event:
                    self._normals += 1
                    if self._normals >= self.config.ml_resolve_normals:
                        self._active_event.status = "RESOLVED"
                        self._active_event.resolved_at = now
                        self._active_event.last_updated_at = now
                        self._active_event.resolution_reason = "Three consecutive eligible normal predictions"
                        result.event_status, result.event_id = "RESOLVED", self._active_event.event_id
                        changed_event, snapshot_event = self._active_event, True
                        self._active_event = None
                        self._normals = 0
                else:
                    self._normals = 0
            self._results.append(result)
            if self.writer:
                self.writer.inference(result)
                if changed_event:
                    self.writer.anomaly_event(changed_event, snapshot=snapshot_event)

    def latest(self, processing_state: ProcessingState | None = None, current_window_id: str | None = None) -> AnomalyLatest:
        session = self.acquisition.session_id
        running = self.acquisition.running
        physical = self.acquisition.active_source == DataSource.LIVE_HARDWARE
        physical_reason = self.physical_gate.reason(session) if physical and self.physical_gate else None
        with self._lock:
            result = next((r for r in reversed(self._results) if r.session_id == session), None)
            if not running:
                state, condition, reason = EvaluationState.NOT_EVALUATED, "NOT_EVALUATED", "Acquisition stopped"
            elif self._session != session:
                state, condition, reason = EvaluationState.WAITING_FOR_DATA, "NOT_EVALUATED", "Awaiting a feature window for the active session"
            elif physical and physical_reason:
                state, condition, reason = EvaluationState.NOT_EVALUATED, "NOT_EVALUATED", physical_reason
            elif processing_state == ProcessingState.STALE:
                state, condition, reason = EvaluationState.STALE, "STALE", "Vibration data is stale"
            elif processing_state is not None and processing_state != ProcessingState.READY:
                state, condition, reason = EvaluationState.WAITING_FOR_DATA, "NOT_EVALUATED", f"Processing: {processing_state.value}"
            elif not physical and self.store.state != ModelState.READY:
                state, condition, reason = EvaluationState.MODEL_UNAVAILABLE, "MODEL_UNAVAILABLE", self.store.reason
            elif self._state not in (EvaluationState.READY, EvaluationState.NOT_EVALUATED) and self._session == session:
                state, condition, reason = self._state, "NOT_EVALUATED", self._reason
            elif self._state == EvaluationState.READY and result is not None and (current_window_id is None or result.window_id == current_window_id):
                state, condition, reason = EvaluationState.READY, result.classification, None
            elif processing_state == ProcessingState.READY and result is not None:
                state, condition, reason = EvaluationState.WAITING_FOR_DATA, "NOT_EVALUATED", "Awaiting inference for current feature window"
            else:
                state, condition, reason = self._state, "NOT_EVALUATED", self._reason
            historical = result is not None and state != EvaluationState.READY
            return AnomalyLatest(state=state, machine_condition=condition, historical=historical,
                result=result.model_copy(update={"historical": historical}, deep=True) if result else None, reason=reason)

    def history(self, limit: int, session_id: str | None) -> AnomalyHistory:
        target = session_id or self.acquisition.session_id
        with self._lock:
            historical = target != self.acquisition.session_id or not self.acquisition.running
            results = [r.model_copy(update={"historical": historical}, deep=True) for r in self._results if r.session_id == target][-limit:]
        return AnomalyHistory(session_id=target, limit=limit, results=results)

    def alerts(self, limit: int, session_id: str | None = None) -> AlertsResponse:
        with self._lock:
            events = [e.model_copy(deep=True) for e in self._events if session_id is None or e.session_id == session_id][-limit:]
        return AlertsResponse(limit=limit, events=events)
