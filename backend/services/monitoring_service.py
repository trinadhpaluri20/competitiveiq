"""Monitoring orchestration service bridging Stage 2, Stage 3, APScheduler, and MySQL."""

import asyncio
import logging
import time
from datetime import datetime, timezone
from typing import Dict, List, Literal, Optional, Set, Tuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ai_engine.groq_client import GroqService, get_shared_groq_rate_limiter
from ai_engine.hindsight_service import build_event_document_id
from ai_engine.orchestrator import CompetitorIntelligenceOrchestrator
from ai_engine.schemas import ExtractedCompetitorEvent
from backend.config import get_settings
from backend.models import CollectedContent, Competitor, CompetitorEvent, Notification, Source
from backend.schemas.event import (
    MonitoringRunSummary,
    MonitoringStatusOut,
    SchedulerStatusOut,
    SourceMonitoringStatusOut,
)
from backend.security import sanitize_public_error
from backend.services.intelligence_service import ensure_utc
from data_collector.models import CollectedItem, CollectionResult, CompetitorSource
from data_collector.normalizer import DuplicateDetector
from data_collector.pipeline import DataCollectorPipeline

logger = logging.getLogger(__name__)

_HIGH_IMPORTANCE_CATEGORIES = frozenset(
    {
        "product_launch",
        "pricing_change",
        "partnership",
        "business_strategy",
        "research_development",
    }
)


class MonitoringAlreadyRunningError(RuntimeError):
    """Raised when a manual monitoring run is requested while another run is active."""


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def derive_event_importance(event: ExtractedCompetitorEvent) -> str:
    """Derive deterministic importance ('high', 'medium', 'low') from validated extraction."""
    if event.confidence == "high" and event.event_category in _HIGH_IMPORTANCE_CATEGORIES:
        return "high"
    if event.confidence in ("high", "medium"):
        return "medium"
    return "low"


def _build_event_description(event: ExtractedCompetitorEvent) -> str:
    """Compose a rich, factual event description preserving verified facts vs interpretation."""
    parts = [event.summary]
    if event.verified_facts:
        parts.append("Verified facts: " + "; ".join(event.verified_facts[:4]))
    parts.append(f"Business significance (AI interpretation): {event.business_significance}")
    return "\n\n".join(parts)


