"""Read-only, source-labelled comparison of saved monitoring sessions."""

from datetime import datetime
from math import ceil, isfinite
from statistics import mean, median, pstdev

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.database import (EventRow, FeatureRow, ImpactRow, InferenceRow,
                                 NotificationRow, OperatingStateRow, PhysicalSessionRow,
                                 ReadingRow, SessionRow)
from app.services.physical_dataset import state_for_window

AXES = ("x", "y", "z")
FEATURES = ("dynamic_rms_g", "peak_to_peak_g", "dominant_frequency_hz")
UNITS = {"dynamic_rms_g": "g", "peak_to_peak_g": "g", "dominant_frequency_hz": "Hz"}
STATES = {"ALL", "MOTOR_OFF", "STARTUP", "STEADY_RUNNING", "SHUTDOWN", "MANUAL_TEST", "UNKNOWN"}


def stats(values) -> dict:
    clean = []
    for value in values:
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            continue
        if isfinite(numeric):
            clean.append(numeric)
    return {"count": len(clean), "min": min(clean) if clean else None,
            "max": max(clean) if clean else None, "mean": mean(clean) if clean else None,
            "median": median(clean) if clean else None, "std_dev": pstdev(clean) if clean else None}


def _included(start: int, end: int, annotations: list[dict], selected_state: str) -> tuple[bool, bool]:
    if selected_state == "ALL":
        return True, False
    state, crossing = state_for_window(start, end, annotations)
    return state == selected_state and not crossing, crossing


def _temperature_series(rows, first_ms: int | None, stride: int) -> list[dict]:
    """Use actual points only; a bounded stride never interpolates gaps."""
    points = []
    for index, row in enumerate(rows):
        if index % stride == 0 or index == len(rows) - 1:
            points.append({"relative_s": (row.source_timestamp_ms - (first_ms if first_ms is not None else row.source_timestamp_ms)) / 1000,
                           "temperature_c": row.temp_c})
    return points


