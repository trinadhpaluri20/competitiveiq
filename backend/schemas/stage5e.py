"""Pydantic schemas for Stage 5E AI Insights, Competitor Comparison, and Historical Timeline."""

from datetime import datetime
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator

from backend.schemas.event import CompetitorEventOut

InsightCategory = Literal[
    "market_trends",
    "competitor_strategy",
    "product_development_trends",
    "business_opportunities",
    "competitive_risks",
    "emerging_patterns",
]

INSIGHT_CATEGORIES: tuple[str, ...] = (
    "market_trends",
    "competitor_strategy",
    "product_development_trends",
    "business_opportunities",
    "competitive_risks",
    "emerging_patterns",
)

COMPARISON_DIMENSIONS: tuple[tuple[str, str], ...] = (
    ("product_launches", "Product Launches"),
    ("feature_development", "Feature Development"),
    ("research_and_innovation", "Research and Innovation"),
    ("pricing_changes", "Pricing Changes"),
    ("partnerships", "Partnerships"),
    ("business_strategy", "Business Strategy"),
    ("historical_activity", "Historical Activity"),
    ("market_positioning", "Market Positioning"),
)


class SupportingEventRef(BaseModel):
    """Source-grounded reference to a real CompetitorEvent persisted in MySQL."""

    event_id: int
    competitor_id: int
    competitor_name: str
    title: str
    category: str
    importance: str
    confidence: str
    published_at: Optional[datetime] = None
    collected_at: datetime
    source_url: str
    hindsight_document_id: str
    hindsight_status: str


class HistoricalMemoryRef(BaseModel):
    """Reference to an actual recalled or reflected memory item from Hindsight Cloud."""

    memory_id: Optional[str] = None
    document_id: Optional[str] = None
    competitor: Optional[str] = None
    event_category: Optional[str] = None
    source_url: Optional[str] = None
    occurred_start: Optional[str] = None
    text: str
    source_kind: Literal["recall", "reflect"] = "recall"


class HindsightTelemetryOut(BaseModel):
    """Honest status report of Hindsight Recall and Reflect calls for a synthesis."""

    bank_id: str
    recall_used: bool = False
    recall_success: bool = False
    recalled_memories_count: int = 0
    recall_error: Optional[str] = None
    reflect_used: bool = False
    reflect_success: bool = False
    reflect_based_on_count: int = 0
    reflect_summary: Optional[str] = None
    reflect_error: Optional[str] = None


# ---------------------------------------------------------------------------
# Page 4: AI Insights (/api/insights)
# ---------------------------------------------------------------------------


class InsightsAnalyzeRequest(BaseModel):
    """Request parameters for generating fresh Hindsight + Groq strategic insights."""

    competitor_id: Optional[int] = Field(default=None, ge=1)
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None
    focus_query: Optional[str] = Field(default=None, max_length=300)


class InsightItemOut(BaseModel):
    """Evidence-traceable strategic insight clearly separating facts, AI interpretation, and action."""

    insight_id: str
    title: str
    category: InsightCategory
    short_explanation: str
    related_competitors: List[str] = Field(default_factory=list)
    related_competitor_ids: List[int] = Field(default_factory=list)
    supporting_events: List[SupportingEventRef] = Field(default_factory=list)
    historical_memories: List[HistoricalMemoryRef] = Field(default_factory=list)
    confidence: Literal["high", "medium", "low"]
    facts: List[str] = Field(default_factory=list)
    evidence_verified: bool = True
    unverified_claims: List[str] = Field(default_factory=list)
    unverified_claim_notice: Optional[str] = None
    ai_interpretation: str
    why_it_matters: str
    potential_business_implication: str
    suggested_action: str
    earliest_event_date: Optional[datetime] = None
    latest_event_date: Optional[datetime] = None


