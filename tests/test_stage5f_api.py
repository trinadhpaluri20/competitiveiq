"""Stage 5F backend & integration tests for AI Chat, Reports (+ PDF), and Settings."""

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from ai_engine.groq_client import GroqExtractionError, GroqService
from ai_engine.hindsight_service import HindsightService, build_event_document_id
from ai_engine.schemas import (
    MemoryRecallOutcome,
    MemoryReflectOutcome,
    RecalledMemoryItem,
)
from backend.database import Base, get_db, init_db
from backend.main import create_app
from backend.models import CollectedContent, Competitor, CompetitorEvent, Report, Source
from backend.routers.chat import get_chat_service
from backend.routers.reports import get_reports_service
from backend.routers.settings import (
    get_app_settings_path,
    get_settings_groq_service,
    get_settings_hindsight_service,
)
from backend.routers.system import _get_groq_service, _get_hindsight_service
from backend.security import rate_limit_public_ai
from backend.services.chat_service import ChatService, _GroqChatPayload
from backend.services.insights_service import INSIGHTS_REPORT_TYPE
from backend.services.reports_service import (
    ReportsService,
    _GroqCompSection,
    _GroqReportPayload,
)
from backend.services.scheduler_service import MONITORING_JOB_ID, MonitoringSchedulerService
from backend.services.settings_service import AppSettingsService
from data_collector.normalizer import compute_content_hash


@pytest.fixture()
def isolated_stage5f_env(tmp_path):
    """Isolated SQLite DB with FKs + real single scheduler + tmp settings file for Stage 5F."""
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(test_engine, "connect")
    def _enable_fks(dbapi_connection, _connection_record):
        cur = dbapi_connection.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    init_db(target_engine=test_engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    scheduler = MonitoringSchedulerService(
        session_factory=TestingSessionLocal,
        enabled=False,
        interval_minutes=60,
    )
    app = create_app(
        init_database=False,
        seed_defaults=False,
        enable_scheduler=False,
        scheduler_service=scheduler,
    )

    def _override_db():
        db = TestingSessionLocal()
        try:
            yield db
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    settings_file = tmp_path / "test_app_settings.json"
    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_app_settings_path] = lambda: settings_file
    # Stage 5F workflow test issues >5 rapid sequential /api/chat calls from testclient;
    # bypass per-IP rate limiter here (strictly tested in tests/test_stage6_security.py).
    app.dependency_overrides[rate_limit_public_ai] = lambda: None

    with TestClient(app) as client:
        yield app, client, TestingSessionLocal, scheduler, settings_file

    scheduler.shutdown()
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=test_engine)
    test_engine.dispose()


