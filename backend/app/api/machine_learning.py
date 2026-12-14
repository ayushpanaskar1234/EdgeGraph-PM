"""Read-only model, inference and in-memory event endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel

from app.api.sensors import require_m01
from app.schemas.machine_learning import AlertsResponse, AnomalyHistory, AnomalyLatest, ModelMetadataResponse, ModelStatus
from app.services.anomaly_detection import AnomalyDetectionService
from app.services.physical_inference import assess_saved_session, queue_historical_assessment
from app.services.physical_live_gate import HardwareVerification
from app.schemas.machine_learning import EvaluationState
from app.core.config import settings
from app.machine_learning.model_store import select_model_status

router = APIRouter(prefix="/api", tags=["machine learning"])


def get_anomaly(request: Request) -> AnomalyDetectionService:
    return request.app.state.anomaly


@router.get("/model/status", response_model=ModelStatus)
def model_status(service: AnomalyDetectionService = Depends(get_anomaly)) -> ModelStatus:
    return service.store.status()


@router.get("/model/metadata", response_model=ModelMetadataResponse)
def model_metadata(service: AnomalyDetectionService = Depends(get_anomaly)) -> ModelMetadataResponse:
    return ModelMetadataResponse(state=service.store.state, reason=service.store.reason, metadata=service.store.metadata)


@router.get("/model/selection")
def model_selection(request: Request) -> dict:
    acquisition = request.app.state.acquisition
    source = acquisition.active_source.value if acquisition.active_source else None
    synthetic = request.app.state.model_store.status().model_dump(mode="json")
    gate = request.app.state.physical_live_gate
    physical = request.app.state.physical_model_store.status()
    gate_status = gate.status()
    physical.update(live_inference_enabled=gate_status["enabled"],
                    live_inference_reason=gate_status["reason"] if gate_status["enabled"] else
                        gate_status["reason"] or "Experimental live inference is disabled",
                    hardware_verification_status=gate_status["verification_status"],
                    verification_checked_at=gate_status["checked_at"])
    current_state = gate_status["operating_state"] if source == "LIVE_HARDWARE" else "UNKNOWN"
    processing = request.app.state.processing
    window = processing.latest_features().window
    latest_inference = request.app.state.anomaly.latest(processing.status().state,
                                                        window.window_id if window else None)
    return select_model_status(source, synthetic, physical, current_state,
                               latest_inference.state.value == "READY" and not latest_inference.historical)


class ExperimentalModeRequest(BaseModel):
    enabled: bool


@router.get("/model/physical/experimental-mode")
def experimental_mode_status(request: Request) -> dict:
    return request.app.state.physical_live_gate.status()


@router.post("/model/physical/hardware-verification")
def hardware_verification(body: HardwareVerification, request: Request) -> dict:
    try:
        return request.app.state.physical_live_gate.record_verification(body)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None


@router.post("/model/physical/experimental-mode")
def experimental_mode(body: ExperimentalModeRequest, request: Request) -> dict:
    if request is None:
        raise HTTPException(409, "Live physical inference requires explicit session verification")
    try:
        status = request.app.state.physical_live_gate.set_enabled(body.enabled)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    if not body.enabled:
        request.app.state.anomaly.unavailable(EvaluationState.NOT_EVALUATED,
                                             "Experimental live physical inference disabled", end_event=True)
    return status


@router.get("/model/physical/historical-assessment")
def historical_physical_assessment(request: Request) -> dict:
    store = request.app.state.physical_model_store
    if not store.model:
        raise HTTPException(409, store.reason or "Physical model unavailable")
    try:
        return assess_saved_session(settings.database_path, store,
                                    request.app.state.graph_analysis.graph)
    except (ValueError, OSError) as exc:
        raise HTTPException(409, str(exc)) from None


@router.post("/model/physical/historical-assessment/save")
def save_historical_physical_assessment(request: Request) -> dict:
    if request.app.state.database.factory is None:
        raise HTTPException(503, "SQLite persistence unavailable")
    assessment = historical_physical_assessment(request)
    try:
        return queue_historical_assessment(assessment, request.app.state.database.writer)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(409, str(exc)) from None


@router.get("/machines/{machine_id}/anomaly/latest", response_model=AnomalyLatest)
def latest(machine_id: str, request: Request, service: AnomalyDetectionService = Depends(get_anomaly)) -> AnomalyLatest:
    require_m01(machine_id)
    processing = request.app.state.processing
    current = processing.latest_features().window
    return service.latest(processing.status().state, current.window_id if current else None)


@router.get("/machines/{machine_id}/anomaly/history", response_model=AnomalyHistory)
def history(machine_id: str, limit: int = Query(100, ge=1, le=300), session_id: str | None = Query(None, min_length=1), service: AnomalyDetectionService = Depends(get_anomaly)) -> AnomalyHistory:
    require_m01(machine_id)
    if session_id and service.acquisition.ingestion.source_for(session_id) is None:
        raise HTTPException(status_code=404, detail="Unknown or expired session ID")
    return service.history(limit, session_id)


@router.get("/alerts", response_model=AlertsResponse)
def alerts(limit: int = Query(100, ge=1, le=100), session_id: str | None = Query(None, min_length=1), service: AnomalyDetectionService = Depends(get_anomaly)) -> AlertsResponse:
    if session_id and service.acquisition.ingestion.source_for(session_id) is None:
        raise HTTPException(status_code=404, detail="Unknown or expired session ID")
    return service.alerts(limit, session_id)