class InsightsAnalysisResponse(BaseModel):
    """Persisted and filterable response returned by GET /api/insights and POST /api/insights/analyze."""

    has_analysis: bool = True
    status: Literal["completed", "insufficient_data", "partial_degraded"]
    generated_at: Optional[datetime] = None
    executive_summary: Optional[str] = None
    groq_model: Optional[str] = None
    scope_competitor_id: Optional[int] = None
    scope_start_date: Optional[datetime] = None
    scope_end_date: Optional[datetime] = None
    total_events_analyzed: int = 0
    available_events_in_db: int = 0
    hindsight: HindsightTelemetryOut
    insights: List[InsightItemOut] = Field(default_factory=list)
    total: int = 0
    warnings: List[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Page 5: Competitor Comparison (/api/comparison)
# ---------------------------------------------------------------------------


class ComparisonRequest(BaseModel):
    """Request body requiring at least two unique competitors for comparison."""

    competitor_ids: List[int] = Field(..., min_length=2, max_length=6)
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None

    @field_validator("competitor_ids")
    @classmethod
    def _validate_unique_ids(cls, value: List[int]) -> List[int]:
        deduped: List[int] = []
        for cid in value:
            if cid < 1:
                raise ValueError("Competitor IDs must be positive integers.")
            if cid not in deduped:
                deduped.append(cid)
        if len(deduped) < 2:
            raise ValueError("At least two distinct competitors are required for a comparison.")
        return deduped


class CompetitorComparisonSummaryOut(BaseModel):
    """Factual MySQL activity summary for one compared competitor (no fabricated rankings/scores)."""

    competitor_id: int
    name: str
    industry: Optional[str] = None
    website_url: Optional[str] = None
    is_active: bool
    total_events: int = 0
    total_collected_announcements: int = 0
    high_importance_count: int = 0
    earliest_event_date: Optional[datetime] = None
    latest_event_date: Optional[datetime] = None
    category_counts: Dict[str, int] = Field(default_factory=dict)
    recent_key_events: List[SupportingEventRef] = Field(default_factory=list)


class ComparisonDimensionCompetitorCell(BaseModel):
    """Single competitor's grounded evidence cell inside a comparison dimension."""

    competitor_id: int
    competitor_name: str
    status: Literal["evidence_backed", "insufficient_evidence"]
    event_count: int = 0
    facts: List[str] = Field(default_factory=list)
    insufficient_message: Optional[str] = None
    supporting_events: List[SupportingEventRef] = Field(default_factory=list)


class ComparisonDimensionOut(BaseModel):
    """Side-by-side comparison row for one strategic dimension."""

    dimension_key: str
    dimension_label: str
    factual_summary: str
    ai_interpretation: str
    has_sufficient_evidence: bool = True
    per_competitor: List[ComparisonDimensionCompetitorCell] = Field(default_factory=list)


class ComparisonTimelinePoint(BaseModel):
    """Real dated event count across selected competitors."""

    date: str
    counts_by_competitor: Dict[str, int] = Field(default_factory=dict)


class ComparisonObservationOut(BaseModel):
    """Single factual or AI-interpreted cross-competitor observation with citations."""

    statement: str
    basis_type: Literal["fact", "ai_interpretation"]
    evidence_verified: bool = True
    evidence_status: Literal["verified", "unverified_claim"] = "verified"
    supporting_events: List[SupportingEventRef] = Field(default_factory=list)


class ComparisonResponse(BaseModel):
    """Structured competitor comparison backed by MySQL events, Hindsight memory, and Groq."""

    status: Literal["completed", "insufficient_data", "partial_degraded"]
    generated_at: datetime
    groq_model: Optional[str] = None
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None
    competitors: List[CompetitorComparisonSummaryOut] = Field(default_factory=list)
    overview_facts: List[str] = Field(default_factory=list)
    overview_interpretation: str = ""
    dimensions: List[ComparisonDimensionOut] = Field(default_factory=list)
    historical_developments: List[ComparisonObservationOut] = Field(default_factory=list)
    key_similarities: List[ComparisonObservationOut] = Field(default_factory=list)
    important_differences: List[ComparisonObservationOut] = Field(default_factory=list)
    strategic_implications: List[ComparisonObservationOut] = Field(default_factory=list)
    activity_timeline: List[ComparisonTimelinePoint] = Field(default_factory=list)
    historical_memories: List[HistoricalMemoryRef] = Field(default_factory=list)
    hindsight: HindsightTelemetryOut
    warnings: List[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Page 6: Historical Timeline (/api/timeline)
# ---------------------------------------------------------------------------


class TimelineEventOut(CompetitorEventOut):
    """Chronological timeline event preserving distinct published_at vs collected_at and memory links."""

    effective_date: datetime
    date_source: Literal["published_at", "collected_at"]
    matched_memories: List[HistoricalMemoryRef] = Field(default_factory=list)


class TimelineResponse(BaseModel):
    """Paginated chronological timeline response."""

    items: List[TimelineEventOut] = Field(default_factory=list)
    total: int = 0
    limit: int = 20
    offset: int = 0
    has_more: bool = False
    sort_order: Literal["desc", "asc"] = "desc"
    hindsight: Optional[HindsightTelemetryOut] = None


class TimelineEventConnectionsResponse(BaseModel):
    """Hindsight Recall longitudinal connections for a single timeline event."""

    event: SupportingEventRef
    event_published_at: Optional[datetime] = None
    event_collected_at: datetime
    hindsight_bank_id: str
    recall_success: bool
    recall_error: Optional[str] = None
    self_memories: List[HistoricalMemoryRef] = Field(default_factory=list)
    related_historical_memories: List[HistoricalMemoryRef] = Field(default_factory=list)
    related_db_events: List[SupportingEventRef] = Field(default_factory=list)
