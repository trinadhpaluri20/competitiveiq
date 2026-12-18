"""Stage 5E backend tests for AI Insights, Competitor Comparison, and Historical Timeline."""

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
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
from backend.models import CollectedContent, Competitor, CompetitorEvent
from backend.routers.comparison import get_comparison_service
from backend.routers.insights import get_insights_service
from backend.routers.timeline import get_timeline_hindsight_service
from backend.services.comparison_service import (
    INSUFFICIENT_EVIDENCE_MSG,
    ComparisonService,
    _GroqComparisonPayload,
    _GroqDimSynthesis,
    _GroqObsItem,
)
from backend.services.insights_service import (
    InsightsService,
    _GroqInsightItem,
    _GroqInsightsPayload,
)
from backend.schemas.stage5e import COMPARISON_DIMENSIONS
from data_collector.normalizer import compute_content_hash


@pytest.fixture()
def isolated_stage5e_env():
    """Isolated SQLite DB with FKs + FastAPI TestClient for Stage 5E tests."""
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
    app = create_app(init_database=False, seed_defaults=False, enable_scheduler=False)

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
    with TestClient(app) as client:
        yield app, client, TestingSessionLocal

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=test_engine)
    test_engine.dispose()


def _seed_sample_events(SessionFactory):
    """Populate 2 competitors and 3 realistic events (including one with published_at=None)."""
    t_old = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    t_mid = datetime(2026, 12, 10, 14, 0, tzinfo=timezone.utc)
    t_new = datetime(2026, 12, 16, 9, 0, tzinfo=timezone.utc)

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

        specs = [
            (
                comp_openai.id,
                "Introducing GPT-6.3 Astra",
                "product_launch",
                "high",
                "high",
                t_new,
                t_new,
                "https://openai.com/index/gpt-6-3-astra",
                ["GPT-6.3 Astra released for coding and audio intelligence."],
                "Reinforces OpenAI's flagship multimodal model tier.",
            ),
            (
                comp_anthropic.id,
                "Anthropic & Arm Model Hardware Standard",
                "partnership",
                "high",
                "high",
                t_mid,
                t_mid,
                "https://www.anthropic.com/news/arm-hardware-standard",
                ["Anthropic partnered with Arm on physical agent hardware standards."],
                "Expands agent deployment into robotics and edge devices.",
            ),
            (
                comp_anthropic.id,
                "Claude Platform Telemetry Feature Update",
                "feature_update",
                "medium",
                "high",
                None,  # Explicitly no published_at from source; collected_at=t_old
                t_old,
                "https://platform.claude.com/docs/release-notes#otel",
                ["OpenTelemetry export exits beta on Claude Platform."],
                "Improves enterprise observability and audit adoption.",
            ),
        ]

        created_ids = []
        created_doc_ids = []
        for cid, title, cat, imp, conf, pub_dt, col_dt, url, facts, sig in specs:
            body = f"Official release text for {title}."
            h = compute_content_hash(title, body)
            doc_id = build_event_document_id(h)
            cc = CollectedContent(
                competitor_id=cid,
                source_type="rss",
                source_url=url,
                canonical_url=url,
                url_dedup_key=url,
                title=title,
                content=body,
                summary=facts[0],
                content_hash=h,
                published_at=pub_dt,
                collected_at=col_dt,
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
                prices_or_metrics_json=(
                    ["Terminal-Bench evaluation cost $4.40"]
                    if cat == "product_launch"
                    else []
                ),
                business_significance=sig,
                potential_competitive_impact="May shift developer ecosystem momentum.",
                evidence_strength_rationale="Official company announcement.",
                source_url=url,
                canonical_url=url,
                published_at=pub_dt,
                collected_at=col_dt,
                extraction_model="qwen/qwen3.8-27b",
                extracted_at=col_dt,
                hindsight_bank_id="competitoriq-intel",
                hindsight_document_id=doc_id,
                hindsight_status="retained",
                hindsight_items_count=1,
                hindsight_retained_at=col_dt,
                created_at=col_dt,
                updated_at=col_dt,
            )
            db.add(ev)
            db.flush()
            created_ids.append(ev.id)
            created_doc_ids.append(doc_id)

        db.commit()
        return comp_openai.id, comp_anthropic.id, created_ids, created_doc_ids


# ---------------------------------------------------------------------------
# 1. AI Insights Tests (Recall + Reflect + Groq + Traceability + Filtering)
# ---------------------------------------------------------------------------


