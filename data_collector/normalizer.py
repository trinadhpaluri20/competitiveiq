"""Normalization, canonical URL handling, date parsing, and SHA-256 deduplication."""

import calendar
import hashlib
import html
import json
import re
import unicodedata
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Iterable, Optional, Set, Tuple
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup
from dateutil import parser as dateutil_parser

from data_collector.models import CollectedItem

TRACKING_QUERY_PARAMS = frozenset(
    {
        "fbclid",
        "gclid",
        "dclid",
        "gbraid",
        "wbraid",
        "mc_cid",
        "mc_eid",
        "mkt_tok",
        "igshid",
        "ref",
        "ref_src",
        "source",
        "_hsenc",
        "_hsmi",
        "yclid",
    }
)

_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\ufeff]")
_HORIZONTAL_WS_RE = re.compile(r"[ \t\f\v]+")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")
_ALL_WS_RE = re.compile(r"\s+")

_ALWAYS_STRIP_TAGS = ("script", "style", "noscript", "svg", "template", "iframe")
_CHROME_TAGS = ("nav", "footer", "aside", "form", "button")
_BLOCK_TAGS = (
    "p",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "li",
    "blockquote",
    "pre",
    "tr",
    "div",
    "section",
    "article",
)
_CELL_TAGS = ("td", "th")

_PUBLISHED_META_KEYS = (
    "article:published_time",
    "og:published_time",
    "publish_date",
    "publish-date",
    "pubdate",
    "date",
    "dc.date",
    "dc.date.issued",
    "datepublished",
    "sailthru.date",
)


def canonicalize_url(url: str, base_url: Optional[str] = None) -> str:
    """Normalize a URL to a canonical http(s) representation, stripping tracking params."""
    raw = (url or "").strip()
    if not raw:
        raise ValueError("Cannot canonicalize an empty URL.")

    resolved = urljoin(base_url, raw) if base_url else raw
    parts = urlsplit(resolved)

    scheme = parts.scheme.lower()
    if scheme not in ("http", "https") or not parts.netloc:
        raise ValueError(f"Unsupported or incomplete URL: {resolved!r}")
    if parts.username is not None or parts.password is not None:
        raise ValueError(f"Embedded URL credentials are not allowed: {resolved!r}")

    hostname = (parts.hostname or "").lower()
    if not hostname:
        raise ValueError(f"Missing hostname in URL: {resolved!r}")

    port = parts.port
    default_port = 80 if scheme == "http" else 443
    host_str = f"[{hostname}]" if ":" in hostname else hostname
    netloc = f"{host_str}:{port}" if port and port != default_port else host_str

    path = re.sub(r"/{2,}", "/", parts.path or "/")
    if len(path) > 1 and path.endswith("/"):
        path = path[:-1]

    filtered_params = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in TRACKING_QUERY_PARAMS
    ]
    filtered_params.sort(key=lambda item: (item[0], item[1]))
    query = urlencode(filtered_params)

    return urlunsplit((scheme, netloc, path, query, ""))


def extract_canonical_url_from_soup(soup: BeautifulSoup, page_url: str) -> str:
    """Extract canonical URL from HTML <link rel='canonical'> or og:url with fallback."""
    candidates: list[str] = []

    for link in soup.find_all("link", href=True):
        rel = link.get("rel")
        rel_tokens = [rel.lower()] if isinstance(rel, str) else [str(r).lower() for r in (rel or [])]
        if "canonical" in rel_tokens:
            candidates.append(str(link["href"]))
            break

    for attr, key in (("property", "og:url"), ("name", "twitter:url")):
        meta = soup.find("meta", attrs={attr: key})
        if meta and meta.get("content"):
            candidates.append(str(meta["content"]))

    for candidate in candidates:
        try:
            return canonicalize_url(candidate, base_url=page_url)
        except ValueError:
            continue

    return canonicalize_url(page_url)


def normalize_text(text: str) -> str:
    """Normalize Unicode, whitespace, and line breaks in plain text."""
    if not text:
        return ""

    cleaned = html.unescape(text)
    cleaned = unicodedata.normalize("NFKC", cleaned)
    cleaned = _ZERO_WIDTH_RE.sub("", cleaned)
    cleaned = cleaned.replace("\xa0", " ").replace("\r\n", "\n").replace("\r", "\n")

    lines = [_HORIZONTAL_WS_RE.sub(" ", line).strip() for line in cleaned.split("\n")]
    joined = "\n".join(lines)
    joined = _MULTI_NEWLINE_RE.sub("\n\n", joined)
    return joined.strip()


def html_to_clean_text(raw_html: str, strip_chrome: bool = True) -> str:
    """Convert an HTML fragment or document into clean, readable plain text."""
    if not raw_html:
        return ""

    soup = BeautifulSoup(raw_html, "html.parser")
    for tag_name in _ALWAYS_STRIP_TAGS:
        for node in soup.find_all(tag_name):
            node.decompose()

    if strip_chrome:
        for tag_name in _CHROME_TAGS:
            for node in soup.find_all(tag_name):
                node.decompose()

    for br in soup.find_all("br"):
        br.replace_with("\n")

    for cell in soup.find_all(_CELL_TAGS):
        cell.append(" ")

    for block in soup.find_all(_BLOCK_TAGS):
        block.append("\n")

    raw_text = soup.get_text()
    return normalize_text(raw_text)


