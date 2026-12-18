"""Stage 4.6 tests for transient network retry, cross-source near-duplicates, and recovery."""

import json
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from groq import APIConnectionError, InternalServerError
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from ai_engine.groq_client import GroqExtractionError, GroqRateLimitError, GroqService
from ai_engine.hindsight_service import HindsightService, build_event_document_id
from ai_engine.orchestrator import CompetitorIntelligenceOrchestrator
from ai_engine.schemas import BankEnsureResult, ExtractedCompetitorEvent, MemoryRetainOutcome
from backend.database import Base, init_db
from backend.models import CollectedContent, Competitor, CompetitorEvent, Source
from backend.services.monitoring_service import MonitoringService
from data_collector.models import CollectedItem, CollectionResult, SourceCollectionReport
from data_collector.normalizer import canonicalize_url, compute_content_hash


@pytest.fixture(autouse=True)
def _clean_state():
    MonitoringService.reset_execution_state()
    yield
    MonitoringService.reset_execution_state()


def _item(comp: str, title: str, url: str, dt: datetime, body: str | None = None) -> CollectedItem:
    text = body or f"Announcement content covering {title}."
    return CollectedItem(
        competitor_name=comp,
        source_name=f"{comp} Source",
        source_type="rss",
        source_url=url,
        canonical_url=canonicalize_url(url),
        title=title,
        content=text,
        summary=text[:120],
        published_at=dt,
        published_at_raw=dt.isoformat(),
        content_hash=compute_content_hash(title, text),
        collected_at=dt,
    )


def _ok_json(comp: str, title: str, summary: str) -> str:
    return json.dumps(
        {
            "competitor_name": comp,
            "announcement_title": title,
            "summary": summary,
            "event_category": "product_launch",
            "is_relevant": True,
            "key_features_or_changes": [title],
            "verified_facts": [summary],
            "evidence_quotes": [summary],
            "prices_or_metrics": [],
            "business_significance": "Extends competitive capabilities.",
            "potential_competitive_impact": "May influence enterprise adoption.",
            "confidence": "high",
            "evidence_strength_rationale": "Official announcement.",
        }
    )


def _db_session_factory():
    eng = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(eng, "connect")
    def _fk(conn, _rec):
        cur = conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    init_db(target_engine=eng)
    return eng, sessionmaker(autocommit=False, autoflush=False, bind=eng)


@pytest.mark.asyncio
async def test_transient_connection_and_5xx_errors_retry_without_triggering_rate_limit_pause():
    it = _item(
        "Google / Google DeepMind",
        "Advancing frontier cyber defense with Gemini Titanium",
        "https://deepmind.google/blog/advancing-frontier-cyber-defense-with-gemini-titanium/",
        datetime(2026, 12, 16, tzinfo=timezone.utc),
    )
    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    resp_503 = httpx.Response(503, request=req)

    # Case 1: APIConnectionError followed by 503 InternalServerError then success
    client_ok = MagicMock()
    client_ok.chat.completions.create = AsyncMock(
        side_effect=[
            APIConnectionError(request=req),
            InternalServerError("Upstream 503", response=resp_503, body={}),
            SimpleNamespace(
                model="qwen/qwen3.8-27b",
                usage=SimpleNamespace(prompt_tokens=280, completion_tokens=390, total_tokens=670),
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(
                            content=_ok_json(
                                "Google / Google DeepMind",
                                it.title,
                                "Gemini Titanium advances cyber defense.",
                            )
                        )
                    )
                ],
            ),
        ]
    )
    client_ok.close = AsyncMock()

    svc = GroqService(
        api_key="gsk_test_1234",
        model="qwen/qwen3.8-27b",
        default_max_tokens=950,
        max_retries=2,
        retry_base_seconds=1.0,
        retry_max_seconds=20.0,
        min_request_interval_seconds=0.0,
    )
    svc._create_client = MagicMock(return_value=client_ok)

    with patch("ai_engine.groq_client.asyncio.sleep", new_callable=AsyncMock):
        out = await svc.extract_competitor_event(it)
    assert out.announcement_title == it.title
    assert client_ok.chat.completions.create.await_count == 3

    # Case 2: Repeated APIConnectionError exhausts retries -> raises GroqExtractionError (NOT GroqRateLimitError)
    client_dead = MagicMock()
    client_dead.chat.completions.create = AsyncMock(side_effect=APIConnectionError(request=req))
    client_dead.close = AsyncMock()
    svc._create_client = MagicMock(return_value=client_dead)

    with patch("ai_engine.groq_client.asyncio.sleep", new_callable=AsyncMock):
        with pytest.raises(GroqExtractionError) as exc_info:
            await svc.extract_competitor_event(it)
    assert not isinstance(exc_info.value, GroqRateLimitError)
    assert client_dead.chat.completions.create.await_count == 3


