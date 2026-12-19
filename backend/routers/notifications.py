"""Notifications API router backed by existing MySQL `notifications` table."""

from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, select, update
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import Competitor, Notification
from backend.security import require_admin_key
from backend.services.intelligence_service import ensure_utc

router = APIRouter(prefix="/api/notifications", tags=["Notifications"])


class NotificationItemOut(BaseModel):
    """Single intelligence or monitoring notification item from MySQL."""

    id: int
    competitor_id: Optional[int] = None
    competitor_name: Optional[str] = None
    event_id: Optional[int] = None
    title: str
    message: str
    severity: str
    is_read: bool
    created_at: datetime


class NotificationsListResponse(BaseModel):
    """List response for GET /api/notifications."""

    items: List[NotificationItemOut] = Field(default_factory=list)
    total: int = 0
    unread_count: int = 0


class NotificationReadResponse(BaseModel):
    """Confirmation payload after marking notification(s) as read."""

    updated_count: int
    unread_count: int


@router.get(
    "",
    response_model=NotificationsListResponse,
    summary="List intelligence and monitoring notifications from MySQL",
)
def list_notifications(
    limit: int = Query(default=20, ge=1, le=100),
    unread_only: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> NotificationsListResponse:
    """Return persisted alerts ordered newest first alongside live unread count."""
    unread_count = int(
        db.scalar(
            select(func.count(Notification.id)).where(Notification.is_read.is_(False))
        )
        or 0
    )
    total_stmt = select(func.count(Notification.id))
    stmt = (
        select(Notification, Competitor.name)
        .outerjoin(Competitor, Competitor.id == Notification.competitor_id)
        .order_by(desc(Notification.created_at), desc(Notification.id))
    )
    if unread_only:
        total_stmt = total_stmt.where(Notification.is_read.is_(False))
        stmt = stmt.where(Notification.is_read.is_(False))

    total = int(db.scalar(total_stmt) or 0)
    rows = db.execute(stmt.limit(limit)).all()
    items = [
        NotificationItemOut(
            id=n.id,
            competitor_id=n.competitor_id,
            competitor_name=comp_name,
            event_id=n.event_id,
            title=n.title,
            message=n.message,
            severity=n.severity,
            is_read=bool(n.is_read),
            created_at=ensure_utc(n.created_at) or n.created_at,
        )
        for n, comp_name in rows
    ]
    return NotificationsListResponse(
        items=items,
        total=total,
        unread_count=unread_count,
    )


@router.post(
    "/{notification_id}/read",
    response_model=NotificationReadResponse,
    dependencies=[Depends(require_admin_key)],
    summary="Mark a single MySQL notification as read",
)
def mark_notification_read(
    notification_id: int = Path(..., ge=1),
    db: Session = Depends(get_db),
) -> NotificationReadResponse:
    """Mark the specified notification row as read without deleting historical alerts."""
    row = db.get(Notification, notification_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Notification id={notification_id} not found.",
        )
    updated = 0
    if not row.is_read:
        row.is_read = True
        db.commit()
        updated = 1

    unread_count = int(
        db.scalar(
            select(func.count(Notification.id)).where(Notification.is_read.is_(False))
        )
        or 0
    )
    return NotificationReadResponse(updated_count=updated, unread_count=unread_count)


@router.post(
    "/read-all",
    response_model=NotificationReadResponse,
    dependencies=[Depends(require_admin_key)],
    summary="Mark all unread notifications as read",
)
def mark_all_notifications_read(
    db: Session = Depends(get_db),
) -> NotificationReadResponse:
    """Bulk-mark unread MySQL notifications as read cleanly."""
    res = db.execute(
        update(Notification).where(Notification.is_read.is_(False)).values(is_read=True)
    )
    db.commit()
    return NotificationReadResponse(
        updated_count=int(res.rowcount or 0),
        unread_count=0,
    )
