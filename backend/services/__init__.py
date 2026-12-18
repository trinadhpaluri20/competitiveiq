"""Backend service package exports."""

from backend.services.chat_service import ChatService
from backend.services.comparison_service import ComparisonService
from backend.services.competitor_service import (
    CompetitorConflictError,
    CompetitorNotFoundError,
    CompetitorService,
    DuplicateCompetitorError,
    DuplicateSourceError,
    SourceNotFoundError,
    seed_default_competitors_if_empty,
)
from backend.services.dashboard_service import DashboardService
from backend.services.insights_service import (
    InsightsService,
    IntelligenceSynthesisError,
)
from backend.services.intelligence_service import IntelligenceService, event_model_to_schema
from backend.services.monitoring_service import (
    MonitoringAlreadyRunningError,
    MonitoringService,
    derive_event_importance,
)
from backend.services.reports_service import (
    ProtectedReportError,
    ReportNotFoundError,
    ReportsService,
)
from backend.services.scheduler_service import MonitoringSchedulerService
from backend.services.settings_service import AppSettingsService
from backend.services.timeline_service import EventNotFoundError, TimelineService

__all__ = [
    "AppSettingsService",
    "ChatService",
    "ComparisonService",
    "CompetitorConflictError",
    "CompetitorNotFoundError",
    "CompetitorService",
    "DashboardService",
    "DuplicateCompetitorError",
    "DuplicateSourceError",
    "EventNotFoundError",
    "InsightsService",
    "IntelligenceService",
    "IntelligenceSynthesisError",
    "MonitoringAlreadyRunningError",
    "MonitoringSchedulerService",
    "MonitoringService",
    "ProtectedReportError",
    "ReportNotFoundError",
    "ReportsService",
    "SourceNotFoundError",
    "TimelineService",
    "derive_event_importance",
    "event_model_to_schema",
    "seed_default_competitors_if_empty",
]
