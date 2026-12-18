"""Default official public RSS/Atom feeds and announcement pages for AI competitors."""

from typing import List

from data_collector.models import CompetitorSource


def get_default_competitor_sources() -> List[CompetitorSource]:
    """Return verified official public sources for OpenAI, Google / Google DeepMind, and Anthropic."""
    return [
        # Competitor 1: OpenAI
        CompetitorSource(
            competitor_name="OpenAI",
            source_name="OpenAI News RSS",
            source_type="rss",
            url="https://openai.com/news/rss.xml",
            max_items=3,
        ),
        CompetitorSource(
            competitor_name="OpenAI",
            source_name="OpenAI Research Index",
            source_type="webpage",
            url="https://openai.com/research/index/",
            max_items=3,
            link_selector='a[href*="/index/"]',
            article_link_pattern=r"^https://openai\.com/index/[a-z0-9-]+/?$",
        ),
        # Competitor 2: Google / Google DeepMind
        CompetitorSource(
            competitor_name="Google / Google DeepMind",
            source_name="Google DeepMind Blog RSS",
            source_type="rss",
            url="https://deepmind.google/blog/rss.xml",
            max_items=3,
        ),
        CompetitorSource(
            competitor_name="Google / Google DeepMind",
            source_name="Google AI Blog RSS",
            source_type="rss",
            url="https://blog.google/innovation-and-ai/technology/ai/rss/",
            max_items=3,
        ),
        CompetitorSource(
            competitor_name="Google / Google DeepMind",
            source_name="Google DeepMind Blog",
            source_type="webpage",
            url="https://deepmind.google/blog/",
            max_items=3,
            link_selector='article a[href*="/blog/"]',
            article_link_pattern=r"^https://deepmind\.google/blog/[a-z0-9-]+/?$",
        ),
        # Competitor 3: Anthropic
        CompetitorSource(
            competitor_name="Anthropic",
            source_name="Claude Platform Release Notes RSS",
            source_type="rss",
            url="https://platform.claude.com/docs/en/release-notes/feed.xml",
            max_items=3,
        ),
        CompetitorSource(
            competitor_name="Anthropic",
            source_name="Anthropic News",
            source_type="webpage",
            url="https://www.anthropic.com/news",
            max_items=3,
            link_selector='a[href^="/news/"], a[href^="https://www.anthropic.com/news/"]',
            article_link_pattern=(
                r"^https://www\.anthropic\.com/news/"
                r"(?!announcements$|features$|policy$|product$|research$|security$|company$|partnerships$|safeguards$)"
                r"[a-z0-9-]+/?$"
            ),
        ),
        CompetitorSource(
            competitor_name="Anthropic",
            source_name="Anthropic Research",
            source_type="webpage",
            url="https://www.anthropic.com/research",
            max_items=3,
            link_selector='article a[href^="/research/"], main a[href^="/research/"]',
            article_link_pattern=r"^https://www\.anthropic\.com/research/(?!team/)[a-z0-9-]+/?$",
        ),
    ]
