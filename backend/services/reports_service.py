"""Competitive Intelligence Reports service reusing MySQL `reports` and Hindsight Cloud."""

import json
import logging
from collections import defaultdict
from datetime import datetime, timezone
from typing import Dict, List, Literal, Optional, Sequence, Tuple

from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from ai_engine.groq_client import GroqExtractionError, GroqService, get_shared_groq_rate_limiter
from ai_engine.hindsight_service import HindsightService
from backend.config import get_settings
from backend.models import Competitor, CompetitorEvent, Report
from backend.schemas.stage5e import HindsightTelemetryOut, SupportingEventRef
from backend.schemas.stage5f import (
    REPORT_TYPE_LABELS,
    ReportCompetitorObservationOut,
    ReportDeleteResponse,
    ReportDetailOut,
    ReportListItemOut,
    ReportListResponse,
    ReportTypeKey,
)
from backend.services.comparison_service import INSUFFICIENT_EVIDENCE_MSG, _filter_events_for_dimension
from backend.services.competitor_service import CompetitorNotFoundError
from backend.services.insights_service import INSIGHTS_ALL_SNAPSHOT_TYPES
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


class ReportNotFoundError(LookupError):
    """Raised when a user report ID does not exist or is hidden from report endpoints."""


class ProtectedReportError(PermissionError):
    """Raised when an operation attempts to delete or alter a protected AI Insights snapshot."""


class _GroqCompSection(BaseModel):
    competitor_name: str
    analytical_note: str = Field(..., min_length=1)


class _GroqReportPayload(BaseModel):
    executive_summary: str = Field(..., min_length=1)
    historical_analysis: str = Field(default="")
    key_developments_facts: List[str] = Field(default_factory=list)
    competitor_notes: List[_GroqCompSection] = Field(default_factory=list)
    evidence_backed_trends: List[str] = Field(default_factory=list)
    opportunities_and_risks: List[str] = Field(default_factory=list)
    suggested_actions: List[str] = Field(default_factory=list)
    evidence_limitations: Optional[str] = None
    supporting_event_ids: List[int] = Field(default_factory=list)


_REPORT_JSON_SCHEMA = {
    "type": "object",
    "properties": {
        "executive_summary": {"type": "string"},
        "historical_analysis": {"type": "string"},
        "key_developments_facts": {"type": "array", "items": {"type": "string"}},
        "competitor_notes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "competitor_name": {"type": "string"},
                    "analytical_note": {"type": "string"},
                },
                "required": ["competitor_name", "analytical_note"],
                "additionalProperties": False,
            },
        },
        "evidence_backed_trends": {"type": "array", "items": {"type": "string"}},
        "opportunities_and_risks": {"type": "array", "items": {"type": "string"}},
        "suggested_actions": {"type": "array", "items": {"type": "string"}},
        "evidence_limitations": {"type": ["string", "null"]},
        "supporting_event_ids": {"type": "array", "items": {"type": "integer"}},
    },
    "required": [
        "executive_summary",
        "historical_analysis",
        "key_developments_facts",
        "competitor_notes",
        "evidence_backed_trends",
        "opportunities_and_risks",
        "suggested_actions",
        "evidence_limitations",
        "supporting_event_ids",
    ],
    "additionalProperties": False,
}

_REPORT_SYSTEM_PROMPT = """You are an objective executive competitive-intelligence analyst generating a formal report.
You receive verified MySQL competitor events (with integer `event_id` keys) plus Hindsight Recall & Reflect historical memory context.

Strict truthfulness & brevity rules:
1. NEVER invent product pricing, revenue, market share, unverified launches, or predicted future outcomes presented as facts.
2. Keep every field concise and under budget so JSON finishes cleanly:
   - `executive_summary`: 2 crisp sentences grounded in verified scope.
   - `historical_analysis`: 2 short sentences on longitudinal evolution from Hindsight memory + dated events.
   - `key_developments_facts`: 3 concise factual bullets (<= 16 words each) citing confirmed events/dates.
   - `competitor_notes`: 1 concise sentence (<= 16 words) per selected competitor summarizing observed trajectory.
   - `evidence_backed_trends`: 2 concise recurring patterns (<= 15 words each).
   - `opportunities_and_risks`: 2 concise opportunities/risks (<= 15 words each).
   - `suggested_actions`: 2 practical action bullets (<= 15 words each).
   - `evidence_limitations`: note coverage gaps or category absences concisely (else null).
   - `supporting_event_ids`: up to 6 real `event_id` integers from the input."""


