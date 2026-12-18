"""SQLAlchemy model for official competitor public RSS/webpage sources."""

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Source(Base):
    """Official RSS/Atom feed or public announcement webpage belonging to a competitor."""

    __tablename__ = "sources"
    __table_args__ = (Index("ix_sources_competitor_active", "competitor_id", "is_active"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    competitor_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("competitors.id", ondelete="RESTRICT"),
        nullable=False,
    )
    source_name: Mapped[str] = mapped_column(String(200), nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    url: Mapped[str] = mapped_column(String(700), nullable=False)
    canonical_url: Mapped[str] = mapped_column(String(700), nullable=False, unique=True)
    max_items: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    link_selector: Mapped[str | None] = mapped_column(String(300), nullable=True)
    article_link_pattern: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_collected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_items_collected: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    competitor = relationship("Competitor", back_populates="sources")
    collected_contents = relationship("CollectedContent", back_populates="source")