def _seed_stage5f_data(SessionFactory):
    """Seed 2 competitors, 1 source, 2 processed events, and 1 protected AI Insights snapshot."""
    t_old = datetime(2026, 12, 5, 10, 0, tzinfo=timezone.utc)
    t_new = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)

    with SessionFactory() as db:
        comp_openai = Competitor(
            name="OpenAI",
            slug="openai",
            website_url="https://openai.com",
            industry="Artificial Intelligence",
            is_active=True,
        )
        comp_anthropic = Competitor(
            name="Anthropic",
            slug="anthropic",
            website_url="https://www.anthropic.com",
            industry="Artificial Intelligence",
            is_active=True,
        )
        db.add_all([comp_openai, comp_anthropic])
        db.flush()

        src = Source(
            competitor_id=comp_openai.id,
            source_name="OpenAI News",
            source_type="rss",
            url="https://openai.com/news/rss.xml",
            canonical_url="https://openai.com/news/rss.xml",
            is_active=True,
        )
        db.add(src)
        db.flush()

        specs = [
            (
                comp_openai.id,
                "OpenAI launches Daybreak security & GPT-6.3 Astra",
                "product_launch",
                "high",
                "high",
                t_new,
                "https://openai.com/index/gpt-6-3-astra",
                ["GPT-6.3 Astra launched with agentic coding benchmarks ($4.40 eval cost)."],
            ),
            (
                comp_anthropic.id,
                "Anthropic partners with Arm on Physical AI Standards",
                "partnership",
                "high",
                "high",
                t_old,
                "https://www.anthropic.com/news/arm-hardware-standard",
                ["Anthropic and Arm published open Model Hardware Standard guidance."],
            ),
        ]

        event_ids = []
        doc_ids = []
        for cid, title, cat, imp, conf, dt, url, facts in specs:
            body = f"Verified announcement body for {title}."
            h = compute_content_hash(title, body)
            doc_id = build_event_document_id(h)
            cc = CollectedContent(
                competitor_id=cid,
                source_id=src.id if cid == comp_openai.id else None,
                source_type="rss",
                source_url=url,
                canonical_url=url,
                url_dedup_key=url,
                title=title,
                content=body,
                summary=facts[0],
                content_hash=h,
                published_at=dt,
                collected_at=dt,
                processing_status="processed",
            )
            db.add(cc)
            db.flush()
            ev = CompetitorEvent(
                competitor_id=cid,
                content_id=cc.id,
                title=title,
                summary=facts[0],
                description=facts[0],
                category=cat,
                importance=imp,
                confidence=conf,
                is_relevant=True,
                key_features_json=[title],
                verified_facts_json=facts,
                evidence_quotes_json=[body],
                prices_or_metrics_json=[],
                business_significance="Reinforces enterprise adoption and ecosystem standards.",
                potential_competitive_impact="Shapes developer workflows.",
                evidence_strength_rationale="Official announcement.",
                source_url=url,
                canonical_url=url,
                published_at=dt,
                collected_at=dt,
                extraction_model="qwen/qwen3.8-27b",
                extracted_at=dt,
                hindsight_bank_id="competitoriq-intel",
                hindsight_document_id=doc_id,
                hindsight_status="retained",
                hindsight_items_count=1,
                hindsight_retained_at=dt,
                created_at=dt,
                updated_at=dt,
            )
            db.add(ev)
            db.flush()
            event_ids.append(ev.id)
            doc_ids.append(doc_id)

        # Create a protected AI Insights snapshot row inside existing `reports` table
        protected = Report(
            competitor_id=None,
            title="AI Insights Synthesis (2 insights)",
            report_type=INSIGHTS_REPORT_TYPE,
            summary="Protected AI Insights snapshot summary.",
            content='{"has_analysis": true, "insights": []}',
            hindsight_bank_id="competitoriq-intel",
            based_on_count=2,
            metadata_json={"total_insights": 2},
            created_at=t_new,
        )
        db.add(protected)
        db.commit()
        return comp_openai.id, comp_anthropic.id, event_ids, doc_ids, protected.id


# ---------------------------------------------------------------------------
# 1. AI Intelligence Chat Tests
# ---------------------------------------------------------------------------


