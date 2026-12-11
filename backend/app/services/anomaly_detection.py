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
from app.machine_learning.model_store import ModelStore
from app.schemas.machine_learning import (
    AlertsResponse, AnomalyEvent, AnomalyHistory, AnomalyLatest, AnomalyResult, EvaluationState, ModelState,
)
from app.schemas.processing import FeatureWindow, ProcessingState
from app.schemas.sensor import DataSource, Freshness
from app.services.acquisition import AcquisitionManager


class AnomalyDetectionService:
    def __init__(self, acquisition: AcquisitionManager, model_store: ModelStore, config: Settings,
                 writer: "PersistenceWriter | None" = None):
        self.acquisition, self.store, self.config = acquisition, model_store, config
        self.writer = writer
        self._lock = RLock()
        self._results: deque[AnomalyResult] = deque(maxlen=config.ml_result_history_size)
        self._events: deque[AnomalyEvent] = deque(maxlen=config.ml_event_history_size)
        self._seen: deque[tuple[str, str]] = deque(maxlen=config.ml_result_history_size)
        self._session: str | None = None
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

    def unavailable(self, state: EvaluationState, reason: str) -> None:
        with self._lock:
            if state in (EvaluationState.NOT_EVALUATED, EvaluationState.STALE,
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
            if window.status != ProcessingState.READY or not window.feature_ready:
                self.unavailable(EvaluationState.INVALID_FEATURES, window.reason or "Feature window is not ready")
                return
            if self.store.state != ModelState.READY or self.store.model is None or self.store.metadata is None:
                self.unavailable(EvaluationState.MODEL_UNAVAILABLE, self.store.reason or "Model unavailable")
                return
            if window.source != DataSource.SIMULATED:
                self.unavailable(EvaluationState.INCOMPATIBLE_SOURCE, "Synthetic model supports SIMULATED data only")
                return
            key = (window.window_id, self.store.metadata.model_version)
            if key in self._seen:
                return
            try:
                vector = extract_vector(window)
            except ValueError as exc:
                self.unavailable(EvaluationState.INVALID_FEATURES, str(exc))
                return
            model, metadata = self.store.model, self.store.metadata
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
        if prediction not in (1, -1):
            self.unavailable(EvaluationState.ERROR, "Unexpected model prediction")
            return
        deviations, action = describe(vector, metadata)
        now = datetime.now(timezone.utc)
        result = AnomalyResult(window_id=window.window_id, machine_id=window.machine_id, session_id=window.session_id,
            source=window.source, feature_schema_version=window.feature_schema_version, inferred_at=now,
            model_id=metadata.model_id, model_version=metadata.model_version, raw_prediction=prediction,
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
                        model_id=metadata.model_id, model_version=metadata.model_version, status="ACTIVE",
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
        with self._lock:
            result = next((r for r in reversed(self._results) if r.session_id == session), None)
            if not running:
                state, condition, reason = EvaluationState.NOT_EVALUATED, "NOT_EVALUATED", "Acquisition stopped"
            elif self._session != session:
                state, condition, reason = EvaluationState.WAITING_FOR_DATA, "NOT_EVALUATED", "Awaiting a feature window for the active session"
            elif processing_state == ProcessingState.STALE:
                state, condition, reason = EvaluationState.STALE, "STALE", "Vibration data is stale"
            elif processing_state is not None and processing_state != ProcessingState.READY:
                state, condition, reason = EvaluationState.WAITING_FOR_DATA, "NOT_EVALUATED", f"Processing: {processing_state.value}"
            elif self.store.state != ModelState.READY:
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
