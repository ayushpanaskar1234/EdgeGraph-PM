"""Replay exercises persisted rows while leaving the source database intact."""

import asyncio
import math
import time
from types import SimpleNamespace

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.main import app
from app.core.config import settings
from app.models.database import ReadingRow, SessionRow, OperatingStateRow, UserRow
from app.services.auth import COOKIE, CSRF_COOKIE, issue_session, now, stamp


def seed(factory):
    with factory.begin() as db:
        db.add(SessionRow(session_id="replay-fixture", machine_id="M01", source="LIVE_HARDWARE",
            started_at="2026-01-01T00:00:00+00:00", ended_at="2026-01-01T00:00:03+00:00",
            status="STOPPED", initial_scenario=None, termination_reason=None))
        db.flush()
        db.add(OperatingStateRow(annotation_id="state-1", session_id="replay-fixture", state="STEADY_RUNNING",
            effective_ts_ms=0, annotated_at_utc="2026-01-01T00:00:00+00:00", note=None))
        db.add(OperatingStateRow(annotation_id="state-2", session_id="replay-fixture", state="MOTOR_OFF",
            effective_ts_ms=2700, annotated_at_utc="2026-01-01T00:00:03+00:00", note=None))
        for index in range(151):
            db.add(ReadingRow(record_id=f"v-{index:03}", session_id="replay-fixture", machine_id="M01",
                record_type="vibration", source="LIVE_HARDWARE", source_timestamp_ms=index * 20,
                host_timestamp_utc="2026-01-01T00:00:00+00:00", ax_g=0.1, ay_g=0.2, az_g=1.0,
                temp_c=None, protocol_version=1, scenario=None))
        for index in range(4):
            db.add(ReadingRow(record_id=f"t-{index:03}", session_id="replay-fixture", machine_id="M01",
                record_type="temperature", source="LIVE_HARDWARE", source_timestamp_ms=index * 1000,
                host_timestamp_utc="2026-01-01T00:00:00+00:00", ax_g=None, ay_g=None, az_g=None,
                temp_c=25.0, protocol_version=1, scenario=None))


def test_replay_timing_seek_speed_and_source_preservation():
    with TestClient(app) as client:
        factory = app.state.database.factory
        seed(factory)
        assert client.get("/api/replay/status").json()["state"] == "STOPPED"
        detail = client.get("/api/replay/sessions/replay-fixture").json()
        assert [item["session_id"] for item in client.get("/api/replay/sessions", params={"q": "fixture"}).json()["sessions"]] == ["replay-fixture"]
        assert client.get("/api/replay/sessions", params={"q": "missing"}).json()["sessions"] == []
        assert detail["duration_ms"] == 3000
        assert detail["vibration_count"] == 151
        assert detail["annotations"][1]["state"] == "MOTOR_OFF"
        assert client.post("/api/replay/select", json={"session_id": "missing"}).status_code == 404
        assert client.post("/api/replay/select", json={"session_id": "replay-fixture"}).json()["state"] == "READY"
        assert client.post("/api/replay/command", json={"action": "speed", "speed": 10}).json()["speed"] == 10
        assert client.post("/api/replay/command", json={"action": "play"}).json()["state"] == "PLAYING"
        assert client.get("/api/system/status").json()["active_data_source"] == "REPLAYED"
        assert client.get("/api/machines/M01/latest").json()["source"] == "REPLAYED"
        assert client.post("/api/simulation/start", json={"scenario": "NORMAL"}).status_code == 409
        time.sleep(.15)
        paused = client.post("/api/replay/command", json={"action": "pause"}).json()
        assert paused["state"] == "PAUSED"
        assert client.get("/api/machines/M01/history", params={"type": "vibration", "limit": 200}).json()["source"] == "REPLAYED"
        assert 0 < paused["elapsed_ms"] < 3000
        before = paused["elapsed_ms"]
        time.sleep(.08)
        assert client.get("/api/replay/status").json()["elapsed_ms"] == before
        assert client.post("/api/replay/command", json={"action": "speed", "speed": 0.5}).json()["speed"] == .5
        assert client.post("/api/replay/command", json={"action": "seek", "position_ms": 2800}).json()["recorded_operating_state"] == "MOTOR_OFF"
        reset = client.get("/api/replay/status").json()
        assert reset["feature"] is None and reset["assessment"] is None and reset["impact"] == []
        assert client.post("/api/replay/command", json={"action": "restart"}).json()["recorded_operating_state"] == "STEADY_RUNNING"
        assert client.post("/api/replay/command", json={"action": "resume"}).json()["state"] == "PLAYING"
        assert client.post("/api/replay/command", json={"action": "speed", "speed": 10}).status_code == 200
        time.sleep(.4)
        ended = client.get("/api/replay/status").json()
        assert ended["state"] == "ENDED"
        assert ended["source"] == "REPLAYED"
        assert all(row["source"] == "REPLAYED" for row in ended["vibration"])
        assert ended["feature"]["quality"]["effective_rate_hz"] == 50
        assert ended["fft"]["fft_rate_hz"] == 50
        assert ended["recorded_operating_state"] == "MOTOR_OFF"
        assert ended["impact"] == []
        service = app.state.replay
        service.speed = .5
        service._last_window_end = None
        service._process()
        assert service.fft.fft_rate_hz == ended["fft"]["fft_rate_hz"]
        service.candidate_normal = True
        service._annotations = service._annotations[:1]
        service.physical_store.model = None
        service._confirmed = True
        service.impact = [{"machine_id": "M01"}]
        service._last_window_end = None
        service._process()
        assert service.assessment["state"] == "UNAVAILABLE"
        assert service.impact == [] and service._confirmed is False
        with factory() as db:
            assert db.scalar(select(func.count()).select_from(ReadingRow).where(ReadingRow.session_id == "replay-fixture")) == 155
            assert db.scalar(select(func.count()).select_from(SessionRow)) == 1
            assert db.scalar(select(func.count()).select_from(OperatingStateRow)) == 2


