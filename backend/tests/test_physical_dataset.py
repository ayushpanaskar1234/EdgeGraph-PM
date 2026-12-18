"""Fixture-only checks; no fixture is a physical measurement."""

import json
import sqlite3
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import Settings
from app.database.engine import SCHEMA_VERSION, create_database
from app.graph.engine import DependencyGraph
from app.ingestion.serial_protocol import DeviceInfoWire
from app.ingestion.serial_source import SerialSource
from app.main import app
from app.models.database import FeatureRow, OperatingStateRow, PhysicalSessionRow, SchemaVersion, SessionRow
from app.schemas.processing import AxisFeatures, FeatureWindow, ProcessingState, SamplingQuality
from app.schemas.sensor import DataSource, Freshness
from app.services.physical_dataset import readiness, split_manifest, state_for_window, window_rejection
from scripts.export_physical_features import export


def fixture_window(session_id="s1", start=100, end=2100, source=DataSource.LIVE_HARDWARE):
    axis = AxisFeatures(mean_g=0, std_g=.1, raw_rms_g=.1, dynamic_rms_g=.1,
        peak_to_peak_g=.5, max_abs_dynamic_g=.25, dominant_frequency_hz=10)
    return FeatureWindow(window_id=f"{session_id}-{start}", machine_id="M01", session_id=session_id,
        source=source, scenario="NORMAL" if source == DataSource.SIMULATED else None,
        start_ts_ms=start, end_ts_ms=end, processed_at=datetime.now(timezone.utc),
        status=ProcessingState.READY, x=axis, y=axis, z=axis,
        combined_dynamic_rms_g=.173, temperature_c=25, temperature_freshness=Freshness.FRESH,
        feature_ready=True, model_feature_values=[.1, .1, .1, .5, .5, .5, 10, 10, 10, 25],
        quality=SamplingQuality(status="UNIFORM", target_rate_hz=50, effective_rate_hz=50,
                                fft_rate_hz=50, sample_count=100))


def test_manual_state_boundaries_and_training_guards():
    annotations = [{"state": "STEADY_RUNNING", "effective_ts_ms": 100, "annotated_at_utc": "a"},
                   {"state": "SHUTDOWN", "effective_ts_ms": 2000, "annotated_at_utc": "b"}]
    assert state_for_window(0, 99, annotations) == ("UNKNOWN", False)
    assert state_for_window(100, 1999, annotations) == ("STEADY_RUNNING", False)
    assert state_for_window(100, 2100, annotations) == ("STEADY_RUNNING", True)
    metadata = {"candidate_normal": True, "normal_confirmation": "observed normal operation",
        "calibration_status": "VERIFIED", "firmware_version": "0.2.0",
        "temperature_sensor": "NTC_THERMISTOR", "mounting_description": "insulated motor casing"}
    assert window_rejection(fixture_window(start=100, end=1999), "s1", "M01", annotations, metadata, True) is None
    assert window_rejection(fixture_window(), "s1", "M01", annotations, metadata, True) == "state_transition"
    assert window_rejection(fixture_window(source=DataSource.SIMULATED), "s1", "M01", annotations, metadata, True) == "wrong_source_or_session"
    assert window_rejection(fixture_window(start=100, end=1999), "s2", "M01", annotations, metadata, True) == "wrong_source_or_session"
    assert window_rejection(fixture_window(start=100, end=1999), "s1", "M01", annotations, {**metadata, "candidate_normal": False}, True) == "normal_not_confirmed"
    assert window_rejection(fixture_window(start=100, end=1999), "s1", "M01", annotations, {**metadata, "calibration_status": "UNCALIBRATED"}, True) == "calibration_unverified"


def test_split_and_readiness_require_independent_sessions():
    counts = {"a": 100, "b": 100, "c": 100, "d": 100}
    with pytest.raises(ValueError, match="both"):
        split_manifest(counts, ["a", "b", "c"], ["c"])
    manifest = split_manifest(counts, ["a", "b", "c"], ["d"])
    assert manifest["training_windows"] == 300 and manifest["evaluation_windows"] == 100
    assert readiness(counts, ["a", "b", "c"], ["d"], True, True)["ready"]
    missing = readiness({}, [], [], False, False)
    assert not missing["ready"] and len(missing["blockers"]) == 6