def test_chat_workflow_conditional_reflect_traceability_and_error_handling(
    isolated_stage5f_env,
):
    app, client, SessionFactory, _sched, _settings_file = isolated_stage5f_env
    openai_id, _anthropic_id, event_ids, doc_ids, _snap_id = _seed_stage5f_data(SessionFactory)

    # Validation checks
    assert client.post("/api/chat", json={"question": " "}).status_code == 422
    assert (
        client.post(
            "/api/chat",
            json={
                "question": "What happened?",
                "start_date": "2026-12-20T00:00:00Z",
                "end_date": "2026-12-10T00:00:00Z",
            },
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/chat",
            json={"question": "Latest news?", "competitor_ids": [9999]},
        ).status_code
        == 404
    )

    mock_hs = MagicMock(spec=HindsightService)
    mock_hs.default_bank_id = "competitoriq-intel"
    mock_hs.recall_competitor_intelligence = AsyncMock(
        return_value=MemoryRecallOutcome(
            success=True,
            bank_id="competitoriq-intel",
            query="q",
            count=2,
            results=[
                RecalledMemoryItem(
                    id="m1",
                    document_id=doc_ids[0],
                    text="OpenAI released GPT-6.3 Astra and Daybreak enterprise tools.",
                    metadata={
                        "competitor": "OpenAI",
                        "source_url": "https://openai.com/index/gpt-6-3-astra",
                    },
                    occurred_start="2026-12-16T12:00:00+00:00",
                )
            ],
        )
    )
    mock_hs.reflect_competitor_strategy = AsyncMock(
        return_value=MemoryReflectOutcome(
            success=True,
            bank_id="competitoriq-intel",
            query="q",
            text="Across time, OpenAI accelerated model launches while Anthropic aligned hardware standards.",
            based_on_count=9,
        )
    )

    mock_groq = MagicMock(spec=GroqService)
    mock_groq.generate_structured_json = AsyncMock(
        return_value=(
            _GroqChatPayload(
                answer="OpenAI launched GPT-6.3 Astra while Anthropic partnered with Arm.",
                source_evidence_facts=[
                    "OpenAI released GPT-6.3 Astra on Dec 16, 2026.",
                    "Anthropic announced the Arm Model Hardware Standard on Dec 5, 2026.",
                ],
                supporting_event_ids=[event_ids[0], 99999],  # 99999 hallucinated ID must drop cleanly
                historical_context_summary="Historical memories track enterprise agent and hardware expansion.",
                ai_interpretation="Both companies are institutionalizing agent deployment workflows.",
                suggested_actions=["Benchmark GPT-6.3 Astra before migrating production tasks."],
                limitations=None,
            ),
            "qwen/qwen3.8-27b",
        )
    )

    app.dependency_overrides[get_chat_service] = lambda: ChatService(
        groq_service=mock_groq, hindsight_service=mock_hs
    )

    # A. Broad strategic / comparative question triggers BOTH Recall AND Reflect
    broad_resp = client.post(
        "/api/chat",
        json={"question": "Compare OpenAI and Anthropic strategic trends over time"},
    )
    assert broad_resp.status_code == 200
    broad_data = broad_resp.json()
    assert broad_data["status"] == "completed"
    assert broad_data["hindsight"]["recall_used"] is True
    assert broad_data["hindsight"]["recall_success"] is True
    assert broad_data["hindsight"]["recalled_memories_count"] == 2
    assert broad_data["hindsight"]["reflect_used"] is True
    assert broad_data["hindsight"]["reflect_based_on_count"] == 9
    assert [ev["event_id"] for ev in broad_data["supporting_events"]] == [event_ids[0]]
    assert (
        broad_data["supporting_events"][0]["source_url"]
        == "https://openai.com/index/gpt-6-3-astra"
    )

    # B. Focused single-competitor factual lookup skips Reflect conditionally
    mock_hs.reflect_competitor_strategy.reset_mock()
    narrow_resp = client.post(
        "/api/chat",
        json={
            "question": "Did OpenAI ship GPT-6.3 Astra?",
            "competitor_ids": [openai_id],
        },
    )
    assert narrow_resp.status_code == 200
    narrow_data = narrow_resp.json()
    assert narrow_data["hindsight"]["recall_used"] is True
    assert narrow_data["hindsight"]["reflect_used"] is False
    mock_hs.reflect_competitor_strategy.assert_not_called()

    # C. Insufficient evidence window -> skips Groq honestly
    mock_groq.generate_structured_json.reset_mock()
    mock_hs.recall_competitor_intelligence = AsyncMock(
        return_value=MemoryRecallOutcome(
            success=True, bank_id="competitoriq-intel", query="q", count=0, results=[]
        )
    )
    empty_resp = client.post(
        "/api/chat",
        json={
            "question": "What happened in 2020?",
            "start_date": "2020-01-01T00:00:00Z",
            "end_date": "2020-02-01T00:00:00Z",
        },
    )
    assert empty_resp.status_code == 200
    assert empty_resp.json()["status"] == "insufficient_data"
    assert empty_resp.json()["limitations"] is not None
    mock_groq.generate_structured_json.assert_not_called()

    # D. External failure handling: Hindsight fails -> partial_degraded; Groq fails -> 503
    mock_hs.recall_competitor_intelligence = AsyncMock(
        return_value=MemoryRecallOutcome(
            success=False, bank_id="competitoriq-intel", query="q", error="Recall 503"
        )
    )
    degraded = client.post(
        "/api/chat",
        json={"question": "Did OpenAI launch GPT-6.3 Astra?", "competitor_ids": [openai_id]},
    )
    assert degraded.status_code == 200
    assert degraded.json()["status"] == "partial_degraded"
    assert len(degraded.json()["warnings"]) >= 1

    mock_groq.generate_structured_json = AsyncMock(
        side_effect=GroqExtractionError("Simulated Groq 429")
    )
    assert client.post("/api/chat", json={"question": "What happened?"}).status_code == 503


