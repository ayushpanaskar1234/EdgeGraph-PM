import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, settings
from app.machine_learning.feature_vector import extract_vector
from app.machine_learning.model_store import METADATA_FILE, ModelStore
from app.machine_learning.trainer import train
from app.machine_learning.training_data import generate_dataset
from app.main import app
from app.schemas.machine_learning import EvaluationState, ModelState
from app.schemas.processing import ML_FEATURE_COLUMNS, ProcessingState
from app.schemas.sensor import DataSource, Scenario
from app.services.acquisition import AcquisitionManager
from app.services.anomaly_detection import AnomalyDetectionService


@pytest.fixture(scope="module")
def trained(tmp_path_factory):
    directory = tmp_path_factory.mktemp("model")
    config = Settings(model_directory=directory, ml_training_windows=300, ml_evaluation_windows_per_scenario=50)
    metadata = train(config)
    return config, metadata


def test_reproducible_normal_dataset_and_feature_contract() -> None:
    config = Settings()
    first = generate_dataset(3, 18, Scenario.NORMAL, config)
    second = generate_dataset(3, 18, Scenario.NORMAL, config)
    assert first.rejected == second.rejected == 0
    assert np.array_equal(first.vectors, second.vectors)
    assert len({w.session_id for w in first.windows}) == 3
    assert all(w.scenario == Scenario.NORMAL and w.quality.resampled for w in first.windows)
    window = first.windows[0]
    assert tuple(window.model_feature_columns) == ML_FEATURE_COLUMNS
    assert extract_vector(window).shape == (10,)
    for broken in (
        window.model_copy(update={"feature_ready": False}),
        window.model_copy(update={"status": ProcessingState.INVALID_SAMPLING}),
        window.model_copy(update={"model_feature_columns": list(reversed(ML_FEATURE_COLUMNS))}),
        window.model_copy(update={"model_feature_values": [None] * 10}),
        window.model_copy(update={"model_feature_values": [float("nan")] * 10}),
        window.model_copy(update={"model_feature_values": [float("inf")] * 10}),
        window.model_copy(update={"model_feature_values": [1.0]}),
        window.model_copy(update={"temperature_c": None}),
    ):
        with pytest.raises(ValueError):
            extract_vector(broken)


def test_training_and_model_store_compatibility(trained, tmp_path) -> None:
    config, metadata = trained
    assert metadata.training_window_count == 300
    assert metadata.rejected_window_count == 0
    assert metadata.training_session_count == 300
    assert metadata.training_provenance == "SYNTHETIC_DEMONSTRATION"
    assert metadata.applicability == "SIMULATED"
    assert [r.evaluated for r in metadata.evaluation] == [50, 50, 50]
    assert metadata.evaluation[0].median_score > metadata.evaluation[1].median_score
    store = ModelStore(config)
    store.load()
    assert store.state == ModelState.READY
    normal = generate_dataset(1, 9000, Scenario.NORMAL, config).windows[0]
    vector = extract_vector(normal)
    assert int(store.model.predict(vector.reshape(1, -1))[0]) in (1, -1)
    missing = ModelStore(Settings(model_directory=tmp_path / "missing"))
    missing.load()
    assert missing.state == ModelState.NOT_TRAINED
    other = tmp_path / "broken"
    other.mkdir()
    (other / METADATA_FILE).write_text("{}", encoding="utf-8")
    incomplete = ModelStore(Settings(model_directory=other))
    incomplete.load()
    assert incomplete.state == ModelState.LOAD_ERROR
    # Mutate metadata in a separate copy; never modify the trained fixture.
    from shutil import copy2
    from app.machine_learning.model_store import MODEL_FILE
    copy2(config.model_directory / MODEL_FILE, other / MODEL_FILE)
    payload = json.loads((config.model_directory / METADATA_FILE).read_text(encoding="utf-8"))
    payload["feature_names"] = list(reversed(payload["feature_names"]))
    (other / METADATA_FILE).write_text(json.dumps(payload), encoding="utf-8")
    incompatible = ModelStore(Settings(model_directory=other))
    incompatible.load()
    assert incompatible.state == ModelState.INCOMPATIBLE
    payload["feature_names"] = list(ML_FEATURE_COLUMNS)
    payload["feature_schema_version"] = 99
    (other / METADATA_FILE).write_text(json.dumps(payload), encoding="utf-8")
    incompatible.load()
    assert incompatible.state == ModelState.INCOMPATIBLE
    (other / MODEL_FILE).write_bytes(b"not a Joblib artifact")
    payload["feature_schema_version"] = 1
    import hashlib
    payload["artifact_sha256"] = hashlib.sha256((other / MODEL_FILE).read_bytes()).hexdigest()
    (other / METADATA_FILE).write_text(json.dumps(payload), encoding="utf-8")
    incompatible.load()
    assert incompatible.state == ModelState.LOAD_ERROR


