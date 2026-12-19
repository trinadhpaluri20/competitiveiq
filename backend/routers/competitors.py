"""Competitor and source management CRUD API router."""

from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.security import require_admin_key
from backend.schemas.competitor import (
    CompetitorCreate,
    CompetitorDeleteOut,
    CompetitorDetailOut,
    CompetitorOut,
    CompetitorUpdate,
    SourceCreate,
    SourceDeleteOut,
    SourceOut,
    SourceUpdate,
)
from backend.services.competitor_service import (
    CompetitorConflictError,
    CompetitorNotFoundError,
    CompetitorService,
    DuplicateCompetitorError,
    DuplicateSourceError,
    SourceNotFoundError,
)

router = APIRouter(prefix="/api/competitors", tags=["Competitors"])


@router.get("", response_model=List[CompetitorOut], summary="List tracked competitors")
def list_competitors(
    include_inactive: bool = Query(default=True, description="Include archived/inactive competitors"),
    db: Session = Depends(get_db),
) -> List[CompetitorOut]:
    """Return all competitors along with source, announcement, and event counts."""
    return CompetitorService.list_competitors(db, include_inactive=include_inactive)


@router.post(
    "",
    response_model=CompetitorDetailOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_admin_key)],
    summary="Create a new competitor and optional initial sources",
)
def create_competitor(
    payload: CompetitorCreate,
    db: Session = Depends(get_db),
) -> CompetitorDetailOut:
    """Create a competitor while preventing duplicate company names or source URLs."""
    try:
        return CompetitorService.create_competitor(db, payload)
    except (DuplicateCompetitorError, DuplicateSourceError) as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.get(
    "/{competitor_id}",
    response_model=CompetitorDetailOut,
    summary="Get competitor details, sources, announcements, and recent events",
)
def get_competitor(
    competitor_id: int,
    recent_events_limit: int = Query(default=10, ge=1, le=50),
    db: Session = Depends(get_db),
) -> CompetitorDetailOut:
    """Return details, configured sources, announcements, and intelligence events for a competitor."""
    try:
        return CompetitorService.get_competitor_detail(
            db, competitor_id, recent_events_limit=recent_events_limit
        )
    except CompetitorNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.put(
    "/{competitor_id}",
    response_model=CompetitorDetailOut,
    dependencies=[Depends(require_admin_key)],
    summary="Update competitor details",
)
def update_competitor(
    competitor_id: int,
    payload: CompetitorUpdate,
    db: Session = Depends(get_db),
) -> CompetitorDetailOut:
    """Update competitor fields while enforcing unique names/slugs."""
    try:
        return CompetitorService.update_competitor(db, competitor_id, payload)
    except CompetitorNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except DuplicateCompetitorError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.delete(
    "/{competitor_id}",
    response_model=CompetitorDeleteOut,
    dependencies=[Depends(require_admin_key)],
    summary="Safely delete or archive a competitor",
)
def delete_competitor(
    competitor_id: int,
    strict: bool = Query(
        default=False,
        description="If true, return 409 instead of archiving when historical intelligence exists.",
    ),
    db: Session = Depends(get_db),
) -> CompetitorDeleteOut:
    """Safely delete an unused competitor or archive one with historical intelligence."""
    try:
        return CompetitorService.delete_competitor(db, competitor_id, strict=strict)
    except CompetitorNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except CompetitorConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post(
    "/{competitor_id}/sources",
    response_model=SourceOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_admin_key)],
    summary="Add a public source to a competitor",
)
def add_competitor_source(
    competitor_id: int,
    payload: SourceCreate,
    db: Session = Depends(get_db),
) -> SourceOut:
    """Attach a new public RSS feed or webpage source to an existing competitor."""
    try:
        return CompetitorService.add_source(db, competitor_id, payload)
    except CompetitorNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except DuplicateSourceError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.put(
    "/{competitor_id}/sources/{source_id}",
    response_model=SourceOut,
    dependencies=[Depends(require_admin_key)],
    summary="Update or toggle a competitor source",
)
def update_competitor_source(
    competitor_id: int,
    source_id: int,
    payload: SourceUpdate,
    db: Session = Depends(get_db),
) -> SourceOut:
    """Edit source settings or activate/deactivate monitoring for a source."""
    try:
        return CompetitorService.update_source(db, competitor_id, source_id, payload)
    except SourceNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except DuplicateSourceError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.delete(
    "/{competitor_id}/sources/{source_id}",
    response_model=SourceDeleteOut,
    dependencies=[Depends(require_admin_key)],
    summary="Remove a competitor source safely",
)
def delete_competitor_source(
    competitor_id: int,
    source_id: int,
    db: Session = Depends(get_db),
) -> SourceDeleteOut:
    """Remove a source while preserving collected announcements and extracted events."""
    try:
        return CompetitorService.delete_source(db, competitor_id, source_id)
    except SourceNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
