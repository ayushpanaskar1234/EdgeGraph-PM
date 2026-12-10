from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.api.sensors import require_m01
from app.schemas.processing import FFTLatest, FeatureHistory, FeatureLatest, ProcessingStatus
from app.services.processing import ProcessingService

router = APIRouter(prefix="/api", tags=["processing"])


def get_processing(request: Request) -> ProcessingService:
    return request.app.state.processing


@router.get("/processing/status", response_model=ProcessingStatus)
def status(service: ProcessingService = Depends(get_processing)) -> ProcessingStatus:
    return service.status()


@router.get("/machines/{machine_id}/features/latest", response_model=FeatureLatest)
def latest_features(machine_id: str, service: ProcessingService = Depends(get_processing)) -> FeatureLatest:
    require_m01(machine_id)
    return service.latest_features()


@router.get("/machines/{machine_id}/features/history", response_model=FeatureHistory)
def feature_history(machine_id: str, limit: int = Query(100, ge=1, le=300), session_id: str | None = Query(None, min_length=1), service: ProcessingService = Depends(get_processing)) -> FeatureHistory:
    require_m01(machine_id)
    if session_id and service.acquisition.ingestion.source_for(session_id) is None:
        raise HTTPException(status_code=404, detail="Unknown or expired session ID")
    return service.history(limit, session_id)


@router.get("/machines/{machine_id}/fft/latest", response_model=FFTLatest)
def latest_fft(machine_id: str, service: ProcessingService = Depends(get_processing)) -> FFTLatest:
    require_m01(machine_id)
    return service.latest_fft()
