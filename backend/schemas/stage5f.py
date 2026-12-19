"""Pydantic request and response schemas for Stage 5F (AI Chat, Reports, Settings)."""

from datetime import datetime
from typing import Dict, List, Literal, Optional, Tuple

from pydantic import BaseModel, Field, field_validator

from backend.schemas.stage5e import (
    HindsightTelemetryOut,
    HistoricalMemoryRef,
    SupportingEventRef,
)

# ---------------------------------------------------------------------------
# Constants / Enums
# ---------------------------------------------------------------------------

REPORT_TYPES: List[Tuple[str, str]] = [
    ("competitor_overview", "Competitor Overview"),
    ("historical_activity", "Historical Activity"),
    ("product_launches", "Product Launches"),
    ("feature_developments", "Feature Developments"),
    ("pricing_changes", "Pricing Changes"),
    ("competitor_comparison", "Competitor Comparison"),
    ("market_trends", "Market Trends"),
    ("business_opportunities", "Business Opportunities"),
    ("competitive_risks", "Competitive Risks"),
]

REPORT_TYPE_LABELS: Dict[str, str] = dict(REPORT_TYPES)

ReportTypeKey = Literal[
    "competitor_overview",
    "historical_activity",
    "product_launches",
    "feature_developments",
    "pricing_changes",
    "competitor_comparison",
    "market_trends",
    "business_opportunities",
    "competitive_risks",
]

DateFormatPreference = Literal["medium", "iso", "long"]
DashboardDateRangePreference = Literal["7d", "30d", "90d", "all"]
TimezonePreference = Literal["local", "UTC", "Asia/Kolkata", "America/New_York", "Europe/London"]


# ---------------------------------------------------------------------------
# Page 7: AI Intelligence Chat (/api/chat)
# ---------------------------------------------------------------------------


class ChatHistoryTurn(BaseModel):
    """Recent session turn passed for conversational continuity."""

    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=1500)


class ChatRequest(BaseModel):
    """Request payload for asking a grounded competitive-intelligence question."""

    question: str = Field(..., min_length=2, max_length=1500)
    competitor_ids: Optional[List[int]] = Field(default=None, max_length=10)
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None
    conversation_history: List[ChatHistoryTurn] = Field(default_factory=list, max_length=10)

    @field_validator("question")
    @classmethod
    def _clean_question(cls, value: str) -> str:
        cleaned = " ".join((value or "").strip().split())
        if len(cleaned) < 2:
            raise ValueError("Question must contain at least 2 characters.")
        return cleaned

    @field_validator("competitor_ids")
    @classmethod
    def _dedupe_ids(cls, value: Optional[List[int]]) -> Optional[List[int]]:
        if value is None:
            return None
        deduped: List[int] = []
        for cid in value:
            if cid < 1:
                raise ValueError("Competitor IDs must be positive integers.")
            if cid not in deduped:
                deduped.append(cid)
        return deduped or None


