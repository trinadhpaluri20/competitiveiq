"""Pydantic schemas for Stage 3 Groq extraction, Hindsight memory operations, and orchestration."""

from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator

from data_collector.models import CollectedItem

EventCategory = Literal[
    "product_launch",
    "feature_update",
    "pricing_change",
    "partnership",
    "research_development",
    "hiring",
    "business_strategy",
    "other",
]

ConfidenceLevel = Literal["high", "medium", "low"]

EVENT_CATEGORIES: tuple[str, ...] = (
    "product_launch",
    "feature_update",
    "pricing_change",
    "partnership",
    "research_development",
    "hiring",
    "business_strategy",
    "other",
)

_CATEGORY_ALIASES: Dict[str, EventCategory] = {
    "product launch": "product_launch",
    "product_launch": "product_launch",
    "launch": "product_launch",
    "feature update": "feature_update",
    "feature_update": "feature_update",
    "update": "feature_update",
    "pricing change": "pricing_change",
    "pricing_change": "pricing_change",
    "pricing": "pricing_change",
    "partnership": "partnership",
    "partnerships": "partnership",
    "research development": "research_development",
    "research_development": "research_development",
    "research": "research_development",
    "hiring": "hiring",
    "talent": "hiring",
    "business strategy": "business_strategy",
    "business_strategy": "business_strategy",
    "strategy": "business_strategy",
    "other": "other",
}


def normalize_event_category(raw: str) -> EventCategory:
    """Map free-form or space-separated category strings into canonical EventCategory."""
    cleaned = " ".join((raw or "").strip().lower().replace("-", " ").split())
    if cleaned in _CATEGORY_ALIASES:
        return _CATEGORY_ALIASES[cleaned]
    underscored = cleaned.replace(" ", "_")
    if underscored in _CATEGORY_ALIASES:
        return _CATEGORY_ALIASES[underscored]
    raise ValueError(f"Unsupported event_category: {raw!r}")


def _clean_string_list(values: List[str]) -> List[str]:
    """Strip empty entries and preserve order without duplicates."""
    seen: set[str] = set()
    cleaned: List[str] = []
    for v in values:
        item = " ".join((v or "").strip().split())
        if item and item not in seen:
            seen.add(item)
            cleaned.append(item)
    return cleaned


class GroqExtractionPayload(BaseModel):
    """Strict structured payload validated directly from Groq JSON output."""

    competitor_name: str = Field(..., min_length=1)
    announcement_title: str = Field(..., min_length=1)
    summary: str = Field(..., min_length=1)
    event_category: EventCategory
    is_relevant: bool = True
    key_features_or_changes: List[str] = Field(default_factory=list)
    verified_facts: List[str] = Field(default_factory=list)
    evidence_quotes: List[str] = Field(default_factory=list)
    prices_or_metrics: List[str] = Field(default_factory=list)
    business_significance: str = Field(..., min_length=1)
    potential_competitive_impact: str = Field(..., min_length=1)
    confidence: ConfidenceLevel
    evidence_strength_rationale: str = Field(..., min_length=1)

    @field_validator("event_category", mode="before")
    @classmethod
    def _validate_category(cls, value: Any) -> EventCategory:
        if not isinstance(value, str):
            raise ValueError("event_category must be a string")
        return normalize_event_category(value)

    @field_validator("confidence", mode="before")
    @classmethod
    def _validate_confidence(cls, value: Any) -> str:
        if not isinstance(value, str):
            raise ValueError("confidence must be a string")
        cleaned = value.strip().lower()
        if cleaned not in ("high", "medium", "low"):
            raise ValueError(f"Unsupported confidence level: {value!r}")
        return cleaned

    @field_validator(
        "key_features_or_changes",
        "verified_facts",
        "evidence_quotes",
        "prices_or_metrics",
        mode="before",
    )
    @classmethod
    def _validate_lists(cls, value: Any) -> List[str]:
        if value is None:
            return []
        if not isinstance(value, list):
            raise ValueError("Expected a list of strings")
        return _clean_string_list([str(x) for x in value])

    @field_validator(
        "competitor_name",
        "announcement_title",
        "summary",
        "business_significance",
        "potential_competitive_impact",
        "evidence_strength_rationale",
    )
    @classmethod
    def _strip_non_empty(cls, value: str) -> str:
        cleaned = " ".join((value or "").strip().split())
        if not cleaned:
            raise ValueError("Field must not be empty")
        return cleaned


