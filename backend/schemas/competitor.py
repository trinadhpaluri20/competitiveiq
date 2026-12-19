"""Pydantic request and response schemas for competitor and source endpoints."""

from datetime import datetime
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from data_collector.models import SourceType
from data_collector.normalizer import canonicalize_url
from data_collector.url_security import validate_public_http_url


def _validate_optional_http_url(v: Optional[str]) -> Optional[str]:
    if v is None:
        return None
    cleaned = v.strip()
    if not cleaned:
        return None
    validate_public_http_url(cleaned, resolve_dns=True)
    canonicalize_url(cleaned)
    return cleaned


class SourceCreate(BaseModel):
    """Input schema for associating a public source with a competitor."""

    source_name: str = Field(..., min_length=1, max_length=200)
    source_type: SourceType
    url: str = Field(..., min_length=1, max_length=700)
    max_items: int = Field(default=5, ge=1, le=50)
    link_selector: Optional[str] = Field(default=None, max_length=300)
    article_link_pattern: Optional[str] = Field(default=None, max_length=500)
    is_active: bool = True

    @field_validator("source_name")
    @classmethod
    def _clean_source_name(cls, v: str) -> str:
        cleaned = " ".join(v.strip().split())
        if not cleaned:
            raise ValueError("source_name must not be empty")
        return cleaned

    @field_validator("url")
    @classmethod
    def _validate_http_url(cls, v: str) -> str:
        cleaned = v.strip()
        validate_public_http_url(cleaned, resolve_dns=True)
        canonicalize_url(cleaned)
        return cleaned


class SourceUpdate(BaseModel):
    """Input schema for updating or toggling a configured source."""

    source_name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    source_type: Optional[SourceType] = None
    url: Optional[str] = Field(default=None, min_length=1, max_length=700)
    max_items: Optional[int] = Field(default=None, ge=1, le=50)
    link_selector: Optional[str] = Field(default=None, max_length=300)
    article_link_pattern: Optional[str] = Field(default=None, max_length=500)
    is_active: Optional[bool] = None

    @field_validator("source_name")
    @classmethod
    def _clean_opt_source_name(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = " ".join(v.strip().split())
        if not cleaned:
            raise ValueError("source_name must not be empty")
        return cleaned

    @field_validator("url")
    @classmethod
    def _validate_opt_http_url(cls, v: Optional[str]) -> Optional[str]:
        return _validate_optional_http_url(v)


class SourceOut(BaseModel):
    """Serialized public source record."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    competitor_id: int
    source_name: str
    source_type: str
    url: str
    canonical_url: str
    max_items: int
    link_selector: Optional[str] = None
    article_link_pattern: Optional[str] = None
    is_active: bool
    last_collected_at: Optional[datetime] = None
    last_status: Optional[str] = None
    last_error: Optional[str] = None
    last_items_collected: int = 0
    created_at: datetime
    updated_at: datetime


class SourceDeleteOut(BaseModel):
    """Outcome of removing a competitor source while preserving collected intelligence."""

    id: int
    competitor_id: int
    source_name: str
    deleted: bool
    preserved_content_count: int = 0
    message: str


class CompetitorCreate(BaseModel):
    """Input schema for creating a new competitor and optional initial sources."""

    name: str = Field(..., min_length=1, max_length=150)
    website_url: Optional[str] = Field(default=None, max_length=500)
    logo_url: Optional[str] = Field(default=None, max_length=500)
    description: Optional[str] = Field(default=None, max_length=2000)
    industry: Optional[str] = Field(default="Artificial Intelligence", max_length=150)
    is_active: bool = True
    sources: List[SourceCreate] = Field(default_factory=list, max_length=20)

    @field_validator("name")
    @classmethod
    def _clean_name(cls, v: str) -> str:
        cleaned = " ".join(v.strip().split())
        if not cleaned:
            raise ValueError("Competitor name must not be empty")
        return cleaned

    @field_validator("website_url", "logo_url")
    @classmethod
    def _validate_urls(cls, v: Optional[str]) -> Optional[str]:
        return _validate_optional_http_url(v)


class CompetitorUpdate(BaseModel):
    """Input schema for updating competitor details."""

    name: Optional[str] = Field(default=None, min_length=1, max_length=150)
    website_url: Optional[str] = Field(default=None, max_length=500)
    logo_url: Optional[str] = Field(default=None, max_length=500)
    description: Optional[str] = Field(default=None, max_length=2000)
    industry: Optional[str] = Field(default=None, max_length=150)
    is_active: Optional[bool] = None

    @field_validator("name")
    @classmethod
    def _clean_opt_name(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = " ".join(v.strip().split())
        if not cleaned:
            raise ValueError("Competitor name must not be empty")
        return cleaned

    @field_validator("website_url", "logo_url")
    @classmethod
    def _validate_opt_urls(cls, v: Optional[str]) -> Optional[str]:
        return _validate_optional_http_url(v)


class CompetitorOut(BaseModel):
    """Competitor summary with source, announcement, event, and monitoring metadata."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    slug: str
    website_url: Optional[str] = None
    logo_url: Optional[str] = None
    description: Optional[str] = None
    industry: Optional[str] = None
    is_active: bool
    monitoring_status: str = "never_run"
    source_count: int = 0
    collected_count: int = 0
    event_count: int = 0
    latest_activity_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class CollectedContentBriefOut(BaseModel):
    """Compact collected announcement view used inside competitor detail responses."""

    id: int
    source_id: Optional[int] = None
    source_type: str
    title: str
    summary: Optional[str] = None
    source_url: str
    published_at: Optional[datetime] = None
    collected_at: datetime
    processing_status: str


class CompetitorEventBriefOut(BaseModel):
    """Compact competitor event view used inside competitor detail responses."""

    id: int
    title: str
    summary: str
    category: str
    importance: str
    confidence: str
    source_url: str
    published_at: Optional[datetime] = None
    collected_at: datetime
    hindsight_status: str


class CompetitorDetailOut(CompetitorOut):
    """Detailed competitor view including sources, announcements, events, and historical activity."""

    sources: List[SourceOut] = Field(default_factory=list)
    recent_announcements: List[CollectedContentBriefOut] = Field(default_factory=list)
    recent_events: List[CompetitorEventBriefOut] = Field(default_factory=list)
    category_counts: Dict[str, int] = Field(default_factory=dict)
    importance_counts: Dict[str, int] = Field(default_factory=dict)


class CompetitorDeleteOut(BaseModel):
    """Safe deletion or archival outcome for a competitor."""

    id: int
    name: str
    action: Literal["deleted", "archived"]
    deleted: bool
    archived: bool
    preserved_content_count: int = 0
    preserved_event_count: int = 0
    preserved_report_count: int = 0
    message: str
