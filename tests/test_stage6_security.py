"""Stage 6B comprehensive security test suite covering auth, rate limits, SSRF, and hardening."""

import json
import socket
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import requests
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from ai_engine.groq_client import GroqService
from ai_engine.hindsight_service import HindsightService
from ai_engine.schemas import MemoryRecallOutcome, MemoryReflectOutcome
from backend.config import get_settings
from backend.database import Base, init_db
from backend.main import create_app
from backend.models import CollectedContent, Competitor, CompetitorEvent, Notification, Report, Source
from backend.routers.chat import get_chat_service
from backend.routers.comparison import get_comparison_service
from backend.routers.insights import get_insights_service
from backend.routers.monitoring import get_monitoring_service
from backend.routers.reports import get_reports_service
from backend.routers.settings import (
    get_app_settings_path,
    get_settings_groq_service,
    get_settings_hindsight_service,
)
from backend.routers.system import _get_groq_service, _get_hindsight_service
from backend.security import (
    SlidingWindowRateLimiter,
    extract_client_ip,
    sanitize_public_error,
)
from backend.services.chat_service import ChatService, _GroqChatPayload
from backend.services.comparison_service import ComparisonService, _GroqComparisonPayload, _GroqDimSynthesis
from backend.services.insights_service import (
    InsightsService,
    IntelligenceSynthesisError,
    _GroqInsightItem,
    _GroqInsightsPayload,
)
from backend.services.monitoring_service import MonitoringService
from backend.services.reports_service import ReportsService, _GroqReportPayload
from backend.services.scheduler_service import MonitoringSchedulerService
from data_collector.http_client import (
    CollectorHttpError,
    CollectorSSRFError,
    PoliteHttpClient,
)
from data_collector.normalizer import compute_content_hash
from data_collector.url_security import SSRFBlockedError, validate_public_http_url


@pytest.fixture(autouse=True)
def _reset_settings_cache_after_test():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _build_isolated_security_app(tmp_path, monkeypatch, env_vars: dict[str, str]):
    """Construct an isolated TestClient + SQLite DB configured with the given env vars."""
    for k, v in env_vars.items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()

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
    MonitoringService.reset_execution_state()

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

    from backend.database import get_db

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_app_settings_path] = lambda: tmp_path / "app_settings.json"
    return app, TestingSessionLocal, test_engine


def _seed_two_competitors_and_events(SessionFactory) -> dict[str, int]:
    t1 = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
    with SessionFactory() as db:
        c1 = Competitor(name="OpenAI", slug="openai", website_url="https://openai.com", industry="AI", is_active=True)
        c2 = Competitor(name="Anthropic", slug="anthropic", website_url="https://www.anthropic.com", industry="AI", is_active=True)
        db.add_all([c1, c2])
        db.flush()
        s1 = Source(
            competitor_id=c1.id,
            source_name="OpenAI RSS",
            source_type="rss",
            url="https://openai.com/news/rss.xml",
            canonical_url="https://openai.com/news/rss.xml",
            max_items=5,
            is_active=True,
        )
        db.add(s1)
        db.flush()
        cc1 = CollectedContent(
            competitor_id=c1.id,
            source_id=s1.id,
            source_type="rss",
            source_url="https://openai.com/index/alpha-model",
            canonical_url="https://openai.com/index/alpha-model",
            url_dedup_key="https://openai.com/index/alpha-model",
            title="Alpha Model Launch 100% Faster",
            content="Alpha model cuts latency by 100% with enterprise pricing_v2.",
            summary="Alpha model release",
            content_hash=compute_content_hash("Alpha", "Alpha model release"),
            published_at=t1,
            collected_at=t1,
            processing_status="processed",
        )
        cc2 = CollectedContent(
            competitor_id=c2.id,
            source_id=s1.id,
            source_type="rss",
            source_url="https://www.anthropic.com/news/claude-update",
            canonical_url="https://www.anthropic.com/news/claude-update",
            url_dedup_key="https://www.anthropic.com/news/claude-update",
            title="Claude Enterprise Speed Benchmark",
            content="Claude improves enterprise agent reliability and pricing_v3.",
            summary="Claude update",
            content_hash=compute_content_hash("Claude", "Claude update"),
            published_at=t2,
            collected_at=t2,
            processing_status="processed",
        )
        db.add_all([cc1, cc2])
        db.flush()
        ev1 = CompetitorEvent(
            competitor_id=c1.id,
            content_id=cc1.id,
            title="Alpha Model Launch 100% Faster",
            summary="Alpha model cuts latency by 100% with pricing_v2 tier.",
            description="OpenAI announced Alpha model.",
            category="product_launch",
            importance="high",
            confidence="high",
            is_relevant=True,
            verified_facts_json=["Alpha cuts latency by 100%."],
            business_significance="Important inference step.",
            potential_competitive_impact="Strong API positioning.",
            evidence_strength_rationale="Official announcement.",
            source_url=cc1.source_url,
            canonical_url=cc1.canonical_url,
            published_at=t1,
            collected_at=t1,
            extracted_at=t1,
            extraction_model="qwen/qwen3.8-27b",
            hindsight_bank_id="competitoriq-intel",
            hindsight_document_id="ciq-sec-1",
            hindsight_status="retained",
        )
        ev2 = CompetitorEvent(
            competitor_id=c2.id,
            content_id=cc2.id,
            title="Claude Enterprise Benchmark",
            summary="Claude adds enterprise capability.",
            description="Anthropic announced Claude update.",
            category="feature_update",
            importance="medium",
            confidence="high",
            is_relevant=True,
            verified_facts_json=["Claude improves agent workflows."],
            business_significance="Enterprise retention.",
            potential_competitive_impact="Steady platform moat.",
            evidence_strength_rationale="Official blog.",
            source_url=cc2.source_url,
            canonical_url=cc2.canonical_url,
            published_at=t2,
            collected_at=t2,
            extracted_at=t2,
            extraction_model="qwen/qwen3.8-27b",
            hindsight_bank_id="competitoriq-intel",
            hindsight_document_id="ciq-sec-2",
            hindsight_status="retained",
        )
        notif = Notification(
            competitor_id=c1.id,
            title="High-Impact Update",
            message="Alpha launched.",
            severity="high",
            is_read=False,
            created_at=t2,
        )
        rep = Report(
            competitor_id=c1.id,
            title="Saved Executive Brief",
            report_type="executive_brief",
            summary="Brief summary.",
            content=json.dumps(
                {
                    "id": 1,
                    "title": "Saved Executive Brief",
                    "report_type": "executive_brief",
                    "report_type_label": "Executive Brief",
                    "generated_at": t2.isoformat(),
                    "selected_competitors": ["OpenAI"],
                    "competitor_ids": [c1.id],
                    "status": "completed",
                    "executive_summary": "Brief summary.",
                    "key_developments_facts": ["Alpha launched."],
                    "competitor_observations": [],
                    "historical_analysis": "Consistent progress.",
                    "evidence_backed_trends": ["Inference speedups."],
                    "opportunities_and_risks": ["API margins."],
                    "suggested_actions": ["Evaluate latency benchmarks."],
                    "supporting_events": [],
                    "historical_memories": [],
                    "hindsight": {"bank_id": "competitoriq-intel", "recall_used": True, "recall_success": True},
                    "warnings": [],
                }
            ),
            hindsight_bank_id="competitoriq-intel",
            based_on_count=1,
            metadata_json={"competitor_ids": [c1.id], "competitor_names": ["OpenAI"], "status": "completed"},
            created_at=t2,
        )
        db.add_all([ev1, ev2, notif, rep])
        db.commit()
        return {
            "c1_id": c1.id,
            "c2_id": c2.id,
            "s1_id": s1.id,
            "ev1_id": ev1.id,
            "ev2_id": ev2.id,
            "notif_id": notif.id,
            "rep_id": rep.id,
        }


def _mock_chat_service() -> ChatService:
    groq = MagicMock(spec=GroqService)
    groq.generate_structured_json = AsyncMock(
        return_value=(
            _GroqChatPayload(
                answer="OpenAI and Anthropic released enterprise updates.",
                source_evidence_facts=["Alpha cuts latency by 100%."],
                supporting_event_ids=[],
                historical_context_summary="Consistent model release cadence.",
                ai_interpretation="Competition focuses on latency.",
                suggested_actions=["Monitor pricing updates."],
            ),
            "qwen/qwen3.8-27b",
        )
    )
    hs = MagicMock(spec=HindsightService)
    hs.recall_competitor_intelligence = AsyncMock(
        return_value=MemoryRecallOutcome(
            success=True, bank_id="competitoriq-intel", query="mock query", count=0, results=[]
        )
    )
    hs.reflect_competitor_strategy = AsyncMock(
        return_value=MemoryReflectOutcome(
            success=True, bank_id="competitoriq-intel", query="mock reflect", text="Steady releases.", based_on_count=1
        )
    )
    return ChatService(groq_service=groq, hindsight_service=hs)


