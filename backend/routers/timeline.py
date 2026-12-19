"""Historical Timeline API router exposing chronological events and Hindsight connections."""

from datetime import datetime
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from ai_engine.hindsight_service import HindsightService
from backend.database import get_db
from backend.schemas.stage5e import (
    TimelineEventConnectionsResponse,
    TimelinePatternsResponse,
    TimelineResponse,
)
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
    "/patterns",
    response_model=TimelinePatternsResponse,
    summary="Detect deterministic historical patterns, repeated strategies, behavioural changes, and emerging trends",
)
async def get_historical_patterns(
    request: Request,
    competitor_id: Optional[int] = Query(default=None, ge=1),
    start_date: Optional[datetime] = Query(default=None),
    end_date: Optional[datetime] = Query(default=None),
    window_days: int = Query(default=14, ge=7, le=180),
    min_occurrences: int = Query(default=2, ge=2, le=20),
    include_duplicates: bool = Query(default=False),
    include_memory_context: bool = Query(default=False),
    db: Session = Depends(get_db),
    hindsight_service: HindsightService = Depends(get_timeline_hindsight_service),
) -> TimelinePatternsResponse:
    """Run deterministic Stage 6C pattern detection with zero Groq calls and optional scoped Recall."""
    if include_memory_context:
        rate_limit_hindsight_read(request)
    try:
        return await TimelineService.get_patterns(
            db,
            hindsight_service if include_memory_context else None,
            competitor_id=competitor_id,
            start_date=start_date,
            end_date=end_date,
            window_days=window_days,
            min_occurrences=min_occurrences,
            include_duplicates=include_duplicates,
            include_memory_context=include_memory_context,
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
    scope: Literal["all", "same_competitor"] = Query(default="all"),
    db: Session = Depends(get_db),
    hindsight_service: HindsightService = Depends(get_timeline_hindsight_service),
) -> TimelineEventConnectionsResponse:
    """Query deterministic links and scoped Hindsight Recall for one stored event."""
    try:
        return await TimelineService.get_event_connections(
            db,
            hindsight_service,
            event_id=event_id,
            scope=scope,
        )
    except EventNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
