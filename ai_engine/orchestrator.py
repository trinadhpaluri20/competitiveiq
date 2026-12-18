"""Stage 3 AI Orchestrator connecting Stage 2 collector, Groq extraction, and Hindsight Cloud."""

import asyncio
from typing import Iterable, List, Optional, Sequence, Set, Tuple

from ai_engine.groq_client import GroqExtractionError, GroqRateLimitError, GroqService
from ai_engine.hindsight_service import (
    HindsightOperationError,
    HindsightService,
    build_event_document_id,
)
from ai_engine.schemas import (
    BankEnsureResult,
    ExtractedCompetitorEvent,
    MemoryRecallOutcome,
    MemoryReflectOutcome,
    MemoryRetainOutcome,
    OrchestrationResult,
    ProcessedIntelligenceItem,
)
from data_collector.models import CollectedItem, CollectionResult, CompetitorSource
from data_collector.normalizer import (
    DuplicateDetector,
    canonicalize_url,
    compute_content_hash,
    normalize_text,
)
from data_collector.pipeline import DataCollectorPipeline


def validate_and_normalize_item(item: CollectedItem) -> CollectedItem:
    """Validate required fields and re-normalize title, content, canonical URL, and SHA-256."""
    competitor_name = normalize_text(item.competitor_name)
    source_name = normalize_text(item.source_name)
    title = normalize_text(item.title)
    content = normalize_text(item.content)

    if not competitor_name or not source_name:
        raise ValueError("competitor_name and source_name must be non-empty.")
    if not title or not content:
        raise ValueError("Announcement title and content must be non-empty.")

    canonical_url = canonicalize_url(item.canonical_url or item.source_url)
    source_url = (item.source_url or canonical_url).strip()
    summary = normalize_text(item.summary) if item.summary else None
    content_hash = compute_content_hash(title, content)

    return item.model_copy(
        update={
            "competitor_name": competitor_name,
            "source_name": source_name,
            "source_url": source_url,
            "canonical_url": canonical_url,
            "title": title,
            "content": content,
            "summary": summary or None,
            "content_hash": content_hash,
        }
    )


