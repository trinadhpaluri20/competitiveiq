"""RSS and Atom feed collector built on feedparser and PoliteHttpClient."""

from typing import Any, List, Optional, Tuple
from urllib.parse import urljoin

import feedparser

from data_collector.http_client import (
    AccessRestrictedError,
    CollectorHttpError,
    PoliteHttpClient,
    RobotsDisallowedError,
)
from data_collector.models import CollectedItem, CompetitorSource, SourceCollectionReport
from data_collector.normalizer import (
    DuplicateDetector,
    canonicalize_url,
    compute_content_hash,
    extract_feed_published_date,
    html_to_clean_text,
    normalize_text,
)


def _extract_entry_body(entry: Any) -> Tuple[str, Optional[str]]:
    """Extract cleaned body text and optional summary from a feedparser entry."""
    raw_content = ""
    content_list = entry.get("content") if hasattr(entry, "get") else getattr(entry, "content", None)
    if isinstance(content_list, list) and content_list:
        first = content_list[0]
        if isinstance(first, dict):
            raw_content = str(first.get("value") or "")
        else:
            raw_content = str(getattr(first, "value", "") or "")

    raw_summary = str(
        (entry.get("summary") if hasattr(entry, "get") else getattr(entry, "summary", None))
        or (
            entry.get("description")
            if hasattr(entry, "get")
            else getattr(entry, "description", None)
        )
        or ""
    )

    clean_summary = html_to_clean_text(raw_summary, strip_chrome=True) if raw_summary else None
    clean_content = html_to_clean_text(raw_content, strip_chrome=True) if raw_content else ""

    if not clean_content and clean_summary:
        clean_content = clean_summary
    if clean_summary == "":
        clean_summary = None

    return clean_content, clean_summary


def _extract_entry_tags(entry: Any) -> List[str]:
    """Extract unique normalized tag strings from a feedparser entry."""
    raw_tags = entry.get("tags") if hasattr(entry, "get") else getattr(entry, "tags", None)
    if not raw_tags:
        return []

    tags: List[str] = []
    for tag_obj in raw_tags:
        term = (
            tag_obj.get("term")
            if isinstance(tag_obj, dict)
            else getattr(tag_obj, "term", None)
        )
        cleaned = normalize_text(str(term or ""))
        if cleaned and cleaned not in tags:
            tags.append(cleaned)
    return tags


def parse_feed_content(
    feed_payload: bytes | str,
    source: CompetitorSource,
    deduplicator: Optional[DuplicateDetector] = None,
) -> Tuple[List[CollectedItem], int]:
    """Parse RSS/Atom payload into normalized, deduplicated CollectedItem records."""
    parsed = feedparser.parse(feed_payload)
    entries = list(getattr(parsed, "entries", []) or [])

    if getattr(parsed, "bozo", False) and not entries:
        bozo_exc = getattr(parsed, "bozo_exception", "Malformed feed")
        raise ValueError(f"Failed to parse feed {source.url}: {bozo_exc}")

    items: List[CollectedItem] = []
    duplicates_skipped = 0

    for entry in entries[: source.max_items]:
        raw_link = (
            entry.get("link") if hasattr(entry, "get") else getattr(entry, "link", None)
        ) or source.url
        source_url = urljoin(source.url, str(raw_link).strip())
        canonical_url = canonicalize_url(source_url)

        raw_title = (
            entry.get("title") if hasattr(entry, "get") else getattr(entry, "title", None)
        ) or ""
        title = html_to_clean_text(str(raw_title), strip_chrome=False) or canonical_url

        content, summary = _extract_entry_body(entry)
        if not content:
            content = title

        published_at, published_at_raw = extract_feed_published_date(entry)
        author_raw = (
            entry.get("author") if hasattr(entry, "get") else getattr(entry, "author", None)
        )
        author = normalize_text(str(author_raw)) or None if author_raw else None
        tags = _extract_entry_tags(entry)
        content_hash = compute_content_hash(title, content)

        item = CollectedItem(
            competitor_name=source.competitor_name,
            source_name=source.source_name,
            source_type="rss",
            source_url=source_url,
            canonical_url=canonical_url,
            title=title,
            content=content,
            summary=summary,
            published_at=published_at,
            published_at_raw=published_at_raw,
            content_hash=content_hash,
            author=author,
            tags=tags,
        )

        if deduplicator is not None and deduplicator.check_and_register(item) is not None:
            duplicates_skipped += 1
            continue

        items.append(item)

    return items, duplicates_skipped


class RSSCollector:
    """Collects competitor announcements from public RSS and Atom feeds."""

    def __init__(self, http_client: PoliteHttpClient) -> None:
        self.http_client = http_client

    def collect(
        self,
        source: CompetitorSource,
        deduplicator: Optional[DuplicateDetector] = None,
    ) -> Tuple[List[CollectedItem], SourceCollectionReport]:
        """Fetch and parse an RSS/Atom CompetitorSource politely."""
        report = SourceCollectionReport(
            competitor_name=source.competitor_name,
            source_name=source.source_name,
            source_type="rss",
            source_url=source.url,
        )
        try:
            resp = self.http_client.get(source.url)
            items, dup_count = parse_feed_content(
                resp.content, source, deduplicator=deduplicator
            )
            report.items_collected = len(items)
            report.duplicates_skipped = dup_count
            return items, report
        except RobotsDisallowedError as exc:
            report.robots_blocked = 1
            report.error = str(exc)
            return [], report
        except (AccessRestrictedError, CollectorHttpError, ValueError) as exc:
            report.error = str(exc)
            return [], report
