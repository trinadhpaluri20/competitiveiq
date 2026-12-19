"""Competitor Comparison service grounded in MySQL events, Hindsight memory, and Groq."""

import logging
from collections import defaultdict
from datetime import datetime, timezone
from typing import Dict, List, Literal, Optional, Sequence, Tuple

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ai_engine.groq_client import GroqExtractionError, GroqService, get_shared_groq_rate_limiter
from ai_engine.hindsight_service import HindsightService
from backend.config import get_settings
from backend.models import CollectedContent, Competitor, CompetitorEvent
from backend.schemas.stage5e import (
    COMPARISON_DIMENSIONS,
    ComparisonDimensionCompetitorCell,
    ComparisonDimensionOut,
    ComparisonObservationOut,
    ComparisonResponse,
    ComparisonTimelinePoint,
    CompetitorComparisonSummaryOut,
    HindsightTelemetryOut,
    SupportingEventRef,
)
from backend.services.competitor_service import CompetitorNotFoundError
from backend.services.intelligence_service import ensure_utc
from backend.services.pattern_detection_service import (
    PatternDetectionService,
    load_all_competitors,
    load_content_lengths,
)
from backend.services.stage5e_helpers import (
    build_events_digest_text,
    event_to_supporting_ref,
    gather_hindsight_evidence,
    hydrate_supporting_events,
    query_scoped_events,
    raise_synthesis_error_from_groq,
)

logger = logging.getLogger(__name__)

INSUFFICIENT_EVIDENCE_MSG = "Insufficient evidence available"


class _GroqDimSynthesis(BaseModel):
    dimension_key: str
    factual_summary: str = Field(..., min_length=1)
    ai_interpretation: str = Field(..., min_length=1)


class _GroqObsItem(BaseModel):
    statement: str = Field(..., min_length=1)
    supporting_event_ids: List[int] = Field(default_factory=list)


class _GroqComparisonPayload(BaseModel):
    overview_facts: List[str] = Field(default_factory=list)
    overview_fact_event_ids: List[int] = Field(default_factory=list)
    overview_interpretation: str = Field(..., min_length=1)
    dimensions: List[_GroqDimSynthesis] = Field(default_factory=list)
    historical_developments: List[_GroqObsItem] = Field(default_factory=list)
    key_similarities: List[_GroqObsItem] = Field(default_factory=list)
    important_differences: List[_GroqObsItem] = Field(default_factory=list)
    strategic_implications: List[_GroqObsItem] = Field(default_factory=list)


_COMPARISON_JSON_SCHEMA = {
    "type": "object",
    "properties": {
        "overview_facts": {"type": "array", "items": {"type": "string"}},
        "overview_fact_event_ids": {"type": "array", "items": {"type": "integer"}},
        "overview_interpretation": {"type": "string"},
        "historical_developments": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "statement": {"type": "string"},
                    "supporting_event_ids": {"type": "array", "items": {"type": "integer"}},
                },
                "required": ["statement", "supporting_event_ids"],
                "additionalProperties": False,
            },
        },
        "key_similarities": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "statement": {"type": "string"},
                    "supporting_event_ids": {"type": "array", "items": {"type": "integer"}},
                },
                "required": ["statement", "supporting_event_ids"],
                "additionalProperties": False,
            },
        },
        "important_differences": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "statement": {"type": "string"},
                    "supporting_event_ids": {"type": "array", "items": {"type": "integer"}},
                },
                "required": ["statement", "supporting_event_ids"],
                "additionalProperties": False,
            },
        },
        "strategic_implications": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "statement": {"type": "string"},
                    "supporting_event_ids": {"type": "array", "items": {"type": "integer"}},
                },
                "required": ["statement", "supporting_event_ids"],
                "additionalProperties": False,
            },
        },
        "dimensions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "dimension_key": {"type": "string", "enum": [k for k, _ in COMPARISON_DIMENSIONS]},
                    "factual_summary": {"type": "string"},
                    "ai_interpretation": {"type": "string"},
                },
                "required": ["dimension_key", "factual_summary", "ai_interpretation"],
                "additionalProperties": False,
            },
        },
    },
    "required": [
        "overview_facts",
        "overview_fact_event_ids",
        "overview_interpretation",
        "historical_developments",
        "key_similarities",
        "important_differences",
        "strategic_implications",
        "dimensions",
    ],
    "additionalProperties": False,
}