def test_viewer_can_observe_but_cannot_mutate_replay(monkeypatch):
    monkeypatch.setattr(settings, "auth_enabled", True)
    monkeypatch.setattr(settings, "auth_secret", "a" * 48)
    with TestClient(app) as client:
        factory = app.state.database.factory
        seed(factory)
        with factory.begin() as db:
            db.add(UserRow(user_id="replay-viewer", full_name="Replay Viewer", email="replay@example.test",
                username=None, password_hash=None, role="VIEWER", auth_method="EMAIL_OTP",
                email_verified=True, active=True, created_at=stamp(now()), updated_at=stamp(now())))
        with factory() as db:
            token = issue_session(db, db.get(UserRow, "replay-viewer"))
        client.cookies.set(COOKIE, token)
        client.cookies.set(CSRF_COOKIE, "test-csrf")
        assert client.get("/api/replay/status").status_code == 200
        assert client.get("/api/replay/sessions/replay-fixture").status_code == 200
        headers = {"origin": settings.cors_origins[0], "x-csrf-token": "test-csrf"}
        denied = client.post("/api/replay/select", json={"session_id": "replay-fixture"}, headers=headers)
        assert denied.status_code == 403 and denied.json()["detail"] == "Permission denied"


def test_simulation_replay_uses_only_synthetic_contract():
    with TestClient(app) as client:
        factory = app.state.database.factory
        with factory.begin() as db:
            db.add(SessionRow(session_id="sim-replay", machine_id="M01", source="SIMULATED",
                started_at="2026-01-01T00:00:00+00:00", ended_at="2026-01-01T00:00:02+00:00",
                status="STOPPED", initial_scenario="NORMAL", termination_reason=None))
            db.flush()
            for index in range(201):
                db.add(ReadingRow(record_id=f"s-v-{index:03}", session_id="sim-replay", machine_id="M01",
                    record_type="vibration", source="SIMULATED", source_timestamp_ms=index * 10,
                    host_timestamp_utc="2026-01-01T00:00:00+00:00",
                    ax_g=.1 * math.sin(2 * math.pi * 10 * index / 100),
                    ay_g=.2 * math.sin(2 * math.pi * 12 * index / 100),
                    az_g=1 + .1 * math.sin(2 * math.pi * 15 * index / 100),
                    temp_c=None, protocol_version=1, scenario="NORMAL"))
            for index in range(3):
                db.add(ReadingRow(record_id=f"s-t-{index}", session_id="sim-replay", machine_id="M01",
                    record_type="temperature", source="SIMULATED", source_timestamp_ms=index * 1000,
                    host_timestamp_utc="2026-01-01T00:00:00+00:00", ax_g=None, ay_g=None, az_g=None,
                    temp_c=25, protocol_version=1, scenario="NORMAL"))
        assert client.post("/api/replay/select", json={"session_id": "sim-replay"}).status_code == 200
        service = app.state.replay
        class SyntheticModel:
            def predict(self, values):
                assert values.shape == (1, 10)
                return [1]
            def decision_function(self, values):
                return [.2]
        service.synthetic_store.model = SyntheticModel()
        service.synthetic_store.metadata = SimpleNamespace(model_version="synthetic-test")
        service.physical_store.model = None
        with factory() as db:
            for row in db.scalars(select(ReadingRow).where(ReadingRow.session_id == "sim-replay")
                                  .order_by(ReadingRow.source_timestamp_ms, ReadingRow.record_id)):
                service._deliver(row)
        service._process()
        status = service.status()
        assert status["feature"]["status"] == "READY"
        assert status["fft"]["fft_rate_hz"] == 100
        assert status["assessment"].get("classification") == "NORMAL", (status["assessment"], status["feature"]["model_feature_values"])
        assert status["assessment"]["model_version"] == "synthetic-test"
        assert status["assessment"]["model_id"] == "SYNTHETIC_DEMONSTRATION"
