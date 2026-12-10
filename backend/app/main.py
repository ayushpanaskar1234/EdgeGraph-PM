from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.health import router as health_router
from app.api.processing import router as processing_router
from app.api.sensors import router as sensors_router
from app.api.simulation import router as simulation_router
from app.api.system import router as system_router
from app.core.config import settings
from app.services.acquisition import AcquisitionManager
from app.services.processing import ProcessingService


@asynccontextmanager
async def lifespan(application: FastAPI):
    application.state.acquisition = AcquisitionManager(settings)
    application.state.processing = ProcessingService(application.state.acquisition, settings)
    application.state.processing.start()
    try:
        yield
    finally:
        await application.state.processing.shutdown()
        await application.state.acquisition.shutdown()


app = FastAPI(title=settings.app_name, version=settings.app_version, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)
app.include_router(health_router)
app.include_router(system_router)
app.include_router(simulation_router)
app.include_router(sensors_router)
app.include_router(processing_router)


@app.get("/")
def root() -> dict[str, str]:
    return {"message": settings.app_name, "version": settings.app_version}
