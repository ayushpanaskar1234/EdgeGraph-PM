from fastapi import APIRouter, Depends, Request

from app.api.dependencies import get_acquisition
from app.schemas.system import SystemStatus
from app.services.acquisition import AcquisitionManager

router = APIRouter(prefix="/api/system", tags=["system"])


@router.get("/status", response_model=SystemStatus)
def system_status(request: Request, manager: AcquisitionManager = Depends(get_acquisition)) -> SystemStatus:
    processing = request.app.state.processing
    current = processing.latest_features().window
    anomaly = request.app.state.anomaly.latest(processing.status().state, current.window_id if current else None)
    database = request.app.state.database.status()
    return manager.system_status().model_copy(update={
        "temperature_advisory": request.app.state.temperature_advisory.latest(),
        "processing_status": processing.status().state.value,
        "model_status": request.app.state.model_store.status().state.value,
        "anomaly_status": anomaly.state.value,
        "machine_condition": anomaly.machine_condition,
        "graph_status": request.app.state.graph_analysis.impact().availability,
        "database_status": database["state"],
        "persistence_pending": database["pending_operations"],
        "persisted_sensor_records": database["persisted_sensor_records"],
        "persistence_dropped_records": database["dropped_records"],
    })
