"""Pydantic schemas for database-driven dashboard analytics."""

from datetime import datetime
from typing import Dict, List, Optional

from pydantic import BaseModel, Field

from backend.schemas.event import CompetitorEventOut


class CategoryCount(BaseModel):
    """Count of extracted events in a specific category."""

    category: str
    count: int


class CompetitorActivityCount(BaseModel):
    """Collected content and extracted event activity per competitor."""

    competitor_id: int
    competitor_name: str
    industry: Optional[str] = None
    is_active: bool
    monitoring_status: str = "never_run"
    source_count: int = 0
    collected_count: int = 0
    event_count: int = 0
    high_importance_count: int = 0
    latest_activity_at: Optional[datetime] = None


class ActivityTimelinePoint(BaseModel):
    """Daily event activity grouped by competitor using real event dates."""

    date: str
    total_events: int = 0
    counts_by_competitor: Dict[str, int] = Field(default_factory=dict)


class DashboardHindsightSummary(BaseModel):
    """Database-verified Hindsight persistent memory statistics."""

    bank_id: str
    retained_documents: int = 0
    deduplicated_events: int = 0
    failed_retentions: int = 0
    historical_memory_available: bool = False
    last_retained_at: Optional[datetime] = None


class DashboardLatestMonitoring(BaseModel):
    """Latest durable monitoring status summary for the dashboard."""

    status: str
    last_run_at: Optional[datetime] = None
    active_sources: int = 0
    sources_with_errors: int = 0


class DashboardOut(BaseModel):
    """Real database-driven metrics returned by GET /api/dashboard."""

    total_competitors: int = 0
    active_competitors: int = 0
    total_collected_announcements: int = 0
    total_extracted_events: int = 0
    new_events: int = 0
    high_importance_events: int = 0
    category_distribution: List[CategoryCount] = Field(default_factory=list)
    competitor_activity_counts: List[CompetitorActivityCount] = Field(default_factory=list)
    activity_timeline: List[ActivityTimelinePoint] = Field(default_factory=list)
    recent_intelligence_events: List[CompetitorEventOut] = Field(default_factory=list)
    important_changes: List[CompetitorEventOut] = Field(default_factory=list)
    hindsight_summary: DashboardHindsightSummary
    latest_monitoring: DashboardLatestMonitoring
