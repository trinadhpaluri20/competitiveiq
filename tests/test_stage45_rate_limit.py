"""Automated tests for Stage 4.5 Groq 429 rate-limit handling, pacing, and failed recovery."""

import asyncio
import json
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from groq import BadRequestError, RateLimitError
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from ai_engine.groq_client import (
    GroqExtractionError,
    GroqRateLimitError,
    GroqRateLimiter,
    GroqService,
    extract_rate_limit_hint,
    parse_groq_duration_seconds,
)
from ai_engine.hindsight_service import HindsightService, build_event_document_id
from ai_engine.orchestrator import CompetitorIntelligenceOrchestrator
from ai_engine.schemas import BankEnsureResult, MemoryRetainOutcome
from backend.database import Base, init_db
from backend.models import CollectedContent, Competitor, CompetitorEvent, Source
from backend.services.monitoring_service import MonitoringService
from data_collector.models import CollectedItem, CollectionResult, SourceCollectionReport
from data_collector.normalizer import canonicalize_url, compute_content_hash


@pytest.fixture(autouse=True)
def _reset_state():
    MonitoringService.reset_execution_state()
    yield
    MonitoringService.reset_execution_state()


def _make_item(comp_name: str, title: str, url: str, dt: datetime, source_name: str = "Official RSS"):
    body = f"Official release details covering {title}."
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


def _valid_payload_json(comp: str, title: str) -> str:
    return json.dumps(
        {
            "competitor_name": comp,
            "announcement_title": title,
            "summary": f"{comp} announced {title}.",
            "event_category": "product_launch",
            "is_relevant": True,
            "key_features_or_changes": [title],
            "verified_facts": [f"{comp} released {title}."],
            "evidence_quotes": [f"Official release details covering {title}."],
            "prices_or_metrics": [],
            "business_significance": "Strengthens product portfolio.",
            "potential_competitive_impact": "May shift enterprise adoption.",
            "confidence": "high",
            "evidence_strength_rationale": "Direct official release.",
        }
    )


def _make_429_error(message: str = "Rate limit exceeded", headers: dict | None = None) -> RateLimitError:
    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    resp = httpx.Response(429, headers=headers or {}, request=req)
    return RateLimitError(message, response=resp, body={"error": {"message": message}})


def _make_400_error(message: str = "Invalid model parameter") -> BadRequestError:
    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    resp = httpx.Response(400, request=req)
    return BadRequestError(message, response=resp, body={"error": {"message": message}})


