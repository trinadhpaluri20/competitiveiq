"""Health check router."""

from datetime import datetime, timezone

from fastapi import APIRouter

from backend.config import get_settings
from backend.schemas.system import HealthResponse

router = APIRouter(prefix="/api", tags=["Health"])


@router.get("/health", response_model=HealthResponse, summary="Backend health check")
def get_health() -> HealthResponse:
    """Return lightweight FastAPI application health status."""
    settings = get_settings()
    return HealthResponse(
        status="ok",
        app_name=settings.app_name,
        environment=settings.app_env,
        timestamp=datetime.now(timezone.utc),
    )
