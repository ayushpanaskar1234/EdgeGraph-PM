"""Two independently scheduled, cancellable synthetic streams."""

import asyncio
import logging
import math
from collections.abc import Callable
from typing import Any

from app.core.config import Settings
from app.ingestion.base import RecordSink
from app.schemas.sensor import Scenario
from app.simulation.generator import SyntheticGenerator

logger = logging.getLogger(__name__)


class SimulationSource:
    def __init__(self, config: Settings):
        self.config = config
        self.scenario = Scenario.NORMAL
        self.session_id: str | None = None
        self.error: str | None = None
        self._tasks: list[asyncio.Task[None]] = []
        self._started_at = 0.0
        self._scenario_started_at = 0.0
        self._generator: SyntheticGenerator | None = None

    @property
    def running(self) -> bool:
        return bool(self._tasks) and any(not task.done() for task in self._tasks) and self.error is None

    async def start(self, session_id: str, sink: RecordSink) -> None:
        if self.running:
            return
        loop = asyncio.get_running_loop()
        self.session_id = session_id
        self.error = None
        self._started_at = loop.time()
        self._scenario_started_at = self._started_at
        self._generator = SyntheticGenerator(
            self.config.simulation_seed,
            target_c=self.config.simulation_temperature_target_c,
            ramp_c_per_second=self.config.simulation_temperature_ramp_c_per_second,
        )
        self._tasks = [
            asyncio.create_task(self._produce("vibration", 1 / self.config.vibration_hz, sink), name="sim-vibration"),
            asyncio.create_task(self._produce("temperature", 1 / self.config.temperature_hz, sink), name="sim-temperature"),
        ]
        for task in self._tasks:
            task.add_done_callback(self._on_done)

    def set_scenario(self, scenario: Scenario) -> None:
        if scenario != self.scenario:
            self.scenario = scenario
            if self.running:
                self._scenario_started_at = asyncio.get_running_loop().time()

    async def stop(self) -> None:
        tasks = self._tasks
        self._tasks = []
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    def _on_done(self, task: asyncio.Task[None]) -> None:
        if task.cancelled():
            return
        try:
            task.result()
        except Exception as exc:
            self.error = f"{type(exc).__name__}: {exc}"
            logger.exception("Simulation producer failed")
            for other in self._tasks:
                if other is not task:
                    other.cancel()

    async def _produce(self, kind: str, interval: float, sink: RecordSink) -> None:
        loop = asyncio.get_running_loop()
        deadline = self._started_at
        generator = self._generator
        assert generator is not None and self.session_id is not None
        while True:
            now = loop.time()
            if now < deadline:
                await asyncio.sleep(deadline - now)
            now = loop.time()
            elapsed = now - self._started_at
            payload: dict[str, Any] = {
                "version": 1, "type": kind, "machine_id": "M01",
                "session_id": self.session_id, "source": "SIMULATED",
                "ts_ms": int(elapsed * 1000), "scenario": self.scenario.value,
            }
            if kind == "vibration":
                payload.update(zip(("ax_g", "ay_g", "az_g"), generator.vibration_at(elapsed, self.scenario)))
            else:
                payload["temp_c"] = generator.temperature_at(now - self._scenario_started_at, self.scenario)
            if not sink(payload):
                raise RuntimeError("generated sensor record was rejected by common ingestion")
            deadline += interval
            finished_at = loop.time()
            if deadline <= finished_at:
                # Drop missed ticks. Never emit a burst of near-identical timestamps.
                deadline += (math.floor((finished_at - deadline) / interval) + 1) * interval
