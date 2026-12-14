"""Read-only PDF and streamed CSV downloads for one saved session."""

import csv
from datetime import datetime, timezone
from io import StringIO
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response, StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.history import database_session
from app.models.database import FeatureRow, ImpactRow, InferenceRow, NotificationRow, ReadingRow, EventRow
from app.services.report_data import range_condition, report_data, select_session
from app.services.report_pdf import render_pdf

router = APIRouter(prefix="/api/reports", tags=["reports and exports"])
KINDS = ("readings", "features", "inferences", "alerts", "dependencies")


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        raise HTTPException(422, "Date range must include a timezone")
    return value.astimezone(timezone.utc).isoformat()


def _safe(value):
    if value is None:
        return ""
    if isinstance(value, (int, float, bool)):
        return value
    text = str(value)
    return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) or text.startswith(("\t", "\r", "\n")) else text


def _line(values):
    output = StringIO()
    csv.writer(output, lineterminator="\r\n").writerow([_safe(value) for value in values])
    return output.getvalue()


def _rows(db: Session, kind: str, session_id: str, start: str | None, end: str | None):
    if kind == "readings":
        yield ("session_id", "host_timestamp_utc", "source_timestamp_ms", "machine_id", "source", "sensor_type", "ax_g", "ay_g", "az_g", "temp_c")
        query = select(ReadingRow).where(ReadingRow.session_id == session_id,
            *range_condition(ReadingRow.host_timestamp_utc, start, end)).order_by(ReadingRow.host_timestamp_utc, ReadingRow.record_id)
        for row in db.scalars(query).yield_per(1000):
            yield (row.session_id, row.host_timestamp_utc, row.source_timestamp_ms, row.machine_id, row.source,
                   row.record_type, row.ax_g, row.ay_g, row.az_g, row.temp_c)
    elif kind == "features":
        yield ("window_id", "session_id", "machine_id", "source", "processed_at_utc", "start_ts_ms", "end_ts_ms", "feature_schema_version",
               "status", "feature_ready", "effective_rate_hz", "sample_count", "dynamic_rms_x_g", "dynamic_rms_y_g", "dynamic_rms_z_g",
               "peak_to_peak_x_g", "peak_to_peak_y_g", "peak_to_peak_z_g", "dominant_frequency_x_hz", "dominant_frequency_y_hz", "dominant_frequency_z_hz")
        query = select(FeatureRow).where(FeatureRow.session_id == session_id,
            *range_condition(FeatureRow.processed_at, start, end)).order_by(FeatureRow.processed_at, FeatureRow.window_id)
        for row in db.scalars(query).yield_per(1000):
            axes = [((row.payload or {}).get(axis) or {}) for axis in ("x", "y", "z")]
            yield (row.window_id, row.session_id, row.machine_id, row.source, row.processed_at, row.start_ts_ms, row.end_ts_ms,
                   row.feature_schema_version, row.status, row.feature_ready, row.observed_rate_hz, row.sample_count,
                   *(axis.get("dynamic_rms_g") for axis in axes), *(axis.get("peak_to_peak_g") for axis in axes),
                   *(axis.get("dominant_frequency_hz") for axis in axes))
    elif kind == "inferences":
        yield ("inference_id", "inferred_at_utc", "session_id", "machine_id", "source", "model_id", "model_version", "feature_schema_version",
               "decision_score", "classification", "model_provenance", "historical")
        query = select(InferenceRow).where(InferenceRow.session_id == session_id,
            *range_condition(InferenceRow.inferred_at, start, end)).order_by(InferenceRow.inferred_at, InferenceRow.inference_id)
        for row in db.scalars(query).yield_per(1000):
            payload = row.payload or {}
            yield (row.inference_id, row.inferred_at, row.session_id, row.machine_id, row.source, row.model_id, row.model_version,
                   payload.get("feature_schema_version"), row.decision_function_score, row.classification,
                   payload.get("model_provenance") or ("HISTORICAL_OFFLINE" if payload.get("historical") else ""), payload.get("historical"))
    elif kind == "alerts":
        yield ("event_id", "event_type", "severity", "source", "machine_id", "triggered_at_utc", "resolved_at_utc", "status",
               "interruption_reason", "threshold_c", "measured_temperature_c", "decision_score")
        notices = select(NotificationRow).where(NotificationRow.session_id == session_id,
            *range_condition(NotificationRow.occurred_at, start, end)).order_by(NotificationRow.occurred_at, NotificationRow.event_id)
        for row in db.scalars(notices).yield_per(1000):
            payload = row.payload or {}
            measured = payload.get("measured_values") or {}
            yield (row.event_id, row.event_type, row.severity, row.source, payload.get("machine_id"), row.occurred_at,
                   payload.get("resolved_at") or (row.occurred_at if row.status == "RESOLVED" else None), row.status,
                   measured.get("termination_reason"), payload.get("threshold_c"),
                   measured.get("temperature_c"), measured.get("decision_score"))
        events = select(EventRow).where(EventRow.session_id == session_id,
            *range_condition(EventRow.confirmed_at, start, end)).order_by(EventRow.confirmed_at, EventRow.event_id)
        for row in db.scalars(events).yield_per(1000):
            payload = row.payload or {}
            yield (row.event_id, "VIBRATION_ANOMALY", "CRITICAL", row.source, row.machine_id, row.confirmed_at,
                   payload.get("resolved_at"), row.status, payload.get("resolution_reason") if row.status == "ENDED" else None,
                   None, None, payload.get("latest_score"))
    else:
        yield ("origin_machine", "downstream_machine", "dependency_path", "impact_index", "source", "graph_version", "evaluated_at_utc", "impact_state")
        query = select(ImpactRow).where(ImpactRow.session_id == session_id,
            *range_condition(ImpactRow.evaluated_at, start, end)).order_by(ImpactRow.evaluated_at, ImpactRow.snapshot_id)
        for row in db.scalars(query).yield_per(1000):
            for item in (row.payload or {}).get("affected", []):
                if item.get("relationship") != "SOURCE":
                    yield (row.source_machine_id, item.get("machine_id"), " → ".join(item.get("strongest_path", [])),
                           item.get("dependency_impact_index"), row.source, row.graph_version, row.evaluated_at, row.impact_state)


