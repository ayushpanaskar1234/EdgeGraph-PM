"""Bounded results from a single application-scoped processing worker."""

import asyncio
import logging
from collections import deque
from threading import RLock

from app.core.config import Settings
from app.schemas.processing import (
    FFTLatest, FFTResult, FeatureHistory, FeatureLatest, FeatureWindow,
    ProcessingState, ProcessingStatus,
)
from app.schemas.sensor import Freshness
from app.services.acquisition import AcquisitionManager
from app.signal_processing.pipeline import process_window

logger = logging.getLogger(__name__)


class ProcessingService:
    def __init__(self, acquisition: AcquisitionManager, config: Settings):
        self.acquisition = acquisition
        self.config = config
        self._lock = RLock()
        self._task: asyncio.Task[None] | None = None
        self._windows: deque[FeatureWindow] = deque(maxlen=config.processing_history_size)
        self._fft: FFTResult | None = None
        self._last_key: tuple[str, str] | None = None
        self._state = ProcessingState.NOT_RUNNING
        self._reason: str | None = None

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run(), name="signal-processing")

    async def shutdown(self) -> None:
        task = self._task
        self._task = None
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def _run(self) -> None:
        while True:
            try:
                await self.process_once()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.exception("Signal processing failed")
                with self._lock:
                    self._state = ProcessingState.ERROR
                    self._reason = f"{type(exc).__name__}: {exc}"
            await asyncio.sleep(self.config.processing_interval_seconds)

    async def process_once(self) -> None:
        manager = self.acquisition
        session_id = manager.session_id
        if not manager.simulation.running or not session_id:
            with self._lock:
                self._state = ProcessingState.NOT_RUNNING
                self._reason = None
            return
        latest = manager.ingestion.latest(session_id, "vibration")
        if latest is None:
            with self._lock:
                self._state = ProcessingState.WAITING_FOR_DATA
                self._reason = "No vibration data yet"
            return
        if manager.ingestion.freshness(session_id, "vibration") == Freshness.STALE:
            with self._lock:
                self._state = ProcessingState.STALE
                self._reason = "Vibration data is stale"
            return
        key = (session_id, latest.record_id)
        if key == self._last_key:
            return
        vibration = manager.ingestion.history(session_id, "vibration", self.config.vibration_buffer_size)
        temperature = manager.ingestion.history(session_id, "temperature", self.config.temperature_buffer_size)
        window, fft = await asyncio.to_thread(process_window, vibration, temperature, self.config)
        if manager.session_id != session_id or not manager.simulation.running:
            return  # Obsolete in-flight result after stop or restart.
        with self._lock:
            self._last_key = key
            if window is None:
                self._state = ProcessingState.WAITING_FOR_DATA
                self._reason = "No vibration window"
                return
            self._state = window.status
            self._reason = window.reason
            self._windows.append(window)
            self._fft = fft  # Invalid/transition window never retains a prior live spectrum.

    def status(self) -> ProcessingStatus:
        session_id = self.acquisition.session_id
        with self._lock:
            current = next((w for w in reversed(self._windows) if w.session_id == session_id), None)
            ready = next((w for w in reversed(self._windows) if w.session_id == session_id and w.status == ProcessingState.READY), None)
            state = ProcessingState.NOT_RUNNING if not self.acquisition.simulation.running else self._state
            return ProcessingStatus(
                state=state, machine_id="M01" if session_id else None, session_id=session_id,
                source=self.acquisition.ingestion.source_for(session_id),
                window_seconds=self.config.processing_window_seconds,
                update_interval_seconds=self.config.processing_interval_seconds,
                min_samples=self.config.processing_min_samples,
                last_processed_at=current.processed_at if current else None,
                last_ready_window_id=ready.window_id if ready else None,
                quality=current.quality.model_copy(deep=True) if current else None,
                reason=self._reason,
            )

    def latest_features(self) -> FeatureLatest:
        session_id = self.acquisition.session_id
        with self._lock:
            current = next((w for w in reversed(self._windows) if w.session_id == session_id), None)
            state = ProcessingState.NOT_RUNNING if not self.acquisition.simulation.running else self._state
            historical = state != ProcessingState.READY and current is not None
            return FeatureLatest(state=state, historical=historical,
                                 window=current.model_copy(update={"historical": historical}, deep=True) if current else None,
                                 reason=self._reason if state != ProcessingState.NOT_RUNNING else "Acquisition stopped")

    def latest_fft(self) -> FFTLatest:
        with self._lock:
            state = ProcessingState.NOT_RUNNING if not self.acquisition.simulation.running else self._state
            current = self._fft if self._fft and self._fft.session_id == self.acquisition.session_id and state in (ProcessingState.READY, ProcessingState.NOT_RUNNING) else None
            historical = state == ProcessingState.NOT_RUNNING and current is not None
            return FFTLatest(state=state, historical=historical,
                             spectrum=current.model_copy(update={"historical": historical}, deep=True) if current else None,
                             reason=self._reason if state != ProcessingState.NOT_RUNNING else "Acquisition stopped")

    def history(self, limit: int, session_id: str | None) -> FeatureHistory:
        target = session_id or self.acquisition.session_id
        with self._lock:
            windows = [w for w in self._windows if w.session_id == target][-limit:]
            historical = target != self.acquisition.session_id or not self.acquisition.simulation.running
            return FeatureHistory(session_id=target, limit=limit,
                                  windows=[w.model_copy(update={"historical": historical}, deep=True) for w in windows])
