"""Stage 4.5 automated tests for automatic APScheduler monitoring, retries, and concurrency."""

import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from ai_engine.groq_client import GroqExtractionError, GroqService
from ai_engine.hindsight_service import HindsightService, build_event_document_id
from ai_engine.orchestrator import CompetitorIntelligenceOrchestrator
from ai_engine.schemas import (
    BankEnsureResult,
    ExtractedCompetitorEvent,
    MemoryRetainOutcome,
)
from backend.config import Settings, get_settings
from backend.database import Base, get_db, init_db
from backend.main import create_app
from backend.models import CollectedContent, CompetitorEvent
from backend.routers.monitoring import get_monitoring_service
from backend.services.monitoring_service import MonitoringService
from backend.services.scheduler_service import MONITORING_JOB_ID, MonitoringSchedulerService
from data_collector.models import CollectedItem, CollectionResult, SourceCollectionReport
from data_collector.normalizer import canonicalize_url, compute_content_hash


@pytest.fixture(autouse=True)
def _clean_monitoring_state():
    MonitoringService.reset_execution_state()
    yield
    MonitoringService.reset_execution_state()


def _make_isolated_db():
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(test_engine, "connect")
    def _enable_sqlite_fks(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    init_db(target_engine=test_engine)
    SessionFactory = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    return test_engine, SessionFactory


def _make_item(comp_name: str, title: str, url: str, dt: datetime, source_name: str = "Official RSS"):
    body = f"Full announcement body for {title}."
    return CollectedItem(
        competitor_name=comp_name,
        source_name=source_name,
        source_type="rss",
        source_url=url,
        canonical_url=canonicalize_url(url),
        title=title,
        content=body,
        summary=f"Summary of {title}",
        published_at=dt,
        published_at_raw=dt.isoformat(),
        content_hash=compute_content_hash(title, body),
        collected_at=dt,
    )


def _make_event(item: CollectedItem, category: str = "product_launch") -> ExtractedCompetitorEvent:
    return ExtractedCompetitorEvent(
        competitor_name=item.competitor_name,
        announcement_title=item.title,
        source_url=item.source_url,
        canonical_url=item.canonical_url,
        published_at=item.published_at,
        published_at_raw=item.published_at_raw,
        content_hash=item.content_hash,
        summary=item.summary or item.title,
        event_category=category,  # type: ignore[arg-type]
        is_relevant=True,
        key_features_or_changes=["Feature A"],
        verified_facts=[f"{item.competitor_name} announced {item.title}."],
        evidence_quotes=[item.title],
        prices_or_metrics=[],
        business_significance="Meaningful competitive update.",
        potential_competitive_impact="Modifies market positioning.",
        confidence="high",
        evidence_strength_rationale="Primary company announcement.",
        extraction_model="llama-3.3-70b-versatile",
    )


def _seed_competitor(client: TestClient, name: str, url: str):
    resp = client.post(
        "/api/competitors",
        json={
            "name": name,
            "sources": [
                {
                    "source_name": f"{name} RSS",
                    "source_type": "rss",
                    "url": url,
                    "max_items": 3,
                }
            ],
        },
    )
    assert resp.status_code == 201
    return resp.json()


# ---------------------------------------------------------------------------
# 1. Config Validation, Scheduler Startup/Shutdown, Disabled & Duplicate Safety
# ---------------------------------------------------------------------------


def test_monitoring_settings_validation_and_env_overrides(monkeypatch):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, MONITORING_INTERVAL_MINUTES=0)

    with pytest.raises(ValidationError):
        Settings(_env_file=None, MONITORING_MAX_ITEMS_TO_EXTRACT=0)

    monkeypatch.setenv("MONITORING_ENABLED", "false")
    monkeypatch.setenv("MONITORING_INTERVAL_MINUTES", "45")
    monkeypatch.setenv("MONITORING_MAX_ITEMS_TO_EXTRACT", "12")
    get_settings.cache_clear()
    try:
        loaded = get_settings()
        assert loaded.monitoring_enabled is False
        assert loaded.monitoring_interval_minutes == 45
        assert loaded.monitoring_max_items_to_extract == 12
    finally:
        monkeypatch.delenv("MONITORING_ENABLED", raising=False)
        monkeypatch.delenv("MONITORING_INTERVAL_MINUTES", raising=False)
        monkeypatch.delenv("MONITORING_MAX_ITEMS_TO_EXTRACT", raising=False)
        get_settings.cache_clear()


