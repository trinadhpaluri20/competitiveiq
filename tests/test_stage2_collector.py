"""Stage 2 unit tests for RSS parsing, webpage extraction, dates, deduplication, and politeness."""

from datetime import datetime, timezone
from typing import Dict

import pytest
import requests

from data_collector.http_client import (
    AccessRestrictedError,
    DomainRateLimiter,
    PoliteHttpClient,
    RobotsDisallowedError,
)
from data_collector.models import CollectedItem, CompetitorSource
from data_collector.normalizer import (
    DuplicateDetector,
    canonicalize_url,
    compute_content_hash,
    extract_html_publication_date,
    html_to_clean_text,
    normalize_text,
    parse_datetime_string,
)
from data_collector.pipeline import DataCollectorPipeline
from data_collector.rss_collector import parse_feed_content
from data_collector.webpage_collector import (
    WebpageCollector,
    extract_announcement_links,
    extract_item_from_html,
)
from bs4 import BeautifulSoup


def _fake_response(
    url: str,
    status_code: int = 200,
    text: str = "",
    headers: Dict[str, str] | None = None,
) -> requests.Response:
    resp = requests.Response()
    resp.url = url
    resp.status_code = status_code
    resp._content = text.encode("utf-8")
    resp.headers.update(headers or {"Content-Type": "text/html; charset=utf-8"})
    return resp


class _MockSession:
    """In-memory mock session mapping URLs to preset Response objects."""

    def __init__(self, responses: Dict[str, requests.Response]) -> None:
        self.responses = responses
        self.headers: Dict[str, str] = {}
        self.calls: list[tuple[str, object]] = []

    def get(self, url: str, timeout=None, allow_redirects=True) -> requests.Response:
        self.calls.append((url, timeout))
        if url in self.responses:
            return self.responses[url]
        return _fake_response(url, status_code=404, text="Not Found")

    def close(self) -> None:
        pass


# ---------------------------------------------------------------------------
# 1. URL Canonicalization & Text Normalization
# ---------------------------------------------------------------------------


def test_canonicalize_url_strips_tracking_ports_and_trailing_slashes():
    raw = "HTTPS://Example.COM:443/blog/launch-2026/?utm_source=x&b=2&utm_medium=email&a=1&fbclid=999#top"
    assert canonicalize_url(raw) == "https://example.com/blog/launch-2026?a=1&b=2"

    assert canonicalize_url("/changelog/item-1/", base_url="https://acme.test/changelog") == (
        "https://acme.test/changelog/item-1"
    )
    assert canonicalize_url("http://acme.test:80") == "http://acme.test/"
    assert canonicalize_url("http://acme.test:8080/feed/") == "http://acme.test:8080/feed"

    with pytest.raises(ValueError):
        canonicalize_url("javascript:alert(1)")


def test_html_to_clean_text_removes_scripts_nav_and_normalizes_whitespace():
    raw_html = """
    <html>
      <body>
        <nav><a href="/">Home</a><a href="/pricing">Pricing</a></nav>
        <script>console.log("ignore me");</script>
        <style>.x { color: red; }</style>
        <article>
          <h1>Launching&nbsp;Version&amp;nbsp;2.0</h1>
          <p>Faster   inference\u200b and <strong>lower latency</strong>.<br/>Available today.</p>
        </article>
        <footer>Copyright 2026</footer>
      </body>
    </html>
    """
    cleaned = html_to_clean_text(raw_html)
    assert "ignore me" not in cleaned
    assert "Pricing" not in cleaned
    assert "Copyright 2026" not in cleaned
    assert "Launching Version&nbsp;2.0" in cleaned or "Launching Version 2.0" in cleaned
    assert "Faster inference and lower latency." in cleaned
    assert "Available today." in cleaned
    assert normalize_text("  Hello \u200b\xa0 world \r\n\r\n\r\n line 2  ") == "Hello world\n\nline 2"


# ---------------------------------------------------------------------------
# 2. Publication Date Handling
# ---------------------------------------------------------------------------