def _filter_rows_for_report_type(
    report_type: ReportTypeKey,
    rows: Sequence[Tuple[CompetitorEvent, Competitor]],
) -> Tuple[List[Tuple[CompetitorEvent, Competitor]], bool]:
    """Filter scoped rows to events strictly matching category-specific report types."""
    category_filters: Dict[str, str] = {
        "product_launches": "product_launches",
        "feature_developments": "feature_development",
        "pricing_changes": "pricing_changes",
    }
    if report_type in category_filters:
        dim_key = category_filters[report_type]
        matched_ids = {
            e.id for e in _filter_events_for_dimension(dim_key, [ev for ev, _ in rows])
        }
        return [(ev, comp) for ev, comp in rows if ev.id in matched_ids], True
    return list(rows), False


def _row_to_list_item(row: Report) -> ReportListItemOut:
    meta = row.metadata_json or {}
    comp_ids = [int(x) for x in meta.get("competitor_ids", []) if isinstance(x, int)]
    if not comp_ids and row.competitor_id is not None:
        comp_ids = [row.competitor_id]

    comp_names = [str(x) for x in meta.get("competitor_names", []) if str(x).strip()]
    start_raw = meta.get("analysis_start_date")
    end_raw = meta.get("analysis_end_date")
    return ReportListItemOut(
        id=row.id,
        title=row.title,
        report_type=row.report_type,
        report_type_label=REPORT_TYPE_LABELS.get(row.report_type, row.report_type.replace("_", " ").title()),
        summary=row.summary,
        competitor_ids=comp_ids,
        competitor_names=comp_names,
        analysis_start_date=ensure_utc(datetime.fromisoformat(start_raw)) if isinstance(start_raw, str) and start_raw else None,
        analysis_end_date=ensure_utc(datetime.fromisoformat(end_raw)) if isinstance(end_raw, str) and end_raw else None,
        based_on_count=int(row.based_on_count or 0),
        total_events_analyzed=int(meta.get("total_events_analyzed", 0)),
        hindsight_bank_id=row.hindsight_bank_id,
        groq_model=meta.get("groq_model"),
        status=str(meta.get("status", "completed")),
        created_at=ensure_utc(row.created_at) or row.created_at,
    )