# ---------------------------------------------------------------------------
# 2. Reports, PDF Export & Protected Insights Snapshot Tests
# ---------------------------------------------------------------------------


def test_reports_generate_filter_pdf_export_delete_and_snapshot_protection(
    isolated_stage5f_env,
):
    app, client, SessionFactory, _sched, _settings_file = isolated_stage5f_env
    openai_id, anthropic_id, event_ids, doc_ids, snapshot_id = _seed_stage5f_data(
        SessionFactory
    )

    mock_hs = MagicMock(spec=HindsightService)
    mock_hs.default_bank_id = "competitoriq-intel"
    mock_hs.recall_competitor_intelligence = AsyncMock(
        return_value=MemoryRecallOutcome(
            success=True,
            bank_id="competitoriq-intel",
            query="q",
            count=1,
            results=[
                RecalledMemoryItem(
                    id="rm1",
                    document_id=doc_ids[0],
                    text="OpenAI Astra milestone",
                    metadata={"competitor": "OpenAI", "source_url": "https://openai.com/index/gpt-6-3-astra"},
                )
            ],
        )
    )
    mock_hs.reflect_competitor_strategy = AsyncMock(
        return_value=MemoryReflectOutcome(
            success=True,
            bank_id="competitoriq-intel",
            query="q",
            text="Strategic trajectory reflects accelerating enterprise releases.",
            based_on_count=14,
        )
    )

    mock_groq = MagicMock(spec=GroqService)
    mock_groq.generate_structured_json = AsyncMock(
        return_value=(
            _GroqReportPayload(
                executive_summary="OpenAI & Anthropic expanded enterprise developer and ecosystem moves.",
                key_developments_facts=[
                    "OpenAI shipped GPT-6.3 Astra & Daybreak on Dec 16, 2026.",
                    "Anthropic & Arm co-developed Model Hardware Standard on Dec 5, 2026.",
                ],
                competitor_notes=[
                    _GroqCompSection(
                        competitor_name="OpenAI",
                        analytical_note="Prioritizing flagship multimodal & coding agent releases.",
                    ),
                    _GroqCompSection(
                        competitor_name="Anthropic",
                        analytical_note="Establishing open hardware & ecosystem interoperability.",
                    ),
                ],
                historical_analysis="Hindsight confirms rapid Q4 product & ecosystem cadence.",
                evidence_backed_trends=["Enterprise agent workflow convergence."],
                opportunities_and_risks=["Opportunity: adopt hardware-portable agent abstractions."],
                suggested_actions=["Evaluate GPT-6.3 Astra alongside Arm MHS compatibility."],
                evidence_limitations=None,
                supporting_event_ids=[event_ids[0], event_ids[1]],
            ),
            "qwen/qwen3.8-27b",
        )
    )

    app.dependency_overrides[get_reports_service] = lambda: ReportsService(
        groq_service=mock_groq, hindsight_service=mock_hs
    )

    # A. Protected AI Insights snapshot MUST NOT appear in GET /api/reports or be deletable
    initial_list = client.get("/api/reports")
    assert initial_list.status_code == 200
    assert initial_list.json()["total"] == 0
    assert client.get(f"/api/reports/{snapshot_id}").status_code == 404
    assert client.get(f"/api/reports/{snapshot_id}/pdf").status_code == 404
    del_snap = client.delete(f"/api/reports/{snapshot_id}")
    assert del_snap.status_code == 403

    # B. Generate valid Competitor Overview report across both competitors
    gen_resp = client.post(
        "/api/reports/generate",
        json={
            "report_type": "competitor_overview",
            "competitor_ids": [openai_id, anthropic_id],
            "title": "Q4 AI Brief & Benchmark — Alpha <Beta>",
        },
    )
    assert gen_resp.status_code == 201
    report = gen_resp.json()
    report_id = report["id"]
    assert report["status"] == "completed"
    assert report["hindsight"]["reflect_based_on_count"] == 14
    assert len(report["supporting_events"]) == 2
    assert report["historical_analysis"] == "Hindsight confirms rapid Q4 product & ecosystem cadence."

    # Verify fallback to Hindsight Reflect narrative when Groq omits historical_analysis near token ceiling
    mock_groq.generate_structured_json = AsyncMock(
        return_value=(
            _GroqReportPayload(
                executive_summary="Market trends continue toward enterprise automation.",
                historical_analysis="",
                key_developments_facts=["OpenAI launched GPT-6.3 Astra."],
                competitor_notes=[],
                evidence_backed_trends=["Enterprise agent adoption."],
                opportunities_and_risks=[],
                suggested_actions=[],
                evidence_limitations=None,
                supporting_event_ids=[event_ids[0]],
            ),
            "qwen/qwen3.8-27b",
        )
    )
    fallback_rep = client.post(
        "/api/reports/generate",
        json={"report_type": "market_trends", "competitor_ids": [openai_id]},
    )
    assert fallback_rep.status_code == 201
    assert (
        fallback_rep.json()["historical_analysis"]
        == "Strategic trajectory reflects accelerating enterprise releases."
    )
    assert client.delete(f"/api/reports/{fallback_rep.json()['id']}").status_code == 200

    # C. Pricing Changes report with ZERO pricing events must report insufficient_data WITHOUT calling Groq
    mock_groq.generate_structured_json.reset_mock()
    pricing_resp = client.post(
        "/api/reports/generate",
        json={"report_type": "pricing_changes", "competitor_ids": [openai_id]},
    )
    assert pricing_resp.status_code == 201
    assert pricing_resp.json()["status"] == "insufficient_data"
    assert "Insufficient evidence available" in pricing_resp.json()["executive_summary"]
    mock_groq.generate_structured_json.assert_not_called()
    pricing_id = pricing_resp.json()["id"]

    # D. List filters & retrieval
    assert client.get("/api/reports").json()["total"] == 2
    assert client.get("/api/reports?report_type=pricing_changes").json()["total"] == 1
    assert client.get("/api/reports?search=Benchmark").json()["total"] == 1
    assert client.get(f"/api/reports/{report_id}").status_code == 200

    # E. Real ReportLab PDF export returns downloadable application/pdf starting with %PDF-
    pdf_resp = client.get(f"/api/reports/{report_id}/pdf")
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"].startswith("application/pdf")
    assert f"competitoriq-report-{report_id}.pdf" in pdf_resp.headers.get("content-disposition", "")
    assert pdf_resp.content.startswith(b"%PDF-")
    assert len(pdf_resp.content) > 1500

    # F. Deleting user reports leaves CompetitorEvents and protected AI Insights snapshot untouched
    assert client.delete(f"/api/reports/{pricing_id}").status_code == 200
    assert client.delete(f"/api/reports/{report_id}").status_code == 200
    assert client.get("/api/reports").json()["total"] == 0
    with SessionFactory() as db:
        assert len(db.scalars(select(CompetitorEvent)).all()) == 2
        assert db.get(Report, snapshot_id) is not None


