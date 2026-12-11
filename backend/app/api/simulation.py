from fastapi import APIRouter, Depends, HTTPException

from app.api.dependencies import get_acquisition
from app.schemas.simulation import ScenarioRequest, SimulationStatus
from app.schemas.system import SourceSelection
from app.services.acquisition import AcquisitionManager

router = APIRouter(prefix="/api", tags=["simulation"])


@router.get("/simulation/status", response_model=SimulationStatus)
def simulation_status(manager: AcquisitionManager = Depends(get_acquisition)) -> SimulationStatus:
    return manager.simulation_status()


@router.post("/simulation/start", response_model=SimulationStatus)
async def start(request: ScenarioRequest, manager: AcquisitionManager = Depends(get_acquisition)) -> SimulationStatus:
    try:
        return await manager.start(request.scenario)
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/simulation/stop", response_model=SimulationStatus)
async def stop(manager: AcquisitionManager = Depends(get_acquisition)) -> SimulationStatus:
    return await manager.stop()


@router.post("/simulation/scenario", response_model=SimulationStatus)
async def scenario(request: ScenarioRequest, manager: AcquisitionManager = Depends(get_acquisition)) -> SimulationStatus:
    try:
        return await manager.change_scenario(request.scenario)
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/data-source/select", response_model=SimulationStatus)
async def select_source(request: SourceSelection, manager: AcquisitionManager = Depends(get_acquisition)) -> SimulationStatus:
    try:
        return await manager.select_source(request.source)
    except ValueError as exc:
        raise HTTPException(status_code=501, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
