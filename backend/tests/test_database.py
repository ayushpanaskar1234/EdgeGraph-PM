"""Isolated persistence, writer, restart, and history API tests."""

from datetime import datetime, timezone
import time
import pytest

from fastapi.testclient import TestClient
from sqlalchemy import func, select, text

from app.core.config import Settings, settings
from app.database.engine import SCHEMA_VERSION, create_database
from app.database.writer import PersistenceWriter
from app.graph.engine import DependencyGraph
from app.main import app
from app.models.database import (Base, EdgeRow, EventRow, FeatureRow, ImpactRow, InferenceRow,
                                 MachineRow, ReadingRow, SessionRow)
from app.schemas.machine_learning import AnomalyEvent, AnomalyResult
from app.schemas.processing import FeatureWindow, SamplingQuality, ProcessingState
from app.schemas.sensor import DataSource, VibrationRecord


def test_database_initialization_and_seed(tmp_path):
    config = Settings(database_path=tmp_path / "demo.db")
    graph = DependencyGraph()
    engine, factory = create_database(config, graph)
    with factory() as session:
        assert len(Base.metadata.tables) == 18
        assert session.scalar(select(func.count()).select_from(MachineRow)) == 5
        assert session.scalar(select(func.count()).select_from(EdgeRow)) == 5
        assert session.execute(text("PRAGMA foreign_keys")).scalar_one() == 1
        assert session.execute(text("PRAGMA journal_mode")).scalar_one().lower() == "wal"
    engine.dispose()
    engine, factory = create_database(config, graph)
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(MachineRow)) == 5
        assert session.scalar(select(func.count()).select_from(EdgeRow)) == 5
    engine.dispose()


def test_writer_order_dedup_event_and_snapshot(tmp_path, monkeypatch):
    config = Settings(database_path=tmp_path / "writer.db")
    graph = DependencyGraph()
    engine, factory = create_database(config, graph)
    writer = PersistenceWriter(config, factory, graph)
    assert writer.status(True, None)["schema_version"] == SCHEMA_VERSION
    writer.start()
    now = datetime.now(timezone.utc)
    writer.submit("session_start", {"session_id": "s1", "machine_id": "M01", "source": "SIMULATED",
        "started_at": now.isoformat(), "ended_at": None, "status": "RUNNING", "initial_scenario": "NORMAL", "termination_reason": None})
    record = VibrationRecord(record_id="r1", version=1, type="vibration", machine_id="M01", session_id="s1",
        source=DataSource.SIMULATED, ts_ms=10, host_received_at=now, scenario="NORMAL", ax_g=.1, ay_g=.2, az_g=1.0)
    writer.sensor(record)
    writer.sensor(record)
    window = FeatureWindow(window_id="w1", machine_id="M01", session_id="s1", source=DataSource.SIMULATED,
        scenario="NORMAL", start_ts_ms=0, end_ts_ms=2000, processed_at=now, status=ProcessingState.READY,
        quality=SamplingQuality(status="UNIFORM", target_rate_hz=100, effective_rate_hz=80, fft_rate_hz=80,
                                sample_count=160), temperature_freshness="NO_DATA", feature_ready=False)
    writer.feature(window)
    result = AnomalyResult(window_id="w1", machine_id="M01", session_id="s1", source=DataSource.SIMULATED,
        feature_schema_version=1, inferred_at=now, model_id="demo", model_version="1", raw_prediction=-1,
        classification="ANOMALY", decision_function_score=-.1)
    writer.inference(result)
    writer.inference(result)
    event = AnomalyEvent(event_id="e1", machine_id="M01", session_id="s1", source=DataSource.SIMULATED,
        first_detected_at=now, confirmed_at=now, last_updated_at=now, model_id="demo", model_version="1",
        status="ACTIVE", latest_score=-.1, suggested_inspection="Inspect")
    writer.anomaly_event(event, snapshot=True)
    writer.anomaly_event(event, snapshot=False)
    event.status = "RESOLVED"
    event.resolved_at = now
    writer.anomaly_event(event, snapshot=True)
    writer.submit("session_end", {"session_id": "s1", "status": "STOPPED", "ended_at": now.isoformat(),
                                  "termination_reason": "Acquisition stopped"})
    writer.shutdown()
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(ReadingRow)) == 1
        assert session.scalar(select(func.count()).select_from(FeatureRow)) == 1
        assert session.scalar(select(func.count()).select_from(InferenceRow)) == 1
        assert session.scalar(select(func.count()).select_from(EventRow)) == 1
        assert session.scalar(select(func.count()).select_from(ImpactRow)) == 2
        assert session.get(EventRow, "e1").status == "RESOLVED"
        assert session.get(SessionRow, "s1").status == "STOPPED"
        active = session.get(ImpactRow, "e1:ACTIVE")
        assert next(item for item in active.payload["affected"] if item["machine_id"] == "M04")["dependency_impact_index"] == pytest.approx(.56)
    assert writer.persisted_sensor_records == 1
    assert 1 <= writer.write_batches < writer.persisted_operations
    engine.dispose()
    monkeypatch.setattr(settings, "database_path", config.database_path)
    with TestClient(app) as client:
        assert client.get("/api/history/alerts", params={"session_id": "s1", "status": "RESOLVED"}).json()["total"] == 1
        assert client.get("/api/history/alerts/e1").json()["event"]["event_id"] == "e1"
        impact = client.get("/api/history/alerts/e1/impact").json()["snapshots"]
        assert {row["impact_state"] for row in impact} == {"ACTIVE", "RESOLVED"}


