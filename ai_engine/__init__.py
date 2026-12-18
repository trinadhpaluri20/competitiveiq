"""Groq and Hindsight AI orchestration package (Stage 3)."""

from ai_engine.groq_client import GroqExtractionError, GroqRateLimitError, GroqRateLimiter, GroqService, get_shared_groq_rate_limiter, parse_groq_json_payload
from ai_engine.hindsight_service import (
    HindsightOperationError,
    HindsightService,
    build_event_document_id,
    format_event_memory_content,
)
from ai_engine.schemas import (
    EVENT_CATEGORIES,
    BankEnsureResult,
    ConfidenceLevel,
    EventCategory,
    ExtractedCompetitorEvent,
    GroqExtractionPayload,
    MemoryRecallOutcome,
    MemoryReflectOutcome,
    MemoryRetainOutcome,
    OrchestrationResult,
    ProcessedIntelligenceItem,
    RecalledMemoryItem,
    normalize_event_category,
)


def __getattr__(name: str):
    if name in (
        "CompetitorIntelligenceOrchestrator",
        "run_end_to_end_demo",
        "validate_and_normalize_item",
    ):
        from ai_engine import orchestrator

        return getattr(orchestrator, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "CompetitorIntelligenceOrchestrator",
    "EVENT_CATEGORIES",
    "BankEnsureResult",
    "ConfidenceLevel",
    "EventCategory",
    "ExtractedCompetitorEvent",
    "GroqExtractionError",
    "GroqExtractionPayload",
    "GroqRateLimitError",
    "GroqRateLimiter",
    "GroqService",
    "get_shared_groq_rate_limiter",
    "HindsightOperationError",
    "HindsightService",
    "MemoryRecallOutcome",
    "MemoryReflectOutcome",
    "MemoryRetainOutcome",
    "OrchestrationResult",
    "ProcessedIntelligenceItem",
    "RecalledMemoryItem",
    "build_event_document_id",
    "format_event_memory_content",
    "normalize_event_category",
    "parse_groq_json_payload",
    "run_end_to_end_demo",
    "validate_and_normalize_item",
]