def _to_utc(dt: datetime) -> datetime:
    """Ensure a datetime object is timezone-aware in UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def parse_datetime_string(raw: Optional[str]) -> Optional[datetime]:
    """Parse ISO-8601, RFC 2822, or human-readable date strings into UTC datetime."""
    if not raw:
        return None
    text = normalize_text(str(raw))
    if not text:
        return None

    try:
        return _to_utc(parsedate_to_datetime(text))
    except (TypeError, ValueError):
        pass

    try:
        return _to_utc(datetime.fromisoformat(text))
    except ValueError:
        pass

    try:
        parsed = dateutil_parser.parse(text, fuzzy=False)
        return _to_utc(parsed)
    except (ValueError, TypeError, OverflowError):
        return None


def extract_feed_published_date(entry: Any) -> Tuple[Optional[datetime], Optional[str]]:
    """Extract normalized UTC publication date and raw string from a feedparser entry."""
    raw_str: Optional[str] = None
    for field in ("published", "updated", "pubDate", "dc_date", "created"):
        val = entry.get(field) if hasattr(entry, "get") else getattr(entry, field, None)
        if val:
            raw_str = normalize_text(str(val))
            break

    for struct_field in ("published_parsed", "updated_parsed", "created_parsed"):
        struct_val = (
            entry.get(struct_field)
            if hasattr(entry, "get")
            else getattr(entry, struct_field, None)
        )
        if struct_val is not None:
            try:
                ts = calendar.timegm(struct_val)
                return datetime.fromtimestamp(ts, tz=timezone.utc), raw_str
            except (TypeError, ValueError, OverflowError):
                continue

    if raw_str:
        return parse_datetime_string(raw_str), raw_str

    return None, None


def _find_jsonld_date(payload: Any) -> Optional[str]:
    """Recursively search JSON-LD payload for publication date fields."""
    if isinstance(payload, list):
        for item in payload:
            found = _find_jsonld_date(item)
            if found:
                return found
    elif isinstance(payload, dict):
        for key in ("datePublished", "dateCreated", "dateModified"):
            val = payload.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
        for val in payload.values():
            if isinstance(val, (dict, list)):
                found = _find_jsonld_date(val)
                if found:
                    return found
    return None


def extract_html_publication_date(soup: BeautifulSoup) -> Tuple[Optional[datetime], Optional[str]]:
    """Extract UTC publication date from HTML meta tags, JSON-LD, or <time> elements."""
    meta_by_key: dict[str, str] = {}
    for meta in soup.find_all("meta"):
        content = meta.get("content")
        if not content:
            continue
        for attr in ("property", "name", "itemprop"):
            attr_val = meta.get(attr)
            if attr_val:
                meta_by_key.setdefault(str(attr_val).strip().lower(), str(content).strip())

    for key in _PUBLISHED_META_KEYS:
        raw_val = meta_by_key.get(key)
        if raw_val:
            parsed = parse_datetime_string(raw_val)
            if parsed:
                return parsed, raw_val

    for script in soup.find_all("script", attrs={"type": re.compile(r"ld\+json", re.I)}):
        script_text = script.string or script.get_text()
        if not script_text:
            continue
        try:
            data = json.loads(script_text)
        except json.JSONDecodeError:
            continue
        raw_ld = _find_jsonld_date(data)
        if raw_ld:
            parsed = parse_datetime_string(raw_ld)
            if parsed:
                return parsed, raw_ld

    for time_el in soup.find_all("time"):
        for candidate in (time_el.get("datetime"), time_el.get_text(" ", strip=True)):
            if candidate:
                raw_cand = normalize_text(str(candidate))
                parsed = parse_datetime_string(raw_cand)
                if parsed:
                    return parsed, raw_cand

    return None, None


def compute_content_hash(title: str, content: str) -> str:
    """Compute a deterministic SHA-256 hex digest over normalized title and content."""
    norm_title = _ALL_WS_RE.sub(" ", normalize_text(title).lower()).strip()
    norm_content = _ALL_WS_RE.sub(" ", normalize_text(content).lower()).strip()
    payload = f"{norm_title}\n{norm_content}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


class DuplicateDetector:
    """Detects duplicate collected items by SHA-256 content hash and canonical URL."""

    def __init__(
        self,
        known_hashes: Optional[Iterable[str]] = None,
        known_urls: Optional[Iterable[str]] = None,
        deduplicate_by_url: bool = True,
    ) -> None:
        self.seen_hashes: Set[str] = set(known_hashes or ())
        self.seen_urls: Set[str] = set(known_urls or ())
        self.deduplicate_by_url = deduplicate_by_url

    @staticmethod
    def url_dedup_key(item: CollectedItem) -> str:
        """Build URL deduplication key, preserving RSS section anchor fragments."""
        if item.source_type == "rss":
            fragment = urlsplit(item.source_url).fragment.strip()
            if fragment:
                return f"{item.canonical_url}#{fragment}"
        return item.canonical_url

    def check_duplicate(self, item: CollectedItem) -> Optional[str]:
        """Return duplicate reason ('content_hash' or 'canonical_url') or None if unique."""
        if item.content_hash in self.seen_hashes:
            return "content_hash"
        if self.deduplicate_by_url and self.url_dedup_key(item) in self.seen_urls:
            return "canonical_url"
        return None

    def register(self, item: CollectedItem) -> None:
        """Record an item's SHA-256 content hash and URL key as seen."""
        self.seen_hashes.add(item.content_hash)
        if self.deduplicate_by_url:
            self.seen_urls.add(self.url_dedup_key(item))

    def check_and_register(self, item: CollectedItem) -> Optional[str]:
        """Return duplicate reason if already seen; otherwise register and return None."""
        reason = self.check_duplicate(item)
        if reason is not None:
            return reason
        self.register(item)
        return None
