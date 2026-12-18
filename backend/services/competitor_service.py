"""Business logic and MySQL persistence for competitors and public sources."""

import re
from datetime import datetime, timezone
from typing import Dict, List, Optional

from sqlalchemy import case, func, select, update
from sqlalchemy.orm import Session

from backend.models import CollectedContent, Competitor, CompetitorEvent, Notification, Report, Source
from backend.schemas.competitor import (
    CollectedContentBriefOut,
    CompetitorCreate,
    CompetitorDeleteOut,
    CompetitorDetailOut,
    CompetitorEventBriefOut,
    CompetitorOut,
    CompetitorUpdate,
    SourceCreate,
    SourceDeleteOut,
    SourceOut,
    SourceUpdate,
)
from backend.services.intelligence_service import ensure_utc
from data_collector.normalizer import canonicalize_url
from data_collector.sources import get_default_competitor_sources


class CompetitorNotFoundError(Exception):
    """Raised when a requested competitor ID does not exist."""


class SourceNotFoundError(Exception):
    """Raised when a requested source ID does not exist for a competitor."""


class DuplicateCompetitorError(Exception):
    """Raised when creating or renaming a competitor conflicts with an existing one."""


class DuplicateSourceError(Exception):
    """Raised when a source URL conflicts with another source."""


class CompetitorConflictError(Exception):
    """Raised when strict deletion is blocked by historical intelligence records."""


_DEFAULT_COMPETITOR_METADATA: Dict[str, Dict[str, str]] = {
    "OpenAI": {
        "website_url": "https://openai.com",
        "industry": "Artificial Intelligence",
        "description": "Frontier AI research and deployment company behind GPT models, Codex, and OpenAI API.",
    },
    "Google / Google DeepMind": {
        "website_url": "https://deepmind.google",
        "industry": "Artificial Intelligence",
        "description": "Google's AI research and Gemini model development organization.",
    },
    "Anthropic": {
        "website_url": "https://www.anthropic.com",
        "industry": "Artificial Intelligence",
        "description": "AI safety and research company building Claude models and the Claude Platform.",
    },
}


def slugify_competitor_name(name: str) -> str:
    """Convert competitor name into a clean lowercase slug."""
    slug = re.sub(r"[^a-z0-9]+", "-", (name or "").strip().lower()).strip("-")
    return slug or "competitor"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _derive_competitor_monitoring_status(
    is_active: bool,
    active_src_cnt: int,
    err_src_cnt: int,
    last_src_at: Optional[datetime],
) -> str:
    if not is_active:
        return "inactive"
    if active_src_cnt == 0:
        return "no_sources"
    if last_src_at is None:
        return "never_run"
    if err_src_cnt > 0:
        return "error"
    return "ok"


def seed_default_competitors_if_empty(db: Session) -> int:
    """Idempotently seed the 3 initial AI competitors and their verified Stage 2 sources if empty."""
    existing_count = db.scalar(select(func.count(Competitor.id))) or 0
    if existing_count > 0:
        return 0

    default_sources = get_default_competitor_sources()
    competitors_by_name: Dict[str, Competitor] = {}
    now = _utcnow()

    for src in default_sources:
        comp = competitors_by_name.get(src.competitor_name)
        if comp is None:
            meta = _DEFAULT_COMPETITOR_METADATA.get(src.competitor_name, {})
            comp = Competitor(
                name=src.competitor_name,
                slug=slugify_competitor_name(src.competitor_name),
                website_url=meta.get("website_url"),
                description=meta.get("description"),
                industry=meta.get("industry", "Artificial Intelligence"),
                is_active=True,
                created_at=now,
                updated_at=now,
            )
            db.add(comp)
            db.flush()
            competitors_by_name[src.competitor_name] = comp

        canon_url = canonicalize_url(src.url)
        existing_src = db.scalar(select(Source).where(Source.canonical_url == canon_url))
        if existing_src is None:
            db.add(
                Source(
                    competitor_id=comp.id,
                    source_name=src.source_name,
                    source_type=src.source_type,
                    url=src.url,
                    canonical_url=canon_url,
                    max_items=src.max_items,
                    link_selector=src.link_selector,
                    article_link_pattern=src.article_link_pattern,
                    is_active=True,
                    last_status="never_run",
                    created_at=now,
                    updated_at=now,
                )
            )

    db.commit()
    return len(competitors_by_name)


