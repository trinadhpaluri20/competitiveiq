"""AI Insights service combining MySQL events, Hindsight Recall/Reflect, and Groq."""

import json
import logging
from datetime import datetime, timezone
from typing import Dict, List, Literal, Optional, Tuple

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from ai_engine.groq_client import GroqExtractionError, GroqService, get_shared_groq_rate_limiter
from ai_engine.hindsight_service import HindsightService
from backend.config import get_settings
from backend.models import Competitor, CompetitorEvent, Report
from backend.schemas.stage5e import (
    INSIGHT_CATEGORIES,
    InsightCategory,
    InsightItemOut,
    InsightsAnalysisResponse,
    HindsightTelemetryOut,
    HistoricalMemoryRef,
    SupportingEventRef,
)
from backend.services.competitor_service import CompetitorNotFoundError
from backend.services.intelligence_service import ensure_utc
from backend.services.stage5e_helpers import (
    build_events_digest_text,
    gather_hindsight_evidence,
    hydrate_supporting_events,
    query_scoped_events,
)

logger = logging.getLogger(__name__)

INSIGHTS_REPORT_TYPE = "ai_insights_snapshot"


class IntelligenceSynthesisError(RuntimeError):
    """Raised when Groq synthesis fails and cannot produce a grounded response."""


def _normalize_insight_category(raw: str) -> InsightCategory:
    cleaned = " ".join((raw or "").strip().lower().replace("-", " ").split()).replace(" ", "_")
    aliases: Dict[str, InsightCategory] = {
        "market_trend": "market_trends",
        "market_trends": "market_trends",
        "competitor_strategy": "competitor_strategy",
        "strategy": "competitor_strategy",
        "product_development": "product_development_trends",
        "product_development_trends": "product_development_trends",
        "product_trends": "product_development_trends",
        "business_opportunity": "business_opportunities",
        "business_opportunities": "business_opportunities",
        "opportunities": "business_opportunities",
        "competitive_risk": "competitive_risks",
        "competitive_risks": "competitive_risks",
        "risks": "competitive_risks",
        "emerging_pattern": "emerging_patterns",
        "emerging_patterns": "emerging_patterns",
    }
    if cleaned in aliases:
        return aliases[cleaned]
    if cleaned in INSIGHT_CATEGORIES:
        return cleaned  # type: ignore[return-value]
    return "emerging_patterns"


class _GroqInsightItem(BaseModel):
    title: str = Field(..., min_length=1)
    category: str
    short_explanation: str = Field(..., min_length=1)
    related_competitors: List[str] = Field(default_factory=list)
    supporting_event_ids: List[int] = Field(default_factory=list)
    confidence: Literal["high", "medium", "low"] = "medium"
    facts: List[str] = Field(default_factory=list)
    ai_interpretation: str = Field(..., min_length=1)
    why_it_matters: str = Field(..., min_length=1)
    potential_business_implication: str = Field(..., min_length=1)
    suggested_action: str = Field(..., min_length=1)

    @field_validator("confidence", mode="before")
    @classmethod
    def _norm_conf(cls, value: str) -> str:
        cand = str(value or "medium").strip().lower()
        return cand if cand in ("high", "medium", "low") else "medium"


class _GroqInsightsPayload(BaseModel):
    executive_summary: str = Field(..., min_length=1)
    insights: List[_GroqInsightItem] = Field(default_factory=list, min_length=1)


_GROQ_INSIGHTS_JSON_SCHEMA = {
    "type": "object",
    "properties": {
        "executive_summary": {"type": "string"},
        "insights": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "category": {"type": "string", "enum": list(INSIGHT_CATEGORIES)},
                    "short_explanation": {"type": "string"},
                    "related_competitors": {"type": "array", "items": {"type": "string"}},
                    "supporting_event_ids": {"type": "array", "items": {"type": "integer"}},
                    "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
                    "facts": {"type": "array", "items": {"type": "string"}},
                    "ai_interpretation": {"type": "string"},
                    "why_it_matters": {"type": "string"},
                    "potential_business_implication": {"type": "string"},
                    "suggested_action": {"type": "string"},
                },
                "required": [
                    "title",
                    "category",
                    "short_explanation",
                    "related_competitors",
                    "supporting_event_ids",
                    "confidence",
                    "facts",
                    "ai_interpretation",
                    "why_it_matters",
                    "potential_business_implication",
                    "suggested_action",
                ],
                "additionalProperties": False,
            },
        },
    },
    "required": ["executive_summary", "insights"],
    "additionalProperties": False,
}

