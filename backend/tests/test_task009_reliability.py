"""TASK-009 synthetic timing and independent advisory regression tests."""

import asyncio
import time
import pytest
from types import SimpleNamespace

from app.core.config import Settings
from app.ingestion.service import IngestionService
from app.schemas.sensor import DataSource, Freshness, Scenario
from app.services.temperature_advisory import TemperatureAdvisoryService
from app.services.processing import ProcessingService
from app.schemas.processing import ProcessingState
from app.simulation.source import SimulationSource


def advisory_fixture():
    clock = [0.0]
    config = Settings(temperature_stale_seconds=5)
    ingestion = IngestionService(config, monotonic=lambda: clock[0])
    ingestion.begin_session("session-1", DataSource.SIMULATED)
    manager = SimpleNamespace(session_id="session-1", running=True, simulation=SimpleNamespace(running=True), ingestion=ingestion)
    advisory = TemperatureAdvisoryService(manager, config)
    return clock, ingestion, manager, advisory


def temperature(ingestion, session: str, ts: int, value: float, source="SIMULATED"):
    payload = {"version": 1, "type": "temperature", "machine_id": "M01", "session_id": session,
               "source": source, "ts_ms": ts, "temp_c": value}
    if source == "SIMULATED":
        payload["scenario"] = "NORMAL"
    assert ingestion.ingest(payload)


def test_temperature_advisory_hysteresis_staleness_and_unique_record():
    clock, ingestion, manager, advisory = advisory_fixture()
    assert advisory.latest().state == "NOT_EVALUATED"
    temperature(ingestion, "session-1", 0, 39)
    assert advisory.latest().state == "BELOW_THRESHOLD"
    temperature(ingestion, "session-1", 1000, 40.1)
    warning = advisory.latest()
    assert warning.state == "WARNING"
    assert warning.configuration_provenance == "SYNTHETIC_DEMONSTRATION"
    assert advisory.latest().evaluated_at == warning.evaluated_at
    temperature(ingestion, "session-1", 2000, 39)
    assert advisory.latest().state == "WARNING"
    clock[0] = 6
    assert ingestion.freshness("session-1", "temperature") == Freshness.STALE
    assert advisory.latest().state == "STALE"
    clock[0] = 7
    temperature(ingestion, "session-1", 3000, 37.9)
    assert advisory.latest().state == "BELOW_THRESHOLD"
    manager.simulation.running = False
    manager.running = False
    assert advisory.latest().state == "NOT_EVALUATED"
    manager.simulation.running = True
    manager.running = True
    manager.session_id = "session-2"
    ingestion.begin_session("session-2", DataSource.SIMULATED)
    assert advisory.latest().state == "NOT_EVALUATED"


def test_physical_source_has_no_synthetic_temperature_threshold():
    _, ingestion, manager, advisory = advisory_fixture()
    manager.session_id = "hardware-1"
    ingestion.begin_session("hardware-1", DataSource.LIVE_HARDWARE)
    temperature(ingestion, "hardware-1", 0, 80, "LIVE_HARDWARE")
    result = advisory.latest()
    assert result.state == "NOT_CONFIGURED"
    assert result.warning_threshold_c is None


def test_experimental_physical_temperature_advisory_is_explicit_and_independent():
    clock, ingestion, manager, advisory = advisory_fixture()
    manager.session_id = "physical-fixture"
    ingestion.begin_session(manager.session_id, DataSource.LIVE_HARDWARE)
    manager.active_source = DataSource.LIVE_HARDWARE
    manager.hardware = SimpleNamespace(running=True, info=SimpleNamespace(boot_id="fixture"))
    assert advisory.physical_configuration()["enabled"] is False
    with pytest.raises(ValueError, match="lower"):
        advisory.configure_physical(30, 32, True)
    assert advisory.configure_physical(32, 30, True)["enabled"] is True
    assert advisory.latest().state == "NOT_EVALUATED"
    temperature(ingestion, manager.session_id, 0, 31, "LIVE_HARDWARE")
    assert advisory.latest().state == "BELOW_THRESHOLD"
    temperature(ingestion, manager.session_id, 1000, 32.1, "LIVE_HARDWARE")
    warning = advisory.latest()
    assert warning.state == "WARNING"
    assert warning.configuration_provenance == "EXPERIMENTAL — UNCALIBRATED TEMPERATURE"
    temperature(ingestion, manager.session_id, 2000, 31, "LIVE_HARDWARE")
    assert advisory.latest().state == "WARNING"
    clock[0] = 6
    assert advisory.latest().state == "STALE"
    clock[0] = 7
    temperature(ingestion, manager.session_id, 3000, 29.9, "LIVE_HARDWARE")
    assert advisory.latest().state == "BELOW_THRESHOLD"
    original_latest = ingestion.latest
    ingestion.latest = lambda session, kind: SimpleNamespace(temp_c=float("nan"), record_id="invalid-fixture")
    assert advisory.latest().state == "NOT_EVALUATED"
    ingestion.latest = original_latest
    assert advisory.configure_physical(32, 30, False)["enabled"] is False
    assert advisory.latest().state == "NOT_CONFIGURED"


def test_simulator_uses_bounded_synthetic_grid_and_preserves_gaps():
    async def exercise():
        config = Settings(vibration_hz=100, temperature_hz=1)
        source = SimulationSource(config)
        records = []
        blocked = False

        def sink(payload):
            nonlocal blocked
            if payload["type"] == "vibration":
                records.append(payload)
                if not blocked:
                    blocked = True
                    time.sleep(.13)  # Force an over-eight-tick backlog.
            return True

        await source.start("timing-test", sink)
        await asyncio.sleep(.22)
        await source.stop()
        times = [record["ts_ms"] for record in records]
        assert len(times) >= 10
        assert times == sorted(set(times))
        assert any(b - a > 10 for a, b in zip(times, times[1:]))
        assert all(record["source"] == "SIMULATED" and record["scenario"] == Scenario.NORMAL.value for record in records)
        assert not source.running

    asyncio.run(exercise())


def test_new_session_never_inherits_previous_processing_state():
    _, ingestion, manager, _ = advisory_fixture()
    manager.session_id = "session-2"
    ingestion.begin_session("session-2", DataSource.SIMULATED)
    service = ProcessingService(manager, Settings())
    service._count_session = "session-1"
    service._state = ProcessingState.READY
    assert service.status().state == ProcessingState.WAITING_FOR_DATA
    assert service.status().attempted_windows == 0
    assert service.latest_features().state == ProcessingState.WAITING_FOR_DATA
    assert service.latest_features().window is None
    assert service.latest_fft().spectrum is None
