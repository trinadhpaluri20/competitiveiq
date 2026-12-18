"""SQLAlchemy model for normalized, deduplicated collected announcements."""

from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.mysql import LONGTEXT
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


_LongTextType = Text().with_variant(LONGTEXT(), "mysql")


class CollectedContent(Base):
    """Raw normalized announcement collected from a public RSS feed or webpage."""

    __tablename__ = "collected_content"
    __table_args__ = (
        Index("ix_collected_content_competitor_collected", "competitor_id", "collected_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    competitor_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("competitors.id", ondelete="RESTRICT"),
        nullable=False,
    )
    source_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sources.id", ondelete="SET NULL"),
        nullable=True,
    )
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source_url: Mapped[str] = mapped_column(String(1000), nullable=False)
    canonical_url: Mapped[str] = mapped_column(String(700), nullable=False, index=True)
    url_dedup_key: Mapped[str] = mapped_column(String(700), nullable=False, unique=True)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    content: Mapped[str] = mapped_column(_LongTextType, nullable=False)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    author: Mapped[str | None] = mapped_column(String(255), nullable=True)
    tags_json: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    published_at_raw: Mapped[str | None] = mapped_column(String(128), nullable=True)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    processing_status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    processing_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    competitor = relationship("Competitor", back_populates="collected_contents")
    source = relationship("Source", back_populates="collected_contents")
    event = relationship("CompetitorEvent", back_populates="source_content", uselist=False)
