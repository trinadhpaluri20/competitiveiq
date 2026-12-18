"""Application Settings API router connecting preferences, APScheduler, Groq, and Hindsight."""

from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from ai_engine.groq_client import GroqService
from ai_engine.hindsight_service import HindsightService
from backend.database import get_db
from backend.schemas.stage5f import SettingsResponse, SettingsUpdateRequest
from backend.services.settings_service import AppSettingsService

router = APIRouter(prefix="/api/settings", tags=["Settings"])


def get_app_settings_path() -> Optional[Path]:
    """Dependency hook allowing tests to supply an isolated settings JSON path."""
    return None


def get_settings_hindsight_service() -> HindsightService:
    """Dependency provider for HindsightService in Settings routes."""
    return HindsightService()


def get_settings_groq_service() -> GroqService:
    """Dependency provider for GroqService in Settings routes."""
    return GroqService()


@router.get(
    "",
    response_model=SettingsResponse,
    summary="Retrieve safe workspace, scheduler, AI, and Hindsight settings & live telemetry",
)
async def get_settings_endpoint(
    request: Request,
    db: Session = Depends(get_db),
    settings_path: Optional[Path] = Depends(get_app_settings_path),
    hindsight_service: HindsightService = Depends(get_settings_hindsight_service),
    groq_service: GroqService = Depends(get_settings_groq_service),
) -> SettingsResponse:
    """Return non-secret settings and live scheduler / Groq / Hindsight diagnostics."""
    scheduler = getattr(request.app.state, "monitoring_scheduler", None)
    return await AppSettingsService.get_settings_response(
        db,
        scheduler=scheduler,
        hindsight_service=hindsight_service,
        groq_service=groq_service,
        settings_path=settings_path,
        check_live_providers=True,
    )


@router.put(
    "",
    response_model=SettingsResponse,
    summary="Update workspace display, chat, and automatic monitoring scheduler settings",
)
async def update_settings_endpoint(
    payload: SettingsUpdateRequest,
    request: Request,
    db: Session = Depends(get_db),
    settings_path: Optional[Path] = Depends(get_app_settings_path),
    hindsight_service: HindsightService = Depends(get_settings_hindsight_service),
    groq_service: GroqService = Depends(get_settings_groq_service),
) -> SettingsResponse:
    """Validate and persist non-secret settings and synchronize APScheduler safely."""
    scheduler = getattr(request.app.state, "monitoring_scheduler", None)
    try:
        AppSettingsService.save_preferences(
            payload,
            scheduler=scheduler,
            settings_path=settings_path,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc

    return await AppSettingsService.get_settings_response(
        db,
        scheduler=scheduler,
        hindsight_service=hindsight_service,
        groq_service=groq_service,
        settings_path=settings_path,
        check_live_providers=False,
    )
