"""One application-scoped acquisition lifecycle for simulation and USB serial."""

import asyncio
from datetime import datetime, timezone
from uuid import uuid4
from typing import TYPE_CHECKING, Callable

from app.core.config import Settings
from app.ingestion.service import IngestionService
from app.schemas.sensor import DataSource, Scenario
from app.schemas.simulation import SimulationStatus
from app.schemas.hardware import HardwareStatus, SerialPortInfo, SerialPortList
from app.schemas.system import HistoryResponse, LatestResponse, SystemStatus
from app.simulation.source import SimulationSource
from app.ingestion.serial_source import SerialSource
from app.ingestion.serial_transport import SerialTransport, PySerialTransport, discover_ports

if TYPE_CHECKING:
    from app.database.writer import PersistenceWriter


class AcquisitionManager:
    def __init__(self, config: Settings, writer: "PersistenceWriter | None" = None,
                 transport_factory: Callable[[], SerialTransport] = PySerialTransport,
                 port_discovery: Callable[[], list[dict]] = discover_ports):
        self.config = config
        self.writer = writer
        self.ingestion = IngestionService(config, on_accepted=writer.sensor if writer else None)
        self.simulation = SimulationSource(config)
        self.hardware = SerialSource(transport_factory)
        self.port_discovery = port_discovery
        self.selected_source: DataSource | None = None
        self.session_id: str | None = None
        self._lock = asyncio.Lock()
        self._stored_active_session: str | None = None
        self.replay = None

    async def select_source(self, source: DataSource) -> SimulationStatus:
        async with self._lock:
            if self.replay and self.replay.state in ("PLAYING", "PAUSED") and source != DataSource.REPLAYED:
                raise RuntimeError("Stop historical replay before selecting another source")
            if self.running and source != self.active_source:
                raise RuntimeError("Stop the active acquisition before selecting another source")
            self.selected_source = source
            return self.simulation_status()

    @property
    def running(self) -> bool:
        return self.simulation.running or self.hardware.running

    @property
    def active_source(self) -> DataSource | None:
        return DataSource.SIMULATED if self.simulation.running else DataSource.LIVE_HARDWARE if self.hardware.running else DataSource.REPLAYED if self._replay_active() else None

    def _replay_active(self) -> bool:
        return self.replay is not None and self.replay.state in ("PLAYING", "PAUSED")

    def _start_stored_session(self, session_id: str, source: DataSource, scenario: Scenario | None = None) -> None:
        if self.writer and self.writer.submit("session_start", {"session_id": session_id, "machine_id": "M01",
                "source": source.value, "started_at": datetime.now(timezone.utc).isoformat(),
                "ended_at": None, "status": "RUNNING", "initial_scenario": scenario.value if scenario else None,
                "termination_reason": None}):
            self._stored_active_session = session_id

    def _end_stored_session(self, status: str, reason: str) -> None:
        if self.writer and self._stored_active_session:
            self.writer.submit("session_end", {"session_id": self._stored_active_session,
                "status": status, "ended_at": datetime.now(timezone.utc).isoformat(),
                "termination_reason": reason})
            self._stored_active_session = None

    async def start(self, scenario: Scenario) -> SimulationStatus:
        async with self._lock:
            if self.replay and self.replay.state in ("PLAYING", "PAUSED"):
                raise RuntimeError("Stop historical replay before starting simulation")
            if self.hardware.running or (self.hardware.thread is not None and self.hardware.thread.is_alive()):
                raise RuntimeError("Disconnect hardware before starting simulation")
            if self.simulation.running:
                return self.simulation_status()  # idempotent; no duplicate producers or session
            await self.simulation.stop()
            self.selected_source = DataSource.SIMULATED
            self.simulation.set_scenario(scenario)
            self.session_id = str(uuid4())
            self.ingestion.begin_session(self.session_id, DataSource.SIMULATED)
            self._start_stored_session(self.session_id, DataSource.SIMULATED, scenario)
            await self.simulation.start(self.session_id, self.ingestion.ingest)
            return self.simulation_status()

    async def stop(self) -> SimulationStatus:
        async with self._lock:
            await self.simulation.stop()  # safe if already stopped
            if self._stored_active_session and self.ingestion.source_for(self._stored_active_session) == DataSource.SIMULATED:
                self._end_stored_session("STOPPED", "Acquisition stopped")
            return self.simulation_status()

    async def change_scenario(self, scenario: Scenario) -> SimulationStatus:
        async with self._lock:
            if self.hardware.running:
                raise RuntimeError("Simulation scenario cannot change during hardware acquisition")
            self.simulation.set_scenario(scenario)
            return self.simulation_status()

    def ports(self) -> SerialPortList:
        return SerialPortList(ports=[SerialPortInfo(**port) for port in self.port_discovery()])

    async def connect_hardware(self, port: str, baud_rate: int) -> HardwareStatus:
        async with self._lock:
            if self.replay and self.replay.state in ("PLAYING", "PAUSED"):
                raise RuntimeError("Stop historical replay before connecting hardware")
            if self.simulation.running:
                raise RuntimeError("Stop simulation before connecting hardware")
            if self.hardware.running:
                if self.hardware.port == port and self.hardware.baud_rate == baud_rate:
                    return self.hardware_status()
                raise RuntimeError("Hardware connection already active")
            try:
                detected = {item.port for item in self.ports().ports}
            except Exception as exc:
                raise RuntimeError(f"Serial discovery failed: {type(exc).__name__}") from exc
            if port not in detected:
                raise ValueError("Selected serial port is not currently detected")
            if self.hardware.thread is not None:
                await self.hardware.stop()
            if self._stored_active_session and self.ingestion.source_for(self._stored_active_session) == DataSource.LIVE_HARDWARE:
                self._end_stored_session("ERROR", self.hardware.error or "Previous hardware session ended")
            session = str(uuid4())
            self.selected_source = DataSource.LIVE_HARDWARE
            self.session_id = session
            self.ingestion.begin_session(session, DataSource.LIVE_HARDWARE)
            self._start_stored_session(session, DataSource.LIVE_HARDWARE)
            loop = asyncio.get_running_loop()
            def failed(reason: str) -> None:
                loop.call_soon_threadsafe(lambda: asyncio.create_task(self._hardware_failed(session, reason)))
            try:
                await self.hardware.start(port, baud_rate, session, self.ingestion.ingest, failed)
            except RuntimeError:
                self._end_stored_session("ERROR", self.hardware.error or "Serial open failed")
                raise
            return self.hardware_status()

    async def _hardware_failed(self, session: str, reason: str) -> None:
        async with self._lock:
            if self.session_id != session:
                return
            await self.hardware.stop()
            self._end_stored_session("ERROR", reason)

    async def disconnect_hardware(self) -> HardwareStatus:
        async with self._lock:
            if self.hardware.thread is not None:
                await self.hardware.stop()
            if self._stored_active_session and self.ingestion.source_for(self._stored_active_session) == DataSource.LIVE_HARDWARE:
                self._end_stored_session("STOPPED", "Hardware disconnected")
            self.hardware.connection_state = "DISCONNECTED"
            return self.hardware_status()

    async def shutdown(self) -> None:
        await self.disconnect_hardware()
        await self.stop()

    def hardware_status(self) -> HardwareStatus:
        session = self.hardware.session_id
        vibration = self.ingestion.latest(session, "vibration") if session else None
        temperature = self.ingestion.latest(session, "temperature") if session else None
        vf = self.ingestion.freshness(session, "vibration") if session else "NO_DATA"
        tf = self.ingestion.freshness(session, "temperature") if session else "NO_DATA"
        state = self.hardware.connection_state
        if self.hardware.running and self.hardware.info:
            if vf == "STALE" and tf == "STALE":
                state = "STALE"
            elif state == "RECEIVING_DATA" and (vf != "FRESH" or tf != "FRESH"):
                state = "DEGRADED"
        return HardwareStatus(connection_state=state, port=self.hardware.port, baud_rate=self.hardware.baud_rate,
            device_identified=self.hardware.info is not None,
            firmware_version=self.hardware.info.firmware_version if self.hardware.info else None,
            boot_id=self.hardware.info.boot_id if self.hardware.info else None,
            adxl345_initialized=self.hardware.info.adxl345_ok if self.hardware.info else None,
            temperature_sensor_type=self.hardware.info.temperature_sensor if self.hardware.info else None,
            temperature_sensor_initialized=self.hardware.info.temperature_sensor_ok if self.hardware.info else None,
            ds18b20_initialized=self.hardware.info.ds18b20_ok if self.hardware.info and self.hardware.info.temperature_sensor == "DS18B20" else None,
            vibration_target_hz=self.hardware.info.vibration_target_hz if self.hardware.info else None,
            temperature_target_hz=self.hardware.info.temperature_target_hz if self.hardware.info else None,
            session_id=session, vibration_freshness=vf, temperature_freshness=tf,
            latest_vibration_at=vibration.host_received_at.isoformat() if vibration else None,
            latest_temperature_at=temperature.host_received_at.isoformat() if temperature else None,
            accepted_messages=self.hardware.protocol.accepted, rejected_messages=self.hardware.protocol.rejected,
            protocol_rejection_counts=self.hardware.protocol.rejection_counts.copy(),
            accepted_readings=self.hardware.accepted_readings, rejected_readings=self.hardware.rejected_readings,
            pre_identification_rejections=self.hardware.pre_identification_rejections,
            startup_sync_discards=self.hardware.protocol.startup_sync_discards,
            startup_boot_messages=self.hardware.protocol.startup_boot_messages,
            protocol_error=self.hardware.protocol.last_error,
            error=self.hardware.error)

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
        return "RUNNING" if self.running else "ERROR" if self.simulation.error or self.hardware.connection_state == "ERROR" else "STOPPED"

    def system_status(self) -> SystemStatus:
        if self._replay_active():
            vibration = self.replay.latest_record("vibration")
            temperature = self.replay.latest_record("temperature")
            return SystemStatus(selected_source=DataSource.REPLAYED, active_data_source=DataSource.REPLAYED,
                acquisition_status="RUNNING", simulation_status="STOPPED", scenario=self.simulation.scenario,
                session_id=self.replay.playback_id, accepted_count=self.replay.delivered, rejected_count=0,
                latest_vibration_at=vibration.host_received_at.isoformat() if vibration else None,
                latest_temperature_at=temperature.host_received_at.isoformat() if temperature else None,
                vibration_freshness="FRESH" if vibration and self.replay.state == "PLAYING" else "STALE" if vibration else "NO_DATA",
                temperature_freshness="FRESH" if temperature and self.replay.state == "PLAYING" else "STALE" if temperature else "NO_DATA",
                hardware_status=self.hardware_status().connection_state, error=self.replay.reason)
        vibration = self.ingestion.latest(self.session_id, "vibration")
        temperature = self.ingestion.latest(self.session_id, "temperature")
        state = self._acquisition_state()
        return SystemStatus(
            selected_source=self.selected_source,
            active_data_source=self.active_source,
            acquisition_status=state,
            simulation_status="ERROR" if self.simulation.error else "RUNNING" if self.simulation.running else "STOPPED",
            scenario=self.simulation.scenario,
            session_id=self.session_id,
            accepted_count=self.ingestion.accepted_count,
            rejected_count=self.ingestion.rejected_count,
            latest_vibration_at=vibration.host_received_at.isoformat() if vibration else None,
            latest_temperature_at=temperature.host_received_at.isoformat() if temperature else None,
            vibration_freshness=self.ingestion.freshness(self.session_id, "vibration"),
            temperature_freshness=self.ingestion.freshness(self.session_id, "temperature"),
            hardware_status=self.hardware_status().connection_state,
            error=self.simulation.error or self.hardware.error,
        )

    def latest(self) -> LatestResponse:
        if self._replay_active():
            vibration = self.replay.latest_record("vibration")
            temperature = self.replay.latest_record("temperature")
            return LatestResponse(session_id=self.replay.playback_id, source=DataSource.REPLAYED,
                vibration=vibration, temperature=temperature, acquisition_status="RUNNING",
                vibration_freshness="FRESH" if vibration and self.replay.state == "PLAYING" else "STALE" if vibration else "NO_DATA",
                temperature_freshness="FRESH" if temperature and self.replay.state == "PLAYING" else "STALE" if temperature else "NO_DATA",
                scenario=None)
        state = self._acquisition_state()
        return LatestResponse(
            session_id=self.session_id,
            source=self.ingestion.source_for(self.session_id),
            vibration=self.ingestion.latest(self.session_id, "vibration"),
            temperature=self.ingestion.latest(self.session_id, "temperature"),
            acquisition_status=state,
            vibration_freshness=self.ingestion.freshness(self.session_id, "vibration"),
            temperature_freshness=self.ingestion.freshness(self.session_id, "temperature"),
            scenario=self.simulation.scenario if self.ingestion.source_for(self.session_id) == DataSource.SIMULATED else None,
        )

    def history(self, record_type: str, limit: int, session_id: str | None) -> HistoryResponse:
        if self._replay_active() and (session_id is None or session_id == self.replay.playback_id):
            return HistoryResponse(session_id=self.replay.playback_id, source=DataSource.REPLAYED,
                record_type=record_type, limit=limit, records=self.replay.history_records(record_type, limit))
        target = session_id or self.session_id
        return HistoryResponse(
            session_id=target,
            source=self.ingestion.source_for(target),
            record_type=record_type,
            limit=limit,
            records=self.ingestion.history(target, record_type, limit),
        )