def _mock_comparison_service() -> ComparisonService:
    groq = MagicMock(spec=GroqService)
    groq.generate_structured_json = AsyncMock(
        return_value=(
            _GroqComparisonPayload(
                overview_facts=["Both released updates."],
                overview_interpretation="Active competition.",
                dimensions=[
                    _GroqDimSynthesis(
                        dimension_key="product_launches",
                        factual_summary="Alpha Model launched.",
                        ai_interpretation="Faster release cycle.",
                    )
                ],
            ),
            "qwen/qwen3.8-27b",
        )
    )
    hs = MagicMock(spec=HindsightService)
    hs.recall_competitor_intelligence = AsyncMock(
        return_value=MemoryRecallOutcome(
            success=True, bank_id="competitoriq-intel", query="mock cmp recall", count=0, results=[]
        )
    )
    hs.reflect_competitor_strategy = AsyncMock(
        return_value=MemoryReflectOutcome(
            success=True, bank_id="competitoriq-intel", query="mock cmp reflect", text="Active.", based_on_count=1
        )
    )
    return ComparisonService(groq_service=groq, hindsight_service=hs)


def _mock_ok_monitoring_service() -> MagicMock:
    svc = MagicMock(spec=MonitoringService)
    svc.run_monitoring = AsyncMock(
        return_value={
            "trigger_type": "manual",
            "status": "completed",
            "started_at": datetime.now(timezone.utc).isoformat(),
            "completed_at": datetime.now(timezone.utc).isoformat(),
            "processing_duration_seconds": 0.05,
            "sources_checked": 0,
            "items_collected": 0,
            "duplicate_items_skipped": 0,
            "items_successfully_extracted": 0,
            "events_saved": 0,
            "irrelevant_items_skipped": 0,
            "extraction_failures": 0,
            "rate_limited_failures": 0,
            "rate_limit_paused": False,
            "hindsight_retention_successes": 0,
            "hindsight_retention_failures": 0,
            "hindsight_duplicates_skipped": 0,
            "hindsight_retries_attempted": 0,
            "hindsight_retries_succeeded": 0,
            "collection_errors": [],
            "processing_errors": [],
        }
    )
    return svc


# ---------------------------------------------------------------------------
# 1–7. Admin Auth, Dev Bypass, Public Endpoints & Scheduler Independence
# ---------------------------------------------------------------------------


def test_admin_key_missing_fails_closed_in_production(tmp_path, monkeypatch):
    app, SessionFactory, engine = _build_isolated_security_app(
        tmp_path,
        monkeypatch,
        {"APP_ENV": "production", "ADMIN_API_KEY": ""},
    )
    ids = _seed_two_competitors_and_events(SessionFactory)
    with TestClient(app) as client:
        assert client.post("/api/competitors", json={"name": "FailClosed"}).status_code == 401
        assert client.put("/api/settings", json={"app_name": "X"}).status_code == 401
        assert client.post("/api/monitoring/run", json={}).status_code == 401
        assert client.post("/api/insights/analyze", json={}).status_code == 401
        assert client.post("/api/reports/generate", json={"report_type": "executive_brief"}).status_code == 401
        assert client.post(f"/api/notifications/{ids['notif_id']}/read").status_code == 401
        assert client.post("/api/notifications/read-all").status_code == 401
        # Even sending a guess header fails closed
        assert (
            client.post(
                "/api/competitors",
                json={"name": "FailClosed"},
                headers={"X-Admin-Key": "anything"},
            ).status_code
            == 401
        )
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_admin_key_dev_bypass_only_when_development_and_unset(tmp_path, monkeypatch):
    app_open, _sf, eng1 = _build_isolated_security_app(
        tmp_path, monkeypatch, {"APP_ENV": "development", "ADMIN_API_KEY": ""}
    )
    with TestClient(app_open) as client:
        resp = client.post("/api/competitors", json={"name": "Local Dev Co"})
        assert resp.status_code == 201
    Base.metadata.drop_all(bind=eng1)
    eng1.dispose()

    # If ADMIN_API_KEY IS set in development, missing key MUST be rejected
    app_locked, _sf2, eng2 = _build_isolated_security_app(
        tmp_path,
        monkeypatch,
        {"APP_ENV": "development", "ADMIN_API_KEY": "unit-test-admin-key-123"},
    )
    with TestClient(app_locked) as client:
        assert client.post("/api/competitors", json={"name": "Locked"}).status_code == 401
        ok = client.post(
            "/api/competitors",
            json={"name": "Locked"},
            headers={"X-Admin-Key": "unit-test-admin-key-123"},
        )
        assert ok.status_code == 201
    Base.metadata.drop_all(bind=eng2)
    eng2.dispose()


def test_all_protected_endpoints_reject_missing_and_wrong_keys_and_accept_valid(tmp_path, monkeypatch):
    admin_secret = "phase6-test-admin-secret-9988"
    app, SessionFactory, engine = _build_isolated_security_app(
        tmp_path,
        monkeypatch,
        {"APP_ENV": "production", "ADMIN_API_KEY": admin_secret, "FRONTEND_ORIGIN": "https://competitoriq-two.vercel.app"},
    )
    ids = _seed_two_competitors_and_events(SessionFactory)

    mock_insights = MagicMock(spec=InsightsService)
    mock_insights.analyze_insights = AsyncMock(side_effect=IntelligenceSynthesisError("mock stop"))
    mock_reports = MagicMock(spec=ReportsService)
    mock_reports.generate_report = AsyncMock(side_effect=IntelligenceSynthesisError("mock stop"))
    app.dependency_overrides[get_insights_service] = lambda: mock_insights
    app.dependency_overrides[get_reports_service] = lambda: mock_reports
    app.dependency_overrides[get_monitoring_service] = _mock_ok_monitoring_service

    protected_calls = [
        ("POST", "/api/competitors", {"name": "NewCo", "website_url": "https://newco.example.com"}),
        ("PUT", f"/api/competitors/{ids['c1_id']}", {"description": "Updated"}),
        ("DELETE", f"/api/competitors/{ids['c2_id']}", None),
        ("POST", f"/api/competitors/{ids['c1_id']}/sources", {"source_name": "Feed", "source_type": "rss", "url": "https://openai.com/feed.xml"}),
        ("PUT", f"/api/competitors/{ids['c1_id']}/sources/{ids['s1_id']}", {"is_active": False}),
        ("DELETE", f"/api/competitors/{ids['c1_id']}/sources/{ids['s1_id']}", None),
        ("POST", "/api/monitoring/run", {}),
        ("PUT", "/api/settings", {"app_name": "CompetitorIQ"}),
        ("POST", "/api/insights/analyze", {}),
        ("POST", "/api/reports/generate", {"report_type": "executive_brief"}),
        ("DELETE", f"/api/reports/{ids['rep_id']}", None),
        ("POST", f"/api/notifications/{ids['notif_id']}/read", None),
        ("POST", "/api/notifications/read-all", None),
    ]

    with TestClient(app) as client:
        for method, path, payload in protected_calls:
            no_hdr = client.request(method, path, json=payload)
            assert no_hdr.status_code == 401, f"{method} {path} should fail without X-Admin-Key"

            bad_hdr = client.request(
                method, path, json=payload, headers={"X-Admin-Key": "wrong-key"}
            )
            assert bad_hdr.status_code == 401, f"{method} {path} should reject wrong key"

        # Verify valid key authorizes representative operations
        headers = {"X-Admin-Key": admin_secret}
        created = client.post(
            "/api/competitors",
            json={"name": "ValidCo", "website_url": "https://validco.example.com"},
            headers=headers,
        )
        assert created.status_code == 201
        assert client.put("/api/settings", json={"app_name": "CompetitorIQ"}, headers=headers).status_code == 200
        assert client.post("/api/monitoring/run", json={}, headers=headers).status_code == 200
        assert client.post(f"/api/notifications/{ids['notif_id']}/read", headers=headers).status_code == 200
        assert client.post("/api/notifications/read-all", headers=headers).status_code == 200
        assert client.delete(f"/api/reports/{ids['rep_id']}", headers=headers).status_code == 200

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_public_gets_chat_comparison_and_scheduler_work_without_admin_key(tmp_path, monkeypatch):
    app, SessionFactory, engine = _build_isolated_security_app(
        tmp_path,
        monkeypatch,
        {
            "APP_ENV": "production",
            "ADMIN_API_KEY": "prod-admin-key-xyz",
            "FRONTEND_ORIGIN": "https://competitoriq-two.vercel.app",
            "GROQ_API_KEY": "placeholder",
            "HINDSIGHT_API_KEY": "placeholder",
        },
    )
    ids = _seed_two_competitors_and_events(SessionFactory)
    app.dependency_overrides[get_chat_service] = _mock_chat_service
    app.dependency_overrides[get_comparison_service] = _mock_comparison_service

    public_gets = [
        "/api/health",
        "/api/system/status",
        "/api/dashboard",
        "/api/competitors",
        f"/api/competitors/{ids['c1_id']}",
        "/api/intelligence/events",
        "/api/insights",
        "/api/timeline",
        "/api/reports",
        f"/api/reports/{ids['rep_id']}",
        f"/api/reports/{ids['rep_id']}/pdf",
        "/api/notifications",
        "/api/settings",
        "/api/monitoring/status",
    ]
    with TestClient(app) as client:
        for path in public_gets:
            resp = client.get(path)
            assert resp.status_code == 200, f"Public GET {path} unexpectedly returned {resp.status_code}"

        chat_resp = client.post("/api/chat", json={"question": "What happened recently?"})
        assert chat_resp.status_code == 200

        cmp_resp = client.post(
            "/api/comparison",
            json={"competitor_ids": [ids["c1_id"], ids["c2_id"]]},
        )
        assert cmp_resp.status_code == 200

    # Scheduled APScheduler execution operates directly via MonitoringService without HTTP auth
    fake_mon = _mock_ok_monitoring_service()
    sched = MonitoringSchedulerService(
        session_factory=SessionFactory,
        monitoring_service_factory=lambda: fake_mon,
        enabled=True,
        interval_minutes=60,
    )
    import asyncio
    asyncio.run(sched.run_scheduled_job())
    assert fake_mon.run_monitoring.await_count == 1

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


