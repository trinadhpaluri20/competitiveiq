"""Intelligence querying, filtering, pagination, and shared event serialization."""

from datetime import datetime, timezone
from typing import List, Optional

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ai_engine.schemas import normalize_event_category
from backend.models import Competitor, CompetitorEvent
from backend.schemas.event import CompetitorEventOut, EventsListResponse
from backend.security import escape_like_pattern

VALID_IMPORTANCES = frozenset({"high", "medium", "low"})


def ensure_utc(dt: Optional[datetime]) -> Optional[datetime]:
    """Normalize naive datetimes (e.g. from SQLite) to UTC-aware datetimes."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def event_model_to_schema(
    event: CompetitorEvent,
    competitor_name: Optional[str] = None,
) -> CompetitorEventOut:
    """Convert a CompetitorEvent ORM instance to CompetitorEventOut cleanly."""
    resolved_name = competitor_name
    if resolved_name is None:
        resolved_name = event.competitor.name if event.competitor is not None else "Unknown"

    return CompetitorEventOut(
        id=event.id,
        competitor_id=event.competitor_id,
        competitor_name=resolved_name,
        content_id=event.content_id,
        title=event.title,
        summary=event.summary,
        description=event.description,
        category=event.category,
        importance=event.importance,
        confidence=event.confidence,
        is_relevant=event.is_relevant,
        key_features=list(event.key_features_json or []),
        verified_facts=list(event.verified_facts_json or []),
        evidence_quotes=list(event.evidence_quotes_json or []),
        prices_or_metrics=list(event.prices_or_metrics_json or []),
        business_significance=event.business_significance,
        potential_competitive_impact=event.potential_competitive_impact,
        evidence_strength_rationale=event.evidence_strength_rationale,
        source_url=event.source_url,
        canonical_url=event.canonical_url,
        published_at=ensure_utc(event.published_at),
        collected_at=ensure_utc(event.collected_at) or event.collected_at,
        extraction_model=event.extraction_model,
        extracted_at=ensure_utc(event.extracted_at) or event.extracted_at,
        hindsight_bank_id=event.hindsight_bank_id,
        hindsight_document_id=event.hindsight_document_id,
        hindsight_status=event.hindsight_status,
        hindsight_items_count=event.hindsight_items_count,
        hindsight_error=event.hindsight_error,
        hindsight_retained_at=ensure_utc(event.hindsight_retained_at),
        is_new=event.is_new,
        created_at=ensure_utc(event.created_at) or event.created_at,
    )


class IntelligenceService:
    """Query and filter extracted competitive intelligence events from MySQL."""

    @staticmethod
    def list_events(
        db: Session,
        competitor_id: Optional[int] = None,
        category: Optional[str] = None,
        importance: Optional[str] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        search: Optional[str] = None,
        limit: int = 20,
        offset: int = 0,
    ) -> EventsListResponse:
        """Filter, search, and paginate competitor intelligence events."""
        norm_start = ensure_utc(start_date)
        norm_end = ensure_utc(end_date)
        if norm_start is not None and norm_end is not None and norm_start > norm_end:
            raise ValueError("start_date must be less than or equal to end_date.")

        normalized_category: Optional[str] = None
        if category is not None and category.strip():
            normalized_category = normalize_event_category(category)

        normalized_importance: Optional[str] = None
        if importance is not None and importance.strip():
            cand = importance.strip().lower()
            if cand not in VALID_IMPORTANCES:
                raise ValueError(
                    f"Unsupported importance filter {importance!r}; expected high, medium, or low."
                )
            normalized_importance = cand

        effective_date = func.coalesce(CompetitorEvent.published_at, CompetitorEvent.collected_at)
        filters = []

        if competitor_id is not None:
            filters.append(CompetitorEvent.competitor_id == competitor_id)
        if normalized_category is not None:
            filters.append(CompetitorEvent.category == normalized_category)
        if normalized_importance is not None:
            filters.append(CompetitorEvent.importance == normalized_importance)
        if norm_start is not None:
            filters.append(effective_date >= norm_start)
        if norm_end is not None:
            filters.append(effective_date <= norm_end)
        if search is not None and search.strip():
            escaped = escape_like_pattern(search.strip(), escape_char="!")
            term = f"%{escaped}%"
            filters.append(
                or_(
                    CompetitorEvent.title.ilike(term, escape="!"),
                    CompetitorEvent.summary.ilike(term, escape="!"),
                    CompetitorEvent.description.ilike(term, escape="!"),
                    CompetitorEvent.business_significance.ilike(term, escape="!"),
                    Competitor.name.ilike(term, escape="!"),
                )
            )

        count_stmt = (
            select(func.count(CompetitorEvent.id))
            .select_from(CompetitorEvent)
            .join(Competitor, Competitor.id == CompetitorEvent.competitor_id)
        )
        if filters:
            count_stmt = count_stmt.where(*filters)
        total = int(db.scalar(count_stmt) or 0)

        data_stmt = (
            select(CompetitorEvent, Competitor.name)
            .join(Competitor, Competitor.id == CompetitorEvent.competitor_id)
        )
        if filters:
            data_stmt = data_stmt.where(*filters)
        data_stmt = (
            data_stmt.order_by(effective_date.desc(), CompetitorEvent.id.desc())
            .offset(offset)
            .limit(limit)
        )

        rows = db.execute(data_stmt).all()
        items: List[CompetitorEventOut] = [
            event_model_to_schema(event, competitor_name=comp_name)
            for event, comp_name in rows
        ]

        return EventsListResponse(
            items=items,
            total=total,
            limit=limit,
            offset=offset,
            has_more=(offset + len(items)) < total,
        )