def analyse_session(db: Session, parent: SessionRow, selected_state: str) -> dict:
    sid = parent.session_id
    physical = db.get(PhysicalSessionRow, sid)
    annotations = [dict(state=row.state, effective_ts_ms=row.effective_ts_ms, annotated_at_utc=row.annotated_at_utc)
                   for row in db.scalars(select(OperatingStateRow).where(OperatingStateRow.session_id == sid)
                       .order_by(OperatingStateRow.effective_ts_ms, OperatingStateRow.annotated_at_utc))]
    if selected_state != "ALL" and parent.source != "LIVE_HARDWARE":
        raise HTTPException(422, f"Operating-state filter is unsupported for {parent.source} session {sid}")
    readings = db.scalars(select(ReadingRow).where(ReadingRow.session_id == sid)
        .order_by(ReadingRow.record_type, ReadingRow.source_timestamp_ms, ReadingRow.record_id)).yield_per(1000)
    vibration_count = 0
    first_vibration = last_vibration = session_origin_ms = None
    temperatures = []
    for row in readings:
        session_origin_ms = row.source_timestamp_ms if session_origin_ms is None else min(session_origin_ms, row.source_timestamp_ms)
        included, _ = _included(row.source_timestamp_ms, row.source_timestamp_ms, annotations, selected_state)
        if not included:
            continue
        if row.record_type == "vibration":
            vibration_count += 1
            if first_vibration is None:
                first_vibration = row.source_timestamp_ms
            last_vibration = row.source_timestamp_ms
        elif row.record_type == "temperature" and row.temp_c is not None and isfinite(row.temp_c):
            temperatures.append(row)
    temperature_values = [row.temp_c for row in temperatures]
    stride = max(1, ceil((len(temperatures) - 1) / 299))
    features = db.scalars(select(FeatureRow).where(FeatureRow.session_id == sid)
        .order_by(FeatureRow.start_ts_ms, FeatureRow.window_id)).yield_per(500)
    feature_values = {f"{name}_{axis}": [] for name in FEATURES for axis in AXES}
    valid_windows = invalid_windows = crossing_windows = 0
    schemas = set()
    observed_rates = []
    included_window_ids = set()
    for row in features:
        included, crossing = _included(row.start_ts_ms, row.end_ts_ms, annotations, selected_state)
        if crossing:
            crossing_windows += 1
        if not included:
            continue
        if row.status != "READY" or not row.feature_ready:
            invalid_windows += 1
            continue
        valid_windows += 1
        included_window_ids.add(row.window_id)
        schemas.add(row.feature_schema_version)
        if row.observed_rate_hz is not None and isfinite(row.observed_rate_hz):
            observed_rates.append(row.observed_rate_hz)
        for axis in AXES:
            values = (row.payload or {}).get(axis) or {}
            for name in FEATURES:
                feature_values[f"{name}_{axis}"].append(values.get(name))
    inferred = db.scalars(select(InferenceRow).where(InferenceRow.session_id == sid)
        .order_by(InferenceRow.inferred_at, InferenceRow.inference_id)).yield_per(500)
    live_scores = []
    models = set()
    normal_count = anomaly_count = offline_count = 0
    for row in inferred:
        if selected_state != "ALL" and row.window_id not in included_window_ids:
            continue
        payload = row.payload or {}
        if payload.get("historical") or payload.get("model_provenance") == "HISTORICAL_OFFLINE":
            offline_count += 1
            continue
        models.add((row.model_id, row.model_version, str(payload.get("feature_schema_version")),
                    str(payload.get("model_provenance") or "UNSPECIFIED")))
        normal_count += row.classification == "NORMAL"
        anomaly_count += row.classification == "ANOMALY"
        live_scores.append(row.decision_function_score)
    events = list(db.scalars(select(EventRow).where(EventRow.session_id == sid)))
    notices = list(db.scalars(select(NotificationRow).where(NotificationRow.session_id == sid)))
    impacts = list(db.scalars(select(ImpactRow).where(ImpactRow.session_id == sid, ImpactRow.impact_state == "ACTIVE")))
    # Event timestamps lack device timestamps. State-filtered event counts would
    # invent an annotation boundary, so they are explicitly unavailable.
    event_counts_available = selected_state == "ALL"
    affected = {}
    for snapshot in impacts:
        for item in (snapshot.payload or {}).get("affected", []):
            if item.get("relationship") == "SOURCE":
                continue
            machine = item.get("machine_id")
            index = item.get("dependency_impact_index")
            if machine and isinstance(index, (int, float)) and isfinite(index):
                affected[machine] = max(index, affected.get(machine, 0))
    duration = None
    if parent.ended_at:
        duration = (datetime.fromisoformat(parent.ended_at) - datetime.fromisoformat(parent.started_at)).total_seconds()
    rate = mean(observed_rates) if selected_state != "ALL" and observed_rates else None
    if selected_state == "ALL" and vibration_count > 1 and last_vibration > first_vibration:
        rate = 1000 * (vibration_count - 1) / (last_vibration - first_vibration)
    warning_durations = [((row.payload or {}).get("measured_values") or {}).get("duration_seconds")
                         for row in notices if row.event_type == "TEMPERATURE_RESOLVED"]
    warning_durations = [value for value in warning_durations if isinstance(value, (int, float)) and value >= 0 and isfinite(value)]
    model_list = [{"model_id": item[0], "model_version": item[1], "feature_contract": item[2], "provenance": item[3]}
                  for item in sorted(models)]
    return {"session_id": sid, "machine_id": parent.machine_id, "source": parent.source,
            "started_at": parent.started_at, "ended_at": parent.ended_at, "duration_s": duration,
            "status": parent.status, "vibration_count": vibration_count, "temperature_count": len(temperatures),
            "effective_sampling_hz": rate, "valid_windows": valid_windows, "invalid_windows": invalid_windows,
            "transition_crossing_windows": crossing_windows, "feature_schemas": sorted(schemas),
            "annotations": annotations, "annotations_missing": not bool(annotations),
            "calibration_status": physical.calibration_status if physical else None,
            "temperature_sensor": physical.temperature_sensor if physical else None,
            "sensor_config": physical.sensor_config if physical else None,
            "mounting_description": physical.mounting_description if physical else None,
            "temperature": {"statistics": stats(temperature_values), "series": _temperature_series(temperatures, session_origin_ms, stride),
                            "downsampled": stride > 1, "sample_stride": stride,
                            "warning_count": sum(row.event_type == "TEMPERATURE_WARNING" for row in notices) if event_counts_available else None,
                            "recovery_count": sum(row.event_type == "TEMPERATURE_RESOLVED" for row in notices) if event_counts_available else None,
                            "interrupted_count": sum(row.event_type == "TEMPERATURE_INTERRUPTED" for row in notices) if event_counts_available else None,
                            "measured_warning_duration_s": sum(warning_durations) if warning_durations and event_counts_available else None},
            "features": {key: {**stats(values), "unit": UNITS[key.rsplit('_', 1)[0]]} for key, values in feature_values.items()},
            "inference": {"availability": "RECORDED_LIVE" if normal_count + anomaly_count else
                          "HISTORICAL_OFFLINE_ONLY" if offline_count else "NO_RECORDED_INFERENCE",
                          "normal_count": normal_count, "anomaly_count": anomaly_count, "offline_count": offline_count,
                          "models": model_list, "decision_scores": stats(live_scores) if len(models) == 1 else None},
            "alerts": {"available_for_state_filter": event_counts_available,
                       "confirmed_anomalies": len(events) if event_counts_available else None,
                       "measured_recoveries": sum(row.status == "RESOLVED" for row in events) if event_counts_available else None,
                       "interrupted_anomalies": sum(row.status == "ENDED" for row in events) if event_counts_available else None,
                       "sensor_disconnections": sum(row.event_type == "SENSOR_DISCONNECTED" for row in notices) if event_counts_available else None,
                       "acknowledged": None, "impact_snapshot_count": len(impacts) if event_counts_available else None,
                       "affected": [{"machine_id": key, "max_impact_index": value} for key, value in sorted(affected.items())] if event_counts_available else []}}