# ---------------------------------------------------------------------------
# 8–10. Option A Rate Limiting, Trusted Proxy XFF & Global AI Budget
# ---------------------------------------------------------------------------


def test_public_ai_per_ip_rate_limit_minute_and_hour(tmp_path, monkeypatch):
    # Unit verification of dual sliding windows (5/min and 15/hour)
    clock = [1000.0]
    limiter = SlidingWindowRateLimiter(per_minute=5, per_hour=15, clock_fn=lambda: clock[0])

    # First 5 in minute 0 allowed, 6th blocked
    for _ in range(5):
        allowed, _, _ = limiter.check_and_consume("198.51.100.1")
        assert allowed is True
    allowed, retry, reason = limiter.check_and_consume("198.51.100.1")
    assert allowed is False
    assert reason == "per_minute_exceeded"
    assert retry >= 1

    # Advance 65s x 2 windows -> reaches 15 total in hour, 16th blocked by hourly limit
    clock[0] += 65.0
    for _ in range(5):
        assert limiter.check_and_consume("198.51.100.1")[0] is True
    clock[0] += 65.0
    for _ in range(5):
        assert limiter.check_and_consume("198.51.100.1")[0] is True
    clock[0] += 65.0
    allowed_hr, retry_hr, reason_hr = limiter.check_and_consume("198.51.100.1")
    assert allowed_hr is False
    assert reason_hr == "per_hour_exceeded"
    assert retry_hr > 60

    # End-to-end HTTP 429 verification on Chat and Comparison endpoints
    app, SessionFactory, engine = _build_isolated_security_app(
        tmp_path,
        monkeypatch,
        {"APP_ENV": "production", "PUBLIC_AI_RATE_LIMIT_PER_MINUTE": "5", "PUBLIC_AI_RATE_LIMIT_PER_HOUR": "15", "GLOBAL_AI_MAX_REQUESTS_PER_HOUR": "100"},
    )
    ids = _seed_two_competitors_and_events(SessionFactory)
    app.dependency_overrides[get_chat_service] = _mock_chat_service
    app.dependency_overrides[get_comparison_service] = _mock_comparison_service

    with TestClient(app) as client:
        for i in range(5):
            r = client.post(
                "/api/chat" if i % 2 == 0 else "/api/comparison",
                json={"question": "Hello"} if i % 2 == 0 else {"competitor_ids": [ids["c1_id"], ids["c2_id"]]},
                headers={"X-Forwarded-For": "203.0.113.50"},
            )
            assert r.status_code == 200
        blocked = client.post(
            "/api/chat",
            json={"question": "6th call"},
            headers={"X-Forwarded-For": "203.0.113.50"},
        )
        assert blocked.status_code == 429
        assert "Retry-After" in blocked.headers
        assert "Rate limit exceeded" in blocked.json()["detail"]

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_spoofed_xff_cannot_bypass_rate_limit_and_trusted_proxy_hops(tmp_path, monkeypatch):
    app, SessionFactory, engine = _build_isolated_security_app(
        tmp_path,
        monkeypatch,
        {"APP_ENV": "production", "TRUST_PROXY_HEADERS": "true", "TRUSTED_PROXY_HOPS": "1", "PUBLIC_AI_RATE_LIMIT_PER_MINUTE": "5"},
    )
    _seed_two_competitors_and_events(SessionFactory)
    app.dependency_overrides[get_chat_service] = _mock_chat_service

    # Verify rightmost trusted hop extraction directly
    fake_req = SimpleNamespace(
        client=SimpleNamespace(host="100.64.0.10"),
        headers={"x-forwarded-for": "9.9.9.9, 1.2.3.4, 198.51.100.77"},
    )
    assert extract_client_ip(fake_req) == "198.51.100.77"

    with TestClient(app) as client:
        # Attacker varies spoofed leftmost IPs while Railway proxy always appends real client IP on the right
        for idx in range(5):
            r = client.post(
                "/api/chat",
                json={"question": f"Attempt {idx}"},
                headers={"X-Forwarded-For": f"10.99.0.{idx}, 198.51.100.88"},
            )
            assert r.status_code == 200

        spoof_blocked = client.post(
            "/api/chat",
            json={"question": "Bypass attempt"},
            headers={"X-Forwarded-For": "45.33.22.11, 198.51.100.88"},
        )
        assert spoof_blocked.status_code == 429

    # When TRUST_PROXY_HEADERS=false, XFF is completely ignored
    monkeypatch.setenv("TRUST_PROXY_HEADERS", "false")
    get_settings.cache_clear()
    direct_req = SimpleNamespace(
        client=SimpleNamespace(host="198.51.100.99"),
        headers={"x-forwarded-for": "203.0.113.1"},
    )
    assert extract_client_ip(direct_req) == "198.51.100.99"

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_global_ai_budget_circuit_breaker_across_distributed_ips(tmp_path, monkeypatch):
    app, SessionFactory, engine = _build_isolated_security_app(
        tmp_path,
        monkeypatch,
        {"APP_ENV": "production", "PUBLIC_AI_RATE_LIMIT_PER_MINUTE": "5", "GLOBAL_AI_MAX_REQUESTS_PER_HOUR": "3"},
    )
    _seed_two_competitors_and_events(SessionFactory)
    app.dependency_overrides[get_chat_service] = _mock_chat_service

    with TestClient(app) as client:
        # 3 distinct IPs exhaust global hourly AI budget of 3
        for idx in range(3):
            ok = client.post(
                "/api/chat",
                json={"question": f"Q {idx}"},
                headers={"X-Forwarded-For": f"198.51.100.{10 + idx}"},
            )
            assert ok.status_code == 200

        # 4th IP still triggers global circuit breaker cleanly
        breaker = client.post(
            "/api/chat",
            json={"question": "Q 4"},
            headers={"X-Forwarded-For": "198.51.100.99"},
        )
        assert breaker.status_code == 429
        assert "AI capacity budget temporarily reached" in breaker.json()["detail"]

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


# ---------------------------------------------------------------------------
# 11–14. SSRF Protection, Collector Size Limits, Request Body & Schema Bounds
# ---------------------------------------------------------------------------


