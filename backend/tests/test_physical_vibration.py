"""Nine-feature physical assessment fixtures; never exported as physical training data."""

from datetime import datetime, timezone

import numpy as np
import pytest

from app.core.config import Settings
from app.database.engine import create_database
from app.graph.engine import DependencyGraph
from app.machine_learning.feature_vector import extract_vector
from app.machine_learning.physical_vibration import (
    PHYSICAL_VIBRATION_FEATURES, PHYSICAL_VIBRATION_SCHEMA, PhysicalVibrationDataset,
    load_physical_vibration_dataset, vibration_vector,
)
from app.machine_learning.physical_vibration_trainer import train_experimental_model
from app.machine_learning.model_store import PhysicalModelStore, select_model_status
from app.services.physical_inference import event_sequence, historical_event_snapshots, queue_historical_assessment
from app.api.machine_learning import ExperimentalModeRequest, experimental_mode
from fastapi import HTTPException
from app.models.database import FeatureRow, InferenceRow, OperatingStateRow, PhysicalSessionRow, SessionRow
from app.database.writer import PersistenceWriter
from sqlalchemy import select
from app.schemas.processing import AxisFeatures, FeatureWindow, ProcessingState, SamplingQuality
from app.schemas.sensor import DataSource, Freshness


def example_window(session_id: str, start_ms: int = 100, end_ms: int = 2100) -> FeatureWindow:
    axis = AxisFeatures(mean_g=0, std_g=.1, raw_rms_g=.1, dynamic_rms_g=.1,
                        peak_to_peak_g=.5, max_abs_dynamic_g=.25, dominant_frequency_hz=10)
    return FeatureWindow(window_id=f"{session_id}-{start_ms}", machine_id="M01", session_id=session_id,
        source=DataSource.LIVE_HARDWARE, scenario=None, start_ts_ms=start_ms, end_ts_ms=end_ms,
        processed_at=datetime.now(timezone.utc), status=ProcessingState.READY,
        x=axis, y=axis, z=axis, combined_dynamic_rms_g=.173, temperature_c=None,
        temperature_freshness=Freshness.NO_DATA, feature_ready=False,
        quality=SamplingQuality(status="UNIFORM", target_rate_hz=50, effective_rate_hz=49.5,
                                fft_rate_hz=49.5, sample_count=100))


def test_nine_feature_contract_is_separate_from_uncalibrated_ten_feature_contract():
    window = example_window("physical")
    assert PHYSICAL_VIBRATION_SCHEMA == "physical-vibration-1"
    assert len(PHYSICAL_VIBRATION_FEATURES) == 9
    assert vibration_vector(window, "physical", "M01", 50).tolist() == [.1, .1, .1, .5, .5, .5, 10, 10, 10]
    with pytest.raises(ValueError):
        extract_vector(window)
    with pytest.raises(ValueError, match="wrong_source_or_session"):
        vibration_vector(window.model_copy(update={"source": DataSource.SIMULATED}), "physical", "M01", 50)
    with pytest.raises(ValueError, match="wrong_source_or_session"):
        vibration_vector(window, "another-session", "M01", 50)
    with pytest.raises(ValueError, match="invalid_sampling"):
        vibration_vector(window.model_copy(update={"quality": window.quality.model_copy(update={"effective_rate_hz": 30})}),
                         "physical", "M01", 50)
    with pytest.raises(ValueError, match="missing_vibration_features"):
        vibration_vector(window.model_copy(update={"z": None}), "physical", "M01", 50)