def compare(db: Session, session_ids: list[str], baseline_id: str, selected_state: str) -> dict:
    if not 2 <= len(session_ids) <= 4 or len(set(session_ids)) != len(session_ids):
        raise HTTPException(422, "Select 2 to 4 distinct saved sessions")
    if baseline_id not in session_ids:
        raise HTTPException(422, "Baseline must be one of the selected sessions")
    if selected_state not in STATES:
        raise HTTPException(422, "Unsupported operating-state filter")
    parents = [db.get(SessionRow, sid) for sid in session_ids]
    if any(row is None for row in parents):
        raise HTTPException(404, "Unknown session ID")
    sessions = [analyse_session(db, parent, selected_state) for parent in parents]
    baseline = sessions[session_ids.index(baseline_id)]
    warnings = []
    compatible_by_session = {}
    for item in sessions:
        compatible = {"temperature": True, "vibration": True, "scores": True}
        if item["source"] != baseline["source"] or item["machine_id"] != baseline["machine_id"]:
            compatible = {key: False for key in compatible}
            warnings.append("Different source or machine: descriptive side-by-side values only")
        if item["feature_schemas"] != baseline["feature_schemas"] or len(item["feature_schemas"]) != 1:
            compatible["vibration"] = False
            warnings.append("Feature contracts differ or are unavailable")
        a, b = item["effective_sampling_hz"], baseline["effective_sampling_hz"]
        if a is None or b is None or b == 0 or not .9 <= a / b <= 1.1:
            compatible["vibration"] = False
            warnings.append("Observed sampling frequencies differ or are unavailable")
        if item["source"] == "LIVE_HARDWARE":
            if item["calibration_status"] != "VERIFIED" or baseline["calibration_status"] != "VERIFIED":
                compatible["temperature"] = False
                warnings.append("Physical temperature calibration is unverified")
            if item["temperature_sensor"] != baseline["temperature_sensor"] or item["sensor_config"] != baseline["sensor_config"]:
                compatible["temperature"] = False
                warnings.append("Physical temperature sensors or acquisition configurations differ")
            if not item["mounting_description"] or item["mounting_description"] != baseline["mounting_description"]:
                compatible["vibration"] = False
                warnings.append("Physical sensor mounting differs or is undocumented")
            else:
                if not (item["sensor_config"] or {}).get("repeatable_mounting_verified") or not (baseline["sensor_config"] or {}).get("repeatable_mounting_verified"):
                    compatible["vibration"] = False
                    warnings.append("Physical mounting descriptions match, but repeatability is not independently verified")
            if item["sensor_config"] != baseline["sensor_config"]:
                compatible["vibration"] = False
                warnings.append("Physical acquisition configurations differ")
        if len(item["inference"]["models"]) != 1 or item["inference"]["models"] != baseline["inference"]["models"]:
            compatible["scores"] = False
            warnings.append("Recorded live model identities or feature contracts differ or are unavailable")
        if not compatible["vibration"]:
            compatible["scores"] = False
        compatible_by_session[item["session_id"]] = compatible
    all_compatible = {key: all(item[key] for item in compatible_by_session.values())
                      for key in ("temperature", "vibration", "scores")}
    deltas = {}
    for item in sessions:
        sid = item["session_id"]
        compatible = compatible_by_session[sid]
        deltas[sid] = {}
        for group, values in (("temperature", {"mean_c": item["temperature"]["statistics"]["mean"]}),
                              ("vibration", {key: value["mean"] for key, value in item["features"].items()}),
                              ("scores", {"mean_score": (item["inference"]["decision_scores"] or {}).get("mean")})):
            base_values = ({"temperature": {"mean_c": baseline["temperature"]["statistics"]["mean"]},
                            "vibration": {key: value["mean"] for key, value in baseline["features"].items()},
                            "scores": {"mean_score": (baseline["inference"]["decision_scores"] or {}).get("mean")}})[group]
            for key, value in values.items():
                reference = base_values.get(key)
                absolute = value - reference if compatible[group] and value is not None and reference is not None else None
                percent = 100 * absolute / reference if absolute is not None and reference != 0 and group != "scores" else None
                deltas[sid][key] = {"absolute": absolute, "percent": percent}
    return {"baseline_id": baseline_id, "operating_state": selected_state, "sessions": sessions,
            "compatibility": all_compatible, "compatibility_by_session": compatible_by_session,
            "warnings": sorted(set(warnings)), "deltas": deltas,
            "limitations": ["Read-only saved records; no retrospective threshold or model recalculation",
                            "Session-relative plots do not imply simultaneous recordings",
                            "Acknowledgement is browser-local and is not available in persisted history",
                            "Impact indices describe configured dependencies, not failure probabilities"]}