def test_ssrf_blocked_at_registration_fetch_dns_rebinding_and_redirects(tmp_path, monkeypatch):
    blocked_urls = [
        "http://127.0.0.1/admin",
        "http://localhost/health",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5/feed.xml",
        "http://172.16.0.12/internal",
        "http://192.168.1.50/rss",
        "http://[::1]:8000/",
        "http://mysql:3306/",
        "http://internal.service.internal/rss.xml",
        "http://metadata.google.internal/computeMetadata/v1/",
        "https://user:pass@openai.com/news/rss.xml",
        "file:///etc/passwd",
        "http://2130706433/",
    ]
    for bad_url in blocked_urls:
        with pytest.raises(SSRFBlockedError):
            validate_public_http_url(bad_url, resolve_dns=False)

    # DNS rebinding simulation returning loopback 127.0.0.1
    with patch("data_collector.url_security.socket.getaddrinfo") as mock_dns:
        mock_dns.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))
        ]
        with pytest.raises(SSRFBlockedError):
            validate_public_http_url("https://rebind.evil.test/feed.xml", resolve_dns=True)

    # Registration rejection via FastAPI API (422)
    app, SessionFactory, engine = _build_isolated_security_app(
        tmp_path,
        monkeypatch,
        {"APP_ENV": "development", "ADMIN_API_KEY": ""},
    )
    ids = _seed_two_competitors_and_events(SessionFactory)
    with TestClient(app) as client:
        for ssrf_url in (
            "http://127.0.0.1:8000/api/health",
            "http://169.254.169.254/latest/meta-data/",
            "http://10.0.0.2/rss.xml",
            "http://mysql.railway.internal/status",
        ):
            r = client.post(
                f"/api/competitors/{ids['c1_id']}/sources",
                json={"source_name": "Bad SSRF", "source_type": "rss", "url": ssrf_url},
            )
            assert r.status_code == 422, f"Expected 422 registering SSRF URL {ssrf_url}"

    # Collector HTTP redirect hopping from public URL -> 169.254.169.254 MUST fail before fetch
    class _RedirectMockSession:
        def __init__(self) -> None:
            self.headers = {}
            self.fetched_urls: list[str] = []

        def get(self, url, timeout=None, allow_redirects=True):
            self.fetched_urls.append(url)
            resp = requests.Response()
            resp.url = url
            if url.endswith("/robots.txt"):
                resp.status_code = 200
                resp._content = b"User-agent: *\nAllow: /\n"
                return resp
            resp.status_code = 302
            resp.headers["Location"] = "http://169.254.169.254/latest/meta-data/"
            resp._content = b""
            return resp

        def close(self) -> None:
            pass

    mock_session = _RedirectMockSession()
    collector_client = PoliteHttpClient(session=mock_session, rate_limit_seconds=0.0)
    with pytest.raises(CollectorSSRFError):
        collector_client.get("https://public.example/redirect-me")
    assert all("169.254.169.254" not in u for u in mock_session.fetched_urls)

    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_collector_response_size_limit_aborts_oversized_payload():
    class _LargeBodySession:
        def __init__(self) -> None:
            self.headers = {}

        def get(self, url, timeout=None, allow_redirects=False, stream=False):
            resp = requests.Response()
            resp.url = url
            resp.status_code = 200
            if url.endswith("/robots.txt"):
                resp._content = b"User-agent: *\nAllow: /\n"
            else:
                resp._content = b"A" * 5000
            return resp

        def close(self) -> None:
            pass

    client = PoliteHttpClient(
        session=_LargeBodySession(),
        rate_limit_seconds=0.0,
        max_response_bytes=2048,
    )
    with pytest.raises(CollectorHttpError, match="maximum size limit"):
        client.get("https://public.example/huge-feed.xml")

    # Streaming chunked response without Content-Length header MUST also abort mid-stream
    class _StreamingOverflowSession:
        def __init__(self) -> None:
            self.headers = {}
            self.raw_closed = False

        def get(self, url, timeout=None, allow_redirects=False, stream=False):
            resp = requests.Response()
            resp.url = url
            resp.status_code = 200
            if url.endswith("/robots.txt"):
                resp._content = b"User-agent: *\nAllow: /\n"
                return resp

            outer = self

            class _FakeRaw:
                def close(self_raw) -> None:
                    outer.raw_closed = True

            resp.raw = _FakeRaw()
            resp._content = False
            resp.iter_content = lambda chunk_size=65536: iter([b"B" * 1500, b"B" * 1500])
            return resp

        def close(self) -> None:
            pass

    stream_session = _StreamingOverflowSession()
    stream_client = PoliteHttpClient(
        session=stream_session,
        rate_limit_seconds=0.0,
        max_response_bytes=2048,
    )
    with pytest.raises(CollectorHttpError, match="maximum size limit"):
        stream_client.get("https://public.example/stream-huge.xml")
    assert stream_session.raw_closed is True


def test_api_max_request_body_size_and_competitor_schema_bounds(tmp_path, monkeypatch):
    app, _sf, engine = _build_isolated_security_app(
        tmp_path,
        monkeypatch,
        {"APP_ENV": "development", "ADMIN_API_KEY": "", "MAX_REQUEST_BODY_BYTES": "2048"},
    )
    with TestClient(app) as client:
        # > 2048 bytes request rejected cleanly with HTTP 413 + security headers
        oversized = client.post(
            "/api/competitors",
            json={"name": "BigCo", "description": "x" * 3000},
        )
        assert oversized.status_code == 413
        assert oversized.json()["error"] == "payload_too_large"
        assert oversized.headers.get("x-content-type-options") == "nosniff"

    # Reset limit to 1 MB to test field schema bounds (description <= 2000, sources <= 20)
    monkeypatch.setenv("MAX_REQUEST_BODY_BYTES", "1048576")
    get_settings.cache_clear()
    with TestClient(app) as client:
        too_long_desc = client.post(
            "/api/competitors",
            json={"name": "DescCo", "description": "d" * 2001},
        )
        assert too_long_desc.status_code == 422

        too_many_sources = client.post(
            "/api/competitors",
            json={
                "name": "SrcCo",
                "sources": [
                    {
                        "source_name": f"Src {i}",
                        "source_type": "rss",
                        "url": f"https://93.184.216.34/rss-{i}.xml",
                    }
                    for i in range(21)
                ],
            },
        )
        assert too_many_sources.status_code == 422

    Base.metadata.drop_all(bind=engine)
    engine.dispose()


# ---------------------------------------------------------------------------
# 15–18. Error Sanitization, SQL LIKE Escaping, Prod CORS/Docs & Bundle Audit
# ---------------------------------------------------------------------------