class ReportsService:
    """Generates, persists, retrieves, and safely deletes competitive intelligence reports."""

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
    def list_reports(
        db: Session,
        *,
        report_type: Optional[str] = None,
        competitor_id: Optional[int] = None,
        search: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> ReportListResponse:
        """Return user-generated saved reports while strictly excluding AI Insights snapshots."""
        stmt = (
            select(Report)
            .where(Report.report_type.notin_(INSIGHTS_ALL_SNAPSHOT_TYPES))
            .order_by(desc(Report.created_at), desc(Report.id))
        )
        if report_type and report_type.strip():
            stmt = stmt.where(Report.report_type == report_type.strip())

        all_rows = list(db.scalars(stmt).all())
        items = [_row_to_list_item(r) for r in all_rows]

        if competitor_id is not None:
            items = [it for it in items if competitor_id in it.competitor_ids]
        if search and search.strip():
            q = search.strip().lower()
            items = [
                it
                for it in items
                if q in it.title.lower()
                or q in it.summary.lower()
                or q in it.report_type_label.lower()
                or any(q in name.lower() for name in it.competitor_names)
            ]

        total = len(items)
        return ReportListResponse(
            reports=items[offset : offset + limit],
            total=total,
        )

    @staticmethod
    def get_report(db: Session, *, report_id: int) -> ReportDetailOut:
        """Load one saved report payload cleanly from MySQL, hiding protected insights snapshots."""
        row = db.get(Report, report_id)
        if row is None or row.report_type in INSIGHTS_ALL_SNAPSHOT_TYPES:
            raise ReportNotFoundError(f"Report id={report_id} not found.")
        try:
            payload = json.loads(row.content)
            detail = ReportDetailOut.model_validate(payload)
            return detail.model_copy(update={"id": row.id})
        except Exception as exc:
            logger.warning("Corrupt report payload id=%s: %s", report_id, exc)
            raise ReportNotFoundError(f"Report id={report_id} payload is unreadable.") from exc

    @staticmethod
    def delete_report(db: Session, *, report_id: int) -> ReportDeleteResponse:
        """Delete a user report while protecting `ai_insights_snapshot` and leaving events intact."""
        row = db.get(Report, report_id)
        if row is None:
            raise ReportNotFoundError(f"Report id={report_id} not found.")
        if row.report_type in INSIGHTS_ALL_SNAPSHOT_TYPES:
            raise ProtectedReportError(
                "Protected AI Insights snapshots cannot be deleted from the Reports endpoint."
            )
        title = row.title
        db.delete(row)
        db.commit()
        return ReportDeleteResponse(deleted=True, report_id=report_id, title=title)

    async def generate_report(
        self,
        db: Session,
        *,
        report_type: ReportTypeKey,
        competitor_ids: Sequence[int] = (),
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        title: Optional[str] = None,
    ) -> ReportDetailOut:
        """Collect DB evidence + Hindsight Recall/Reflect, synthesize with Groq, and persist."""
        norm_start = ensure_utc(start_date)
        norm_end = ensure_utc(end_date)
        if norm_start is not None and norm_end is not None and norm_start > norm_end:
            raise ValueError("start_date must be less than or equal to end_date.")

        if competitor_ids:
            ordered_comps: List[Competitor] = []
            for cid in competitor_ids:
                comp = db.get(Competitor, cid)
                if comp is None:
                    raise CompetitorNotFoundError(f"Competitor id={cid} not found.")
                ordered_comps.append(comp)
        else:
            ordered_comps = list(
                db.scalars(
                    select(Competitor)
                    .where(Competitor.is_active.is_(True))
                    .order_by(Competitor.id.asc())
                ).all()
            )
            if not ordered_comps:
                ordered_comps = list(
                    db.scalars(select(Competitor).order_by(Competitor.id.asc())).all()
                )

        if not ordered_comps:
            raise ValueError("No competitors are configured to generate a report.")

        target_ids = [c.id for c in ordered_comps]
        comp_names = [c.name for c in ordered_comps]
        type_label = REPORT_TYPE_LABELS[report_type]
        resolved_title = (
            title
            or f"{type_label} Report — {', '.join(comp_names) if len(comp_names) <= 3 else f'{len(comp_names)} Competitors'}"
        )[:280]

        scoped_rows = query_scoped_events(
            db,
            competitor_ids=target_ids,
            start_date=norm_start,
            end_date=norm_end,
            limit=80,
        )
        matched_rows, is_strict_category = _filter_rows_for_report_type(
            report_type, scoped_rows
        )

        settings = get_settings()
        use_reflect = report_type in (
            "competitor_overview",
            "historical_activity",
            "competitor_comparison",
            "market_trends",
            "business_opportunities",
            "competitive_risks",
        ) or len(matched_rows) > 0

        recall_query = f"{type_label} intelligence developments, facts, and announcements for {', '.join(comp_names)}."
        reflect_query = f"Synthesize longitudinal {type_label.lower()} patterns, strategy, and historical trajectory across {', '.join(comp_names)}."

        memories, telemetry, _ = await gather_hindsight_evidence(
            self.hindsight_service,
            recall_query=recall_query,
            reflect_query=reflect_query,
            bank_id=settings.hindsight_bank_id,
            competitors_for_tags=comp_names,
            start_date=norm_start,
            end_date=norm_end,
            recall_max_tokens=2048,
            budget="low",
            run_reflect=use_reflect,
        )

        warnings: List[str] = []
        if telemetry.recall_used and not telemetry.recall_success and telemetry.recall_error:
            warnings.append(f"Hindsight Recall unavailable: {telemetry.recall_error}")
        if telemetry.reflect_used and not telemetry.reflect_success and telemetry.reflect_error:
            warnings.append(f"Hindsight Reflect unavailable: {telemetry.reflect_error}")

        now_utc = datetime.now(timezone.utc)
        rows_by_comp: Dict[int, List[CompetitorEvent]] = defaultdict(list)
        events_by_id: Dict[int, Tuple[CompetitorEvent, Competitor]] = {}
        for ev, comp in matched_rows:
            rows_by_comp[comp.id].append(ev)
            events_by_id[ev.id] = (ev, comp)

        # Deterministic insufficient-evidence path (for example pricing_changes with 0 matching events)
        if not matched_rows:
            gap_reason = (
                f"{INSUFFICIENT_EVIDENCE_MSG}: zero stored '{type_label}' events matched "
                f"{', '.join(comp_names)} within the selected analysis window."
            )
            empty_obs = [
                ReportCompetitorObservationOut(
                    competitor_id=c.id,
                    competitor_name=c.name,
                    event_count=0,
                    verified_developments=[],
                    analytical_note=INSUFFICIENT_EVIDENCE_MSG,
                    supporting_events=[],
                )
                for c in ordered_comps
            ]
            detail = ReportDetailOut(
                id=0,
                title=resolved_title,
                report_type=report_type,
                report_type_label=type_label,
                generated_at=now_utc,
                selected_competitors=comp_names,
                competitor_ids=target_ids,
                analysis_start_date=norm_start,
                analysis_end_date=norm_end,
                status="insufficient_data",
                groq_model=None,
                executive_summary=gap_reason,
                key_developments_facts=[],
                competitor_observations=empty_obs,
                historical_analysis=(
                    telemetry.reflect_summary[:800]
                    if (is_strict_category is False and telemetry.reflect_summary)
                    else f"{INSUFFICIENT_EVIDENCE_MSG} for {type_label.lower()} across the selected scope."
                ),
                evidence_backed_trends=[],
                opportunities_and_risks=[],
                suggested_actions=[
                    "Continue monitoring configured competitor sources or widen the selected date window."
                ],
                evidence_limitations=gap_reason,
                supporting_events=[],
                historical_memories=memories[:8],
                hindsight=telemetry,
                warnings=warnings or [gap_reason],
            )
            return self._persist_report_row(db, detail, now_utc)

        all_comps_for_patterns = load_all_competitors(db)
        content_lengths_map = load_content_lengths(
            db, [ev.content_id for ev, _ in matched_rows]
        )
        pattern_digest = PatternDetectionService.build_pattern_digest_text(
            matched_rows,
            all_competitors=all_comps_for_patterns,
            content_lengths=content_lengths_map,
            scope_start_date=norm_start,
            scope_end_date=norm_end,
            max_chars=1300,
        )

        events_digest = build_events_digest_text(matched_rows, max_events=24, max_chars=6000)
        reflect_block = (
            telemetry.reflect_summary[:1500]
            if telemetry.reflect_summary
            else "Hindsight Reflect unavailable; ground report strictly on MySQL events."
        )
        recall_lines = "\n".join(
            f"- [{m.document_id or 'mem'} | {m.competitor or 'unknown'}] {m.text[:170]}"
            for m in memories[:10]
        ) or "No recalled memory excerpts."

        user_prompt = (
            f"Report Type: {type_label} ({report_type})\n"
            f"Selected Competitors: {', '.join(comp_names)}\n"
            f"Events Matching Scope: {len(matched_rows)}\n\n"
            f"=== DETERMINISTIC HISTORICAL PATTERN SUMMARY (MySQL-derived facts, NOT AI interpretation) ===\n{pattern_digest}\n\n"
            f"=== VERIFIED MYSQL EVENTS (cite ONLY these event_id integers) ===\n{events_digest}\n\n"
            f"=== HINDSIGHT REFLECT SYNTHESIS (based_on={telemetry.reflect_based_on_count}) ===\n{reflect_block}\n\n"
            f"=== HINDSIGHT RECALL MEMORIES ===\n{recall_lines}"
        )

        try:
            groq_rep, model_used = await self.groq_service.generate_structured_json(
                operation_label=f"report_{report_type}",
                system_prompt=_REPORT_SYSTEM_PROMPT,
                user_prompt=user_prompt,
                json_schema=_REPORT_JSON_SCHEMA,
                schema_name="intelligence_report_payload",
                model_cls=_GroqReportPayload,
                max_tokens=950,
            )
        except GroqExtractionError as exc:
            logger.warning("Groq report generation failed (%s): %s", report_type, exc)
            raise_synthesis_error_from_groq(exc)

        note_by_comp_lower = {
            n.competitor_name.strip().lower(): n.analytical_note.strip()
            for n in groq_rep.competitor_notes
            if n.competitor_name.strip() and n.analytical_note.strip()
        }

        comp_observations: List[ReportCompetitorObservationOut] = []
        for comp in ordered_comps:
            c_evs = rows_by_comp.get(comp.id, [])
            devs = [
                f"{ev.title}: {ev.verified_facts_json[0] if ev.verified_facts_json else ev.summary}"
                for ev in c_evs[:4]
            ]
            note = note_by_comp_lower.get(comp.name.lower())
            if not note:
                note = (
                    f"{len(c_evs)} {type_label.lower()} event(s) verified in scope; see source links above."
                    if c_evs
                    else INSUFFICIENT_EVIDENCE_MSG
                )
            comp_observations.append(
                ReportCompetitorObservationOut(
                    competitor_id=comp.id,
                    competitor_name=comp.name,
                    event_count=len(c_evs),
                    verified_developments=devs,
                    analytical_note=note,
                    supporting_events=[
                        event_to_supporting_ref(e, competitor_name=comp.name)
                        for e in c_evs[:5]
                    ],
                )
            )

        cited_refs: List[SupportingEventRef] = hydrate_supporting_events(
            groq_rep.supporting_event_ids,
            events_by_id,
        )
        # Keep observation-level source events strictly separate from verified cited events when
        # Groq omits valid citations so supporting_events never masquerades as claim citations.
        observation_refs: List[SupportingEventRef] = []
        seen_obs_ids: set[int] = set()
        for obs in comp_observations:
            for ev_ref in obs.supporting_events:
                if ev_ref.event_id not in seen_obs_ids:
                    seen_obs_ids.add(ev_ref.event_id)
                    observation_refs.append(ev_ref)

        raw_key_devs = [f.strip() for f in groq_rep.key_developments_facts if f.strip()]
        lim_out = groq_rep.evidence_limitations.strip() if groq_rep.evidence_limitations else None
        if cited_refs:
            verified_key_devs = raw_key_devs
            unverified_claims_out: List[str] = []
            evidence_verified = True
            supporting_refs: List[SupportingEventRef] = list(cited_refs)
        else:
            verified_key_devs = []
            unverified_claims_out = raw_key_devs
            evidence_verified = len(raw_key_devs) == 0
            supporting_refs = []
            if raw_key_devs:
                notice = (
                    "No verifiable MySQL source events were explicitly cited for the listed factual developments; "
                    "statements are retained as unverified claims."
                )
                lim_out = f"{lim_out} {notice}".strip() if lim_out else notice

        degraded = (telemetry.recall_used and not telemetry.recall_success) or (
            telemetry.reflect_used and not telemetry.reflect_success
        )
        resolved_historical = groq_rep.historical_analysis.strip()
        if not resolved_historical:
            resolved_historical = (
                telemetry.reflect_summary[:700]
                if telemetry.reflect_summary
                else f"Reviewed {len(matched_rows)} dated MySQL events across {', '.join(comp_names)}."
            )

        detail = ReportDetailOut(
            id=0,
            title=resolved_title,
            report_type=report_type,
            report_type_label=type_label,
            generated_at=now_utc,
            selected_competitors=comp_names,
            competitor_ids=target_ids,
            analysis_start_date=norm_start,
            analysis_end_date=norm_end,
            status="partial_degraded" if degraded else "completed",
            groq_model=model_used,
            executive_summary=groq_rep.executive_summary.strip(),
            key_developments_facts=verified_key_devs,
            evidence_verified=evidence_verified,
            unverified_claims=unverified_claims_out,
            competitor_observations=comp_observations,
            historical_analysis=resolved_historical,
            evidence_backed_trends=[t.strip() for t in groq_rep.evidence_backed_trends if t.strip()],
            opportunities_and_risks=[o.strip() for o in groq_rep.opportunities_and_risks if o.strip()],
            suggested_actions=[a.strip() for a in groq_rep.suggested_actions if a.strip()],
            evidence_limitations=lim_out,
            supporting_events=supporting_refs,
            observation_supporting_events=observation_refs,
            historical_memories=memories[:12],
            hindsight=telemetry,
            warnings=warnings,
        )
        return self._persist_report_row(db, detail, now_utc)

    @staticmethod
    def _persist_report_row(
        db: Session,
        detail: ReportDetailOut,
        created_at: datetime,
    ) -> ReportDetailOut:
        """Persist ReportDetailOut safely in existing MySQL `reports` table."""
        row = Report(
            competitor_id=detail.competitor_ids[0] if len(detail.competitor_ids) == 1 else None,
            title=detail.title,
            report_type=detail.report_type,
            summary=detail.executive_summary[:2000],
            content="",
            hindsight_bank_id=detail.hindsight.bank_id,
            based_on_count=(
                detail.hindsight.reflect_based_on_count
                or detail.hindsight.recalled_memories_count
                or len(detail.supporting_events)
            ),
            metadata_json={
                "competitor_ids": detail.competitor_ids,
                "competitor_names": detail.selected_competitors,
                "analysis_start_date": (
                    detail.analysis_start_date.isoformat()
                    if detail.analysis_start_date
                    else None
                ),
                "analysis_end_date": (
                    detail.analysis_end_date.isoformat()
                    if detail.analysis_end_date
                    else None
                ),
                "total_events_analyzed": len(detail.supporting_events),
                "groq_model": detail.groq_model,
                "status": detail.status,
            },
            created_at=created_at,
        )
        db.add(row)
        db.flush()
        persisted = detail.model_copy(update={"id": row.id})
        row.content = persisted.model_dump_json()
        db.commit()
        db.refresh(row)
        return persisted