def test_parse_datetime_string_supports_rfc2822_iso8601_and_human_dates():
    dt_rfc = parse_datetime_string("Wed, 16 Dec 2026 17:31:44 +0000")
    assert dt_rfc == datetime(2026, 12, 16, 17, 31, 44, tzinfo=timezone.utc)

    dt_iso = parse_datetime_string("2026-12-16T21:00:00.000Z")
    assert dt_iso == datetime(2026, 12, 16, 21, 0, 0, tzinfo=timezone.utc)

    dt_offset = parse_datetime_string("2026-12-16T00:00:00-07:00")
    assert dt_offset == datetime(2026, 12, 16, 7, 0, 0, tzinfo=timezone.utc)

    dt_human = parse_datetime_string("December 16, 2026")
    assert dt_human == datetime(2026, 12, 16, 0, 0, 0, tzinfo=timezone.utc)

    assert parse_datetime_string("not a date") is None


def test_extract_html_publication_date_priority_order():
    html_meta = """
    <html><head>
      <meta property="article:published_time" content="2026-12-15T10:30:00Z" />
    </head><body><time datetime="2026-12-01">Dec 1</time></body></html>
    """
    dt, raw = extract_html_publication_date(BeautifulSoup(html_meta, "html.parser"))
    assert dt == datetime(2026, 12, 15, 10, 30, tzinfo=timezone.utc)
    assert raw == "2026-12-15T10:30:00Z"

    html_jsonld = """
    <html><head>
      <script type="application/ld+json">
        {"@context": "https://schema.org", "@type": "BlogPosting", "datePublished": "2026-11-20T08:00:00+02:00"}
      </script>
    </head><body></body></html>
    """
    dt_ld, raw_ld = extract_html_publication_date(BeautifulSoup(html_jsonld, "html.parser"))
    assert dt_ld == datetime(2026, 11, 20, 6, 0, tzinfo=timezone.utc)
    assert raw_ld == "2026-11-20T08:00:00+02:00"

    html_time_text = '<html><body><time class="date">December 16, 2026</time></body></html>'
    dt_t, raw_t = extract_html_publication_date(BeautifulSoup(html_time_text, "html.parser"))
    assert dt_t == datetime(2026, 12, 16, 0, 0, tzinfo=timezone.utc)
    assert raw_t == "December 16, 2026"


# ---------------------------------------------------------------------------
# 3. RSS / Atom Parsing
# ---------------------------------------------------------------------------


def test_parse_rss2_and_atom_feeds():
    rss_xml = """<?xml version="1.0" encoding="UTF-8" ?>
    <rss version="2.0">
      <channel>
        <title>Acme News</title>
        <link>https://acme.example/blog</link>
        <item>
          <title>Acme Releases Realtime Sync</title>
          <link>https://acme.example/blog/realtime-sync/?utm_source=rss</link>
          <pubDate>Wed, 16 Dec 2026 14:00:00 GMT</pubDate>
          <author>Jane Doe</author>
          <category>Product</category>
          <description><![CDATA[<p>Realtime sync cuts latency by <b>40%</b>.</p>]]></description>
        </item>
      </channel>
    </rss>
    """
    rss_source = CompetitorSource(
        competitor_name="Acme",
        source_name="Acme RSS",
        source_type="rss",
        url="https://acme.example/rss.xml",
        max_items=5,
    )
    items, dups = parse_feed_content(rss_xml, rss_source)
    assert dups == 0
    assert len(items) == 1
    assert items[0].title == "Acme Releases Realtime Sync"
    assert items[0].canonical_url == "https://acme.example/blog/realtime-sync"
    assert items[0].published_at == datetime(2026, 12, 16, 14, 0, tzinfo=timezone.utc)
    assert items[0].published_at_raw == "Wed, 16 Dec 2026 14:00:00 GMT"
    assert "Realtime sync cuts latency by 40%." in items[0].content
    assert items[0].tags == ["Product"]
    assert len(items[0].content_hash) == 64

    atom_xml = """<?xml version="1.0" encoding="utf-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <title>Beta Changelog</title>
      <entry>
        <title>Beta SDK v3</title>
        <link href="https://beta.example/changelog/sdk-v3" />
        <updated>2026-12-16T21:00:00.000Z</updated>
        <content type="html">&lt;p&gt;SDK v3 adds streaming.&lt;/p&gt;</content>
      </entry>
    </feed>
    """
    atom_source = CompetitorSource(
        competitor_name="Beta",
        source_name="Beta Atom",
        source_type="rss",
        url="https://beta.example/atom",
        max_items=5,
    )
    atom_items, _ = parse_feed_content(atom_xml, atom_source)
    assert len(atom_items) == 1
    assert atom_items[0].canonical_url == "https://beta.example/changelog/sdk-v3"
    assert atom_items[0].published_at == datetime(2026, 12, 16, 21, 0, tzinfo=timezone.utc)
    assert atom_items[0].content == "SDK v3 adds streaming."


