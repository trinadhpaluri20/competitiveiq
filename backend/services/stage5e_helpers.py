"""Shared provenance, MySQL querying, and Hindsight evidence helpers for Stage 5E services."""

import asyncio
from datetime import datetime
from typing import Dict, List, Literal, Optional, Sequence, Tuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ai_engine.hindsight_service import HindsightService, _slugify
from ai_engine.schemas import RecalledMemoryItem
from backend.models import Competitor, CompetitorEvent
from backend.schemas.stage5e import (
    HindsightTelemetryOut,
    HistoricalMemoryRef,
    SupportingEventRef,
)
from backend.security import sanitize_public_error
from backend.services.intelligence_service import ensure_utc


def event_to_supporting_ref(
    ev: CompetitorEvent,
    competitor_name: Optional[str] = None,
) -> SupportingEventRef:
    """Serialize a stored CompetitorEvent into a traceable SupportingEventRef."""
    comp_name = competitor_name or (ev.competitor.name if ev.competitor is not None else "Unknown")
    return SupportingEventRef(
        event_id=ev.id,
        competitor_id=ev.competitor_id,
        competitor_name=comp_name,
        title=ev.title,
        category=ev.category,
        importance=ev.importance,
        confidence=ev.confidence,
        published_at=ensure_utc(ev.published_at),
        collected_at=ensure_utc(ev.collected_at) or ev.collected_at,
        source_url=ev.source_url,
        hindsight_document_id=ev.hindsight_document_id,
        hindsight_status=ev.hindsight_status,
    )


def recalled_to_memory_ref(
    item: RecalledMemoryItem,
    source_kind: Literal["recall", "reflect"] = "recall",
) -> HistoricalMemoryRef:
    """Convert a Hindsight RecalledMemoryItem into a clean HistoricalMemoryRef."""
    meta = item.metadata or {}
    return HistoricalMemoryRef(
        memory_id=item.id,
        document_id=item.document_id,
        competitor=meta.get("competitor"),
        event_category=meta.get("event_category"),
        source_url=meta.get("source_url"),
        occurred_start=item.occurred_start or meta.get("published_at"),
        text=item.text,
        source_kind=source_kind,
    )


def query_scoped_events(
    db: Session,
    *,
    competitor_ids: Optional[Sequence[int]] = None,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    limit: int = 100,
) -> List[Tuple[CompetitorEvent, Competitor]]:
    """Query MySQL CompetitorEvents joined with Competitor for a validated date/company scope."""
    norm_start = ensure_utc(start_date)
    norm_end = ensure_utc(end_date)
    if norm_start is not None and norm_end is not None and norm_start > norm_end:
        raise ValueError("start_date must be less than or equal to end_date.")

    effective_date = func.coalesce(CompetitorEvent.published_at, CompetitorEvent.collected_at)
    stmt = (
        select(CompetitorEvent, Competitor)
        .join(Competitor, Competitor.id == CompetitorEvent.competitor_id)
    )
    if competitor_ids is not None:
        stmt = stmt.where(CompetitorEvent.competitor_id.in_(list(competitor_ids)))
    if norm_start is not None:
        stmt = stmt.where(effective_date >= norm_start)
    if norm_end is not None:
        stmt = stmt.where(effective_date <= norm_end)

    stmt = stmt.order_by(effective_date.desc(), CompetitorEvent.id.desc()).limit(limit)
    rows = db.execute(stmt).all()
    return [(ev, comp) for ev, comp in rows]


async def gather_hindsight_evidence(
    hindsight_service: HindsightService,
    *,
    recall_query: str,
    reflect_query: str,
    bank_id: Optional[str] = None,
    competitors_for_tags: Optional[Sequence[str]] = None,
    recall_max_tokens: int = 2048,
    budget: str = "low",
    run_reflect: bool = True,
) -> Tuple[List[HistoricalMemoryRef], HindsightTelemetryOut, Dict[str, List[HistoricalMemoryRef]]]:
    """Run Hindsight Recall and conditional Reflect safely and return memories + telemetry."""
    target_bank = bank_id or hindsight_service.default_bank_id
    tags: Optional[List[str]] = None
    if competitors_for_tags and len(competitors_for_tags) == 1:
        tags = [f"competitor:{_slugify(competitors_for_tags[0])}"]

    recall_coro = hindsight_service.recall_competitor_intelligence(
        query=recall_query,
        bank_id=target_bank,
        tags=tags,
        tags_match="any",
        max_tokens=recall_max_tokens,
        budget=budget,
    )
    if run_reflect:
        reflect_coro = hindsight_service.reflect_competitor_strategy(
            query=reflect_query,
            bank_id=target_bank,
            tags=tags,
            tags_match="any",
            budget=budget,
        )
        recall_res, reflect_res = await asyncio.gather(
            recall_coro, reflect_coro, return_exceptions=True
        )
    else:
        try:
            recall_res = await recall_coro
        except Exception as exc:
            recall_res = exc
        reflect_res = None

    memories: List[HistoricalMemoryRef] = []
    by_doc_id: Dict[str, List[HistoricalMemoryRef]] = {}
    seen_keys: set[tuple[Optional[str], str]] = set()

    def _register_mem(ref: HistoricalMemoryRef) -> None:
        key = (ref.memory_id, ref.text[:100])
        if key in seen_keys:
            return
        seen_keys.add(key)
        memories.append(ref)
        if ref.document_id:
            by_doc_id.setdefault(ref.document_id, []).append(ref)

    recall_ok = False
    recalled_count = 0
    recall_error: Optional[str] = None
    hs_secret = getattr(hindsight_service, "_api_key", "") or ""
    if isinstance(recall_res, Exception):
        recall_error = sanitize_public_error(
            str(recall_res),
            fallback="Hindsight Recall temporarily unavailable.",
            secrets=(hs_secret,),
        )
    else:
        recall_ok = bool(recall_res.success)
        recalled_count = int(recall_res.count or 0)
        recall_error = (
            sanitize_public_error(
                recall_res.error,
                fallback="Hindsight Recall temporarily unavailable.",
                secrets=(hs_secret,),
            )
            if recall_res.error
            else None
        )
        for r_item in recall_res.results:
            _register_mem(recalled_to_memory_ref(r_item, source_kind="recall"))

    reflect_ok = False
    reflect_based_on = 0
    reflect_summary: Optional[str] = None
    reflect_error: Optional[str] = None
    if run_reflect:
        if isinstance(reflect_res, Exception):
            reflect_error = sanitize_public_error(
                str(reflect_res),
                fallback="Hindsight Reflect temporarily unavailable.",
                secrets=(hs_secret,),
            )
        elif reflect_res is not None:
            reflect_ok = bool(reflect_res.success)
            reflect_based_on = int(reflect_res.based_on_count or 0)
            reflect_summary = reflect_res.text.strip() if reflect_res.text else None
            reflect_error = (
                sanitize_public_error(
                    reflect_res.error,
                    fallback="Hindsight Reflect temporarily unavailable.",
                    secrets=(hs_secret,),
                )
                if reflect_res.error
                else None
            )
            for b_item in getattr(reflect_res, "based_on_items", []) or []:
                _register_mem(recalled_to_memory_ref(b_item, source_kind="reflect"))

    telemetry = HindsightTelemetryOut(
        bank_id=target_bank,
        recall_used=True,
        recall_success=recall_ok,
        recalled_memories_count=recalled_count,
        recall_error=recall_error,
        reflect_used=bool(run_reflect),
        reflect_success=reflect_ok,
        reflect_based_on_count=reflect_based_on,
        reflect_summary=reflect_summary,
        reflect_error=reflect_error,
    )
    return memories, telemetry, by_doc_id


def build_events_digest_text(
    rows: Sequence[Tuple[CompetitorEvent, Competitor]],
    *,
    max_events: int = 24,
    max_chars: int = 8500,
) -> str:
    """Format stored MySQL events concisely for grounded Groq synthesis within token limits."""
    lines: List[str] = []
    total_len = 0
    for ev, comp in rows[:max_events]:
        pub_dt = ensure_utc(ev.published_at) or ensure_utc(ev.collected_at)
        date_str = pub_dt.strftime("%Y-%m-%d") if pub_dt else "unknown-date"
        facts = list(ev.verified_facts_json or [])[:2]
        facts_str = "; ".join(facts) if facts else ev.summary
        metrics = list(ev.prices_or_metrics_json or [])
        metrics_str = f" | metrics={'; '.join(metrics[:2])}" if metrics else ""
        line = (
            f"- [event_id={ev.id} | {comp.name} | {ev.category} | {ev.importance} | "
            f"pub={date_str}] {ev.title}: {facts_str}{metrics_str}"
        )
        if total_len + len(line) + 1 > max_chars:
            break
        lines.append(line)
        total_len += len(line) + 1
    return "\n".join(lines)


def hydrate_supporting_events(
    event_ids: Sequence[int],
    events_by_id: Dict[int, Tuple[CompetitorEvent, Competitor]],
    fallback_events: Optional[Sequence[Tuple[CompetitorEvent, Competitor]]] = None,
    max_fallback: int = 2,
) -> List[SupportingEventRef]:
    """Resolve real MySQL event references cleanly, ignoring any unknown/hallucinated IDs."""
    refs: List[SupportingEventRef] = []
    seen: set[int] = set()
    for eid in event_ids:
        if eid in seen or eid not in events_by_id:
            continue
        seen.add(eid)
        ev, comp = events_by_id[eid]
        refs.append(event_to_supporting_ref(ev, competitor_name=comp.name))

    if not refs and fallback_events:
        for ev, comp in fallback_events[:max_fallback]:
            if ev.id not in seen:
                seen.add(ev.id)
                refs.append(event_to_supporting_ref(ev, competitor_name=comp.name))
    return refs