GROQ_EXTRACTION_JSON_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "competitor_name": {"type": "string"},
        "announcement_title": {"type": "string"},
        "summary": {"type": "string"},
        "event_category": {"type": "string", "enum": list(EVENT_CATEGORIES)},
        "is_relevant": {"type": "boolean"},
        "key_features_or_changes": {"type": "array", "items": {"type": "string"}},
        "verified_facts": {"type": "array", "items": {"type": "string"}},
        "evidence_quotes": {"type": "array", "items": {"type": "string"}},
        "prices_or_metrics": {"type": "array", "items": {"type": "string"}},
        "business_significance": {"type": "string"},
        "potential_competitive_impact": {"type": "string"},
        "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
        "evidence_strength_rationale": {"type": "string"},
    },
    "required": [
        "competitor_name",
        "announcement_title",
        "summary",
        "event_category",
        "is_relevant",
        "key_features_or_changes",
        "verified_facts",
        "evidence_quotes",
        "prices_or_metrics",
        "business_significance",
        "potential_competitive_impact",
        "confidence",
        "evidence_strength_rationale",
    ],
    "additionalProperties": False,
}


class ExtractedCompetitorEvent(BaseModel):
    """Complete source-grounded structured competitive intelligence event."""

    # Source-grounded metadata (anchored directly from CollectedItem)
    competitor_name: str
    announcement_title: str
    source_url: str
    canonical_url: str
    published_at: Optional[datetime] = None
    published_at_raw: Optional[str] = None
    content_hash: str = Field(..., min_length=64, max_length=64)

    # Verified factual extraction (strictly stated in the announcement)
    summary: str
    event_category: EventCategory
    is_relevant: bool = True
    key_features_or_changes: List[str] = Field(default_factory=list)
    verified_facts: List[str] = Field(default_factory=list)
    evidence_quotes: List[str] = Field(default_factory=list)
    prices_or_metrics: List[str] = Field(default_factory=list)

    # Analytical AI interpretation (explicitly distinguished from verified facts)
    business_significance: str
    potential_competitive_impact: str
    confidence: ConfidenceLevel
    evidence_strength_rationale: str

    # Provenance
    extraction_model: str
    extracted_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class BankEnsureResult(BaseModel):
    """Outcome of checking/creating or reusing a persistent Hindsight Cloud bank."""

    bank_id: str
    success: bool
    existed: bool = False
    created: bool = False
    reused: bool = False
    name: Optional[str] = None
    error: Optional[str] = None


class MemoryRetainOutcome(BaseModel):
    """Outcome of retaining (or deduplicating) an event in Hindsight Cloud."""

    status: Literal["retained", "skipped_duplicate", "failed"]
    success: bool
    bank_id: str
    document_id: str
    items_count: int = 0
    error: Optional[str] = None


class RecalledMemoryItem(BaseModel):
    """Normalized recalled memory record returned by Hindsight Recall."""

    id: Optional[str] = None
    text: str
    type: Optional[str] = None
    context: Optional[str] = None
    document_id: Optional[str] = None
    metadata: Optional[Dict[str, str]] = None
    tags: List[str] = Field(default_factory=list)
    occurred_start: Optional[str] = None
    mentioned_at: Optional[str] = None


class MemoryRecallOutcome(BaseModel):
    """Outcome of a Hindsight Recall query."""

    success: bool
    bank_id: str
    query: str
    count: int = 0
    results: List[RecalledMemoryItem] = Field(default_factory=list)
    error: Optional[str] = None


class MemoryReflectOutcome(BaseModel):
    """Outcome of a Hindsight Reflect synthesis query."""

    success: bool
    bank_id: str
    query: str
    text: str = ""
    based_on_count: int = 0
    based_on_memories: List[str] = Field(default_factory=list)
    based_on_items: List[RecalledMemoryItem] = Field(default_factory=list)
    structured_output: Optional[Dict[str, Any]] = None
    error: Optional[str] = None


ProcessingStatus = Literal[
    "retained",
    "skipped_duplicate",
    "skipped_irrelevant",
    "validation_failed",
    "extraction_failed",
    "retain_failed",
]


class ProcessedIntelligenceItem(BaseModel):
    """Per-announcement result produced by the Stage 3 AI Orchestrator."""

    source_item: CollectedItem
    status: ProcessingStatus
    extracted_event: Optional[ExtractedCompetitorEvent] = None
    retain_outcome: Optional[MemoryRetainOutcome] = None
    rate_limited: bool = False
    error: Optional[str] = None


class OrchestrationResult(BaseModel):
    """End-to-end Stage 3 batch result ready for Stage 4 backend integration."""

    bank_status: BankEnsureResult
    processed_items: List[ProcessedIntelligenceItem] = Field(default_factory=list)
    extracted_events: List[ExtractedCompetitorEvent] = Field(default_factory=list)
    total_received: int = 0
    extracted_count: int = 0
    retained_count: int = 0
    duplicates_skipped: int = 0
    irrelevant_skipped: int = 0
    validation_failures: int = 0
    extraction_failures: int = 0
    rate_limited_failures: int = 0
    rate_limit_paused: bool = False
    retain_failures: int = 0
    errors: List[str] = Field(default_factory=list)
