"""Pydantic schemas for intelligence events and monitoring workflows."""

from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field


class CompetitorEventOut(BaseModel):
    """Full structured competitive intelligence event serialized from MySQL."""

    id: int
    competitor_id: int
    competitor_name: str
    content_id: int
    title: str
    summary: str
    description: str
    category: str
    importance: str
    confidence: str
    is_relevant: bool
    key_features: List[str] = Field(default_factory=list)
    verified_facts: List[str] = Field(default_factory=list)
    evidence_quotes: List[str] = Field(default_factory=list)
    prices_or_metrics: List[str] = Field(default_factory=list)
    business_significance: str
    potential_competitive_impact: str
    evidence_strength_rationale: str
    source_url: str
    canonical_url: str
    published_at: Optional[datetime] = None
    collected_at: datetime
    extraction_model: str
    extracted_at: datetime
    hindsight_bank_id: str
    hindsight_document_id: str
    hindsight_status: str
    hindsight_items_count: int = 0
    hindsight_error: Optional[str] = None
    hindsight_retained_at: Optional[datetime] = None
    is_new: bool
    created_at: datetime


class EventsListResponse(BaseModel):
    """Paginated response for GET /api/intelligence/events."""

    items: List[CompetitorEventOut] = Field(default_factory=list)
    total: int
    limit: int
    offset: int
    has_more: bool


class MonitoringRunRequest(BaseModel):
    """Optional parameters for manual POST /api/monitoring/run execution."""

    competitor_id: Optional[int] = Field(default=None, ge=1)
    max_items_per_source: Optional[int] = Field(default=None, ge=1, le=50)
    max_items_to_extract: Optional[int] = Field(default=None, ge=1, le=100)


class MonitoringRunSummary(BaseModel):
    """Execution summary returned by POST /api/monitoring/run and tracked for scheduled runs."""

    trigger_type: Literal["manual", "scheduled"] = "manual"
    status: Literal[
        "completed",
        "completed_with_errors",
        "no_active_sources",
        "skipped_already_running",
    ]
    started_at: datetime
    completed_at: datetime
    processing_duration_seconds: float
    sources_checked: int = 0
    items_collected: int = 0
    duplicate_items_skipped: int = 0
    items_successfully_extracted: int = 0
    events_saved: int = 0
    irrelevant_items_skipped: int = 0
    extraction_failures: int = 0
    rate_limited_failures: int = 0
    rate_limit_paused: bool = False
    hindsight_retention_successes: int = 0
    hindsight_retention_failures: int = 0
    hindsight_duplicates_skipped: int = 0
    hindsight_retries_attempted: int = 0
    hindsight_retries_succeeded: int = 0
    collection_errors: List[str] = Field(default_factory=list)
    processing_errors: List[str] = Field(default_factory=list)


class SchedulerStatusOut(BaseModel):
    """Live in-process APScheduler state and execution metadata."""

    enabled: bool
    running: bool
    interval_minutes: int
    job_id: str = "competitoriq_monitoring_job"
    execution_mode: str = "single_worker"
    next_scheduled_run_at: Optional[datetime] = None
    last_scheduled_run_at: Optional[datetime] = None
    last_scheduled_status: Optional[str] = None
    last_scheduled_error: Optional[str] = None
    last_manual_run_at: Optional[datetime] = None
    last_manual_status: Optional[str] = None


class SourceMonitoringStatusOut(BaseModel):
    """Per-source durable monitoring state stored in MySQL."""

    source_id: int
    competitor_id: int
    competitor_name: str
    source_name: str
    source_type: str
    url: str
    is_active: bool
    last_collected_at: Optional[datetime] = None
    last_status: str
    last_items_collected: int = 0
    last_error: Optional[str] = None


class MonitoringStatusOut(BaseModel):
    """Latest monitoring status derived from MySQL core tables, scheduler, and latest runs."""

    status: Literal["never_run", "ok", "completed_with_errors", "running"]
    last_run_at: Optional[datetime] = None
    current_execution_status: Literal["idle", "running"] = "idle"
    active_trigger_type: Optional[Literal["manual", "scheduled"]] = None
    last_trigger_type: Optional[Literal["manual", "scheduled"]] = None
    last_execution_result: Optional[str] = None
    sources_checked: int = 0
    last_new_announcements_collected: int = 0
    last_announcements_extracted: int = 0
    pending_announcements_count: int = 0
    failed_extractions_count: int = 0
    last_hindsight_retention_successes: int = 0
    last_hindsight_retention_failures: int = 0
    total_sources: int = 0
    active_sources: int = 0
    sources_ok: int = 0
    sources_error: int = 0
    sources_never_run: int = 0
    total_collected_content: int = 0
    total_events: int = 0
    hindsight_retained_events: int = 0
    hindsight_failed_events: int = 0
    scheduler: Optional[SchedulerStatusOut] = None
    latest_run_summary: Optional[MonitoringRunSummary] = None
    last_scheduled_run: Optional[MonitoringRunSummary] = None
    last_manual_run: Optional[MonitoringRunSummary] = None
    sources: List[SourceMonitoringStatusOut] = Field(default_factory=list)
    persistence_note: str