def test_scheduler_startup_shutdown_disabled_mode_and_no_duplicate_jobs():
    eng, SessionFactory = _make_isolated_db()
    try:
        # Disabled mode
        disabled_sched = MonitoringSchedulerService(
            session_factory=SessionFactory,
            enabled=False,
            interval_minutes=30,
        )
        assert disabled_sched.start() is False
        disabled_status = disabled_sched.get_status()
        assert disabled_status.enabled is False
        assert disabled_status.running is False
        assert disabled_status.next_scheduled_run_at is None

        # Enabled mode inside FastAPI lifespan -> starts cleanly, exposes next_run, prevents duplicate jobs
        sched = MonitoringSchedulerService(
            session_factory=SessionFactory,
            enabled=True,
            interval_minutes=15,
        )
        app = create_app(
            init_database=False,
            seed_defaults=False,
            scheduler_service=sched,
        )
        app.dependency_overrides[get_db] = lambda: (yield from _session_gen(SessionFactory))

        with TestClient(app) as client:
            # Repeated start() calls never register duplicate jobs
            assert sched.start() is True
            assert len(sched._scheduler.get_jobs()) == 1
            job = sched._scheduler.get_job(MONITORING_JOB_ID)
            assert job is not None
            assert job.coalesce is True
            assert job.max_instances == 1

            status_resp = client.get("/api/monitoring/status")
            assert status_resp.status_code == 200
            status_data = status_resp.json()
            assert status_data["scheduler"]["enabled"] is True
            assert status_data["scheduler"]["running"] is True
            assert status_data["scheduler"]["interval_minutes"] == 15
            assert status_data["scheduler"]["execution_mode"] == "single_worker"
            assert status_data["scheduler"]["next_scheduled_run_at"] is not None
            assert status_data["current_execution_status"] == "idle"

        # Exiting TestClient stops APScheduler cleanly
        after_status = sched.get_status()
        assert after_status.running is False
        assert after_status.next_scheduled_run_at is None
    finally:
        Base.metadata.drop_all(bind=eng)
        eng.dispose()


def _session_gen(SessionFactory):
    db = SessionFactory()
    try:
        yield db
    finally:
        db.close()


# ---------------------------------------------------------------------------
# 2. Scheduled Job Invocation, Session Cleanup, Failure Resilience
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_scheduled_job_invokes_monitoring_and_always_closes_session():
    closed_flags = []
    rolled_back_flags = []

    def fake_session_factory():
        db = MagicMock()
        db.close.side_effect = lambda: closed_flags.append(True)
        db.rollback.side_effect = lambda: rolled_back_flags.append(True)
        return db

    fake_summary = MagicMock()
    fake_summary.status = "completed"
    fake_summary.sources_checked = 3
    fake_summary.items_collected = 2
    fake_summary.items_successfully_extracted = 2
    fake_summary.events_saved = 2
    fake_summary.hindsight_retention_successes = 2
    fake_summary.hindsight_retention_failures = 0
    fake_summary.processing_duration_seconds = 1.25

    ok_service = MagicMock(spec=MonitoringService)
    ok_service.run_monitoring = AsyncMock(return_value=fake_summary)

    sched = MonitoringSchedulerService(
        session_factory=fake_session_factory,
        monitoring_service_factory=lambda: ok_service,
        enabled=True,
        interval_minutes=60,
    )
    await sched.run_scheduled_job()
    ok_service.run_monitoring.assert_awaited_once()
    assert ok_service.run_monitoring.call_args.kwargs["trigger_type"] == "scheduled"
    assert len(closed_flags) == 1
    assert len(rolled_back_flags) == 0

    # Exception in job must rollback, close session, record error, and NOT escape
    bad_service = MagicMock(spec=MonitoringService)
    bad_service.run_monitoring = AsyncMock(side_effect=RuntimeError("Transient DB failure"))
    sched_fail = MonitoringSchedulerService(
        session_factory=fake_session_factory,
        monitoring_service_factory=lambda: bad_service,
        enabled=True,
        interval_minutes=60,
    )
    await sched_fail.run_scheduled_job()
    assert len(closed_flags) == 2
    assert len(rolled_back_flags) == 1
    assert "Transient DB failure" in (MonitoringService._last_scheduled_error or "")