# ---------------------------------------------------------------------------
# 4. Webpage Extraction & Index Discovery
# ---------------------------------------------------------------------------


def test_extract_item_from_html_canonical_and_article_body():
    html_doc = """
    <html>
      <head>
        <title>Acme AI Launch | Acme</title>
        <link rel="canonical" href="https://acme.example/news/ai-launch/" />
        <meta property="article:published_time" content="2026-12-14T18:00:00Z" />
        <meta name="author" content="Acme Team" />
      </head>
      <body>
        <header><nav>Top Nav Link</nav></header>
        <article>
          <header>
            <h1>Acme Launches Enterprise AI Agents</h1>
          </header>
          <p>Today we are announcing enterprise governance for AI workflows.</p>
          <p>General availability starts immediately.</p>
        </article>
        <footer>Footer Links</footer>
      </body>
    </html>
    """
    source = CompetitorSource(
        competitor_name="Acme",
        source_name="Acme News",
        source_type="webpage",
        url="https://acme.example/news",
    )
    item = extract_item_from_html(
        html_doc,
        "https://acme.example/news/ai-launch/?utm_campaign=launch",
        source,
    )
    assert item.canonical_url == "https://acme.example/news/ai-launch"
    assert item.title == "Acme Launches Enterprise AI Agents"
    assert item.author == "Acme Team"
    assert item.published_at == datetime(2026, 12, 14, 18, 0, tzinfo=timezone.utc)
    assert "Top Nav Link" not in item.content
    assert "Footer Links" not in item.content
    assert "enterprise governance for AI workflows" in item.content


