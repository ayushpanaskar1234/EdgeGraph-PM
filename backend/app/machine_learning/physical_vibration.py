"""Offline, vibration-only physical dataset contract. Never used by live inference."""

from collections import Counter
from contextlib import closing
from dataclasses import dataclass, field
import json
import sqlite3
from pathlib import Path

import numpy as np

from app.schemas.processing import FEATURE_SCHEMA_VERSION, ML_FEATURE_COLUMNS, FeatureWindow, ProcessingState
from app.schemas.sensor import DataSource
from app.services.physical_dataset import state_for_window

PHYSICAL_VIBRATION_SCHEMA = "physical-vibration-1"
PHYSICAL_VIBRATION_FEATURES = (
    "dynamic_rms_x", "dynamic_rms_y", "dynamic_rms_z",
    "peak_to_peak_x", "peak_to_peak_y", "peak_to_peak_z",
    "dominant_frequency_x", "dominant_frequency_y", "dominant_frequency_z",
)
EXPERIMENTAL_MINIMUM = {"training_sessions": 3, "evaluation_sessions": 1,
                        "windows_per_training_session": 40, "training_windows": 150,
                        "evaluation_windows": 50}


@dataclass
class PhysicalVibrationDataset:
    training_vectors: np.ndarray
    evaluation_vectors: np.ndarray
    report: dict
    evaluation_window_ids: list[str] = field(default_factory=list)


def vibration_vector(window: FeatureWindow, session_id: str, machine_id: str,
                     target_rate_hz: float) -> np.ndarray:
    """Validate the nine physical inputs independently of uncalibrated temperature."""
    if (window.source != DataSource.LIVE_HARDWARE or window.scenario is not None or
            window.session_id != session_id or window.machine_id != machine_id):
        raise ValueError("wrong_source_or_session")
    if window.feature_schema_version != FEATURE_SCHEMA_VERSION or tuple(window.model_feature_columns) != ML_FEATURE_COLUMNS:
        raise ValueError("incompatible_stored_schema")
    if window.status != ProcessingState.READY:
        raise ValueError("not_ready")
    quality = window.quality
    if (quality.status not in ("UNIFORM", "RESAMPLED") or quality.effective_rate_hz is None or
            quality.fft_rate_hz is None or quality.sample_count < 64 or
            not np.isfinite(quality.effective_rate_hz) or not np.isfinite(quality.fft_rate_hz) or
            not 0.9 * target_rate_hz <= quality.effective_rate_hz <= 1.1 * target_rate_hz or
            quality.fft_rate_hz <= 0):
        raise ValueError("invalid_sampling")
    axes = (window.x, window.y, window.z)
    if any(axis is None for axis in axes):
        raise ValueError("missing_vibration_features")
    values = [*(axis.dynamic_rms_g for axis in axes),
              *(axis.peak_to_peak_g for axis in axes),
              *(axis.dominant_frequency_hz for axis in axes)]
    if any(value is None for value in values):
        raise ValueError("missing_vibration_features")
    vector = np.asarray(values, dtype=np.float64)
    if vector.shape != (9,) or not np.all(np.isfinite(vector)):
        raise ValueError("nonfinite_vibration_features")
    if (np.any(vector[:6] < 0) or np.any(vector[6:] < 0) or
            np.any(vector[6:] > quality.fft_rate_hz / 2 + 1e-6)):
        raise ValueError("invalid_vibration_features")
    if window.model_feature_values is not None and len(window.model_feature_values) >= 9:
        stored = np.asarray(window.model_feature_values[:9], dtype=np.float64)
        if not np.all(np.isfinite(stored)) or not np.allclose(vector, stored, rtol=1e-9, atol=1e-12):
            raise ValueError("stored_feature_mismatch")
    return vector


