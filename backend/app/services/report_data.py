"""Read-only, session-scoped report queries. Missing measurements stay missing."""

from collections import defaultdict
from datetime import datetime, timezone
from statistics import mean

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.database import (EdgeRow, EventRow, FeatureRow, ImpactRow, InferenceRow,
                                 MachineRow, NotificationRow, ReadingRow, SessionRow)


def select_session(db: Session, session_id: str, machine_id: str | None = None,
                   source: str | None = None, start: str | None = None, end: str | None = None) -> SessionRow:
    if start and end and start > end:
        raise HTTPException(422, "Start must be before end")
    row = db.get(SessionRow, session_id)
    if row is None:
        raise HTTPException(404, "Unknown session ID")
    if machine_id and row.machine_id != machine_id or source and row.source != source:
        raise HTTPException(404, "Session does not match machine or source")
    return row


def range_condition(column, start: str | None, end: str | None):
    conditions = []
    if start:
        conditions.append(func.julianday(column) >= func.julianday(start))
    if end:
        conditions.append(func.julianday(column) <= func.julianday(end))
    return conditions


def _stats(values):
    clean = [float(value) for value in values if value is not None]
    return {"count": len(clean), "min": min(clean) if clean else None,
            "max": max(clean) if clean else None, "mean": mean(clean) if clean else None}