@pytest.mark.asyncio
async def test_similar_title_distinct_urls_and_fragments_preserve_records_without_duplicates():
    eng, SessionFactory = _db_session_factory()
    try:
        t0 = datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc)
        # Same company + same title across two distinct URLs / contents (e.g. Google AI Blog vs DeepMind RSS)
        # plus two Anthropic release note items sharing one canonical URL with distinct #fragment anchors.
        a1 = _item(
            "Google / Google DeepMind",
            "Advancing frontier cyber defense with Gemini Titanium",
            "https://blog.google/innovation-and-ai/models-and-research/gemini-models/gemini-titanium/",
            t0,
            body="Gemini Titanium is our frontier cybersecurity model.",
        )
        a2 = _item(
            "Google / Google DeepMind",
            "Advancing frontier cyber defense with Gemini Titanium",
            "https://deepmind.google/blog/advancing-frontier-cyber-defense-with-gemini-titanium/",
            t0,
            body="Advancing frontier cyber defense with Gemini Titanium",
        )
        r1 = _item(
            "Anthropic",
            "Claude Platform release notes — December 16, 2026",
            "https://platform.claude.com/docs/en/release-notes/overview#telemetry-urls",
            t0,
            body="Activity feed telemetry destination URLs change.",
        )
        r2 = _item(
            "Anthropic",
            "Claude Platform release notes — December 16, 2026",
            "https://platform.claude.com/docs/en/release-notes/overview#sign-in-with-claude",
            t0,
            body="Sign in with Claude beta launch.",
        )

        with SessionFactory() as db:
            c_g = Competitor(name="Google / Google DeepMind", slug="google", is_active=True)
            c_a = Competitor(name="Anthropic", slug="anthropic", is_active=True)
            db.add_all([c_g, c_a])
            db.flush()
            s_g = Source(
                competitor_id=c_g.id,
                source_name="Google DeepMind Blog RSS",
                source_type="rss",
                url="https://deepmind.google/blog/rss.xml",
                canonical_url="https://deepmind.google/blog/rss.xml",
                is_active=True,
            )
            db.add(s_g)
            db.flush()
            for cid, it, status in [
                (c_g.id, a1, "processed"),
                (c_g.id, a2, "failed"),
                (c_a.id, r1, "failed"),
                (c_a.id, r2, "failed"),
            ]:
                db.add(
                    CollectedContent(
                        competitor_id=cid,
                        source_id=s_g.id if cid == c_g.id else None,
                        source_type="rss",
                        source_url=it.source_url,
                        canonical_url=it.canonical_url,
                        url_dedup_key=(
                            f"{it.canonical_url}#{it.source_url.split('#', 1)[1]}"
                            if "#" in it.source_url
                            else it.canonical_url
                        ),
                        title=it.title,
                        content=it.content,
                        summary=it.summary,
                        content_hash=it.content_hash,
                        published_at=it.published_at,
                        collected_at=it.collected_at,
                        processing_status=status,
                    )
                )
            db.flush()
            # Pre-existing event for a1 -> must NOT be re-extracted or duplicated!
            a1_row = db.scalar(select(CollectedContent).where(CollectedContent.content_hash == a1.content_hash))
            db.add(
                CompetitorEvent(
                    competitor_id=c_g.id,
                    content_id=a1_row.id,
                    title=a1.title,
                    summary="Already extracted",
                    description="Already extracted",
                    category="product_launch",
                    importance="high",
                    confidence="high",
                    is_relevant=True,
                    business_significance="Important",
                    potential_competitive_impact="High",
                    evidence_strength_rationale="Primary",
                    source_url=a1.source_url,
                    canonical_url=a1.canonical_url,
                    published_at=a1.published_at,
                    collected_at=a1.collected_at,
                    extraction_model="qwen/qwen3.8-27b",
                    extracted_at=t0,
                    hindsight_bank_id="competitoriq-intel",
                    hindsight_document_id=build_event_document_id(a1.content_hash),
                    hindsight_status="retained",
                    hindsight_items_count=1,
                    hindsight_retained_at=t0,
                    created_at=t0,
                    updated_at=t0,
                )
            )
            db.commit()

        extracted_urls = []

        async def fake_extract(it: CollectedItem):
            extracted_urls.append(it.source_url)
            return ExtractedCompetitorEvent(
                competitor_name=it.competitor_name,
                announcement_title=it.title,
                source_url=it.source_url,
                canonical_url=it.canonical_url,
                published_at=it.published_at,
                published_at_raw=it.published_at_raw,
                content_hash=it.content_hash,
                summary=it.content,
                event_category="feature_update",
                is_relevant=True,
                key_features_or_changes=[it.title],
                verified_facts=[it.content],
                evidence_quotes=[it.content],
                prices_or_metrics=[],
                business_significance="Significant update.",
                potential_competitive_impact="Ecosystem improvement.",
                confidence="high",
                evidence_strength_rationale="Official source.",
                extraction_model="qwen/qwen3.8-27b",
            )

        mock_groq = MagicMock(spec=GroqService)
        mock_groq.extract_competitor_event = AsyncMock(side_effect=fake_extract)

        mock_hs = MagicMock(spec=HindsightService)
        mock_hs.default_bank_id = "competitoriq-intel"
        mock_hs.ensure_persistent_bank = AsyncMock(
            return_value=BankEnsureResult(bank_id="competitoriq-intel", success=True, reused=True)
        )
        mock_hs.has_document = AsyncMock(return_value=False)
        mock_hs.retain_competitor_event = AsyncMock(
            side_effect=lambda event, bank_id=None, skip_if_exists=True, known_document_ids=None: MemoryRetainOutcome(
                status="retained",
                success=True,
                bank_id="competitoriq-intel",
                document_id=build_event_document_id(event.content_hash),
                items_count=1,
            )
        )

        orch = CompetitorIntelligenceOrchestrator(groq_service=mock_groq, hindsight_service=mock_hs)
        svc = MonitoringService(orchestrator=orch)

        with patch("backend.services.monitoring_service.DataCollectorPipeline") as MockPipe:
            MockPipe.return_value.__enter__.return_value.collect_all.return_value = CollectionResult(
                items=[],
                reports=[
                    SourceCollectionReport(
                        competitor_name="Google / Google DeepMind",
                        source_name="Google DeepMind Blog RSS",
                        source_type="rss",
                        source_url="https://deepmind.google/blog/rss.xml",
                        items_collected=0,
                    )
                ],
            )
            with SessionFactory() as db:
                res = await svc.run_monitoring(db=db, max_items_to_extract=10, trigger_type="scheduled")

        assert res.events_saved == 3
        assert len(extracted_urls) == 3
        assert a1.source_url not in extracted_urls
        with SessionFactory() as db:
            all_ev = db.scalars(select(CompetitorEvent)).all()
            assert len(all_ev) == 4
            assert len({e.content_id for e in all_ev}) == 4
    finally:
        Base.metadata.drop_all(bind=eng)
        eng.dispose()
