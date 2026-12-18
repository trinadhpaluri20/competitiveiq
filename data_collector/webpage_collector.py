"""Public webpage collector built on BeautifulSoup and PoliteHttpClient."""

import re
from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional, Tuple
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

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
    extract_canonical_url_from_soup,
    extract_html_publication_date,
    html_to_clean_text,
    normalize_text,
)


@dataclass
class DiscoveredAnnouncementLink:
    """Candidate announcement URL discovered on an index page with optional card date."""

    url: str
    canonical_url: str
    fallback_published_at: Optional[datetime] = None
    fallback_published_raw: Optional[str] = None


def _select_main_container(soup: BeautifulSoup) -> Tag | BeautifulSoup:
    """Locate the primary content container (<article>, <main>, or <body>)."""
    main_tag = soup.find("main") or soup.find(attrs={"role": "main"})
    main_len = len(main_tag.get_text(" ", strip=True)) if main_tag is not None else 0

    articles = soup.find_all("article")
    if len(articles) == 1:
        art_len = len(articles[0].get_text(" ", strip=True))
        if main_tag is not None and art_len < 200 and main_len >= art_len * 3:
            return main_tag
        return articles[0]
    if len(articles) > 1:
        best_article = max(articles, key=lambda node: len(node.get_text(" ", strip=True)))
        best_len = len(best_article.get_text(" ", strip=True))
        if main_tag is not None and main_len > best_len * 2:
            return main_tag
        return best_article

    if main_tag is not None:
        return main_tag

    return soup.body or soup


def _extract_title(soup: BeautifulSoup, container: Tag | BeautifulSoup, fallback_url: str) -> str:
    """Extract clean article/page title from og:title, h1, or <title>."""
    for attr, key in (("property", "og:title"), ("name", "twitter:title")):
        meta = soup.find("meta", attrs={attr: key})
        if meta and meta.get("content"):
            cleaned = normalize_text(str(meta["content"]))
            if cleaned:
                return cleaned

    h1 = container.find("h1") or soup.find("h1")
    if h1 is not None:
        cleaned = normalize_text(h1.get_text(" ", strip=True))
        if cleaned:
            return cleaned

    if soup.title is not None:
        cleaned = normalize_text(soup.title.get_text(" ", strip=True))
        if cleaned:
            return cleaned

    return fallback_url


def _extract_author(soup: BeautifulSoup) -> Optional[str]:
    """Extract optional author name from meta tags or rel='author' links."""
    meta = soup.find("meta", attrs={"name": "author"})
    if meta and meta.get("content"):
        cleaned = normalize_text(str(meta["content"]))
        if cleaned:
            return cleaned

    rel_author = soup.find(attrs={"rel": "author"})
    if rel_author is not None:
        cleaned = normalize_text(rel_author.get_text(" ", strip=True))
        if cleaned:
            return cleaned

    return None


def extract_item_from_html(
    html_payload: bytes | str,
    page_url: str,
    source: CompetitorSource,
    fallback_published_at: Optional[datetime] = None,
    fallback_published_raw: Optional[str] = None,
) -> CollectedItem:
    """Parse a public HTML page into a normalized CollectedItem."""
    soup = BeautifulSoup(html_payload, "html.parser")
    canonical_url = extract_canonical_url_from_soup(soup, page_url)
    published_at, published_at_raw = extract_html_publication_date(soup)
    if published_at is None and fallback_published_at is not None:
        published_at = fallback_published_at
        published_at_raw = fallback_published_raw

    container = _select_main_container(soup)
    title = _extract_title(soup, container, canonical_url)
    author = _extract_author(soup)

    # Strip page-level <header> when falling back to <body>; preserve <article> headers.
    container_copy = BeautifulSoup(str(container), "html.parser")
    if getattr(container, "name", None) in ("body", "[document]", None):
        for hdr in container_copy.find_all("header"):
            hdr.decompose()

    clean_content = html_to_clean_text(str(container_copy), strip_chrome=True)
    meta_desc = soup.find("meta", attrs={"name": "description"}) or soup.find(
        "meta", attrs={"property": "og:description"}
    )
    summary = (
        normalize_text(str(meta_desc["content"]))
        if meta_desc and meta_desc.get("content")
        else None
    )

    if not clean_content:
        clean_content = summary or title

    content_hash = compute_content_hash(title, clean_content)
    return CollectedItem(
        competitor_name=source.competitor_name,
        source_name=source.source_name,
        source_type="webpage",
        source_url=page_url,
        canonical_url=canonical_url,
        title=title,
        content=clean_content,
        summary=summary or None,
        published_at=published_at,
        published_at_raw=published_at_raw,
        content_hash=content_hash,
        author=author,
    )


