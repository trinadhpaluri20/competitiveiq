"""Stage 6B regression tests: quota-free Groq probes, rate-limit handling, evidence, snapshots, & Hindsight filtering."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from fastapi.testclient import TestClient
from groq import RateLimitError
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from ai_engine.groq_client import (
    GroqExtractionError,
    GroqRateLimitError,
    GroqService,
    extract_rate_limit_hint,
)
from ai_engine.hindsight_service import HindsightService, build_event_document_id
from ai_engine.schemas import MemoryRecallOutcome, MemoryReflectOutcome, RecalledMemoryItem
from backend.config import get_settings
from backend.database import Base, get_db, init_db
from backend.main import create_app
from backend.models import CollectedContent, Competitor, CompetitorEvent, Report, Source
from backend.routers.chat import get_chat_service
from backend.routers.comparison import get_comparison_service
from backend.routers.insights import get_insights_service
from backend.routers.reports import get_reports_service
from backend.routers.settings import (
    get_app_settings_path,
    get_settings_groq_service,
    get_settings_hindsight_service,
)
from backend.routers.system import _get_groq_service, _get_hindsight_service
from backend.routers.timeline import get_timeline_hindsight_service
from backend.security import compute_safe_retry_after_header, sanitize_public_error
from backend.services.chat_service import ChatService, _GroqChatPayload
from backend.services.comparison_service import (
    ComparisonService,
    _GroqComparisonPayload,
    _GroqDimSynthesis,
    _GroqObsItem,
)
from backend.services.insights_service import (
    INSIGHTS_REPORT_TYPE,
    INSIGHTS_SCOPED_REPORT_TYPE,
    InsightsService,
    _GroqInsightItem,
    _GroqInsightsPayload,
)
from backend.services.reports_service import ReportsService, _GroqCompSection, _GroqReportPayload
from backend.services.scheduler_service import MonitoringSchedulerService
from backend.services.stage5e_helpers import (
    build_hindsight_tags,
    build_hindsight_temporal_window,
    gather_hindsight_evidence,
    hydrate_supporting_events,
    verify_memory_matches_scope,
)
from data_collector.normalizer import compute_content_hash


@pytest.fixture(autouse=True)
def _clear_settings_cache():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _build_isolated_app(tmp_path, monkeypatch, env_vars: dict[str, str] | None = None):
    defaults = {
        "APP_ENV": "development",
        "ADMIN_API_KEY": "",
        "GROQ_API_KEY": "gsk_test_fake_stage6b_1234",
        "GROQ_MODEL": "qwen/qwen3.8-27b",
        "HINDSIGHT_API_KEY": "hsk_test_fake_stage6b_1234",
        "PUBLIC_AI_RATE_LIMIT_PER_MINUTE": "50",
        "PUBLIC_AI_RATE_LIMIT_PER_HOUR": "200",
        "GLOBAL_AI_MAX_REQUESTS_PER_HOUR": "500",
    }
    if env_vars:
        defaults.update(env_vars)
    for key, val in defaults.items():
        monkeypatch.setenv(key, val)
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

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_app_settings_path] = lambda: tmp_path / "app_settings.json"
    return app, TestingSessionLocal, test_engine


def _seed_three_competitors(SessionFactory) -> dict[str, object]:
    t_early = datetime(2026, 11, 15, 10, 0, tzinfo=timezone.utc)
    t_mid = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
    t_late = datetime(2026, 12, 18, 14, 0, tzinfo=timezone.utc)
    with SessionFactory() as db:
        c_openai = Competitor(
            name="OpenAI",
            slug="openai",
            website_url="https://openai.com",
            industry="AI",
            is_active=True,
        )
        c_anthropic = Competitor(
            name="Anthropic",
            slug="anthropic",
            website_url="https://www.anthropic.com",
            industry="AI",
            is_active=True,
        )
        c_google = Competitor(
            name="Google / Google DeepMind",
            slug="google-google-deepmind",
            website_url="https://deepmind.google",
            industry="AI",
            is_active=True,
        )
        db.add_all([c_openai, c_anthropic, c_google])
        db.flush()

        s1 = Source(
            competitor_id=c_openai.id,
            source_name="OpenAI News",
            source_type="rss",
            url="https://openai.com/news/rss.xml",
            canonical_url="https://openai.com/news/rss.xml",
            max_items=5,
            is_active=True,
        )
        db.add(s1)
        db.flush()

        specs = [
            (
                c_openai,
                "OpenAI Launches Enterprise Codex Update",
                "product_launch",
                "https://openai.com/index/enterprise-codex",
                t_late,
            ),
            (
                c_anthropic,
                "Anthropic Expands Claude Safety Standard",
                "partnership",
                "https://www.anthropic.com/news/claude-safety-standard",
                t_mid,
            ),
            (
                c_google,
                "DeepMind Releases AlphaFold Kinome",
                "research_development",
                "https://deepmind.google/blog/alphafold-kinome",
                t_early,
            ),
        ]
        ev_ids: list[int] = []
        doc_ids: list[str] = []
        for comp, title, cat, url, dt in specs:
            body = f"Official release content for {title}."
            h = compute_content_hash(title, body)
            doc_id = build_event_document_id(h)
            cc = CollectedContent(
                competitor_id=comp.id,
                source_id=s1.id if comp.id == c_openai.id else None,
                source_type="rss",
                source_url=url,
                canonical_url=url,
                url_dedup_key=url,
                title=title,
                content=body,
                summary=body,
                content_hash=h,
                published_at=dt,
                collected_at=dt,
                processing_status="processed",
            )
            db.add(cc)
            db.flush()
            ev = CompetitorEvent(
                competitor_id=comp.id,
                content_id=cc.id,
                title=title,
                summary=f"{comp.name}: {title}",
                description=body,
                category=cat,
                importance="high",
                confidence="high",
                is_relevant=True,
                verified_facts_json=[f"{comp.name} announced {title}."],
                key_features_json=[title],
                evidence_quotes_json=[body],
                prices_or_metrics_json=[],
                business_significance=f"Strategic step for {comp.name}.",
                potential_competitive_impact="Shifts enterprise roadmap focus.",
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
                is_new=True,
            )
            db.add(ev)
            db.flush()
            ev_ids.append(ev.id)
            doc_ids.append(doc_id)

        db.commit()
        return {
            "openai_id": c_openai.id,
            "anthropic_id": c_anthropic.id,
            "google_id": c_google.id,
            "ev_ids": ev_ids,
            "doc_ids": doc_ids,
            "t_early": t_early,
            "t_mid": t_mid,
            "t_late": t_late,
        }


def _make_429(message: str, headers: dict[str, str] | None = None) -> RateLimitError:
    req = httpx.Request("GET", "https://api.groq.com/openai/v1/models")
    resp = httpx.Response(429, headers=headers or {}, request=req)
    return RateLimitError(message, response=resp, body={"error": {"message": message}})


# ---------------------------------------------------------------------------
# 1. Groq models-list connectivity check without completions + concurrency
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_groq_connectivity_uses_models_list_without_completions():
    mock_client = MagicMock()
    mock_client.models = MagicMock()
    mock_client.models.list = AsyncMock(
        return_value=SimpleNamespace(
            data=[
                SimpleNamespace(id="openai/gpt-oss-120b", active=True),
                SimpleNamespace(id="qwen/qwen3.8-27b", active=True),
            ]
        )
    )
    mock_client.chat = MagicMock()
    mock_client.chat.completions = MagicMock()
    mock_client.chat.completions.create = AsyncMock()
    mock_client.close = AsyncMock()

    svc = GroqService(api_key="gsk_fake_key_9999", model="qwen/qwen3.8-27b")
    svc._create_client = MagicMock(return_value=mock_client)

    res = await svc.check_connectivity()
    assert res["ok"] is True
    assert res["model"] == "qwen/qwen3.8-27b"
    assert res["model_available"] is True
    mock_client.models.list.assert_awaited_once()
    mock_client.chat.completions.create.assert_not_called()
    mock_client.close.assert_awaited_once()

    # Configured model missing from catalog -> ok=False cleanly without completion fallback
    mock_client_missing = MagicMock()
    mock_client_missing.models = MagicMock()
    mock_client_missing.models.list = AsyncMock(
        return_value=SimpleNamespace(data=[SimpleNamespace(id="openai/gpt-oss-20b", active=True)])
    )
    mock_client_missing.chat = MagicMock()
    mock_client_missing.chat.completions = MagicMock()
    mock_client_missing.chat.completions.create = AsyncMock()
    mock_client_missing.close = AsyncMock()
    svc._create_client = MagicMock(return_value=mock_client_missing)

    missing_res = await svc.check_connectivity()
    assert missing_res["ok"] is False
    assert missing_res["model_available"] is False
    mock_client_missing.chat.completions.create.assert_not_called()


@pytest.mark.asyncio
async def test_concurrent_groq_connectivity_checks_single_flight(tmp_path, monkeypatch):
    # A. Direct concurrent calls to GroqService.check_connectivity() coalesce into 1 upstream call
    calls = 0

    async def slow_models_list():
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.05)
        return SimpleNamespace(data=[SimpleNamespace(id="qwen/qwen3.8-27b", active=True)])

    mock_client = MagicMock()
    mock_client.models = MagicMock()
    mock_client.models.list = AsyncMock(side_effect=slow_models_list)
    mock_client.chat = MagicMock()
    mock_client.chat.completions = MagicMock()
    mock_client.chat.completions.create = AsyncMock()
    mock_client.close = AsyncMock()

    svc = GroqService(api_key="gsk_fake_key_9999", model="qwen/qwen3.8-27b")
    svc._create_client = MagicMock(return_value=mock_client)

    results = await asyncio.gather(*(svc.check_connectivity() for _ in range(6)))
    assert calls == 1
    assert all(r["ok"] is True for r in results)
    mock_client.chat.completions.create.assert_not_called()

    # B. Simultaneous HTTP /api/system/status + /api/settings share a single in-flight probe
    app, SessionFactory, engine = _build_isolated_app(tmp_path, monkeypatch, {"SYSTEM_STATUS_CACHE_SECONDS": "60"})
    _seed_three_competitors(SessionFactory)

    async def slow_probe():
        await asyncio.sleep(0.05)
        return {"ok": True, "model": "qwen/qwen3.8-27b", "model_available": True}

    shared_groq = MagicMock(spec=GroqService)
    shared_groq._api_key = "gsk_test_fake_stage6b_1234"
    shared_groq.check_connectivity = AsyncMock(side_effect=slow_probe)

    shared_hs = MagicMock(spec=HindsightService)
    shared_hs._api_key = "hsk_test_fake_stage6b_1234"
    shared_hs.base_url = "https://api.hindsight.vectorize.io"
    shared_hs.default_bank_id = "competitoriq-intel"
    shared_hs.get_version = AsyncMock(return_value=SimpleNamespace(api_version="1.3.2"))
    shared_hs.get_bank_inventory = AsyncMock(
        return_value={
            "connected": True,
            "api_version": "1.3.2",
            "bank_id": "competitoriq-intel",
            "documents_total": 3,
            "documents_total_is_estimate": False,
            "memories_total": 10,
        }
    )

    app.dependency_overrides[_get_groq_service] = lambda: shared_groq
    app.dependency_overrides[get_settings_groq_service] = lambda: shared_groq
    app.dependency_overrides[_get_hindsight_service] = lambda: shared_hs
    app.dependency_overrides[get_settings_hindsight_service] = lambda: shared_hs

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as ac:
        r_sys1, r_set1, r_sys2, r_set2 = await asyncio.gather(
            ac.get("/api/system/status"),
            ac.get("/api/settings"),
            ac.get("/api/system/status"),
            ac.get("/api/settings"),
        )
    assert all(r.status_code == 200 for r in (r_sys1, r_set1, r_sys2, r_set2))
    assert shared_groq.check_connectivity.await_count == 1
    assert shared_hs.get_bank_inventory.await_count == 1

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


# ---------------------------------------------------------------------------
# 2. Rate-limit error detection, sanitization, and safe Retry-After headers
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_rate_limit_sanitization_precedence_and_quota_distinction(tmp_path, monkeypatch):
    # A. Daily RPD exhaustion raw SDK exception must NOT fall through as generic "Upstream API request rejected."
    raw_daily_429 = (
        "Error code: 429 - {'error': {'message': 'Rate limit reached for model `qwen/qwen3.8-27b` "
        "in organization `org_01secretOrgXYZ` service tier `on_demand` on requests per day (RPD): "
        "Limit 100, Used 100, Requested 1. Please try again in 14m24s. "
        "Need more tokens? Upgrade to Dev Tier today at https://console.groq.com/settings/billing', "
        "'type': 'requests', 'code': 'rate_limit_exceeded'}} gsk_secret_token_999"
    )
    sanitized_daily = sanitize_public_error(raw_daily_429, secrets=("gsk_secret_token_999",))
    assert "daily quota exhausted" in sanitized_daily.lower()
    assert "Upstream API request rejected" not in sanitized_daily
    assert "org_01secretOrgXYZ" not in sanitized_daily
    assert "gsk_secret_token_999" not in sanitized_daily

    # B. Transient TPM/RPM 429 -> temporary rate-limit message
    raw_tpm_429 = (
        "Error code: 429 - {'error': {'message': 'Rate limit reached on tokens per minute (TPM) "
        "for org_01secretOrgXYZ. Please try again in 4.2s.'}}"
    )
    sanitized_tpm = sanitize_public_error(raw_tpm_429)
    assert "temporarily rate-limited" in sanitized_tpm.lower()
    assert "daily quota" not in sanitized_tpm.lower()
    assert "org_01secretOrgXYZ" not in sanitized_tpm

    # C. Unrelated Error code: 400 JSON body still redacts cleanly without leaking upstream raw body
    raw_400 = "Error code: 400 - {'error': {'message': 'Unsupported parameter org_01secretOrgXYZ'}}"
    assert sanitize_public_error(raw_400) == "Upstream API request rejected."

    # D. Compound duration parsing e.g. '14m24s' -> 864.0s
    hint_s, is_daily = extract_rate_limit_hint({}, raw_daily_429)
    assert hint_s == pytest.approx(864.0)
    assert is_daily is True

    # E. check_connectivity() converts Groq RateLimitError cleanly & /api/system/status reports quota issue safely
    mock_client = MagicMock()
    mock_client.models = MagicMock()
    mock_client.models.list = AsyncMock(
        side_effect=_make_429(
            "Error code: 429 - {'error': {'message': 'Rate limit reached on requests per day (RPD): Limit 100, Used 100. Please try again in 14m24s.', 'code': 'rate_limit_exceeded'}}",
            headers={"Retry-After": "864", "x-ratelimit-remaining-requests": "0"},
        )
    )
    mock_client.close = AsyncMock()

    svc = GroqService(api_key="gsk_fake_key_9999", model="qwen/qwen3.8-27b")
    svc._create_client = MagicMock(return_value=mock_client)
    with pytest.raises(GroqRateLimitError) as exc_info:
        await svc.check_connectivity()
    assert exc_info.value.is_daily_limit is True
    assert exc_info.value.retry_after_seconds == pytest.approx(864.0)
    assert "gsk_fake_key_9999" not in str(exc_info.value)

    # Wire real GroqService instance (with mocked client) into FastAPI /api/system/status
    app, SessionFactory, engine = _build_isolated_app(tmp_path, monkeypatch, {"SYSTEM_STATUS_CACHE_SECONDS": "0"})
    _seed_three_competitors(SessionFactory)
    app.dependency_overrides[_get_groq_service] = lambda: svc
    with TestClient(app) as client:
        sys_resp = client.get("/api/system/status")
        assert sys_resp.status_code == 200
        groq_svc_status = sys_resp.json()["services"]["groq"]
        assert groq_svc_status["status"] == "error"
        assert "daily quota exhausted" in groq_svc_status["detail"].lower()
        assert "org_" not in groq_svc_status["detail"]
        assert "gsk_" not in groq_svc_status["detail"]

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_safe_retry_after_header_only_when_reliable_and_never_fabricated(tmp_path, monkeypatch):
    assert compute_safe_retry_after_header(None) is None
    assert compute_safe_retry_after_header(0) is None
    assert compute_safe_retry_after_header(-5.0) is None
    assert compute_safe_retry_after_header(float("nan")) is None
    assert compute_safe_retry_after_header(0.4) == {"Retry-After": "1"}
    assert compute_safe_retry_after_header(864.0) == {"Retry-After": "864"}

    app, SessionFactory, engine = _build_isolated_app(tmp_path, monkeypatch)
    ids = _seed_three_competitors(SessionFactory)

    mock_hs = MagicMock(spec=HindsightService)
    mock_hs.default_bank_id = "competitoriq-intel"
    mock_hs.recall_competitor_intelligence = AsyncMock(
        return_value=MemoryRecallOutcome(success=True, bank_id="competitoriq-intel", query="q", count=0, results=[])
    )
    mock_hs.reflect_competitor_strategy = AsyncMock(
        return_value=MemoryReflectOutcome(success=True, bank_id="competitoriq-intel", query="q", text="", based_on_count=0)
    )

    # 1. Reliable reset hint from GroqRateLimitError -> Retry-After included cleanly on 503
    mock_groq_hinted = MagicMock(spec=GroqService)
    mock_groq_hinted.generate_structured_json = AsyncMock(
        side_effect=GroqRateLimitError(
            "Groq rate limit (429 daily quota): Limit 100, Used 100",
            retry_after_seconds=864.0,
            is_daily_limit=True,
        )
    )
    app.dependency_overrides[get_comparison_service] = lambda: ComparisonService(
        groq_service=mock_groq_hinted, hindsight_service=mock_hs
    )
    app.dependency_overrides[get_chat_service] = lambda: ChatService(
        groq_service=mock_groq_hinted, hindsight_service=mock_hs
    )

    with TestClient(app) as client:
        cmp_res = client.post(
            "/api/comparison",
            json={"competitor_ids": [ids["openai_id"], ids["anthropic_id"]]},
        )
        assert cmp_res.status_code == 503
        assert cmp_res.headers.get("retry-after") == "864"
        assert "daily quota exhausted" in cmp_res.json()["detail"].lower()

        # 2. Missing retry_after hint -> NO fabricated Retry-After header!
        mock_groq_no_hint = MagicMock(spec=GroqService)
        mock_groq_no_hint.generate_structured_json = AsyncMock(
            side_effect=GroqRateLimitError(
                "Groq rate limit (429) transient",
                retry_after_seconds=None,
                is_daily_limit=False,
            )
        )
        app.dependency_overrides[get_chat_service] = lambda: ChatService(
            groq_service=mock_groq_no_hint, hindsight_service=mock_hs
        )
        chat_res = client.post("/api/chat", json={"question": "Any updates?"})
        assert chat_res.status_code == 503
        assert "retry-after" not in {k.lower() for k in chat_res.headers.keys()}
        assert "temporarily rate-limited" in chat_res.json()["detail"].lower()

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


# ---------------------------------------------------------------------------
# 3. Evidence attribution: reject uncited claims & never attach unrelated rows
# ---------------------------------------------------------------------------


def test_evidence_attribution_rejects_unrelated_events_across_services(tmp_path, monkeypatch):
    app, SessionFactory, engine = _build_isolated_app(tmp_path, monkeypatch)
    ids = _seed_three_competitors(SessionFactory)
    ev_ids = ids["ev_ids"]

    # Unit check: hydrate_supporting_events never falls back on invalid/empty IDs
    with SessionFactory() as db:
        rows = db.execute(
            select(CompetitorEvent, Competitor).join(Competitor, Competitor.id == CompetitorEvent.competitor_id)
        ).all()
        by_id = {ev.id: (ev, comp) for ev, comp in rows}
    assert hydrate_supporting_events([999999], by_id) == []
    assert hydrate_supporting_events([], by_id) == []
    valid_refs = hydrate_supporting_events([ev_ids[0], 999999], by_id)
    assert [r.event_id for r in valid_refs] == [ev_ids[0]]

    mock_hs = MagicMock(spec=HindsightService)
    mock_hs.default_bank_id = "competitoriq-intel"
    mock_hs.recall_competitor_intelligence = AsyncMock(
        return_value=MemoryRecallOutcome(success=True, bank_id="competitoriq-intel", query="q", count=0, results=[])
    )
    mock_hs.reflect_competitor_strategy = AsyncMock(
        return_value=MemoryReflectOutcome(success=True, bank_id="competitoriq-intel", query="q", text="", based_on_count=0)
    )

    # Insights: 1 supported insight + 1 uncited/hallucinated insight
    mock_groq_ins = MagicMock(spec=GroqService)
    mock_groq_ins.generate_structured_json = AsyncMock(
        return_value=(
            _GroqInsightsPayload(
                executive_summary="Summary.",
                insights=[
                    _GroqInsightItem(
                        title="Verified OpenAI Launch",
                        category="product_development_trends",
                        short_explanation="Backed by real event.",
                        related_competitors=["OpenAI"],
                        supporting_event_ids=[ev_ids[0]],
                        confidence="high",
                        facts=["OpenAI launched Enterprise Codex Update."],
                        ai_interpretation="Supports enterprise code adoption.",
                        why_it_matters="Key workflow capability.",
                        potential_business_implication="Higher competition in dev tools.",
                        suggested_action="Evaluate coding agent benchmarks.",
                    ),
                    _GroqInsightItem(
                        title="Uncited Speculative Insight",
                        category="market_trends",
                        short_explanation="Missing valid citation.",
                        related_competitors=["Anthropic"],
                        supporting_event_ids=[888888],  # bogus ID -> must become empty, NOT ev_ids[0]!
                        confidence="low",
                        facts=["Unverified claim that must not appear in facts."],
                        ai_interpretation="Speculative observation.",
                        why_it_matters="Needs evidence first.",
                        potential_business_implication="None until verified.",
                        suggested_action="Collect verified source data.",
                    ),
                ],
            ),
            "qwen/qwen3.8-27b",
        )
    )

    # Comparison: uncited 'fact' observation downgrades to unverified ai_interpretation with []
    mock_groq_cmp = MagicMock(spec=GroqService)
    mock_groq_cmp.generate_structured_json = AsyncMock(
        return_value=(
            _GroqComparisonPayload(
                overview_facts=["OpenAI and Anthropic released updates."],
                overview_interpretation="Distinct strategies.",
                dimensions=[
                    _GroqDimSynthesis(
                        dimension_key="product_launches",
                        factual_summary="OpenAI shipped Enterprise Codex Update.",
                        ai_interpretation="Active developer focus.",
                    )
                ],
                historical_developments=[
                    _GroqObsItem(statement="Verified launch milestone.", supporting_event_ids=[ev_ids[0]]),
                    _GroqObsItem(statement="Uncited timeline claim.", supporting_event_ids=[777777]),
                ],
                key_similarities=[],
                important_differences=[],
                strategic_implications=[],
            ),
            "qwen/qwen3.8-27b",
        )
    )

    # Chat: bogus citations -> source_evidence_facts cleared & isolated into unverified_claims
    mock_groq_chat = MagicMock(spec=GroqService)
    mock_groq_chat.generate_structured_json = AsyncMock(
        return_value=(
            _GroqChatPayload(
                answer="Potentially related developments occurred.",
                source_evidence_facts=["Unsupported assertion with bogus citation."],
                supporting_event_ids=[777777],
                historical_context_summary="None returned.",
                ai_interpretation="Cannot verify claim from DB citations.",
                suggested_actions=["Verify primary documentation."],
            ),
            "qwen/qwen3.8-27b",
        )
    )

    # Reports: category with 0 DB matches ('pricing_changes') -> uncited factual claim downgraded
    mock_groq_rep = MagicMock(spec=GroqService)
    mock_groq_rep.generate_structured_json = AsyncMock(
        return_value=(
            _GroqReportPayload(
                executive_summary="No verified pricing changes in scope.",
                key_developments_facts=["Unverified pricing statement."],
                competitor_notes=[],
                historical_analysis="No pricing changes recorded.",
                evidence_backed_trends=[],
                opportunities_and_risks=[],
                suggested_actions=[],
                supporting_event_ids=[999999],
            ),
            "qwen/qwen3.8-27b",
        )
    )

    app.dependency_overrides[get_insights_service] = lambda: InsightsService(
        groq_service=mock_groq_ins, hindsight_service=mock_hs
    )
    app.dependency_overrides[get_comparison_service] = lambda: ComparisonService(
        groq_service=mock_groq_cmp, hindsight_service=mock_hs
    )
    app.dependency_overrides[get_chat_service] = lambda: ChatService(
        groq_service=mock_groq_chat, hindsight_service=mock_hs
    )
    app.dependency_overrides[get_reports_service] = lambda: ReportsService(
        groq_service=mock_groq_rep, hindsight_service=mock_hs
    )

    with TestClient(app) as client:
        ins_body = client.post("/api/insights/analyze", json={}).json()
        verified_ins, uncited_ins = ins_body["insights"]
        assert verified_ins["evidence_verified"] is True
        assert verified_ins["unverified_claims"] == []
        assert verified_ins["supporting_events"][0]["event_id"] == ev_ids[0]
        assert verified_ins["supporting_events"][0]["source_url"] == "https://openai.com/index/enterprise-codex"

        assert uncited_ins["supporting_events"] == []
        assert uncited_ins["facts"] == []
        assert uncited_ins["evidence_verified"] is False
        assert uncited_ins["unverified_claims"] == ["Unverified claim that must not appear in facts."]
        assert uncited_ins["unverified_claim_notice"]

        cmp_body = client.post(
            "/api/comparison",
            json={"competitor_ids": [ids["openai_id"], ids["anthropic_id"]]},
        ).json()
        hist_obs = cmp_body["historical_developments"]
        assert hist_obs[0]["basis_type"] == "fact"
        assert hist_obs[0]["evidence_verified"] is True
        assert [e["event_id"] for e in hist_obs[0]["supporting_events"]] == [ev_ids[0]]

        assert hist_obs[1]["supporting_events"] == []
        assert hist_obs[1]["basis_type"] == "ai_interpretation"
        assert hist_obs[1]["evidence_verified"] is False
        assert hist_obs[1]["evidence_status"] == "unverified_claim"

        chat_body = client.post("/api/chat", json={"question": "Any Codex launches?"}).json()
        assert chat_body["supporting_events"] == []
        assert chat_body["source_evidence_facts"] == []
        assert chat_body["evidence_verified"] is False
        assert chat_body["unverified_claims"] == ["Unsupported assertion with bogus citation."]

        # Pricing report with 0 DB matches returns insufficient_data WITHOUT calling Groq
        pricing_rep = client.post(
            "/api/reports/generate",
            json={"report_type": "pricing_changes", "competitor_ids": [ids["openai_id"]]},
        ).json()
        assert pricing_rep["status"] == "insufficient_data"
        assert pricing_rep["supporting_events"] == []
        assert pricing_rep["key_developments_facts"] == []
        mock_groq_rep.generate_structured_json.assert_not_called()

        # Overview report where Groq returns bogus supporting_event_ids -> factual claims isolated as unverified
        # even though competitor_observations holds real DB rows
        rep_body = client.post(
            "/api/reports/generate",
            json={"report_type": "competitor_overview", "competitor_ids": [ids["openai_id"]]},
        ).json()
        assert rep_body["status"] == "completed"
        assert rep_body["key_developments_facts"] == []
        assert rep_body["evidence_verified"] is False
        assert rep_body["unverified_claims"] == ["Unverified pricing statement."]
        mock_groq_rep.generate_structured_json.assert_awaited_once()

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


# ---------------------------------------------------------------------------
# 4. Snapshot isolation: global vs competitor/date/focus-scoped snapshots
# ---------------------------------------------------------------------------


def test_insights_snapshot_isolation_preserves_global_dashboard_and_protects_reports(
    tmp_path, monkeypatch
):
    app, SessionFactory, engine = _build_isolated_app(tmp_path, monkeypatch)
    ids = _seed_three_competitors(SessionFactory)
    ev_ids = ids["ev_ids"]

    mock_hs = MagicMock(spec=HindsightService)
    mock_hs.default_bank_id = "competitoriq-intel"
    mock_hs.recall_competitor_intelligence = AsyncMock(
        return_value=MemoryRecallOutcome(success=True, bank_id="competitoriq-intel", query="q", count=0, results=[])
    )
    mock_hs.reflect_competitor_strategy = AsyncMock(
        return_value=MemoryReflectOutcome(success=True, bank_id="competitoriq-intel", query="q", text="", based_on_count=0)
    )

    def _make_ins_groq(title_prefix: str, target_ev_indices: list[tuple[int, str]]):
        items = [
            _GroqInsightItem(
                title=f"{title_prefix} — {comp_label}",
                category="competitor_strategy",
                short_explanation=f"Analysis for {comp_label}.",
                related_competitors=[comp_label],
                supporting_event_ids=[ev_ids[idx]],
                confidence="high",
                facts=[f"Fact about {comp_label}."],
                ai_interpretation=f"Strategic take on {comp_label}.",
                why_it_matters="Important trend.",
                potential_business_implication="Market impact.",
                suggested_action="Monitor.",
            )
            for idx, comp_label in target_ev_indices
        ]
        m = MagicMock(spec=GroqService)
        m.generate_structured_json = AsyncMock(
            return_value=(
                _GroqInsightsPayload(executive_summary=f"{title_prefix} Executive", insights=items),
                "qwen/qwen3.8-27b",
            )
        )
        return m

    with TestClient(app) as client:
        # Step 1: Run GLOBAL unfiltered landscape analysis (OpenAI + Anthropic + Google)
        app.dependency_overrides[get_insights_service] = lambda: InsightsService(
            groq_service=_make_ins_groq(
                "Global Landscape",
                [(0, "OpenAI"), (1, "Anthropic"), (2, "Google / Google DeepMind")],
            ),
            hindsight_service=mock_hs,
        )
        r_global = client.post("/api/insights/analyze", json={})
        assert r_global.status_code == 200
        assert r_global.json()["total"] == 3

        # Step 2: Run competitor-specific analysis for OpenAI ONLY
        app.dependency_overrides[get_insights_service] = lambda: InsightsService(
            groq_service=_make_ins_groq("OpenAI Deep Dive", [(0, "OpenAI")]),
            hindsight_service=mock_hs,
        )
        r_scoped_openai = client.post(
            "/api/insights/analyze",
            json={"competitor_id": ids["openai_id"]},
        )
        assert r_scoped_openai.status_code == 200
        assert r_scoped_openai.json()["total"] == 1

        # Step 3: Run date/focus-scoped analysis without competitor_id
        app.dependency_overrides[get_insights_service] = lambda: InsightsService(
            groq_service=_make_ins_groq("December Focus", [(1, "Anthropic")]),
            hindsight_service=mock_hs,
        )
        r_scoped_focus = client.post(
            "/api/insights/analyze",
            json={"focus_query": "safety standards"},
        )
        assert r_scoped_focus.status_code == 200

        # Global Dashboard GET /api/insights MUST STILL serve the 3-competitor Global Landscape snapshot!
        get_global = client.get("/api/insights").json()
        assert get_global["executive_summary"] == "Global Landscape Executive"
        assert get_global["total"] == 3

        # Filtering GET /api/insights for Anthropic MUST still filter the global snapshot cleanly!
        get_anthropic = client.get(f"/api/insights?competitor_id={ids['anthropic_id']}").json()
        assert get_anthropic["executive_summary"] == "Global Landscape Executive"
        assert get_anthropic["total"] == 1
        assert get_anthropic["insights"][0]["related_competitors"] == ["Anthropic"]

        # Filtering GET /api/insights for OpenAI returns OpenAI's dedicated scoped snapshot!
        get_openai = client.get(f"/api/insights?competitor_id={ids['openai_id']}").json()
        assert get_openai["executive_summary"] == "OpenAI Deep Dive Executive"
        assert get_openai["total"] == 1

        # Confirm DB persisted scoped rows cleanly under INSIGHTS_SCOPED_REPORT_TYPE without polluting /api/reports
        with SessionFactory() as db:
            all_snaps = list(
                db.scalars(
                    select(Report).where(
                        Report.report_type.in_((INSIGHTS_REPORT_TYPE, INSIGHTS_SCOPED_REPORT_TYPE))
                    )
                ).all()
            )
            assert [r.report_type for r in all_snaps].count(INSIGHTS_REPORT_TYPE) == 1
            assert [r.report_type for r in all_snaps].count(INSIGHTS_SCOPED_REPORT_TYPE) == 2
            scoped_id = next(r.id for r in all_snaps if r.report_type == INSIGHTS_SCOPED_REPORT_TYPE)

            # Also verify legacy misclassified pre-6B row cannot shadow global snapshot
            legacy_scoped = Report(
                competitor_id=None,
                title="Legacy Scoped Snapshot",
                report_type=INSIGHTS_REPORT_TYPE,
                summary="Legacy date scoped",
                content=r_scoped_focus.json()["insights"]
                and r_global.json()["executive_summary"]
                and InsightsService._parse_snapshot_row(all_snaps[0])
                .model_copy(
                    update={
                        "executive_summary": "Legacy Shadow Attempt",
                        "scope_start_date": datetime(2026, 12, 1, tzinfo=timezone.utc),
                    }
                )
                .model_dump_json(),
                hindsight_bank_id="competitoriq-intel",
                based_on_count=1,
                created_at=datetime(2026, 12, 19, 23, 0, tzinfo=timezone.utc),
            )
            db.add(legacy_scoped)
            db.commit()

        assert client.get("/api/insights").json()["executive_summary"] == "Global Landscape Executive"
        assert client.get("/api/reports").json()["total"] == 0
        assert client.get(f"/api/reports/{scoped_id}").status_code == 404
        assert client.delete(f"/api/reports/{scoped_id}").status_code == 403

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


# ---------------------------------------------------------------------------
# 5. Hindsight competitor-tag & date-range filtering + verification
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_hindsight_multi_competitor_tags_date_windows_and_verification(
    tmp_path, monkeypatch
):
    # Helper unit checks
    assert build_hindsight_tags(["OpenAI", "Anthropic", "OpenAI"]) == [
        "competitor:openai",
        "competitor:anthropic",
    ]
    assert build_hindsight_tags(None) is None

    start = datetime(2026, 12, 1, tzinfo=timezone.utc)
    end = datetime(2026, 12, 19, tzinfo=timezone.utc)
    tw = build_hindsight_temporal_window(start, end)
    assert tw == {"start": start, "end": end}
    # Never invent start boundary when only end_date exists
    assert build_hindsight_temporal_window(None, end) is None

    # Scope verification rejects cross-competitor, undated when bounded, and out-of-range memories
    valid_mem = RecalledMemoryItem(
        id="ok-1",
        text="Anthropic safety update",
        metadata={"competitor": "Anthropic"},
        tags=["competitor:anthropic"],
        occurred_start="2026-12-10T12:00:00+00:00",
    )
    wrong_comp = RecalledMemoryItem(
        id="bad-comp",
        text="Google DeepMind Kinome",
        metadata={"competitor": "Google / Google DeepMind"},
        tags=["competitor:google-google-deepmind"],
        occurred_start="2026-12-10T12:00:00+00:00",
    )
    old_mem = RecalledMemoryItem(
        id="bad-old",
        text="OpenAI old event",
        metadata={"competitor": "OpenAI"},
        tags=["competitor:openai"],
        occurred_start="2026-11-15T10:00:00+00:00",
    )
    undated_mem = RecalledMemoryItem(
        id="bad-nodate",
        text="OpenAI undated memory",
        metadata={"competitor": "OpenAI"},
        tags=["competitor:openai"],
        occurred_start=None,
    )
    assert verify_memory_matches_scope(
        valid_mem, allowed_competitors=["OpenAI", "Anthropic"], start_date=start, end_date=end
    )
    assert not verify_memory_matches_scope(
        wrong_comp, allowed_competitors=["OpenAI", "Anthropic"], start_date=start, end_date=end
    )
    assert not verify_memory_matches_scope(
        old_mem, allowed_competitors=["OpenAI", "Anthropic"], start_date=start, end_date=end
    )
    assert not verify_memory_matches_scope(
        undated_mem, allowed_competitors=["OpenAI", "Anthropic"], start_date=start, end_date=end
    )

    # Verify HindsightService.recall_memories forwards temporal_window only when present
    mock_hs_client = MagicMock()
    mock_hs_client.arecall = AsyncMock(return_value=SimpleNamespace(results=[]))
    mock_hs_client.aclose = AsyncMock()
    hs_real_wrapper = HindsightService(api_key="hsk_secret_123", default_bank_id="competitoriq-intel")
    hs_real_wrapper._create_client = MagicMock(return_value=mock_hs_client)

    await hs_real_wrapper.recall_competitor_intelligence(
        query="OpenAI vs Anthropic",
        tags=["competitor:openai", "competitor:anthropic"],
        tags_match="any_strict",
        temporal_window=tw,
    )
    arecall_kwargs = mock_hs_client.arecall.call_args.kwargs
    assert arecall_kwargs["tags"] == ["competitor:openai", "competitor:anthropic"]
    assert arecall_kwargs["tags_match"] == "any_strict"
    assert arecall_kwargs["temporal_window"] == tw

    # Integration check via Comparison + Timeline endpoints ensuring multi-competitor tags, dates & verification
    app, SessionFactory, engine = _build_isolated_app(tmp_path, monkeypatch)
    ids = _seed_three_competitors(SessionFactory)

    mock_hs = MagicMock(spec=HindsightService)
    mock_hs.default_bank_id = "competitoriq-intel"
    mock_hs.recall_competitor_intelligence = AsyncMock(
        return_value=MemoryRecallOutcome(
            success=True,
            bank_id="competitoriq-intel",
            query="q",
            count=4,
            results=[valid_mem, wrong_comp, old_mem, undated_mem],
        )
    )
    mock_hs.reflect_competitor_strategy = AsyncMock(
        return_value=MemoryReflectOutcome(
            success=True,
            bank_id="competitoriq-intel",
            query="q",
            text="Comparison insight.",
            based_on_count=2,
            based_on_items=[valid_mem, wrong_comp],
        )
    )
    mock_groq = MagicMock(spec=GroqService)
    mock_groq.generate_structured_json = AsyncMock(
        return_value=(
            _GroqComparisonPayload(
                overview_facts=["OpenAI and Anthropic released updates."],
                overview_interpretation="Focused comparison.",
                dimensions=[],
                historical_developments=[],
                key_similarities=[],
                important_differences=[],
                strategic_implications=[],
            ),
            "qwen/qwen3.8-27b",
        )
    )

    app.dependency_overrides[get_comparison_service] = lambda: ComparisonService(
        groq_service=mock_groq, hindsight_service=mock_hs
    )
    app.dependency_overrides[get_timeline_hindsight_service] = lambda: mock_hs

    with TestClient(app) as client:
        cmp_res = client.post(
            "/api/comparison",
            json={
                "competitor_ids": [ids["openai_id"], ids["anthropic_id"]],
                "start_date": start.isoformat(),
                "end_date": end.isoformat(),
            },
        )
        assert cmp_res.status_code == 200
        cmp_data = cmp_res.json()

        # Verify Hindsight was invoked with multi-competitor strict tags & temporal_window (and Reflect NEVER received unsupported temporal_window)
        rec_call = mock_hs.recall_competitor_intelligence.call_args.kwargs
        assert rec_call["tags"] == ["competitor:openai", "competitor:anthropic"]
        assert rec_call["tags_match"] == "any_strict"
        assert rec_call["temporal_window"] == {"start": start, "end": end}

        ref_call = mock_hs.reflect_competitor_strategy.call_args.kwargs
        assert ref_call["tags"] == ["competitor:openai", "competitor:anthropic"]
        assert ref_call["tags_match"] == "any_strict"
        assert "temporal_window" not in ref_call

        # Returned memories verified: ONLY valid_mem survives post-filtering!
        assert [m["memory_id"] for m in cmp_data["historical_memories"]] == ["ok-1"]
        assert cmp_data["hindsight"]["recalled_memories_count"] == 1
        assert cmp_data["hindsight"]["reflect_based_on_count"] == 1

        # Timeline with competitor_id + date bounds passes tags & temporal_window cleanly
        mock_hs.recall_competitor_intelligence.reset_mock()
        tl_res = client.get(
            "/api/timeline",
            params={
                "competitor_id": ids["anthropic_id"],
                "start_date": start.isoformat(),
                "end_date": end.isoformat(),
                "include_memory_context": "true",
            },
        )
        assert tl_res.status_code == 200
        tl_rec_call = mock_hs.recall_competitor_intelligence.call_args.kwargs
        assert tl_rec_call["tags"] == ["competitor:anthropic"]
        assert tl_rec_call["tags_match"] == "any_strict"
        assert tl_rec_call["temporal_window"] == {"start": start, "end": end}
        assert tl_res.json()["hindsight"]["recalled_memories_count"] == 1

    # Also test gather_hindsight_evidence directly with only end_date (no fabricated start_date)
    mock_hs.recall_competitor_intelligence.reset_mock()
    mems, tele, _ = await gather_hindsight_evidence(
        mock_hs,
        recall_query="q",
        reflect_query="rq",
        competitors_for_tags=["OpenAI", "Anthropic"],
        end_date=datetime(2026, 12, 1, tzinfo=timezone.utc),
    )
    assert "temporal_window" not in mock_hs.recall_competitor_intelligence.call_args.kwargs
    assert [m.memory_id for m in mems] == ["bad-old"]  # Only Nov 15 <= Dec 1 passes post-filter!
    assert tele.recalled_memories_count == 1

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


# ---------------------------------------------------------------------------
# 6. Stage 6B Remediation Regression Tests (4 Medium Findings)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_remediation_reflect_summary_omitted_on_out_of_range_date_scope(
    tmp_path, monkeypatch
):
    start = datetime(2026, 12, 1, tzinfo=timezone.utc)
    end = datetime(2026, 12, 19, tzinfo=timezone.utc)

    in_range = RecalledMemoryItem(
        id="dec-1",
        text="December Codex launch",
        metadata={"competitor": "OpenAI"},
        tags=["competitor:openai"],
        occurred_start="2026-12-10T12:00:00+00:00",
    )
    out_of_range = RecalledMemoryItem(
        id="nov-1",
        text="November private event",
        metadata={"competitor": "OpenAI"},
        tags=["competitor:openai"],
        occurred_start="2026-11-05T10:00:00+00:00",
    )

    mock_hs = MagicMock(spec=HindsightService)
    mock_hs.default_bank_id = "competitoriq-intel"
    mock_hs.recall_competitor_intelligence = AsyncMock(
        return_value=MemoryRecallOutcome(
            success=True, bank_id="competitoriq-intel", query="q", count=0, results=[]
        )
    )

    # A. 100% out-of-range based_on_items -> reflect_summary cleared & prompt protected
    mock_hs.reflect_competitor_strategy = AsyncMock(
        return_value=MemoryReflectOutcome(
            success=True,
            bank_id="competitoriq-intel",
            query="q",
            text="SUMMARY_FROM_NOVEMBER_EVENT",
            based_on_count=1,
            based_on_items=[out_of_range],
        )
    )
    mems_a, tele_a, _ = await gather_hindsight_evidence(
        mock_hs,
        recall_query="q",
        reflect_query="rq",
        competitors_for_tags=["OpenAI"],
        start_date=start,
        end_date=end,
    )
    assert mems_a == []
    assert tele_a.reflect_summary is None
    assert tele_a.reflect_success is False
    assert tele_a.reflect_based_on_count == 0
    assert tele_a.reflect_error and "date range" in tele_a.reflect_error.lower()

    # Verify ComparisonService prompt does NOT include the omitted November narrative
    app, SessionFactory, engine = _build_isolated_app(tmp_path, monkeypatch)
    ids = _seed_three_competitors(SessionFactory)
    mock_groq = MagicMock(spec=GroqService)
    mock_groq.generate_structured_json = AsyncMock(
        return_value=(
            _GroqComparisonPayload(
                overview_facts=["Scoped check."],
                overview_interpretation="No leaked context.",
                dimensions=[],
                historical_developments=[],
                key_similarities=[],
                important_differences=[],
                strategic_implications=[],
            ),
            "qwen/qwen3.8-27b",
        )
    )
    app.dependency_overrides[get_comparison_service] = lambda: ComparisonService(
        groq_service=mock_groq, hindsight_service=mock_hs
    )
    with TestClient(app) as client:
        cmp_res = client.post(
            "/api/comparison",
            json={
                "competitor_ids": [ids["openai_id"], ids["anthropic_id"]],
                "start_date": start.isoformat(),
                "end_date": end.isoformat(),
            },
        )
        assert cmp_res.status_code == 200
        prompt_sent = mock_groq.generate_structured_json.call_args.kwargs["user_prompt"]
        assert "SUMMARY_FROM_NOVEMBER_EVENT" not in prompt_sent
        assert cmp_res.json()["hindsight"]["reflect_summary"] is None
        assert any("omitted" in w.lower() for w in cmp_res.json()["warnings"])
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()

    # B. Mixed in-range + out-of-range -> summary omitted, valid in-range memory preserved
    mock_hs.reflect_competitor_strategy = AsyncMock(
        return_value=MemoryReflectOutcome(
            success=True,
            bank_id="competitoriq-intel",
            query="q",
            text="MIXED_NOVEMBER_AND_DECEMBER_SUMMARY",
            based_on_count=2,
            based_on_items=[in_range, out_of_range],
        )
    )
    mems_b, tele_b, _ = await gather_hindsight_evidence(
        mock_hs,
        recall_query="q",
        reflect_query="rq",
        competitors_for_tags=["OpenAI"],
        start_date=start,
        end_date=end,
    )
    assert [m.memory_id for m in mems_b] == ["dec-1"]
    assert tele_b.reflect_based_on_count == 1
    assert tele_b.reflect_summary is None
    assert tele_b.reflect_success is False
    assert tele_b.reflect_error and "preserved" in tele_b.reflect_error.lower()

    # C. Fully in-range -> summary preserved cleanly
    mock_hs.reflect_competitor_strategy = AsyncMock(
        return_value=MemoryReflectOutcome(
            success=True,
            bank_id="competitoriq-intel",
            query="q",
            text="VERIFIED_DECEMBER_SUMMARY",
            based_on_count=1,
            based_on_items=[in_range],
        )
    )
    mems_c, tele_c, _ = await gather_hindsight_evidence(
        mock_hs,
        recall_query="q",
        reflect_query="rq",
        competitors_for_tags=["OpenAI"],
        start_date=start,
        end_date=end,
    )
    assert [m.memory_id for m in mems_c] == ["dec-1"]
    assert tele_c.reflect_summary == "VERIFIED_DECEMBER_SUMMARY"
    assert tele_c.reflect_success is True

    # D. Date filter active with no based_on_items -> unverifiable prose omitted
    mock_hs.reflect_competitor_strategy = AsyncMock(
        return_value=MemoryReflectOutcome(
            success=True,
            bank_id="competitoriq-intel",
            query="q",
            text="UNVERIFIABLE_SUMMARY",
            based_on_count=0,
            based_on_items=[],
        )
    )
    _, tele_d, _ = await gather_hindsight_evidence(
        mock_hs,
        recall_query="q",
        reflect_query="rq",
        competitors_for_tags=["OpenAI"],
        start_date=start,
        end_date=end,
    )
    assert tele_d.reflect_summary is None
    assert tele_d.reflect_success is False


@pytest.mark.asyncio
async def test_remediation_singleflight_owner_cancellation_and_exception_cleanup():
    from backend.security import AppRateLimitState, run_cached_singleflight_probe

    # A. Cancelling first waiter keeps shared task alive, prevents duplicate probe, and caches result
    state = AppRateLimitState()
    started = asyncio.Event()
    calls = 0

    async def slow_ok_probe():
        nonlocal calls
        calls += 1
        started.set()
        await asyncio.sleep(0.08)
        return ("ok", "connected")

    t1 = asyncio.create_task(
        run_cached_singleflight_probe(
            state,
            probe_name="groq_connectivity",
            cache_attr="groq_probe_cache",
            cache_key=None,
            cache_ttl=60,
            probe_fn=slow_ok_probe,
        )
    )
    await started.wait()
    t1.cancel()
    with pytest.raises(asyncio.CancelledError):
        await t1

    # Active shared task must remain registered while running
    assert len(state._inflight_probes) == 1
    r2 = await run_cached_singleflight_probe(
        state,
        probe_name="groq_connectivity",
        cache_attr="groq_probe_cache",
        cache_key=None,
        cache_ttl=60,
        probe_fn=slow_ok_probe,
    )
    assert r2 == ("ok", "connected")
    assert calls == 1
    assert state._inflight_probes == {}
    assert state.groq_probe_cache is not None
    assert state.groq_probe_cache[2] == ("ok", "connected")

    # B. Exception in detached task after caller cancellation cleans up & avoids unretrieved warning
    err_state = AppRateLimitState()
    err_started = asyncio.Event()

    async def failing_probe():
        err_started.set()
        await asyncio.sleep(0.04)
        raise RuntimeError("transient upstream failure")

    t_err = asyncio.create_task(
        run_cached_singleflight_probe(
            err_state,
            probe_name="groq_connectivity",
            cache_attr="groq_probe_cache",
            cache_key="err-key",
            cache_ttl=60,
            probe_fn=failing_probe,
        )
    )
    await err_started.wait()
    t_err.cancel()
    with pytest.raises(asyncio.CancelledError):
        await t_err

    await asyncio.sleep(0.08)
    assert err_state._inflight_probes == {}
    assert err_state.groq_probe_cache is None


def test_remediation_focus_query_snapshot_isolation(tmp_path, monkeypatch):
    app, SessionFactory, engine = _build_isolated_app(tmp_path, monkeypatch)
    ids = _seed_three_competitors(SessionFactory)
    ev_ids = ids["ev_ids"]

    mock_hs = MagicMock(spec=HindsightService)
    mock_hs.default_bank_id = "competitoriq-intel"
    mock_hs.recall_competitor_intelligence = AsyncMock(
        return_value=MemoryRecallOutcome(
            success=True, bank_id="competitoriq-intel", query="q", count=0, results=[]
        )
    )
    mock_hs.reflect_competitor_strategy = AsyncMock(
        return_value=MemoryReflectOutcome(
            success=True, bank_id="competitoriq-intel", query="q", text="", based_on_count=0
        )
    )

    def _make_ins_groq(summary: str, ev_idx: int, comp_label: str):
        m = MagicMock(spec=GroqService)
        m.generate_structured_json = AsyncMock(
            return_value=(
                _GroqInsightsPayload(
                    executive_summary=summary,
                    insights=[
                        _GroqInsightItem(
                            title=summary,
                            category="competitor_strategy",
                            short_explanation=summary,
                            related_competitors=[comp_label],
                            supporting_event_ids=[ev_ids[ev_idx]],
                            confidence="high",
                            facts=[f"Verified fact for {comp_label}."],
                            ai_interpretation="Interpretation.",
                            why_it_matters="Matters.",
                            potential_business_implication="Impact.",
                            suggested_action="Monitor.",
                        )
                    ],
                ),
                "qwen/qwen3.8-27b",
            )
        )
        return m

    with TestClient(app) as client:
        # 1. Global snapshot
        app.dependency_overrides[get_insights_service] = lambda: InsightsService(
            groq_service=_make_ins_groq("Global Landscape Executive", 0, "OpenAI"),
            hindsight_service=mock_hs,
        )
        assert client.post("/api/insights/analyze", json={}).status_code == 200

        # 2. Full OpenAI competitor snapshot
        app.dependency_overrides[get_insights_service] = lambda: InsightsService(
            groq_service=_make_ins_groq("Full OpenAI Executive", 0, "OpenAI"),
            hindsight_service=mock_hs,
        )
        assert (
            client.post("/api/insights/analyze", json={"competitor_id": ids["openai_id"]}).status_code
            == 200
        )

        # 3. Narrow focus-query snapshot for the same competitor_id
        app.dependency_overrides[get_insights_service] = lambda: InsightsService(
            groq_service=_make_ins_groq("Cyber Defense Focus Only", 0, "OpenAI"),
            hindsight_service=mock_hs,
        )
        assert (
            client.post(
                "/api/insights/analyze",
                json={"competitor_id": ids["openai_id"], "focus_query": "cyber defense only"},
            ).status_code
            == 200
        )

        # Unfiltered competitor read MUST still return Full OpenAI Executive (never shadowed)
        openai_full = client.get(f"/api/insights?competitor_id={ids['openai_id']}").json()
        assert openai_full["executive_summary"] == "Full OpenAI Executive"

        # Global dashboard read MUST still return Global Landscape Executive
        global_view = client.get("/api/insights").json()
        assert global_view["executive_summary"] == "Global Landscape Executive"

    # Explicit normalized focus_query lookup retrieves the dedicated focus snapshot
    with SessionFactory() as db:
        focus_loaded = InsightsService.get_insights(
            db, competitor_id=ids["openai_id"], focus_query="  CYBER  defense ONLY "
        )
        assert focus_loaded.executive_summary == "Cyber Defense Focus Only"

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_remediation_strict_status_classification_and_plaintext_redaction():
    # Model name / request ID containing 429 must NOT trigger rate-limit classification
    model_429_err = (
        "Error code: 400 - {'error': {'message': 'Invalid model id foo-429b', "
        "'request_id': 'req_01429'}}"
    )
    assert sanitize_public_error(model_429_err) == "Upstream API request rejected."

    # Plain-text Error code: N - ... messages without JSON braces must be redacted cleanly
    plain_400 = "Error code: 400 - Invalid parameter foo=bar org_secretOrgXYZ gsk_real_key_value_99"
    redacted_plain = sanitize_public_error(plain_400, secrets=("gsk_real_key_value_99",))
    assert redacted_plain == "Upstream API request rejected."
    assert "foo=bar" not in redacted_plain
    assert "org_secretOrgXYZ" not in redacted_plain
    assert "gsk_real_key_value_99" not in redacted_plain

    prefixed_plain = "Groq extraction failed: Error code: 400 - raw upstream diagnostic text"
    assert (
        sanitize_public_error(prefixed_plain)
        == "Groq extraction failed: Upstream API request rejected."
    )

    # Actual HTTP status codes classify accurately without leaking raw bodies
    assert (
        sanitize_public_error(
            "Error code: 429 - {'error': {'message': 'Rate limit exceeded for org_123'}}"
        )
        == "Upstream AI service is temporarily rate-limited. Please retry shortly."
    )
    assert (
        sanitize_public_error(
            "Error code: 429 - {'error': {'message': 'Rate limit on requests per day (RPD): Limit 100'}}"
        )
        == "Upstream AI daily quota exhausted. Please wait for quota reset or check provider billing."
    )
    assert (
        sanitize_public_error("Error code: 401 - invalid api key details")
        == "Upstream service credentials could not be verified."
    )
    assert (
        sanitize_public_error("Error code: 403 - forbidden org detail")
        == "Upstream service credentials could not be verified."
    )
    assert (
        sanitize_public_error("Error code: 502 - Bad Gateway upstream host")
        == "Upstream service temporarily unavailable (HTTP 502)."
    )
    assert (
        sanitize_public_error("Error code: 503 - Service Unavailable backend")
        == "Upstream service temporarily unavailable (HTTP 503)."
    )
    assert (
        sanitize_public_error("Error code: 504 - Gateway Timeout upstream")
        == "Upstream service gateway timed out (HTTP 504)."
    )
    assert (
        sanitize_public_error("HTTP 400 Bad Request port 50429")
        == "HTTP 400 Bad Request port 50429"
    )