@router.get("/{session_id}/condition.pdf")
def condition_pdf(session_id: str, machine_id: str | None = None,
                  source: Literal["SIMULATED", "REPLAYED", "LIVE_HARDWARE"] | None = None,
                  start: datetime | None = None, end: datetime | None = None,
                  db: Session = Depends(database_session)) -> Response:
    start_iso, end_iso = _iso(start), _iso(end)
    data = report_data(db, session_id, machine_id, source, start_iso, end_iso)
    if not data["vibration_count"] and not data["temperature_count"] and not data["valid_windows"] and not data["inferences"]:
        raise HTTPException(404, "No saved data in the selected session and date range")
    try:
        pdf = render_pdf(data)
    except Exception as exc:
        raise HTTPException(500, f"Report generation failed: {type(exc).__name__}") from exc
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="edgegraph-{session_id}-condition.pdf"'})


@router.get("/{session_id}/{kind}.csv")
def csv_export(session_id: str, kind: str, machine_id: str | None = None,
               source: Literal["SIMULATED", "REPLAYED", "LIVE_HARDWARE"] | None = None,
               start: datetime | None = None, end: datetime | None = None,
               db: Session = Depends(database_session)) -> StreamingResponse:
    if kind not in KINDS:
        raise HTTPException(404, "Unknown export type")
    start_iso, end_iso = _iso(start), _iso(end)
    select_session(db, session_id, machine_id, source, start_iso, end_iso)
    return StreamingResponse((_line(row) for row in _rows(db, kind, session_id, start_iso, end_iso)),
        media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="edgegraph-{session_id}-{kind}.csv"'})
