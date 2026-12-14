from contextlib import asynccontextmanager
import asyncio

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.health import router as health_router
from app.api.hardware import router as hardware_router
from app.api.history import router as history_router
from app.api.reports import router as reports_router
from app.api.graph import router as graph_router
from app.api.machine_learning import router as machine_learning_router
from app.api.notifications import router as notifications_router
from app.api.processing import router as processing_router
from app.api.physical_dataset import router as physical_dataset_router
from app.api.sensors import router as sensors_router
from app.api.simulation import router as simulation_router
from app.api.system import router as system_router
from app.core.config import settings
from app.services.acquisition import AcquisitionManager
from app.services.processing import ProcessingService
from app.services.anomaly_detection import AnomalyDetectionService
from app.services.physical_live_gate import PhysicalLiveGate
from app.services.temperature_advisory import TemperatureAdvisoryService
from app.services.live_alerts import LiveAlertService
from app.machine_learning.model_store import ModelStore, PhysicalModelStore
from app.graph.engine import DependencyGraph
from app.services.graph_analysis import GraphAnalysisService
from app.database.runtime import DatabaseRuntime
from app.schemas.machine_learning import EvaluationState


@asynccontextmanager
async def lifespan(application: FastAPI):
    graph = DependencyGraph()
    application.state.database = DatabaseRuntime(settings, graph)
    writer = application.state.database.writer
    application.state.acquisition = AcquisitionManager(settings, writer)
    application.state.model_store = ModelStore(settings)
    application.state.model_store.load()
    application.state.physical_model_store = PhysicalModelStore(settings)
    application.state.physical_model_store.load()
    application.state.physical_live_gate = PhysicalLiveGate(application.state.acquisition, application.state.physical_model_store, application.state.database.factory)
    application.state.anomaly = AnomalyDetectionService(application.state.acquisition, application.state.model_store, settings, writer, application.state.physical_model_store, application.state.physical_live_gate)
    application.state.temperature_advisory = TemperatureAdvisoryService(application.state.acquisition, settings)
    application.state.processing = ProcessingService(application.state.acquisition, settings, application.state.anomaly, writer)
    application.state.graph_analysis = GraphAnalysisService(graph, application.state.anomaly, application.state.processing)
    application.state.live_alerts = LiveAlertService(application.state.acquisition,
        application.state.temperature_advisory, application.state.anomaly, graph, writer)
    application.state.processing.start()
    async def monitor_alerts():
        while True:
            application.state.live_alerts.reconcile()
            await asyncio.sleep(0.5)
    alert_task = asyncio.create_task(monitor_alerts())
    try:
        yield
    finally:
        alert_task.cancel()
        try:
            await alert_task
        except asyncio.CancelledError:
            pass
        await application.state.acquisition.shutdown()
        application.state.anomaly.unavailable(EvaluationState.NOT_EVALUATED, "Acquisition stopped")
        await application.state.processing.shutdown()
        application.state.database.shutdown()


app = FastAPI(title=settings.app_name, version=settings.app_version, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)
app.include_router(health_router)
app.include_router(hardware_router)
app.include_router(system_router)
app.include_router(simulation_router)
app.include_router(sensors_router)
app.include_router(processing_router)
app.include_router(physical_dataset_router)
app.include_router(machine_learning_router)
app.include_router(notifications_router)
app.include_router(graph_router)
app.include_router(history_router)
app.include_router(reports_router)


@app.get("/")
def root() -> dict[str, str]:
    return {"message": settings.app_name, "version": settings.app_version}
