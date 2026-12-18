"""SQLAlchemy model for tracked competitors."""

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Competitor(Base):
    """Tracked competitor organization."""

    __tablename__ = "competitors"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False, unique=True)
    slug: Mapped[str] = mapped_column(String(150), nullable=False, unique=True)
    website_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    logo_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    industry: Mapped[str | None] = mapped_column(String(150), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    sources = relationship(
        "Source",
        back_populates="competitor",
        passive_deletes=True,
    )
    collected_contents = relationship(
        "CollectedContent",
        back_populates="competitor",
        passive_deletes=True,
    )
    events = relationship(
        "CompetitorEvent",
        back_populates="competitor",
        passive_deletes=True,
    )
    reports = relationship(
        "Report",
        back_populates="competitor",
        passive_deletes=True,
    )
    notifications = relationship(
        "Notification",
        back_populates="competitor",
        passive_deletes=True,
    )
