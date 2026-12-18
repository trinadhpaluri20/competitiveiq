"""Real database-driven analytics service for GET /api/dashboard."""

from collections import defaultdict
from datetime import datetime
from typing import Dict, List, Optional

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.models import CollectedContent, Competitor, CompetitorEvent, Source
from backend.schemas.dashboard import (
    ActivityTimelinePoint,
    CategoryCount,
    CompetitorActivityCount,
    DashboardHindsightSummary,
    DashboardLatestMonitoring,
    DashboardOut,
)
from backend.services.intelligence_service import ensure_utc, event_model_to_schema


class DashboardService:
    """Computes live dashboard KPIs and distributions directly from MySQL tables."""

    @staticmethod
    def get_dashboard(
        db: Session,
        recent_limit: int = 8,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
    ) -> DashboardOut:
        """Aggregate competitor, announcement, event, Hindsight, and monitoring metrics."""
        norm_start = ensure_utc(start_date)
        norm_end = ensure_utc(end_date)
        if norm_start is not None and norm_end is not None and norm_start > norm_end:
            raise ValueError("start_date must be less than or equal to end_date.")

        effective_event_date = func.coalesce(
            CompetitorEvent.published_at, CompetitorEvent.collected_at
        )
        effective_content_date = func.coalesce(
            CollectedContent.published_at, CollectedContent.collected_at
        )

        event_filters = []
        content_filters = []
        if norm_start is not None:
            event_filters.append(effective_event_date >= norm_start)
            content_filters.append(effective_content_date >= norm_start)
        if norm_end is not None:
            event_filters.append(effective_event_date <= norm_end)
            content_filters.append(effective_content_date <= norm_end)

        total_competitors = int(db.scalar(select(func.count(Competitor.id))) or 0)
        active_competitors = int(
            db.scalar(
                select(func.count(Competitor.id)).where(Competitor.is_active.is_(True))
            )
            or 0
        )

        collected_stmt = select(func.count(CollectedContent.id))
        if content_filters:
            collected_stmt = collected_stmt.where(*content_filters)
        total_collected = int(db.scalar(collected_stmt) or 0)

        events_count_stmt = select(func.count(CompetitorEvent.id))
        if event_filters:
            events_count_stmt = events_count_stmt.where(*event_filters)
        total_events = int(db.scalar(events_count_stmt) or 0)

        new_events_stmt = select(func.count(CompetitorEvent.id)).where(
            CompetitorEvent.is_new.is_(True)
        )
        if event_filters:
            new_events_stmt = new_events_stmt.where(*event_filters)
        new_events = int(db.scalar(new_events_stmt) or 0)

        high_events_stmt = select(func.count(CompetitorEvent.id)).where(
            CompetitorEvent.importance == "high"
        )
        if event_filters:
            high_events_stmt = high_events_stmt.where(*event_filters)
        high_importance_events = int(db.scalar(high_events_stmt) or 0)

        # Category distribution
        cat_stmt = select(
            CompetitorEvent.category, func.count(CompetitorEvent.id).label("cnt")
        )
        if event_filters:
            cat_stmt = cat_stmt.where(*event_filters)
        cat_rows = db.execute(
            cat_stmt.group_by(CompetitorEvent.category).order_by(
                func.count(CompetitorEvent.id).desc(), CompetitorEvent.category.asc()
            )
        ).all()
        category_distribution = [
            CategoryCount(category=cat, count=int(cnt or 0))
            for cat, cnt in cat_rows
        ]

        # Competitor activity counts & source monitoring status per competitor
        src_sub = (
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

        content_sub_stmt = select(
            CollectedContent.competitor_id,
            func.count(CollectedContent.id).label("content_cnt"),
            func.max(effective_content_date).label("latest_content_at"),
        )
        if content_filters:
            content_sub_stmt = content_sub_stmt.where(*content_filters)
        content_sub = content_sub_stmt.group_by(CollectedContent.competitor_id).subquery()

        event_sub_stmt = select(
            CompetitorEvent.competitor_id,
            func.count(CompetitorEvent.id).label("event_cnt"),
            func.sum(case((CompetitorEvent.importance == "high", 1), else_=0)).label("high_cnt"),
            func.max(effective_event_date).label("latest_event_at"),
        )
        if event_filters:
            event_sub_stmt = event_sub_stmt.where(*event_filters)
        event_sub = event_sub_stmt.group_by(CompetitorEvent.competitor_id).subquery()

        activity_rows = db.execute(
            select(
                Competitor,
                func.coalesce(src_sub.c.src_cnt, 0),
                func.coalesce(src_sub.c.active_src_cnt, 0),
                func.coalesce(src_sub.c.err_src_cnt, 0),
                src_sub.c.last_src_at,
                func.coalesce(content_sub.c.content_cnt, 0),
                content_sub.c.latest_content_at,
                func.coalesce(event_sub.c.event_cnt, 0),
                func.coalesce(event_sub.c.high_cnt, 0),
                event_sub.c.latest_event_at,
            )
            .outerjoin(src_sub, Competitor.id == src_sub.c.competitor_id)
            .outerjoin(content_sub, Competitor.id == content_sub.c.competitor_id)
            .outerjoin(event_sub, Competitor.id == event_sub.c.competitor_id)
            .order_by(
                func.coalesce(event_sub.c.event_cnt, 0).desc(),
                Competitor.name.asc(),
            )
        ).all()

        competitor_activity_counts: List[CompetitorActivityCount] = []
        for (
            comp,
            src_cnt,
            active_src_cnt,
            err_src_cnt,
            last_src_at,
            content_cnt,
            latest_content_at,
            evt_cnt,
            high_cnt,
            latest_event_at,
        ) in activity_rows:
            if not comp.is_active:
                comp_mon_status = "inactive"
            elif int(active_src_cnt or 0) == 0:
                comp_mon_status = "no_sources"
            elif last_src_at is None:
                comp_mon_status = "never_run"
            elif int(err_src_cnt or 0) > 0:
                comp_mon_status = "error"
            else:
                comp_mon_status = "ok"

            dt_candidates = [
                dt for dt in (ensure_utc(latest_event_at), ensure_utc(latest_content_at)) if dt is not None
            ]
            latest_activity_at = max(dt_candidates) if dt_candidates else None

            competitor_activity_counts.append(
                CompetitorActivityCount(
                    competitor_id=comp.id,
                    competitor_name=comp.name,
                    industry=comp.industry,
                    is_active=comp.is_active,
                    monitoring_status=comp_mon_status,
                    source_count=int(src_cnt or 0),
                    collected_count=int(content_cnt or 0),
                    event_count=int(evt_cnt or 0),
                    high_importance_count=int(high_cnt or 0),
                    latest_activity_at=latest_activity_at,
                )
            )

        # Daily activity timeline grouped by competitor using real event dates
        timeline_stmt = select(
            Competitor.name,
            effective_event_date.label("evt_dt"),
        ).join(Competitor, Competitor.id == CompetitorEvent.competitor_id)
        if event_filters:
            timeline_stmt = timeline_stmt.where(*event_filters)
        timeline_rows = db.execute(timeline_stmt.order_by(effective_event_date.asc())).all()

        grouped_by_date: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
        for comp_name, evt_dt in timeline_rows:
            norm_dt = ensure_utc(evt_dt)
            if norm_dt is None:
                continue
            date_key = norm_dt.date().isoformat()
            grouped_by_date[date_key][comp_name] += 1

        activity_timeline = [
            ActivityTimelinePoint(
                date=date_key,
                total_events=sum(counts.values()),
                counts_by_competitor=dict(sorted(counts.items())),
            )
            for date_key, counts in sorted(grouped_by_date.items())
        ]

        # Recent intelligence events
        recent_stmt = select(CompetitorEvent, Competitor.name).join(
            Competitor, Competitor.id == CompetitorEvent.competitor_id
        )
        if event_filters:
            recent_stmt = recent_stmt.where(*event_filters)
        recent_rows = db.execute(
            recent_stmt.order_by(effective_event_date.desc(), CompetitorEvent.id.desc()).limit(
                recent_limit
            )
        ).all()
        recent_intelligence_events = [
            event_model_to_schema(ev, competitor_name=comp_name)
            for ev, comp_name in recent_rows
        ]

        # High-importance changes
        important_stmt = (
            select(CompetitorEvent, Competitor.name)
            .join(Competitor, Competitor.id == CompetitorEvent.competitor_id)
            .where(CompetitorEvent.importance == "high")
        )
        if event_filters:
            important_stmt = important_stmt.where(*event_filters)
        important_rows = db.execute(
            important_stmt.order_by(effective_event_date.desc(), CompetitorEvent.id.desc()).limit(5)
        ).all()
        important_changes = [
            event_model_to_schema(ev, competitor_name=comp_name)
            for ev, comp_name in important_rows
        ]

        # Database-verified Hindsight memory summary
        settings = get_settings()
        hs_retained_docs = int(
            db.scalar(
                select(func.count(func.distinct(CompetitorEvent.hindsight_document_id))).where(
                    CompetitorEvent.hindsight_status == "retained"
                )
            )
            or 0
        )
        hs_dedup_events = int(
            db.scalar(
                select(func.count(CompetitorEvent.id)).where(
                    CompetitorEvent.hindsight_status == "skipped_duplicate"
                )
            )
            or 0
        )
        hs_failed = int(
            db.scalar(
                select(func.count(CompetitorEvent.id)).where(
                    CompetitorEvent.hindsight_status == "failed"
                )
            )
            or 0
        )
        last_retained_at = ensure_utc(
            db.scalar(select(func.max(CompetitorEvent.hindsight_retained_at)))
        )

        # Latest durable monitoring status from sources
        last_run_at = ensure_utc(db.scalar(select(func.max(Source.last_collected_at))))
        active_sources = int(
            db.scalar(select(func.count(Source.id)).where(Source.is_active.is_(True))) or 0
        )
        sources_with_errors = int(
            db.scalar(
                select(func.count(Source.id)).where(
                    Source.last_status.in_(["error", "robots_blocked"])
                )
            )
            or 0
        )

        if last_run_at is None:
            mon_status = "never_run"
        elif sources_with_errors > 0:
            mon_status = "completed_with_errors"
        else:
            mon_status = "ok"

        return DashboardOut(
            total_competitors=total_competitors,
            active_competitors=active_competitors,
            total_collected_announcements=total_collected,
            total_extracted_events=total_events,
            new_events=new_events,
            high_importance_events=high_importance_events,
            category_distribution=category_distribution,
            competitor_activity_counts=competitor_activity_counts,
            activity_timeline=activity_timeline,
            recent_intelligence_events=recent_intelligence_events,
            important_changes=important_changes,
            hindsight_summary=DashboardHindsightSummary(
                bank_id=settings.hindsight_bank_id,
                retained_documents=hs_retained_docs,
                deduplicated_events=hs_dedup_events,
                failed_retentions=hs_failed,
                historical_memory_available=(hs_retained_docs + hs_dedup_events) > 0,
                last_retained_at=last_retained_at,
            ),
            latest_monitoring=DashboardLatestMonitoring(
                status=mon_status,
                last_run_at=last_run_at,
                active_sources=active_sources,
                sources_with_errors=sources_with_errors,
            ),
        )