# ---------------------------------------------------------------------------
# 3. Settings, Scheduler Synchronization & Secret Redaction Tests
# ---------------------------------------------------------------------------


def test_settings_persistence_scheduler_updates_and_secret_redaction(
    isolated_stage5f_env,
):
    app, client, SessionFactory, scheduler, settings_file = isolated_stage5f_env
    _seed_stage5f_data(SessionFactory)

    mock_hs = MagicMock(spec=HindsightService)
    mock_hs._api_key = "hs_secret_abc123"
    mock_hs.base_url = "https://api.hindsight.vectorize.io"
    mock_hs.default_bank_id = "competitoriq-intel"
    mock_hs.get_bank_inventory = AsyncMock(
        return_value={
            "bank_id": "competitoriq-intel",
            "base_url": "https://api.hindsight.vectorize.io",
            "sdk_version": "1.3.2",
            "connected": True,
            "api_version": "0.4.2",
            "documents_total": 24,
            "documents_total_is_estimate": False,
            "memories_total": 261,
            "error": None,
        }
    )

    mock_groq = MagicMock(spec=GroqService)
    mock_groq._api_key = "gsk_secret_xyz987"
    mock_groq.check_connectivity = AsyncMock(
        side_effect=RuntimeError("Simulated Groq failure with gsk_secret_xyz987")
    )

    app.dependency_overrides[get_settings_hindsight_service] = lambda: mock_hs
    app.dependency_overrides[get_settings_groq_service] = lambda: mock_groq
    app.dependency_overrides[_get_groq_service] = lambda: mock_groq
    app.dependency_overrides[_get_hindsight_service] = lambda: mock_hs

    # A. GET /api/settings exposes safe status, MySQL counts, and Hindsight inventory without leaking keys
    get_resp = client.get("/api/settings")
    assert get_resp.status_code == 200
    data = get_resp.json()
    assert "gsk_secret_xyz987" not in str(data)
    assert "hs_secret_abc123" not in str(data)
    assert data["ai"]["provider_status"] == "error"
    assert data["hindsight"]["connected"] is True
    assert data["hindsight"]["bank_documents_count"] == 24
    assert data["hindsight"]["mysql_retained_events"] == 2
    assert data["monitoring"]["source_count"] == 1
    assert data["monitoring"]["scheduler_running"] is False

    # B. Invalid interval -> 422
    assert (
        client.put("/api/settings", json={"monitoring_interval_minutes": 0}).status_code
        == 422
    )
    assert (
        client.put("/api/settings", json={"monitoring_interval_minutes": 20000}).status_code
        == 422
    )

    # C. Enabling scheduler + changing interval dynamically registers ONE APScheduler job cleanly
    upd_resp = client.put(
        "/api/settings",
        json={
            "app_name": "CompetitorIQ Enterprise",
            "date_format": "iso",
            "default_dashboard_date_range": "7d",
            "timezone": "UTC",
            "monitoring_enabled": True,
            "monitoring_interval_minutes": 30,
            "monitoring_max_items_to_extract": 5,
            "chat_reflect_enabled": False,
        },
    )
    assert upd_resp.status_code == 200
    upd_data = upd_resp.json()
    assert settings_file.exists()
    assert upd_data["general"]["app_name"] == "CompetitorIQ Enterprise"
    assert upd_data["general"]["date_format"] == "iso"
    assert upd_data["general"]["default_dashboard_date_range"] == "7d"
    assert upd_data["general"]["timezone"] == "UTC"
    assert upd_data["monitoring"]["enabled"] is True
    assert upd_data["monitoring"]["interval_minutes"] == 30
    assert upd_data["monitoring"]["max_items_to_extract"] == 5
    assert upd_data["monitoring"]["scheduler_running"] is True
    assert upd_data["ai"]["chat_reflect_enabled"] is False
    assert AppSettingsService.get_effective_max_items_to_extract(settings_path=settings_file) == 5

    # Reschedule existing running scheduler to 45 min -> still only 1 job registered!
    resched_resp = client.put("/api/settings", json={"monitoring_interval_minutes": 45})
    assert resched_resp.status_code == 200
    assert len(scheduler._scheduler.get_jobs()) == 1
    assert scheduler._scheduler.get_job(MONITORING_JOB_ID) is not None
    assert resched_resp.json()["monitoring"]["interval_minutes"] == 45

    # Disable scheduler -> shuts down cleanly
    pause_resp = client.put("/api/settings", json={"monitoring_enabled": False})
    assert pause_resp.status_code == 200
    assert pause_resp.json()["monitoring"]["enabled"] is False
    assert pause_resp.json()["monitoring"]["scheduler_running"] is False