def test_insights_empty_analyze_filter_and_error_resilience(isolated_stage5e_env):
    app, client, SessionFactory = isolated_stage5e_env

    # Before any analysis or events exist -> honest empty state, zero LLM calls
    empty_get = client.get("/api/insights").json()
    assert empty_get["has_analysis"] is False
    assert empty_get["insights"] == []
    assert empty_get["available_events_in_db"] == 0

    empty_analyze = client.post("/api/insights/analyze", json={}).json()
    assert empty_analyze["status"] == "insufficient_data"
    assert empty_analyze["insights"] == []

    openai_id, anthropic_id, event_ids, doc_ids = _seed_sample_events(SessionFactory)

    # Mock Hindsight Recall + Reflect returning traceable memories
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
                    id="mem-1",
                    document_id=doc_ids[0],
                    text="OpenAI released GPT-6.3 Astra for coding and audio intelligence.",
                    metadata={
                        "competitor": "OpenAI",
                        "source_url": "https://openai.com/index/gpt-6-3-astra",
                    },
                    occurred_start="2026-12-16T09:00:00+00:00",
                ),
                RecalledMemoryItem(
                    id="mem-2",
                    document_id=doc_ids[1],
                    text="Anthropic partnered with Arm on physical agent hardware standards.",
                    metadata={
                        "competitor": "Anthropic",
                        "source_url": "https://www.anthropic.com/news/arm-hardware-standard",
                    },
                    occurred_start="2026-12-10T14:00:00+00:00",
                ),
            ],
        )
    )
    mock_hs.reflect_competitor_strategy = AsyncMock(
        return_value=MemoryReflectOutcome(
            success=True,
            bank_id="competitoriq-intel",
            query="q",
            text="Both OpenAI and Anthropic are expanding agentic workflows across software and robotics.",
            based_on_count=12,
            based_on_memories=["OpenAI GPT-6.3 Astra", "Anthropic Arm MHS"],
            based_on_items=[
                RecalledMemoryItem(
                    id="mem-ref-1",
                    document_id=doc_ids[1],
                    text="Anthropic + Arm physical AI hardware alignment.",
                    metadata={"competitor": "Anthropic"},
                    occurred_start="2026-12-10T14:00:00+00:00",
                )
            ],
        )
    )

    # Return Groq synthesis containing one bogus hallucinated event_id (99999) + real IDs
    mock_groq = MagicMock(spec=GroqService)
    mock_groq.generate_structured_json = AsyncMock(
        return_value=(
            _GroqInsightsPayload(
                executive_summary="AI labs are prioritizing agentic coding models and hardware ecosystem standards.",
                insights=[
                    _GroqInsightItem(
                        title="Flagship Coding & Multimodal Expansion",
                        category="product_development_trends",
                        short_explanation="OpenAI shipped GPT-6.3 Astra targeting software engineering workflows.",
                        related_competitors=["OpenAI"],
                        supporting_event_ids=[event_ids[0], 99999],  # 99999 must be stripped!
                        confidence="high",
                        facts=["GPT-6.3 Astra launched with enhanced coding and audio support."],
                        ai_interpretation="Signals intensifying competition on developer agent workflows.",
                        why_it_matters="Core developer tooling workflows are consolidating around agentic models.",
                        potential_business_implication="Teams evaluating coding copilots face faster benchmark churn.",
                        suggested_action="Benchmark GPT-6.3 Astra against existing engineering workflows.",
                    ),
                    _GroqInsightItem(
                        title="Hardware Ecosystem Co-Design Risk",
                        category="competitive_risks",
                        short_explanation="Anthropic and Arm aligned around a physical agent hardware standard.",
                        related_competitors=["Anthropic"],
                        supporting_event_ids=[event_ids[1]],
                        confidence="medium",
                        facts=["Anthropic partnered with Arm on Model Hardware Standard."],
                        ai_interpretation="Proprietary or semi-open hardware standards could shift robotics lock-in.",
                        why_it_matters="Physical agent integrations benefit from hardware-level optimization.",
                        potential_business_implication="Competing platforms without hardware partnerships risk higher latency.",
                        suggested_action="Audit compatibility with emerging edge hardware abstractions.",
                    ),
                ],
            ),
            "qwen/qwen3.8-27b",
        )
    )

    app.dependency_overrides[get_insights_service] = lambda: InsightsService(
        groq_service=mock_groq,
        hindsight_service=mock_hs,
    )

    res = client.post("/api/insights/analyze", json={})
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "completed"
    assert body["total"] == 2
    assert body["hindsight"]["recall_success"] is True
    assert body["hindsight"]["reflect_success"] is True
    assert body["hindsight"]["reflect_based_on_count"] == 12
    assert body["hindsight"]["recalled_memories_count"] == 2

    # Traceability check: hallucinated event_id=99999 stripped; real source URL + doc_id + memory attached
    ins0 = body["insights"][0]
    assert [ev["event_id"] for ev in ins0["supporting_events"]] == [event_ids[0]]
    assert ins0["supporting_events"][0]["source_url"] == "https://openai.com/index/gpt-6-3-astra"
    assert ins0["supporting_events"][0]["hindsight_document_id"] == doc_ids[0]
    assert len(ins0["historical_memories"]) >= 1

    # Filtering persisted insights via GET /api/insights must NOT re-call Groq or Hindsight!
    mock_groq.generate_structured_json.reset_mock()
    mock_hs.recall_competitor_intelligence.reset_mock()
    mock_hs.reflect_competitor_strategy.reset_mock()

    by_comp = client.get(f"/api/insights?competitor_id={anthropic_id}").json()
    assert by_comp["total"] == 1
    assert by_comp["insights"][0]["category"] == "competitive_risks"

    by_cat = client.get("/api/insights?category=product_development_trends&confidence=high").json()
    assert by_cat["total"] == 1
    assert by_cat["insights"][0]["related_competitors"] == ["OpenAI"]

    by_search = client.get("/api/insights?search=robotics").json()
    assert by_search["total"] == 1

    mock_groq.generate_structured_json.assert_not_called()
    mock_hs.recall_competitor_intelligence.assert_not_called()
    mock_hs.reflect_competitor_strategy.assert_not_called()

    # Invalid dates / filter values return 422
    assert client.get("/api/insights?start_date=2026-12-20T00:00:00Z&end_date=2026-12-10T00:00:00Z").status_code == 422
    assert client.get("/api/insights?confidence=certain").status_code == 422
    assert client.post("/api/insights/analyze", json={"competitor_id": 9999}).status_code == 404

    # Hindsight failure still produces honest partial_degraded result (never fakes Hindsight stats)
    mock_hs.recall_competitor_intelligence = AsyncMock(
        return_value=MemoryRecallOutcome(success=False, bank_id="competitoriq-intel", query="q", error="Recall 503")
    )
    mock_hs.reflect_competitor_strategy = AsyncMock(
        return_value=MemoryReflectOutcome(success=False, bank_id="competitoriq-intel", query="q", error="Reflect 503")
    )
    degraded = client.post("/api/insights/analyze", json={}).json()
    assert degraded["status"] == "partial_degraded"
    assert degraded["hindsight"]["recall_success"] is False
    assert degraded["hindsight"]["reflect_success"] is False
    assert len(degraded["warnings"]) == 2

    # Groq failure returns clean 503 without inventing insights
    mock_groq.generate_structured_json = AsyncMock(
        side_effect=GroqExtractionError("Simulated Groq 429 exhaustion")
    )
    err_resp = client.post("/api/insights/analyze", json={})
    assert err_resp.status_code == 503


