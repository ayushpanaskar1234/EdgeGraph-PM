from fastapi import APIRouter, Depends, Request

from app.api.dependencies import get_acquisition
from app.schemas.system import SystemStatus
from app.services.acquisition import AcquisitionManager

router = APIRouter(prefix="/api/system", tags=["system"])


@router.get("/status", response_model=SystemStatus)
def system_status(request: Request, manager: AcquisitionManager = Depends(get_acquisition)) -> SystemStatus:
    return manager.system_status().model_copy(update={"processing_status": request.app.state.processing.status().state.value})