def test_version_one_database_migrates_without_losing_history(tmp_path):
    path = tmp_path / "v1.db"
    engine, factory = create_database(Settings(database_path=path), DependencyGraph())
    with factory.begin() as session:
        session.add(SessionRow(session_id="old", machine_id="M01", source="LIVE_HARDWARE",
                               started_at=datetime.now(timezone.utc).isoformat(), status="STOPPED"))
    engine.dispose()
    with sqlite3.connect(path) as db:
        for name in ("physical_temperature_references", "physical_state_annotations", "physical_session_metadata"):
            db.execute(f"DROP TABLE {name}")
        db.execute("UPDATE schema_version SET version = 1")
    engine, factory = create_database(Settings(database_path=path), DependencyGraph())
    with factory() as session:
        assert session.scalar(select(SchemaVersion.version)) == SCHEMA_VERSION
        assert session.get(SessionRow, "old").source == "LIVE_HARDWARE"
        assert session.get(PhysicalSessionRow, "old") is None
    engine.dispose()


def test_training_export_cannot_promote_unlabelled_fixture(tmp_path):
    path = tmp_path / "fixture.db"
    engine, factory = create_database(Settings(database_path=path), DependencyGraph())
    window = fixture_window()
    with factory.begin() as session:
        session.add(SessionRow(session_id="s1", machine_id="M01", source="LIVE_HARDWARE",
            started_at=datetime.now(timezone.utc).isoformat(), status="STOPPED"))
        session.flush()
        session.add(FeatureRow(window_id=window.window_id, session_id="s1", machine_id="M01",
            source="LIVE_HARDWARE", feature_schema_version=1, start_ts_ms=100, end_ts_ms=2100,
            processed_at=window.processed_at.isoformat(), status="READY", feature_ready=True,
            observed_rate_hz=50, fft_rate_hz=50, sample_count=100, resampled=False,
            payload=window.model_dump(mode="json")))
    engine.dispose()
    metadata = tmp_path / "selection.json"
    metadata.write_text(json.dumps({"sessions": {"s1": {}}}), encoding="utf-8")
    with pytest.raises(ValueError, match="No eligible"):
        export(path, metadata, tmp_path / "training.csv", mode="training")
    assert not (tmp_path / "training.csv").exists()


def test_api_requires_identified_hardware_and_persists_manual_history(monkeypatch):
    with TestClient(app) as client:
        manager = app.state.acquisition
        sid = "physical-api-fixture"
        assert client.post("/api/physical/annotations", json={"session_id": sid, "state": "MOTOR_OFF"}).status_code == 409
        manager.hardware.session_id = sid
        manager.hardware.connection_state = "RECEIVING_DATA"
        manager.hardware.port = "COM3"
        manager.hardware.baud_rate = 115200
        manager.hardware.info = DeviceInfoWire.model_validate({"version": 1, "type": "device_info", "machine_id": "M01",
            "boot_id": "fixture", "firmware_version": "0.2.0", "vibration_target_hz": 50,
            "temperature_target_hz": 1, "adxl345_ok": True, "thermistor_ok": True,
            "temperature_sensor": "NTC_THERMISTOR", "acceleration_unit": "g", "temperature_unit": "C"})
        manager.ingestion.begin_session(sid, DataSource.LIVE_HARDWARE)
        monkeypatch.setattr(SerialSource, "running", property(lambda self: self.connection_state == "RECEIVING_DATA"))
        with app.state.database.factory.begin() as session:
            session.add(SessionRow(session_id=sid, machine_id="M01", source="LIVE_HARDWARE",
                started_at=datetime.now(timezone.utc).isoformat(), status="RUNNING"))
        assert client.post("/api/physical/candidate", json={"session_id": sid,
            "confirm_normal_operation": True, "confirmation": "Observed stable motor run",
            "mounting_description": "Insulated secured casing mount"}).status_code == 409
        first = client.post("/api/physical/annotations", json={"session_id": sid, "state": "MOTOR_OFF"})
        assert first.status_code == 200
        second = client.post("/api/physical/annotations", json={"session_id": sid, "state": "STEADY_RUNNING"})
        assert second.status_code == 200
        assert second.json()["effective_ts_ms"] > first.json()["effective_ts_ms"]
        assert client.post("/api/physical/candidate", json={"session_id": sid,
            "confirm_normal_operation": False, "confirmation": "Observed stable motor run",
            "mounting_description": "Insulated secured casing mount"}).status_code == 422
        assert client.post("/api/physical/candidate", json={"session_id": sid,
            "confirm_normal_operation": True, "confirmation": "Observed stable motor run",
            "mounting_description": "Insulated secured casing mount"}).status_code == 200
        assert client.post("/api/physical/calibration", json={"session_id": sid,
            "confirm_reference_comparison": True, "method": "Compared two stable points with reference",
            "measured_fixed_resistor_ohms": 10000}).status_code == 409
        summary = client.get("/api/physical/collection", params={"session_id": sid}).json()
        assert summary["current_state"] == "STEADY_RUNNING"
        assert summary["candidate_normal"] is True
        assert summary["calibration_status"] == "UNCALIBRATED"
        assert len(summary["annotations"]) == 2
        with app.state.database.factory() as session:
            assert len(list(session.scalars(select(OperatingStateRow)))) == 2