def test_webpage_collector_discovers_links_and_falls_back_to_card_date():
    index_html = """
    <html><body><main>
      <article>
        <time datetime="2026-12-10">Dec 10, 2026</time>
        <a href="/changelog/new-pricing?utm_source=index">New Pricing</a>
      </article>
      <article>
        <a href="/author/alice">Alice</a>
      </article>
    </main></body></html>
    """
    article_html = """
    <html><head><link rel="canonical" href="https://acme.example/changelog/new-pricing" /></head>
    <body><article><h1>New Tiered Pricing</h1><p>Updated enterprise tiers.</p></article></body></html>
    """
    links = extract_announcement_links(
        index_html,
        base_url="https://acme.example/changelog",
        link_selector="article a[href]",
        article_link_pattern=r"^https://acme\.example/changelog/[a-z0-9-]+$",
        max_links=5,
    )
    assert len(links) == 1
    assert links[0].canonical_url == "https://acme.example/changelog/new-pricing"
    assert links[0].fallback_published_at == datetime(2026, 12, 10, 0, 0, tzinfo=timezone.utc)

    session = _MockSession(
        {
            "https://acme.example/robots.txt": _fake_response(
                "https://acme.example/robots.txt", 200, "User-agent: *\nAllow: /\n"
            ),
            "https://acme.example/changelog": _fake_response(
                "https://acme.example/changelog", 200, index_html
            ),
            "https://acme.example/changelog/new-pricing?utm_source=index": _fake_response(
                "https://acme.example/changelog/new-pricing", 200, article_html
            ),
        }
    )
    client = PoliteHttpClient(session=session, rate_limit_seconds=0.0)
    collector = WebpageCollector(client)
    source = CompetitorSource(
        competitor_name="Acme",
        source_name="Acme Changelog",
        source_type="webpage",
        url="https://acme.example/changelog",
        link_selector="article a[href]",
        article_link_pattern=r"^https://acme\.example/changelog/[a-z0-9-]+",
        max_items=3,
    )
    items, report = collector.collect(source)
    assert report.items_collected == 1
    assert report.error is None
    assert items[0].canonical_url == "https://acme.example/changelog/new-pricing"
    assert items[0].published_at == datetime(2026, 12, 10, 0, 0, tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# 5. SHA-256 Duplicate Detection
# ---------------------------------------------------------------------------


def test_sha256_duplicate_detector_catches_content_and_url_duplicates():
    h1 = compute_content_hash("Pricing Update", "Starter plan is now $15/mo.")
    h2 = compute_content_hash("  pricing   update ", "Starter   plan is now   $15/mo.\n")
    assert h1 == h2
    assert len(h1) == 64

    item_original = CollectedItem(
        competitor_name="Acme",
        source_name="RSS",
        source_type="rss",
        source_url="https://acme.example/blog/pricing?utm_source=rss",
        canonical_url="https://acme.example/blog/pricing",
        title="Pricing Update",
        content="Starter plan is now $15/mo.",
        content_hash=h1,
    )
    item_same_content_diff_url = CollectedItem(
        competitor_name="Acme",
        source_name="Web",
        source_type="webpage",
        source_url="https://acme.example/press/pricing-update",
        canonical_url="https://acme.example/press/pricing-update",
        title="pricing update",
        content="Starter   plan is now $15/mo.",
        content_hash=h2,
    )
    item_same_url_diff_content = CollectedItem(
        competitor_name="Acme",
        source_name="Web",
        source_type="webpage",
        source_url="https://acme.example/blog/pricing/",
        canonical_url="https://acme.example/blog/pricing",
        title="Pricing Update (Edited)",
        content="Starter plan is now $15/mo plus 10 seats.",
        content_hash=compute_content_hash(
            "Pricing Update (Edited)", "Starter plan is now $15/mo plus 10 seats."
        ),
    )

    detector = DuplicateDetector()
    assert detector.check_and_register(item_original) is None
    assert detector.check_and_register(item_same_content_diff_url) == "content_hash"
    assert detector.check_and_register(item_same_url_diff_content) == "canonical_url"


# ---------------------------------------------------------------------------
# 6. Robots.txt Compliance, Rate Limiting & Access Restrictions
# ---------------------------------------------------------------------------


def test_robots_txt_disallowed_and_bot_protection_are_never_bypassed():
    session = _MockSession(
        {
            "https://blocked.example/robots.txt": _fake_response(
                "https://blocked.example/robots.txt",
                200,
                "User-agent: *\nDisallow: /private/\n",
            ),
            "https://blocked.example/public/news": _fake_response(
                "https://blocked.example/public/news",
                403,
                "Access Denied",
            ),
        }
    )
    client = PoliteHttpClient(session=session, rate_limit_seconds=0.0, timeout=5.0)

    with pytest.raises(RobotsDisallowedError):
        client.get("https://blocked.example/private/secret")

    with pytest.raises(AccessRestrictedError):
        client.get("https://blocked.example/public/news")


def test_domain_rate_limiter_respects_crawl_delay_and_timeout():
    current_time = [100.0]
    sleeps: list[float] = []

    def fake_clock() -> float:
        return current_time[0]

    def fake_sleep(sec: float) -> None:
        sleeps.append(sec)
        current_time[0] += sec

    limiter = DomainRateLimiter(
        default_delay_seconds=1.0,
        clock_fn=fake_clock,
        sleep_fn=fake_sleep,
    )
    assert limiter.wait_if_needed("example.com") == 0.0
    current_time[0] += 0.25
    slept = limiter.wait_if_needed("example.com", crawl_delay=2.0)
    assert slept == pytest.approx(1.75)
    assert sleeps == [pytest.approx(1.75)]


def test_pipeline_deduplicates_across_rss_and_webpage_sources():
    rss_xml = """<?xml version="1.0" encoding="UTF-8" ?>
    <rss version="2.0"><channel><title>Acme</title>
      <item>
        <title>Launch Post</title>
        <link>https://acme.example/blog/launch-post</link>
        <pubDate>Wed, 16 Dec 2026 12:00:00 GMT</pubDate>
        <description>Launch summary.</description>
      </item>
    </channel></rss>"""
    index_html = """
    <html><body><article>
      <a href="/blog/launch-post">Launch Post</a>
      <a href="/blog/second-post">Second Post</a>
    </article></body></html>"""
    second_html = """
    <html><head>
      <link rel="canonical" href="https://acme.example/blog/second-post" />
      <meta property="article:published_time" content="2026-12-17T09:00:00Z" />
    </head><body><article><h1>Second Post</h1><p>Second announcement body.</p></article></body></html>
    """
    session = _MockSession(
        {
            "https://acme.example/robots.txt": _fake_response(
                "https://acme.example/robots.txt", 200, "User-agent: *\nAllow: /\n"
            ),
            "https://acme.example/rss.xml": _fake_response(
                "https://acme.example/rss.xml", 200, rss_xml
            ),
            "https://acme.example/blog": _fake_response(
                "https://acme.example/blog", 200, index_html
            ),
            "https://acme.example/blog/second-post": _fake_response(
                "https://acme.example/blog/second-post", 200, second_html
            ),
        }
    )
    sources = [
        CompetitorSource(
            competitor_name="Acme",
            source_name="Acme RSS",
            source_type="rss",
            url="https://acme.example/rss.xml",
            max_items=5,
        ),
        CompetitorSource(
            competitor_name="Acme",
            source_name="Acme Blog",
            source_type="webpage",
            url="https://acme.example/blog",
            link_selector="article a[href]",
            article_link_pattern=r"^https://acme\.example/blog/[a-z0-9-]+$",
            max_items=5,
        ),
    ]
    client = PoliteHttpClient(session=session, rate_limit_seconds=0.0)
    with DataCollectorPipeline(http_client=client) as pipeline:
        result = pipeline.collect_all(sources)

    assert result.total_collected == 2
    assert result.total_duplicates_skipped == 1
    assert [item.canonical_url for item in result.items] == [
        "https://acme.example/blog/launch-post",
        "https://acme.example/blog/second-post",
    ]
    # Verify duplicate URL from RSS was skipped before making an extra HTTP fetch
    fetched_urls = [url for url, _ in session.calls]
    assert "https://acme.example/blog/launch-post" not in fetched_urls


def test_default_sources_cover_ai_competitors_and_lazy_package_export():
    from data_collector import DataCollectorPipeline as ExportedPipeline
    from data_collector import get_default_competitor_sources

    sources = get_default_competitor_sources()
    competitors = {s.competitor_name for s in sources}
    source_types = {s.source_type for s in sources}

    assert ExportedPipeline is DataCollectorPipeline
    assert competitors == {"OpenAI", "Google / Google DeepMind", "Anthropic"}
    assert source_types == {"rss", "webpage"}
    for src in sources:
        assert canonicalize_url(src.url).startswith("https://")
        assert src.source_type in ("rss", "webpage")

    for comp in competitors:
        comp_types = {s.source_type for s in sources if s.competitor_name == comp}
        assert comp_types == {"rss", "webpage"}


def test_rss_fragment_anchors_do_not_false_collide_in_duplicate_detector():
    feed_xml = """<?xml version="1.0" encoding="utf-8"?>
    <rss version="2.0"><channel><title>Claude Release Notes</title>
      <item>
        <title>Release Notes Dec 16</title>
        <link>https://platform.claude.com/docs/en/release-notes/overview#feature-one</link>
        <pubDate>Wed, 16 Dec 2026 00:00:00 GMT</pubDate>
        <description>Feature one launched.</description>
      </item>
      <item>
        <title>Release Notes Dec 16</title>
        <link>https://platform.claude.com/docs/en/release-notes/overview#feature-two</link>
        <pubDate>Wed, 16 Dec 2026 00:00:00 GMT</pubDate>
        <description>Feature two launched.</description>
      </item>
    </channel></rss>"""
    source = CompetitorSource(
        competitor_name="Anthropic",
        source_name="Claude Release Notes",
        source_type="rss",
        url="https://platform.claude.com/docs/en/release-notes/feed.xml",
        max_items=5,
    )
    detector = DuplicateDetector()
    items, dups = parse_feed_content(feed_xml, source, deduplicator=detector)
    assert dups == 0
    assert len(items) == 2
    assert items[0].canonical_url == "https://platform.claude.com/docs/en/release-notes/overview"

    items_again, dups_again = parse_feed_content(feed_xml, source, deduplicator=detector)
    assert len(items_again) == 0
    assert dups_again == 2


def test_extract_item_prefers_main_over_small_related_article_cards():
    body_text = " ".join(["Detailed research findings on frontier AI safety."] * 15)
    html_doc = f"""
    <html><body>
      <main>
        <h1>Main Research Paper</h1>
        <p>{body_text}</p>
        <section>
          <article>Related One</article>
          <article>Related Two</article>
        </section>
      </main>
    </body></html>
    """
    source = CompetitorSource(
        competitor_name="Google / Google DeepMind",
        source_name="DeepMind Blog",
        source_type="webpage",
        url="https://deepmind.google/blog/",
    )
    item = extract_item_from_html(html_doc, "https://deepmind.google/blog/main-paper", source)
    assert "Detailed research findings on frontier AI safety." in item.content
    assert len(item.content) > 500


def test_extract_announcement_links_handles_div_cards_without_outer_date_leakage():
    index_html = """
    <html><body><main>
      <article>
        <div class="card">
          <a href="/index/model-a">Model A</a>
          <time datetime="2026-12-11T19:00:00Z">Dec 11, 2026</time>
        </div>
        <div class="card">
          <a href="/index/model-b">Model B</a>
          <time datetime="2026-12-10T08:00:00Z">Dec 10, 2026</time>
        </div>
      </article>
    </main></body></html>
    """
    links = extract_announcement_links(
        index_html,
        base_url="https://openai.com/research/index/",
        link_selector='a[href*="/index/"]',
        article_link_pattern=r"^https://openai\.com/index/[a-z0-9-]+$",
        max_links=5,
    )
    assert len(links) == 2
    assert links[0].fallback_published_at == datetime(2026, 12, 11, 19, 0, tzinfo=timezone.utc)
    assert links[1].fallback_published_at == datetime(2026, 12, 10, 8, 0, tzinfo=timezone.utc)


def test_webpage_collector_decodes_utf8_bytes_without_charset_header():
    html_bytes = (
        '<html><head><meta charset="utf-8"></head>'
        "<body><article><h1>Launch • Update</h1><p>Faster — smarter’s better.</p></article></body></html>"
    )
    session = _MockSession(
        {
            "https://utf8.example/robots.txt": _fake_response(
                "https://utf8.example/robots.txt", 200, "User-agent: *\nAllow: /\n"
            ),
            "https://utf8.example/news": _fake_response(
                "https://utf8.example/news",
                200,
                html_bytes,
                headers={"Content-Type": "text/html"},
            ),
        }
    )
    client = PoliteHttpClient(session=session, rate_limit_seconds=0.0)
    collector = WebpageCollector(client)
    source = CompetitorSource(
        competitor_name="Utf8Co",
        source_name="News",
        source_type="webpage",
        url="https://utf8.example/news",
    )
    items, report = collector.collect(source)
    assert report.items_collected == 1
    assert "•" in items[0].title
    assert "â€¢" not in items[0].title
    assert "—" in items[0].content
