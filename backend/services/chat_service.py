"""AI Intelligence Chat service combining MySQL events, Hindsight Recall/Reflect, and Groq."""

import logging
import re
from datetime import datetime, timezone
from typing import Dict, List, Literal, Optional, Sequence, Tuple

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_engine.groq_client import GroqExtractionError, GroqService, get_shared_groq_rate_limiter
from ai_engine.hindsight_service import HindsightService
from backend.config import get_settings
from backend.models import Competitor, CompetitorEvent
from backend.schemas.stage5e import HindsightTelemetryOut, SupportingEventRef
from backend.schemas.stage5f import ChatHistoryTurn, ChatResponse
from backend.services.competitor_service import CompetitorNotFoundError
from backend.services.intelligence_service import ensure_utc
from backend.services.pattern_detection_service import (
    PatternDetectionService,
    load_content_lengths,
)
from backend.services.settings_service import AppSettingsService
from backend.services.stage5e_helpers import (
    build_events_digest_text,
    gather_hindsight_evidence,
    hydrate_supporting_events,
    query_scoped_events,
    raise_synthesis_error_from_groq,
)

logger = logging.getLogger(__name__)

_REFLECT_TRIGGER_KEYWORDS = (
    "trend",
    "pattern",
    "strateg",
    "compar",
    "versus",
    "vs",
    "chang",
    "evolv",
    "histor",
    "month",
    "week",
    "quarter",
    "opportun",
    "risk",
    "threat",
    "invest",
    "priorit",
    "differ",
    "similar",
    "overview",
    "summary",
    "trajectory",
    "why",
    "shift",
)

_TOKEN_STOPWORDS = frozenset(
    {
        "what",
        "are",
        "the",
        "from",
        "with",
        "how",
        "has",
        "have",
        "about",
        "which",
        "there",
        "their",
        "since",
        "last",
        "latest",
        "recent",
        "recenty",
        "developments",
        "competitor",
        "competitors",
        "activity",
        "changes",
        "company",
        "companies",
        "should",
    }
)


class _GroqChatPayload(BaseModel):
    answer: str = Field(..., min_length=1)
    source_evidence_facts: List[str] = Field(default_factory=list)
    supporting_event_ids: List[int] = Field(default_factory=list)
    historical_context_summary: str = Field(..., min_length=1)
    ai_interpretation: str = Field(..., min_length=1)
    suggested_actions: List[str] = Field(default_factory=list)
    limitations: Optional[str] = None


_CHAT_JSON_SCHEMA = {
    "type": "object",
    "properties": {
        "answer": {"type": "string"},
        "source_evidence_facts": {"type": "array", "items": {"type": "string"}},
        "supporting_event_ids": {"type": "array", "items": {"type": "integer"}},
        "historical_context_summary": {"type": "string"},
        "ai_interpretation": {"type": "string"},
        "suggested_actions": {"type": "array", "items": {"type": "string"}},
        "limitations": {"type": ["string", "null"]},
    },
    "required": [
        "answer",
        "source_evidence_facts",
        "supporting_event_ids",
        "historical_context_summary",
        "ai_interpretation",
        "suggested_actions",
        "limitations",
    ],
    "additionalProperties": False,
}

_CHAT_SYSTEM_PROMPT = """You are CompetitorIQ's evidence-grounded AI competitive intelligence analyst.
Answer the user's question ONLY using the provided VERIFIED MYSQL EVENTS (with integer `event_id`) and HINDSIGHT MEMORY context.

Strict accuracy rules:
1. NEVER fabricate competitor events, prices, pricing changes, revenue, market share, or unverified product claims.
2. Distinguish clearly between complete, well-formed fields:
   - `answer`: direct, factual-first response in 2-3 complete sentences (no trailing hyphens or colons).
   - `source_evidence_facts`: 2-3 concise factual bullets (<= 16 words each) from verified events with dates/metrics if stated.
   - `historical_context_summary`: 1-2 complete sentences summarizing relevant Hindsight historical memories (or state if unavailable).
   - `ai_interpretation`: 1-2 complete analytical sentences explaining patterns clearly framed as inference, NOT confirmed events.
   - `suggested_actions`: 1-2 concise startup founder/PM next steps grounded in evidence.
   - `limitations`: explain any evidence gaps clearly (e.g., if 0 pricing_change events were collected); else null.
3. In `supporting_event_ids`, cite ONLY `event_id` integers present in VERIFIED MYSQL EVENTS.
4. Keep phrasing concise (~400 output tokens total) so every sentence ends completely."""


