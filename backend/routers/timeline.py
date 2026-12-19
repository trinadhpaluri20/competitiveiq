"""Historical Timeline API router exposing chronological events and Hindsight connections."""

from datetime import datetime
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from ai_engine.hindsight_service import HindsightService
from backend.database import get_db
from backend.schemas.stage5e import TimelineEventConnectionsResponse, TimelineResponse
from backend.security import rate_limit_hindsight_read
from backend.services.timeline_service import EventNotFoundError, TimelineService

router = APIRouter(prefix="/api/timeline", tags=["Historical Timeline"])


def get_timeline_hindsight_service() -> HindsightService:
    """Dependency provider for HindsightService in timeline routes."""
    return HindsightService()


@router.get(
    "",
    response_model=TimelineResponse,
    summary="Get chronological timeline of competitor events with optional Hindsight memory context",
)
async def get_historical_timeline(
    request: Request,
    competitor_id: Optional[int] = Query(default=None, ge=1),
    category: Optional[str] = Query(default=None),
    importance: Optional[str] = Query(default=None),
    start_date: Optional[datetime] = Query(default=None),
    end_date: Optional[datetime] = Query(default=None),
    search: Optional[str] = Query(default=None, max_length=200),
    sort_order: Literal["desc", "asc"] = Query(default="desc"),
    include_memory_context: bool = Query(default=False),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    hindsight_service: HindsightService = Depends(get_timeline_hindsight_service),
) -> TimelineResponse:
    """Return chronological events preserving distinct publication and collection timestamps."""
    if include_memory_context:
        rate_limit_hindsight_read(request)
    try:
        return await TimelineService.get_timeline(
            db,
            hindsight_service,
            competitor_id=competitor_id,
            category=category,
            importance=importance,
            start_date=start_date,
            end_date=end_date,
            search=search,
            sort_order=sort_order,
            include_memory_context=include_memory_context,
            limit=limit,
            offset=offset,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc


@router.get(
    "/events/{event_id}/connections",
    response_model=TimelineEventConnectionsResponse,
    dependencies=[Depends(rate_limit_hindsight_read)],
    summary="Recall Hindsight historical memory connections for a timeline event",
)
async def get_timeline_event_connections(
    event_id: int,
    db: Session = Depends(get_db),
    hindsight_service: HindsightService = Depends(get_timeline_hindsight_service),
) -> TimelineEventConnectionsResponse:
    """Query Hindsight Recall for historical memory context related to one stored event."""
    try:
        return await TimelineService.get_event_connections(
            db,
            hindsight_service,
            event_id=event_id,
        )
    except EventNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