class CompetitorService:
    """CRUD and safe-deletion operations for competitors and associated sources."""

    @staticmethod
    def list_competitors(db: Session, include_inactive: bool = True) -> List[CompetitorOut]:
        """Return all competitors with source, announcement, event, and monitoring metadata."""
        src_counts_sub = (
            select(
                Source.competitor_id,
                func.count(Source.id).label("src_cnt"),
                func.sum(case((Source.is_active.is_(True), 1), else_=0)).label("active_src_cnt"),
                func.sum(
                    case((Source.last_status.in_(["error", "robots_blocked"]), 1), else_=0)
                ).label("err_src_cnt"),
                func.max(Source.last_collected_at).label("last_src_at"),
            )
            .group_by(Source.competitor_id)
            .subquery()
        )
        effective_content_dt = func.coalesce(
            CollectedContent.published_at, CollectedContent.collected_at
        )
        content_counts_sub = (
            select(
                CollectedContent.competitor_id,
                func.count(CollectedContent.id).label("content_cnt"),
                func.max(effective_content_dt).label("latest_content_at"),
            )
            .group_by(CollectedContent.competitor_id)
            .subquery()
        )
        effective_event_dt = func.coalesce(
            CompetitorEvent.published_at, CompetitorEvent.collected_at
        )
        evt_counts_sub = (
            select(
                CompetitorEvent.competitor_id,
                func.count(CompetitorEvent.id).label("evt_cnt"),
                func.max(effective_event_dt).label("latest_event_at"),
            )
            .group_by(CompetitorEvent.competitor_id)
            .subquery()
        )

        stmt = (
            select(
                Competitor,
                func.coalesce(src_counts_sub.c.src_cnt, 0),
                func.coalesce(src_counts_sub.c.active_src_cnt, 0),
                func.coalesce(src_counts_sub.c.err_src_cnt, 0),
                src_counts_sub.c.last_src_at,
                func.coalesce(content_counts_sub.c.content_cnt, 0),
                content_counts_sub.c.latest_content_at,
                func.coalesce(evt_counts_sub.c.evt_cnt, 0),
                evt_counts_sub.c.latest_event_at,
            )
            .outerjoin(src_counts_sub, Competitor.id == src_counts_sub.c.competitor_id)
            .outerjoin(content_counts_sub, Competitor.id == content_counts_sub.c.competitor_id)
            .outerjoin(evt_counts_sub, Competitor.id == evt_counts_sub.c.competitor_id)
            .order_by(Competitor.name.asc())
        )
        if not include_inactive:
            stmt = stmt.where(Competitor.is_active.is_(True))

        rows = db.execute(stmt).all()
        results: List[CompetitorOut] = []
        for (
            comp,
            src_cnt,
            active_src_cnt,
            err_src_cnt,
            last_src_at,
            content_cnt,
            latest_content_at,
            evt_cnt,
            latest_event_at,
        ) in rows:
            dt_candidates = [
                dt for dt in (ensure_utc(latest_event_at), ensure_utc(latest_content_at)) if dt is not None
            ]
            latest_activity = max(dt_candidates) if dt_candidates else None
            mon_status = _derive_competitor_monitoring_status(
                comp.is_active,
                int(active_src_cnt or 0),
                int(err_src_cnt or 0),
                last_src_at,
            )
            results.append(
                CompetitorOut(
                    id=comp.id,
                    name=comp.name,
                    slug=comp.slug,
                    website_url=comp.website_url,
                    logo_url=comp.logo_url,
                    description=comp.description,
                    industry=comp.industry,
                    is_active=comp.is_active,
                    monitoring_status=mon_status,
                    source_count=int(src_cnt or 0),
                    collected_count=int(content_cnt or 0),
                    event_count=int(evt_cnt or 0),
                    latest_activity_at=latest_activity,
                    created_at=ensure_utc(comp.created_at) or comp.created_at,
                    updated_at=ensure_utc(comp.updated_at) or comp.updated_at,
                )
            )
        return results

    @staticmethod
    def create_competitor(db: Session, payload: CompetitorCreate) -> CompetitorDetailOut:
        """Create a new competitor and optional initial sources without duplicating."""
        slug = slugify_competitor_name(payload.name)
        dup_comp = db.scalar(
            select(Competitor).where(
                (func.lower(Competitor.name) == payload.name.lower()) | (Competitor.slug == slug)
            )
        )
        if dup_comp is not None:
            raise DuplicateCompetitorError(
                f"Competitor '{payload.name}' already exists (id={dup_comp.id})."
            )

        seen_payload_urls: set[str] = set()
        canonical_sources: list[tuple] = []
        for src_in in payload.sources:
            canon = canonicalize_url(src_in.url)
            if canon in seen_payload_urls:
                raise DuplicateSourceError(f"Duplicate source URL in request: {canon}")
            seen_payload_urls.add(canon)
            existing_src = db.scalar(select(Source).where(Source.canonical_url == canon))
            if existing_src is not None:
                raise DuplicateSourceError(
                    f"Source URL already registered under competitor_id={existing_src.competitor_id}: {canon}"
                )
            canonical_sources.append((src_in, canon))

        now = _utcnow()
        comp = Competitor(
            name=payload.name,
            slug=slug,
            website_url=payload.website_url,
            logo_url=payload.logo_url,
            description=payload.description,
            industry=payload.industry,
            is_active=payload.is_active,
            created_at=now,
            updated_at=now,
        )
        db.add(comp)
        db.flush()

        for src_in, canon in canonical_sources:
            db.add(
                Source(
                    competitor_id=comp.id,
                    source_name=src_in.source_name,
                    source_type=src_in.source_type,
                    url=src_in.url,
                    canonical_url=canon,
                    max_items=src_in.max_items,
                    link_selector=src_in.link_selector,
                    article_link_pattern=src_in.article_link_pattern,
                    is_active=src_in.is_active,
                    last_status="never_run",
                    created_at=now,
                    updated_at=now,
                )
            )

        db.commit()
        return CompetitorService.get_competitor_detail(db, comp.id)

    @staticmethod
    def get_competitor_detail(
        db: Session,
        competitor_id: int,
        recent_events_limit: int = 10,
    ) -> CompetitorDetailOut:
        """Return competitor profile, sources, announcements, events, and historical breakdown."""
        comp = db.get(Competitor, competitor_id)
        if comp is None:
            raise CompetitorNotFoundError(f"Competitor id={competitor_id} not found.")

        sources = db.scalars(
            select(Source)
            .where(Source.competitor_id == competitor_id)
            .order_by(Source.id.asc())
        ).all()

        collected_count = int(
            db.scalar(
                select(func.count(CollectedContent.id)).where(
                    CollectedContent.competitor_id == competitor_id
                )
            )
            or 0
        )
        total_events = int(
            db.scalar(
                select(func.count(CompetitorEvent.id)).where(
                    CompetitorEvent.competitor_id == competitor_id
                )
            )
            or 0
        )

        recent_announcements = db.scalars(
            select(CollectedContent)
            .where(CollectedContent.competitor_id == competitor_id)
            .order_by(
                func.coalesce(
                    CollectedContent.published_at, CollectedContent.collected_at
                ).desc(),
                CollectedContent.id.desc(),
            )
            .limit(recent_events_limit)
        ).all()

        recent_events = db.scalars(
            select(CompetitorEvent)
            .where(CompetitorEvent.competitor_id == competitor_id)
            .order_by(
                func.coalesce(CompetitorEvent.published_at, CompetitorEvent.collected_at).desc(),
                CompetitorEvent.id.desc(),
            )
            .limit(recent_events_limit)
        ).all()

        cat_rows = db.execute(
            select(CompetitorEvent.category, func.count(CompetitorEvent.id))
            .where(CompetitorEvent.competitor_id == competitor_id)
            .group_by(CompetitorEvent.category)
        ).all()
        category_counts = {cat: int(cnt or 0) for cat, cnt in cat_rows}

        imp_rows = db.execute(
            select(CompetitorEvent.importance, func.count(CompetitorEvent.id))
            .where(CompetitorEvent.competitor_id == competitor_id)
            .group_by(CompetitorEvent.importance)
        ).all()
        importance_counts = {imp: int(cnt or 0) for imp, cnt in imp_rows}

        active_src_cnt = sum(1 for s in sources if s.is_active)
        err_src_cnt = sum(1 for s in sources if s.last_status in ("error", "robots_blocked"))
        src_dates = [s.last_collected_at for s in sources if s.last_collected_at is not None]
        last_src_at = max(src_dates) if src_dates else None
        mon_status = _derive_competitor_monitoring_status(
            comp.is_active, active_src_cnt, err_src_cnt, last_src_at
        )

        activity_dates = [
            dt
            for dt in [
                ensure_utc(recent_events[0].published_at or recent_events[0].collected_at)
                if recent_events
                else None,
                ensure_utc(
                    recent_announcements[0].published_at or recent_announcements[0].collected_at
                )
                if recent_announcements
                else None,
            ]
            if dt is not None
        ]
        latest_activity = max(activity_dates) if activity_dates else None

        return CompetitorDetailOut(
            id=comp.id,
            name=comp.name,
            slug=comp.slug,
            website_url=comp.website_url,
            logo_url=comp.logo_url,
            description=comp.description,
            industry=comp.industry,
            is_active=comp.is_active,
            monitoring_status=mon_status,
            source_count=len(sources),
            collected_count=collected_count,
            event_count=total_events,
            latest_activity_at=latest_activity,
            created_at=ensure_utc(comp.created_at) or comp.created_at,
            updated_at=ensure_utc(comp.updated_at) or comp.updated_at,
            sources=[SourceOut.model_validate(s) for s in sources],
            recent_announcements=[
                CollectedContentBriefOut(
                    id=item.id,
                    source_id=item.source_id,
                    source_type=item.source_type,
                    title=item.title,
                    summary=item.summary,
                    source_url=item.source_url,
                    published_at=ensure_utc(item.published_at),
                    collected_at=ensure_utc(item.collected_at) or item.collected_at,
                    processing_status=item.processing_status,
                )
                for item in recent_announcements
            ],
            recent_events=[
                CompetitorEventBriefOut(
                    id=ev.id,
                    title=ev.title,
                    summary=ev.summary,
                    category=ev.category,
                    importance=ev.importance,
                    confidence=ev.confidence,
                    source_url=ev.source_url,
                    published_at=ensure_utc(ev.published_at),
                    collected_at=ensure_utc(ev.collected_at) or ev.collected_at,
                    hindsight_status=ev.hindsight_status,
                )
                for ev in recent_events
            ],
            category_counts=category_counts,
            importance_counts=importance_counts,
        )

    @staticmethod
    def update_competitor(
        db: Session,
        competitor_id: int,
        payload: CompetitorUpdate,
    ) -> CompetitorDetailOut:
        """Update competitor attributes safely inside a transaction."""
        comp = db.get(Competitor, competitor_id)
        if comp is None:
            raise CompetitorNotFoundError(f"Competitor id={competitor_id} not found.")

        updates = payload.model_dump(exclude_unset=True)
        if "name" in updates and updates["name"] is not None:
            new_name = updates["name"]
            new_slug = slugify_competitor_name(new_name)
            conflict = db.scalar(
                select(Competitor).where(
                    Competitor.id != competitor_id,
                    (func.lower(Competitor.name) == new_name.lower()) | (Competitor.slug == new_slug),
                )
            )
            if conflict is not None:
                raise DuplicateCompetitorError(
                    f"Another competitor already uses name '{new_name}' (id={conflict.id})."
                )
            comp.name = new_name
            comp.slug = new_slug

        for field in ("website_url", "logo_url", "description", "industry", "is_active"):
            if field in updates:
                setattr(comp, field, updates[field])

        comp.updated_at = _utcnow()
        db.commit()
        return CompetitorService.get_competitor_detail(db, competitor_id)

    @staticmethod
    def delete_competitor(
        db: Session,
        competitor_id: int,
        strict: bool = False,
    ) -> CompetitorDeleteOut:
        """Safely delete an unused competitor or archive one that has historical intelligence."""
        comp = db.get(Competitor, competitor_id)
        if comp is None:
            raise CompetitorNotFoundError(f"Competitor id={competitor_id} not found.")

        content_count = int(
            db.scalar(
                select(func.count(CollectedContent.id)).where(
                    CollectedContent.competitor_id == competitor_id
                )
            )
            or 0
        )
        event_count = int(
            db.scalar(
                select(func.count(CompetitorEvent.id)).where(
                    CompetitorEvent.competitor_id == competitor_id
                )
            )
            or 0
        )
        report_count = int(
            db.scalar(
                select(func.count(Report.id)).where(Report.competitor_id == competitor_id)
            )
            or 0
        )

        has_history = (content_count + event_count + report_count) > 0
        if has_history:
            if strict:
                raise CompetitorConflictError(
                    f"Cannot hard-delete competitor '{comp.name}' (id={comp.id}): "
                    f"it has {event_count} events, {content_count} collected items, and {report_count} reports."
                )

            comp.is_active = False
            comp.updated_at = _utcnow()
            sources = db.scalars(
                select(Source).where(Source.competitor_id == competitor_id)
            ).all()
            for src in sources:
                src.is_active = False
                src.updated_at = comp.updated_at
            db.commit()

            return CompetitorDeleteOut(
                id=comp.id,
                name=comp.name,
                action="archived",
                deleted=False,
                archived=True,
                preserved_content_count=content_count,
                preserved_event_count=event_count,
                preserved_report_count=report_count,
                message=(
                    f"Competitor '{comp.name}' was archived (is_active=False) and its sources "
                    f"disabled to preserve historical intelligence."
                ),
            )

        # Safe hard delete when zero historical intelligence records exist.
        comp_name = comp.name
        comp_id = comp.id
        for notif in db.scalars(
            select(Notification).where(Notification.competitor_id == competitor_id)
        ).all():
            db.delete(notif)
        for src in db.scalars(
            select(Source).where(Source.competitor_id == competitor_id)
        ).all():
            db.delete(src)
        db.delete(comp)
        db.commit()

        return CompetitorDeleteOut(
            id=comp_id,
            name=comp_name,
            action="deleted",
            deleted=True,
            archived=False,
            preserved_content_count=0,
            preserved_event_count=0,
            preserved_report_count=0,
            message=f"Competitor '{comp_name}' and its unused sources were deleted.",
        )

    @staticmethod
    def add_source(db: Session, competitor_id: int, payload: SourceCreate) -> SourceOut:
        """Register a new public RSS/webpage source under an existing competitor."""
        comp = db.get(Competitor, competitor_id)
        if comp is None:
            raise CompetitorNotFoundError(f"Competitor id={competitor_id} not found.")

        canon = canonicalize_url(payload.url)
        existing_src = db.scalar(select(Source).where(Source.canonical_url == canon))
        if existing_src is not None:
            raise DuplicateSourceError(
                f"Source URL already registered under competitor_id={existing_src.competitor_id}: {canon}"
            )

        now = _utcnow()
        src = Source(
            competitor_id=competitor_id,
            source_name=payload.source_name,
            source_type=payload.source_type,
            url=payload.url,
            canonical_url=canon,
            max_items=payload.max_items,
            link_selector=payload.link_selector,
            article_link_pattern=payload.article_link_pattern,
            is_active=payload.is_active,
            last_status="never_run",
            created_at=now,
            updated_at=now,
        )
        db.add(src)
        db.commit()
        db.refresh(src)
        return SourceOut.model_validate(src)

    @staticmethod
    def update_source(
        db: Session,
        competitor_id: int,
        source_id: int,
        payload: SourceUpdate,
    ) -> SourceOut:
        """Update source metadata, URL, selector settings, or active status."""
        src = db.scalar(
            select(Source).where(
                Source.id == source_id, Source.competitor_id == competitor_id
            )
        )
        if src is None:
            raise SourceNotFoundError(
                f"Source id={source_id} not found for competitor id={competitor_id}."
            )

        updates = payload.model_dump(exclude_unset=True)
        if "url" in updates and updates["url"] is not None:
            new_canon = canonicalize_url(updates["url"])
            conflict = db.scalar(
                select(Source).where(Source.id != source_id, Source.canonical_url == new_canon)
            )
            if conflict is not None:
                raise DuplicateSourceError(
                    f"Another source already uses URL {new_canon} (source_id={conflict.id})."
                )
            src.url = updates["url"]
            src.canonical_url = new_canon

        for field in (
            "source_name",
            "source_type",
            "max_items",
            "link_selector",
            "article_link_pattern",
            "is_active",
        ):
            if field in updates:
                setattr(src, field, updates[field])

        src.updated_at = _utcnow()
        db.commit()
        db.refresh(src)
        return SourceOut.model_validate(src)

    @staticmethod
    def delete_source(
        db: Session,
        competitor_id: int,
        source_id: int,
    ) -> SourceDeleteOut:
        """Remove a configured source while preserving all collected content and extracted events."""
        src = db.scalar(
            select(Source).where(
                Source.id == source_id, Source.competitor_id == competitor_id
            )
        )
        if src is None:
            raise SourceNotFoundError(
                f"Source id={source_id} not found for competitor id={competitor_id}."
            )

        preserved_count = int(
            db.scalar(
                select(func.count(CollectedContent.id)).where(
                    CollectedContent.source_id == source_id
                )
            )
            or 0
        )
        if preserved_count > 0:
            db.execute(
                update(CollectedContent)
                .where(CollectedContent.source_id == source_id)
                .values(source_id=None)
            )

        src_name = src.source_name
        db.delete(src)
        db.commit()

        return SourceDeleteOut(
            id=source_id,
            competitor_id=competitor_id,
            source_name=src_name,
            deleted=True,
            preserved_content_count=preserved_count,
            message=(
                f"Source '{src_name}' was removed; {preserved_count} collected announcement(s) "
                f"and all extracted events were preserved."
            ),
        )
