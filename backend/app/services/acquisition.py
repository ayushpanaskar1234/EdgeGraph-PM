"""Application-scoped simulation lifecycle and API snapshots."""

import asyncio
from uuid import uuid4

from app.core.config import Settings
from app.ingestion.service import IngestionService
from app.schemas.sensor import DataSource, Scenario
from app.schemas.simulation import SimulationStatus
from app.schemas.system import HistoryResponse, LatestResponse, SystemStatus
from app.simulation.source import SimulationSource


class AcquisitionManager:
    def __init__(self, config: Settings):
        self.config = config
        self.ingestion = IngestionService(config)
        self.simulation = SimulationSource(config)
        self.selected_source: DataSource | None = None
        self.session_id: str | None = None
        self._lock = asyncio.Lock()

    async def select_source(self, source: DataSource) -> SimulationStatus:
        if source != DataSource.SIMULATED:
            raise ValueError(f"{source.value} is not implemented")
        async with self._lock:
            self.selected_source = source
            return self.simulation_status()

    async def start(self, scenario: Scenario) -> SimulationStatus:
        async with self._lock:
            if self.simulation.running:
                return self.simulation_status()  # idempotent; no duplicate producers or session
            await self.simulation.stop()
            self.selected_source = DataSource.SIMULATED
            self.simulation.set_scenario(scenario)
            self.session_id = str(uuid4())
            self.ingestion.begin_session(self.session_id, DataSource.SIMULATED)
            await self.simulation.start(self.session_id, self.ingestion.ingest)
            return self.simulation_status()

    async def stop(self) -> SimulationStatus:
        async with self._lock:
            await self.simulation.stop()  # safe if already stopped
            return self.simulation_status()

    async def change_scenario(self, scenario: Scenario) -> SimulationStatus:
        async with self._lock:
            self.simulation.set_scenario(scenario)
            return self.simulation_status()

    async def shutdown(self) -> None:
        await self.stop()

    def simulation_status(self) -> SimulationStatus:
        return SimulationStatus(
            running=self.simulation.running,
            scenario=self.simulation.scenario,
            session_id=self.session_id,
            selected_source=self.selected_source.value if self.selected_source else None,
            vibration_target_hz=self.config.vibration_hz,
            temperature_target_hz=self.config.temperature_hz,
            error=self.simulation.error,
        )

    def _acquisition_state(self) -> str:
        return "ERROR" if self.simulation.error else "RUNNING" if self.simulation.running else "STOPPED"

    def system_status(self) -> SystemStatus:
        vibration = self.ingestion.latest(self.session_id, "vibration")
        temperature = self.ingestion.latest(self.session_id, "temperature")
        state = self._acquisition_state()
        return SystemStatus(
            selected_source=self.selected_source,
            active_data_source=DataSource.SIMULATED if state == "RUNNING" else None,
            acquisition_status=state,
            simulation_status=state,
            scenario=self.simulation.scenario,
            session_id=self.session_id,
            accepted_count=self.ingestion.accepted_count,
            rejected_count=self.ingestion.rejected_count,
            latest_vibration_at=vibration.host_received_at.isoformat() if vibration else None,
            latest_temperature_at=temperature.host_received_at.isoformat() if temperature else None,
            vibration_freshness=self.ingestion.freshness(self.session_id, "vibration"),
            temperature_freshness=self.ingestion.freshness(self.session_id, "temperature"),
            error=self.simulation.error,
        )

    def latest(self) -> LatestResponse:
        state = self._acquisition_state()
        return LatestResponse(
            session_id=self.session_id,
            source=self.ingestion.source_for(self.session_id),
            vibration=self.ingestion.latest(self.session_id, "vibration"),
            temperature=self.ingestion.latest(self.session_id, "temperature"),
            acquisition_status=state,
            vibration_freshness=self.ingestion.freshness(self.session_id, "vibration"),
            temperature_freshness=self.ingestion.freshness(self.session_id, "temperature"),
            scenario=self.simulation.scenario if self.session_id else None,
        )

    def history(self, record_type: str, limit: int, session_id: str | None) -> HistoryResponse:
        target = session_id or self.session_id
        return HistoryResponse(
            session_id=target,
            source=self.ingestion.source_for(target),
            record_type=record_type,
            limit=limit,
            records=self.ingestion.history(target, record_type, limit),
        )