def test_read_only_session_split_and_transition_exclusion(tmp_path):
    database = tmp_path / "fixture.db"
    engine, factory = create_database(Settings(database_path=database), DependencyGraph())
    ids = ["physical-a", "physical-b", "physical-c", "physical-eval"]
    with factory.begin() as session:
        for sid in ids:
            session.add(SessionRow(session_id=sid, machine_id="M01", source="LIVE_HARDWARE",
                started_at=datetime.now(timezone.utc).isoformat(), status="STOPPED"))
        session.flush()
        for sid in ids:
            session.add(PhysicalSessionRow(session_id=sid, firmware_version="0.2.0",
                temperature_sensor="NTC_THERMISTOR", calibration_status="UNCALIBRATED",
                candidate_normal=True, normal_confirmation="Observed normal motor operation",
                mounting_description="Fixture mounting description",
                sensor_config={"vibration_target_hz": 50, "temperature_target_hz": 1}))
            session.add(OperatingStateRow(annotation_id=f"{sid}-start", session_id=sid,
                state="STEADY_RUNNING", effective_ts_ms=100, annotated_at_utc="2026-01-01T00:00:00Z"))
            session.add(OperatingStateRow(annotation_id=f"{sid}-stop", session_id=sid,
                state="SHUTDOWN", effective_ts_ms=3000, annotated_at_utc="2026-01-01T00:00:03Z"))
            for start, end in ((100, 2100), (2000, 4000)):
                window = example_window(sid, start, end)
                session.add(FeatureRow(window_id=window.window_id, session_id=sid, machine_id="M01",
                    source="LIVE_HARDWARE", feature_schema_version=1, start_ts_ms=start,
                    end_ts_ms=end, processed_at=window.processed_at.isoformat(), status="READY",
                    feature_ready=False, observed_rate_hz=49.5, fft_rate_hz=49.5,
                    sample_count=100, resampled=False, payload=window.model_dump(mode="json")))
    engine.dispose()
    result = load_physical_vibration_dataset(database, ids[:3], ids[3])
    assert result.training_vectors.shape == (3, 9)
    assert result.evaluation_vectors.shape == (1, 9)
    assert all(report["excluded_by_reason"] == {"state_transition": 1}
               for report in result.report["session_reports"].values())
    assert result.report["original_target_shortfall"] == {"training_windows": 297, "evaluation_windows": 99}
    assert not result.report["experimental_data_minimum_met"]
    with pytest.raises(ValueError, match="separate evaluation"):
        load_physical_vibration_dataset(database, ids[:3], ids[0])
    engine, factory = create_database(Settings(database_path=database), DependencyGraph())
    writer = PersistenceWriter(Settings(database_path=database), factory, DependencyGraph())
    writer.start()
    saved = queue_historical_assessment({"assessment_kind": "HISTORICAL_OFFLINE",
        "provenance": "EXPERIMENTAL_PHYSICAL_VIBRATION", "current_inference": False,
        "source": "LIVE_HARDWARE", "session_id": ids[3], "model_version": "physical-vibration-1",
        "confirmed_events": 0, "results": [{"window_id": result.evaluation_window_ids[0],
        "classification": "NORMAL", "decision_score": .05, "event_status": "NONE"}]}, writer)
    assert saved["queued_inferences"] == 1
    writer.shutdown()
    with factory() as session:
        row = session.scalar(select(InferenceRow).where(InferenceRow.session_id == ids[3]))
        assert row and row.source == "LIVE_HARDWARE" and row.model_id == "EXPERIMENTAL_PHYSICAL_VIBRATION"
        assert row.payload["historical"] is True
    engine.dispose()


def test_nonfinite_vibration_is_rejected():
    window = example_window("physical")
    broken = window.model_copy(update={"x": window.x.model_copy(update={"dominant_frequency_hz": np.nan})})
    with pytest.raises(ValueError, match="nonfinite_vibration_features"):
        vibration_vector(broken, "physical", "M01", 50)


