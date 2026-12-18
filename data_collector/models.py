"""Pydantic data models for the Stage 2 public source data collector."""

from datetime import datetime, timezone
from typing import List, Literal, Optional

from pydantic import BaseModel, Field

SourceType = Literal["rss", "webpage"]


class CompetitorSource(BaseModel):
    """Configuration for an official public competitor feed or announcement page."""

    competitor_name: str = Field(..., min_length=1)
    source_name: str = Field(..., min_length=1)
    source_type: SourceType
    url: str = Field(..., min_length=1)
    max_items: int = Field(default=5, ge=1, le=100)
    link_selector: Optional[str] = None
    article_link_pattern: Optional[str] = None


class CollectedItem(BaseModel):
    """Normalized, deduplicated announcement item collected from a public source."""

    competitor_name: str
    source_name: str
    source_type: SourceType
    source_url: str
    canonical_url: str
    title: str
    content: str
    summary: Optional[str] = None
    published_at: Optional[datetime] = None
    published_at_raw: Optional[str] = None
    content_hash: str = Field(..., min_length=64, max_length=64)
    collected_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    author: Optional[str] = None
    tags: List[str] = Field(default_factory=list)


class SourceCollectionReport(BaseModel):
    """Execution outcome summary for a single configured competitor source."""

    competitor_name: str
    source_name: str
    source_type: SourceType
    source_url: str
    items_collected: int = 0
    duplicates_skipped: int = 0
    robots_blocked: int = 0
    error: Optional[str] = None


class CollectionResult(BaseModel):
    """Aggregated result across all collected competitor sources."""

    items: List[CollectedItem] = Field(default_factory=list)
    reports: List[SourceCollectionReport] = Field(default_factory=list)
    total_collected: int = 0
    total_duplicates_skipped: int = 0
    total_robots_blocked: int = 0
