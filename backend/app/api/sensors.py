from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.dependencies import get_acquisition
from app.schemas.system import HistoryResponse, LatestResponse
from app.services.acquisition import AcquisitionManager

router = APIRouter(prefix="/api/machines", tags=["sensors"])


def require_m01(machine_id: str) -> None:
    if machine_id != "M01":
        raise HTTPException(status_code=404, detail="Unknown machine ID")


@router.get("/{machine_id}/latest", response_model=LatestResponse)
def latest(machine_id: str, manager: AcquisitionManager = Depends(get_acquisition)) -> LatestResponse:
    require_m01(machine_id)
    return manager.latest()


@router.get("/{machine_id}/history", response_model=HistoryResponse)
def history(
    machine_id: str,
    type: Literal["vibration", "temperature"] = Query(..., description="Sensor record type"),
    limit: int = Query(100, ge=1, le=500),
    session_id: str | None = Query(None, min_length=1),
    manager: AcquisitionManager = Depends(get_acquisition),
) -> HistoryResponse:
    require_m01(machine_id)
    if session_id and manager.ingestion.source_for(session_id) is None:
        raise HTTPException(status_code=404, detail="Unknown or expired session ID")
    return manager.history(type, limit, session_id)