def load_physical_vibration_dataset(database: Path, training_sessions: list[str],
                                    evaluation_session: str) -> PhysicalVibrationDataset:
    """Read-only extraction from four explicitly assigned SQLite sessions."""
    if len(training_sessions) != 3 or len(set(training_sessions)) != 3 or evaluation_session in training_sessions:
        raise ValueError("Specify three distinct training sessions and a separate evaluation session")
    ids = [*training_sessions, evaluation_session]
    vectors: dict[str, list[np.ndarray]] = {}
    window_ids: dict[str, list[str]] = {}
    session_reports: dict[str, dict] = {}
    with closing(sqlite3.connect(f"{database.resolve(strict=True).as_uri()}?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        for sid in ids:
            parent = db.execute("SELECT machine_id, source, status FROM monitoring_sessions WHERE session_id=?", (sid,)).fetchone()
            if parent is None or parent["source"] != DataSource.LIVE_HARDWARE.value or parent["status"] != "STOPPED":
                raise ValueError(f"{sid}: a saved STOPPED LIVE_HARDWARE session is required")
            stored = db.execute("SELECT * FROM physical_session_metadata WHERE session_id=?", (sid,)).fetchone()
            if stored is None or not stored["candidate_normal"] or not stored["normal_confirmation"]:
                raise ValueError(f"{sid}: explicit normal candidate confirmation is required")
            metadata = dict(stored)
            if metadata["firmware_version"] != "0.2.0" or metadata["temperature_sensor"] != "NTC_THERMISTOR":
                raise ValueError(f"{sid}: incompatible firmware or sensor metadata")
            if not metadata["mounting_description"]:
                raise ValueError(f"{sid}: mounting description is missing")
            config = json.loads(metadata["sensor_config"])
            target_rate = config.get("vibration_target_hz")
            if not isinstance(target_rate, (int, float)) or not np.isfinite(target_rate) or target_rate <= 0:
                raise ValueError(f"{sid}: valid vibration sampling configuration is required")
            annotations = [dict(row) for row in db.execute(
                "SELECT state, effective_ts_ms, annotated_at_utc FROM physical_state_annotations "
                "WHERE session_id=? ORDER BY effective_ts_ms, annotated_at_utc", (sid,))]
            if not any(row["state"] == "STEADY_RUNNING" for row in annotations):
                raise ValueError(f"{sid}: no saved STEADY_RUNNING annotation")
            reading_counts = dict(db.execute("SELECT record_type, COUNT(*) FROM sensor_readings "
                                     "WHERE session_id=? GROUP BY record_type", (sid,)).fetchall())
            steady_duration_ms = sum(
                annotations[index + 1]["effective_ts_ms"] - item["effective_ts_ms"]
                for index, item in enumerate(annotations[:-1]) if item["state"] == "STEADY_RUNNING")
            excluded = Counter()
            accepted: list[np.ndarray] = []
            accepted_ids: list[str] = []
            observed_rates: list[float] = []
            total = 0
            ready = 0
            for row in db.execute("SELECT payload FROM feature_windows WHERE session_id=? ORDER BY start_ts_ms, window_id", (sid,)):
                total += 1
                try:
                    window = FeatureWindow.model_validate(json.loads(row["payload"]))
                except (ValueError, TypeError):
                    excluded["invalid_payload"] += 1
                    continue
                if window.status == ProcessingState.READY:
                    ready += 1
                try:
                    vector = vibration_vector(window, sid, parent["machine_id"], float(target_rate))
                except ValueError as exc:
                    excluded[str(exc)] += 1
                    continue
                state, crosses = state_for_window(window.start_ts_ms, window.end_ts_ms, annotations)
                if crosses:
                    excluded["state_transition"] += 1
                elif state != "STEADY_RUNNING":
                    excluded[f"state_{state.lower()}"] += 1
                else:
                    accepted.append(vector)
                    accepted_ids.append(window.window_id)
                    observed_rates.append(window.quality.effective_rate_hz)
            vectors[sid] = accepted
            window_ids[sid] = accepted_ids
            session_reports[sid] = {"source": parent["source"], "status": parent["status"],
                "firmware_version": metadata["firmware_version"], "temperature_sensor": metadata["temperature_sensor"],
                "calibration_status": metadata["calibration_status"], "candidate_normal": True,
                "normal_confirmation": metadata["normal_confirmation"],
                "mounting_description": metadata["mounting_description"], "sensor_config": config,
                "annotations": [{"state": item["state"], "effective_ts_ms": item["effective_ts_ms"]} for item in annotations],
                "steady_running_duration_seconds": steady_duration_ms / 1000,
                "vibration_readings": reading_counts.get("vibration", 0),
                "temperature_readings": reading_counts.get("temperature", 0),
                "total_windows": total, "ready_windows": ready, "invalid_windows": total - ready,
                "eligible_windows": len(accepted),
                "excluded_by_reason": dict(sorted(excluded.items())),
                "observed_rate_hz_min": min(observed_rates) if observed_rates else None,
                "observed_rate_hz_mean": float(np.mean(observed_rates)) if observed_rates else None,
                "observed_rate_hz_max": max(observed_rates) if observed_rates else None}
    training = np.asarray([v for sid in training_sessions for v in vectors[sid]], dtype=np.float64).reshape(-1, 9)
    evaluation = np.asarray(vectors[evaluation_session], dtype=np.float64).reshape(-1, 9)
    original_shortfall = {"training_windows": max(0, 300 - len(training)),
                          "evaluation_windows": max(0, 100 - len(evaluation))}
    experimental_blockers = []
    if any(len(vectors[sid]) < EXPERIMENTAL_MINIMUM["windows_per_training_session"] for sid in training_sessions):
        experimental_blockers.append("Each training session needs at least 40 eligible windows")
    if len(training) < EXPERIMENTAL_MINIMUM["training_windows"]:
        experimental_blockers.append("Experimental training needs at least 150 eligible windows")
    if len(evaluation) < EXPERIMENTAL_MINIMUM["evaluation_windows"]:
        experimental_blockers.append("Experimental evaluation needs at least 50 eligible windows")
    configurations = [json.dumps(session_reports[sid]["sensor_config"], sort_keys=True) for sid in ids]
    mountings = [session_reports[sid]["mounting_description"] for sid in ids]
    if len(set(configurations)) != 1 or len(set(mountings)) != 1:
        experimental_blockers.append("Sensor configuration or documented mounting differs across sessions")
    report = {"source": DataSource.LIVE_HARDWARE.value, "physical_schema": PHYSICAL_VIBRATION_SCHEMA,
        "feature_names": list(PHYSICAL_VIBRATION_FEATURES), "training_sessions": training_sessions,
        "evaluation_sessions": [evaluation_session], "training_windows": len(training),
        "evaluation_windows": len(evaluation), "session_reports": session_reports,
        "total_vibration_readings": sum(session_reports[sid]["vibration_readings"] for sid in ids),
        "total_temperature_readings": sum(session_reports[sid]["temperature_readings"] for sid in ids),
        "total_ready_windows": sum(session_reports[sid]["ready_windows"] for sid in ids),
        "total_invalid_windows": sum(session_reports[sid]["invalid_windows"] for sid in ids),
        "training_steady_duration_seconds": sum(session_reports[sid]["steady_running_duration_seconds"] for sid in training_sessions),
        "evaluation_steady_duration_seconds": session_reports[evaluation_session]["steady_running_duration_seconds"],
        "original_targets": {"training_windows": 300, "evaluation_windows": 100},
        "original_target_shortfall": original_shortfall,
        "experimental_minimum": EXPERIMENTAL_MINIMUM, "experimental_data_blockers": experimental_blockers,
        "experimental_data_minimum_met": not experimental_blockers,
        "temperature_calibration": "UNCALIBRATED; excluded from this nine-feature contract",
        "ten_feature_training_approved": False}
    return PhysicalVibrationDataset(training, evaluation, report, window_ids[evaluation_session])