class CompetitorIntelligenceOrchestrator:
    """Transforms collected announcements into structured intelligence and Hindsight memories."""

    def __init__(
        self,
        groq_service: Optional[GroqService] = None,
        hindsight_service: Optional[HindsightService] = None,
        deduplicator: Optional[DuplicateDetector] = None,
        bank_id: Optional[str] = None,
    ) -> None:
        self.groq_service = groq_service or GroqService()
        self.hindsight_service = hindsight_service or HindsightService()
        self.deduplicator = deduplicator or DuplicateDetector()
        self.bank_id = bank_id or self.hindsight_service.default_bank_id
        self._known_document_ids: Set[str] = set()

    async def process_items(
        self,
        items: Sequence[CollectedItem],
        bank_id: Optional[str] = None,
        skip_existing_in_memory: bool = True,
        skip_extraction_if_retained: Optional[bool] = None,
    ) -> OrchestrationResult:
        """Validate, extract via Groq, and retain non-duplicate relevant events in Hindsight."""
        target_bank = bank_id or self.bank_id
        should_skip_extract = (
            skip_existing_in_memory
            if skip_extraction_if_retained is None
            else skip_extraction_if_retained
        )

        bank_status: BankEnsureResult = await self.hindsight_service.ensure_persistent_bank(
            bank_id=target_bank
        )
        errors: List[str] = []
        if not bank_status.success and bank_status.error:
            errors.append(f"Hindsight bank error ({target_bank}): {bank_status.error}")

        batch_dedup = DuplicateDetector()
        processed_items: List[ProcessedIntelligenceItem] = []
        extracted_events: List[ExtractedCompetitorEvent] = []
        duplicates_skipped = 0
        irrelevant_skipped = 0
        validation_failures = 0
        extraction_failures = 0
        rate_limited_failures = 0
        rate_limit_paused = False
        retain_failures = 0
        retained_count = 0

        for raw_item in items:
            try:
                norm_item = validate_and_normalize_item(raw_item)
            except Exception as exc:
                validation_failures += 1
                msg = f"Validation failed for {raw_item.source_url!r}: {exc}"
                errors.append(msg)
                processed_items.append(
                    ProcessedIntelligenceItem(
                        source_item=raw_item,
                        status="validation_failed",
                        error=msg,
                    )
                )
                continue

            if (
                self.deduplicator.check_duplicate(norm_item) is not None
                or batch_dedup.check_and_register(norm_item) is not None
            ):
                duplicates_skipped += 1
                processed_items.append(
                    ProcessedIntelligenceItem(
                        source_item=norm_item,
                        status="skipped_duplicate",
                    )
                )
                continue

            doc_id = build_event_document_id(norm_item.content_hash)
            if should_skip_extract and bank_status.success:
                already_retained = doc_id in self._known_document_ids
                if not already_retained:
                    try:
                        already_retained = await self.hindsight_service.has_document(
                            doc_id, bank_id=target_bank
                        )
                    except HindsightOperationError as exc:
                        already_retained = False
                        errors.append(str(exc))

                if already_retained:
                    self._known_document_ids.add(doc_id)
                    duplicates_skipped += 1
                    processed_items.append(
                        ProcessedIntelligenceItem(
                            source_item=norm_item,
                            status="skipped_duplicate",
                            retain_outcome=MemoryRetainOutcome(
                                status="skipped_duplicate",
                                success=True,
                                bank_id=target_bank,
                                document_id=doc_id,
                                items_count=0,
                            ),
                        )
                    )
                    continue

            try:
                event = await self.groq_service.extract_competitor_event(norm_item)
            except GroqRateLimitError as rl_exc:
                extraction_failures += 1
                rate_limited_failures += 1
                rate_limit_paused = True
                msg = f"Groq rate-limit (429) for {norm_item.canonical_url}: {rl_exc}"
                errors.append(msg)
                processed_items.append(
                    ProcessedIntelligenceItem(
                        source_item=norm_item,
                        status="extraction_failed",
                        rate_limited=True,
                        error=msg,
                    )
                )
                break
            except GroqExtractionError as exc:
                extraction_failures += 1
                msg = f"Groq extraction failed for {norm_item.canonical_url}: {exc}"
                errors.append(msg)
                processed_items.append(
                    ProcessedIntelligenceItem(
                        source_item=norm_item,
                        status="extraction_failed",
                        rate_limited=False,
                        error=msg,
                    )
                )
                continue

            self.deduplicator.register(norm_item)
            extracted_events.append(event)

            if not event.is_relevant:
                irrelevant_skipped += 1
                processed_items.append(
                    ProcessedIntelligenceItem(
                        source_item=norm_item,
                        status="skipped_irrelevant",
                        extracted_event=event,
                    )
                )
                continue

            if not bank_status.success:
                retain_failures += 1
                err_msg = f"Skipped retain because Hindsight bank {target_bank!r} is unavailable."
                errors.append(err_msg)
                processed_items.append(
                    ProcessedIntelligenceItem(
                        source_item=norm_item,
                        status="retain_failed",
                        extracted_event=event,
                        retain_outcome=MemoryRetainOutcome(
                            status="failed",
                            success=False,
                            bank_id=target_bank,
                            document_id=doc_id,
                            error=bank_status.error or err_msg,
                        ),
                        error=err_msg,
                    )
                )
                continue

            retain_outcome = await self.hindsight_service.retain_competitor_event(
                event=event,
                bank_id=target_bank,
                skip_if_exists=skip_existing_in_memory,
                known_document_ids=self._known_document_ids,
            )

            if retain_outcome.status == "retained":
                retained_count += 1
                processed_items.append(
                    ProcessedIntelligenceItem(
                        source_item=norm_item,
                        status="retained",
                        extracted_event=event,
                        retain_outcome=retain_outcome,
                    )
                )
            elif retain_outcome.status == "skipped_duplicate":
                duplicates_skipped += 1
                processed_items.append(
                    ProcessedIntelligenceItem(
                        source_item=norm_item,
                        status="skipped_duplicate",
                        extracted_event=event,
                        retain_outcome=retain_outcome,
                    )
                )
            else:
                retain_failures += 1
                err_msg = retain_outcome.error or "Unknown Hindsight retain failure."
                errors.append(err_msg)
                processed_items.append(
                    ProcessedIntelligenceItem(
                        source_item=norm_item,
                        status="retain_failed",
                        extracted_event=event,
                        retain_outcome=retain_outcome,
                        error=err_msg,
                    )
                )

        return OrchestrationResult(
            bank_status=bank_status,
            processed_items=processed_items,
            extracted_events=extracted_events,
            total_received=len(items),
            extracted_count=len(extracted_events),
            retained_count=retained_count,
            duplicates_skipped=duplicates_skipped,
            irrelevant_skipped=irrelevant_skipped,
            validation_failures=validation_failures,
            extraction_failures=extraction_failures,
            rate_limited_failures=rate_limited_failures,
            rate_limit_paused=rate_limit_paused,
            retain_failures=retain_failures,
            errors=errors,
        )

    async def collect_and_process(
        self,
        sources: Optional[Iterable[CompetitorSource]] = None,
        max_items_total: Optional[int] = None,
        bank_id: Optional[str] = None,
        skip_existing_in_memory: bool = True,
    ) -> Tuple[CollectionResult, OrchestrationResult]:
        """Collect public announcements via Stage 2 and run Stage 3 AI orchestration."""
        with DataCollectorPipeline() as pipeline:
            collection_result = pipeline.collect_all(sources=sources)

        target_items = collection_result.items
        if max_items_total is not None:
            target_items = target_items[:max_items_total]

        orchestration_result = await self.process_items(
            items=target_items,
            bank_id=bank_id,
            skip_existing_in_memory=skip_existing_in_memory,
        )
        return collection_result, orchestration_result

    async def recall_intelligence(
        self,
        query: str,
        bank_id: Optional[str] = None,
        tags: Optional[List[str]] = None,
        budget: str = "mid",
    ) -> MemoryRecallOutcome:
        """Query stored historical competitive memories from the persistent bank."""
        return await self.hindsight_service.recall_competitor_intelligence(
            query=query,
            bank_id=bank_id or self.bank_id,
            tags=tags,
            budget=budget,
        )

    async def reflect_strategy(
        self,
        query: str,
        bank_id: Optional[str] = None,
        tags: Optional[List[str]] = None,
        budget: str = "low",
    ) -> MemoryReflectOutcome:
        """Synthesize strategic competitive patterns across retained memories."""
        return await self.hindsight_service.reflect_competitor_strategy(
            query=query,
            bank_id=bank_id or self.bank_id,
            tags=tags,
            budget=budget,
        )


