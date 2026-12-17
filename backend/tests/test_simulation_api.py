import time

from fastapi.testclient import TestClient

from app.main import app


def wait_for_readings(client: TestClient) -> dict:
    for _ in range(20):
        data = client.get("/api/machines/M01/latest").json()
        if data["vibration"] and data["temperature"]:
            return data
        time.sleep(0.01)
    raise AssertionError("simulator produced no initial readings")


def test_initial_empty_start_stop_scenarios_and_sessions() -> None:
    with TestClient(app) as client:
        before = client.get("/api/system/status").json()
        assert before["active_data_source"] is None
        assert before["acquisition_status"] == "STOPPED"
        assert before["machine_condition"] == "NOT_EVALUATED"
        assert client.get("/api/machines/M01/latest").json()["vibration"] is None
        selected = client.post("/api/data-source/select", json={"source": "SIMULATED"}).json()
        assert not selected["running"]
        started = client.post("/api/simulation/start", json={"scenario": "NORMAL"}).json()
        assert started["running"]
        session = started["session_id"]
        assert client.post("/api/simulation/start", json={"scenario": "ABNORMAL_VIBRATION"}).json()["session_id"] == session
        latest = wait_for_readings(client)
        assert latest["source"] == "SIMULATED"
        assert latest["vibration"]["source"] == "SIMULATED"
        assert latest["temperature"]["type"] == "temperature"
        assert latest["vibration"]["type"] == "vibration"
        assert latest["machine_condition"] == "NOT_EVALUATED"
        assert client.get("/api/system/status").json()["accepted_count"] >= 2
        changed = client.post("/api/simulation/scenario", json={"scenario": "ABNORMAL_VIBRATION"}).json()
        assert changed["scenario"] == "ABNORMAL_VIBRATION"
        stopped = client.post("/api/simulation/stop").json()
        assert not stopped["running"]
        assert not client.post("/api/simulation/stop").json()["running"]
        status = client.get("/api/system/status").json()
        assert status["active_data_source"] is None
        assert status["acquisition_status"] == "STOPPED"
        assert client.get("/api/machines/M01/latest").json()["vibration"] is not None
        restarted = client.post("/api/simulation/start", json={"scenario": "ELEVATED_TEMPERATURE"}).json()
        assert restarted["session_id"] != session
        assert client.get("/api/machines/M01/latest").json()["session_id"] == restarted["session_id"]
        assert client.get("/api/machines/M01/history", params={"type": "vibration", "session_id": session}).json()["records"]


def test_invalid_requests_history_bounds_and_source_selection() -> None:
    with TestClient(app) as client:
        assert client.post("/api/simulation/start", json={"scenario": "FAULT"}).status_code == 422
        selected = client.post("/api/data-source/select", json={"source": "LIVE_HARDWARE"})
        assert selected.status_code == 200
        assert selected.json()["running"] is False
        assert client.get("/api/system/status").json()["active_data_source"] is None
        assert client.post("/api/data-source/select", json={"source": "REPLAYED"}).json()["selected_source"] == "REPLAYED"
        assert client.get("/api/machines/M99/latest").status_code == 404
        assert client.get("/api/machines/M01/history", params={"type": "vibration", "limit": 501}).status_code == 422
        assert client.get("/api/machines/M01/history", params={"type": "unknown"}).status_code == 422
        assert client.get("/api/machines/M01/history", params={"type": "vibration", "session_id": "missing"}).status_code == 404
        assert client.get("/api/machines/M01/history", params={"type": "vibration"}).json()["records"] == []


def test_lifespan_shutdown_cancels_producers() -> None:
    with TestClient(app) as client:
        client.post("/api/simulation/start", json={"scenario": "NORMAL"})
        source = app.state.acquisition.simulation
        assert source.running
    assert not source.running
    assert source._tasks == []