# ---------------------------------------------------------------------------
# 2. Competitor Comparison Tests (Min 2, 8 Dimensions, Insufficient Evidence)
# ---------------------------------------------------------------------------


def test_comparison_validation_insufficient_evidence_and_grounded_matrix(isolated_stage5e_env):
    app, client, SessionFactory = isolated_stage5e_env
    openai_id, anthropic_id, event_ids, doc_ids = _seed_sample_events(SessionFactory)

    # Validation: reject < 2 competitors or duplicate IDs
    assert client.post("/api/comparison", json={"competitor_ids": [openai_id]}).status_code == 422
    assert client.post("/api/comparison", json={"competitor_ids": [openai_id, openai_id]}).status_code == 422
    assert client.post("/api/comparison", json={"competitor_ids": [openai_id, 9999]}).status_code == 404

    mock_hs = MagicMock(spec=HindsightService)
    mock_hs.default_bank_id = "competitoriq-intel"
    mock_hs.recall_competitor_intelligence = AsyncMock(
        return_value=MemoryRecallOutcome(
            success=True,
            bank_id="competitoriq-intel",
            query="q",
            count=1,
            results=[RecalledMemoryItem(id="m1", document_id=doc_ids[0], text="OpenAI Astra", metadata={"competitor": "OpenAI"})],
        )
    )
    mock_hs.reflect_competitor_strategy = AsyncMock(
        return_value=MemoryReflectOutcome(
            success=True,
            bank_id="competitoriq-intel",
            query="q",
            text="OpenAI focused on model launches while Anthropic pushed partnerships & developer telemetry.",
            based_on_count=6,
        )
    )

    mock_groq = MagicMock(spec=GroqService)
    mock_groq.generate_structured_json = AsyncMock(
        return_value=(
            _GroqComparisonPayload(
                overview_facts=["OpenAI logged a flagship product launch while Anthropic announced a partnership and feature update."],
                overview_interpretation="Different immediate release emphasis across ecosystem layers.",
                dimensions=[
                    _GroqDimSynthesis(
                        dimension_key=key,
                        factual_summary=f"Summary for {label}.",
                        ai_interpretation=f"Interpretation for {label}.",
                    )
                    for key, label in COMPARISON_DIMENSIONS
                    if key != "historical_activity"
                ],
                historical_developments=[
                    _GroqObsItem(
                        statement="Anthropic expanded platform observability before announcing hardware alignment.",
                        supporting_event_ids=[event_ids[2], event_ids[1]],
                    )
                ],
                key_similarities=[
                    _GroqObsItem(
                        statement="Both organizations emphasize enterprise developer and agent reliability.",
                        supporting_event_ids=[event_ids[0], event_ids[2]],
                    )
                ],
                important_differences=[
                    _GroqObsItem(
                        statement="OpenAI highlighted a flagship model release whereas Anthropic announced hardware co-design.",
                        supporting_event_ids=[event_ids[0], event_ids[1]],
                    )
                ],
                strategic_implications=[
                    _GroqObsItem(
                        statement="Buyers can pair model capability gains with enterprise hardware/telemetry controls.",
                        supporting_event_ids=[event_ids[0]],
                    )
                ],
            ),
            "qwen/qwen3.8-27b",
        )
    )

    app.dependency_overrides[get_comparison_service] = lambda: ComparisonService(
        groq_service=mock_groq,
        hindsight_service=mock_hs,
    )

    # Empty date window -> returns insufficient_data WITHOUT calling Groq
    empty_window = client.post(
        "/api/comparison",
        json={
            "competitor_ids": [openai_id, anthropic_id],
            "start_date": "2020-01-01T00:00:00Z",
            "end_date": "2020-02-01T00:00:00Z",
        },
    ).json()
    assert empty_window["status"] == "insufficient_data"
    assert empty_window["overview_interpretation"] == INSUFFICIENT_EVIDENCE_MSG
    mock_groq.generate_structured_json.assert_not_called()

    # Valid comparison -> checks real counts, source URLs, and forced Insufficient Evidence on missing dimensions
    cmp_resp = client.post(
        "/api/comparison",
        json={"competitor_ids": [openai_id, anthropic_id]},
    )
    assert cmp_resp.status_code == 200
    data = cmp_resp.json()
    assert data["status"] == "completed"
    assert len(data["competitors"]) == 2
    assert len(data["dimensions"]) == 8

    dims_by_key = {d["dimension_key"]: d for d in data["dimensions"]}
    # Pricing Changes has 0 DB events -> MUST deterministically show Insufficient evidence available!
    pricing_dim = dims_by_key["pricing_changes"]
    assert pricing_dim["has_sufficient_evidence"] is False
    assert pricing_dim["factual_summary"] == INSUFFICIENT_EVIDENCE_MSG
    assert all(
        cell["status"] == "insufficient_evidence"
        and cell["insufficient_message"] == INSUFFICIENT_EVIDENCE_MSG
        for cell in pricing_dim["per_competitor"]
    )

    # Product Launches -> OpenAI has 1 event, Anthropic has 0 (Insufficient)
    prod_dim = dims_by_key["product_launches"]
    assert prod_dim["has_sufficient_evidence"] is True
    by_comp_cell = {c["competitor_name"]: c for c in prod_dim["per_competitor"]}
    assert by_comp_cell["OpenAI"]["status"] == "evidence_backed"
    assert by_comp_cell["OpenAI"]["event_count"] == 1
    assert by_comp_cell["OpenAI"]["supporting_events"][0]["source_url"] == "https://openai.com/index/gpt-6-3-astra"
    assert by_comp_cell["Anthropic"]["status"] == "insufficient_evidence"
    assert by_comp_cell["Anthropic"]["insufficient_message"] == INSUFFICIENT_EVIDENCE_MSG

    # Omitted evidence-backed dimension from Groq output -> safely uses deterministic fallback without crashing
    hist_dim = dims_by_key["historical_activity"]
    assert hist_dim["has_sufficient_evidence"] is True
    assert "OpenAI" in hist_dim["factual_summary"] and "Anthropic" in hist_dim["factual_summary"]

    # Real activity timeline populated across the 3 distinct event dates
    assert len(data["activity_timeline"]) == 3