_INSIGHTS_SYSTEM_PROMPT = """You are a principal competitive intelligence strategist synthesizing structured insights for startup founders.
You are given verified competitor events from MySQL (with real `event_id` integers) plus longitudinal patterns recalled/reflected from Hindsight Cloud memory.

Strict accuracy & formatting rules:
1. NEVER invent events, pricing, revenues, market shares, benchmarks, or event_ids. Only cite `event_id` integers explicitly provided in the input.
2. Produce 4 to 6 concise, distinct insights covering relevant categories from:
   `market_trends`, `competitor_strategy`, `product_development_trends`, `business_opportunities`, `competitive_risks`, `emerging_patterns`.
3. Strictly separate `facts` (1-2 concise bullets directly stated in the provided events) from `ai_interpretation`, `why_it_matters`, and `potential_business_implication` (strategic interpretation/hypotheses grounded in the evidence).
4. Keep every text field crisp (1-2 sentences) so the full JSON completes cleanly inside token limits.
5. Frame `suggested_action` as a concrete founder/strategy recommendation."""


class InsightsService:
    """Synthesizes, persists, and filters evidence-grounded AI strategic insights."""

    def __init__(
        self,
        groq_service: Optional[GroqService] = None,
        hindsight_service: Optional[HindsightService] = None,
    ) -> None:
        self.groq_service = groq_service or GroqService(
            rate_limiter=get_shared_groq_rate_limiter()
        )
        self.hindsight_service = hindsight_service or HindsightService()

    @staticmethod
    def _build_empty_response(
        *,
        has_analysis: bool,
        status_val: Literal["insufficient_data", "partial_degraded"] = "insufficient_data",
        available_events_in_db: int = 0,
        bank_id: str,
        warnings: Optional[List[str]] = None,
        scope_competitor_id: Optional[int] = None,
        scope_start_date: Optional[datetime] = None,
        scope_end_date: Optional[datetime] = None,
        hindsight: Optional[HindsightTelemetryOut] = None,
    ) -> InsightsAnalysisResponse:
        return InsightsAnalysisResponse(
            has_analysis=has_analysis,
            status=status_val,
            generated_at=None,
            executive_summary=None,
            groq_model=None,
            scope_competitor_id=scope_competitor_id,
            scope_start_date=scope_start_date,
            scope_end_date=scope_end_date,
            total_events_analyzed=0,
            available_events_in_db=available_events_in_db,
            hindsight=hindsight or HindsightTelemetryOut(bank_id=bank_id),
            insights=[],
            total=0,
            warnings=warnings or [],
        )

    @staticmethod
    def _persist_snapshot(db: Session, snapshot: InsightsAnalysisResponse) -> None:
        """Persist generated insights JSON in existing `reports` table without altering schema."""
        payload_json = snapshot.model_dump_json()
        now = snapshot.generated_at or datetime.now(timezone.utc)
        row = Report(
            competitor_id=snapshot.scope_competitor_id,
            title=f"AI Insights Synthesis ({snapshot.total} insights)",
            report_type=INSIGHTS_REPORT_TYPE,
            summary=(snapshot.executive_summary or "Evidence-grounded AI strategic insights.")[:1000],
            content=payload_json,
            hindsight_bank_id=snapshot.hindsight.bank_id,
            based_on_count=snapshot.hindsight.reflect_based_on_count or snapshot.total_events_analyzed,
            metadata_json={
                "total_insights": snapshot.total,
                "total_events_analyzed": snapshot.total_events_analyzed,
                "status": snapshot.status,
            },
            created_at=now,
        )
        db.add(row)
        db.commit()

    @staticmethod
    def _load_latest_snapshot(db: Session) -> Optional[InsightsAnalysisResponse]:
        row = db.scalar(
            select(Report)
            .where(Report.report_type == INSIGHTS_REPORT_TYPE)
            .order_by(desc(Report.created_at), desc(Report.id))
            .limit(1)
        )
        if row is None or not row.content:
            return None
        try:
            data = json.loads(row.content)
            return InsightsAnalysisResponse.model_validate(data)
        except Exception as exc:
            logger.warning("Failed to parse persisted insights snapshot id=%s: %s", row.id, exc)
            return None

    @staticmethod
    def get_insights(
        db: Session,
        *,
        competitor_id: Optional[int] = None,
        category: Optional[str] = None,
        confidence: Optional[str] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        search: Optional[str] = None,
    ) -> InsightsAnalysisResponse:
        """Return persisted insights filtered server-side without triggering new AI calls."""
        norm_start = ensure_utc(start_date)
        norm_end = ensure_utc(end_date)
        if norm_start is not None and norm_end is not None and norm_start > norm_end:
            raise ValueError("start_date must be less than or equal to end_date.")

        norm_conf: Optional[str] = None
        if confidence and confidence.strip():
            cand = confidence.strip().lower()
            if cand not in ("high", "medium", "low"):
                raise ValueError(f"Unsupported confidence/evidence filter: {confidence!r}")
            norm_conf = cand

        norm_cat: Optional[str] = None
        if category and category.strip():
            cand_cat = _normalize_insight_category(category)
            if cand_cat not in INSIGHT_CATEGORIES:
                raise ValueError(f"Unsupported insight category: {category!r}")
            norm_cat = cand_cat

        available_events = int(db.scalar(select(func.count(CompetitorEvent.id))) or 0)
        settings = get_settings()
        snapshot = InsightsService._load_latest_snapshot(db)
        if snapshot is None:
            return InsightsService._build_empty_response(
                has_analysis=False,
                available_events_in_db=available_events,
                bank_id=settings.hindsight_bank_id,
                warnings=[
                    "No AI Insights analysis has been generated yet. Click 'Analyze Intelligence' to synthesize insights from MySQL events and Hindsight memory."
                ]
                if available_events > 0
                else ["No extracted events exist in MySQL yet. Run monitoring before analyzing insights."],
            )

        filtered: List[InsightItemOut] = []
        query = (search or "").strip().lower()

        for ins in snapshot.insights:
            if competitor_id is not None and competitor_id not in ins.related_competitor_ids:
                if not any(ev.competitor_id == competitor_id for ev in ins.supporting_events):
                    continue
            if norm_cat is not None and ins.category != norm_cat:
                continue
            if norm_conf is not None and ins.confidence != norm_conf:
                continue
            if norm_start is not None or norm_end is not None:
                ev_dates = [
                    ensure_utc(ev.published_at or ev.collected_at)
                    for ev in ins.supporting_events
                    if (ev.published_at or ev.collected_at) is not None
                ]
                if ev_dates:
                    matches_window = any(
                        (norm_start is None or dt >= norm_start)
                        and (norm_end is None or dt <= norm_end)
                        for dt in ev_dates
                        if dt is not None
                    )
                    if not matches_window:
                        continue
            if query:
                haystack = " ".join(
                    [
                        ins.title,
                        ins.short_explanation,
                        ins.ai_interpretation,
                        ins.why_it_matters,
                        ins.potential_business_implication,
                        ins.suggested_action,
                        *ins.facts,
                        *ins.related_competitors,
                        *(ev.title for ev in ins.supporting_events),
                    ]
                ).lower()
                if query not in haystack:
                    continue
            filtered.append(ins)

        return snapshot.model_copy(
            update={
                "available_events_in_db": available_events,
                "insights": filtered,
                "total": len(filtered),
            }
        )

    async def analyze_insights(
        self,
        db: Session,
        *,
        competitor_id: Optional[int] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        focus_query: Optional[str] = None,
    ) -> InsightsAnalysisResponse:
        """Execute MySQL query -> Hindsight Recall & Reflect -> Groq synthesis -> persist."""
        norm_start = ensure_utc(start_date)
        norm_end = ensure_utc(end_date)
        if norm_start is not None and norm_end is not None and norm_start > norm_end:
            raise ValueError("start_date must be less than or equal to end_date.")

        settings = get_settings()
        target_comp_name: Optional[str] = None
        if competitor_id is not None:
            comp = db.get(Competitor, competitor_id)
            if comp is None:
                raise CompetitorNotFoundError(f"Competitor id={competitor_id} not found.")
            target_comp_name = comp.name

        available_events = int(db.scalar(select(func.count(CompetitorEvent.id))) or 0)
        scoped_ids = [competitor_id] if competitor_id is not None else None
        event_rows = query_scoped_events(
            db,
            competitor_ids=scoped_ids,
            start_date=norm_start,
            end_date=norm_end,
            limit=40,
        )

        if not event_rows:
            return self._build_empty_response(
                has_analysis=True,
                status_val="insufficient_data",
                available_events_in_db=available_events,
                bank_id=settings.hindsight_bank_id,
                scope_competitor_id=competitor_id,
                scope_start_date=norm_start,
                scope_end_date=norm_end,
                warnings=[
                    "Insufficient evidence: zero extracted events exist for the selected competitor and date range."
                ],
            )

        events_by_id: Dict[int, Tuple[CompetitorEvent, Competitor]] = {
            ev.id: (ev, comp) for ev, comp in event_rows
        }
        competitors_present = sorted({comp.name for _ev, comp in event_rows})
        comp_scope_text = target_comp_name or ", ".join(competitors_present)
        focus_suffix = f" Focus specifically on: {focus_query.strip()}." if focus_query and focus_query.strip() else ""

        recall_query = (
            f"Product launches, research breakthroughs, partnerships, business strategy, and risks "
            f"involving {comp_scope_text}.{focus_suffix}"
        )
        reflect_query = (
            f"Based strictly on retained events, identify emerging cross-competitor strategic patterns, "
            f"product trends, competitive risks, business opportunities, and evolution over time for "
            f"{comp_scope_text}.{focus_suffix}"
        )

        memories, telemetry, mems_by_doc_id = await gather_hindsight_evidence(
            self.hindsight_service,
            recall_query=recall_query,
            reflect_query=reflect_query,
            bank_id=settings.hindsight_bank_id,
            competitors_for_tags=competitors_present,
            recall_max_tokens=2048,
            budget="low",
        )

        warnings: List[str] = []
        if not telemetry.recall_success and telemetry.recall_error:
            warnings.append(f"Hindsight Recall unavailable: {telemetry.recall_error}")
        if not telemetry.reflect_success and telemetry.reflect_error:
            warnings.append(f"Hindsight Reflect unavailable: {telemetry.reflect_error}")

        events_digest = build_events_digest_text(event_rows, max_events=24, max_chars=7500)
        reflect_block = (
            telemetry.reflect_summary[:1800]
            if telemetry.reflect_summary
            else "Hindsight Reflect synthesis unavailable for this run; rely strictly on MySQL event evidence."
        )
        recall_lines = "\n".join(
            f"- [{m.document_id or 'mem'} | {m.competitor or 'unknown'} | {m.occurred_start or 'undated'}] {m.text[:220]}"
            for m in memories[:10]
        ) or "No recalled memory excerpts."

        user_prompt = (
            f"Competitors in scope: {', '.join(competitors_present)}\n"
            f"Total MySQL events in scope: {len(event_rows)}\n"
            f"{f'Analyst focus: {focus_query.strip()}' if focus_query and focus_query.strip() else ''}\n\n"
            f"=== VERIFIED MYSQL EVENTS (cite ONLY these event_id integers) ===\n{events_digest}\n\n"
            f"=== HINDSIGHT REFLECT LONGITUDINAL SYNTHESIS (based_on={telemetry.reflect_based_on_count} memories) ===\n{reflect_block}\n\n"
            f"=== HINDSIGHT RECALL MEMORY EXCERPTS ===\n{recall_lines}"
        )

        try:
            groq_payload, model_used = await self.groq_service.generate_structured_json(
                operation_label="insights_analyze",
                system_prompt=_INSIGHTS_SYSTEM_PROMPT,
                user_prompt=user_prompt,
                json_schema=_GROQ_INSIGHTS_JSON_SCHEMA,
                schema_name="competitor_insights_synthesis",
                model_cls=_GroqInsightsPayload,
                max_tokens=950,
            )
        except GroqExtractionError as exc:
            logger.warning("Groq AI insights synthesis failed: %s", exc)
            raise IntelligenceSynthesisError(str(exc)) from exc

        hydrated_insights: List[InsightItemOut] = []
        for idx, raw_ins in enumerate(groq_payload.insights, start=1):
            norm_cat = _normalize_insight_category(raw_ins.category)
            # Only hydrate event IDs that actually exist in the queried DB scope
            supporting_refs: List[SupportingEventRef] = hydrate_supporting_events(
                raw_ins.supporting_event_ids,
                events_by_id,
                fallback_events=event_rows,
                max_fallback=2,
            )

            rel_comp_ids = sorted({ev.competitor_id for ev in supporting_refs})
            rel_comp_names = sorted({ev.competitor_name for ev in supporting_refs})
            if not rel_comp_names and raw_ins.related_competitors:
                valid_names = {c.name.lower(): c.name for _e, c in event_rows}
                rel_comp_names = [
                    valid_names[n.lower()] for n in raw_ins.related_competitors if n.lower() in valid_names
                ]

            linked_memories: List[HistoricalMemoryRef] = []
            seen_mem_ids: set[str] = set()
            for ev_ref in supporting_refs:
                for mem in mems_by_doc_id.get(ev_ref.hindsight_document_id, []):
                    key = mem.memory_id or mem.text[:60]
                    if key not in seen_mem_ids:
                        seen_mem_ids.add(key)
                        linked_memories.append(mem)

            if not linked_memories and memories:
                comp_lower = {c.lower() for c in rel_comp_names}
                for mem in memories:
                    if mem.competitor and mem.competitor.lower() in comp_lower:
                        key = mem.memory_id or mem.text[:60]
                        if key not in seen_mem_ids:
                            seen_mem_ids.add(key)
                            linked_memories.append(mem)
                        if len(linked_memories) >= 3:
                            break

            ev_dates = [
                ensure_utc(ev.published_at or ev.collected_at)
                for ev in supporting_refs
                if (ev.published_at or ev.collected_at) is not None
            ]
            earliest_dt = min(ev_dates) if ev_dates else None
            latest_dt = max(ev_dates) if ev_dates else None

            hydrated_insights.append(
                InsightItemOut(
                    insight_id=f"ins-{idx}-{norm_cat}",
                    title=raw_ins.title.strip(),
                    category=norm_cat,
                    short_explanation=raw_ins.short_explanation.strip(),
                    related_competitors=rel_comp_names,
                    related_competitor_ids=rel_comp_ids,
                    supporting_events=supporting_refs,
                    historical_memories=linked_memories[:5],
                    confidence=raw_ins.confidence,
                    facts=[f.strip() for f in raw_ins.facts if f.strip()],
                    ai_interpretation=raw_ins.ai_interpretation.strip(),
                    why_it_matters=raw_ins.why_it_matters.strip(),
                    potential_business_implication=raw_ins.potential_business_implication.strip(),
                    suggested_action=raw_ins.suggested_action.strip(),
                    earliest_event_date=earliest_dt,
                    latest_event_date=latest_dt,
                )
            )

        status_val: Literal["completed", "partial_degraded"] = (
            "completed" if (telemetry.recall_success and telemetry.reflect_success) else "partial_degraded"
        )
        result = InsightsAnalysisResponse(
            has_analysis=True,
            status=status_val,
            generated_at=datetime.now(timezone.utc),
            executive_summary=groq_payload.executive_summary.strip(),
            groq_model=model_used,
            scope_competitor_id=competitor_id,
            scope_start_date=norm_start,
            scope_end_date=norm_end,
            total_events_analyzed=len(event_rows),
            available_events_in_db=available_events,
            hindsight=telemetry,
            insights=hydrated_insights,
            total=len(hydrated_insights),
            warnings=warnings,
        )

        # Persist scoped snapshot cleanly in reports table (only update unfiltered/general or latest runs)
        self._persist_snapshot(db, result)
        return result
