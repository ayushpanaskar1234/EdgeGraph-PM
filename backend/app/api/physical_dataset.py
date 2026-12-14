"""Manual physical collection annotations and read-only collection metrics."""

from datetime import datetime
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, FiniteFloat
from sqlalchemy import func, select

from app.models.database import (FeatureRow, OperatingStateRow, PhysicalSessionRow, ReadingRow,
                                 SessionRow, TemperatureReferenceRow)
from app.schemas.processing import FeatureWindow
from app.schemas.sensor import DataSource
from app.services.physical_dataset import OperatingState, utc_now, window_rejection

router = APIRouter(prefix="/api/physical", tags=["physical dataset"])


class StateRequest(BaseModel):
    session_id: str
    state: OperatingState
    note: str | None = Field(default=None, max_length=300)


class CandidateRequest(BaseModel):
    session_id: str
    confirm_normal_operation: bool
    confirmation: str = Field(min_length=10, max_length=300)
    mounting_description: str = Field(min_length=10, max_length=300)


class ReferenceRequest(BaseModel):
    session_id: str
    reference_temp_c: FiniteFloat
    instrument: str = Field(min_length=3, max_length=160)
    note: str | None = Field(default=None, max_length=300)


class CalibrationRequest(BaseModel):
    session_id: str
    confirm_reference_comparison: bool
    method: str = Field(min_length=20, max_length=300)
    measured_fixed_resistor_ohms: FiniteFloat = Field(gt=0)


def factory_or_503(request: Request):
    factory = request.app.state.database.factory
    if factory is None:
        raise HTTPException(503, "SQLite persistence unavailable")
    return factory


def require_current_hardware(request: Request, session_id: str):
    manager = request.app.state.acquisition
    if (not manager.hardware.running or manager.hardware.session_id != session_id or
            not manager.hardware.info or manager.active_source != DataSource.LIVE_HARDWARE):
        raise HTTPException(409, "An identified LIVE_HARDWARE session is required")
    return manager


def boundary(manager, session_id: str) -> int:
    latest = [manager.ingestion.latest(session_id, kind) for kind in ("vibration", "temperature")]
    return max((row.ts_ms for row in latest if row is not None), default=-1) + 1


def ensure_metadata(session, manager, session_id: str) -> PhysicalSessionRow:
    parent = session.get(SessionRow, session_id)
    if parent is None or parent.source != DataSource.LIVE_HARDWARE.value:
        raise HTTPException(409, "Physical session has not been saved yet; retry shortly")
    metadata = session.get(PhysicalSessionRow, session_id)
    if metadata is None:
        info = manager.hardware.info
        metadata = PhysicalSessionRow(session_id=session_id, firmware_version=info.firmware_version,
            boot_id=info.boot_id, temperature_sensor=info.temperature_sensor,
            sensor_config={"vibration_target_hz": info.vibration_target_hz,
                           "temperature_target_hz": info.temperature_target_hz,
                           "port": manager.hardware.port, "baud_rate": manager.hardware.baud_rate},
            calibration_status="UNCALIBRATED", candidate_normal=False)
        session.add(metadata)
    return metadata


@router.post("/annotations")
def annotate(body: StateRequest, request: Request) -> dict:
    manager = require_current_hardware(request, body.session_id)
    timestamp = boundary(manager, body.session_id)
    now = utc_now()
    with factory_or_503(request).begin() as session:
        ensure_metadata(session, manager, body.session_id)
        last = session.scalar(select(OperatingStateRow).where(OperatingStateRow.session_id == body.session_id)
                              .order_by(OperatingStateRow.effective_ts_ms.desc(), OperatingStateRow.annotated_at_utc.desc()))
        if last and timestamp <= last.effective_ts_ms:
            timestamp = last.effective_ts_ms + 1
        row = OperatingStateRow(annotation_id=str(uuid4()), session_id=body.session_id,
            state=body.state.value, effective_ts_ms=timestamp, annotated_at_utc=now, note=body.note)
        session.add(row)
    return {"annotation_id": row.annotation_id, "session_id": body.session_id, "state": row.state,
            "effective_ts_ms": timestamp, "annotated_at_utc": now}


@router.post("/candidate")
def candidate(body: CandidateRequest, request: Request) -> dict:
    if not body.confirm_normal_operation:
        raise HTTPException(422, "Explicit normal-operation confirmation is required")
    confirmation = body.confirmation.strip()
    mounting = body.mounting_description.strip()
    if len(confirmation) < 10 or len(mounting) < 10:
        raise HTTPException(422, "Normal conditions and mounting descriptions must each contain at least 10 characters")
    with factory_or_503(request).begin() as session:
        parent = session.get(SessionRow, body.session_id)
        if parent is None or parent.source != DataSource.LIVE_HARDWARE.value:
            raise HTTPException(404, "Saved LIVE_HARDWARE session not found")
        metadata = session.get(PhysicalSessionRow, body.session_id)
        if metadata is None:
            raise HTTPException(409, "Saved physical session metadata is unavailable")
        steady_annotation = session.scalar(select(OperatingStateRow.annotation_id).where(
            OperatingStateRow.session_id == body.session_id,
            OperatingStateRow.state == OperatingState.STEADY_RUNNING.value).limit(1))
        if steady_annotation is None:
            raise HTTPException(409, "A saved STEADY_RUNNING annotation is required")
        metadata.candidate_normal = True
        metadata.confirmed_at = utc_now()
        metadata.normal_confirmation = confirmation
        metadata.mounting_description = mounting
    return {"session_id": body.session_id, "candidate_normal": True, "confirmed_at": metadata.confirmed_at}