def _make_db():
    eng = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(eng, "connect")
    def _fk(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    init_db(target_engine=eng)
    return eng, sessionmaker(autocommit=False, autoflush=False, bind=eng)


# ---------------------------------------------------------------------------
# 1. Header Parsing, Retry-After, Backoff & Max Retries
# ---------------------------------------------------------------------------


def test_parse_groq_durations_and_rate_limit_headers():
    assert parse_groq_duration_seconds("449ms") == pytest.approx(0.449)
    assert parse_groq_duration_seconds("4.29s") == pytest.approx(4.29)
    assert parse_groq_duration_seconds("1m5s") == pytest.approx(65.0)
    assert parse_groq_duration_seconds("10h48m0s") == pytest.approx(38880.0)
    assert parse_groq_duration_seconds("12") == pytest.approx(12.0)

    # Prefer Retry-After header when present
    hint, is_daily = extract_rate_limit_hint(
        {"Retry-After": "18", "x-ratelimit-reset-tokens": "5s"}
    )
    assert hint == pytest.approx(18.0)
    assert is_daily is False

    # Fallback to x-ratelimit-reset-tokens when Retry-After missing
    hint_tok, is_daily_tok = extract_rate_limit_hint({"x-ratelimit-reset-tokens": "7.5s"})
    assert hint_tok == pytest.approx(7.5)
    assert is_daily_tok is False

    # Detect exhausted daily RPD quota without confusing reset-tokens
    hint_day, is_daily_day = extract_rate_limit_hint(
        {
            "x-ratelimit-remaining-requests": "0",
            "x-ratelimit-reset-requests": "10h0m0s",
            "x-ratelimit-reset-tokens": "1s",
        }
    )
    assert is_daily_day is True
    assert hint_day == pytest.approx(36000.0)


@pytest.mark.asyncio
async def test_groq_429_respects_retry_after_and_recovers():
    item = _make_item("OpenAI", "GPT Release", "https://openai.com/gpt", datetime.now(timezone.utc))
    sleep_calls = []

    fake_client = MagicMock()
    fake_client.chat.completions.create = AsyncMock(
        side_effect=[
            _make_429_error("OTPM limit", headers={"Retry-After": "12"}),
            SimpleNamespace(
                model="qwen/qwen3.8-27b",
                usage=SimpleNamespace(prompt_tokens=300, completion_tokens=410, total_tokens=710),
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(content=_valid_payload_json("OpenAI", "GPT Release"))
                    )
                ],
            ),
        ]
    )
    fake_client.close = AsyncMock()

    svc = GroqService(
        api_key="gsk_test_1234",
        model="qwen/qwen3.8-27b",
        default_max_tokens=850,
        max_retries=2,
        retry_base_seconds=4.0,
        retry_max_seconds=60.0,
        min_request_interval_seconds=0.0,
    )
    svc._create_client = MagicMock(return_value=fake_client)

    async def fake_sleep(delay):
        sleep_calls.append(delay)

    with patch("ai_engine.groq_client.asyncio.sleep", side_effect=fake_sleep), patch(
        "ai_engine.groq_client.random.uniform", return_value=1.0
    ):
        event_out = await svc.extract_competitor_event(item)

    assert event_out.announcement_title == "GPT Release"
    assert fake_client.chat.completions.create.await_count == 2
    assert fake_client.chat.completions.create.call_args.kwargs["max_tokens"] == 850
    # Wait respected Retry-After (12s) + deterministic test jitter (1s) = 13s
    assert len(sleep_calls) == 1
    assert sleep_calls[0] == pytest.approx(13.0)


@pytest.mark.asyncio
async def test_exponential_backoff_max_retries_and_permanent_error_distinction():
    item = _make_item("Google", "Gemini Launch", "https://deepmind.google/gemini", datetime.now(timezone.utc))
    sleep_calls = []

    fake_client_429 = MagicMock()
    fake_client_429.chat.completions.create = AsyncMock(
        side_effect=[
            _make_429_error("OTPM limit 1"),
            _make_429_error("OTPM limit 2"),
            _make_429_error("OTPM limit 3"),
        ]
    )
    fake_client_429.close = AsyncMock()

    svc = GroqService(
        api_key="gsk_test_1234",
        model="qwen/qwen3.8-27b",
        max_retries=2,
        retry_base_seconds=5.0,
        retry_max_seconds=30.0,
        min_request_interval_seconds=0.0,
    )
    svc._create_client = MagicMock(return_value=fake_client_429)

    with patch("ai_engine.groq_client.asyncio.sleep", side_effect=lambda d: sleep_calls.append(d)), patch(
        "ai_engine.groq_client.random.uniform", return_value=0.5
    ):
        with pytest.raises(GroqRateLimitError):
            await svc.extract_competitor_event(item)

    # 1 initial + 2 retries = 3 total attempts; exponential waits: (5 + 0.5), (10 + 0.5)
    assert fake_client_429.chat.completions.create.await_count == 3
    assert sleep_calls == [pytest.approx(5.5), pytest.approx(10.5)]

    # Permanent 400 error MUST fail immediately on first attempt without retries (not GroqRateLimitError)
    fake_client_400 = MagicMock()
    fake_client_400.chat.completions.create = AsyncMock(side_effect=_make_400_error("Bad parameter"))
    fake_client_400.close = AsyncMock()
    svc._create_client = MagicMock(return_value=fake_client_400)

    with pytest.raises(GroqExtractionError) as exc_info:
        await svc.extract_competitor_event(item)
    assert not isinstance(exc_info.value, GroqRateLimitError)
    assert fake_client_400.chat.completions.create.await_count == 1

    # Daily quota exhaustion with reset > retry_max_seconds stops immediately without sleeping hours
    fake_client_day = MagicMock()
    fake_client_day.chat.completions.create = AsyncMock(
        side_effect=_make_429_error(
            "Daily limit",
            headers={"x-ratelimit-remaining-requests": "0", "x-ratelimit-reset-requests": "5h0m0s"},
        )
    )
    fake_client_day.close = AsyncMock()
    svc._create_client = MagicMock(return_value=fake_client_day)

    with pytest.raises(GroqRateLimitError) as rl_day:
        await svc.extract_competitor_event(item)
    assert rl_day.value.is_daily_limit is True
    assert fake_client_day.chat.completions.create.await_count == 1