def test_experimental_trainer_keeps_separate_artifact_and_reports_holdout(tmp_path):
    # Generated fixture vectors remain in a temporary directory, never in physical data.
    rng = np.random.default_rng(3)
    report = {"experimental_data_minimum_met": True, "source": "LIVE_HARDWARE",
              "physical_schema": PHYSICAL_VIBRATION_SCHEMA,
              "feature_names": list(PHYSICAL_VIBRATION_FEATURES),
              "training_sessions": ["a", "b", "c"], "evaluation_sessions": ["d"],
              "training_windows": 166, "evaluation_windows": 77,
              "original_targets": {"training_windows": 300, "evaluation_windows": 100}}
    dataset = PhysicalVibrationDataset(rng.uniform(.01, 1, (166, 9)),
                                       rng.uniform(.01, 1, (77, 9)), report)
    output = tmp_path / "physical_vibration"
    result = train_experimental_model(dataset, output)
    assert result["label"] == "EXPERIMENTAL_PHYSICAL_VIBRATION"
    assert result["evaluation"]["normal_predictions"] + result["evaluation"]["anomaly_predictions"] == 77
    assert (output / "isolation_forest_v1.joblib").exists()
    assert result["feature_names"] == list(PHYSICAL_VIBRATION_FEATURES)
    with pytest.raises(FileExistsError):
        train_experimental_model(dataset, output)
    invalid = PhysicalVibrationDataset(dataset.training_vectors, dataset.evaluation_vectors,
                                       {**report, "evaluation_sessions": ["a"]})
    with pytest.raises(ValueError, match="overlapping"):
        train_experimental_model(invalid, tmp_path / "invalid")

    store = PhysicalModelStore(Settings(model_directory=tmp_path))
    store.load()
    assert store.status()["state"] == "READY"
    assert store.status()["feature_count"] == 9
    missing = PhysicalModelStore(Settings(model_directory=tmp_path / "absent"))
    missing.load()
    assert missing.status()["state"] == "NOT_TRAINED"
    separate = tmp_path / "physical_vibration"
    import json
    metadata_file = separate / "isolation_forest_v1.metadata.json"
    metadata = json.loads(metadata_file.read_text())
    metadata["feature_names"][0] = "wrong_axis"
    metadata_file.write_text(json.dumps(metadata))
    store.load()
    assert store.status()["state"] == "INCOMPATIBLE"


def test_historical_event_and_graph_rules_are_separate_from_live_mode():
    states = event_sequence([-1, -1, 1, 1, 1])
    assert states == ["PENDING", "CONFIRMED", "CONTINUING", "CONTINUING", "RESOLVED"]
    snapshots = historical_event_snapshots(states, DependencyGraph())
    assert [s["status"] for s in snapshots] == ["CONFIRMED", "RESOLVED"]
    assert snapshots[0]["historical"] and len(snapshots[0]["affected"]) > 1
    assert snapshots[1]["affected"] == []
    assert event_sequence([1, 1, 1]) == ["NONE", "NONE", "NONE"]
    with pytest.raises(HTTPException) as blocked:
        experimental_mode(ExperimentalModeRequest(enabled=True), None)
    assert blocked.value.status_code == 409


def test_source_selection_never_falls_back_to_synthetic_for_physical_data():
    synthetic = {"available": True, "model_id": "synthetic", "reason": None}
    physical = {"available": True, "model_id": "physical", "reason": None,
                "live_inference_reason": "Electrical setup unverified"}
    sim = select_model_status("SIMULATED", synthetic, physical, "UNKNOWN", True)
    assert sim["active_model"]["model_id"] == "synthetic" and sim["current_inference_eligible"]
    live = select_model_status("LIVE_HARDWARE", synthetic, physical, "STEADY_RUNNING", True)
    assert live["active_model"]["model_id"] == "physical" and not live["current_inference_eligible"]
    assert "unverified" in live["reason"]
    off = select_model_status("LIVE_HARDWARE", synthetic, physical, "MOTOR_OFF", False)
    assert "MOTOR_OFF" in off["reason"]
    absent = select_model_status("LIVE_HARDWARE", synthetic, {**physical, "available": False, "reason": "Missing"}, "STEADY_RUNNING", False)
    assert absent["reason"] == "Missing"
    replay = select_model_status("REPLAYED", synthetic, physical, "UNKNOWN", False)
    assert replay["active_model"] is None and replay["reason"] == "REPLAYED is unsupported"