class ChatResponse(BaseModel):
    """Structured AI Intelligence Chat response distinguishing evidence from interpretation."""

    status: Literal["completed", "insufficient_data", "partial_degraded"]
    generated_at: datetime
    question: str
    groq_model: Optional[str] = None
    answer: str
    source_evidence_facts: List[str] = Field(default_factory=list)
    evidence_verified: bool = True
    unverified_claims: List[str] = Field(default_factory=list)
    historical_context_summary: str
    ai_interpretation: str
    suggested_actions: List[str] = Field(default_factory=list)
    limitations: Optional[str] = None
    detected_competitors: List[str] = Field(default_factory=list)
    supporting_events: List[SupportingEventRef] = Field(default_factory=list)
    historical_memories: List[HistoricalMemoryRef] = Field(default_factory=list)
    hindsight: HindsightTelemetryOut
    warnings: List[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Page 8: Reports (/api/reports)
# ---------------------------------------------------------------------------


class ReportGenerateRequest(BaseModel):
    """Request payload for generating and persisting a competitive intelligence report."""

    report_type: ReportTypeKey
    competitor_ids: List[int] = Field(default_factory=list, max_length=10)
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None
    title: Optional[str] = Field(default=None, max_length=250)

    @field_validator("competitor_ids")
    @classmethod
    def _validate_competitor_ids(cls, value: List[int]) -> List[int]:
        deduped: List[int] = []
        for cid in value:
            if cid < 1:
                raise ValueError("Competitor IDs must be positive integers.")
            if cid not in deduped:
                deduped.append(cid)
        return deduped

    @field_validator("title")
    @classmethod
    def _clean_title(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = " ".join(value.strip().split())
        return cleaned or None


class ReportCompetitorObservationOut(BaseModel):
    """Per-competitor evidence and analysis section inside a generated report."""

    competitor_id: int
    competitor_name: str
    event_count: int = 0
    verified_developments: List[str] = Field(default_factory=list)
    analytical_note: str
    supporting_events: List[SupportingEventRef] = Field(default_factory=list)


class ReportListItemOut(BaseModel):
    """Summary metadata for a saved intelligence report row."""

    id: int
    title: str
    report_type: str
    report_type_label: str
    summary: str
    competitor_ids: List[int] = Field(default_factory=list)
    competitor_names: List[str] = Field(default_factory=list)
    analysis_start_date: Optional[datetime] = None
    analysis_end_date: Optional[datetime] = None
    based_on_count: int = 0
    total_events_analyzed: int = 0
    hindsight_bank_id: Optional[str] = None
    groq_model: Optional[str] = None
    status: str = "completed"
    created_at: datetime


class ReportListResponse(BaseModel):
    """Paginated listing of saved reports (excluding protected AI Insights snapshots)."""

    reports: List[ReportListItemOut] = Field(default_factory=list)
    total: int = 0


class ReportDetailOut(BaseModel):
    """Complete structured report payload for detail view and PDF export."""

    id: int
    title: str
    report_type: str
    report_type_label: str
    generated_at: datetime
    selected_competitors: List[str] = Field(default_factory=list)
    competitor_ids: List[int] = Field(default_factory=list)
    analysis_start_date: Optional[datetime] = None
    analysis_end_date: Optional[datetime] = None
    status: Literal["completed", "insufficient_data", "partial_degraded"]
    groq_model: Optional[str] = None
    executive_summary: str
    key_developments_facts: List[str] = Field(default_factory=list)
    evidence_verified: bool = True
    unverified_claims: List[str] = Field(default_factory=list)
    competitor_observations: List[ReportCompetitorObservationOut] = Field(default_factory=list)
    historical_analysis: str
    evidence_backed_trends: List[str] = Field(default_factory=list)
    opportunities_and_risks: List[str] = Field(default_factory=list)
    suggested_actions: List[str] = Field(default_factory=list)
    evidence_limitations: Optional[str] = None
    supporting_events: List[SupportingEventRef] = Field(default_factory=list)
    observation_supporting_events: List[SupportingEventRef] = Field(default_factory=list)
    historical_memories: List[HistoricalMemoryRef] = Field(default_factory=list)
    hindsight: HindsightTelemetryOut
    warnings: List[str] = Field(default_factory=list)


class ReportDeleteResponse(BaseModel):
    """Confirmation payload returned after safely deleting a saved report."""

    deleted: bool
    report_id: int
    title: str


# ---------------------------------------------------------------------------
# Page 9: Settings (/api/settings)
# ---------------------------------------------------------------------------


class AppPreferences(BaseModel):
    """Validated persisted non-secret user/application preferences."""

    app_name: str = Field(default="CompetitorIQ", min_length=1, max_length=60)
    date_format: DateFormatPreference = "medium"
    default_dashboard_date_range: DashboardDateRangePreference = "30d"
    timezone: TimezonePreference = "local"
    monitoring_enabled: bool = True
    monitoring_interval_minutes: int = Field(default=60, ge=1, le=10080)
    monitoring_max_items_to_extract: int = Field(default=3, ge=1, le=100)
    chat_reflect_enabled: bool = True

    @field_validator("app_name")
    @classmethod
    def _clean_app_name(cls, value: str) -> str:
        cleaned = " ".join((value or "").strip().split())
        if not cleaned:
            raise ValueError("Application name cannot be empty.")
        return cleaned


class GeneralSettingsOut(BaseModel):
    """General display and workspace preferences."""

    app_name: str
    environment: str
    date_format: DateFormatPreference
    default_dashboard_date_range: DashboardDateRangePreference
    timezone: TimezonePreference
    default_monitoring_interval_display: str


class MonitoringSettingsOut(BaseModel):
    """Live scheduler, monitoring queue, and source configuration state."""

    enabled: bool
    interval_minutes: int
    max_items_to_extract: int
    scheduler_running: bool
    scheduler_job_id: str
    execution_mode: str
    last_run_at: Optional[datetime] = None
    next_scheduled_run_at: Optional[datetime] = None
    last_scheduled_status: Optional[str] = None
    last_execution_result: Optional[str] = None
    monitoring_status: str
    source_count: int = 0
    active_source_count: int = 0
    pending_processing_count: int = 0
    failed_processing_count: int = 0


class AiSettingsOut(BaseModel):
    """Safe AI provider configuration and connectivity status (no secrets exposed)."""

    groq_model: str
    groq_api_key_configured: bool
    provider_status: Literal["ok", "error", "unconfigured"]
    provider_detail: str
    min_request_interval_seconds: float
    max_retries: int
    extraction_max_tokens: int
    chat_reflect_enabled: bool


class HindsightSettingsOut(BaseModel):
    """Safe Hindsight Cloud configuration, SDK metadata, and bank vs MySQL counts."""

    connected: bool
    status: Literal["ok", "error", "unconfigured"]
    base_url: str
    bank_id: str
    hindsight_api_key_configured: bool
    sdk_version: str
    api_version: Optional[str] = None
    recall_available: bool
    reflect_available: bool
    bank_documents_count: Optional[int] = None
    bank_documents_is_estimate: Optional[bool] = None
    bank_memories_count: Optional[int] = None
    mysql_retained_events: int = 0
    mysql_deduplicated_events: int = 0
    mysql_failed_retentions: int = 0
    last_retained_at: Optional[datetime] = None
    detail: str


class SettingsResponse(BaseModel):
    """Combined settings and live subsystem configuration response for /api/settings."""

    general: GeneralSettingsOut
    monitoring: MonitoringSettingsOut
    ai: AiSettingsOut
    hindsight: HindsightSettingsOut
    settings_persisted_at: Optional[datetime] = None
    persistence_mode: str = "json_file_plus_scheduler"


class SettingsUpdateRequest(BaseModel):
    """Editable fields accepted by PUT /api/settings."""

    app_name: Optional[str] = Field(default=None, min_length=1, max_length=60)
    date_format: Optional[DateFormatPreference] = None
    default_dashboard_date_range: Optional[DashboardDateRangePreference] = None
    timezone: Optional[TimezonePreference] = None
    monitoring_enabled: Optional[bool] = None
    monitoring_interval_minutes: Optional[int] = Field(default=None, ge=1, le=10080)
    monitoring_max_items_to_extract: Optional[int] = Field(default=None, ge=1, le=100)
    chat_reflect_enabled: Optional[bool] = None

    @field_validator("app_name")
    @classmethod
    def _clean_opt_app_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = " ".join(value.strip().split())
        if not cleaned:
            raise ValueError("Application name cannot be empty.")
        return cleaned