def _detect_mentioned_competitors(
    question: str, all_competitors: Sequence[Competitor]
) -> List[Competitor]:
    """Identify competitors mentioned explicitly in the user's question."""
    q_low = (question or "").lower()
    matched: List[Competitor] = []
    for comp in all_competitors:
        name_low = comp.name.lower()
        tokens = [
            tok.strip()
            for tok in re.split(r"[/(),\s]+", name_low)
            if len(tok.strip()) >= 4 and tok.strip() not in ("labs", "corp", "inc")
        ]
        if name_low in q_low or comp.slug.lower() in q_low or any(
            re.search(rf"\b{re.escape(tok)}\b", q_low) for tok in tokens
        ):
            matched.append(comp)
    return matched


def _should_use_reflect(
    question: str,
    scoped_competitor_count: int,
    chat_reflect_enabled: bool,
) -> bool:
    """Decide whether broader Hindsight Reflect synthesis adds value alongside Recall."""
    if not chat_reflect_enabled:
        return False
    if scoped_competitor_count != 1:
        return True
    q_low = (question or "").lower()
    return any(kw in q_low for kw in _REFLECT_TRIGGER_KEYWORDS)


def _rank_events_for_question(
    question: str,
    rows: Sequence[Tuple[CompetitorEvent, Competitor]],
) -> List[Tuple[CompetitorEvent, Competitor]]:
    """Prioritize events matching question terms while keeping recent developments accessible."""
    terms = [
        tok
        for tok in re.findall(r"[a-z0-9]{3,}", (question or "").lower())
        if tok not in _TOKEN_STOPWORDS
    ]
    asking_pricing = any(t in ("price", "pricing", "tier", "subscription", "plan") for t in terms)

    def _score(item: Tuple[CompetitorEvent, Competitor], idx: int) -> Tuple[int, int]:
        ev, comp = item
        haystack = " ".join(
            filter(
                None,
                [
                    comp.name,
                    ev.title,
                    ev.summary,
                    ev.category,
                    " ".join(ev.verified_facts_json or []),
                    " ".join(ev.key_features_json or []),
                ],
            )
        ).lower()
        hits = sum(1 for tok in terms if tok in haystack)
        if asking_pricing and ev.category == "pricing_change":
            hits += 5
        return (hits, -idx)

    indexed = list(enumerate(rows))
    indexed.sort(key=lambda pair: _score(pair[1], pair[0]), reverse=True)
    return [pair[1] for pair in indexed]


