"""Monitoring execution and observability API router."""

from typing import Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.security import require_admin_key
from backend.schemas.event import (
    MonitoringRunRequest,
    MonitoringRunSummary,
    MonitoringStatusOut,
    SchedulerStatusOut,
)
from backend.services.monitoring_service import (
    MonitoringAlreadyRunningError,
    MonitoringService,
)

router = APIRouter(prefix="/api/monitoring", tags=["Monitoring"])


def get_monitoring_service() -> MonitoringService:
    """Dependency provider for MonitoringService (easily overridable in tests)."""
    return MonitoringService()


@router.post(
    "/run",
    response_model=MonitoringRunSummary,
    dependencies=[Depends(require_admin_key)],
    summary="Execute manual competitor monitoring pipeline",
)
async def run_monitoring(
    payload: Optional[MonitoringRunRequest] = Body(default=None),
    db: Session = Depends(get_db),
    monitoring_service: MonitoringService = Depends(get_monitoring_service),
) -> MonitoringRunSummary:
    """Run Stage 2 collection, Stage 3 Groq extraction & Hindsight retention, and MySQL persistence."""
    req = payload or MonitoringRunRequest()
    try:
        return await monitoring_service.run_monitoring(
            db=db,
            competitor_id=req.competitor_id,
            max_items_per_source=req.max_items_per_source,
            max_items_to_extract=req.max_items_to_extract,
            trigger_type="manual",
        )
    except MonitoringAlreadyRunningError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


@router.get(
    "/status",
    response_model=MonitoringStatusOut,
    summary="Get latest monitoring status, scheduler state, and per-source states",
)
def get_monitoring_status(
    request: Request,
    db: Session = Depends(get_db),
) -> MonitoringStatusOut:
    """Return durable monitoring status derived from MySQL tables plus live APScheduler state."""
    scheduler = getattr(request.app.state, "monitoring_scheduler", None)
    scheduler_status: Optional[SchedulerStatusOut] = (
        scheduler.get_status() if scheduler is not None else None
    )
    return MonitoringService.get_monitoring_status(
        db, scheduler_status=scheduler_status
    )
