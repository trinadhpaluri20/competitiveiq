"""SQLAlchemy model for intelligence and pipeline notifications."""

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Notification(Base):
    """System or intelligence alert persisted in MySQL."""

    __tablename__ = "notifications"
    __table_args__ = (Index("ix_notifications_unread_created", "is_read", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    competitor_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("competitors.id", ondelete="RESTRICT"),
        nullable=True,
    )
    event_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("competitor_events.id", ondelete="SET NULL"),
        nullable=True,
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(String(32), nullable=False, default="info")
    is_read: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)

    competitor = relationship("Competitor", back_populates="notifications")
    event = relationship("CompetitorEvent", back_populates="notifications")
