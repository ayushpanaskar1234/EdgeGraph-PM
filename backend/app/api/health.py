from fastapi import APIRouter

from app.core.config import settings
from app.schemas.health import HealthResponse

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Report API availability, without implying other services are ready."""
    return HealthResponse(status="ok", service="EdgeGraph-PM", version=settings.app_version)