def test_candidate_confirmation_after_shutdown_and_disconnect_preserves_annotations():
    with TestClient(app) as client:
        sid = "historical-running-fixture"
        with app.state.database.factory.begin() as session:
            session.add(SessionRow(session_id=sid, machine_id="M01", source="LIVE_HARDWARE",
                started_at=datetime.now(timezone.utc).isoformat(), ended_at=datetime.now(timezone.utc).isoformat(),
                status="STOPPED"))
            session.flush()
            session.add(PhysicalSessionRow(session_id=sid, firmware_version="0.2.0", boot_id="fixture",
                temperature_sensor="NTC_THERMISTOR", sensor_config={}, calibration_status="UNCALIBRATED",
                candidate_normal=False))
            states = [("MOTOR_OFF", 100), ("STARTUP", 200), ("STEADY_RUNNING", 300),
                      ("SHUTDOWN", 400), ("MOTOR_OFF", 500)]
            for index, (state, timestamp) in enumerate(states):
                session.add(OperatingStateRow(annotation_id=f"fixture-{index}", session_id=sid,
                    state=state, effective_ts_ms=timestamp, annotated_at_utc=datetime.now(timezone.utc).isoformat()))
        before = client.get("/api/physical/collection", params={"session_id": sid}).json()
        assert before["connection_state"] == "DISCONNECTED"
        assert before["current_state"] == "MOTOR_OFF"
        assert not before["candidate_normal"]
        assert client.post("/api/physical/candidate", json={"session_id": sid,
            "confirm_normal_operation": False, "confirmation": "Observed steady normal operation",
            "mounting_description": "Sensor securely mounted on casing"}).status_code == 422
        response = client.post("/api/physical/candidate", json={"session_id": sid,
            "confirm_normal_operation": True, "confirmation": "Observed steady normal operation",
            "mounting_description": "Sensor securely mounted on casing"})
        assert response.status_code == 200
        after = client.get("/api/physical/collection", params={"session_id": sid}).json()
        assert after["candidate_normal"] is True
        assert after["calibration_status"] == "UNCALIBRATED"
        assert after["eligible_training_windows"] == 0
        assert after["annotations"] == before["annotations"]
        with app.state.database.factory() as session:
            assert session.get(PhysicalSessionRow, sid).normal_confirmation == "Observed steady normal operation"
            assert [row.effective_ts_ms for row in session.scalars(select(OperatingStateRow)
                .where(OperatingStateRow.session_id == sid).order_by(OperatingStateRow.effective_ts_ms))] == [100, 200, 300, 400, 500]
