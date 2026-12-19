"""Historical Timeline service connecting chronological MySQL events, deterministic patterns, and Hindsight Recall."""

from datetime import datetime, timedelta
from typing import Dict, List, Literal, Optional

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ai_engine.hindsight_service import HindsightService, _slugify
from ai_engine.schemas import RecalledMemoryItem, normalize_event_category
from backend.config import get_settings
from backend.models import Competitor, CompetitorEvent
from backend.schemas.stage5e import (
    HindsightTelemetryOut,
    HistoricalMemoryRef,
    SupportingEventRef,
    TimelineEventConnectionsResponse,
    TimelineEventOut,
    TimelinePatternsResponse,
    TimelineResponse,
)
from backend.security import escape_like_pattern, sanitize_public_error
from backend.services.intelligence_service import (
    VALID_IMPORTANCES,
    ensure_utc,
    event_model_to_schema,
)
from backend.services.pattern_detection_service import (
    DUPLICATE_MAX_DAY_SPAN,
    PatternDetectionService,
    load_all_competitors,
    load_content_lengths,
)
from backend.services.stage5e_helpers import (
    build_hindsight_tags,
    build_hindsight_temporal_window,
    event_to_supporting_ref,
    gather_hindsight_evidence,
    query_scoped_events,
    recalled_to_memory_ref,
    verify_memory_matches_scope,
)


class EventNotFoundError(LookupError):
    """Raised when a requested CompetitorEvent ID does not exist."""


def _resolve_memory_competitor(
    item: RecalledMemoryItem,
    *,
    doc_to_comp: Dict[str, Competitor],
    comp_by_name: Dict[str, Competitor],
    comp_by_slug: Dict[str, Competitor],
) -> Optional[Competitor]:
    """Identify a memory's single tracked competitor via doc ID, metadata, or competitor:* tags.

    Returns None when the competitor cannot be unambiguously identified (e.g., missing metadata
    or multi-competitor joint tags) so callers never mislabel unknown memories as cross_competitor.
    """
    if item.document_id and item.document_id in doc_to_comp:
        return doc_to_comp[item.document_id]

    meta = item.metadata or {}
    comp_meta = str(meta.get("competitor") or "").strip().lower()
    if comp_meta:
        if comp_meta in comp_by_name:
            return comp_by_name[comp_meta]
        meta_slug = _slugify(comp_meta)
        if meta_slug in comp_by_slug:
            return comp_by_slug[meta_slug]

    matched_from_tags: Dict[int, Competitor] = {}
    for raw_tag in item.tags or []:
        tag = str(raw_tag).strip().lower()
        if not tag.startswith("competitor:"):
            continue
        slug = tag.split("competitor:", 1)[1].strip()
        if slug in comp_by_slug:
            c_obj = comp_by_slug[slug]
            matched_from_tags[c_obj.id] = c_obj
    if len(matched_from_tags) == 1:
        return next(iter(matched_from_tags.values()))

    return None