def _extract_card_date(anchor: Tag) -> Tuple[Optional[datetime], Optional[str]]:
    """Extract a card-level date near an anchor without picking page-wide container dates."""
    for candidate in (anchor.find_parent("article"), anchor.find_parent("li")):
        if candidate is not None and len(candidate.find_all("time")) <= 1:
            dt, raw = extract_html_publication_date(candidate)
            if dt is not None:
                return dt, raw

    node: Optional[Tag] = anchor
    for _ in range(4):
        if node is None or node.name in ("body", "main", "section", "ul", "ol", "[document]"):
            break
        times = node.find_all("time")
        if len(times) == 1:
            dt, raw = extract_html_publication_date(node)
            if dt is not None:
                return dt, raw
        elif len(times) > 1:
            break
        node = node.parent

    return None, None


def extract_announcement_links(
    html_payload: bytes | str,
    base_url: str,
    link_selector: Optional[str] = None,
    article_link_pattern: Optional[str] = None,
    max_links: int = 10,
) -> List[DiscoveredAnnouncementLink]:
    """Discover unique public announcement URLs from an index/changelog webpage."""
    soup = BeautifulSoup(html_payload, "html.parser")
    pattern = re.compile(article_link_pattern) if article_link_pattern else None

    if link_selector:
        candidates = soup.select(link_selector)
    else:
        candidates = soup.select("article a[href], main a[href]") or soup.find_all("a", href=True)

    discovered: List[DiscoveredAnnouncementLink] = []
    seen_canonical: set[str] = set()
    base_canonical = canonicalize_url(base_url)

    for anchor in candidates:
        href = anchor.get("href")
        if not href:
            continue

        abs_url = urljoin(base_url, str(href).strip()).split("#", 1)[0]
        try:
            canon = canonicalize_url(abs_url)
        except ValueError:
            continue

        if pattern is not None and not pattern.search(canon):
            continue

        if canon == base_canonical or canon in seen_canonical:
            continue

        seen_canonical.add(canon)
        card_dt, card_raw = _extract_card_date(anchor)

        discovered.append(
            DiscoveredAnnouncementLink(
                url=abs_url,
                canonical_url=canon,
                fallback_published_at=card_dt,
                fallback_published_raw=card_raw,
            )
        )
        if len(discovered) >= max_links:
            break

    return discovered


class WebpageCollector:
    """Collects competitor announcements from public HTML pages and indexes."""

    def __init__(self, http_client: PoliteHttpClient) -> None:
        self.http_client = http_client

    def collect(
        self,
        source: CompetitorSource,
        deduplicator: Optional[DuplicateDetector] = None,
    ) -> Tuple[List[CollectedItem], SourceCollectionReport]:
        """Fetch an announcement index or article webpage politely and extract items."""
        report = SourceCollectionReport(
            competitor_name=source.competitor_name,
            source_name=source.source_name,
            source_type="webpage",
            source_url=source.url,
        )

        try:
            index_resp = self.http_client.get(source.url)
        except RobotsDisallowedError as exc:
            report.robots_blocked = 1
            report.error = str(exc)
            return [], report
        except (AccessRestrictedError, CollectorHttpError) as exc:
            report.error = str(exc)
            return [], report

        page_url = index_resp.url or source.url
        if not source.link_selector and not source.article_link_pattern:
            item = extract_item_from_html(index_resp.content, page_url, source)
            if deduplicator is not None and deduplicator.check_and_register(item) is not None:
                report.duplicates_skipped = 1
                return [], report
            report.items_collected = 1
            return [item], report

        links = extract_announcement_links(
            index_resp.content,
            base_url=page_url,
            link_selector=source.link_selector,
            article_link_pattern=source.article_link_pattern,
            max_links=source.max_items,
        )

        items: List[CollectedItem] = []
        for link in links:
            if (
                deduplicator is not None
                and deduplicator.deduplicate_by_url
                and link.canonical_url in deduplicator.seen_urls
            ):
                report.duplicates_skipped += 1
                continue

            try:
                article_resp = self.http_client.get(link.url)
            except RobotsDisallowedError:
                report.robots_blocked += 1
                continue
            except (AccessRestrictedError, CollectorHttpError) as exc:
                if report.error is None:
                    report.error = str(exc)
                continue

            item = extract_item_from_html(
                article_resp.content,
                article_resp.url or link.url,
                source,
                fallback_published_at=link.fallback_published_at,
                fallback_published_raw=link.fallback_published_raw,
            )

            if deduplicator is not None and deduplicator.check_and_register(item) is not None:
                report.duplicates_skipped += 1
                continue

            items.append(item)

        report.items_collected = len(items)
        return items, report