# ---------------------------------------------------------------------------
# 3. Historical Timeline & Hindsight Connections Tests
# ---------------------------------------------------------------------------


def test_timeline_sorting_date_provenance_filtering_and_connections(isolated_stage5e_env):
    app, client, SessionFactory = isolated_stage5e_env
    openai_id, anthropic_id, event_ids, doc_ids = _seed_sample_events(SessionFactory)

    mock_hs = MagicMock(spec=HindsightService)
    mock_hs.default_bank_id = "competitoriq-intel"
    mock_hs.recall_competitor_intelligence = AsyncMock(
        return_value=MemoryRecallOutcome(
            success=True,
            bank_id="competitoriq-intel",
            query="q",
            count=2,
            results=[
                # Self memory for event_ids[0]
                RecalledMemoryItem(
                    id="mem-self",
                    document_id=doc_ids[0],
                    text="OpenAI introduced GPT-6.3 Astra.",
                    metadata={
                        "competitor": "OpenAI",
                        "source_url": "https://openai.com/index/gpt-6-3-astra",
                    },
                    occurred_start="2026-12-16T09:00:00+00:00",
                ),
                # Related earlier historical memory from doc_ids[1]
                RecalledMemoryItem(
                    id="mem-rel",
                    document_id=doc_ids[1],
                    text="Anthropic announced Model Hardware Standard with Arm.",
                    metadata={
                        "competitor": "Anthropic",
                        "source_url": "https://www.anthropic.com/news/arm-hardware-standard",
                    },
                    occurred_start="2026-12-10T14:00:00+00:00",
                ),
            ],
        )
    )
    app.dependency_overrides[get_timeline_hindsight_service] = lambda: mock_hs

    # Default sort_order=desc -> newest first, distinguishes published_at vs collected_at
    desc_resp = client.get("/api/timeline?include_memory_context=true").json()
    assert desc_resp["total"] == 3
    assert desc_resp["sort_order"] == "desc"
    assert [it["title"] for it in desc_resp["items"]] == [
        "Introducing GPT-6.3 Astra",
        "Anthropic & Arm Model Hardware Standard",
        "Claude Platform Telemetry Feature Update",
    ]
    assert desc_resp["items"][0]["date_source"] == "published_at"
    assert desc_resp["items"][2]["published_at"] is None
    assert desc_resp["items"][2]["date_source"] == "collected_at"
    assert desc_resp["hindsight"]["recall_success"] is True
    assert len(desc_resp["items"][0]["matched_memories"]) == 1

    # Ascending chronological sort + filters + pagination
    asc_resp = client.get(
        f"/api/timeline?competitor_id={anthropic_id}&sort_order=asc&limit=1&offset=0"
    ).json()
    assert asc_resp["total"] == 2
    assert asc_resp["has_more"] is True
    assert asc_resp["items"][0]["title"] == "Claude Platform Telemetry Feature Update"

    # Invalid date range returns 422
    assert client.get("/api/timeline?start_date=2026-12-20T00:00:00Z&end_date=2026-12-01T00:00:00Z").status_code == 422

    # Per-event Hindsight connections separate self vs related memories & hydrate related DB event
    conn_resp = client.get(f"/api/timeline/events/{event_ids[0]}/connections")
    assert conn_resp.status_code == 200
    conn = conn_resp.json()
    assert conn["recall_success"] is True
    assert len(conn["self_memories"]) == 1
    assert len(conn["related_historical_memories"]) == 1
    assert conn["related_historical_memories"][0]["document_id"] == doc_ids[1]
    assert [ev["event_id"] for ev in conn["related_db_events"]] == [event_ids[1]]

    # Unknown event_id -> 404
    assert client.get("/api/timeline/events/9999/connections").status_code == 404