# ---------------------------------------------------------------------------
# 3. Pending FIFO Queue (No Starvation), Failed Retries, Duplicate & Hindsight Retry
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_pending_fifo_processing_failed_retry_and_hindsight_recovery():
    eng, SessionFactory = _make_isolated_db()
    try:
        sched = MonitoringSchedulerService(
            session_factory=SessionFactory, enabled=False, interval_minutes=60
        )
        app = create_app(
            init_database=False,
            seed_defaults=False,
            scheduler_service=sched,
        )
        app.dependency_overrides[get_db] = lambda: (yield from _session_gen(SessionFactory))

        with TestClient(app) as client:
            c_openai = _seed_competitor(client, "OpenAI", "https://openai.com/news/rss.xml")
            c_google = _seed_competitor(client, "Google", "https://deepmind.google/blog/rss.xml")

        # Seed 3 existing pending announcements (oldest first: OpenAI #1, OpenAI #2, Google #3)
        t1 = datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)
        t2 = datetime(2026, 12, 11, 10, 0, tzinfo=timezone.utc)
        t3 = datetime(2026, 12, 12, 10, 0, tzinfo=timezone.utc)

        item1 = _make_item("OpenAI", "Oldest OpenAI Launch", "https://openai.com/1", t1, "OpenAI RSS")
        item2 = _make_item("OpenAI", "Second OpenAI Update", "https://openai.com/2", t2, "OpenAI RSS")
        item3 = _make_item("Google", "Newest Google Release", "https://deepmind.google/3", t3, "Google RSS")

        with SessionFactory() as db:
            for cid, it in [(c_openai["id"], item1), (c_openai["id"], item2), (c_google["id"], item3)]:
                db.add(
                    CollectedContent(
                        competitor_id=cid,
                        source_id=None,
                        source_type="rss",
                        source_url=it.source_url,
                        canonical_url=it.canonical_url,
                        url_dedup_key=it.canonical_url,
                        title=it.title,
                        content=it.content,
                        summary=it.summary,
                        content_hash=it.content_hash,
                        published_at=it.published_at,
                        collected_at=it.collected_at,
                        processing_status="pending",
                    )
                )
            db.commit()

        # Simulate:
        # Run 1 (max_items_to_extract=2): processes Oldest #1 (OpenAI, Groq fails!) and Second #2 (OpenAI, Groq ok, Hindsight fails!).
        # Google #3 remains pending. Proves FIFO oldest-first ordering (not starved by newer #3).
        mock_groq = MagicMock(spec=GroqService)
        groq_call_titles = []

        async def groq_run1(it: CollectedItem):
            groq_call_titles.append(it.title)
            if "Oldest OpenAI" in it.title:
                raise GroqExtractionError("Groq rate limit on #1")
            return _make_event(it)

        mock_groq.extract_competitor_event = AsyncMock(side_effect=groq_run1)

        mock_hs = MagicMock(spec=HindsightService)
        mock_hs.default_bank_id = "competitoriq-intel"
        mock_hs.ensure_persistent_bank = AsyncMock(
            return_value=BankEnsureResult(bank_id="competitoriq-intel", success=True, reused=True)
        )
        mock_hs.has_document = AsyncMock(return_value=False)
        retained_docs = set()

        async def hs_fail_then_recover(event, bank_id=None, skip_if_exists=True, known_document_ids=None):
            doc_id = build_event_document_id(event.content_hash)
            if "Second OpenAI" in event.announcement_title and doc_id not in retained_docs:
                return MemoryRetainOutcome(
                    status="failed",
                    success=False,
                    bank_id="competitoriq-intel",
                    document_id=doc_id,
                    error="Hindsight transient 502",
                )
            retained_docs.add(doc_id)
            return MemoryRetainOutcome(
                status="retained",
                success=True,
                bank_id="competitoriq-intel",
                document_id=doc_id,
                items_count=1,
            )

        mock_hs.retain_competitor_event = AsyncMock(side_effect=hs_fail_then_recover)
        orch = CompetitorIntelligenceOrchestrator(groq_service=mock_groq, hindsight_service=mock_hs)
        mon_service = MonitoringService(orchestrator=orch)

        empty_collection = CollectionResult(
            items=[],
            reports=[
                SourceCollectionReport(
                    competitor_name="OpenAI",
                    source_name="OpenAI RSS",
                    source_type="rss",
                    source_url="https://openai.com/news/rss.xml",
                    items_collected=0,
                )
            ],
            total_collected=0,
        )

        with patch("backend.services.monitoring_service.DataCollectorPipeline") as MockPipe:
            MockPipe.return_value.__enter__.return_value.collect_all.return_value = empty_collection
            with SessionFactory() as db:
                run1 = await mon_service.run_monitoring(
                    db=db,
                    max_items_to_extract=2,
                    trigger_type="scheduled",
                )

        assert groq_call_titles == ["Oldest OpenAI Launch", "Second OpenAI Update"]
        assert run1.trigger_type == "scheduled"
        assert run1.status == "completed_with_errors"
        assert run1.extraction_failures == 1
        assert run1.events_saved == 1
        assert run1.hindsight_retention_failures == 1

        # Verify DB state after Run 1: #1 is failed (content preserved), #2 is processed+event saved (hs failed), #3 is still pending
        with SessionFactory() as db:
            by_title = {c.title: c for c in db.scalars(select(CollectedContent)).all()}
            assert by_title["Oldest OpenAI Launch"].processing_status == "failed"
            assert by_title["Second OpenAI Update"].processing_status == "processed"
            assert by_title["Newest Google Release"].processing_status == "pending"
            ev_rows = db.scalars(select(CompetitorEvent)).all()
            assert len(ev_rows) == 1
            assert ev_rows[0].hindsight_status == "failed"

            st1 = MonitoringService.get_monitoring_status(db, scheduler_status=sched.get_status())
            assert st1.pending_announcements_count == 1
            assert st1.failed_extractions_count == 1
            assert st1.last_scheduled_run is not None
            assert st1.last_manual_run is None

        # Run 2 (Groq + Hindsight now healthy):
        # Pending #3 and failed #1 are both extracted/retried, AND Hindsight-failed event #2 is retried WITHOUT calling Groq again!
        groq_call_titles_2 = []

        async def groq_healthy(it: CollectedItem):
            groq_call_titles_2.append(it.title)
            return _make_event(it)

        mock_groq.extract_competitor_event = AsyncMock(side_effect=groq_healthy)
        # Simulate recovery on retry for #2 as well
        mock_hs.retain_competitor_event = AsyncMock(
            side_effect=lambda event, bank_id=None, skip_if_exists=True, known_document_ids=None: MemoryRetainOutcome(
                status="retained",
                success=True,
                bank_id="competitoriq-intel",
                document_id=build_event_document_id(event.content_hash),
                items_count=1,
            )
        )

        with patch("backend.services.monitoring_service.DataCollectorPipeline") as MockPipe:
            MockPipe.return_value.__enter__.return_value.collect_all.return_value = empty_collection
            with SessionFactory() as db:
                run2 = await mon_service.run_monitoring(
                    db=db,
                    max_items_to_extract=10,
                    trigger_type="scheduled",
                )

        # Strict chronological FIFO prevents newer pending #3 from starving older failed #1; #2 NOT re-sent to Groq
        assert groq_call_titles_2 == ["Oldest OpenAI Launch", "Newest Google Release"]
        assert run2.status == "completed"
        assert run2.events_saved == 2
        assert run2.hindsight_retries_attempted == 1
        assert run2.hindsight_retries_succeeded == 1
        assert run2.hindsight_retention_failures == 0

        with SessionFactory() as db:
            all_cc = db.scalars(select(CollectedContent)).all()
            all_ev = db.scalars(select(CompetitorEvent)).all()
            assert len(all_cc) == 3
            assert all(c.processing_status == "processed" for c in all_cc)
            assert len(all_ev) == 3
            assert all(e.hindsight_status == "retained" for e in all_ev)
    finally:
        Base.metadata.drop_all(bind=eng)
        eng.dispose()