class TimelineService:
    """Chronological query, deterministic pattern detection, and Hindsight Recall connection service."""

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
        """Return chronological timeline events with duplicate annotations and optional memory context."""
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

        data_stmt = select(CompetitorEvent, Competitor).join(
            Competitor, Competitor.id == CompetitorEvent.competitor_id
        )
        if filters:
            data_stmt = data_stmt.where(*filters)

        if sort_order == "asc":
            data_stmt = data_stmt.order_by(effective_date.asc(), CompetitorEvent.id.asc())
        else:
            data_stmt = data_stmt.order_by(effective_date.desc(), CompetitorEvent.id.desc())

        rows = db.execute(data_stmt.offset(offset).limit(limit)).all()

        # Non-destructive duplicate & joint-mention annotation over nearby competitor events
        # so cross-source duplicates are flagged accurately even across pagination pages.
        feature_annotations = {}
        if rows:
            page_comp_ids = sorted({comp.id for _ev, comp in rows})
            page_dates = [
                ensure_utc(ev.published_at) or ensure_utc(ev.collected_at)
                for ev, _comp in rows
            ]
            valid_dates = [d for d in page_dates if d is not None]
            context_start = min(valid_dates) - timedelta(days=DUPLICATE_MAX_DAY_SPAN) if valid_dates else None
            context_end = max(valid_dates) + timedelta(days=DUPLICATE_MAX_DAY_SPAN) if valid_dates else None
            context_rows = query_scoped_events(
                db,
                competitor_ids=page_comp_ids,
                start_date=context_start,
                end_date=context_end,
                limit=300,
            )
            merged_map = {ev.id: (ev, comp) for ev, comp in context_rows}
            for ev, comp in rows:
                merged_map[ev.id] = (ev, comp)
            merged_rows = list(merged_map.values())
            all_comps = load_all_competitors(db)
            content_lengths = load_content_lengths(
                db, [ev.content_id for ev, _ in merged_rows]
            )
            feature_annotations, _ = PatternDetectionService.annotate_events(
                merged_rows,
                all_competitors=all_comps,
                content_lengths=content_lengths,
            )

        matched_by_doc: Dict[str, List[HistoricalMemoryRef]] = {}
        telemetry: Optional[HindsightTelemetryOut] = None
        if include_memory_context and rows:
            settings = get_settings()
            comp_names = sorted({comp.name for _ev, comp in rows})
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
        for ev, comp in rows:
            base = event_model_to_schema(ev, competitor_name=comp.name)
            pub_utc = ensure_utc(ev.published_at)
            col_utc = ensure_utc(ev.collected_at) or ev.collected_at
            eff = pub_utc if pub_utc is not None else col_utc
            date_src: Literal["published_at", "collected_at"] = (
                "published_at" if pub_utc is not None else "collected_at"
            )
            feat = feature_annotations.get(ev.id)
            items_out.append(
                TimelineEventOut(
                    **base.model_dump(),
                    effective_date=eff,
                    date_source=date_src,
                    matched_memories=matched_by_doc.get(ev.hindsight_document_id, [])[:3],
                    is_probable_duplicate=bool(feat.is_probable_duplicate) if feat else False,
                    duplicate_of_event_id=feat.duplicate_of_event_id if feat else None,
                    duplicate_group_id=feat.duplicate_group_id if feat else None,
                    mentioned_competitors=list(feat.mentioned_competitors) if feat else [],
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
    async def get_patterns(
        db: Session,
        hindsight_service: Optional[HindsightService] = None,
        *,
        competitor_id: Optional[int] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        window_days: int = 14,
        min_occurrences: int = 2,
        include_duplicates: bool = False,
        include_memory_context: bool = False,
    ) -> TimelinePatternsResponse:
        """Compute deterministic historical patterns (zero Groq calls; optional scoped Hindsight Recall)."""
        norm_start = ensure_utc(start_date)
        norm_end = ensure_utc(end_date)
        if norm_start is not None and norm_end is not None and norm_start > norm_end:
            raise ValueError("start_date must be less than or equal to end_date.")

        scoped_ids = [competitor_id] if competitor_id is not None else None
        rows = query_scoped_events(
            db,
            competitor_ids=scoped_ids,
            start_date=norm_start,
            end_date=norm_end,
            limit=500,
        )
        all_comps = load_all_competitors(db)
        content_lengths = load_content_lengths(
            db, [ev.content_id for ev, _ in rows]
        )

        patterns = PatternDetectionService.analyze_events(
            rows,
            all_competitors=all_comps,
            content_lengths=content_lengths,
            scope_competitor_id=competitor_id,
            scope_start_date=norm_start,
            scope_end_date=norm_end,
            window_days=window_days,
            min_occurrences=min_occurrences,
            include_duplicates=include_duplicates,
        )

        if include_memory_context and hindsight_service is not None and rows:
            settings = get_settings()
            comp_names = sorted({comp.name for _ev, comp in rows})
            recall_query = (
                f"Historical patterns, recurring strategies, and developments for {', '.join(comp_names)}"
            )
            memories, telemetry, _ = await gather_hindsight_evidence(
                hindsight_service,
                recall_query=recall_query,
                reflect_query=recall_query,
                bank_id=settings.hindsight_bank_id,
                competitors_for_tags=comp_names if competitor_id is not None else None,
                start_date=norm_start,
                end_date=norm_end,
                recall_max_tokens=2048,
                budget="low",
                run_reflect=False,
            )
            status_out = patterns.status
            if not telemetry.recall_success:
                status_out = "partial_degraded"
            patterns = patterns.model_copy(
                update={
                    "status": status_out,
                    "historical_memories": memories[:12],
                    "hindsight": telemetry,
                }
            )

        return patterns

    @staticmethod
    async def get_event_connections(
        db: Session,
        hindsight_service: HindsightService,
        *,
        event_id: int,
        scope: Literal["all", "same_competitor"] = "all",
    ) -> TimelineEventConnectionsResponse:
        """Return deterministic links, strict past-only history comparison, and scoped Hindsight Recall."""
        row = db.execute(
            select(CompetitorEvent, Competitor)
            .join(Competitor, Competitor.id == CompetitorEvent.competitor_id)
            .where(CompetitorEvent.id == event_id)
        ).first()
        if row is None:
            raise EventNotFoundError(f"Intelligence event id={event_id} not found.")

        ev, comp = row
        ev_ref = event_to_supporting_ref(ev, competitor_name=comp.name)
        ev_eff_date = ensure_utc(ev.published_at) or ensure_utc(ev.collected_at) or ev.collected_at

        # Build deterministic links & past-only history comparison over stored events (zero LLM calls).
        all_rows = query_scoped_events(db, limit=300)
        if not any(r_ev.id == ev.id for r_ev, _ in all_rows):
            all_rows.append((ev, comp))
        all_comps = load_all_competitors(db)
        content_lengths = load_content_lengths(
            db, [r_ev.content_id for r_ev, _ in all_rows]
        )
        det_links, hist_comparison, dup_group = PatternDetectionService.build_links_for_event(
            ev.id,
            all_rows,
            all_competitors=all_comps,
            content_lengths=content_lengths,
            limit=12,
        )
        if scope == "same_competitor":
            det_links = [lk for lk in det_links if lk.scope == "same_competitor"]

        # Scope Hindsight Recall to tracked competitors (or strictly this competitor) & up to this
        # event's effective date so untracked orgs and future events never leak as prior context.
        allowed_comp_names = (
            [comp.name] if scope == "same_competitor" else [c.name for c in all_comps]
        )
        tags = build_hindsight_tags(allowed_comp_names)
        temporal_window = build_hindsight_temporal_window(None, ev_eff_date)
        recall_query = f"{comp.name} {ev.title} — {ev.summary[:160]}"
        rec_kwargs: Dict[str, object] = {
            "query": recall_query,
            "bank_id": ev.hindsight_bank_id,
            "tags": tags,
            "tags_match": "any_strict" if tags else "any",
            "max_tokens": 2048,
            "budget": "mid",
        }
        if temporal_window is not None:
            rec_kwargs["temporal_window"] = temporal_window
        rec_outcome = await hindsight_service.recall_competitor_intelligence(**rec_kwargs)  # type: ignore[arg-type]

        self_memories: List[HistoricalMemoryRef] = []
        related_memories: List[HistoricalMemoryRef] = []
        related_doc_ids: List[str] = []
        seen_text: set[str] = set()
        doc_to_comp: Dict[str, Competitor] = {
            r_ev.hindsight_document_id: r_comp
            for r_ev, r_comp in all_rows
            if r_ev.hindsight_document_id
        }
        comp_by_name: Dict[str, Competitor] = {
            c.name.strip().lower(): c for c in all_comps if c.name
        }
        comp_by_slug: Dict[str, Competitor] = {
            _slugify(c.name): c for c in all_comps if c.name
        }

        for item in rec_outcome.results:
            # Verify competitor scope and ensure retrieved memory is not dated AFTER the anchor event.
            if not verify_memory_matches_scope(
                item,
                allowed_competitors=allowed_comp_names,
                end_date=ev_eff_date,
            ):
                continue
            ref = recalled_to_memory_ref(item, source_kind="recall")
            resolved_comp = _resolve_memory_competitor(
                item,
                doc_to_comp=doc_to_comp,
                comp_by_name=comp_by_name,
                comp_by_slug=comp_by_slug,
            )
            if resolved_comp is not None:
                mem_scope: Optional[Literal["same_competitor", "cross_competitor"]] = (
                    "same_competitor" if resolved_comp.id == comp.id else "cross_competitor"
                )
                updates: Dict[str, object] = {"scope": mem_scope}
                if not ref.competitor:
                    updates["competitor"] = resolved_comp.name
                ref = ref.model_copy(update=updates)
            else:
                ref = ref.model_copy(update={"scope": None})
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
        seen_related_ids: set[int] = set()
        if related_doc_ids:
            rel_filters = [
                CompetitorEvent.hindsight_document_id.in_(related_doc_ids),
                CompetitorEvent.id != ev.id,
                func.coalesce(
                    CompetitorEvent.published_at, CompetitorEvent.collected_at
                ) <= ev_eff_date,
            ]
            if scope == "same_competitor":
                rel_filters.append(CompetitorEvent.competitor_id == comp.id)
            rel_rows = db.execute(
                select(CompetitorEvent, Competitor)
                .join(Competitor, Competitor.id == CompetitorEvent.competitor_id)
                .where(*rel_filters)
                .order_by(
                    func.coalesce(
                        CompetitorEvent.published_at, CompetitorEvent.collected_at
                    ).desc()
                )
                .limit(6)
            ).all()
            for rel_ev, rel_comp in rel_rows:
                related_db_events.append(event_to_supporting_ref(rel_ev, competitor_name=rel_comp.name))
                seen_related_ids.add(rel_ev.id)

        # Deterministic fallback/supplement so related_db_events still works without Hindsight.
        for link in det_links:
            if len(related_db_events) >= 8:
                break
            if link.event_id not in seen_related_ids:
                related_db_events.append(link.related_event)
                seen_related_ids.add(link.event_id)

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
            deterministic_links=det_links,
            historical_comparison=hist_comparison,
            probable_duplicate_group=dup_group,
        )
