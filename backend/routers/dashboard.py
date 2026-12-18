"""Dashboard analytics API router."""

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.schemas.dashboard import DashboardOut
from backend.services.dashboard_service import DashboardService

router = APIRouter(prefix="/api", tags=["Dashboard"])


@router.get(
    "/dashboard",
    response_model=DashboardOut,
    summary="Get database-driven competitive intelligence dashboard analytics",
)
def get_dashboard(
    recent_limit: int = Query(default=8, ge=1, le=50),
    start_date: Optional[datetime] = Query(default=None),
    end_date: Optional[datetime] = Query(default=None),
    db: Session = Depends(get_db),
) -> DashboardOut:
    """Return real database-driven KPIs, timelines, Hindsight summary, and recent events."""
    try:
        return DashboardService.get_dashboard(
            db,
            recent_limit=recent_limit,
            start_date=start_date,
            end_date=end_date,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
