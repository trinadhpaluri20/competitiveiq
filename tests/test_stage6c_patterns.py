"""Offline Stage 6C tests: deterministic historical patterns, APIs, scope fixes, and evidence integrity."""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from ai_engine.groq_client import GroqService
from ai_engine.hindsight_service import HindsightService
from ai_engine.schemas import MemoryRecallOutcome, MemoryReflectOutcome, RecalledMemoryItem
from backend.database import Base, get_db
from backend.main import create_app
from backend.models import CollectedContent, Competitor, CompetitorEvent, Source
from backend.routers.comparison import get_comparison_service
from backend.routers.insights import get_insights_service
from backend.routers.reports import get_reports_service
from backend.routers.timeline import get_timeline_hindsight_service
from backend.schemas.stage5e import COMPARISON_DIMENSIONS
from backend.services.comparison_service import (
    ComparisonService,
    _GroqComparisonPayload,
    _GroqDimSynthesis,
    _GroqObsItem,
)
from backend.services.insights_service import (
    INSIGHTS_REPORT_TYPE,
    InsightsService,
    _GroqInsightItem,
    _GroqInsightsPayload,
)
from backend.services.pattern_detection_service import (
    PatternDetectionService,
    load_all_competitors,
    load_content_lengths,
)
from backend.services.reports_service import ReportsService, _GroqReportPayload
from backend.services.stage5e_helpers import build_hindsight_temporal_window, query_scoped_events