def test_error_sanitization_masks_org_ids_keys_and_internal_paths(tmp_path, monkeypatch):
    dirty = (
        "Error code: 429 - {'error': {'message': 'Rate limit reached for org_abc123XYZ "
        "with key gsk_real_secret_token_value_1234 in C:\\Users\\dev\\secret\\app.py'}}"
    )
    sanitized = sanitize_public_error(dirty, secrets=("gsk_real_secret_token_value_1234",))
    assert "org_abc123XYZ" not in sanitized
    assert "gsk_real_secret" not in sanitized
    assert "C:\\Users" not in sanitized

    # Verify Chat / System / Settings public responses never leak org_ or gsk_
    app, SessionFactory, engine = _build_isolated_security_app(
        tmp_path,
        monkeypatch,
        {"APP_ENV": "production", "GROQ_API_KEY": "gsk_test_fake_9999", "HINDSIGHT_API_KEY": "hsk_test_fake_9999"},
    )
    _seed_two_competitors_and_events(SessionFactory)

    failing_chat = MagicMock(spec=ChatService)
    failing_chat.ask_question = AsyncMock(
        side_effect=IntelligenceSynthesisError("Groq 429 failed for org_999secret888 key gsk_test_fake_9999")
    )
    failing_groq = MagicMock(spec=GroqService)
    failing_groq._api_key = "gsk_test_fake_9999"
    failing_groq.check_connectivity = AsyncMock(
        side_effect=RuntimeError("Error code: 401 - invalid org_999secret888 with key gsk_test_fake_9999")
    )
    failing_hs = MagicMock(spec=HindsightService)
    failing_hs._api_key = "hsk_test_fake_9999"
    failing_hs.base_url = "https://api.hindsight.vectorize.io"
    failing_hs.default_bank_id = "competitoriq-intel"
    failing_hs.get_version = AsyncMock(side_effect=RuntimeError("Connection refused mysql+pymysql://root:pw@host/db"))
    failing_hs.get_bank_inventory = AsyncMock(
        return_value={"connected": False, "error": "Connection refused hsk_test_fake_9999 org_leaked123"}
    )

    app.dependency_overrides[get_chat_service] = lambda: failing_chat
    app.dependency_overrides[_get_groq_service] = lambda: failing_groq
    app.dependency_overrides[_get_hindsight_service] = lambda: failing_hs
    app.dependency_overrides[get_settings_groq_service] = lambda: failing_groq
    app.dependency_overrides[get_settings_hindsight_service] = lambda: failing_hs

    with TestClient(app) as client:
        c_res = client.post("/api/chat", json={"question": "Any news?"})
        assert c_res.status_code == 503
        assert "org_" not in c_res.json()["detail"]
        assert "gsk_" not in c_res.json()["detail"]

        sys_res = client.get("/api/system/status")
        assert sys_res.status_code == 200
        sys_txt = json.dumps(sys_res.json())
        assert "org_" not in sys_txt
        assert "gsk_test_fake_9999" not in sys_txt
        assert "hsk_test_fake_9999" not in sys_txt
        assert "mysql+pymysql" not in sys_txt

        set_res = client.get("/api/settings")
        assert set_res.status_code == 200
        set_txt = json.dumps(set_res.json())
        assert "org_" not in set_txt
        assert "gsk_test_fake_9999" not in set_txt
        assert "hsk_test_fake_9999" not in set_txt

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_sql_like_wildcards_escaped_in_intelligence_and_timeline_search(tmp_path, monkeypatch):
    app, SessionFactory, engine = _build_isolated_security_app(
        tmp_path, monkeypatch, {"APP_ENV": "development", "ADMIN_API_KEY": ""}
    )
    _seed_two_competitors_and_events(SessionFactory)

    with TestClient(app) as client:
        # '%' must NOT match every row as an unescaped SQL wildcard; only ev1 contains literal "100%"
        res_pct = client.get("/api/intelligence/events", params={"search": "100%"})
        assert res_pct.status_code == 200
        assert res_pct.json()["total"] == 1
        assert res_pct.json()["items"][0]["title"] == "Alpha Model Launch 100% Faster"

        # '_' must match literal underscore in 'pricing_v2', NOT any arbitrary single character
        res_underscore = client.get("/api/timeline", params={"search": "pricing_v2"})
        assert res_underscore.status_code == 200
        assert res_underscore.json()["total"] == 1
        assert res_underscore.json()["items"][0]["title"] == "Alpha Model Launch 100% Faster"

        # Unmatched wildcard pattern must return 0 results
        res_bare_pct = client.get("/api/intelligence/events", params={"search": "___"})
        assert res_bare_pct.status_code == 200
        assert res_bare_pct.json()["total"] == 0

    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_production_cors_disabled_docs_and_security_headers(tmp_path, monkeypatch):
    app, _sf, engine = _build_isolated_security_app(
        tmp_path,
        monkeypatch,
        {
            "APP_ENV": "production",
            "ADMIN_API_KEY": "prod-sec-test-key",
            "FRONTEND_ORIGIN": "https://competitoriq-two.vercel.app",
        },
    )
    with TestClient(app) as client:
        # OpenAPI / Swagger / Redoc disabled in production
        assert client.get("/docs").status_code == 404
        assert client.get("/redoc").status_code == 404
        assert client.get("/openapi.json").status_code == 404
        assert client.get("/").json()["docs_url"] is None

        # Security headers set cleanly
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.headers.get("x-content-type-options") == "nosniff"
        assert health.headers.get("x-frame-options") == "DENY"
        assert health.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
        assert health.headers.get("cache-control") == "no-store"

        # Localhost dev origins stripped in production; Vercel origin allowed
        local_preflight = client.options(
            "/api/health",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert "access-control-allow-origin" not in local_preflight.headers

        prod_preflight = client.options(
            "/api/health",
            headers={
                "Origin": "https://competitoriq-two.vercel.app",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "X-Admin-Key, Content-Type",
            },
        )
        assert (
            prod_preflight.headers.get("access-control-allow-origin")
            == "https://competitoriq-two.vercel.app"
        )
        assert prod_preflight.headers.get("access-control-allow-credentials") != "true"
        assert prod_preflight.headers.get("x-content-type-options") == "nosniff"

    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_vercel_headers_and_frontend_session_storage_audit():
    root = Path(__file__).resolve().parent.parent
    vercel_cfg = json.loads((root / "frontend" / "vercel.json").read_text(encoding="utf-8"))
    hdrs = {
        h["key"]: h["value"]
        for rule in vercel_cfg.get("headers", [])
        for h in rule.get("headers", [])
    }
    assert hdrs.get("X-Content-Type-Options") == "nosniff"
    assert hdrs.get("X-Frame-Options") == "DENY"
    assert hdrs.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert any(r.get("destination") == "/index.html" for r in vercel_cfg.get("rewrites", []))

    api_js = (root / "frontend" / "src" / "services" / "api.js").read_text(encoding="utf-8")
    assert "sessionStorage" in api_js
    assert "adminProtected" in api_js
    assert "X-Admin-Key" in api_js

    # Verify zero frontend files reference localStorage or VITE_ADMIN
    for path in (root / "frontend" / "src").rglob("*"):
        if path.is_file() and path.suffix in {".js", ".jsx", ".ts", ".tsx"}:
            txt = path.read_text(encoding="utf-8")
            assert "localStorage" not in txt, f"localStorage must not appear in {path}"
            assert "VITE_ADMIN" not in txt, f"VITE_ADMIN secret var must not appear in {path}"
            assert "ADMIN_API_KEY" not in txt, f"ADMIN_API_KEY must not appear in {path}"


# ---------------------------------------------------------------------------
# 19–26. Phase 6D Remediation Regression Tests
# ---------------------------------------------------------------------------


def test_phase6d_h1_settings_and_system_status_cache_provider_probes(tmp_path, monkeypatch):
    """H1: Repeated GET /api/settings and GET /api/system/status share 60s TTL probe cache."""
    app, SessionFactory, engine = _build_isolated_security_app(
        tmp_path,
        monkeypatch,
        {
            "APP_ENV": "production",
            "ADMIN_API_KEY": "h1-test-key",
            "SYSTEM_STATUS_CACHE_SECONDS": "60",
            "GROQ_API_KEY": "gsk_test_fake_1111",
            "HINDSIGHT_API_KEY": "hsk_test_fake_1111",
        },
    )
    _seed_two_competitors_and_events(SessionFactory)

    mock_groq = MagicMock(spec=GroqService)
    mock_groq._api_key = "gsk_test_fake_1111"
    mock_groq.check_connectivity = AsyncMock(
        return_value={"ok": True, "model": "qwen/qwen3.8-27b"}
    )
    mock_hs = MagicMock(spec=HindsightService)
    mock_hs._api_key = "hsk_test_fake_1111"
    mock_hs.base_url = "https://api.hindsight.vectorize.io"
    mock_hs.default_bank_id = "competitoriq-intel"
    mock_hs.get_version = AsyncMock(return_value=SimpleNamespace(api_version="1.0.0"))
    mock_hs.get_bank_inventory = AsyncMock(
        return_value={
            "connected": True,
            "api_version": "1.0.0",
            "bank_id": "competitoriq-intel",
            "documents_total": 2,
            "documents_total_is_estimate": False,
            "memories_total": 2,
        }
    )

    app.dependency_overrides[get_settings_groq_service] = lambda: mock_groq
    app.dependency_overrides[get_settings_hindsight_service] = lambda: mock_hs
    app.dependency_overrides[_get_groq_service] = lambda: mock_groq
    app.dependency_overrides[_get_hindsight_service] = lambda: mock_hs

    with TestClient(app) as client:
        for _ in range(5):
            r = client.get("/api/settings")
            assert r.status_code == 200
            assert "gsk_test_fake" not in r.text
            assert "hsk_test_fake" not in r.text

        # Calling /api/system/status right after reuses the same cached Groq connectivity probe
        sys_r = client.get("/api/system/status")
        assert sys_r.status_code == 200
        assert mock_groq.check_connectivity.await_count == 1
        assert mock_hs.get_bank_inventory.await_count == 1

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_phase6d_m1_ipv6_6to4_ssrf_and_connect_time_dns_rebinding_blocked():
    """M1: Reject IPv6 6to4/NAT64 embedded private IPs and prevent DNS-rebinding TOCTOU."""
    from data_collector.url_security import safe_create_connection

    unsafe_v6_vectors = [
        "http://[2002:7f00:0001::]/",          # 6to4 -> 127.0.0.1
        "http://[2002:a9fe:a9fe::]/",          # 6to4 -> 169.254.169.254
        "http://[2002:0a00:0001::]/",          # 6to4 -> 10.0.0.1
        "http://[2002:c0a8:0101::]/",          # 6to4 -> 192.168.1.1
        "http://[64:ff9b::10.0.0.1]/",         # NAT64 -> 10.0.0.1
        "http://[64:ff9b::169.254.169.254]/",  # NAT64 -> 169.254.169.254
    ]
    for bad in unsafe_v6_vectors:
        with pytest.raises(SSRFBlockedError):
            validate_public_http_url(bad, resolve_dns=False)

    # Atomic single-resolution connect-time validation:
    # Even if DNS returns private IP at connect time, safe_create_connection blocks BEFORE socket.connect()
    with patch("data_collector.url_security.socket.getaddrinfo") as mock_dns, patch(
        "data_collector.url_security.socket.socket"
    ) as mock_sock_cls:
        mock_dns.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))
        ]
        with pytest.raises(SSRFBlockedError):
            safe_create_connection(("rebind.example.com", 443))
        mock_sock_cls.assert_not_called()

    # Verify PoliteHttpClient real requests.Session adapter rejects DNS rebinding during HTTP GET
    # when pre-flight returns public IP then connect-time DNS resolves to 169.254.169.254:
    lookup_seq = [
        [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))],  # pre-flight get
        [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", 443))],  # connect-time rebind!
    ]
    real_session = requests.Session()
    collector_client = PoliteHttpClient(session=real_session, rate_limit_seconds=0.0)
    collector_client.robots_checker._cache["https://rebind.public.test"] = SimpleNamespace(
        parser=None, disallow_all=False, crawl_delay=None
    )
    with patch("data_collector.url_security.socket.getaddrinfo", side_effect=lookup_seq), patch(
        "data_collector.url_security.socket.socket"
    ) as mock_sock:
        with pytest.raises(CollectorSSRFError):
            collector_client.get("https://rebind.public.test/feed.xml")
        mock_sock.assert_not_called()

    # Verify safe_create_connection performs only ONE getaddrinfo lookup and connects directly to validated IP
    with patch("data_collector.url_security.socket.getaddrinfo") as mock_dns_ok, patch(
        "data_collector.url_security.socket.socket"
    ) as mock_sock_ok:
        mock_dns_ok.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))
        ]
        sock = safe_create_connection(("valid.example.com", 443), timeout=5.0)
        assert mock_dns_ok.call_count == 1
        mock_sock_ok.return_value.connect.assert_called_once_with(("93.184.216.34", 443))
        assert sock is mock_sock_ok.return_value


