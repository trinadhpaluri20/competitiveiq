"""Public source data collector package (Stage 2)."""

from data_collector.http_client import (
    AccessRestrictedError,
    CollectorHttpError,
    DomainRateLimiter,
    PoliteHttpClient,
    RobotsDisallowedError,
    RobotsPolicyChecker,
)
from data_collector.models import (
    CollectedItem,
    CollectionResult,
    CompetitorSource,
    SourceCollectionReport,
    SourceType,
)
from data_collector.normalizer import (
    DuplicateDetector,
    canonicalize_url,
    compute_content_hash,
    extract_feed_published_date,
    extract_html_publication_date,
    html_to_clean_text,
    normalize_text,
    parse_datetime_string,
)
from data_collector.rss_collector import RSSCollector, parse_feed_content
from data_collector.sources import get_default_competitor_sources
from data_collector.webpage_collector import (
    WebpageCollector,
    extract_announcement_links,
    extract_item_from_html,
)


def __getattr__(name: str):
    if name in ("DataCollectorPipeline", "run_live_collection"):
        from data_collector import pipeline

        return getattr(pipeline, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

__all__ = [
    "AccessRestrictedError",
    "CollectedItem",
    "CollectionResult",
    "CollectorHttpError",
    "CompetitorSource",
    "DataCollectorPipeline",
    "DomainRateLimiter",
    "DuplicateDetector",
    "PoliteHttpClient",
    "RSSCollector",
    "RobotsDisallowedError",
    "RobotsPolicyChecker",
    "SourceCollectionReport",
    "SourceType",
    "WebpageCollector",
    "canonicalize_url",
    "compute_content_hash",
    "extract_announcement_links",
    "extract_feed_published_date",
    "extract_html_publication_date",
    "extract_item_from_html",
    "get_default_competitor_sources",
    "html_to_clean_text",
    "normalize_text",
    "parse_datetime_string",
    "parse_feed_content",
    "run_live_collection",
]
