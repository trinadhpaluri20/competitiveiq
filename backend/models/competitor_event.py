"""SQLAlchemy model for structured AI-extracted competitor events."""

from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class CompetitorEvent(Base):
    """Structured competitive intelligence event extracted from collected_content."""

    __tablename__ = "competitor_events"
    __table_args__ = (
        Index("ix_competitor_events_competitor_pub", "competitor_id", "published_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    competitor_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("competitors.id", ondelete="RESTRICT"),
        nullable=False,
    )
    content_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("collected_content.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    )
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    importance: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    confidence: Mapped[str] = mapped_column(String(16), nullable=False)
    is_relevant: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    key_features_json: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    verified_facts_json: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    evidence_quotes_json: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    prices_or_metrics_json: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    business_significance: Mapped[str] = mapped_column(Text, nullable=False)
    potential_competitive_impact: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_strength_rationale: Mapped[str] = mapped_column(Text, nullable=False)
    source_url: Mapped[str] = mapped_column(String(1000), nullable=False)
    canonical_url: Mapped[str] = mapped_column(String(700), nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    extraction_model: Mapped[str] = mapped_column(String(128), nullable=False)
    extracted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    hindsight_bank_id: Mapped[str] = mapped_column(String(128), nullable=False)
    hindsight_document_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    hindsight_status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    hindsight_items_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    hindsight_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    hindsight_retained_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_new: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    competitor = relationship("Competitor", back_populates="events")
    source_content = relationship("CollectedContent", back_populates="event")
    notifications = relationship("Notification", back_populates="event")
