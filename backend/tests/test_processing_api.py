import asyncio
import threading
import pytest

from fastapi.testclient import TestClient

from app.main import app
from app.schemas.sensor import DataSource


def add_window(manager, session: str = "s1") -> None:
    for i in range(201):
        t = i * 10
        assert manager.ingestion.ingest({
            "version": 1, "type": "vibration", "machine_id": "M01", "session_id": session,
            "source": "SIMULATED", "scenario": "NORMAL", "ts_ms": t,
            "ax_g": 0.2 * __import__("math").sin(2 * __import__("math").pi * 15 * t / 1000),
            "ay_g": 0.1, "az_g": 1.0,
        })
    for i in range(3):
        assert manager.ingestion.ingest({
            "version": 1, "type": "temperature", "machine_id": "M01", "session_id": session,
            "source": "SIMULATED", "scenario": "NORMAL", "ts_ms": i * 1000, "temp_c": 30.0,
        })


def test_processing_routes_and_history_are_bounded_without_sleep() -> None:
    with TestClient(app) as client:
        assert client.get("/api/processing/status").json()["state"] == "NOT_RUNNING"
        assert client.get("/api/machines/M01/features/latest").json()["window"] is None
        assert client.get("/api/machines/M01/fft/latest").json()["spectrum"] is None
        manager = app.state.acquisition
        async def setup() -> None:
            manager.session_id = "s1"
            manager.selected_source = DataSource.SIMULATED
            manager.ingestion.begin_session("s1", DataSource.SIMULATED)
            manager.simulation._tasks = [asyncio.create_task(asyncio.sleep(3600))]
        client.portal.call(setup)
        add_window(manager)
        client.portal.call(app.state.processing.process_once)
        feature = client.get("/api/machines/M01/features/latest").json()
        fft = client.get("/api/machines/M01/fft/latest").json()
        assert feature["state"] == "READY"
        assert feature["window"]["quality"]["effective_rate_hz"] == 100
        assert not feature["window"]["feature_ready"]  # Constant axes have no spectral peak.
        assert feature["window"]["temperature_c"] == 30
        assert feature["window"]["model_feature_values"][7] is None
        assert fft["spectrum"]["dominant_frequency_x_hz"] == pytest.approx(15, abs=0.5)
        assert client.get("/api/system/status").json()["processing_status"] == "READY"
        assert len(client.get("/api/machines/M01/features/history", params={"limit": 1}).json()["windows"]) == 1
        assert client.get("/api/machines/M01/features/history", params={"limit": 301}).status_code == 422
        assert client.get("/api/machines/M99/fft/latest").status_code == 404
        client.portal.call(manager.stop)
        assert client.get("/api/machines/M01/features/latest").json()["historical"]


def test_obsolete_inflight_result_is_discarded(monkeypatch) -> None:
    from app.core.config import Settings
    from app.services.acquisition import AcquisitionManager
    from app.services.processing import ProcessingService
    from app.signal_processing.pipeline import process_window

    entered = threading.Event()
    release = threading.Event()
    def slow_process(*args):
        entered.set()
        release.wait(timeout=2)
        return process_window(*args)
    monkeypatch.setattr("app.services.processing.process_window", slow_process)

    async def scenario() -> None:
        manager = AcquisitionManager(Settings())
        manager.session_id = "old"
        manager.ingestion.begin_session("old", DataSource.SIMULATED)
        manager.simulation._tasks = [asyncio.create_task(asyncio.sleep(3600))]
        add_window(manager, "old")
        service = ProcessingService(manager, Settings())
        pending = asyncio.create_task(service.process_once())
        await asyncio.to_thread(entered.wait, 2)
        manager.session_id = "new"
        manager.ingestion.begin_session("new", DataSource.SIMULATED)
        release.set()
        await pending
        assert service.latest_features().window is None
        await manager.stop()
    asyncio.run(scenario())
