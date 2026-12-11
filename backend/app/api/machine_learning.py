"""Read-only model, inference and in-memory event endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.api.sensors import require_m01
from app.schemas.machine_learning import AlertsResponse, AnomalyHistory, AnomalyLatest, ModelMetadataResponse, ModelStatus
from app.services.anomaly_detection import AnomalyDetectionService

router = APIRouter(prefix="/api", tags=["machine learning"])


def get_anomaly(request: Request) -> AnomalyDetectionService:
    return request.app.state.anomaly


@router.get("/model/status", response_model=ModelStatus)
def model_status(service: AnomalyDetectionService = Depends(get_anomaly)) -> ModelStatus:
    return service.store.status()


@router.get("/model/metadata", response_model=ModelMetadataResponse)
def model_metadata(service: AnomalyDetectionService = Depends(get_anomaly)) -> ModelMetadataResponse:
    return ModelMetadataResponse(state=service.store.state, reason=service.store.reason, metadata=service.store.metadata)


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