def _select_one_item_per_competitor(items: Sequence[CollectedItem]) -> List[CollectedItem]:
    """Select the first collected announcement from each distinct competitor."""
    selected: List[CollectedItem] = []
    seen_competitors: set[str] = set()
    for item in items:
        if item.competitor_name not in seen_competitors:
            seen_competitors.add(item.competitor_name)
            selected.append(item)
    return selected


async def run_end_to_end_demo() -> int:
    """Demonstrate Stage 2 -> Groq -> Hindsight Retain/Recall/Reflect on real items."""
    print("=== CompetitorIQ Stage 3 End-to-End AI Engine Demonstration ===")

    with DataCollectorPipeline() as pipeline:
        collected = pipeline.collect_all()

    demo_items = _select_one_item_per_competitor(collected.items)
    print(
        f"Collected {collected.total_collected} live announcements across 3 AI competitors; "
        f"processing {len(demo_items)} representative announcement(s) (1 per competitor).\n"
    )

    orchestrator = CompetitorIntelligenceOrchestrator()
    result = await orchestrator.process_items(demo_items, skip_existing_in_memory=True)

    print(
        f"Persistent Bank: {result.bank_status.bank_id} | success={result.bank_status.success} | "
        f"created={result.bank_status.created} | reused={result.bank_status.reused}"
    )
    print(
        f"Orchestration Counts: received={result.total_received}, extracted={result.extracted_count}, "
        f"retained={result.retained_count}, duplicates_skipped={result.duplicates_skipped}, "
        f"irrelevant_skipped={result.irrelevant_skipped}, "
        f"extraction_failures={result.extraction_failures}, retain_failures={result.retain_failures}\n"
    )

    for idx, proc in enumerate(result.processed_items, start=1):
        src = proc.source_item
        print(f"--- Item {idx}: [{src.competitor_name}] {src.title} ---")
        print(f"Source URL: {src.source_url}")
        print(f"Published: {src.published_at.isoformat() if src.published_at else src.published_at_raw}")
        print(f"Pipeline Status: {proc.status}")
        if proc.extracted_event is not None:
            ev = proc.extracted_event
            print(f"Groq Model: {ev.extraction_model}")
            print(f"Category: {ev.event_category} | Confidence: {ev.confidence}")
            print(f"Summary (Factual): {ev.summary}")
            print(f"Key Changes: {ev.key_features_or_changes}")
            print(f"Verified Facts: {ev.verified_facts}")
            print(f"Evidence Quotes: {ev.evidence_quotes}")
            print(f"Business Significance (Interpretation): {ev.business_significance}")
            print(f"Potential Competitive Impact (Hypothesis): {ev.potential_competitive_impact}")
        if proc.retain_outcome is not None:
            ro = proc.retain_outcome
            print(
                f"Hindsight Retain: status={ro.status}, success={ro.success}, "
                f"doc_id={ro.document_id}, items_count={ro.items_count}"
            )
        if proc.error:
            print(f"Error: {proc.error}")
        print()

    recall_query = (
        "What recent announcements, launches, or partnerships were stored for "
        "OpenAI, Google DeepMind, and Anthropic?"
    )
    recall_res = await orchestrator.recall_intelligence(recall_query)
    print(
        f"=== Hindsight Recall (success={recall_res.success}, count={recall_res.count}) ==="
    )
    for r_idx, mem in enumerate(recall_res.results[:5], start=1):
        print(f"  {r_idx}. [{mem.type}] (doc={mem.document_id}) {mem.text[:220]}")
    if recall_res.error:
        print(f"  Recall Error: {recall_res.error}")

    reflect_query = (
        "Analyze strategic focus areas and patterns across the stored announcements "
        "for OpenAI, Google / Google DeepMind, and Anthropic, distinguishing verified "
        "facts from strategic implications."
    )
    reflect_res = await orchestrator.reflect_strategy(reflect_query)
    print(
        f"\n=== Hindsight Reflect (success={reflect_res.success}, "
        f"based_on_count={reflect_res.based_on_count}) ==="
    )
    print(reflect_res.text)
    if reflect_res.error:
        print(f"Reflect Error: {reflect_res.error}")

    has_failures = (
        not result.bank_status.success
        or result.extraction_failures > 0
        or result.retain_failures > 0
        or not recall_res.success
        or not reflect_res.success
    )
    return 1 if has_failures else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run_end_to_end_demo()))