def report_data(db: Session, session_id: str, machine_id: str | None = None,
                source: str | None = None, start: str | None = None, end: str | None = None) -> dict:
    parent = select_session(db, session_id, machine_id, source, start, end)
    reading_filter = (ReadingRow.session_id == session_id, *range_condition(ReadingRow.host_timestamp_utc, start, end))
    reading_count = db.scalar(select(func.count()).select_from(ReadingRow).where(*reading_filter)) or 0
    vibration_count = temperature_count = 0
    first_vibration = last_vibration = None
    vibration_axis = {axis: {"min": None, "max": None, "sum": 0.0} for axis in ("x", "y", "z")}
    temp_min = temp_max = temp_sum = None
    vibration_chart, temperature_chart = [], []
    bucket_size = max(1, (reading_count + 119) // 120)
    bucket = []
    def flush():
        if bucket:
            chosen = {0, len(bucket) - 1}
            for axis in range(1, len(bucket[0])):
                valid = [(i, row[axis]) for i, row in enumerate(bucket) if row[axis] is not None]
                if valid:
                    chosen.add(min(valid, key=lambda item: item[1])[0])
                    chosen.add(max(valid, key=lambda item: item[1])[0])
            selected = [bucket[index] for index in sorted(chosen)]
            (vibration_chart if len(bucket[0]) == 4 else temperature_chart).extend(selected)
            bucket.clear()
    previous_type = None
    query = select(ReadingRow).where(*reading_filter).order_by(ReadingRow.record_type, ReadingRow.source_timestamp_ms, ReadingRow.record_id)
    for row in db.scalars(query).yield_per(1000):
        if row.record_type != previous_type or len(bucket) >= bucket_size:
            flush()
        previous_type = row.record_type
        if row.record_type == "vibration":
            vibration_count += 1
            first_vibration = row.source_timestamp_ms if first_vibration is None else first_vibration
            last_vibration = row.source_timestamp_ms
            for axis, value in (("x", row.ax_g), ("y", row.ay_g), ("z", row.az_g)):
                stats = vibration_axis[axis]
                stats["min"] = value if stats["min"] is None else min(stats["min"], value)
                stats["max"] = value if stats["max"] is None else max(stats["max"], value)
                stats["sum"] += value
            bucket.append((row.source_timestamp_ms, row.ax_g, row.ay_g, row.az_g))
        else:
            temperature_count += 1
            value = row.temp_c
            temp_min = value if temp_min is None else min(temp_min, value)
            temp_max = value if temp_max is None else max(temp_max, value)
            temp_sum = value if temp_sum is None else temp_sum + value
            bucket.append((row.source_timestamp_ms, value, None))
    flush()
    features = db.scalars(select(FeatureRow).where(FeatureRow.session_id == session_id,
        *range_condition(FeatureRow.processed_at, start, end)).order_by(FeatureRow.processed_at, FeatureRow.window_id)).all()
    inferences = db.scalars(select(InferenceRow).where(InferenceRow.session_id == session_id,
        *range_condition(InferenceRow.inferred_at, start, end)).order_by(InferenceRow.inferred_at, InferenceRow.inference_id)).all()
    events = db.scalars(select(EventRow).where(EventRow.session_id == session_id,
        *range_condition(EventRow.confirmed_at, start, end)).order_by(EventRow.confirmed_at, EventRow.event_id)).all()
    notifications = db.scalars(select(NotificationRow).where(NotificationRow.session_id == session_id,
        *range_condition(NotificationRow.occurred_at, start, end)).order_by(NotificationRow.occurred_at, NotificationRow.event_id)).all()
    impacts = db.scalars(select(ImpactRow).where(ImpactRow.session_id == session_id,
        *range_condition(ImpactRow.evaluated_at, start, end)).order_by(ImpactRow.evaluated_at, ImpactRow.snapshot_id)).all()
    def markers(records, record_type):
        values = []
        for occurred_at, status in records:
            distance = func.abs(func.julianday(ReadingRow.host_timestamp_utc) - func.julianday(occurred_at))
            nearest = db.execute(select(ReadingRow.source_timestamp_ms, distance).where(
                ReadingRow.session_id == session_id, ReadingRow.record_type == record_type).order_by(distance).limit(1)).first()
            if nearest and nearest[1] is not None and nearest[1] * 86400 <= 5:
                values.append((nearest[0], status))
        return values
    temperature_markers = markers(((row.occurred_at, row.event_type) for row in notifications
        if row.event_type in ("TEMPERATURE_WARNING", "TEMPERATURE_RESOLVED", "TEMPERATURE_INTERRUPTED")), "temperature")
    vibration_markers = markers(((row.confirmed_at, "VIBRATION_ANOMALY") for row in events), "vibration")
    valid = [row for row in features if row.status == "READY"]
    by_schema = defaultdict(list)
    for row in valid:
        by_schema[str(row.feature_schema_version)].append(row)
    feature_stats = {}
    for schema, rows in by_schema.items():
        feature_stats[schema] = {axis: {name: _stats((item.payload or {}).get(axis, {}).get(name) for item in rows)
            for name in ("dynamic_rms_g", "peak_to_peak_g", "dominant_frequency_hz")}
            for axis in ("x", "y", "z")}
    rate = None
    if vibration_count > 1:
        elapsed = last_vibration - first_vibration
        if elapsed > 0:
            rate = 1000 * (vibration_count - 1) / elapsed
    start_time = datetime.fromisoformat(parent.started_at)
    end_time = datetime.fromisoformat(parent.ended_at) if parent.ended_at else None
    duration = (end_time - start_time).total_seconds() if end_time else None
    models = sorted({(row.model_id, row.model_version, (row.payload or {}).get("model_provenance") or
                     ("HISTORICAL_OFFLINE" if (row.payload or {}).get("historical") else None),
                     (row.payload or {}).get("feature_schema_version")) for row in inferences}, key=str)
    graph_edges = db.execute(select(EdgeRow.source_machine_id, EdgeRow.target_machine_id, EdgeRow.dependency_weight,
        MachineRow.name).join(MachineRow, EdgeRow.target_machine_id == MachineRow.machine_id)).all()
    return {"session": parent, "generated_at": datetime.now(timezone.utc).isoformat(), "range": (start, end),
            "duration_s": duration, "vibration_count": vibration_count, "temperature_count": temperature_count,
            "effective_rate_hz": rate, "temperature_stats": {"count": temperature_count, "min": temp_min, "max": temp_max,
                "mean": temp_sum / temperature_count if temperature_count else None},
            "vibration_axis_stats": {axis: {"min": stats["min"], "max": stats["max"],
                "mean": stats["sum"] / vibration_count if vibration_count else None} for axis, stats in vibration_axis.items()},
            "valid_windows": len(valid), "invalid_windows": len(features) - len(valid),
            "feature_stats": feature_stats, "normal_count": sum(row.classification == "NORMAL" for row in inferences),
            "anomaly_count": sum(row.classification == "ANOMALY" for row in inferences),
            "score_stats": _stats(row.decision_function_score for row in inferences),
            "confirmed_count": len(events), "temperature_warning_count": sum(row.event_type == "TEMPERATURE_WARNING" for row in notifications),
            "resolved_count": sum(row.status == "RESOLVED" for row in events) + sum(row.event_type == "TEMPERATURE_RESOLVED" for row in notifications),
            "interrupted_count": sum(row.status == "ENDED" for row in events) + sum(row.event_type == "TEMPERATURE_INTERRUPTED" for row in notifications),
            "vibration_chart": vibration_chart, "temperature_chart": temperature_chart,
            "temperature_markers": temperature_markers, "vibration_markers": vibration_markers,
            "models": models, "events": events, "notifications": notifications, "impacts": impacts,
            "edges": graph_edges, "features": features, "inferences": inferences}