def test_phase6d_m2_hindsight_errors_sanitized_in_all_public_responses(tmp_path, monkeypatch):
    """M2: warnings, recall_error, and reflect_error scrub creds, internal hosts, paths, and org IDs."""
    from backend.routers.timeline import get_timeline_hindsight_service

    app, SessionFactory, engine = _build_isolated_security_app(
        tmp_path,
        monkeypatch,
        {
            "APP_ENV": "production",
            "ADMIN_API_KEY": "m2-test-key",
            "PUBLIC_AI_RATE_LIMIT_PER_MINUTE": "20",
            "PUBLIC_AI_RATE_LIMIT_PER_HOUR": "100",
        },
    )
    ids = _seed_two_competitors_and_events(SessionFactory)

    raw_leak = (
        "ConnectionError https://hsadmin:superpw@internal-hs.local:8888/v1 "
        "C:\\Users\\admin\\app.py org_secretOrg99 hsk_secretTokenValue123"
    )
    bad_hs = MagicMock(spec=HindsightService)
    bad_hs._api_key = "hsk_secretTokenValue123"
    bad_hs.default_bank_id = "competitoriq-intel"
    bad_hs.recall_competitor_intelligence = AsyncMock(
        return_value=MemoryRecallOutcome(
            success=False, bank_id="competitoriq-intel", query="q", error=raw_leak
        )
    )
    bad_hs.reflect_competitor_strategy = AsyncMock(
        return_value=MemoryReflectOutcome(
            success=False, bank_id="competitoriq-intel", query="q", error=raw_leak
        )
    )

    good_groq_chat = MagicMock(spec=GroqService)
    good_groq_chat.generate_structured_json = AsyncMock(
        return_value=(
            _GroqChatPayload(
                answer="Grounded answer.",
                source_evidence_facts=["Alpha cuts latency by 100%."],
                supporting_event_ids=[],
                historical_context_summary="Historical unavailable.",
                ai_interpretation="Interpretation.",
                suggested_actions=[],
            ),
            "qwen/qwen3.8-27b",
        )
    )
    good_groq_cmp = MagicMock(spec=GroqService)
    good_groq_cmp.generate_structured_json = AsyncMock(
        return_value=(
            _GroqComparisonPayload(
                overview_facts=["Both active."],
                overview_interpretation="Active.",
                dimensions=[
                    _GroqDimSynthesis(
                        dimension_key="product_launches",
                        factual_summary="Launched.",
                        ai_interpretation="Fast cadence.",
                    )
                ],
            ),
            "qwen/qwen3.8-27b",
        )
    )

    app.dependency_overrides[get_chat_service] = lambda: ChatService(
        groq_service=good_groq_chat, hindsight_service=bad_hs
    )
    app.dependency_overrides[get_comparison_service] = lambda: ComparisonService(
        groq_service=good_groq_cmp, hindsight_service=bad_hs
    )
    app.dependency_overrides[get_timeline_hindsight_service] = lambda: bad_hs

    forbidden = ("hsadmin", "superpw", "internal-hs.local", "C:\\Users", "org_secretOrg99", "hsk_secretToken")

    with TestClient(app) as client:
        r_chat = client.post("/api/chat", json={"question": "Compare trends over time"})
        assert r_chat.status_code == 200
        r_cmp = client.post("/api/comparison", json={"competitor_ids": [ids["c1_id"], ids["c2_id"]]})
        assert r_cmp.status_code == 200
        r_tl = client.get("/api/timeline", params={"include_memory_context": "true"})
        assert r_tl.status_code == 200
        r_conn = client.get(f"/api/timeline/events/{ids['ev1_id']}/connections")
        assert r_conn.status_code == 200

        for label, body in (
            ("chat", r_chat.text),
            ("comparison", r_cmp.text),
            ("timeline", r_tl.text),
            ("connections", r_conn.text),
        ):
            for secret_tok in forbidden:
                assert secret_tok not in body, f"Leaked {secret_tok!r} in {label}: {body}"

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_phase6d_m3_no_x_real_ip_fallback_and_global_hindsight_budget(tmp_path, monkeypatch):
    """M3: Invalid/missing XFF ignores X-Real-IP; global Hindsight read budget returns 429."""
    from backend.routers.timeline import get_timeline_hindsight_service

    app, SessionFactory, engine = _build_isolated_security_app(
        tmp_path,
        monkeypatch,
        {
            "APP_ENV": "production",
            "ADMIN_API_KEY": "m3-test-key",
            "TRUST_PROXY_HEADERS": "true",
            "TRUSTED_PROXY_HOPS": "1",
            "HINDSIGHT_READ_RATE_LIMIT_PER_MINUTE": "20",
            "GLOBAL_HINDSIGHT_MAX_REQUESTS_PER_HOUR": "2",
        },
    )
    ids = _seed_two_competitors_and_events(SessionFactory)

    # X-Real-IP must NOT be trusted when XFF is empty or invalid
    for bad_xff in ("", "not-an-ip, garbage"):
        req = SimpleNamespace(
            client=SimpleNamespace(host="100.64.0.5"),
            headers={"x-forwarded-for": bad_xff, "x-real-ip": "8.8.8.8"},
        )
        assert extract_client_ip(req) == "100.64.0.5"

    mock_hs = MagicMock(spec=HindsightService)
    mock_hs.default_bank_id = "competitoriq-intel"
    mock_hs.recall_competitor_intelligence = AsyncMock(
        return_value=MemoryRecallOutcome(
            success=True, bank_id="competitoriq-intel", query="q", count=0, results=[]
        )
    )
    app.dependency_overrides[get_timeline_hindsight_service] = lambda: mock_hs

    with TestClient(app) as client:
        # 2 distributed IPs consume global Hindsight read budget of 2
        assert (
            client.get(
                f"/api/timeline/events/{ids['ev1_id']}/connections",
                headers={"X-Forwarded-For": "203.0.113.1"},
            ).status_code
            == 200
        )
        assert (
            client.get(
                "/api/timeline",
                params={"include_memory_context": "true"},
                headers={"X-Forwarded-For": "203.0.113.2"},
            ).status_code
            == 200
        )
        # 3rd unique IP hits global circuit breaker
        blocked = client.get(
            f"/api/timeline/events/{ids['ev1_id']}/connections",
            headers={"X-Forwarded-For": "203.0.113.3"},
        )
        assert blocked.status_code == 429
        assert "Memory lookup capacity temporarily reached" in blocked.json()["detail"]

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_phase6d_m4_chunked_and_malformed_cl_oversized_body_returns_413(tmp_path, monkeypatch):
    """M4: Chunked headerless and malformed Content-Length oversized payloads return HTTP 413 (not 400)."""
    import asyncio

    app, _sf, engine = _build_isolated_security_app(
        tmp_path,
        monkeypatch,
        {"APP_ENV": "production", "ADMIN_API_KEY": "m4-test-key", "MAX_REQUEST_BODY_BYTES": "1024"},
    )

    # 1. Raw ASGI chunked multi-frame payload exceeding 1024 bytes without Content-Length
    async def _send_chunked():
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/chat",
            "raw_path": b"/api/chat",
            "query_string": b"",
            "headers": [(b"content-type", b"application/json")],
            "client": ("127.0.0.1", 12345),
            "server": ("testserver", 80),
        }
        chunks = [
            {"type": "http.request", "body": b'{"question": "' + b"x" * 700, "more_body": True},
            {"type": "http.request", "body": b"y" * 700 + b'"}', "more_body": False},
        ]

        async def _recv():
            return chunks.pop(0) if chunks else {"type": "http.disconnect"}

        sent = []

        async def _send(msg):
            sent.append(msg)

        await app(scope, _recv, _send)
        return sent

    sent_msgs = asyncio.run(_send_chunked())
    assert sent_msgs[0]["status"] == 413
    assert json.loads(sent_msgs[1]["body"].decode())["error"] == "payload_too_large"
    hdrs = {k.decode().lower(): v.decode() for k, v in sent_msgs[0]["headers"]}
    assert hdrs.get("x-content-type-options") == "nosniff"

    # 2. Malformed non-numeric Content-Length + oversized body returns HTTP 413 cleanly
    with TestClient(app) as client:
        r_malformed = client.post(
            "/api/chat",
            content=b'{"question":"' + b"a" * 1500 + b'"}',
            headers={"Content-Length": "invalid-len", "Content-Type": "application/json"},
        )
        assert r_malformed.status_code == 413
        assert r_malformed.json()["error"] == "payload_too_large"

    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_phase6d_l1_collector_max_response_bytes_wired_from_settings(tmp_path, monkeypatch):
    """L1: COLLECTOR_MAX_RESPONSE_BYTES configures PoliteHttpClient, DataCollectorPipeline, and MonitoringService."""
    from data_collector.pipeline import DataCollectorPipeline

    monkeypatch.setenv("COLLECTOR_MAX_RESPONSE_BYTES", "65536")
    get_settings.cache_clear()

    client = PoliteHttpClient(rate_limit_seconds=0.0)
    assert client.max_response_bytes == 65536

    with DataCollectorPipeline() as pipe:
        assert pipe.http_client.max_response_bytes == 65536

    # Confirm MonitoringService passes configured collector_max_response_bytes into DataCollectorPipeline
    app, SessionFactory, engine = _build_isolated_security_app(
        tmp_path,
        monkeypatch,
        {"APP_ENV": "development", "ADMIN_API_KEY": "", "COLLECTOR_MAX_RESPONSE_BYTES": "65536"},
    )
    _seed_two_competitors_and_events(SessionFactory)
    with patch("backend.services.monitoring_service.DataCollectorPipeline") as mock_pipe_cls:
        ctx = mock_pipe_cls.return_value.__enter__.return_value
        ctx.collect_all.return_value = SimpleNamespace(
            items=[], reports=[], total_collected=0, total_duplicates_skipped=0, total_robots_blocked=0
        )
        with TestClient(app) as tc:
            assert tc.post("/api/monitoring/run", json={}).status_code == 200
        _, kwargs = mock_pipe_cls.call_args
        assert kwargs.get("max_response_bytes") == 65536

    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_phase6d_l3_production_wildcard_cors_rejected(tmp_path, monkeypatch):
    """L3: FRONTEND_ORIGIN='*' is rejected cleanly in production while keeping Vercel origin working."""
    app_star, _sf, engine = _build_isolated_security_app(
        tmp_path,
        monkeypatch,
        {"APP_ENV": "production", "ADMIN_API_KEY": "l3-key", "FRONTEND_ORIGIN": "*"},
    )
    assert get_settings().allowed_cors_origins() == []
    with TestClient(app_star) as client:
        preflight = client.options(
            "/api/health",
            headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
        )
        assert "access-control-allow-origin" not in preflight.headers
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_phase6d_h2_m4_l2_l5_frontend_security_and_ux_guards():
    """H2/M4/L2/L5: Modal portal z-[100], single-flight 401 coordinator, safe notification reads, and form a11y."""
    root = Path(__file__).resolve().parent.parent
    app_jsx = (root / "frontend" / "src" / "App.jsx").read_text(encoding="utf-8")
    modal_jsx = (root / "frontend" / "src" / "components" / "layout" / "AdminKeyModal.jsx").read_text(encoding="utf-8")
    api_js = (root / "frontend" / "src" / "services" / "api.js").read_text(encoding="utf-8")
    navbar_jsx = (root / "frontend" / "src" / "components" / "layout" / "TopNavbar.jsx").read_text(encoding="utf-8")
    saved_rep_jsx = (root / "frontend" / "src" / "components" / "reports" / "SavedReportsList.jsx").read_text(encoding="utf-8")
    gen_rep_jsx = (root / "frontend" / "src" / "components" / "reports" / "ReportGeneratorCard.jsx").read_text(encoding="utf-8")

    # H2: AdminKeyModal mounted after Routes, uses createPortal + z-[100] above z-50 modals
    assert app_jsx.index("<Routes>") < app_jsx.index("<AdminKeyModal />")
    assert "createPortal" in modal_jsx
    assert "z-[100]" in modal_jsx
    assert 'autoComplete="current-password"' in modal_jsx

    # M4: Concurrent 401 coordinator shares inFlightAdminPromptPromise
    assert "inFlightAdminPromptPromise" in api_js

    # L2: Passive notification click checks session admin key first and exposes explicit Mark read button
    assert "getSessionAdminKey()" in navbar_jsx
    assert "Mark read" in navbar_jsx

    # L5: Reports form controls carry explicit id and name associations
    for attr in ('id="reports-archive-search"', 'id="reports-filter-type"', 'id="reports-filter-competitor"'):
        assert attr in saved_rep_jsx
    for attr in ('name="reportType"', 'name="reportCustomTitle"', 'name="reportStartDate"', 'name="reportEndDate"'):
        assert attr in gen_rep_jsx


