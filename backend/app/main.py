from contextlib import asynccontextmanager
import asyncio

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from sqlalchemy import update
from app.api.auth import router as auth_router
from app.api.backups import router as backups_router
from app.services.auth import COOKIE, CSRF_COOKIE, ROLE_PERMISSIONS, audit, current_user, permission
from fastapi.middleware.cors import CORSMiddleware

from app.api.health import router as health_router
from app.api.hardware import router as hardware_router
from app.api.history import router as history_router
from app.api.reports import router as reports_router
from app.api.analytics import router as analytics_router
from app.api.replay import router as replay_router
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
from app.services.replay import ReplayService
from app.services.backups import BackupManager
from app.machine_learning.model_store import ModelStore, PhysicalModelStore
from app.graph.engine import DependencyGraph
from app.services.graph_analysis import GraphAnalysisService
from app.database.runtime import DatabaseRuntime
from app.models.database import AuthSessionRow
from app.schemas.machine_learning import EvaluationState


@asynccontextmanager
async def lifespan(application: FastAPI):
    if settings.auth_enabled and (len(settings.auth_secret) < 32 or not settings.smtp_host or not settings.smtp_from_email):
        raise RuntimeError("Authentication requires AUTH_SECRET (at least 32 characters), SMTP_HOST and SMTP_FROM_EMAIL")
    if settings.auth_enabled and settings.smtp_username and not settings.smtp_password:
        raise RuntimeError("SMTP_PASSWORD is required when SMTP_USERNAME is configured")
    if settings.auth_enabled and settings.smtp_security_mode.upper() not in {"STARTTLS", "TLS"}:
        raise RuntimeError("SMTP_SECURITY_MODE must be STARTTLS or TLS")
    if settings.environment == "production" and (not settings.auth_enabled or not settings.auth_cookie_secure):
        raise RuntimeError("Production requires authentication and HTTPS secure cookies")
    graph = DependencyGraph()
    application.state.database = DatabaseRuntime(settings, graph)
    if settings.auth_enabled:
        if application.state.database.factory is None:
            raise RuntimeError("Authentication database unavailable at startup")
        # Each backend launch starts a new authenticated session generation.
        # Existing account, audit and monitoring rows remain untouched.
        with application.state.database.factory.begin() as db:
            db.execute(update(AuthSessionRow).where(AuthSessionRow.revoked.is_(False)).values(revoked=True))
    application.state.backups = BackupManager(settings, application.state.database.factory)
    application.state.backups.start()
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
    application.state.replay = ReplayService(application.state.acquisition, application.state.database.factory,
        settings, application.state.model_store, application.state.physical_model_store, graph)
    application.state.acquisition.replay = application.state.replay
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
        await application.state.replay.shutdown()
        application.state.anomaly.unavailable(EvaluationState.NOT_EVALUATED, "Acquisition stopped")
        await application.state.processing.shutdown()
        application.state.backups.shutdown()
        application.state.database.shutdown()


app = FastAPI(title=settings.app_name, version=settings.app_version, lifespan=lifespan)
@app.middleware("http")
async def protect(request: Request, call_next):
    path = request.url.path
    public_auth = path in ("/api/auth/request-otp", "/api/auth/resend-otp", "/api/auth/verify-otp", "/api/auth/admin/login")
    if public_auth and request.headers.get("origin") and request.headers["origin"] not in settings.cors_origins:
        return JSONResponse({"detail": "Untrusted request origin"}, status_code=403)
    if request.method == "OPTIONS" or not settings.auth_enabled or path == "/api/health" or public_auth:
        return await call_next(request)
    if path == "/" or path.startswith("/docs") or path.startswith("/redoc") or path.startswith("/openapi"):
        return JSONResponse({"detail": "Authentication required"}, status_code=401)
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("origin")
        if origin not in settings.cors_origins:
            return JSONResponse({"detail": "Untrusted request origin"}, status_code=403)
        if path not in ("/api/auth/request-otp", "/api/auth/resend-otp", "/api/auth/verify-otp", "/api/auth/admin/login"):
            csrf = request.cookies.get(CSRF_COOKIE)
            if not csrf or request.headers.get("x-csrf-token") != csrf:
                return JSONResponse({"detail": "CSRF token required"}, status_code=403)
    if path.startswith("/api/auth/") and path in ("/api/auth/me", "/api/auth/logout", "/api/auth/logout-all", "/api/auth/admin/change-password"):
        return await call_next(request)
    factory = getattr(getattr(request.app.state, "database", None), "factory", None)
    if factory is None:
        return JSONResponse({"detail": "Database unavailable"}, status_code=503)
    with factory() as db:
        user = current_user(db, request.cookies.get(COOKIE))
    if not user:
        return JSONResponse({"detail": "Authentication required"}, status_code=401)
    needed = "users" if path.startswith("/api/auth/users") else "audit" if path.startswith("/api/auth/audit") or path.startswith("/api/backups") else permission(path, request.method)
    if needed not in ROLE_PERMISSIONS.get(user.role, set()):
        with factory.begin() as db:
            audit(db, "AUTHORIZATION", "DENIED", user.user_id, {"path": path, "method": request.method})
        return JSONResponse({"detail": "Permission denied"}, status_code=403)
    response = await call_next(request)
    if response.status_code < 400:
        event = ("HARDWARE_VERIFICATION" if path == "/api/model/physical/hardware-verification" else
                 "EXPERIMENTAL_INFERENCE" if path == "/api/model/physical/experimental-mode" else
                 "TEMPERATURE_CONFIG" if path == "/api/system/physical-temperature-advisory" and request.method == "POST" else
                 "REPORT_DOWNLOAD" if path.startswith("/api/reports/") else None)
        if event:
            with factory.begin() as db:
                audit(db, event, "SUCCESS", user.user_id, {"path": path})
    return response


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith("/api/auth/"):
        response.headers["Cache-Control"] = "no-store"
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH"],
    allow_headers=["Content-Type", "X-CSRF-Token"],
    expose_headers=["Retry-After"],
)

app.include_router(auth_router)
app.include_router(backups_router)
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
app.include_router(analytics_router)
app.include_router(replay_router)


@app.get("/")
def root() -> dict[str, str]:
    return {"message": settings.app_name, "version": settings.app_version}
