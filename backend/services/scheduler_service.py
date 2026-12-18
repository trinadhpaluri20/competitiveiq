"""APScheduler 3.x background monitoring scheduler for single-worker FastAPI."""

import logging
from datetime import timezone
from typing import Callable, Optional

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.database import SessionLocal
from backend.schemas.event import SchedulerStatusOut
from backend.services.monitoring_service import MonitoringService

logger = logging.getLogger(__name__)

MONITORING_JOB_ID = "competitoriq_monitoring_job"


class MonitoringSchedulerService:
    """Manages the in-process APScheduler AsyncIOScheduler lifecycle and job execution."""

    def __init__(
        self,
        session_factory: Callable[[], Session] = SessionLocal,
        monitoring_service_factory: Callable[[], MonitoringService] = MonitoringService,
        enabled: Optional[bool] = None,
        interval_minutes: Optional[int] = None,
    ) -> None:
        settings = get_settings()
        self.enabled: bool = settings.monitoring_enabled if enabled is None else bool(enabled)
        self.interval_minutes: int = (
            settings.monitoring_interval_minutes
            if interval_minutes is None
            else int(interval_minutes)
        )
        if self.interval_minutes < 1:
            raise ValueError("MONITORING_INTERVAL_MINUTES must be at least 1.")

        self.session_factory = session_factory
        self.monitoring_service_factory = monitoring_service_factory
        self._scheduler: Optional[AsyncIOScheduler] = None

    def start(self) -> bool:
        """Start APScheduler once if enabled; return True when running."""
        if not self.enabled:
            logger.info("Automatic monitoring scheduler is disabled (MONITORING_ENABLED=false).")
            return False

        if self._scheduler is not None and self._scheduler.running:
            logger.info(
                "Automatic monitoring scheduler is already running (job=%s); skipping duplicate startup.",
                MONITORING_JOB_ID,
            )
            return True

        misfire_grace = max(60, self.interval_minutes * 60)
        scheduler = AsyncIOScheduler(
            timezone=timezone.utc,
            job_defaults={
                "coalesce": True,
                "max_instances": 1,
                "misfire_grace_time": misfire_grace,
            },
        )
        scheduler.add_job(
            self.run_scheduled_job,
            trigger=IntervalTrigger(minutes=self.interval_minutes, timezone=timezone.utc),
            id=MONITORING_JOB_ID,
            name="CompetitorIQ Automatic Monitoring",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=misfire_grace,
        )
        scheduler.start()
        self._scheduler = scheduler

        job = scheduler.get_job(MONITORING_JOB_ID)
        logger.info(
            "Started automatic monitoring scheduler (interval=%d min, next_run=%s, single_worker=True).",
            self.interval_minutes,
            job.next_run_time.isoformat() if job and job.next_run_time else "unknown",
        )
        return True

    def shutdown(self) -> None:
        """Stop APScheduler cleanly on application shutdown."""
        if self._scheduler is not None:
            try:
                if self._scheduler.running:
                    self._scheduler.shutdown(wait=False)
                    logger.info("Stopped automatic monitoring scheduler cleanly.")
            except Exception as exc:
                logger.warning("Error while stopping monitoring scheduler: %s", exc)
            finally:
                self._scheduler = None

    async def run_scheduled_job(self) -> None:
        """Execute one scheduled monitoring cycle using a fresh, always-closed DB session."""
        db: Optional[Session] = None
        try:
            db = self.session_factory()
            service = self.monitoring_service_factory()
            summary = await service.run_monitoring(db=db, trigger_type="scheduled")
            logger.info(
                "Scheduled monitoring finished: status=%s sources=%d collected=%d "
                "extracted=%d saved=%d hs_ok=%d hs_fail=%d duration=%.2fs",
                summary.status,
                summary.sources_checked,
                summary.items_collected,
                summary.items_successfully_extracted,
                summary.events_saved,
                summary.hindsight_retention_successes,
                summary.hindsight_retention_failures,
                summary.processing_duration_seconds,
            )
        except Exception as exc:
            if db is not None:
                try:
                    db.rollback()
                except Exception:
                    pass
            MonitoringService.record_scheduled_exception(str(exc))
            logger.exception("Scheduled monitoring job failed; future ticks remain scheduled: %s", exc)
        finally:
            if db is not None:
                db.close()

    def update_configuration(
        self,
        *,
        enabled: Optional[bool] = None,
        interval_minutes: Optional[int] = None,
    ) -> SchedulerStatusOut:
        """Safely apply monitoring enabled/interval changes to the single APScheduler instance."""
        if interval_minutes is not None:
            parsed_interval = int(interval_minutes)
            if parsed_interval < 1 or parsed_interval > 10080:
                raise ValueError("MONITORING_INTERVAL_MINUTES must be between 1 and 10080.")
            self.interval_minutes = parsed_interval

        if enabled is not None:
            self.enabled = bool(enabled)

        if not self.enabled:
            self.shutdown()
            logger.info("Automatic monitoring scheduler disabled via settings update.")
            return self.get_status()

        if self._scheduler is None or not self._scheduler.running:
            self.start()
            return self.get_status()

        misfire_grace = max(60, self.interval_minutes * 60)
        existing_job = self._scheduler.get_job(MONITORING_JOB_ID)
        if existing_job is None:
            self._scheduler.add_job(
                self.run_scheduled_job,
                trigger=IntervalTrigger(minutes=self.interval_minutes, timezone=timezone.utc),
                id=MONITORING_JOB_ID,
                name="CompetitorIQ Automatic Monitoring",
                replace_existing=True,
                max_instances=1,
                coalesce=True,
                misfire_grace_time=misfire_grace,
            )
        else:
            self._scheduler.reschedule_job(
                MONITORING_JOB_ID,
                trigger=IntervalTrigger(minutes=self.interval_minutes, timezone=timezone.utc),
            )
            self._scheduler.modify_job(
                MONITORING_JOB_ID,
                misfire_grace_time=misfire_grace,
            )

        updated_job = self._scheduler.get_job(MONITORING_JOB_ID)
        logger.info(
            "Updated automatic monitoring scheduler (interval=%d min, next_run=%s).",
            self.interval_minutes,
            updated_job.next_run_time.isoformat() if updated_job and updated_job.next_run_time else "unknown",
        )
        return self.get_status()

    def get_status(self) -> SchedulerStatusOut:
        """Return live APScheduler running state, interval, and next scheduled execution."""
        running = bool(self._scheduler is not None and self._scheduler.running)
        next_run = None
        if running and self._scheduler is not None:
            job = self._scheduler.get_job(MONITORING_JOB_ID)
            if job is not None and job.next_run_time is not None:
                next_run = job.next_run_time.astimezone(timezone.utc)

        last_sched = MonitoringService._last_scheduled_run
        last_manual = MonitoringService._last_manual_run

        return SchedulerStatusOut(
            enabled=self.enabled,
            running=running,
            interval_minutes=self.interval_minutes,
            job_id=MONITORING_JOB_ID,
            execution_mode="single_worker",
            next_scheduled_run_at=next_run,
            last_scheduled_run_at=last_sched.completed_at if last_sched else None,
            last_scheduled_status=last_sched.status if last_sched else None,
            last_scheduled_error=MonitoringService._last_scheduled_error,
            last_manual_run_at=last_manual.completed_at if last_manual else None,
            last_manual_status=last_manual.status if last_manual else None,
        )