def test_phase6f_wrong_key_retry_ux_and_form_accessibility():
    """Phase 6F: Verify wrong-key modal persistence/retry, concurrent 401 sharing, and form a11y."""
    import re
    import shutil
    import subprocess

    root = Path(__file__).resolve().parent.parent
    modal_jsx = (root / "frontend" / "src" / "components" / "layout" / "AdminKeyModal.jsx").read_text(encoding="utf-8")
    api_js = (root / "frontend" / "src" / "services" / "api.js").read_text(encoding="utf-8")
    comp_modal = (root / "frontend" / "src" / "components" / "competitors" / "CompetitorFormModal.jsx").read_text(encoding="utf-8")
    source_modal = (root / "frontend" / "src" / "components" / "competitors" / "SourceFormModal.jsx").read_text(encoding="utf-8")
    settings_page = (root / "frontend" / "src" / "pages" / "SettingsPage.jsx").read_text(encoding="utf-8")
    mon_card = (root / "frontend" / "src" / "components" / "settings" / "MonitoringAndSourceCard.jsx").read_text(encoding="utf-8")
    ai_card = (root / "frontend" / "src" / "components" / "settings" / "AiAndHindsightSettingsCard.jsx").read_text(encoding="utf-8")
    navbar_jsx = (root / "frontend" / "src" / "components" / "layout" / "TopNavbar.jsx").read_text(encoding="utf-8")

    # Task 1 structural & security invariants
    assert "Incorrect admin key. Please try again." in api_js
    assert "submitKey" in modal_jsx and "cancel" in modal_jsx
    assert "result?.retryable" in modal_jsx
    assert 'autoComplete="username"' in modal_jsx and 'tabIndex={-1}' in modal_jsx and 'aria-hidden="true"' in modal_jsx
    assert 'id="ciq-admin-username"' in modal_jsx

    # Task 2 accessibility: Competitors & Sources modals, checkboxes, dynamic source rows, and autocomplete
    for token in (
        "_rowId",
        "htmlFor={nameInputId}",
        "id={nameInputId}",
        "htmlFor={typeSelectId}",
        "id={typeSelectId}",
        "htmlFor={maxItemsInputId}",
        "id={maxItemsInputId}",
        "htmlFor={urlInputId}",
        "id={urlInputId}",
        'htmlFor="competitor-is-active"',
        'id="competitor-is-active"',
        'name="is_active"',
        'autoComplete="organization"',
        'autoComplete="url"',
    ):
        assert token in comp_modal, f"Missing accessibility token {token} in CompetitorFormModal.jsx"
    assert not re.search(r"<label(?![^>]*\bhtmlFor=)", comp_modal), "CompetitorFormModal still contains <label> without htmlFor"

    for token in (
        'htmlFor="source-is-active"',
        'id="source-is-active"',
        'name="is_active"',
        'name="link_selector"',
        'name="article_link_pattern"',
        'autoComplete="url"',
    ):
        assert token in source_modal, f"Missing accessibility token {token} in SourceFormModal.jsx"
    assert not re.search(r"<label(?![^>]*\bhtmlFor=)", source_modal), "SourceFormModal still contains <label> without htmlFor"

    assert 'id="settings-app-name"' in settings_page and 'name="appName"' in settings_page
    assert 'htmlFor="settings-monitoring-enabled"' in mon_card and 'name="monitoringIntervalMinutes"' in mon_card
    assert 'htmlFor="settings-chat-reflect"' in ai_card and 'id="settings-chat-reflect"' in ai_card
    assert 'autoComplete="off"' in navbar_jsx

    # Behavioral JS verification against unmodified frontend/src/services/api.js via Vite SSR
    node_bin = shutil.which("node")
    vite_entry = root / "frontend" / "node_modules" / "vite" / "dist" / "node" / "index.js"
    assert node_bin is not None and vite_entry.exists(), "Node.js + Vite required for Phase 6F JS behavioral test."

    vite_uri = vite_entry.as_uri()
    frontend_root = (root / "frontend").as_posix()
    js_script = f"""
import {{ createServer }} from {vite_uri!r};

const storageMap = new Map();
globalThis.window = {{
  sessionStorage: {{
    getItem: (k) => (storageMap.has(k) ? storageMap.get(k) : null),
    setItem: (k, v) => storageMap.set(k, String(v)),
    removeItem: (k) => storageMap.delete(k),
  }},
}};

const vite = await createServer({{
  root: {frontend_root!r},
  server: {{ middlewareMode: true }},
  appType: "custom",
  logLevel: "silent",
}});

try {{
  const mod = await vite.ssrLoadModule("/src/services/api.js");
  const seenRequests = [];

  mod.apiClient.defaults.adapter = async (config) => {{
    const key =
      config.headers?.get?.("X-Admin-Key") ||
      config.headers?.["X-Admin-Key"] ||
      config.headers?.["x-admin-key"] ||
      "";
    seenRequests.push({{ method: config.method, url: config.url, data: config.data, key }});
    if (key === "valid-6f-key") {{
      return {{
        data: {{ ok: true, id: 42, url: config.url, body: config.data }},
        status: 200,
        statusText: "OK",
        headers: {{}},
        config,
      }};
    }}
    const err = new Error("Unauthorized");
    err.isAxiosError = true;
    err.response = {{
      status: 401,
      data: {{ detail: "Administrator key required. Provide a valid X-Admin-Key header." }},
      config,
    }};
    err.config = config;
    throw err;
  }};

  // 1. Incorrect -> Correct flow keeps modal active, clears sessionStorage, and preserves pending request
  let prompts = [];
  mod.registerAdminKeyPromptHandler((ctx) => prompts.push(ctx));
  storageMap.clear();
  seenRequests.length = 0;

  const createPromise = mod.api.createCompetitor({{
    name: "Phase6F TestCo",
    website_url: "https://phase6f.example",
    industry: "AI",
  }});

  await new Promise((r) => setTimeout(r, 15));
  if (prompts.length !== 1) throw new Error("Expected 1 prompt on initial 401");

  const wrongRes = await prompts[0].submitKey("wrong-key-6f");
  if (!wrongRes || wrongRes.ok !== false || wrongRes.retryable !== true) {{
    throw new Error("Expected retryable=true on wrong key 401");
  }}
  if (wrongRes.errorMessage !== "Incorrect admin key. Please try again.") {{
    throw new Error(`Unexpected wrong key message: ${{wrongRes?.errorMessage}}`);
  }}
  if (mod.getSessionAdminKey() !== "") {{
    throw new Error("Invalid key was not cleared from sessionStorage");
  }}

  const goodRes = await prompts[0].submitKey("valid-6f-key");
  if (!goodRes || goodRes.ok !== true) throw new Error("Expected ok=true on valid retry");
  const created = await createPromise;
  if (!created?.ok || created.id !== 42) throw new Error("Pending request did not preserve & resolve");
  const parsedBody = typeof created.body === "string" ? JSON.parse(created.body) : created.body;
  if (parsedBody?.name !== "Phase6F TestCo") throw new Error("Original request payload not preserved");
  if (mod.getSessionAdminKey() !== "valid-6f-key") throw new Error("Valid key not saved");

  // 2. Incorrect -> Cancel flow cleanly rejects and creates no extra retry loop
  prompts = [];
  storageMap.clear();
  seenRequests.length = 0;
  let cancelErr = null;
  const settingsPromise = mod.api.updateSettings({{ monitoring_interval_minutes: 30 }}).catch((e) => {{
    cancelErr = e;
  }});
  await new Promise((r) => setTimeout(r, 15));
  const badAttempt = await prompts[0].submitKey("bad-cancel-key");
  if (!badAttempt.retryable || mod.getSessionAdminKey() !== "") {{
    throw new Error("Incorrect attempt before cancel failed invariant");
  }}
  const countBeforeCancel = seenRequests.length;
  prompts[0].cancel();
  await settingsPromise;
  await new Promise((r) => setTimeout(r, 15));
  if (!cancelErr || cancelErr.code !== "admin_auth_required") {{
    throw new Error("Expected admin_auth_required error on cancel");
  }}
  if (seenRequests.length !== countBeforeCancel || countBeforeCancel !== 2) {{
    throw new Error(`Unexpected retry count around cancel: ${{seenRequests.length}}`);
  }}

  // 3. Concurrent 401 requests share 1 prompt even across wrong-then-valid retry
  prompts = [];
  storageMap.clear();
  seenRequests.length = 0;
  const batchPromise = Promise.all([
    mod.api.markAllNotificationsRead(),
    mod.api.runMonitoring(),
    mod.api.updateSettings({{ monitoring_interval_minutes: 45 }}),
  ]);
  await new Promise((r) => setTimeout(r, 20));
  if (prompts.length !== 1) {{
    throw new Error(`Expected 1 shared prompt for concurrent 401s, got ${{prompts.length}}`);
  }}
  const concurrentWrong = await prompts[0].submitKey("wrong-concurrent");
  if (!concurrentWrong.retryable) throw new Error("Expected retryable=true in concurrent wrong attempt");
  if (seenRequests.filter((r) => r.key === "wrong-concurrent").length !== 1) {{
    throw new Error("Only the primary prompt owner should probe candidate keys");
  }}
  const concurrentGood = await prompts[0].submitKey("valid-6f-key");
  if (!concurrentGood.ok) throw new Error("Concurrent valid retry failed");
  const batchOut = await batchPromise;
  if (batchOut.length !== 3 || batchOut.some((item) => !item.ok)) {{
    throw new Error("Concurrent waiters failed to retry and complete");
  }}
}} finally {{
  await vite.close();
}}
"""
    proc = subprocess.run(
        [node_bin, "--input-type=module", "-"],
        input=js_script,
        text=True,
        capture_output=True,
        timeout=30,
    )
    assert proc.returncode == 0, f"Node/Vite behavioral check failed:\nSTDOUT:{proc.stdout}\nSTDERR:{proc.stderr}"