class ChatService:
    """Orchestrates MySQL evidence retrieval, Hindsight Recall/Reflect, and Groq answers."""

    def __init__(
        self,
        groq_service: Optional[GroqService] = None,
        hindsight_service: Optional[HindsightService] = None,
    ) -> None:
        self.groq_service = groq_service or GroqService(
            rate_limiter=get_shared_groq_rate_limiter()
        )
        self.hindsight_service = hindsight_service or HindsightService()

    async def ask_question(
        self,
        db: Session,
        *,
        question: str,
        competitor_ids: Optional[Sequence[int]] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        conversation_history: Optional[Sequence[ChatHistoryTurn]] = None,
    ) -> ChatResponse:
        """Process a conversational intelligence question using real DB & Hindsight context."""
        cleaned_q = " ".join((question or "").strip().split())
        if len(cleaned_q) < 2:
            raise ValueError("Question must contain at least 2 characters.")

        norm_start = ensure_utc(start_date)
        norm_end = ensure_utc(end_date)
        if norm_start is not None and norm_end is not None and norm_start > norm_end:
            raise ValueError("start_date must be less than or equal to end_date.")

        all_comps = list(db.scalars(select(Competitor).order_by(Competitor.id.asc())).all())
        comp_by_id = {c.id: c for c in all_comps}

        scoped_ids: Optional[List[int]] = None
        scoped_comps: List[Competitor] = []
        explicit_competitor_scope = False
        if competitor_ids:
            explicit_competitor_scope = True
            for cid in competitor_ids:
                if cid not in comp_by_id:
                    raise CompetitorNotFoundError(f"Competitor id={cid} not found.")
                scoped_comps.append(comp_by_id[cid])
            scoped_ids = [c.id for c in scoped_comps]
        else:
            detected = _detect_mentioned_competitors(cleaned_q, all_comps)
            if detected:
                explicit_competitor_scope = True
                scoped_comps = detected
                scoped_ids = [c.id for c in detected]
            else:
                scoped_comps = all_comps
                scoped_ids = None

        raw_rows = query_scoped_events(
            db,
            competitor_ids=scoped_ids,
            start_date=norm_start,
            end_date=norm_end,
            limit=80,
        )
        ranked_rows = _rank_events_for_question(cleaned_q, raw_rows)
        events_by_id: Dict[int, Tuple[CompetitorEvent, Competitor]] = {
            ev.id: (ev, comp) for ev, comp in raw_rows
        }

        settings = get_settings()
        prefs, _ = AppSettingsService.load_preferences()
        use_reflect = _should_use_reflect(
            cleaned_q, len(scoped_comps), prefs.chat_reflect_enabled
        )

        comp_names = [c.name for c in scoped_comps]
        reflect_query = (
            f"Analyze historical competitor strategy, patterns, and changes relevant to: "
            f"{cleaned_q}"
        )
        memories, telemetry, _ = await gather_hindsight_evidence(
            self.hindsight_service,
            recall_query=cleaned_q,
            reflect_query=reflect_query,
            bank_id=settings.hindsight_bank_id,
            competitors_for_tags=comp_names if explicit_competitor_scope else None,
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
        if not raw_rows and not memories:
            lim_msg = (
                "Insufficient evidence: no stored competitor announcements or Hindsight historical "
                "memories matched your selected competitors and date window."
            )
            return ChatResponse(
                status="insufficient_data",
                generated_at=now_utc,
                question=cleaned_q,
                groq_model=None,
                answer=lim_msg,
                source_evidence_facts=[],
                historical_context_summary=(
                    "No matching historical memories were retrieved from Hindsight Cloud."
                ),
                ai_interpretation="Insufficient evidence to infer patterns without source announcements.",
                suggested_actions=[
                    "Broaden the date window, select additional competitors, or run monitoring to collect new updates."
                ],
                limitations=lim_msg,
                detected_competitors=comp_names,
                supporting_events=[],
                historical_memories=[],
                hindsight=telemetry,
                warnings=warnings,
            )

        content_lengths_map = load_content_lengths(
            db, [ev.content_id for ev, _ in raw_rows]
        )
        pattern_digest = PatternDetectionService.build_pattern_digest_text(
            raw_rows,
            all_competitors=all_comps,
            content_lengths=content_lengths_map,
            scope_start_date=norm_start,
            scope_end_date=norm_end,
            max_chars=1200,
        )
        events_digest = build_events_digest_text(ranked_rows, max_events=22, max_chars=5600)
        cat_counts: Dict[str, int] = {}
        for ev, _comp in raw_rows:
            cat_counts[ev.category] = cat_counts.get(ev.category, 0) + 1
        cat_summary = ", ".join(f"{k}={v}" for k, v in sorted(cat_counts.items())) or "none"

        recall_lines = "\n".join(
            f"- [{m.document_id or 'mem'} | {m.competitor or 'unknown'} | {m.occurred_start or 'undated'}] {m.text[:180]}"
            for m in memories[:10]
        ) or "No recalled memory excerpts."

        reflect_block = (
            telemetry.reflect_summary[:1500]
            if (telemetry.reflect_used and telemetry.reflect_summary)
            else (
                "Hindsight Reflect skipped (narrow factual query or preference disabled)."
                if not telemetry.reflect_used
                else "Hindsight Reflect unavailable; ground answer strictly on MySQL events and Recall."
            )
        )

        history_lines = ""
        if conversation_history:
            trimmed = [
                f"- {t.role.upper()}: {' '.join(t.content.split())[:220]}"
                for t in list(conversation_history)[-4:]
            ]
            history_lines = "\n=== RECENT SESSION CONTEXT ===\n" + "\n".join(trimmed)

        user_prompt = (
            f"Question: {cleaned_q}\n"
            f"Competitors in scope: {', '.join(comp_names) if comp_names else 'All'}\n"
            f"MySQL event category counts in scope ({len(raw_rows)} total): {cat_summary}\n"
            f"{history_lines}\n\n"
            f"=== DETERMINISTIC HISTORICAL PATTERN SUMMARY (MySQL-derived facts, NOT AI interpretation) ===\n"
            f"{pattern_digest}\n\n"
            f"=== VERIFIED MYSQL EVENTS (cite ONLY these event_id integers) ===\n"
            f"{events_digest or 'No MySQL events in scope.'}\n\n"
            f"=== HINDSIGHT REFLECT CONTEXT (used={telemetry.reflect_used}, based_on={telemetry.reflect_based_on_count}) ===\n"
            f"{reflect_block}\n\n"
            f"=== HINDSIGHT RECALL MEMORIES ({len(memories)} available) ===\n"
            f"{recall_lines}"
        )

        try:
            groq_ans, model_used = await self.groq_service.generate_structured_json(
                operation_label="intelligence_chat",
                system_prompt=_CHAT_SYSTEM_PROMPT,
                user_prompt=user_prompt,
                json_schema=_CHAT_JSON_SCHEMA,
                schema_name="intelligence_chat_answer",
                model_cls=_GroqChatPayload,
                max_tokens=950,
            )
        except GroqExtractionError as exc:
            logger.warning("Groq AI chat synthesis failed: %s", exc)
            raise_synthesis_error_from_groq(exc)

        supporting_refs: List[SupportingEventRef] = hydrate_supporting_events(
            groq_ans.supporting_event_ids,
            events_by_id,
        )
        raw_evidence_facts = [
            f.strip() for f in groq_ans.source_evidence_facts if f.strip()
        ]
        limitations_out = groq_ans.limitations.strip() if groq_ans.limitations else None
        if supporting_refs:
            verified_facts_out = raw_evidence_facts
            unverified_claims_out: List[str] = []
            evidence_verified = True
        else:
            verified_facts_out = []
            unverified_claims_out = raw_evidence_facts
            evidence_verified = len(raw_evidence_facts) == 0
            if raw_evidence_facts:
                notice = (
                    "No verifiable MySQL source events were cited for the factual statements above; "
                    "treat them as unverified AI claims."
                )
                limitations_out = f"{limitations_out} {notice}".strip() if limitations_out else notice

        degraded = (telemetry.recall_used and not telemetry.recall_success) or (
            telemetry.reflect_used and not telemetry.reflect_success
        )
        return ChatResponse(
            status="partial_degraded" if degraded else "completed",
            generated_at=now_utc,
            question=cleaned_q,
            groq_model=model_used,
            answer=groq_ans.answer.strip(),
            source_evidence_facts=verified_facts_out,
            evidence_verified=evidence_verified,
            unverified_claims=unverified_claims_out,
            historical_context_summary=groq_ans.historical_context_summary.strip(),
            ai_interpretation=groq_ans.ai_interpretation.strip(),
            suggested_actions=[a.strip() for a in groq_ans.suggested_actions if a.strip()],
            limitations=limitations_out,
            detected_competitors=comp_names,
            supporting_events=supporting_refs,
            historical_memories=memories[:12],
            hindsight=telemetry,
            warnings=warnings,
        )
