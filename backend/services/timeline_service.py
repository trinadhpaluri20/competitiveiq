"""Historical Timeline service connecting chronological MySQL events and Hindsight Recall."""

from datetime import datetime
from typing import Dict, List, Literal, Optional

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ai_engine.hindsight_service import HindsightService
from ai_engine.schemas import normalize_event_category
from backend.config import get_settings
from backend.models import Competitor, CompetitorEvent
from backend.security import escape_like_pattern, sanitize_public_error
from backend.schemas.stage5e import (
    HindsightTelemetryOut,
    HistoricalMemoryRef,
    SupportingEventRef,
    TimelineEventConnectionsResponse,
    TimelineEventOut,
    TimelineResponse,
)
from backend.services.intelligence_service import (
    VALID_IMPORTANCES,
    ensure_utc,
    event_model_to_schema,
)
from backend.services.stage5e_helpers import (
    build_hindsight_tags,
    build_hindsight_temporal_window,
    event_to_supporting_ref,
    recalled_to_memory_ref,
    verify_memory_matches_scope,
)


class EventNotFoundError(LookupError):
    """Raised when a requested CompetitorEvent ID does not exist."""


class TimelineService:
    """Chronological query and Hindsight Recall connection service for Stage 5E."""

    @staticmethod
    async def get_timeline(
        db: Session,
        hindsight_service: HindsightService,
        *,
        competitor_id: Optional[int] = None,
        category: Optional[str] = None,
        importance: Optional[str] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        search: Optional[str] = None,
        sort_order: Literal["desc", "asc"] = "desc",
        include_memory_context: bool = False,
        limit: int = 20,
        offset: int = 0,
    ) -> TimelineResponse:
        """Return chronological timeline events preserving published_at vs collected_at cleanly."""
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

        data_stmt = select(CompetitorEvent, Competitor.name).join(
            Competitor, Competitor.id == CompetitorEvent.competitor_id
        )
        if filters:
            data_stmt = data_stmt.where(*filters)

        if sort_order == "asc":
            data_stmt = data_stmt.order_by(effective_date.asc(), CompetitorEvent.id.asc())
        else:
            data_stmt = data_stmt.order_by(effective_date.desc(), CompetitorEvent.id.desc())

        rows = db.execute(data_stmt.offset(offset).limit(limit)).all()

        matched_by_doc: Dict[str, List[HistoricalMemoryRef]] = {}
        telemetry: Optional[HindsightTelemetryOut] = None
        if include_memory_context and rows:
            settings = get_settings()
            comp_names = sorted({comp_name for _ev, comp_name in rows})
            tags = build_hindsight_tags(comp_names if competitor_id is not None else None)
            tags_match: Literal["any", "any_strict"] = "any_strict" if tags else "any"
            temporal_window = build_hindsight_temporal_window(norm_start, norm_end)
            recall_query = (
                f"Historical developments for {', '.join(comp_names)} covering "
                + "; ".join(ev.title for ev, _ in rows[:5])
            )
            rec_kwargs: Dict[str, object] = {
                "query": recall_query,
                "bank_id": settings.hindsight_bank_id,
                "tags": tags,
                "tags_match": tags_match,
                "max_tokens": 2048,
                "budget": "low",
            }
            if temporal_window is not None:
                rec_kwargs["temporal_window"] = temporal_window
            rec_outcome = await hindsight_service.recall_competitor_intelligence(**rec_kwargs)  # type: ignore[arg-type]

            raw_results = list(rec_outcome.results or [])
            allowed_comps = comp_names if competitor_id is not None else None
            verified_results = [
                item
                for item in raw_results
                if verify_memory_matches_scope(
                    item,
                    allowed_competitors=allowed_comps,
                    start_date=norm_start,
                    end_date=norm_end,
                )
            ]
            for item in verified_results:
                if item.document_id:
                    matched_by_doc.setdefault(item.document_id, []).append(
                        recalled_to_memory_ref(item, source_kind="recall")
                    )
            recalled_cnt = (
                int(rec_outcome.count or len(verified_results))
                if len(verified_results) == len(raw_results)
                else len(verified_results)
            )
            hs_secret = getattr(hindsight_service, "_api_key", "") or ""
            telemetry = HindsightTelemetryOut(
                bank_id=rec_outcome.bank_id,
                recall_used=True,
                recall_success=rec_outcome.success,
                recalled_memories_count=recalled_cnt,
                recall_error=(
                    sanitize_public_error(
                        rec_outcome.error,
                        fallback="Hindsight Recall temporarily unavailable.",
                        secrets=(hs_secret,),
                    )
                    if rec_outcome.error
                    else None
                ),
            )

        items_out: List[TimelineEventOut] = []
        for ev, comp_name in rows:
            base = event_model_to_schema(ev, competitor_name=comp_name)
            pub_utc = ensure_utc(ev.published_at)
            col_utc = ensure_utc(ev.collected_at) or ev.collected_at
            eff = pub_utc if pub_utc is not None else col_utc
            date_src: Literal["published_at", "collected_at"] = (
                "published_at" if pub_utc is not None else "collected_at"
            )
            items_out.append(
                TimelineEventOut(
                    **base.model_dump(),
                    effective_date=eff,
                    date_source=date_src,
                    matched_memories=matched_by_doc.get(ev.hindsight_document_id, [])[:3],
                )
            )

        return TimelineResponse(
            items=items_out,
            total=total,
            limit=limit,
            offset=offset,
            has_more=(offset + len(items_out)) < total,
            sort_order=sort_order,
            hindsight=telemetry,
        )

    @staticmethod
    async def get_event_connections(
        db: Session,
        hindsight_service: HindsightService,
        *,
        event_id: int,
    ) -> TimelineEventConnectionsResponse:
        """Use Hindsight Recall to connect a timeline event with stored & earlier related memories."""
        row = db.execute(
            select(CompetitorEvent, Competitor)
            .join(Competitor, Competitor.id == CompetitorEvent.competitor_id)
            .where(CompetitorEvent.id == event_id)
        ).first()
        if row is None:
            raise EventNotFoundError(f"Intelligence event id={event_id} not found.")

        ev, comp = row
        ev_ref = event_to_supporting_ref(ev, competitor_name=comp.name)

        recall_query = f"{comp.name} {ev.title} — {ev.summary[:160]}"
        rec_outcome = await hindsight_service.recall_competitor_intelligence(
            query=recall_query,
            bank_id=ev.hindsight_bank_id,
            max_tokens=2048,
            budget="mid",
        )

        self_memories: List[HistoricalMemoryRef] = []
        related_memories: List[HistoricalMemoryRef] = []
        related_doc_ids: List[str] = []
        seen_text: set[str] = set()

        for item in rec_outcome.results:
            ref = recalled_to_memory_ref(item, source_kind="recall")
            if ref.document_id and ref.document_id == ev.hindsight_document_id:
                self_memories.append(ref)
            else:
                norm_key = ref.text[:100]
                if norm_key in seen_text:
                    continue
                seen_text.add(norm_key)
                related_memories.append(ref)
                if ref.document_id and ref.document_id not in related_doc_ids:
                    related_doc_ids.append(ref.document_id)

        related_db_events: List[SupportingEventRef] = []
        if related_doc_ids:
            rel_rows = db.execute(
                select(CompetitorEvent, Competitor)
                .join(Competitor, Competitor.id == CompetitorEvent.competitor_id)
                .where(
                    CompetitorEvent.hindsight_document_id.in_(related_doc_ids),
                    CompetitorEvent.id != ev.id,
                )
                .order_by(
                    func.coalesce(
                        CompetitorEvent.published_at, CompetitorEvent.collected_at
                    ).desc()
                )
                .limit(6)
            ).all()
            related_db_events = [
                event_to_supporting_ref(rel_ev, competitor_name=rel_comp.name)
                for rel_ev, rel_comp in rel_rows
            ]

        hs_secret = getattr(hindsight_service, "_api_key", "") or ""
        return TimelineEventConnectionsResponse(
            event=ev_ref,
            event_published_at=ensure_utc(ev.published_at),
            event_collected_at=ensure_utc(ev.collected_at) or ev.collected_at,
            hindsight_bank_id=ev.hindsight_bank_id,
            recall_success=rec_outcome.success,
            recall_error=(
                sanitize_public_error(
                    rec_outcome.error,
                    fallback="Hindsight Recall temporarily unavailable.",
                    secrets=(hs_secret,),
                )
                if rec_outcome.error
                else None
            ),
            self_memories=self_memories[:5],
            related_historical_memories=related_memories[:8],
            related_db_events=related_db_events,
        )
