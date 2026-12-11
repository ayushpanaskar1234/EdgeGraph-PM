"""Two independently scheduled, cancellable synthetic streams.

Source timestamps are a synthetic signal grid; host receipt times remain real.
"""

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
        sample_index = 0
        generator = self._generator
        assert generator is not None and self.session_id is not None
        while True:
            deadline = self._started_at + sample_index * interval
            await asyncio.sleep(max(0, deadline - loop.time()))
            due_index = math.floor((loop.time() - self._started_at) / interval)
            # Bound catch-up after stalls. Skipped grid positions remain visible as gaps.
            sample_index = max(sample_index, due_index - 7)
            # A scenario change must not relabel grid positions before the change.
            sample_index = max(sample_index, math.ceil((self._scenario_started_at - self._started_at) / interval))
            while sample_index <= due_index:
                elapsed = sample_index * interval
                scenario = self.scenario
                payload: dict[str, Any] = {
                    "version": 1, "type": kind, "machine_id": "M01",
                    "session_id": self.session_id, "source": "SIMULATED",
                    "ts_ms": round(elapsed * 1000), "scenario": scenario.value,
                }
                if kind == "vibration":
                    payload.update(zip(("ax_g", "ay_g", "az_g"), generator.vibration_at(elapsed, scenario)))
                else:
                    scenario_elapsed = max(0, self._started_at + elapsed - self._scenario_started_at)
                    payload["temp_c"] = generator.temperature_at(scenario_elapsed, scenario)
                if not sink(payload):
                    raise RuntimeError("generated sensor record was rejected by common ingestion")
                sample_index += 1