@pytest.fixture()
def stage6c_env():
    """Create isolated in-memory SQLite FastAPI app with zero external API calls."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(bind=engine)

    app = create_app(init_database=False, seed_defaults=False, enable_scheduler=False)

    def _override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db

    # Default offline mock Hindsight so tests never make live network calls
    offline_hs = MagicMock(spec=HindsightService)
    offline_hs._api_key = "hsk_fake_test_6c"
    offline_hs.default_bank_id = "competitoriq-intel"
    offline_hs.recall_competitor_intelligence = AsyncMock(
        return_value=MemoryRecallOutcome(
            success=True,
            bank_id="competitoriq-intel",
            query="",
            count=0,
            results=[],
        )
    )
    offline_hs.reflect_competitor_strategy = AsyncMock(
        return_value=MemoryReflectOutcome(
            success=True,
            bank_id="competitoriq-intel",
            query="",
            text="",
            based_on_count=0,
            based_on_items=[],
        )
    )
    app.dependency_overrides[get_timeline_hindsight_service] = lambda: offline_hs

    try:
        with TestClient(app) as client:
            yield app, client, TestingSession, offline_hs
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def _seed_competitors(db) -> dict[str, Competitor]:
    now = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)
    comps = {
        "openai": Competitor(
            name="OpenAI",
            slug="openai",
            website_url="https://openai.com",
            industry="AI",
            is_active=True,
            created_at=now,
            updated_at=now,
        ),
        "google": Competitor(
            name="Google / Google DeepMind",
            slug="google-deepmind",
            website_url="https://deepmind.google",
            industry="AI",
            is_active=True,
            created_at=now,
            updated_at=now,
        ),
        "anthropic": Competitor(
            name="Anthropic",
            slug="anthropic",
            website_url="https://www.anthropic.com",
            industry="AI",
            is_active=True,
            created_at=now,
            updated_at=now,
        ),
    }
    for c in comps.values():
        db.add(c)
    db.flush()
    for key, comp in comps.items():
        db.add(
            Source(
                competitor_id=comp.id,
                source_name=f"{comp.name} Feed",
                source_type="rss",
                url=f"https://example.com/{key}/rss.xml",
                canonical_url=f"https://example.com/{key}/rss.xml",
                max_items=5,
                is_active=True,
                created_at=now,
                updated_at=now,
            )
        )
    db.commit()
    return comps


def _add_event(
    db,
    *,
    competitor_id: int,
    idx: int,
    title: str,
    summary: str,
    category: str,
    published_at: datetime,
    source_url: str,
    canonical_url: str | None = None,
    content_body: str | None = None,
    confidence: str = "high",
    importance: str = "high",
    key_features: list[str] | None = None,
    verified_facts: list[str] | None = None,
    hindsight_status: str = "retained",
) -> CompetitorEvent:
    body = content_body if content_body is not None else (summary + " " + ("Verified announcement detail. " * 10))
    chash = hashlib.sha256(f"stage6c-fixture-{idx}-{title}".encode("utf-8")).hexdigest()
    cc = CollectedContent(
        competitor_id=competitor_id,
        source_type="rss",
        source_url=source_url,
        canonical_url=canonical_url or source_url.split("#")[0].rstrip("/"),
        url_dedup_key=source_url,
        title=title,
        content=body,
        summary=summary,
        content_hash=chash,
        published_at=published_at,
        collected_at=published_at + timedelta(hours=2),
        processing_status="processed",
    )
    db.add(cc)
    db.flush()
    ev = CompetitorEvent(
        competitor_id=competitor_id,
        content_id=cc.id,
        title=title,
        summary=summary,
        description=summary,
        category=category,
        importance=importance,
        confidence=confidence,
        is_relevant=True,
        key_features_json=key_features or [],
        verified_facts_json=verified_facts or [summary],
        evidence_quotes_json=[summary[:100]],
        prices_or_metrics_json=[],
        business_significance="Analytical interpretation grounded in announcement.",
        potential_competitive_impact="Potential competitive hypothesis.",
        evidence_strength_rationale="Test fixture rationale.",
        source_url=source_url,
        canonical_url=canonical_url or source_url.split("#")[0].rstrip("/"),
        published_at=published_at,
        collected_at=published_at + timedelta(hours=2),
        extraction_model="qwen/qwen3.8-27b",
        extracted_at=published_at + timedelta(hours=3),
        hindsight_bank_id="competitoriq-intel",
        hindsight_document_id=f"ciq-{chash[:32]}",
        hindsight_status=hindsight_status,
        hindsight_items_count=1 if hindsight_status == "retained" else 0,
        is_new=True,
        created_at=published_at + timedelta(hours=3),
        updated_at=published_at + timedelta(hours=3),
    )
    db.add(ev)
    db.commit()
    db.refresh(ev)
    return ev


def test_duplicate_detection_catches_gemini_titanium_and_preserves_anthropic_fragments(stage6c_env):
    _app, client, SessionLocal, _hs = stage6c_env
    db = SessionLocal()
    try:
        comps = _seed_competitors(db)
        # Cross-source probable duplicate pair (exact real-world audit pattern)
        titan_rich = _add_event(
            db,
            competitor_id=comps["google"].id,
            idx=1,
            title="Advancing frontier cyber defense with Gemini Titanium",
            summary="Google announced Gemini Titanium, a frontier cybersecurity model designed for cyber defense.",
            category="product_launch",
            published_at=datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc),
            source_url="https://blog.google/innovation-and-ai/models-and-research/gemini-models/gemini-titanium-frontier-cyber-defense/",
            content_body="Google announced Gemini Titanium, a frontier cybersecurity model designed specifically for cyber defense operations.",
            confidence="high",
            importance="high",
        )
        titan_thin = _add_event(
            db,
            competitor_id=comps["google"].id,
            idx=2,
            title="Advancing frontier cyber defense with Gemini Titanium",
            summary="Google DeepMind announced Gemini Titanium for cyber defense.",
            category="product_launch",
            published_at=datetime(2026, 12, 16, 11, 0, tzinfo=timezone.utc),
            source_url="https://deepmind.google/blog/advancing-frontier-cyber-defense-with-gemini-titanium/",
            content_body="Advancing frontier cyber defense with Gemini Titanium",
            confidence="low",
            importance="low",
        )

        # 3 distinct Anthropic Dec 16 release notes sharing title + canonical URL with DISTINCT fragments
        rn_base = "https://platform.claude.com/docs/en/release-notes/overview"
        rn_1 = _add_event(
            db,
            competitor_id=comps["anthropic"].id,
            idx=3,
            title="Claude Platform release notes — December 16, 2026",
            summary="OpenTelemetry export on the Claude Platform is now out of beta and drops the beta header.",
            category="feature_update",
            published_at=datetime(2026, 12, 16, 14, 0, tzinfo=timezone.utc),
            source_url=f"{rn_base}#opentelemetry-out-of-beta",
            canonical_url=rn_base,
            confidence="high",
            importance="medium",
        )
        rn_2 = _add_event(
            db,
            competitor_id=comps["anthropic"].id,
            idx=4,
            title="Claude Platform release notes — December 16, 2026",
            summary="Compliance API Activity Feed now records only scheme, host, and port for telemetry destinations.",
            category="feature_update",
            published_at=datetime(2026, 12, 16, 14, 0, tzinfo=timezone.utc),
            source_url=f"{rn_base}#activity-feed-telemetry-destination-urls",
            canonical_url=rn_base,
            confidence="high",
            importance="medium",
        )
        rn_3 = _add_event(
            db,
            competitor_id=comps["anthropic"].id,
            idx=5,
            title="Claude Platform release notes — December 16, 2026",
            summary="Beta support launched for sign in with Claude authentication on third-party connectors.",
            category="feature_update",
            published_at=datetime(2026, 12, 16, 14, 0, tzinfo=timezone.utc),
            source_url=f"{rn_base}#sign-in-with-claude",
            canonical_url=rn_base,
            confidence="high",
            importance="medium",
        )

        # Verify default endpoint excludes probable duplicate from counts without deleting rows
        resp_dedup = client.get("/api/timeline/patterns?include_duplicates=false")
        assert resp_dedup.status_code == 200
        body = resp_dedup.json()
        assert body["evidence_metadata"]["total_events_evaluated"] == 5
        assert body["evidence_metadata"]["deduplicated_events_count"] == 4
        assert body["evidence_metadata"]["probable_duplicate_events_count"] == 1
        assert len(body["probable_duplicate_groups"]) == 1
        grp = body["probable_duplicate_groups"][0]
        assert grp["canonical_event_id"] == titan_rich.id
        assert grp["duplicate_event_ids"] == [titan_thin.id]

        # Anthropic's 3 distinct fragment entries must remain ungrouped and all count as 3 feature updates
        anthropic_feat = [
            s
            for s in body["repeated_strategies"]
            if s["competitor_id"] == comps["anthropic"].id and s["category"] == "feature_update"
        ]
        assert len(anthropic_feat) == 1
        assert anthropic_feat[0]["event_count"] == 3
        assert set(anthropic_feat[0]["supporting_event_ids"]) == {rn_1.id, rn_2.id, rn_3.id}

        # Google Titanium must NOT appear as a repeated product_launch when duplicates are excluded
        google_prod = [
            s
            for s in body["repeated_strategies"]
            if s["competitor_id"] == comps["google"].id and s["category"] == "product_launch"
        ]
        assert google_prod == []

        # With include_duplicates=true, all 5 events are counted and Google Titanium shows count=2
        resp_inc = client.get("/api/timeline/patterns?include_duplicates=true").json()
        assert resp_inc["evidence_metadata"]["deduplicated_events_count"] == 5
        google_prod_inc = [
            s
            for s in resp_inc["repeated_strategies"]
            if s["competitor_id"] == comps["google"].id and s["category"] == "product_launch"
        ]
        assert len(google_prod_inc) == 1
        assert google_prod_inc[0]["event_count"] == 2

        # All 5 original DB rows remain untouched
        assert len(db.scalars(select(CompetitorEvent)).all()) == 5

        # Timeline list annotates duplicate flag accurately
        tl = client.get("/api/timeline?limit=20").json()
        by_id = {item["id"]: item for item in tl["items"]}
        assert by_id[titan_thin.id]["is_probable_duplicate"] is True
        assert by_id[titan_thin.id]["duplicate_of_event_id"] == titan_rich.id
        assert by_id[titan_rich.id]["is_probable_duplicate"] is False
        assert by_id[rn_1.id]["is_probable_duplicate"] is False
        assert by_id[rn_2.id]["is_probable_duplicate"] is False
        assert by_id[rn_3.id]["is_probable_duplicate"] is False
    finally:
        db.close()


def test_joint_mentions_cross_competitor_trends_and_no_generic_links(stage6c_env):
    _app, client, SessionLocal, _hs = stage6c_env
    db = SessionLocal()
    try:
        comps = _seed_competitors(db)
        joint_ev = _add_event(
            db,
            competitor_id=comps["anthropic"].id,
            idx=10,
            title="Joint statement from Anthropic and OpenAI on recent advances in cryptography",
            summary="Anthropic and OpenAI published a joint statement covering cryptography and cyber defense readiness.",
            category="partnership",
            published_at=datetime(2026, 12, 5, 10, 0, tzinfo=timezone.utc),
            source_url="https://www.anthropic.com/news/joint-cryptography",
        )
        openai_sec = _add_event(
            db,
            competitor_id=comps["openai"].id,
            idx=11,
            title="How Brex is testing Daybreak to speed up security reviews",
            summary="Enterprise teams adopt Daybreak for automated security reviews and threat mitigation.",
            category="product_launch",
            published_at=datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc),
            source_url="https://openai.com/index/brex-daybreak",
        )
        google_sec = _add_event(
            db,
            competitor_id=comps["google"].id,
            idx=12,
            title="Advancing frontier cyber defense with Gemini Titanium",
            summary="Google launched Gemini Titanium for automated cyber defense and vulnerability discovery.",
            category="product_launch",
            published_at=datetime(2026, 12, 17, 10, 0, tzinfo=timezone.utc),
            source_url="https://blog.google/gemini-titanium",
        )
        # Unrelated thin announcement sharing only generic words ('new', 'model', 'update')
        generic_ev = _add_event(
            db,
            competitor_id=comps["google"].id,
            idx=13,
            title="New model update announced today",
            summary="A new model update was announced with general improvements.",
            category="other",
            published_at=datetime(2026, 12, 15, 10, 0, tzinfo=timezone.utc),
            source_url="https://blog.google/generic-update",
            content_body="New model update announced today.",
            confidence="low",
            importance="low",
        )
        # Single-competitor theme (must NOT be reported as cross-competitor trend)
        _add_event(
            db,
            competitor_id=comps["google"].id,
            idx=14,
            title="Lyria 4: Evolving music generation into co-production",
            summary="Creative tools for musicians and filmmakers using music generation.",
            category="product_launch",
            published_at=datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc),
            source_url="https://deepmind.google/lyria-4",
            content_body="Lyria 4: Evolving music generation into co-production",
            confidence="low",
            importance="low",
        )

        # Verify joint mention detected without altering primary competitor_id
        assert joint_ev.competitor_id == comps["anthropic"].id
        tl_items = {it["id"]: it for it in client.get("/api/timeline?limit=20").json()["items"]}
        assert tl_items[joint_ev.id]["mentioned_competitors"] == ["OpenAI"]

        # Emerging cross-competitor trends: Cybersecurity across all 3 competitors; Creative & Media AI NOT included
        pat = client.get("/api/timeline/patterns").json()
        trends_by_topic = {t["topic"]: t for t in pat["emerging_trends"]}
        assert "Cybersecurity" in trends_by_topic
        assert trends_by_topic["Cybersecurity"]["distinct_competitors_count"] == 3
        assert trends_by_topic["Cybersecurity"]["strength"] in ("moderate", "early_signal", "strong")
        assert "Creative & Media AI" not in trends_by_topic

        # Generic unrelated event must not link to joint_ev or openai_sec
        conn_generic = client.get(f"/api/timeline/events/{generic_ev.id}/connections").json()
        linked_ids_generic = {lk["event_id"] for lk in conn_generic["deterministic_links"]}
        assert joint_ev.id not in linked_ids_generic
        assert openai_sec.id not in linked_ids_generic

        # Joint event connects to openai_sec via shared_entity (cross_competitor)
        conn_joint = client.get(f"/api/timeline/events/{joint_ev.id}/connections").json()
        by_target = {lk["event_id"]: lk for lk in conn_joint["deterministic_links"]}
        assert openai_sec.id in by_target
        assert by_target[openai_sec.id]["relationship_type"] == "shared_entity"
        assert by_target[openai_sec.id]["scope"] == "cross_competitor"
        assert by_target[openai_sec.id]["direction"] == "subsequent"
        assert google_sec.id in by_target
        assert by_target[google_sec.id]["relationship_type"] == "cross_competitor_parallel"
    finally:
        db.close()


def test_behavioural_changes_thresholds_and_thin_trend_guard(stage6c_env):
    _app, client, SessionLocal, _hs = stage6c_env
    db = SessionLocal()
    try:
        comps = _seed_competitors(db)
        base = datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc)

        # OpenAI: sparse (baseline=1, current=2) -> MUST emit insufficient_data
        _add_event(db, competitor_id=comps["openai"].id, idx=20, title="Alpha", summary="Scientific research on protein folding.", category="research_development", published_at=base, source_url="https://openai.com/a")
        _add_event(db, competitor_id=comps["openai"].id, idx=21, title="Beta", summary="Enterprise deployment study.", category="business_strategy", published_at=base + timedelta(days=18), source_url="https://openai.com/b")
        _add_event(db, competitor_id=comps["openai"].id, idx=22, title="Gamma", summary="Agentic coding workflow release.", category="product_launch", published_at=base + timedelta(days=20), source_url="https://openai.com/c")

        # Anthropic: adequate shift (baseline=3 distinct research, current=6 distinct product launches) -> MUST emit detected
        baseline_topics = [
            ("Catalyst Folding Study", "Protein folding structure reconstruction for enzymatic catalysts."),
            ("Quantum Optics Simulation", "Photonic lattice simulation methods for optical computing."),
            ("Telescope Exoplanet Survey", "Spectral identification of exoplanet candidates in public archives."),
        ]
        for k, (b_title, b_sum) in enumerate(baseline_topics):
            _add_event(
                db,
                competitor_id=comps["anthropic"].id,
                idx=30 + k,
                title=b_title,
                summary=b_sum,
                category="research_development",
                published_at=base + timedelta(days=k * 2),
                source_url=f"https://anthropic.com/br-{k}",
            )
        current_launches = [
            ("Connector SDK Launch", "Released connector SDK for third-party enterprise CRM integrations."),
            ("Browser Runner Beta", "Launched sandboxed browser execution environment for QA workflows."),
            ("Billing Dashboard Upgrade", "Introduced granular seat-level usage telemetry for team admins."),
            ("Audit Stream Release", "Shipped real-time audit log webhook export for compliance officers."),
            ("Spreadsheet Macro Tool", "Published keyboard-driven desktop macro automation inside workspace."),
            ("Artifact Export Suite", "Added native slide-deck and spreadsheet export from code sessions."),
        ]
        for k, (c_title, c_sum) in enumerate(current_launches):
            _add_event(
                db,
                competitor_id=comps["anthropic"].id,
                idx=40 + k,
                title=c_title,
                summary=c_sum,
                category="product_launch",
                published_at=base + timedelta(days=16 + k),
                source_url=f"https://anthropic.com/pl-{k}",
            )

        # Google: steady balanced (baseline=3, current=3, same categories) -> no_significant_change
        google_base = [
            ("product_launch", "Gemini Canvas Preview", "Released interactive workspace canvas for collaborative document editing."),
            ("feature_update", "NotebookLM Audio Controls", "Added speed controls and bookmark jumping inside audio summaries."),
            ("research_development", "Grid Scheduling Benchmark", "Published regional load balancing benchmark across solar substations."),
        ]
        google_cur = [
            ("product_launch", "Gemini Sheets Copilot", "Launched spreadsheet formula generation inside workspace tables."),
            ("feature_update", "Search Grounding Citations", "Expanded inline source attribution controls for API consumers."),
            ("research_development", "Weather Ensemble Solver", "Released atmospheric forecasting evaluation on coastal wind datasets."),
        ]
        for k, (cat, g_title, g_sum) in enumerate(google_base):
            _add_event(
                db,
                competitor_id=comps["google"].id,
                idx=50 + k,
                title=g_title,
                summary=g_sum,
                category=cat,
                published_at=base + timedelta(days=k * 2),
                source_url=f"https://blog.google/base-{k}",
            )
        for k, (cat, g_title, g_sum) in enumerate(google_cur):
            _add_event(
                db,
                competitor_id=comps["google"].id,
                idx=60 + k,
                title=g_title,
                summary=g_sum,
                category=cat,
                published_at=base + timedelta(days=16 + k * 2),
                source_url=f"https://blog.google/cur-{k}",
            )

        # Two thin-only teasers sharing 'Conversational AI' across OpenAI/Anthropic -> insufficient_data strength
        _add_event(
            db,
            competitor_id=comps["openai"].id,
            idx=70,
            title="Gemini Live voice teaser",
            summary="Voice teaser.",
            category="other",
            published_at=base + timedelta(days=21),
            source_url="https://openai.com/voice-teaser",
            content_body="Voice teaser.",
            confidence="low",
            importance="low",
        )
        _add_event(
            db,
            competitor_id=comps["anthropic"].id,
            idx=71,
            title="Natural conversations voice preview",
            summary="Short preview.",
            category="other",
            published_at=base + timedelta(days=21),
            source_url="https://anthropic.com/voice-teaser",
            content_body="Short preview.",
            confidence="low",
            importance="low",
        )

        pat = client.get("/api/timeline/patterns?window_days=14").json()
        bc_by_name = {b["competitor_name"]: b for b in pat["behavioural_changes"]}
        assert bc_by_name["OpenAI"]["status"] == "insufficient_data"
        assert bc_by_name["Anthropic"]["status"] == "detected"
        assert bc_by_name["Anthropic"]["baseline_count"] == 3
        assert bc_by_name["Anthropic"]["current_count"] == 7
        assert bc_by_name["Anthropic"]["delta_count"] == 4
        assert bc_by_name["Google / Google DeepMind"]["status"] == "no_significant_change"

        trends_by_topic = {t["topic"]: t for t in pat["emerging_trends"]}
        assert trends_by_topic["Conversational AI"]["strength"] == "insufficient_data"
    finally:
        db.close()


def test_event_connections_scope_guard_past_only_history_and_hindsight_fallback(stage6c_env):
    _app, client, SessionLocal, mock_hs = stage6c_env
    db = SessionLocal()
    try:
        comps = _seed_competitors(db)
        past_ev = _add_event(
            db,
            competitor_id=comps["openai"].id,
            idx=80,
            title="Reconstructing molecular structures with AI",
            summary="OpenAI published scientific research on molecular structure reconstruction.",
            category="research_development",
            published_at=datetime(2026, 11, 6, 10, 0, tzinfo=timezone.utc),
            source_url="https://openai.com/index/molecular",
        )
        anchor_ev = _add_event(
            db,
            competitor_id=comps["openai"].id,
            idx=81,
            title="GPT-6 models demonstrate intrinsic protein-design capabilities",
            summary="OpenAI research showed protein-design scientific research capabilities.",
            category="research_development",
            published_at=datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc),
            source_url="https://openai.com/index/protein-design",
        )
        future_ev = _add_event(
            db,
            competitor_id=comps["openai"].id,
            idx=82,
            title="Future molecular breakthrough",
            summary="Later scientific research on protein structure after anchor date.",
            category="research_development",
            published_at=datetime(2026, 12, 17, 10, 0, tzinfo=timezone.utc),
            source_url="https://openai.com/index/future-mol",
        )

        # Simulate Hindsight returning valid past OpenAI + valid past Google + untracked org + future OpenAI
        mock_hs.recall_competitor_intelligence = AsyncMock(
            return_value=MemoryRecallOutcome(
                success=True,
                bank_id="competitoriq-intel",
                query="",
                count=4,
                results=[
                    RecalledMemoryItem(
                        id="mem-valid",
                        text="Earlier OpenAI molecular research.",
                        document_id=past_ev.hindsight_document_id,
                        metadata={"competitor": "OpenAI", "published_at": "2026-11-06T10:00:00+00:00"},
                        tags=["competitor:openai"],
                        occurred_start="2026-11-06T10:00:00+00:00",
                    ),
                    RecalledMemoryItem(
                        id="mem-cross-comp",
                        text="Google AlphaFold earlier parallel memory.",
                        metadata={"competitor": "Google / Google DeepMind", "published_at": "2026-12-01T10:00:00+00:00"},
                        tags=["competitor:google-google-deepmind"],
                        occurred_start="2026-12-01T10:00:00+00:00",
                    ),
                    RecalledMemoryItem(
                        id="mem-untracked-org",
                        text="Untracked vendor announcement must be dropped.",
                        metadata={"competitor": "Untracked Vendor Corp", "published_at": "2026-12-01T10:00:00+00:00"},
                        tags=["competitor:untracked-vendor-corp"],
                        occurred_start="2026-12-01T10:00:00+00:00",
                    ),
                    RecalledMemoryItem(
                        id="mem-future",
                        text="Future OpenAI memory must be dropped.",
                        document_id=future_ev.hindsight_document_id,
                        metadata={"competitor": "OpenAI", "published_at": "2026-12-17T10:00:00+00:00"},
                        tags=["competitor:openai"],
                        occurred_start="2026-12-17T10:00:00+00:00",
                    ),
                ],
            )
        )

        # Default scope=all preserves verified cross-competitor memories (labeled) while dropping untracked & future
        resp_all = client.get(f"/api/timeline/events/{anchor_ev.id}/connections")
        assert resp_all.status_code == 200
        body_all = resp_all.json()
        mem_scopes = {m["memory_id"]: m["scope"] for m in body_all["related_historical_memories"]}
        assert mem_scopes == {"mem-valid": "same_competitor", "mem-cross-comp": "cross_competitor"}

        # Strict scope=same_competitor enforces single-competitor Hindsight tag & drops cross-competitor memory
        resp = client.get(f"/api/timeline/events/{anchor_ev.id}/connections?scope=same_competitor")
        assert resp.status_code == 200
        body = resp.json()

        call_kwargs = mock_hs.recall_competitor_intelligence.call_args.kwargs
        assert call_kwargs["tags"] == ["competitor:openai"]
        assert call_kwargs["tags_match"] == "any_strict"
        assert [m["memory_id"] for m in body["related_historical_memories"]] == ["mem-valid"]

        # Historical comparison must strictly exclude future_ev
        hc = body["historical_comparison"]
        assert hc["previous_same_category_count"] == 1
        assert hc["is_first_in_category"] is False
        assert hc["continues_existing_pattern"] is True
        assert hc["days_since_previous"] == 34
        assert hc["last_related_event"]["event_id"] == past_ev.id
        assert future_ev.id not in hc["supporting_event_ids"]
        assert "Scientific Research" in hc["historical_matching_topics"]

        # Deterministic links clearly distinguish direction (never labels future as preceding!)
        links_by_id = {lk["event_id"]: lk for lk in body["deterministic_links"]}
        assert links_by_id[past_ev.id]["direction"] == "preceding"
        assert links_by_id[future_ev.id]["direction"] == "subsequent"

        # Verify deterministic fallback continues working even if Hindsight fails completely
        mock_hs.recall_competitor_intelligence = AsyncMock(
            return_value=MemoryRecallOutcome(
                success=False,
                bank_id="competitoriq-intel",
                query="",
                count=0,
                results=[],
                error="503 upstream failure",
            )
        )
        degraded = client.get(f"/api/timeline/events/{anchor_ev.id}/connections").json()
        assert degraded["recall_success"] is False
        assert len(degraded["deterministic_links"]) >= 1
        assert len(degraded["related_db_events"]) >= 1
    finally:
        db.close()


def test_evidence_integrity_fixes_and_pattern_digest_beyond_24_events(stage6c_env):
    app, client, SessionLocal, mock_hs = stage6c_env
    db = SessionLocal()
    try:
        comps = _seed_competitors(db)
        start = datetime(2026, 10, 1, 10, 0, tzinfo=timezone.utc)
        # Seed 27 events: 3 OLDEST distinct events share 'Cybersecurity' (>24 events ago), 24 newer are unrelated
        old_cyber_specs = [
            ("Daybreak Fuzzing Engine", "OpenAI deployed automated vulnerability discovery across C++ repositories."),
            ("Zero-Day Triage Pilot", "Hospital networks tested AI-assisted threat detection against zero-day exploits."),
            ("Cryptography Verification Benchmark", "Published formal cryptography review tooling for open-source TLS libraries."),
        ]
        oldest_ids = []
        for i, (o_title, o_sum) in enumerate(old_cyber_specs):
            ev = _add_event(
                db,
                competitor_id=comps["openai"].id,
                idx=100 + i,
                title=o_title,
                summary=o_sum,
                category="research_development",
                published_at=start + timedelta(days=i),
                source_url=f"https://openai.com/old-cyber-{i}",
            )
            oldest_ids.append(ev.id)
        newest_ids = []
        for i in range(24):
            ev = _add_event(
                db,
                competitor_id=comps["anthropic"].id if i % 2 == 0 else comps["google"].id,
                idx=200 + i,
                title=f"Recent Platform Release {i}",
                summary=f"General platform update number {i} on API connectors.",
                category="feature_update",
                published_at=start + timedelta(days=30 + i),
                source_url=f"https://example.com/recent-{i}",
            )
            newest_ids.append(ev.id)

        # 1. InsightsService prompt MUST include older OpenAI Cybersecurity pattern even beyond 24 newest events
        captured_prompts = []

        async def _fake_insights_groq(**kwargs):
            captured_prompts.append(kwargs["user_prompt"])
            return (
                _GroqInsightsPayload(
                    executive_summary="Summary grounded in stored events.",
                    insights=[
                        _GroqInsightItem(
                            title="Undated unverified claim",
                            category="emerging_patterns",
                            short_explanation="No supporting event cited.",
                            related_competitors=["OpenAI"],
                            supporting_event_ids=[],
                            confidence="low",
                            facts=["Unverified statement without citation."],
                            ai_interpretation="Interpretation.",
                            why_it_matters="Context.",
                            potential_business_implication="Implication.",
                            suggested_action="Verify first.",
                        )
                    ],
                ),
                "qwen/qwen3.8-27b",
            )

        mock_groq_ins = MagicMock(spec=GroqService)
        mock_groq_ins.generate_structured_json = AsyncMock(side_effect=_fake_insights_groq)
        app.dependency_overrides[get_insights_service] = lambda: InsightsService(
            groq_service=mock_groq_ins, hindsight_service=mock_hs
        )

        res_ins = client.post("/api/insights/analyze", json={})
        assert res_ins.status_code == 200
        assert captured_prompts
        assert "DETERMINISTIC HISTORICAL PATTERN SUMMARY" in captured_prompts[0]
        assert "Cybersecurity" in captured_prompts[0]
        for oid in oldest_ids:
            assert str(oid) in captured_prompts[0]

        # 2. InsightsService.get_insights() date filtering must exclude undated unverified insights
        filtered = client.get(
            "/api/insights?start_date=2026-11-01T00:00:00Z&end_date=2026-12-01T00:00:00Z"
        ).json()
        assert filtered["total"] == 0

        # 3. ComparisonService citation-gates overview_facts strictly
        mock_groq_cmp = MagicMock(spec=GroqService)
        mock_groq_cmp.generate_structured_json = AsyncMock(
            return_value=(
                _GroqComparisonPayload(
                    overview_facts=["Uncited overview claim must be gated."],
                    overview_fact_event_ids=[],
                    overview_interpretation="Strategic overview.",
                    dimensions=[
                        _GroqDimSynthesis(
                            dimension_key=key,
                            factual_summary="Summary.",
                            ai_interpretation="Interp.",
                        )
                        for key, _ in COMPARISON_DIMENSIONS
                    ],
                    historical_developments=[
                        _GroqObsItem(
                            statement="Grounded dev.",
                            supporting_event_ids=[newest_ids[0]],
                        )
                    ],
                    key_similarities=[],
                    important_differences=[],
                    strategic_implications=[],
                ),
                "qwen/qwen3.8-27b",
            )
        )
        app.dependency_overrides[get_comparison_service] = lambda: ComparisonService(
            groq_service=mock_groq_cmp, hindsight_service=mock_hs
        )
        cmp_body = client.post(
            "/api/comparison",
            json={"competitor_ids": [comps["openai"].id, comps["anthropic"].id]},
        ).json()
        assert cmp_body["overview_facts"] == []
        assert cmp_body["overview_facts_verified"] is False
        assert cmp_body["overview_unverified_claims"] == ["Uncited overview claim must be gated."]

        # 4. ReportsService keeps supporting_events empty when Groq omits citations, moving obs events separately
        mock_groq_rep = MagicMock(spec=GroqService)
        mock_groq_rep.generate_structured_json = AsyncMock(
            return_value=(
                _GroqReportPayload(
                    executive_summary="Overview without citations.",
                    historical_analysis="Historical note.",
                    key_developments_facts=["Claim without cited ID."],
                    competitor_notes=[],
                    evidence_backed_trends=[],
                    opportunities_and_risks=[],
                    suggested_actions=[],
                    evidence_limitations=None,
                    supporting_event_ids=[],
                ),
                "qwen/qwen3.8-27b",
            )
        )
        app.dependency_overrides[get_reports_service] = lambda: ReportsService(
            groq_service=mock_groq_rep, hindsight_service=mock_hs
        )
        rep_body = client.post(
            "/api/reports/generate",
            json={
                "report_type": "competitor_overview",
                "competitor_ids": [comps["openai"].id, comps["anthropic"].id],
            },
        ).json()
        assert rep_body["evidence_verified"] is False
        assert rep_body["key_developments_facts"] == []
        assert rep_body["unverified_claims"] == ["Claim without cited ID."]
        assert rep_body["supporting_events"] == []
        assert len(rep_body["observation_supporting_events"]) > 0

        # 5. Stage 6B contract preserved: build_hindsight_temporal_window(None, end) stays None
        assert build_hindsight_temporal_window(None, datetime(2026, 12, 19, tzinfo=timezone.utc)) is None

        # Verify pure helper works directly with zero DB mutation
        rows = query_scoped_events(db, limit=100)
        all_comps = load_all_competitors(db)
        lengths = load_content_lengths(db, [ev.content_id for ev, _ in rows])
        direct = PatternDetectionService.analyze_events(rows, all_competitors=all_comps, content_lengths=lengths)
        assert direct.evidence_metadata.deterministic_only is True
    finally:
        db.close()


def test_stage6c_polish_wording_stopwords_and_memory_scope(stage6c_env):
    """Verify Stage 6C browser-audit polish fixes (wording, stopwords, observation memory scope)."""
    _app, client, SessionLocal, mock_hs = stage6c_env
    from backend.services.timeline_service import _resolve_memory_competitor

    db = SessionLocal()
    try:
        comps = _seed_competitors(db)
        # Add one earlier Google product_launch so category-based Repeated Strategies appears
        # in BOTH include_duplicates=false (2 deduplicated) and include_duplicates=true (3 incl. dup).
        _add_event(
            db,
            competitor_id=comps["google"].id,
            idx=500,
            title="Gemini Studio Workspace Launch",
            summary="Google released Gemini Studio workspace tooling for product teams.",
            category="product_launch",
            published_at=datetime(2026, 12, 13, 10, 0, tzinfo=timezone.utc),
            source_url="https://blog.google/gemini-studio-workspace",
            confidence="high",
            importance="high",
        )
        # Fix 2: Duplicate wording accurately flips between include_duplicates=false and true
        titan_a = _add_event(
            db,
            competitor_id=comps["google"].id,
            idx=501,
            title="Advancing frontier cyber defense with Gemini Titanium",
            summary="Google named and published Gemini Titanium for cyber defense operations.",
            category="product_launch",
            published_at=datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc),
            source_url="https://blog.google/gemini-titanium-polish",
            content_body="Google named and published Gemini Titanium, a frontier cybersecurity model for cyber defense operations.",
            confidence="high",
            importance="high",
        )
        _add_event(
            db,
            competitor_id=comps["google"].id,
            idx=502,
            title="Advancing frontier cyber defense with Gemini Titanium",
            summary="Google DeepMind published Gemini Titanium for cyber defense.",
            category="product_launch",
            published_at=datetime(2026, 12, 16, 11, 0, tzinfo=timezone.utc),
            source_url="https://deepmind.google/gemini-titanium-polish",
            content_body="Advancing frontier cyber defense with Gemini Titanium",
            confidence="low",
            importance="low",
        )
        # Fix 3: Another competitor sharing 'cyber defense', 'named', 'published', 'shared'
        _add_event(
            db,
            competitor_id=comps["openai"].id,
            idx=503,
            title="Brex adopts Daybreak for security reviews",
            summary="Enterprise teams named and published shared results using Daybreak for security reviews.",
            category="product_launch",
            published_at=datetime(2026, 12, 15, 10, 0, tzinfo=timezone.utc),
            source_url="https://openai.com/brex-daybreak-polish",
            confidence="high",
            importance="high",
        )

        pat_dedup = client.get("/api/timeline/patterns?include_duplicates=false").json()
        assert any("deduplicated" in t["rationale"].lower() for t in pat_dedup["emerging_trends"])
        google_cat_dedup = [
            s
            for s in pat_dedup["repeated_strategies"]
            if s["competitor_id"] == comps["google"].id and s["category"] == "product_launch"
        ]
        assert len(google_cat_dedup) == 1
        assert google_cat_dedup[0]["rationale"] == (
            "Google / Google DeepMind recorded 2 deduplicated 'Product Launch' events "
            "across 2 distinct dates (avg gap 3.0d). Includes 1 thin teaser record(s)."
        )

        pat_inc = client.get("/api/timeline/patterns?include_duplicates=true").json()
        google_cat_inc = [
            s
            for s in pat_inc["repeated_strategies"]
            if s["competitor_id"] == comps["google"].id and s["category"] == "product_launch"
        ]
        assert len(google_cat_inc) == 1
        assert google_cat_inc[0]["rationale"] == (
            "Google / Google DeepMind recorded 3 'Product Launch' events "
            "(incl. probable duplicates) across 2 distinct dates (avg gap 3.0d). "
            "Includes 2 thin teaser record(s)."
        )
        for bucket in ("repeated_strategies", "emerging_trends"):
            for item in pat_inc[bucket]:
                assert "deduplicated" not in item["rationale"].lower()
                assert "recorded 3 recorded" not in item["rationale"].lower()
                assert "incl. probable duplicates" in item["rationale"].lower()
        for bc in pat_inc["behavioural_changes"]:
            assert "deduplicated" not in bc["summary"].lower()

        # Fix 3: 'named', 'published', 'shared' excluded from matched_terms while 'Cybersecurity' kept
        mock_hs.recall_competitor_intelligence = AsyncMock(
            return_value=MemoryRecallOutcome(
                success=True,
                bank_id="competitoriq-intel",
                query="",
                count=3,
                results=[
                    RecalledMemoryItem(
                        id="mem-tag-same",
                        text="Google DeepMind Gemini Titanium observation.",
                        document_id=None,
                        metadata=None,
                        tags=["competitor:google-google-deepmind"],
                        occurred_start="2026-12-16T09:00:00+00:00",
                    ),
                    RecalledMemoryItem(
                        id="mem-tag-cross",
                        text="OpenAI Daybreak observation.",
                        document_id=None,
                        metadata=None,
                        tags=["competitor:openai"],
                        occurred_start="2026-12-15T10:00:00+00:00",
                    ),
                    RecalledMemoryItem(
                        id="mem-tag-joint",
                        text="Joint statement mentioning both Google DeepMind and OpenAI.",
                        document_id=None,
                        metadata=None,
                        tags=["competitor:google-google-deepmind", "competitor:openai"],
                        occurred_start="2026-12-10T10:00:00+00:00",
                    ),
                ],
            )
        )

        conn = client.get(f"/api/timeline/events/{titan_a.id}/connections").json()
        for link in conn["deterministic_links"]:
            lowered_terms = {t.lower() for t in link["matched_terms"]}
            assert "named" not in lowered_terms
            assert "published" not in lowered_terms
            assert "shared" not in lowered_terms
        cyber_links = [
            lk for lk in conn["deterministic_links"] if lk["scope"] == "cross_competitor"
        ]
        assert cyber_links
        assert "Cybersecurity" in cyber_links[0]["matched_terms"]

        # Fix 4: tag-only same/cross resolved accurately; ambiguous multi-competitor tag -> scope=None
        mem_by_id = {m["memory_id"]: m for m in conn["related_historical_memories"]}
        assert mem_by_id["mem-tag-same"]["scope"] == "same_competitor"
        assert mem_by_id["mem-tag-same"]["competitor"] == "Google / Google DeepMind"
        assert mem_by_id["mem-tag-cross"]["scope"] == "cross_competitor"
        assert mem_by_id["mem-tag-cross"]["competitor"] == "OpenAI"
        assert mem_by_id["mem-tag-joint"]["scope"] is None

        # Direct unit check: verified document_id resolves even without metadata or tags
        doc_only = RecalledMemoryItem(id="mem-doc-only", text="obs", document_id=titan_a.hindsight_document_id)
        resolved = _resolve_memory_competitor(
            doc_only,
            doc_to_comp={titan_a.hindsight_document_id: comps["google"]},
            comp_by_name={},
            comp_by_slug={},
        )
        assert resolved is not None and resolved.id == comps["google"].id
    finally:
        db.close()