class MonitoringService:
    """Executes manual and scheduled Stage 2 -> Stage 3 -> MySQL monitoring pipelines."""

    _latest_run_summary: Optional[MonitoringRunSummary] = None
    _last_scheduled_run: Optional[MonitoringRunSummary] = None
    _last_manual_run: Optional[MonitoringRunSummary] = None
    _last_scheduled_error: Optional[str] = None
    _is_running: bool = False
    _active_trigger_type: Optional[Literal["manual", "scheduled"]] = None
    _execution_lock: Optional[asyncio.Lock] = None
    _execution_lock_loop: Optional[asyncio.AbstractEventLoop] = None

    def __init__(
        self,
        orchestrator: Optional[CompetitorIntelligenceOrchestrator] = None,
    ) -> None:
        self.orchestrator = orchestrator

    @classmethod
    def _get_execution_lock(cls) -> asyncio.Lock:
        """Return an asyncio.Lock bound to the currently running event loop."""
        loop = asyncio.get_running_loop()
        if cls._execution_lock is None or cls._execution_lock_loop is not loop:
            cls._execution_lock = asyncio.Lock()
            cls._execution_lock_loop = loop
        return cls._execution_lock

    @classmethod
    def reset_execution_state(cls) -> None:
        """Reset in-process monitoring execution tracking (intended for isolated tests)."""
        cls._latest_run_summary = None
        cls._last_scheduled_run = None
        cls._last_manual_run = None
        cls._last_scheduled_error = None
        cls._is_running = False
        cls._active_trigger_type = None
        cls._execution_lock = None
        cls._execution_lock_loop = None

    @classmethod
    def record_scheduled_exception(cls, error_message: str) -> None:
        """Record an unexpected scheduler wrapper error without crashing future runs."""
        cls._last_scheduled_error = error_message

    def _get_orchestrator(self) -> CompetitorIntelligenceOrchestrator:
        if self.orchestrator is not None:
            return self.orchestrator
        return CompetitorIntelligenceOrchestrator(
            groq_service=GroqService(rate_limiter=get_shared_groq_rate_limiter())
        )

    @staticmethod
    def _to_collector_source(
        src: Source,
        competitor_name: str,
        override_max_items: Optional[int] = None,
    ) -> CompetitorSource:
        return CompetitorSource(
            competitor_name=competitor_name,
            source_name=src.source_name,
            source_type=src.source_type,  # type: ignore[arg-type]
            url=src.url,
            max_items=override_max_items or src.max_items,
            link_selector=src.link_selector,
            article_link_pattern=src.article_link_pattern,
        )

    @staticmethod
    def _content_row_to_collected_item(
        row: CollectedContent,
        competitor_name: str,
        source_name: str,
    ) -> CollectedItem:
        return CollectedItem(
            competitor_name=competitor_name,
            source_name=source_name,
            source_type=row.source_type,  # type: ignore[arg-type]
            source_url=row.source_url,
            canonical_url=row.canonical_url,
            title=row.title,
            content=row.content,
            summary=row.summary,
            published_at=ensure_utc(row.published_at),
            published_at_raw=row.published_at_raw,
            content_hash=row.content_hash,
            collected_at=ensure_utc(row.collected_at) or _utcnow(),
            author=row.author,
            tags=list(row.tags_json or []),
        )

    @staticmethod
    def _event_row_to_extracted_schema(
        event_row: CompetitorEvent,
        content_row: CollectedContent,
        competitor_name: str,
    ) -> ExtractedCompetitorEvent:
        """Reconstruct a validated ExtractedCompetitorEvent from stored MySQL rows."""
        return ExtractedCompetitorEvent(
            competitor_name=competitor_name,
            announcement_title=event_row.title,
            source_url=event_row.source_url,
            canonical_url=event_row.canonical_url,
            published_at=ensure_utc(event_row.published_at),
            published_at_raw=content_row.published_at_raw,
            content_hash=content_row.content_hash,
            summary=event_row.summary,
            event_category=event_row.category,  # type: ignore[arg-type]
            is_relevant=event_row.is_relevant,
            key_features_or_changes=list(event_row.key_features_json or []),
            verified_facts=list(event_row.verified_facts_json or []),
            evidence_quotes=list(event_row.evidence_quotes_json or []),
            prices_or_metrics=list(event_row.prices_or_metrics_json or []),
            business_significance=event_row.business_significance,
            potential_competitive_impact=event_row.potential_competitive_impact,
            confidence=event_row.confidence,  # type: ignore[arg-type]
            evidence_strength_rationale=event_row.evidence_strength_rationale,
            extraction_model=event_row.extraction_model,
            extracted_at=ensure_utc(event_row.extracted_at) or _utcnow(),
        )

    async def _retry_failed_hindsight_events(
        self,
        db: Session,
        orchestrator: CompetitorIntelligenceOrchestrator,
        bank_id: str,
        limit: int,
        exclude_event_ids: Set[int],
        competitor_id: Optional[int] = None,
    ) -> Tuple[int, int, int, int, List[str]]:
        """Retry Hindsight retention for already-extracted events whose previous retain failed."""
        retry_stmt = (
            select(CompetitorEvent, CollectedContent, Competitor.name)
            .join(CollectedContent, CollectedContent.id == CompetitorEvent.content_id)
            .join(Competitor, Competitor.id == CompetitorEvent.competitor_id)
            .where(
                CompetitorEvent.hindsight_status == "failed",
                Competitor.is_active.is_(True),
            )
            .order_by(CompetitorEvent.extracted_at.asc(), CompetitorEvent.id.asc())
            .limit(limit)
        )
        if competitor_id is not None:
            retry_stmt = retry_stmt.where(CompetitorEvent.competitor_id == competitor_id)
        if exclude_event_ids:
            retry_stmt = retry_stmt.where(CompetitorEvent.id.notin_(exclude_event_ids))

        retry_rows = db.execute(retry_stmt).all()
        if not retry_rows:
            return 0, 0, 0, 0, []

        attempts = 0
        succeeded = 0
        duplicates = 0
        failures = 0
        errors: List[str] = []

        bank_status = await orchestrator.hindsight_service.ensure_persistent_bank(bank_id=bank_id)
        if not bank_status.success:
            err_msg = bank_status.error or f"Hindsight bank unavailable ({bank_id})."
            for event_row, _content_row, _comp_name in retry_rows:
                attempts += 1
                failures += 1
                event_row.hindsight_error = err_msg
                event_row.updated_at = _utcnow()
            db.commit()
            return attempts, succeeded, duplicates, failures, [err_msg]

        for event_row, content_row, comp_name in retry_rows:
            attempts += 1
            try:
                ev_schema = self._event_row_to_extracted_schema(event_row, content_row, comp_name)
                outcome = await orchestrator.hindsight_service.retain_competitor_event(
                    ev_schema,
                    bank_id=bank_id,
                    skip_if_exists=True,
                )
            except Exception as exc:
                failures += 1
                err_msg = f"Hindsight retry error for event_id={event_row.id}: {exc}"
                logger.warning(err_msg)
                event_row.hindsight_status = "failed"
                event_row.hindsight_error = str(exc)
                event_row.updated_at = _utcnow()
                errors.append(err_msg)
                continue

            if outcome.status == "retained" and outcome.success:
                succeeded += 1
                event_row.hindsight_status = "retained"
                event_row.hindsight_items_count = outcome.items_count
                event_row.hindsight_error = None
                event_row.hindsight_retained_at = _utcnow()
                event_row.hindsight_document_id = outcome.document_id
            elif outcome.status == "skipped_duplicate":
                duplicates += 1
                event_row.hindsight_status = "skipped_duplicate"
                event_row.hindsight_items_count = 0
                event_row.hindsight_error = None
                event_row.hindsight_document_id = outcome.document_id
            else:
                failures += 1
                err_msg = outcome.error or "Hindsight retry retention failed."
                event_row.hindsight_status = "failed"
                event_row.hindsight_error = err_msg
                errors.append(err_msg)
            event_row.updated_at = _utcnow()

        db.commit()
        return attempts, succeeded, duplicates, failures, errors

    async def run_monitoring(
        self,
        db: Session,
        competitor_id: Optional[int] = None,
        max_items_per_source: Optional[int] = None,
        max_items_to_extract: Optional[int] = None,
        trigger_type: Literal["manual", "scheduled"] = "manual",
    ) -> MonitoringRunSummary:
        """Execute Stage 2 collection, Stage 3 extraction/Hindsight retention, and retries safely."""
        lock = self._get_execution_lock()
        if lock.locked() or MonitoringService._is_running:
            active_kind = MonitoringService._active_trigger_type or "active"
            if trigger_type == "scheduled":
                now_ts = _utcnow()
                logger.info(
                    "Skipped scheduled monitoring tick because a %s monitoring run is already active.",
                    active_kind,
                )
                skipped = MonitoringRunSummary(
                    trigger_type="scheduled",
                    status="skipped_already_running",
                    started_at=now_ts,
                    completed_at=now_ts,
                    processing_duration_seconds=0.0,
                )
                MonitoringService._last_scheduled_run = skipped
                return skipped
            raise MonitoringAlreadyRunningError(
                f"A {active_kind} monitoring run is already in progress. Try again once it completes."
            )

        async with lock:
            started_at = _utcnow()
            t0 = time.monotonic()
            MonitoringService._is_running = True
            MonitoringService._active_trigger_type = trigger_type

            try:
                settings = get_settings()
                from backend.services.settings_service import AppSettingsService

                effective_extract_limit = AppSettingsService.get_effective_max_items_to_extract(
                    explicit_override=max_items_to_extract
                )

                # Step 1: Load active competitor sources from MySQL.
                stmt = (
                    select(Source, Competitor.name)
                    .join(Competitor, Competitor.id == Source.competitor_id)
                    .where(Source.is_active.is_(True), Competitor.is_active.is_(True))
                    .order_by(Source.id.asc())
                )
                if competitor_id is not None:
                    stmt = stmt.where(Source.competitor_id == competitor_id)

                active_rows = db.execute(stmt).all()

                # Also check whether backlog exists before exiting early on no active sources.
                backlog_count = int(
                    db.scalar(
                        select(func.count(CollectedContent.id))
                        .join(Competitor, Competitor.id == CollectedContent.competitor_id)
                        .outerjoin(CompetitorEvent, CompetitorEvent.content_id == CollectedContent.id)
                        .where(
                            CompetitorEvent.id.is_(None),
                            CollectedContent.processing_status.in_(["pending", "failed"]),
                            Competitor.is_active.is_(True),
                        )
                    )
                    or 0
                )
                hs_backlog_count = int(
                    db.scalar(
                        select(func.count(CompetitorEvent.id))
                        .join(Competitor, Competitor.id == CompetitorEvent.competitor_id)
                        .where(
                            CompetitorEvent.hindsight_status == "failed",
                            Competitor.is_active.is_(True),
                        )
                    )
                    or 0
                )

                if not active_rows and backlog_count == 0 and hs_backlog_count == 0:
                    completed_at = _utcnow()
                    summary = MonitoringRunSummary(
                        trigger_type=trigger_type,
                        status="no_active_sources",
                        started_at=started_at,
                        completed_at=completed_at,
                        processing_duration_seconds=round(time.monotonic() - t0, 3),
                    )
                    MonitoringService._latest_run_summary = summary
                    if trigger_type == "scheduled":
                        MonitoringService._last_scheduled_run = summary
                        MonitoringService._last_scheduled_error = None
                    else:
                        MonitoringService._last_manual_run = summary
                    return summary

                collection_errors: List[str] = []
                duplicate_items_skipped = 0
                total_items_collected = 0
                collection_reports_count = 0

                if active_rows:
                    # Seed DuplicateDetector from existing MySQL collected_content so already-stored
                    # items are skipped cleanly without redundant article fetches or DB duplicate errors.
                    existing_hashes = set(db.scalars(select(CollectedContent.content_hash)).all())
                    existing_url_keys = set(db.scalars(select(CollectedContent.url_dedup_key)).all())
                    deduplicator = DuplicateDetector(
                        known_hashes=existing_hashes,
                        known_urls=existing_url_keys,
                        deduplicate_by_url=True,
                    )

                    collector_sources: List[CompetitorSource] = []
                    source_map: Dict[Tuple[str, str], Tuple[Source, str]] = {}
                    for src_row, comp_name in active_rows:
                        c_src = self._to_collector_source(
                            src_row, comp_name, override_max_items=max_items_per_source
                        )
                        collector_sources.append(c_src)
                        source_map[(comp_name, src_row.source_name)] = (src_row, comp_name)

                    # Step 2 & 3: Collect and normalize via Stage 2 DataCollectorPipeline.
                    with DataCollectorPipeline(
                        deduplicator=deduplicator,
                        max_response_bytes=settings.collector_max_response_bytes,
                    ) as pipeline:
                        collection_result: CollectionResult = pipeline.collect_all(
                            sources=collector_sources
                        )

                    collection_reports_count = len(collection_result.reports)
                    collected_at_now = _utcnow()
                    for report in collection_result.reports:
                        src_entry = source_map.get((report.competitor_name, report.source_name))
                        if src_entry is None:
                            continue
                        src_row, _ = src_entry
                        src_row.last_collected_at = collected_at_now
                        src_row.last_items_collected = report.items_collected
                        src_row.updated_at = collected_at_now
                        if report.robots_blocked > 0 and report.items_collected == 0:
                            src_row.last_status = "robots_blocked"
                            safe_err = sanitize_public_error(
                                report.error,
                                fallback="Collection blocked by robots.txt policy.",
                            )
                            src_row.last_error = safe_err
                            if report.error:
                                logger.warning(
                                    "Collection robots-blocked for %s (%s): %s",
                                    report.competitor_name,
                                    report.source_name,
                                    report.error,
                                )
                                collection_errors.append(safe_err)
                        elif report.error:
                            src_row.last_status = "error"
                            safe_err = sanitize_public_error(
                                report.error,
                                fallback="Collection failed for source.",
                            )
                            src_row.last_error = safe_err
                            logger.warning(
                                "Collection error for %s (%s): %s",
                                report.competitor_name,
                                report.source_name,
                                report.error,
                            )
                            collection_errors.append(safe_err)
                        else:
                            src_row.last_status = "ok"
                            src_row.last_error = None

                    duplicate_items_skipped += collection_result.total_duplicates_skipped

                    # Step 4: Save newly collected announcements to collected_content immediately.
                    for item in collection_result.items:
                        url_key = DuplicateDetector.url_dedup_key(item)
                        if item.content_hash in existing_hashes or url_key in existing_url_keys:
                            duplicate_items_skipped += 1
                            continue

                        src_entry = source_map.get((item.competitor_name, item.source_name))
                        if src_entry is None:
                            continue
                        src_row, _comp_name = src_entry

                        content_row = CollectedContent(
                            competitor_id=src_row.competitor_id,
                            source_id=src_row.id,
                            source_type=item.source_type,
                            source_url=item.source_url,
                            canonical_url=item.canonical_url,
                            url_dedup_key=url_key,
                            title=item.title,
                            content=item.content,
                            summary=item.summary,
                            author=item.author,
                            tags_json=list(item.tags),
                            content_hash=item.content_hash,
                            published_at=ensure_utc(item.published_at),
                            published_at_raw=item.published_at_raw,
                            collected_at=ensure_utc(item.collected_at) or collected_at_now,
                            processing_status="pending",
                        )
                        db.add(content_row)
                        existing_hashes.add(item.content_hash)
                        existing_url_keys.add(url_key)
                        total_items_collected += 1

                    db.commit()

                # Step 4b: Query pending/failed announcements in strict FIFO oldest-first order
                # so older failed records are NEVER starved by newer announcements.
                pending_stmt = (
                    select(CollectedContent, Competitor.name, Source.source_name)
                    .join(Competitor, Competitor.id == CollectedContent.competitor_id)
                    .outerjoin(Source, Source.id == CollectedContent.source_id)
                    .outerjoin(CompetitorEvent, CompetitorEvent.content_id == CollectedContent.id)
                    .where(
                        CompetitorEvent.id.is_(None),
                        CollectedContent.processing_status.in_(["pending", "failed"]),
                        Competitor.is_active.is_(True),
                    )
                    .order_by(
                        CollectedContent.collected_at.asc(),
                        CollectedContent.id.asc(),
                    )
                    .limit(effective_extract_limit)
                )
                if competitor_id is not None:
                    pending_stmt = pending_stmt.where(CollectedContent.competitor_id == competitor_id)

                eligible_rows = db.execute(pending_stmt).all()

                eligible_items: List[CollectedItem] = []
                content_by_hash: Dict[str, CollectedContent] = {}
                for content_row, comp_name, src_name in eligible_rows:
                    item_obj = self._content_row_to_collected_item(
                        content_row,
                        competitor_name=comp_name,
                        source_name=src_name or "Direct Source",
                    )
                    eligible_items.append(item_obj)
                    content_by_hash[content_row.content_hash] = content_row

                # Step 5, 6, 7: Delegate to existing Stage 3 CompetitorIntelligenceOrchestrator.
                items_extracted = 0
                events_saved = 0
                irrelevant_skipped = 0
                extraction_failures = 0
                rate_limited_failures = 0
                rate_limit_paused = False
                hindsight_successes = 0
                hindsight_failures = 0
                hindsight_duplicates = 0
                hindsight_retries_attempted = 0
                hindsight_retries_succeeded = 0
                processing_errors: List[str] = []
                newly_created_event_ids: Set[int] = set()

                orchestrator = self._get_orchestrator()
                if eligible_items:
                    orch_res = await orchestrator.process_items(
                        eligible_items,
                        bank_id=settings.hindsight_bank_id,
                        skip_existing_in_memory=True,
                        skip_extraction_if_retained=False,
                    )
                    rate_limit_paused = bool(getattr(orch_res, "rate_limit_paused", False))

                    # Step 8 & 9: Persist extracted events & Hindsight statuses into MySQL.
                    for proc in orch_res.processed_items:
                        content_row = content_by_hash.get(proc.source_item.content_hash)
                        if content_row is None:
                            continue

                        if proc.status in ("extraction_failed", "validation_failed"):
                            extraction_failures += 1
                            if getattr(proc, "rate_limited", False):
                                rate_limited_failures += 1
                            safe_proc_err = sanitize_public_error(
                                proc.error, fallback="AI extraction failed."
                            )
                            content_row.processing_status = "failed"
                            content_row.processing_error = safe_proc_err
                            if proc.error:
                                logger.warning(
                                    "Groq extraction failed for content_id=%s (%s): %s",
                                    content_row.id,
                                    content_row.source_url,
                                    proc.error,
                                )
                                processing_errors.append(safe_proc_err)
                            continue

                        event = proc.extracted_event
                        if event is None:
                            continue

                        items_extracted += 1

                        if not event.is_relevant or proc.status == "skipped_irrelevant":
                            irrelevant_skipped += 1
                            content_row.processing_status = "irrelevant"
                            content_row.processing_error = None
                            continue

                        # Guard against duplicate event creation for the same content_id
                        existing_event = db.scalar(
                            select(CompetitorEvent).where(
                                CompetitorEvent.content_id == content_row.id
                            )
                        )
                        if existing_event is not None:
                            content_row.processing_status = "processed"
                            continue

                        doc_id = (
                            proc.retain_outcome.document_id
                            if proc.retain_outcome is not None
                            else build_event_document_id(event.content_hash)
                        )
                        bank_id = (
                            proc.retain_outcome.bank_id
                            if proc.retain_outcome is not None
                            else orch_res.bank_status.bank_id
                        )

                        if (
                            proc.status == "retained"
                            and proc.retain_outcome
                            and proc.retain_outcome.success
                        ):
                            hs_status = "retained"
                            hs_count = proc.retain_outcome.items_count
                            hs_err = None
                            hs_retained_at = _utcnow()
                            hindsight_successes += 1
                        elif proc.status == "skipped_duplicate":
                            hs_status = "skipped_duplicate"
                            hs_count = 0
                            hs_err = None
                            hs_retained_at = None
                            hindsight_duplicates += 1
                        else:
                            hs_status = "failed"
                            hs_count = 0
                            raw_hs_err = (
                                (proc.retain_outcome.error if proc.retain_outcome else None)
                                or proc.error
                                or orch_res.bank_status.error
                                or "Hindsight retention failed."
                            )
                            hs_err = sanitize_public_error(
                                raw_hs_err,
                                fallback="Hindsight retention failed.",
                            )
                            hs_retained_at = None
                            hindsight_failures += 1
                            logger.warning(
                                "Hindsight retention failed for content_id=%s (%s): %s",
                                content_row.id,
                                content_row.source_url,
                                raw_hs_err,
                            )
                            processing_errors.append(hs_err)

                        importance = derive_event_importance(event)
                        now_ts = _utcnow()
                        event_row = CompetitorEvent(
                            competitor_id=content_row.competitor_id,
                            content_id=content_row.id,
                            title=event.announcement_title,
                            summary=event.summary,
                            description=_build_event_description(event),
                            category=event.event_category,
                            importance=importance,
                            confidence=event.confidence,
                            is_relevant=event.is_relevant,
                            key_features_json=list(event.key_features_or_changes),
                            verified_facts_json=list(event.verified_facts),
                            evidence_quotes_json=list(event.evidence_quotes),
                            prices_or_metrics_json=list(event.prices_or_metrics),
                            business_significance=event.business_significance,
                            potential_competitive_impact=event.potential_competitive_impact,
                            evidence_strength_rationale=event.evidence_strength_rationale,
                            source_url=event.source_url,
                            canonical_url=event.canonical_url,
                            published_at=ensure_utc(event.published_at),
                            collected_at=ensure_utc(content_row.collected_at) or now_ts,
                            extraction_model=event.extraction_model,
                            extracted_at=ensure_utc(event.extracted_at) or now_ts,
                            hindsight_bank_id=bank_id,
                            hindsight_document_id=doc_id,
                            hindsight_status=hs_status,
                            hindsight_items_count=hs_count,
                            hindsight_error=hs_err,
                            hindsight_retained_at=hs_retained_at,
                            is_new=True,
                            created_at=now_ts,
                            updated_at=now_ts,
                        )
                        db.add(event_row)
                        db.flush()
                        newly_created_event_ids.add(event_row.id)

                        content_row.processing_status = "processed"
                        content_row.processing_error = None
                        events_saved += 1

                        if importance == "high":
                            db.add(
                                Notification(
                                    competitor_id=content_row.competitor_id,
                                    event_id=event_row.id,
                                    title=f"High-Impact {event.competitor_name} Update: {event.announcement_title[:180]}",
                                    message=event.summary,
                                    severity="high",
                                    is_read=False,
                                    created_at=now_ts,
                                )
                            )

                    db.commit()

                # Step 7b: Retry any previously Hindsight-failed events from earlier runs.
                (
                    hs_retry_att,
                    hs_retry_ok,
                    hs_retry_dup,
                    hs_retry_fail,
                    hs_retry_errs,
                ) = await self._retry_failed_hindsight_events(
                    db=db,
                    orchestrator=orchestrator,
                    bank_id=settings.hindsight_bank_id,
                    limit=effective_extract_limit,
                    exclude_event_ids=newly_created_event_ids,
                    competitor_id=competitor_id,
                )
                hindsight_retries_attempted += hs_retry_att
                hindsight_retries_succeeded += hs_retry_ok + hs_retry_dup
                hindsight_successes += hs_retry_ok
                hindsight_duplicates += hs_retry_dup
                hindsight_failures += hs_retry_fail
                processing_errors.extend(hs_retry_errs)

                completed_at = _utcnow()
                has_errors = bool(
                    collection_errors
                    or processing_errors
                    or extraction_failures > 0
                    or hindsight_failures > 0
                )
                summary = MonitoringRunSummary(
                    trigger_type=trigger_type,
                    status="completed_with_errors" if has_errors else "completed",
                    started_at=started_at,
                    completed_at=completed_at,
                    processing_duration_seconds=round(time.monotonic() - t0, 3),
                    sources_checked=collection_reports_count,
                    items_collected=total_items_collected,
                    duplicate_items_skipped=duplicate_items_skipped,
                    items_successfully_extracted=items_extracted,
                    events_saved=events_saved,
                    irrelevant_items_skipped=irrelevant_skipped,
                    extraction_failures=extraction_failures,
                    rate_limited_failures=rate_limited_failures,
                    rate_limit_paused=rate_limit_paused,
                    hindsight_retention_successes=hindsight_successes,
                    hindsight_retention_failures=hindsight_failures,
                    hindsight_duplicates_skipped=hindsight_duplicates,
                    hindsight_retries_attempted=hindsight_retries_attempted,
                    hindsight_retries_succeeded=hindsight_retries_succeeded,
                    collection_errors=collection_errors,
                    processing_errors=processing_errors,
                )
                MonitoringService._latest_run_summary = summary
                if trigger_type == "scheduled":
                    MonitoringService._last_scheduled_run = summary
                    MonitoringService._last_scheduled_error = None
                else:
                    MonitoringService._last_manual_run = summary
                return summary
            except Exception as exc:
                db.rollback()
                if trigger_type == "scheduled":
                    MonitoringService._last_scheduled_error = str(exc)
                logger.exception("Monitoring run (%s) failed unexpectedly.", trigger_type)
                raise
            finally:
                MonitoringService._is_running = False
                MonitoringService._active_trigger_type = None

    @staticmethod
    def get_monitoring_status(
        db: Session,
        scheduler_status: Optional[SchedulerStatusOut] = None,
    ) -> MonitoringStatusOut:
        """Return durable monitoring status from MySQL tables plus live scheduler and run state."""
        source_rows = db.execute(
            select(Source, Competitor.name)
            .join(Competitor, Competitor.id == Source.competitor_id)
            .order_by(Competitor.name.asc(), Source.id.asc())
        ).all()

        sources_out: List[SourceMonitoringStatusOut] = []
        active_sources = 0
        sources_ok = 0
        sources_error = 0
        sources_never_run = 0
        latest_ts: Optional[datetime] = None

        for src, comp_name in source_rows:
            if src.is_active:
                active_sources += 1
            st = src.last_status or ("never_run" if src.last_collected_at is None else "ok")
            if st == "never_run":
                sources_never_run += 1
            elif st in ("error", "robots_blocked"):
                sources_error += 1
            else:
                sources_ok += 1

            src_ts = ensure_utc(src.last_collected_at)
            if src_ts is not None and (latest_ts is None or src_ts > latest_ts):
                latest_ts = src_ts

            sources_out.append(
                SourceMonitoringStatusOut(
                    source_id=src.id,
                    competitor_id=src.competitor_id,
                    competitor_name=comp_name,
                    source_name=src.source_name,
                    source_type=src.source_type,
                    url=src.url,
                    is_active=src.is_active,
                    last_collected_at=src_ts,
                    last_status=st,
                    last_items_collected=src.last_items_collected,
                    last_error=src.last_error,
                )
            )

        total_collected = int(db.scalar(select(func.count(CollectedContent.id))) or 0)
        pending_announcements = int(
            db.scalar(
                select(func.count(CollectedContent.id)).where(
                    CollectedContent.processing_status == "pending"
                )
            )
            or 0
        )
        failed_extractions = int(
            db.scalar(
                select(func.count(CollectedContent.id)).where(
                    CollectedContent.processing_status == "failed"
                )
            )
            or 0
        )
        total_events = int(db.scalar(select(func.count(CompetitorEvent.id))) or 0)
        hindsight_retained = int(
            db.scalar(
                select(func.count(CompetitorEvent.id)).where(
                    CompetitorEvent.hindsight_status.in_(["retained", "skipped_duplicate"])
                )
            )
            or 0
        )
        hindsight_failed = int(
            db.scalar(
                select(func.count(CompetitorEvent.id)).where(
                    CompetitorEvent.hindsight_status == "failed"
                )
            )
            or 0
        )

        if MonitoringService._is_running:
            overall = "running"
        elif latest_ts is None and MonitoringService._latest_run_summary is None:
            overall = "never_run"
        elif sources_error > 0 or hindsight_failed > 0 or failed_extractions > 0:
            overall = "completed_with_errors"
        else:
            overall = "ok"

        latest_run = MonitoringService._latest_run_summary
        last_sched = MonitoringService._last_scheduled_run
        last_manual = MonitoringService._last_manual_run

        resolved_scheduler = scheduler_status
        if resolved_scheduler is not None:
            resolved_scheduler = resolved_scheduler.model_copy(
                update={
                    "last_scheduled_run_at": (
                        last_sched.completed_at if last_sched else None
                    ),
                    "last_scheduled_status": last_sched.status if last_sched else None,
                    "last_scheduled_error": MonitoringService._last_scheduled_error,
                    "last_manual_run_at": (
                        last_manual.completed_at if last_manual else None
                    ),
                    "last_manual_status": last_manual.status if last_manual else None,
                }
            )

        last_execution_result: Optional[str] = None
        if latest_run is not None:
            last_execution_result = latest_run.status
        elif latest_ts is not None:
            last_execution_result = overall

        return MonitoringStatusOut(
            status=overall,  # type: ignore[arg-type]
            last_run_at=latest_run.completed_at if latest_run else latest_ts,
            current_execution_status="running" if MonitoringService._is_running else "idle",
            active_trigger_type=MonitoringService._active_trigger_type,
            last_trigger_type=latest_run.trigger_type if latest_run else None,
            last_execution_result=last_execution_result,
            sources_checked=latest_run.sources_checked if latest_run else 0,
            last_new_announcements_collected=latest_run.items_collected if latest_run else 0,
            last_announcements_extracted=(
                latest_run.items_successfully_extracted if latest_run else 0
            ),
            pending_announcements_count=pending_announcements,
            failed_extractions_count=failed_extractions,
            last_hindsight_retention_successes=(
                latest_run.hindsight_retention_successes if latest_run else 0
            ),
            last_hindsight_retention_failures=(
                latest_run.hindsight_retention_failures if latest_run else 0
            ),
            total_sources=len(source_rows),
            active_sources=active_sources,
            sources_ok=sources_ok,
            sources_error=sources_error,
            sources_never_run=sources_never_run,
            total_collected_content=total_collected,
            total_events=total_events,
            hindsight_retained_events=hindsight_retained,
            hindsight_failed_events=hindsight_failed,
            scheduler=resolved_scheduler,
            latest_run_summary=latest_run,
            last_scheduled_run=last_sched,
            last_manual_run=last_manual,
            sources=sources_out,
            persistence_note=(
                "Per-source timestamps, errors, collected content counts, pending/failed extraction "
                "queues, and Hindsight retention statuses are persisted across restarts in MySQL "
                "(`sources`, `collected_content`, `competitor_events`). Live scheduler timing and "
                "scheduled vs. manual run summaries track in-process execution in single-worker mode."
            ),
        )
