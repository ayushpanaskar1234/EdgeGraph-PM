"""Offline experimental training. This module is never loaded by live inference."""

import hashlib
import json
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import IsolationForest

from app.machine_learning.physical_vibration import (
    PHYSICAL_VIBRATION_FEATURES, PHYSICAL_VIBRATION_SCHEMA, PhysicalVibrationDataset,
)

MODEL_LABEL = "EXPERIMENTAL_PHYSICAL_VIBRATION"
HYPERPARAMETERS = {"n_estimators": 150, "contamination": 0.03, "random_state": 42}


def train_experimental_model(dataset: PhysicalVibrationDataset, output_dir: Path) -> dict:
    """Fit only the assigned training sessions; score the independent session once."""
    report = dataset.report
    train = dataset.training_vectors
    evaluation = dataset.evaluation_vectors
    if not report.get("experimental_data_minimum_met"):
        raise ValueError("Experimental dataset minimum is not met")
    if (report.get("source") != "LIVE_HARDWARE" or
            report.get("physical_schema") != PHYSICAL_VIBRATION_SCHEMA or
            report.get("feature_names") != list(PHYSICAL_VIBRATION_FEATURES) or
            len(report.get("training_sessions", [])) != 3 or
            len(report.get("evaluation_sessions", [])) != 1 or
            set(report["training_sessions"]) & set(report["evaluation_sessions"])):
        raise ValueError("Incompatible or overlapping physical dataset")
    if (train.shape != (report["training_windows"], 9) or
            evaluation.shape != (report["evaluation_windows"], 9) or
            not np.isfinite(train).all() or not np.isfinite(evaluation).all()):
        raise ValueError("Invalid physical feature vectors")

    model_path = output_dir / "isolation_forest_v1.joblib"
    metadata_path = output_dir / "isolation_forest_v1.metadata.json"
    if model_path.exists() or metadata_path.exists():
        raise FileExistsError("Experimental model artifact already exists")
    model = IsolationForest(**HYPERPARAMETERS)
    model.fit(train)
    prediction = model.predict(evaluation)
    score = model.decision_function(evaluation)
    if not np.isfinite(score).all():
        raise ValueError("Nonfinite evaluation scores")
    evaluation_result = {
        "normal_predictions": int(np.count_nonzero(prediction == 1)),
        "anomaly_predictions": int(np.count_nonzero(prediction == -1)),
        "decision_score": {"min": float(np.min(score)), "max": float(np.max(score)),
                           "mean": float(np.mean(score)), "median": float(np.median(score))},
        "interpretation": "Held-out candidate-normal windows only; no fault-detection accuracy measured",
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, model_path)
    digest = hashlib.sha256(model_path.read_bytes()).hexdigest()
    metadata = {
        "label": MODEL_LABEL, "schema": PHYSICAL_VIBRATION_SCHEMA,
        "feature_names": list(PHYSICAL_VIBRATION_FEATURES), "feature_count": 9,
        "model_file": model_path.name, "model_sha256": digest,
        "training": report, "hyperparameters": HYPERPARAMETERS,
        "evaluation": evaluation_result,
        "hardware_observations": {
            "reported_by": "user", "motor_operating_voltage_v": "3-6",
            "motor_held_firmly_stable": True, "motor_unloaded_normal_operation": True,
            "adxl345_and_ntc_on_motor_casing": True,
            "motor_supply_independent_of_esp32_usb": True,
            "unverified": ["motor current rating", "measured supply voltage",
                           "repeatable fixed mounting", "switch or driver current rating"],
        },
        "limitations": [
            "Experimental dataset is below approved 300/100 window targets",
            "Temperature remains uncalibrated and is excluded from model features",
            "Hand-held motor position is not repeatable fixed mounting",
            "Normal-only evaluation cannot establish fault-detection accuracy",
            "No live physical inference is enabled",
        ],
    }
    try:
        metadata_path.write_text(json.dumps(metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    except Exception:
        model_path.unlink()
        raise
    return metadata