_COMPARISON_SYSTEM_PROMPT = """You are an objective enterprise competitive-intelligence analyst comparing selected companies.
You are given verified events from MySQL (with real `event_id` integers), pre-computed dimension counts, deterministic historical pattern summaries, and longitudinal patterns from Hindsight Cloud.

Strict rules:
1. NEVER invent pricing changes, revenue, market share, arbitrary scores/rankings, or unverified product claims. Benchmark or evaluation token costs are NOT product pricing changes.
2. Provide 2 short factual bullets (<= 18 words each) in `overview_facts`, cite their real `event_id` integers in `overview_fact_event_ids`, and write 1 crisp sentence (<= 25 words) in `overview_interpretation`.
3. You MUST populate `historical_developments`, `key_similarities`, `important_differences`, and `strategic_implications` with 2 concise items each (1 sentence <= 18 words per item), citing ONLY real `event_id` integers from the input. Do not return empty arrays when events exist.
4. For `dimensions`, ONLY include the active dimensions listed in `ACTIVE DIMENSIONS TO SUMMARIZE` (omit zero-evidence dimensions; backend handles them automatically). Keep `factual_summary` and `ai_interpretation` to 1 crisp sentence (<= 15 words each).
5. Output valid JSON cleanly within budget."""


def _filter_events_for_dimension(
    dim_key: str,
    comp_events: Sequence[CompetitorEvent],
) -> List[CompetitorEvent]:
    """Deterministically match stored MySQL events to one of the 8 comparison dimensions."""
    if dim_key == "product_launches":
        return [e for e in comp_events if e.category == "product_launch"]
    if dim_key == "feature_development":
        return [e for e in comp_events if e.category == "feature_update"]
    if dim_key == "research_and_innovation":
        return [e for e in comp_events if e.category == "research_development"]
    if dim_key == "pricing_changes":
        matched: List[CompetitorEvent] = []
        explicit_pricing_phrases = (
            "pricing change",
            "price cut",
            "price increase",
            "price drop",
            "pricing tier",
            "api pricing",
            "subscription pricing",
            "per-token pricing",
            "per million tokens",
            "monthly subscription",
        )
        for e in comp_events:
            if e.category == "pricing_change":
                matched.append(e)
            elif e.prices_or_metrics_json:
                joined = " ".join(str(x) for x in e.prices_or_metrics_json).lower()
                if any(phrase in joined for phrase in explicit_pricing_phrases):
                    matched.append(e)
        return matched
    if dim_key == "partnerships":
        return [e for e in comp_events if e.category == "partnership"]
    if dim_key == "business_strategy":
        return [e for e in comp_events if e.category == "business_strategy"]
    if dim_key == "historical_activity":
        return list(comp_events)
    if dim_key == "market_positioning":
        return [
            e
            for e in comp_events
            if e.category in ("business_strategy", "product_launch", "partnership")
        ]
    return []