def test_live_inference_event_confirmation_resolution_and_session_isolation(trained) -> None:
    config, metadata = trained

    class PredictSequence:
        def __init__(self):
            self.values = [-1, -1, -1, 1, 1, 1]
        def predict(self, _):
            return np.array([self.values.pop(0)])
        def decision_function(self, _):
            return np.array([-0.1])

    async def run():
        manager = AcquisitionManager(config)
        manager.session_id = "live"
        manager.ingestion.begin_session("live", DataSource.SIMULATED)
        manager.simulation._tasks = [asyncio.create_task(asyncio.sleep(3600))]
        manager.ingestion.ingest({"version": 1, "type": "vibration", "machine_id": "M01", "session_id": "live",
            "source": "SIMULATED", "scenario": "NORMAL", "ts_ms": 0, "ax_g": 0.1, "ay_g": 0.1, "az_g": 1.0})
        fake_store = SimpleNamespace(state=ModelState.READY, model=PredictSequence(), metadata=metadata, reason=None)
        service = AnomalyDetectionService(manager, fake_store, config)
        base = generate_dataset(6, 3000, Scenario.NORMAL, config).windows
        for index, window in enumerate(base):
            window = window.model_copy(update={"session_id": "live", "window_id": f"w{index}"})
            await service.consume(window)
            assert service.latest(ProcessingState.READY, window.window_id).result.raw_prediction == (-1 if index < 3 else 1)
            if index == 0:
                assert service.alerts(100).events == []
            if index == 1:
                assert len(service.alerts(100).events) == 1
                assert service.alerts(100).events[0].status == "ACTIVE"
            if index == 2:
                assert len(service.alerts(100).events) == 1
                service.unavailable(EvaluationState.INVALID_FEATURES, "Scenario changes inside window")
                assert service.alerts(100).events[0].status == "ENDED"
            if index == 5:
                assert service.alerts(100).events[0].status == "ENDED"
            if index == 0:
                await service.consume(window)
                assert len(service.history(100, "live").results) == 1
        assert len(service.history(100, "live").results) == 6
        service.unavailable(EvaluationState.STALE, "stale")
        assert service.latest(ProcessingState.STALE).machine_condition == "STALE"
        manager.session_id = "new"
        manager.ingestion.begin_session("new", DataSource.SIMULATED)
        assert service.latest(ProcessingState.WAITING_FOR_DATA).result is None
        await manager.stop()
    asyncio.run(run())


