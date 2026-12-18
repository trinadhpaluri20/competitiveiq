"""Intelligence events query and filtering API router."""

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.schemas.event import EventsListResponse
from backend.services.intelligence_service import IntelligenceService

router = APIRouter(prefix="/api/intelligence", tags=["Intelligence"])


@router.get(
    "/events",
    response_model=EventsListResponse,
    summary="List and filter extracted competitive intelligence events",
)
def list_intelligence_events(
    competitor_id: Optional[int] = Query(default=None, ge=1),
    category: Optional[str] = Query(default=None),
    importance: Optional[str] = Query(default=None),
    start_date: Optional[datetime] = Query(default=None),
    end_date: Optional[datetime] = Query(default=None),
    search: Optional[str] = Query(default=None, max_length=200),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> EventsListResponse:
    """Return paginated intelligence events filtered by competitor, category, importance, dates, or search."""
    try:
        return IntelligenceService.list_events(
            db=db,
            competitor_id=competitor_id,
            category=category,
            importance=importance,
            start_date=start_date,
            end_date=end_date,
            search=search,
            limit=limit,
            offset=offset,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc
