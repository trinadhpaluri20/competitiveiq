"""Shared provenance, MySQL querying, and Hindsight evidence helpers for Stage 5E services."""

import asyncio
from datetime import datetime, timezone
from typing import Dict, List, Literal, Optional, Sequence, Set, Tuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ai_engine.groq_client import GroqExtractionError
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


class IntelligenceSynthesisError(RuntimeError):
    """Raised when Groq synthesis fails and cannot produce a grounded response."""

    def __init__(
        self,
        message: str,
        *,
        retry_after_seconds: Optional[float] = None,
        is_rate_limit: bool = False,
        is_daily_limit: bool = False,
    ) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds
        self.is_rate_limit = is_rate_limit
        self.is_daily_limit = is_daily_limit


def raise_synthesis_error_from_groq(exc: GroqExtractionError) -> None:
    """Translate GroqExtractionError into IntelligenceSynthesisError keeping rate-limit metadata."""
    raise IntelligenceSynthesisError(
        str(exc),
        retry_after_seconds=getattr(exc, "retry_after_seconds", None),
        is_rate_limit=bool(
            getattr(exc, "retry_after_seconds", None) is not None
            or getattr(exc, "is_daily_limit", False)
            or "429" in str(exc)
            or "rate limit" in str(exc).lower()
        ),
        is_daily_limit=bool(getattr(exc, "is_daily_limit", False)),
    ) from exc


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


def build_hindsight_tags(
    competitors_for_tags: Optional[Sequence[str]],
) -> Optional[List[str]]:
    """Build deduplicated competitor:* Hindsight tags across 1 or multiple competitors."""
    if not competitors_for_tags:
        return None
    tags: List[str] = []
    seen: Set[str] = set()
    for name in competitors_for_tags:
        cleaned = (name or "").strip()
        if not cleaned:
            continue
        tag = f"competitor:{_slugify(cleaned)}"
        if tag not in seen:
            seen.add(tag)
            tags.append(tag)
    return tags or None


def build_hindsight_temporal_window(
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
) -> Optional[Dict[str, datetime]]:
    """Build a valid Hindsight TemporalWindow when start_date (and optionally end_date) exist."""
    norm_start = ensure_utc(start_date)
    norm_end = ensure_utc(end_date)
    if norm_start is None:
        return None
    resolved_end = norm_end if norm_end is not None else max(datetime.now(timezone.utc), norm_start)
    if resolved_end < norm_start:
        return None
    return {"start": norm_start, "end": resolved_end}


def _parse_memory_datetime(item: RecalledMemoryItem) -> Optional[datetime]:
    """Parse ISO/datetime timestamp from Hindsight memory fields safely."""
    meta = item.metadata or {}
    candidates = (item.occurred_start, meta.get("published_at"), item.mentioned_at)
    for raw in candidates:
        if raw is None:
            continue
        if isinstance(raw, datetime):
            return ensure_utc(raw)
        txt = str(raw).strip()
        if not txt:
            continue
        if txt.endswith("Z"):
            txt = txt[:-1] + "+00:00"
        try:
            return ensure_utc(datetime.fromisoformat(txt))
        except ValueError:
            continue
    return None


def verify_memory_matches_scope(
    item: RecalledMemoryItem,
    *,
    allowed_competitors: Optional[Sequence[str]] = None,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
) -> bool:
    """Verify a Hindsight memory belongs to the intended competitor(s) and date range."""
    if allowed_competitors:
        allowed_lower = {c.strip().lower() for c in allowed_competitors if c and c.strip()}
        allowed_slug_vals = {_slugify(c) for c in allowed_competitors if c and c.strip()}
        allowed_slug_tags = {f"competitor:{slug}" for slug in allowed_slug_vals}

        meta = item.metadata or {}
        comp_meta = str(meta.get("competitor") or "").strip().lower()
        comp_tags = {
            str(t).strip().lower()
            for t in (item.tags or [])
            if str(t).strip().lower().startswith("competitor:")
        }
        if comp_meta:
            if comp_meta not in allowed_lower and _slugify(comp_meta) not in allowed_slug_vals:
                return False
        elif comp_tags:
            if not (comp_tags & allowed_slug_tags):
                return False
        else:
            return False

    norm_start = ensure_utc(start_date)
    norm_end = ensure_utc(end_date)
    if norm_start is not None or norm_end is not None:
        mem_dt = _parse_memory_datetime(item)
        if mem_dt is None:
            return False
        if norm_start is not None and mem_dt < norm_start:
            return False
        if norm_end is not None and mem_dt > norm_end:
            return False

    return True


async def gather_hindsight_evidence(
    hindsight_service: HindsightService,
    *,
    recall_query: str,
    reflect_query: str,
    bank_id: Optional[str] = None,
    competitors_for_tags: Optional[Sequence[str]] = None,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    recall_max_tokens: int = 2048,
    budget: str = "low",
    run_reflect: bool = True,
) -> Tuple[List[HistoricalMemoryRef], HindsightTelemetryOut, Dict[str, List[HistoricalMemoryRef]]]:
    """Run Hindsight Recall and conditional Reflect safely with competitor & date verification."""
    target_bank = bank_id or hindsight_service.default_bank_id
    tags = build_hindsight_tags(competitors_for_tags)
    tags_match: Literal["any", "any_strict"] = "any_strict" if tags else "any"
    temporal_window = build_hindsight_temporal_window(start_date, end_date)

    recall_kwargs: Dict[str, object] = {
        "query": recall_query,
        "bank_id": target_bank,
        "tags": tags,
        "tags_match": tags_match,
        "max_tokens": recall_max_tokens,
        "budget": budget,
    }
    if temporal_window is not None:
        recall_kwargs["temporal_window"] = temporal_window

    recall_coro = hindsight_service.recall_competitor_intelligence(**recall_kwargs)  # type: ignore[arg-type]
    if run_reflect:
        reflect_coro = hindsight_service.reflect_competitor_strategy(
            query=reflect_query,
            bank_id=target_bank,
            tags=tags,
            tags_match=tags_match,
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
        raw_results = list(recall_res.results or [])
        verified_results = [
            r_item
            for r_item in raw_results
            if verify_memory_matches_scope(
                r_item,
                allowed_competitors=competitors_for_tags,
                start_date=start_date,
                end_date=end_date,
            )
        ]
        if len(verified_results) == len(raw_results):
            recalled_count = int(recall_res.count or len(verified_results))
        else:
            recalled_count = len(verified_results)

        recall_error = (
            sanitize_public_error(
                recall_res.error,
                fallback="Hindsight Recall temporarily unavailable.",
                secrets=(hs_secret,),
            )
            if recall_res.error
            else None
        )
        for r_item in verified_results:
            _register_mem(recalled_to_memory_ref(r_item, source_kind="recall"))

    reflect_ok = False
    reflect_based_on = 0
    reflect_summary: Optional[str] = None
    reflect_error: Optional[str] = None
    has_date_filter = start_date is not None or end_date is not None
    has_scope_filter = bool(competitors_for_tags) or has_date_filter
    if run_reflect:
        if isinstance(reflect_res, Exception):
            reflect_error = sanitize_public_error(
                str(reflect_res),
                fallback="Hindsight Reflect temporarily unavailable.",
                secrets=(hs_secret,),
            )
        elif reflect_res is not None:
            reflect_ok = bool(reflect_res.success)
            raw_reflect_items = list(getattr(reflect_res, "based_on_items", []) or [])
            raw_based_on_count = int(reflect_res.based_on_count or 0)
            verified_reflect_items = [
                b_item
                for b_item in raw_reflect_items
                if verify_memory_matches_scope(
                    b_item,
                    allowed_competitors=competitors_for_tags,
                    start_date=start_date,
                    end_date=end_date,
                )
            ]
            if len(verified_reflect_items) == len(raw_reflect_items):
                reflect_based_on = raw_based_on_count or len(verified_reflect_items)
            else:
                reflect_based_on = len(verified_reflect_items)

            candidate_summary = reflect_res.text.strip() if reflect_res.text else None
            reflect_error = (
                sanitize_public_error(
                    reflect_res.error,
                    fallback="Hindsight Reflect temporarily unavailable.",
                    secrets=(hs_secret,),
                )
                if reflect_res.error
                else None
            )

            # Hindsight areflect does not accept temporal_window; never forward an unverified or
            # out-of-scope Reflect narrative into downstream AI synthesis prompts.
            if reflect_ok and candidate_summary and has_scope_filter:
                dropped_items = len(verified_reflect_items) < len(raw_reflect_items)
                unverifiable_dates = has_date_filter and (
                    not raw_reflect_items or raw_based_on_count > len(raw_reflect_items)
                )
                if dropped_items or unverifiable_dates:
                    reflect_summary = None
                    reflect_ok = False
                    if has_date_filter and not verified_reflect_items:
                        reflect_error = (
                            "Hindsight Reflect summary omitted because no verified source memories "
                            "matched the requested date range."
                        )
                    elif has_date_filter and dropped_items:
                        reflect_error = (
                            "Hindsight Reflect summary omitted because it included memories outside "
                            "the requested date range or competitor scope (in-range memories preserved)."
                        )
                    elif has_date_filter:
                        reflect_error = (
                            "Hindsight Reflect summary omitted because source-memory dates could not "
                            "all be verified against the requested date range."
                        )
                    else:
                        reflect_error = (
                            "Hindsight Reflect summary omitted because it included memories outside "
                            "the requested competitor scope (in-scope memories preserved)."
                        )
                else:
                    reflect_summary = candidate_summary
            else:
                reflect_summary = candidate_summary

            for b_item in verified_reflect_items:
                _register_mem(recalled_to_memory_ref(b_item, source_kind="reflect"))

    # When only end_date is specified, Hindsight's TemporalWindow still requires a start boundary
    # and is only a ranking arm, not a filter; strict upper-bound exclusion is enforced via
    # verify_memory_matches_scope(..., end_date=end_date) above.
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
    *,
    allowed_competitor_ids: Optional[Set[int]] = None,
) -> List[SupportingEventRef]:
    """Resolve ONLY explicitly cited, in-scope MySQL event IDs (never fabricates fallback citations)."""
    refs: List[SupportingEventRef] = []
    seen: set[int] = set()
    for eid in event_ids:
        if eid in seen or eid not in events_by_id:
            continue
        ev, comp = events_by_id[eid]
        if allowed_competitor_ids is not None and comp.id not in allowed_competitor_ids:
            continue
        seen.add(eid)
        refs.append(event_to_supporting_ref(ev, competitor_name=comp.name))
    return refs