# ---------------------------------------------------------------------------
# 4. Concurrency Protection: Manual vs. Scheduled Coordination (Non-Overlapping)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_non_overlapping_scheduled_and_manual_coordination():
    eng, SessionFactory = _make_isolated_db()
    try:
        app = create_app(init_database=False, seed_defaults=False, enable_scheduler=False)
        app.dependency_overrides[get_db] = lambda: (yield from _session_gen(SessionFactory))

        gate_started = asyncio.Event()
        gate_release = asyncio.Event()

        class BlockingPipeline:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc_val, exc_tb):
                return None

            def collect_all(self, sources=None):
                return CollectionResult(items=[], reports=[], total_collected=0)

        with TestClient(app) as client:
            _seed_competitor(client, "OpenAI", "https://openai.com/news/rss.xml")

        mock_orch = MagicMock(spec=CompetitorIntelligenceOrchestrator)
        svc = MonitoringService(orchestrator=mock_orch)
        app.dependency_overrides[get_monitoring_service] = lambda: svc

        with patch("backend.services.monitoring_service.DataCollectorPipeline") as MockPipe:
            def slow_collect(sources=None):
                raise RuntimeError("unused")

            # Use orchestrator async hook on a seeded pending item to hold lock asynchronously cleanly
            with SessionFactory() as db:
                comp = db.execute(select(CollectedContent)).all()
                assert comp == []
                it = _make_item("OpenAI", "Held Announcement", "https://openai.com/held", datetime.now(timezone.utc))
                db.add(
                    CollectedContent(
                        competitor_id=1,
                        source_id=1,
                        source_type="rss",
                        source_url=it.source_url,
                        canonical_url=it.canonical_url,
                        url_dedup_key=it.canonical_url,
                        title=it.title,
                        content=it.content,
                        summary=it.summary,
                        content_hash=it.content_hash,
                        published_at=it.published_at,
                        collected_at=it.collected_at,
                        processing_status="pending",
                    )
                )
                db.commit()

            MockPipe.return_value = BlockingPipeline()

            async def held_process(items, bank_id=None, skip_existing_in_memory=True, skip_extraction_if_retained=False):
                gate_started.set()
                await gate_release.wait()
                from ai_engine.schemas import OrchestrationResult
                return OrchestrationResult(
                    bank_status=BankEnsureResult(bank_id="competitoriq-intel", success=True, reused=True),
                    processed_items=[],
                    extracted_events=[],
                    total_received=0,
                    retained_count=0,
                )

            mock_orch.process_items = AsyncMock(side_effect=held_process)

            with SessionFactory() as db1, SessionFactory() as db2:
                # Start scheduled run in background task holding the lock
                scheduled_task = asyncio.create_task(
                    svc.run_monitoring(db=db1, trigger_type="scheduled")
                )
                await gate_started.wait()

                # While scheduled run is active:
                # 1) Another scheduled tick skips cleanly without overlapping
                skipped = await svc.run_monitoring(db=db2, trigger_type="scheduled")
                assert skipped.status == "skipped_already_running"

                # 2) HTTP POST /api/monitoring/run returns 409 Conflict instead of overlapping
                with TestClient(app) as client:
                    conflict_resp = client.post("/api/monitoring/run")
                    assert conflict_resp.status_code == 409
                    st_running = client.get("/api/monitoring/status").json()
                    assert st_running["current_execution_status"] == "running"
                    assert st_running["active_trigger_type"] == "scheduled"

                gate_release.set()
                res_sched = await scheduled_task
                assert res_sched.status == "completed"
                assert res_sched.trigger_type == "scheduled"

            # After lock clears, manual monitoring succeeds cleanly and is tracked separately
            with TestClient(app) as client:
                manual_resp = client.post("/api/monitoring/run")
                assert manual_resp.status_code == 200
                manual_data = manual_resp.json()
                assert manual_data["trigger_type"] == "manual"

                final_status = client.get("/api/monitoring/status").json()
                assert final_status["current_execution_status"] == "idle"
                assert final_status["last_trigger_type"] == "manual"
                assert final_status["last_scheduled_run"]["trigger_type"] == "scheduled"
                assert final_status["last_manual_run"]["trigger_type"] == "manual"
    finally:
        Base.metadata.drop_all(bind=eng)
        eng.dispose()