def test_measured_normal_predictions_resolve_active_event(trained) -> None:
    config, metadata = trained

    class PredictSequence:
        def __init__(self):
            self.values = [-1, -1, 1, 1, 1]
        def predict(self, _):
            return np.array([self.values.pop(0)])
        def decision_function(self, _):
            return np.array([-0.1])

    async def run():
        manager = AcquisitionManager(config)
        manager.session_id = "measured-recovery"
        manager.ingestion.begin_session("measured-recovery", DataSource.SIMULATED)
        manager.simulation._tasks = [asyncio.create_task(asyncio.sleep(3600))]
        manager.ingestion.ingest({"version": 1, "type": "vibration", "machine_id": "M01",
            "session_id": "measured-recovery", "source": "SIMULATED", "scenario": "NORMAL", "ts_ms": 0,
            "ax_g": 0.1, "ay_g": 0.1, "az_g": 1.0})
        store = SimpleNamespace(state=ModelState.READY, model=PredictSequence(), metadata=metadata, reason=None)
        service = AnomalyDetectionService(manager, store, config)
        windows = generate_dataset(5, 3000, Scenario.NORMAL, config).windows
        for index, window in enumerate(windows):
            await service.consume(window.model_copy(update={"session_id": "measured-recovery", "window_id": f"recovery-{index}"}))
            events = service.alerts(100).events
            if index == 0:
                assert not events
            else:
                assert events[0].status == ("RESOLVED" if index == 4 else "ACTIVE")
        assert service.alerts(100).events[0].resolution_reason == "Three consecutive eligible normal predictions"
        await manager.stop()

    asyncio.run(run())


def test_missing_model_api_and_existing_routes(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(settings, "model_directory", tmp_path)
    with TestClient(app) as client:
        status = client.get("/api/model/status").json()
        assert status["state"] == "NOT_TRAINED" and not status["available"]
        assert client.get("/api/model/metadata").json()["metadata"] is None
        latest = client.get("/api/machines/M01/anomaly/latest").json()
        assert latest["result"] is None and latest["machine_condition"] == "NOT_EVALUATED"
        assert client.get("/api/machines/M01/anomaly/history").json()["results"] == []
        assert client.get("/api/alerts").json()["events"] == []
        assert client.get("/api/machines/M99/anomaly/latest").status_code == 404
        assert client.get("/api/machines/M01/anomaly/history?limit=301").status_code == 422
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/system/status").json()["model_status"] == "NOT_TRAINED"


def test_trained_model_api_uses_current_window_and_preserves_history(monkeypatch, trained) -> None:
    config, _ = trained
    monkeypatch.setattr(settings, "model_directory", config.model_directory)
    with TestClient(app) as client:
        assert client.get("/api/model/status").json()["state"] == "READY"
        assert client.get("/api/model/metadata").json()["metadata"]["feature_count"] == 10
        manager = app.state.acquisition

        async def setup() -> None:
            manager.session_id = "api"
            manager.ingestion.begin_session("api", DataSource.SIMULATED)
            manager.simulation._tasks = [asyncio.create_task(asyncio.sleep(3600))]
            assert manager.ingestion.ingest({"version": 1, "type": "vibration", "machine_id": "M01",
                "session_id": "api", "source": "SIMULATED", "scenario": "NORMAL", "ts_ms": 0,
                "ax_g": 0.1, "ay_g": 0.1, "az_g": 1.0})
            window = generate_dataset(1, 9300, Scenario.NORMAL, config).windows[0].model_copy(
                update={"window_id": "api-window", "session_id": "api"})
            processing = app.state.processing
            processing._windows.append(window)
            processing._state = ProcessingState.READY
            await app.state.anomaly.consume(window)

        client.portal.call(setup)
        latest = client.get("/api/machines/M01/anomaly/latest").json()
        assert latest["state"] == "READY"
        assert latest["result"]["window_id"] == "api-window"
        assert latest["result"]["classification"] == ("NORMAL" if latest["result"]["raw_prediction"] == 1 else "ANOMALY")
        assert isinstance(latest["result"]["decision_function_score"], float)
        assert client.get("/api/system/status").json()["machine_condition"] == latest["machine_condition"]
        assert len(client.get("/api/machines/M01/anomaly/history?limit=1").json()["results"]) == 1
        assert client.get("/api/alerts?limit=101").status_code == 422
        assert client.get("/api/machines/M99/anomaly/history").status_code == 404
        client.portal.call(manager.stop)
        stopped = client.get("/api/machines/M01/anomaly/latest").json()
        assert stopped["historical"] and stopped["machine_condition"] == "NOT_EVALUATED"