@router.post("/reference")
def reference(body: ReferenceRequest, request: Request) -> dict:
    manager = require_current_hardware(request, body.session_id)
    temperature = manager.ingestion.latest(body.session_id, "temperature")
    if temperature is None or manager.ingestion.freshness(body.session_id, "temperature").value != "FRESH":
        raise HTTPException(409, "A fresh physical temperature reading is required")
    with factory_or_503(request).begin() as session:
        ensure_metadata(session, manager, body.session_id)
        row = TemperatureReferenceRow(reference_id=str(uuid4()), session_id=body.session_id,
            recorded_at_utc=utc_now(), source_ts_ms=temperature.ts_ms, sensor_temp_c=temperature.temp_c,
            reference_temp_c=body.reference_temp_c, instrument=body.instrument, note=body.note)
        session.add(row)
    return {"reference_id": row.reference_id, "session_id": body.session_id,
            "calibration_status": "UNCALIBRATED"}


@router.post("/calibration")
def verify_calibration(body: CalibrationRequest, request: Request) -> dict:
    manager = require_current_hardware(request, body.session_id)
    if not body.confirm_reference_comparison:
        raise HTTPException(422, "Explicit reference-comparison confirmation is required")
    with factory_or_503(request).begin() as session:
        metadata = ensure_metadata(session, manager, body.session_id)
        references = list(session.scalars(select(TemperatureReferenceRow)
            .where(TemperatureReferenceRow.session_id == body.session_id)))
        if len(references) < 2:
            raise HTTPException(409, "Record at least two actual reference thermometer comparisons first")
        metadata.calibration_status = "VERIFIED"
        metadata.sensor_config = {**metadata.sensor_config,
            "measured_fixed_resistor_ohms": body.measured_fixed_resistor_ohms,
            "calibration_method": body.method, "calibration_verified_at": utc_now(),
            "reference_count": len(references)}
    return {"session_id": body.session_id, "calibration_status": "VERIFIED",
            "reference_count": len(references)}


@router.get("/collection")
def collection(request: Request, session_id: str | None = None) -> dict:
    manager = request.app.state.acquisition
    target = session_id or manager.hardware.session_id
    hardware = manager.hardware_status()
    empty = {"source": "LIVE_HARDWARE", "session_id": target, "connection_state": hardware.connection_state,
             "saved_session": False, "has_metadata": False,
             "current_state": "UNKNOWN", "duration_seconds": 0, "vibration_count": 0,
             "temperature_count": 0, "ready_features": 0, "invalid_features": 0,
             "eligible_training_windows": 0, "effective_rate_hz": None,
             "calibration_status": "UNCALIBRATED", "candidate_normal": False,
             "annotations": [], "reference_count": 0, "progress": "No saved physical session"}
    if not target:
        return empty
    with factory_or_503(request)() as session:
        parent = session.get(SessionRow, target)
        if parent is None or parent.source != DataSource.LIVE_HARDWARE.value:
            return empty
        metadata = session.get(PhysicalSessionRow, target)
        annotations = [{"state": a.state, "effective_ts_ms": a.effective_ts_ms,
                        "annotated_at_utc": a.annotated_at_utc, "note": a.note}
                       for a in session.scalars(select(OperatingStateRow).where(OperatingStateRow.session_id == target)
                                                .order_by(OperatingStateRow.effective_ts_ms, OperatingStateRow.annotated_at_utc))]
        counts = dict(session.execute(select(ReadingRow.record_type, func.count()).where(ReadingRow.session_id == target)
                                      .group_by(ReadingRow.record_type)).all())
        windows = list(session.scalars(select(FeatureRow).where(FeatureRow.session_id == target)))
        ready = sum(row.feature_ready for row in windows)
        details = None if metadata is None else {key: getattr(metadata, key) for key in
            ("candidate_normal", "normal_confirmation", "calibration_status", "firmware_version",
             "temperature_sensor", "mounting_description")}
        eligible = 0
        for row in windows:
            try:
                window = FeatureWindow.model_validate(row.payload)
                eligible += window_rejection(window, target, parent.machine_id, annotations, details, True) is None
            except (ValueError, TypeError):
                pass
        duration = max(0, (datetime.fromisoformat(parent.ended_at or utc_now()) -
                           datetime.fromisoformat(parent.started_at)).total_seconds())
        rate = next((row.observed_rate_hz for row in reversed(windows) if row.observed_rate_hz is not None), None)
        reference_count = session.scalar(select(func.count()).select_from(TemperatureReferenceRow)
                                         .where(TemperatureReferenceRow.session_id == target)) or 0
        return {**empty, "session_id": target, "saved_session": True, "has_metadata": metadata is not None,
                "current_state": annotations[-1]["state"] if annotations else "UNKNOWN",
                "duration_seconds": round(duration, 1), "vibration_count": counts.get("vibration", 0),
                "temperature_count": counts.get("temperature", 0), "ready_features": ready,
                "invalid_features": len(windows) - ready, "eligible_training_windows": eligible,
                "effective_rate_hz": rate, "calibration_status": metadata.calibration_status if metadata else "UNCALIBRATED",
                "candidate_normal": metadata.candidate_normal if metadata else False,
                "annotations": annotations, "reference_count": reference_count,
                "progress": "Training data pending" if not eligible else f"{eligible} eligible windows; independent sessions still required"}
