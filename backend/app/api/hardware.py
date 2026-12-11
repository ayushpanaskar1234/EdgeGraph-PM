"""Explicit USB serial discovery and connection controls."""

from fastapi import APIRouter, Depends, HTTPException

from app.api.dependencies import get_acquisition
from app.schemas.hardware import HardwareConnectRequest, HardwareStatus, SerialPortList
from app.services.acquisition import AcquisitionManager

router = APIRouter(prefix="/api/hardware", tags=["hardware"])


@router.get("/ports", response_model=SerialPortList)
def ports(manager: AcquisitionManager = Depends(get_acquisition)) -> SerialPortList:
    try:
        return manager.ports()
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Serial discovery failed: {type(exc).__name__}") from None


@router.get("/status", response_model=HardwareStatus)
def status(manager: AcquisitionManager = Depends(get_acquisition)) -> HardwareStatus:
    return manager.hardware_status()


@router.post("/connect", response_model=HardwareStatus)
async def connect(request: HardwareConnectRequest, manager: AcquisitionManager = Depends(get_acquisition)) -> HardwareStatus:
    try:
        return await manager.connect_hardware(request.port, request.baud_rate)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        code = 409 if manager.simulation.running or manager.hardware.running else 503
        raise HTTPException(status_code=code, detail=str(exc)) from exc


@router.post("/disconnect", response_model=HardwareStatus)
async def disconnect(manager: AcquisitionManager = Depends(get_acquisition)) -> HardwareStatus:
    return await manager.disconnect_hardware()
