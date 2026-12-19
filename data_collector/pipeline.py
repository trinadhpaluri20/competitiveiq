"""Stage 2 collection pipeline orchestrating RSS/Atom and public webpage collectors."""

from typing import Iterable, List, Optional

from data_collector.http_client import PoliteHttpClient
from data_collector.models import (
    CollectedItem,
    CollectionResult,
    CompetitorSource,
    SourceCollectionReport,
)
from data_collector.normalizer import DuplicateDetector
from data_collector.rss_collector import RSSCollector
from data_collector.sources import get_default_competitor_sources
from data_collector.webpage_collector import WebpageCollector


class DataCollectorPipeline:
    """Orchestrates polite collection, normalization, and deduplication across sources."""

    def __init__(
        self,
        http_client: Optional[PoliteHttpClient] = None,
        deduplicator: Optional[DuplicateDetector] = None,
        max_response_bytes: Optional[int] = None,
    ) -> None:
        self._owns_client = http_client is None
        self.http_client = http_client or PoliteHttpClient(
            max_response_bytes=max_response_bytes
        )
        self.deduplicator = deduplicator or DuplicateDetector()
        self.rss_collector = RSSCollector(self.http_client)
        self.webpage_collector = WebpageCollector(self.http_client)

    def collect_all(self, sources: Optional[Iterable[CompetitorSource]] = None) -> CollectionResult:
        """Collect items sequentially across configured competitor sources."""
        target_sources = list(sources) if sources is not None else get_default_competitor_sources()
        all_items: List[CollectedItem] = []
        reports: List[SourceCollectionReport] = []

        for source in target_sources:
            if source.source_type == "rss":
                items, report = self.rss_collector.collect(source, deduplicator=self.deduplicator)
            elif source.source_type == "webpage":
                items, report = self.webpage_collector.collect(source, deduplicator=self.deduplicator)
            else:
                raise ValueError(f"Unsupported source_type: {source.source_type!r}")

            all_items.extend(items)
            reports.append(report)

        return CollectionResult(
            items=all_items,
            reports=reports,
            total_collected=len(all_items),
            total_duplicates_skipped=sum(r.duplicates_skipped for r in reports),
            total_robots_blocked=sum(r.robots_blocked for r in reports),
        )

    def close(self) -> None:
        """Close the HTTP client if owned by this pipeline."""
        if self._owns_client:
            self.http_client.close()

    def __enter__(self) -> "DataCollectorPipeline":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()


def run_live_collection() -> CollectionResult:
    """Execute Stage 2 live collection across default competitors and print summary."""
    with DataCollectorPipeline() as pipeline:
        result = pipeline.collect_all()

    print("=== CompetitorIQ Stage 2 Live Data Collection ===")
    for report in result.reports:
        status = "OK" if not report.error else f"WARN ({report.error})"
        print(
            f"- [{report.competitor_name} | {report.source_type.upper()}] {report.source_name}: "
            f"collected={report.items_collected}, duplicates_skipped={report.duplicates_skipped}, "
            f"robots_blocked={report.robots_blocked} | {status}"
        )

    print(
        f"\nTotals: collected={result.total_collected}, "
        f"duplicates_skipped={result.total_duplicates_skipped}, "
        f"robots_blocked={result.total_robots_blocked}\n"
    )

    for idx, item in enumerate(result.items, start=1):
        pub_str = item.published_at.isoformat() if item.published_at else "unknown"
        preview = item.content[:140].replace("\n", " ") + ("..." if len(item.content) > 140 else "")
        print(f"{idx}. [{item.competitor_name} | {item.source_name}] {item.title}")
        print(f"   Published: {pub_str} (raw: {item.published_at_raw})")
        print(f"   Source URL: {item.source_url}")
        print(f"   Canonical URL: {item.canonical_url}")
        print(f"   SHA-256: {item.content_hash[:16]}...")
        print(f"   Content Preview: {preview}")

    return result


if __name__ == "__main__":
    run_live_collection()