@pytest.mark.asyncio
async def test_rate_limiter_enforces_pacing_and_cooldown():
    limiter = GroqRateLimiter(min_interval_seconds=20.0)
    sleeps = []
    now = [100.0]

    def fake_monotonic():
        return now[0]

    async def fake_sleep(delay):
        sleeps.append(delay)
        now[0] += delay

    with patch("ai_engine.groq_client.time.monotonic", side_effect=fake_monotonic), patch(
        "ai_engine.groq_client.asyncio.sleep", side_effect=fake_sleep
    ):
        w1 = await limiter.wait_turn()
        assert w1 == 0.0

        now[0] += 5.0  # only 5s elapsed since call 1 -> waits remaining 15s
        w2 = await limiter.wait_turn()
        assert w2 == pytest.approx(15.0)

        limiter.record_cooldown(30.0)  # upstream 429 cooldown > min_interval (20s)
        w3 = await limiter.wait_turn()
        assert w3 == pytest.approx(30.0)

    assert sleeps == [pytest.approx(15.0), pytest.approx(30.0)]


# ---------------------------------------------------------------------------
# 2. Failed Record Recovery, No Starvation, Duplicate Prevention & Hindsight Independence
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_rate_limit_recovery_fifo_no_starvation_duplicates_or_hindsight_coupling():
    eng, SessionFactory = _make_db()
    try:
        t1 = datetime(2026, 12, 10, 8, 0, tzinfo=timezone.utc)
        t2 = datetime(2026, 12, 11, 8, 0, tzinfo=timezone.utc)
        t3 = datetime(2026, 12, 12, 8, 0, tzinfo=timezone.utc)

        i1 = _make_item("OpenAI", "Older Failed #1", "https://openai.com/failed-1", t1)
        i2 = _make_item("Google", "Older Failed #2", "https://deepmind.google/failed-2", t2)
        i3 = _make_item("Anthropic", "Newer Pending #3", "https://www.anthropic.com/pending-3", t3)

        with SessionFactory() as db:
            comp_openai = Competitor(name="OpenAI", slug="openai", is_active=True)
            comp_google = Competitor(name="Google", slug="google", is_active=True)
            comp_anthropic = Competitor(name="Anthropic", slug="anthropic", is_active=True)
            db.add_all([comp_openai, comp_google, comp_anthropic])
            db.flush()

            src1 = Source(
                competitor_id=comp_openai.id,
                source_name="OpenAI RSS",
                source_type="rss",
                url="https://openai.com/news/rss.xml",
                canonical_url="https://openai.com/news/rss.xml",
                is_active=True,
            )
            db.add(src1)
            db.flush()

            # Pre-seed i1 and i2 as failed from an earlier 429 run, and i3 as newer pending
            db.add_all(
                [
                    CollectedContent(
                        competitor_id=comp_openai.id,
                        source_id=src1.id,
                        source_type="rss",
                        source_url=i1.source_url,
                        canonical_url=i1.canonical_url,
                        url_dedup_key=i1.canonical_url,
                        title=i1.title,
                        content=i1.content,
                        summary=i1.summary,
                        content_hash=i1.content_hash,
                        published_at=i1.published_at,
                        collected_at=i1.collected_at,
                        processing_status="failed",
                        processing_error="Error code: 429",
                    ),
                    CollectedContent(
                        competitor_id=comp_google.id,
                        source_id=None,
                        source_type="rss",
                        source_url=i2.source_url,
                        canonical_url=i2.canonical_url,
                        url_dedup_key=i2.canonical_url,
                        title=i2.title,
                        content=i2.content,
                        summary=i2.summary,
                        content_hash=i2.content_hash,
                        published_at=i2.published_at,
                        collected_at=i2.collected_at,
                        processing_status="failed",
                        processing_error="Error code: 429",
                    ),
                    CollectedContent(
                        competitor_id=comp_anthropic.id,
                        source_id=None,
                        source_type="rss",
                        source_url=i3.source_url,
                        canonical_url=i3.canonical_url,
                        url_dedup_key=i3.canonical_url,
                        title=i3.title,
                        content=i3.content,
                        summary=i3.summary,
                        content_hash=i3.content_hash,
                        published_at=i3.published_at,
                        collected_at=i3.collected_at,
                        processing_status="pending",
                    ),
                ]
            )
            db.commit()

        # Run 1 (max_items_to_extract=3):
        # - Older Failed #1 extracts cleanly, Hindsight FAILS -> event saved in MySQL with hindsight_status='failed'!
        # - Older Failed #2 hits GroqRateLimitError -> remains 'failed', batch stops cleanly WITHOUT wasting quota on #3!
        mock_groq = MagicMock(spec=GroqService)
        run1_calls = []

        async def groq_run1(it):
            run1_calls.append(it.title)
            if "Failed #2" in it.title:
                raise GroqRateLimitError("OTPM 429 persisted", retry_after_seconds=30.0)
            from ai_engine.groq_client import parse_groq_json_payload
            from ai_engine.schemas import ExtractedCompetitorEvent

            p = parse_groq_json_payload(_valid_payload_json(it.competitor_name, it.title))
            return ExtractedCompetitorEvent(
                competitor_name=it.competitor_name,
                announcement_title=it.title,
                source_url=it.source_url,
                canonical_url=it.canonical_url,
                published_at=it.published_at,
                published_at_raw=it.published_at_raw,
                content_hash=it.content_hash,
                summary=p.summary,
                event_category=p.event_category,
                is_relevant=True,
                key_features_or_changes=p.key_features_or_changes,
                verified_facts=p.verified_facts,
                evidence_quotes=p.evidence_quotes,
                prices_or_metrics=[],
                business_significance=p.business_significance,
                potential_competitive_impact=p.potential_competitive_impact,
                confidence=p.confidence,
                evidence_strength_rationale=p.evidence_strength_rationale,
                extraction_model="qwen/qwen3.8-27b",
            )

        mock_groq.extract_competitor_event = AsyncMock(side_effect=groq_run1)

        mock_hs = MagicMock(spec=HindsightService)
        mock_hs.default_bank_id = "competitoriq-intel"
        mock_hs.ensure_persistent_bank = AsyncMock(
            return_value=BankEnsureResult(bank_id="competitoriq-intel", success=True, reused=True)
        )
        mock_hs.has_document = AsyncMock(return_value=False)
        mock_hs.retain_competitor_event = AsyncMock(
            return_value=MemoryRetainOutcome(
                status="failed",
                success=False,
                bank_id="competitoriq-intel",
                document_id=build_event_document_id(i1.content_hash),
                error="Simulated Hindsight outage",
            )
        )

        orch = CompetitorIntelligenceOrchestrator(groq_service=mock_groq, hindsight_service=mock_hs)
        svc = MonitoringService(orchestrator=orch)
        empty_coll = CollectionResult(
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
        )

        with patch("backend.services.monitoring_service.DataCollectorPipeline") as MockPipe:
            MockPipe.return_value.__enter__.return_value.collect_all.return_value = empty_coll
            with SessionFactory() as db:
                r1 = await svc.run_monitoring(db=db, max_items_to_extract=3, trigger_type="scheduled")

        # Strict FIFO picked #1 then #2; paused after 429 so #3 wasn't called or marked failed
        assert run1_calls == ["Older Failed #1", "Older Failed #2"]
        assert r1.rate_limited_failures == 1
        assert r1.rate_limit_paused is True
        assert r1.events_saved == 1
        assert r1.hindsight_retention_failures == 1

        with SessionFactory() as db:
            by_title = {c.title: c for c in db.scalars(select(CollectedContent)).all()}
            assert by_title["Older Failed #1"].processing_status == "processed"
            assert by_title["Older Failed #2"].processing_status == "failed"
            assert by_title["Newer Pending #3"].processing_status == "pending"  # untouched!
            ev = db.scalars(select(CompetitorEvent)).all()
            assert len(ev) == 1
            assert ev[0].hindsight_status == "failed"

        # Run 2 (Groq + Hindsight both healthy):
        # Retries Older Failed #2 FIRST (not starved by Newer Pending #3), processes #3, AND retries Hindsight for #1!
        run2_calls = []

        async def groq_run2(it):
            run2_calls.append(it.title)
            return await groq_run1(SimpleNamespace(**{**it.model_dump(), "title": it.title.replace("Failed", "OK")})) if False else (
                await _extract_ok(it)
            )

        async def _extract_ok(it):
            from ai_engine.groq_client import parse_groq_json_payload
            from ai_engine.schemas import ExtractedCompetitorEvent

            p = parse_groq_json_payload(_valid_payload_json(it.competitor_name, it.title))
            return ExtractedCompetitorEvent(
                competitor_name=it.competitor_name,
                announcement_title=it.title,
                source_url=it.source_url,
                canonical_url=it.canonical_url,
                published_at=it.published_at,
                published_at_raw=it.published_at_raw,
                content_hash=it.content_hash,
                summary=p.summary,
                event_category=p.event_category,
                is_relevant=True,
                key_features_or_changes=p.key_features_or_changes,
                verified_facts=p.verified_facts,
                evidence_quotes=p.evidence_quotes,
                prices_or_metrics=[],
                business_significance=p.business_significance,
                potential_competitive_impact=p.potential_competitive_impact,
                confidence=p.confidence,
                evidence_strength_rationale=p.evidence_strength_rationale,
                extraction_model="qwen/qwen3.8-27b",
            )

        async def groq_run2(it):
            run2_calls.append(it.title)
            return await _extract_ok(it)

        mock_groq.extract_competitor_event = AsyncMock(side_effect=groq_run2)
        retained_seen = set()

        async def hs_ok(event, bank_id=None, skip_if_exists=True, known_document_ids=None):
            doc_id = build_event_document_id(event.content_hash)
            if doc_id in retained_seen:
                return MemoryRetainOutcome(
                    status="skipped_duplicate",
                    success=True,
                    bank_id="competitoriq-intel",
                    document_id=doc_id,
                    items_count=0,
                )
            retained_seen.add(doc_id)
            return MemoryRetainOutcome(
                status="retained",
                success=True,
                bank_id="competitoriq-intel",
                document_id=doc_id,
                items_count=1,
            )

        mock_hs.retain_competitor_event = AsyncMock(side_effect=hs_ok)

        with patch("backend.services.monitoring_service.DataCollectorPipeline") as MockPipe:
            MockPipe.return_value.__enter__.return_value.collect_all.return_value = empty_coll
            with SessionFactory() as db:
                r2 = await svc.run_monitoring(db=db, max_items_to_extract=3, trigger_type="scheduled")

        assert run2_calls == ["Older Failed #2", "Newer Pending #3"]
        assert r2.status == "completed"
        assert r2.events_saved == 2
        assert r2.hindsight_retries_attempted == 1
        assert r2.hindsight_retries_succeeded == 1

        # Run 3 collecting same items again -> 0 Groq calls, 0 duplicate events!
        mock_groq.extract_competitor_event.reset_mock()
        dup_coll = CollectionResult(
            items=[i1, i2, i3],
            reports=[
                SourceCollectionReport(
                    competitor_name="OpenAI",
                    source_name="OpenAI RSS",
                    source_type="rss",
                    source_url="https://openai.com/news/rss.xml",
                    items_collected=0,
                )
            ],
        )
        with patch("backend.services.monitoring_service.DataCollectorPipeline") as MockPipe:
            MockPipe.return_value.__enter__.return_value.collect_all.return_value = dup_coll
            with SessionFactory() as db:
                r3 = await svc.run_monitoring(db=db, max_items_to_extract=3, trigger_type="scheduled")

        mock_groq.extract_competitor_event.assert_not_called()
        assert r3.events_saved == 0
        assert r3.duplicate_items_skipped == 3

        with SessionFactory() as db:
            events_all = db.scalars(select(CompetitorEvent)).all()
            assert len(events_all) == 3
            assert all(e.hindsight_status == "retained" for e in events_all)
    finally:
        Base.metadata.drop_all(bind=eng)
        eng.dispose()