class ComparisonService:
    """Produces evidence-grounded multi-competitor comparisons."""

    def __init__(
        self,
        groq_service: Optional[GroqService] = None,
        hindsight_service: Optional[HindsightService] = None,
    ) -> None:
        self.groq_service = groq_service or GroqService(
            rate_limiter=get_shared_groq_rate_limiter()
        )
        self.hindsight_service = hindsight_service or HindsightService()

    async def compare_competitors(
        self,
        db: Session,
        *,
        competitor_ids: Sequence[int],
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
    ) -> ComparisonResponse:
        """Compare 2+ competitors using MySQL data, Hindsight Recall/Reflect, and Groq synthesis."""
        norm_start = ensure_utc(start_date)
        norm_end = ensure_utc(end_date)
        if norm_start is not None and norm_end is not None and norm_start > norm_end:
            raise ValueError("start_date must be less than or equal to end_date.")

        competitors_map: Dict[int, Competitor] = {}
        ordered_competitors: List[Competitor] = []
        for cid in competitor_ids:
            comp = db.get(Competitor, cid)
            if comp is None:
                raise CompetitorNotFoundError(f"Competitor id={cid} not found.")
            competitors_map[cid] = comp
            ordered_competitors.append(comp)

        settings = get_settings()
        event_rows = query_scoped_events(
            db,
            competitor_ids=competitor_ids,
            start_date=norm_start,
            end_date=norm_end,
            limit=120,
        )

        # Count collected announcements per competitor in same scope
        effective_content_date = func.coalesce(
            CollectedContent.published_at, CollectedContent.collected_at
        )
        cc_stmt = select(
            CollectedContent.competitor_id, func.count(CollectedContent.id)
        ).where(CollectedContent.competitor_id.in_(list(competitor_ids)))
        if norm_start is not None:
            cc_stmt = cc_stmt.where(effective_content_date >= norm_start)
        if norm_end is not None:
            cc_stmt = cc_stmt.where(effective_content_date <= norm_end)
        cc_rows = db.execute(cc_stmt.group_by(CollectedContent.competitor_id)).all()
        collected_counts = {cid: int(cnt or 0) for cid, cnt in cc_rows}

        events_by_comp: Dict[int, List[CompetitorEvent]] = defaultdict(list)
        events_by_id: Dict[int, Tuple[CompetitorEvent, Competitor]] = {}
        timeline_buckets: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))

        for ev, comp in event_rows:
            events_by_comp[comp.id].append(ev)
            events_by_id[ev.id] = (ev, comp)
            eff_dt = ensure_utc(ev.published_at) or ensure_utc(ev.collected_at)
            if eff_dt is not None:
                day_key = eff_dt.strftime("%Y-%m-%d")
                timeline_buckets[day_key][comp.name] += 1

        comp_summaries: List[CompetitorComparisonSummaryOut] = []
        for comp in ordered_competitors:
            comp_evs = events_by_comp.get(comp.id, [])
            cat_counts: Dict[str, int] = defaultdict(int)
            dates: List[datetime] = []
            high_cnt = 0
            for ev in comp_evs:
                cat_counts[ev.category] += 1
                if ev.importance == "high":
                    high_cnt += 1
                dt = ensure_utc(ev.published_at) or ensure_utc(ev.collected_at)
                if dt is not None:
                    dates.append(dt)
            comp_summaries.append(
                CompetitorComparisonSummaryOut(
                    competitor_id=comp.id,
                    name=comp.name,
                    industry=comp.industry,
                    website_url=comp.website_url,
                    is_active=comp.is_active,
                    total_events=len(comp_evs),
                    total_collected_announcements=collected_counts.get(comp.id, 0),
                    high_importance_count=high_cnt,
                    earliest_event_date=min(dates) if dates else None,
                    latest_event_date=max(dates) if dates else None,
                    category_counts=dict(cat_counts),
                    recent_key_events=[
                        event_to_supporting_ref(e, competitor_name=comp.name)
                        for e in comp_evs[:4]
                    ],
                )
            )

        activity_timeline: List[ComparisonTimelinePoint] = []
        for day_key in sorted(timeline_buckets.keys()):
            day_map = {
                c.name: timeline_buckets[day_key].get(c.name, 0) for c in ordered_competitors
            }
            activity_timeline.append(
                ComparisonTimelinePoint(date=day_key, counts_by_competitor=day_map)
            )

        # Deterministically build per-dimension competitor cells from real MySQL events
        dim_cells_map: Dict[str, List[ComparisonDimensionCompetitorCell]] = {}
        dim_evidence_flags: Dict[str, bool] = {}
        for dim_key, _dim_label in COMPARISON_DIMENSIONS:
            cells: List[ComparisonDimensionCompetitorCell] = []
            any_evidence = False
            for comp in ordered_competitors:
                matched_evs = _filter_events_for_dimension(dim_key, events_by_comp.get(comp.id, []))
                if not matched_evs:
                    cells.append(
                        ComparisonDimensionCompetitorCell(
                            competitor_id=comp.id,
                            competitor_name=comp.name,
                            status="insufficient_evidence",
                            event_count=0,
                            facts=[],
                            insufficient_message=INSUFFICIENT_EVIDENCE_MSG,
                            supporting_events=[],
                        )
                    )
                else:
                    any_evidence = True
                    facts_out: List[str] = []
                    for me in matched_evs[:3]:
                        fact_text = (
                            me.verified_facts_json[0]
                            if me.verified_facts_json
                            else me.summary
                        )
                        facts_out.append(f"{me.title}: {fact_text}")
                    cells.append(
                        ComparisonDimensionCompetitorCell(
                            competitor_id=comp.id,
                            competitor_name=comp.name,
                            status="evidence_backed",
                            event_count=len(matched_evs),
                            facts=facts_out,
                            insufficient_message=None,
                            supporting_events=[
                                event_to_supporting_ref(me, competitor_name=comp.name)
                                for me in matched_evs[:4]
                            ],
                        )
                    )
            dim_cells_map[dim_key] = cells
            dim_evidence_flags[dim_key] = any_evidence

        comp_names_joined = " vs. ".join(c.name for c in ordered_competitors)
        now_utc = datetime.now(timezone.utc)

        if not event_rows:
            empty_dims = [
                ComparisonDimensionOut(
                    dimension_key=dim_key,
                    dimension_label=dim_label,
                    factual_summary=INSUFFICIENT_EVIDENCE_MSG,
                    ai_interpretation="No extracted events are available in this date range to infer patterns.",
                    has_sufficient_evidence=False,
                    per_competitor=dim_cells_map[dim_key],
                )
                for dim_key, dim_label in COMPARISON_DIMENSIONS
            ]
            return ComparisonResponse(
                status="insufficient_data",
                generated_at=now_utc,
                groq_model=None,
                start_date=norm_start,
                end_date=norm_end,
                competitors=comp_summaries,
                overview_facts=[
                    f"Zero extracted events exist for {comp_names_joined} within the requested filter window."
                ],
                overview_interpretation=INSUFFICIENT_EVIDENCE_MSG,
                dimensions=empty_dims,
                historical_developments=[],
                key_similarities=[],
                important_differences=[],
                strategic_implications=[],
                activity_timeline=activity_timeline,
                historical_memories=[],
                hindsight=HindsightTelemetryOut(bank_id=settings.hindsight_bank_id),
                warnings=["No extracted events found for the selected competitors and date window."],
            )

        recall_query = (
            f"Compare product launches, research updates, partnerships, pricing, and strategy "
            f"for {comp_names_joined}."
        )
        reflect_query = (
            f"Compare the strategic trajectories, similarities, differences, product focus, and "
            f"historical developments across {comp_names_joined} strictly using stored events."
        )
        memories, telemetry, _ = await gather_hindsight_evidence(
            self.hindsight_service,
            recall_query=recall_query,
            reflect_query=reflect_query,
            bank_id=settings.hindsight_bank_id,
            competitors_for_tags=[c.name for c in ordered_competitors],
            start_date=norm_start,
            end_date=norm_end,
            recall_max_tokens=2048,
            budget="low",
        )

        warnings: List[str] = []
        if not telemetry.recall_success and telemetry.recall_error:
            warnings.append(f"Hindsight Recall unavailable: {telemetry.recall_error}")
        if not telemetry.reflect_success and telemetry.reflect_error:
            warnings.append(f"Hindsight Reflect unavailable: {telemetry.reflect_error}")

        dim_summary_lines = []
        for dim_key, dim_label in COMPARISON_DIMENSIONS:
            cell_parts = [
                f"{cell.competitor_name}={cell.event_count} events"
                if cell.status == "evidence_backed"
                else f"{cell.competitor_name}=0 ({INSUFFICIENT_EVIDENCE_MSG})"
                for cell in dim_cells_map[dim_key]
            ]
            dim_summary_lines.append(f"- {dim_key} ({dim_label}): {', '.join(cell_parts)}")

        active_dims = [
            f"- {dim_key} ({dim_label}): {', '.join(f'{c.competitor_name}={c.event_count}' for c in dim_cells_map[dim_key])}"
            for dim_key, dim_label in COMPARISON_DIMENSIONS
            if dim_evidence_flags[dim_key]
        ]

        all_comps_for_patterns = load_all_competitors(db)
        content_lengths_map = load_content_lengths(
            db, [ev.content_id for ev, _ in event_rows]
        )
        pattern_digest = PatternDetectionService.build_pattern_digest_text(
            event_rows,
            all_competitors=all_comps_for_patterns,
            content_lengths=content_lengths_map,
            scope_start_date=norm_start,
            scope_end_date=norm_end,
            max_chars=1400,
        )

        events_digest = build_events_digest_text(event_rows, max_events=24, max_chars=6200)
        reflect_block = (
            telemetry.reflect_summary[:1400]
            if telemetry.reflect_summary
            else "Hindsight Reflect unavailable; ground comparison strictly on MySQL events."
        )
        recall_lines = "\n".join(
            f"- [{m.document_id or 'mem'} | {m.competitor or 'unknown'}] {m.text[:160]}"
            for m in memories[:8]
        ) or "No recalled memory excerpts."

        user_prompt = (
            f"Comparing: {comp_names_joined}\n\n"
            f"=== DIMENSION EVIDENCE COUNTS ===\n" + "\n".join(dim_summary_lines) + "\n\n"
            f"=== ACTIVE DIMENSIONS TO SUMMARIZE (ONLY THESE) ===\n"
            + ("\n".join(active_dims) if active_dims else "None")
            + "\n\n"
            f"=== DETERMINISTIC HISTORICAL PATTERN SUMMARY (MySQL-derived facts, NOT AI interpretation) ===\n{pattern_digest}\n\n"
            f"=== VERIFIED MYSQL EVENTS (cite ONLY these event_id integers) ===\n{events_digest}\n\n"
            f"=== HINDSIGHT REFLECT SYNTHESIS (based_on={telemetry.reflect_based_on_count}) ===\n{reflect_block}\n\n"
            f"=== HINDSIGHT RECALL EXCERPTS ===\n{recall_lines}"
        )

        try:
            groq_cmp, model_used = await self.groq_service.generate_structured_json(
                operation_label="competitor_comparison",
                system_prompt=_COMPARISON_SYSTEM_PROMPT,
                user_prompt=user_prompt,
                json_schema=_COMPARISON_JSON_SCHEMA,
                schema_name="competitor_comparison_synthesis",
                model_cls=_GroqComparisonPayload,
                max_tokens=950,
            )
        except GroqExtractionError as exc:
            logger.warning("Groq comparison synthesis failed: %s", exc)
            raise_synthesis_error_from_groq(exc)

        groq_dim_by_key = {d.dimension_key: d for d in groq_cmp.dimensions}
        final_dimensions: List[ComparisonDimensionOut] = []
        for dim_key, dim_label in COMPARISON_DIMENSIONS:
            has_ev = dim_evidence_flags[dim_key]
            g_dim = groq_dim_by_key.get(dim_key)
            if not has_ev:
                factual_txt = INSUFFICIENT_EVIDENCE_MSG
                interp_txt = f"No {dim_label.lower()} events were recorded in MySQL or recalled memory for the selected competitors during this period."
            else:
                factual_txt = (
                    g_dim.factual_summary.strip()
                    if g_dim
                    else f"Verified events recorded across {', '.join(c.competitor_name for c in dim_cells_map[dim_key] if c.event_count > 0)}."
                )
                interp_txt = (
                    g_dim.ai_interpretation.strip()
                    if g_dim
                    else "Review individual competitor evidence cells for recorded developments."
                )

            final_dimensions.append(
                ComparisonDimensionOut(
                    dimension_key=dim_key,
                    dimension_label=dim_label,
                    factual_summary=factual_txt,
                    ai_interpretation=interp_txt,
                    has_sufficient_evidence=has_ev,
                    per_competitor=dim_cells_map[dim_key],
                )
            )

        def _hydrate_obs(
            raw_list: Sequence[_GroqObsItem],
            basis: Literal["fact", "ai_interpretation"],
        ) -> List[ComparisonObservationOut]:
            hydrated: List[ComparisonObservationOut] = []
            for obs in raw_list:
                stmt = obs.statement.strip()
                if not stmt:
                    continue
                supporting_refs = hydrate_supporting_events(
                    obs.supporting_event_ids,
                    events_by_id,
                )
                is_verified = len(supporting_refs) > 0
                resolved_basis: Literal["fact", "ai_interpretation"] = (
                    basis if is_verified else "ai_interpretation"
                )
                hydrated.append(
                    ComparisonObservationOut(
                        statement=stmt,
                        basis_type=resolved_basis,
                        evidence_verified=is_verified,
                        evidence_status="verified" if is_verified else "unverified_claim",
                        supporting_events=supporting_refs,
                    )
                )
            return hydrated

        # Citation-gate overview_facts strictly (never present uncited AI prose as verified facts)
        raw_overview_facts = [f.strip() for f in groq_cmp.overview_facts if f.strip()]
        overview_refs = hydrate_supporting_events(
            groq_cmp.overview_fact_event_ids,
            events_by_id,
        )
        if overview_refs:
            verified_overview_facts = raw_overview_facts
            overview_unverified: List[str] = []
            overview_verified = True
        else:
            verified_overview_facts = []
            overview_unverified = raw_overview_facts
            overview_verified = len(raw_overview_facts) == 0
            if raw_overview_facts:
                warnings.append(
                    "Overview summary bullets lacked valid cited event IDs and are separated as unverified AI claims."
                )

        status_val: Literal["completed", "partial_degraded"] = (
            "completed"
            if (telemetry.recall_success and telemetry.reflect_success)
            else "partial_degraded"
        )

        return ComparisonResponse(
            status=status_val,
            generated_at=now_utc,
            groq_model=model_used,
            start_date=norm_start,
            end_date=norm_end,
            competitors=comp_summaries,
            overview_facts=verified_overview_facts,
            overview_facts_verified=overview_verified,
            overview_unverified_claims=overview_unverified,
            overview_fact_supporting_events=overview_refs,
            overview_interpretation=groq_cmp.overview_interpretation.strip(),
            dimensions=final_dimensions,
            historical_developments=_hydrate_obs(
                groq_cmp.historical_developments, "fact"
            ),
            key_similarities=_hydrate_obs(groq_cmp.key_similarities, "ai_interpretation"),
            important_differences=_hydrate_obs(groq_cmp.important_differences, "fact"),
            strategic_implications=_hydrate_obs(
                groq_cmp.strategic_implications, "ai_interpretation"
            ),
            activity_timeline=activity_timeline,
            historical_memories=memories[:12],
            hindsight=telemetry,
            warnings=warnings,
        )
