"""Export validated physical feature windows with explicit session metadata.

Run from backend/: python scripts/export_physical_features.py --help
"""

import argparse
import csv
import json
import sqlite3
import sys
import statistics
from collections import Counter
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.machine_learning.feature_vector import extract_vector
from app.schemas.processing import FEATURE_SCHEMA_VERSION, ML_FEATURE_COLUMNS, FeatureWindow, ProcessingState
from app.schemas.sensor import DataSource, Freshness
from app.services.physical_dataset import state_for_window, window_rejection

OPERATING_STATES = {"STATIONARY", "STEADY_RUNNING", "STARTUP", "SHUTDOWN"}
FIELDS = ("session_id", "window_id", "machine_id", "source", "operating_state",
          "start_ts_ms", "end_ts_ms", "processed_at", "feature_schema_version",
          "quality_status", "effective_rate_hz", "target_rate_hz", "sample_count",
          "temperature_freshness", "firmware_version", "calibration_status",
          "normal_operation_confirmed", *ML_FEATURE_COLUMNS)


def export(db_path: Path, metadata_path: Path, output_path: Path, mode: str = "review") -> dict:
    if mode not in ("review", "training"):
        raise ValueError("Mode must be review or training")
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    sessions = metadata.get("sessions")
    if not isinstance(sessions, dict) or not sessions:
        raise ValueError("Metadata requires a nonempty sessions object")
    states = set()
    for session_id, details in sessions.items():
        if not isinstance(details, dict) or not isinstance(session_id, str):
            raise ValueError("Invalid session metadata")
        if mode == "review":
            for key in ("firmware_version", "temperature_sensor", "calibration_status", "operating_state", "sensor_config"):
                if not details.get(key):
                    raise ValueError(f"{session_id}: missing {key}")
            if details["operating_state"] not in OPERATING_STATES or not isinstance(details["sensor_config"], dict):
                raise ValueError(f"{session_id}: invalid operating state or sensor config")
            states.add(details["operating_state"])
    if mode == "review" and len(states) != 1:
        raise ValueError("Export one operating state at a time to keep sessions separate")
    if output_path.exists() or output_path.with_suffix(output_path.suffix + ".json").exists():
        raise FileExistsError("Output CSV or metadata sidecar already exists")

    db_path = db_path.resolve(strict=True)
    rows = []
    rejected = Counter()
    actual_sessions = {}
    counts = {"sessions_requested": len(sessions), "windows_seen": 0, "windows_exported": 0,
              "excluded_nonready_or_incomplete": 0, "excluded_stale_temperature": 0,
              "excluded_invalid_quality": 0, "excluded_incompatible_schema": 0}
    with closing(sqlite3.connect(f"{db_path.as_uri()}?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        for session_id in sorted(sessions):
            parent = db.execute("SELECT machine_id, source FROM monitoring_sessions WHERE session_id = ?", (session_id,)).fetchone()
            if parent is None or parent["source"] != DataSource.LIVE_HARDWARE.value:
                raise ValueError(f"{session_id}: session missing or not LIVE_HARDWARE")
            stored_metadata = None
            annotations = []
            if mode == "training":
                tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if not {"physical_session_metadata", "physical_state_annotations"}.issubset(tables):
                    raise ValueError("Database has no persisted physical annotations; open it with the current backend first")
                stored = db.execute("SELECT * FROM physical_session_metadata WHERE session_id = ?", (session_id,)).fetchone()
                if stored:
                    stored_metadata = dict(stored)
                annotations = [dict(row) for row in db.execute(
                    "SELECT state, effective_ts_ms, annotated_at_utc FROM physical_state_annotations "
                    "WHERE session_id = ? ORDER BY effective_ts_ms, annotated_at_utc", (session_id,))]
                actual_sessions[session_id] = {"firmware_version": stored_metadata["firmware_version"] if stored_metadata else None,
                    "temperature_sensor": stored_metadata["temperature_sensor"] if stored_metadata else None,
                    "calibration_status": stored_metadata["calibration_status"] if stored_metadata else "UNCALIBRATED",
                    "candidate_normal": bool(stored_metadata["candidate_normal"]) if stored_metadata else False,
                    "normal_operation_confirmed": bool(stored_metadata["normal_confirmation"]) if stored_metadata else False,
                    "mounting_description": stored_metadata["mounting_description"] if stored_metadata else None,
                    "sensor_config": json.loads(stored_metadata["sensor_config"]) if stored_metadata and stored_metadata["sensor_config"] else None,
                    "annotations": annotations}
            for stored in db.execute("SELECT payload FROM feature_windows WHERE session_id = ? ORDER BY start_ts_ms, window_id", (session_id,)):
                counts["windows_seen"] += 1
                try:
                    window = FeatureWindow.model_validate(json.loads(stored["payload"]))
                except (ValueError, TypeError):
                    counts["excluded_incompatible_schema"] += 1
                    rejected["invalid_payload"] += 1
                    continue
                if mode == "training":
                    reason = window_rejection(window, session_id, parent["machine_id"], annotations, stored_metadata, True)
                    if reason:
                        rejected[reason] += 1
                        continue
                    operating_state, _ = state_for_window(window.start_ts_ms, window.end_ts_ms, annotations)
                else:
                    operating_state = sessions[session_id]["operating_state"]
                if (window.session_id != session_id or window.machine_id != parent["machine_id"] or
                        window.source != DataSource.LIVE_HARDWARE or window.scenario is not None or
                        window.feature_schema_version != FEATURE_SCHEMA_VERSION or
                        tuple(window.model_feature_columns) != ML_FEATURE_COLUMNS):
                    counts["excluded_incompatible_schema"] += 1
                    rejected["incompatible_schema"] += 1
                    continue
                if window.status != ProcessingState.READY or not window.feature_ready:
                    counts["excluded_nonready_or_incomplete"] += 1
                    rejected["nonready_or_incomplete"] += 1
                    continue
                if window.temperature_freshness != Freshness.FRESH:
                    counts["excluded_stale_temperature"] += 1
                    rejected["stale_temperature"] += 1
                    continue
                if window.quality.status not in ("UNIFORM", "RESAMPLED") or window.quality.effective_rate_hz is None:
                    counts["excluded_invalid_quality"] += 1
                    rejected["invalid_quality"] += 1
                    continue
                try:
                    values = extract_vector(window)
                except ValueError:
                    counts["excluded_nonready_or_incomplete"] += 1
                    rejected["missing_or_nonfinite_feature"] += 1
                    continue
                rows.append(dict(zip(FIELDS, (session_id, window.window_id, window.machine_id,
                    window.source.value, operating_state, window.start_ts_ms,
                    window.end_ts_ms, window.processed_at.isoformat(), window.feature_schema_version,
                    window.quality.status, window.quality.effective_rate_hz, window.quality.target_rate_hz,
                    window.quality.sample_count, window.temperature_freshness.value,
                    (stored_metadata or sessions[session_id]).get("firmware_version"),
                    (stored_metadata or sessions[session_id]).get("calibration_status"),
                    bool(stored_metadata and stored_metadata["normal_confirmation"]), *values.tolist()))))
    counts["windows_exported"] = len(rows)
    if mode == "training" and not rows:
        raise ValueError("No eligible physical training windows; no dataset written")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    feature_stats = {}
    missing = {}
    for column in ML_FEATURE_COLUMNS:
        values = [float(row[column]) for row in rows if row[column] is not None]
        missing[column] = len(rows) - len(values)
        feature_stats[column] = ({"min": min(values), "max": max(values), "mean": statistics.mean(values),
                                  "std": statistics.pstdev(values)} if values else None)
    summary = {"total_sessions": len(sessions), "eligible_sessions": len({row["session_id"] for row in rows}),
               "total_feature_windows": counts["windows_seen"], "eligible_feature_windows": len(rows),
               "rejected_windows_by_reason": dict(sorted(rejected.items())), "missing_values": missing,
               "per_feature": feature_stats,
               "calibration_limitations": ("All selected sessions must have verified reference calibration" if mode == "training" else
                   "Review export may contain uncalibrated temperature; do not use for physical model training")}
    sidecar = {"purpose": "approved physical training features; no model trained" if mode == "training" else
               "physical feature review; not a trained or calibrated model",
               "mode": mode, "feature_columns": list(ML_FEATURE_COLUMNS),
               "sessions": actual_sessions if mode == "training" else sessions, "counts": counts, "summary": summary}
    output_path.with_suffix(output_path.suffix + ".json").write_text(
        json.dumps(sidecar, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--metadata", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--mode", choices=("review", "training"), default="review")
    args = parser.parse_args()
    print(json.dumps(export(args.database, args.metadata, args.output, args.mode), sort_keys=True))


if __name__ == "__main__":
    main()