def test_overflow_and_rollback_are_visible(tmp_path):
    config = Settings(database_path=tmp_path / "overflow.db", persistence_queue_capacity=100, persistence_sensor_limit=50)
    engine, factory = create_database(config, DependencyGraph())
    writer = PersistenceWriter(config, factory, DependencyGraph())
    for number in range(50):
        assert writer.submit("sensor", {"record_id": str(number)})
    assert not writer.submit("sensor", {"record_id": "overflow"})
    assert writer.status(True, None)["dropped_records"] == 1
    writer._commit_batch([writer.queue.get_nowait()])
    assert writer.status(True, None)["failed_operations"] == 1
    assert writer.status(True, None)["state"] == "DEGRADED"
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(ReadingRow)) == 0
    engine.dispose()


def test_interrupted_session_and_active_event_reconciled(tmp_path):
    config = Settings(database_path=tmp_path / "interrupted.db")
    graph = DependencyGraph()
    engine, factory = create_database(config, graph)
    now = datetime.now(timezone.utc).isoformat()
    with factory.begin() as session:
        session.add(SessionRow(session_id="interrupted", machine_id="M01", source="SIMULATED",
            started_at=now, status="RUNNING", initial_scenario="NORMAL"))
        session.flush()
        session.add(EventRow(event_id="active", session_id="interrupted", machine_id="M01", source="SIMULATED",
            status="ACTIVE", confirmed_at=now, last_updated_at=now,
            payload={"status": "ACTIVE", "event_id": "active", "last_updated_at": now}))
    engine.dispose()
    engine, factory = create_database(config, graph)
    with factory() as session:
        stored_session = session.get(SessionRow, "interrupted")
        stored_event = session.get(EventRow, "active")
        assert stored_session.status == "INTERRUPTED"
        assert stored_session.ended_at is not None
        assert "exact end time unknown" in stored_session.termination_reason
        assert stored_event.status == "ENDED"
        assert stored_event.payload["status"] == "ENDED"
        assert "restart" in stored_event.payload["resolution_reason"]
    engine.dispose()


def test_live_history_survives_restart(tmp_path, monkeypatch):
    database_path = tmp_path / "restart.db"
    monkeypatch.setattr(settings, "database_path", database_path)
    with TestClient(app) as client:
        assert client.get("/api/database/status").json()["available"] is True
        first = client.post("/api/simulation/start", json={"scenario": "NORMAL"}).json()["session_id"]
        assert client.post("/api/simulation/start", json={"scenario": "NORMAL"}).json()["session_id"] == first
        time.sleep(2.6)
        client.post("/api/simulation/stop")
    with TestClient(app) as client:
        summary = client.get("/api/history/sessions", params={"source": "SIMULATED"}).json()
        assert summary["total"] == 1
        assert summary["sessions"][0]["session_id"] == first
        assert summary["sessions"][0]["status"] == "STOPPED"
        detail = client.get(f"/api/history/sessions/{first}").json()
        assert detail["vibration_count"] > 0
        assert detail["temperature_count"] > 0
        assert detail["historical"] is True
        readings = client.get(f"/api/history/sessions/{first}/readings",
                              params={"record_type": "vibration", "limit": 2}).json()
        assert readings["total"] == detail["vibration_count"]
        assert len(readings["records"]) == 2
        assert all(row["source"] == "SIMULATED" for row in readings["records"])
        assert client.get(f"/api/history/sessions/{first}/features").status_code == 200
        assert client.get(f"/api/history/sessions/{first}/inferences").status_code == 200
        assert client.get("/api/history/alerts").status_code == 200
        assert client.get("/api/history/sessions/missing").status_code == 404
        assert client.get("/api/history/alerts/missing").status_code == 404
        assert client.get("/api/history/sessions", params={"limit": 501}).status_code == 422
        assert client.get("/api/system/status").json()["machine_condition"] == "NOT_EVALUATED"
        second = client.post("/api/simulation/start", json={"scenario": "NORMAL"}).json()["session_id"]
        assert second != first
