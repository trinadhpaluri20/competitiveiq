"""Stage 4 Backend Core tests covering models, CRUD, monitoring, dashboard, and error handling."""

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from ai_engine.groq_client import GroqExtractionError, GroqService
from ai_engine.hindsight_service import HindsightService, build_event_document_id
from ai_engine.orchestrator import CompetitorIntelligenceOrchestrator
from ai_engine.schemas import ExtractedCompetitorEvent
from backend.database import Base, check_session_connectivity, get_db
from backend.main import create_app
from backend.models import (
    CollectedContent,
    Competitor,
    CompetitorEvent,
    Notification,
    Report,
    Source,
)
from backend.routers.monitoring import get_monitoring_service
from backend.routers.system import _get_groq_service, _get_hindsight_service
from backend.services.competitor_service import seed_default_competitors_if_empty
from backend.services.monitoring_service import MonitoringService
from data_collector.models import CollectedItem, CollectionResult, SourceCollectionReport
from data_collector.normalizer import compute_content_hash


@pytest.fixture()
def isolated_db_and_client():
    """Create an isolated in-memory SQLite DB (with FK enforcement) and FastAPI TestClient."""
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

    Base.metadata.create_all(bind=test_engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)

    app = create_app(init_database=False, seed_defaults=False)

    def _override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    MonitoringService._latest_run_summary = None
    MonitoringService._is_running = False

    with TestClient(app) as client:
        yield app, client, TestingSessionLocal

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=test_engine)
    test_engine.dispose()


def _make_collected_item(
    competitor: str,
    source_name: str,
    title: str,
    content: str,
    url: str,
    published_at: datetime,
    source_type: str = "rss",
) -> CollectedItem:
    return CollectedItem(
        competitor_name=competitor,
        source_name=source_name,
        source_type=source_type,  # type: ignore[arg-type]
        source_url=url,
        canonical_url=url.rstrip("/"),
        title=title,
        content=content,
        published_at=published_at,
        published_at_raw=published_at.isoformat(),
        content_hash=compute_content_hash(title, content),
    )


def _make_extracted_event(
    item: CollectedItem,
    category: str = "product_launch",
    confidence: str = "high",
    is_relevant: bool = True,
) -> ExtractedCompetitorEvent:
    return ExtractedCompetitorEvent(
        competitor_name=item.competitor_name,
        announcement_title=item.title,
        source_url=item.source_url,
        canonical_url=item.canonical_url,
        published_at=item.published_at,
        published_at_raw=item.published_at_raw,
        content_hash=item.content_hash,
        summary=f"{item.competitor_name} announced {item.title}.",
        event_category=category,  # type: ignore[arg-type]
        is_relevant=is_relevant,
        key_features_or_changes=["Capability A", "Capability B"],
        verified_facts=[f"{item.competitor_name} released {item.title}."],
        evidence_quotes=[item.content[:80]],
        prices_or_metrics=[],
        business_significance="Reinforces competitive positioning in frontier AI.",
        potential_competitive_impact="Could accelerate enterprise adoption.",
        confidence=confidence,  # type: ignore[arg-type]
        evidence_strength_rationale="Official announcement directly states launch details.",
        extraction_model="qwen/qwen3.8-27b",
    )


# ---------------------------------------------------------------------------
# 1. Database Connection & SQLAlchemy Model Relationships
# ---------------------------------------------------------------------------


def test_database_session_connectivity_and_orm_relationships(isolated_db_and_client):
    _app, _client, SessionFactory = isolated_db_and_client
    now = datetime.now(timezone.utc)

    with SessionFactory() as db:
        ok, detail = check_session_connectivity(db)
        assert ok is True
        assert "Connected" in detail

        comp = Competitor(
            name="Acme AI",
            slug="acme-ai",
            website_url="https://acme.ai",
            industry="Artificial Intelligence",
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        db.add(comp)
        db.flush()

        src = Source(
            competitor_id=comp.id,
            source_name="Acme RSS",
            source_type="rss",
            url="https://acme.ai/rss.xml",
            canonical_url="https://acme.ai/rss.xml",
            created_at=now,
            updated_at=now,
        )
        db.add(src)
        db.flush()

        c_hash = compute_content_hash("Acme Launch", "Launched Acme Model 1.")
        content = CollectedContent(
            competitor_id=comp.id,
            source_id=src.id,
            source_type="rss",
            source_url="https://acme.ai/blog/model-1",
            canonical_url="https://acme.ai/blog/model-1",
            url_dedup_key="https://acme.ai/blog/model-1",
            title="Acme Launch",
            content="Launched Acme Model 1.",
            content_hash=c_hash,
            published_at=now,
            collected_at=now,
            processing_status="processed",
        )
        db.add(content)
        db.flush()

        event_row = CompetitorEvent(
            competitor_id=comp.id,
            content_id=content.id,
            title="Acme Launch",
            summary="Acme launched Model 1.",
            description="Acme launched Model 1.",
            category="product_launch",
            importance="high",
            confidence="high",
            is_relevant=True,
            business_significance="Important launch.",
            potential_competitive_impact="Strong competition.",
            evidence_strength_rationale="Official blog.",
            source_url=content.source_url,
            canonical_url=content.canonical_url,
            published_at=now,
            collected_at=now,
            extraction_model="qwen/qwen3.8-27b",
            extracted_at=now,
            hindsight_bank_id="competitoriq-intel",
            hindsight_document_id=build_event_document_id(c_hash),
            hindsight_status="retained",
            hindsight_items_count=1,
            hindsight_retained_at=now,
            created_at=now,
            updated_at=now,
        )
        db.add(event_row)
        db.flush()

        report = Report(
            competitor_id=comp.id,
            title="Acme Weekly Brief",
            report_type="strategic_reflect",
            summary="Summary",
            content="Full report text",
            created_at=now,
        )
        notif = Notification(
            competitor_id=comp.id,
            event_id=event_row.id,
            title="High impact launch",
            message="Acme launched Model 1.",
            severity="high",
            created_at=now,
        )
        db.add_all([report, notif])
        db.commit()

        loaded = db.get(Competitor, comp.id)
        assert loaded is not None
        assert len(loaded.sources) == 1
        assert len(loaded.collected_contents) == 1
        assert len(loaded.events) == 1
        assert len(loaded.reports) == 1
        assert len(loaded.notifications) == 1
        assert loaded.events[0].source_content.id == content.id

        # Foreign key ON DELETE RESTRICT protects historical intelligence at DB layer
        db.delete(loaded)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()


def test_seed_default_competitors_is_idempotent(isolated_db_and_client):
    _app, _client, SessionFactory = isolated_db_and_client
    with SessionFactory() as db:
        first_seeded = seed_default_competitors_if_empty(db)
        second_seeded = seed_default_competitors_if_empty(db)
        assert first_seeded == 3
        assert second_seeded == 0

        comps = db.scalars(select(Competitor)).all()
        assert {c.name for c in comps} == {"OpenAI", "Google / Google DeepMind", "Anthropic"}


# ---------------------------------------------------------------------------
# 2. Competitor CRUD, Duplicate Prevention & Safe Deletion
# ---------------------------------------------------------------------------


def test_competitor_crud_duplicate_prevention_and_safe_deletion(isolated_db_and_client):
    _app, client, SessionFactory = isolated_db_and_client

    # Create with initial sources
    create_resp = client.post(
        "/api/competitors",
        json={
            "name": "OpenAI",
            "website_url": "https://openai.com",
            "industry": "AI",
            "description": "Frontier AI company",
            "sources": [
                {
                    "source_name": "OpenAI News RSS",
                    "source_type": "rss",
                    "url": "https://openai.com/news/rss.xml",
                    "max_items": 3,
                }
            ],
        },
    )
    assert create_resp.status_code == 201
    comp_data = create_resp.json()
    comp_id = comp_data["id"]
    assert comp_data["name"] == "OpenAI"
    assert comp_data["source_count"] == 1
    assert comp_data["event_count"] == 0

    # Duplicate competitor prevented (case-insensitive)
    dup_resp = client.post(
        "/api/competitors",
        json={"name": "openai", "website_url": "https://openai.com"},
    )
    assert dup_resp.status_code == 409

    # Duplicate source URL across competitors prevented
    dup_src_resp = client.post(
        "/api/competitors",
        json={
            "name": "Anthropic",
            "sources": [
                {
                    "source_name": "Stolen Feed",
                    "source_type": "rss",
                    "url": "https://openai.com/news/rss.xml",
                }
            ],
        },
    )
    assert dup_src_resp.status_code == 409

    # List & Get Detail
    list_resp = client.get("/api/competitors")
    assert list_resp.status_code == 200
    assert len(list_resp.json()) == 1
    assert list_resp.json()[0]["source_count"] == 1

    detail_resp = client.get(f"/api/competitors/{comp_id}")
    assert detail_resp.status_code == 200
    assert detail_resp.json()["sources"][0]["source_name"] == "OpenAI News RSS"

    # Update competitor
    put_resp = client.put(
        f"/api/competitors/{comp_id}",
        json={"description": "Updated description", "industry": "Frontier AI"},
    )
    assert put_resp.status_code == 200
    assert put_resp.json()["description"] == "Updated description"
    assert put_resp.json()["industry"] == "Frontier AI"

    # Delete competitor with NO historical intelligence -> deleted cleanly
    del_unused = client.delete(f"/api/competitors/{comp_id}")
    assert del_unused.status_code == 200
    assert del_unused.json()["deleted"] is True
    assert del_unused.json()["action"] == "deleted"
    assert client.get(f"/api/competitors/{comp_id}").status_code == 404

    # Create another competitor and attach historical intelligence -> safe delete archives instead of deleting!
    c2 = client.post("/api/competitors", json={"name": "Anthropic"}).json()
    c2_id = c2["id"]
    now = datetime.now(timezone.utc)
    with SessionFactory() as db:
        cc = CollectedContent(
            competitor_id=c2_id,
            source_id=None,
            source_type="webpage",
            source_url="https://www.anthropic.com/news/test",
            canonical_url="https://www.anthropic.com/news/test",
            url_dedup_key="https://www.anthropic.com/news/test",
            title="Test Launch",
            content="Body text",
            content_hash=compute_content_hash("Test Launch", "Body text"),
            published_at=now,
            collected_at=now,
            processing_status="processed",
        )
        db.add(cc)
        db.flush()
        db.add(
            CompetitorEvent(
                competitor_id=c2_id,
                content_id=cc.id,
                title="Test Launch",
                summary="Summary",
                description="Description",
                category="product_launch",
                importance="high",
                confidence="high",
                is_relevant=True,
                business_significance="Significance",
                potential_competitive_impact="Impact",
                evidence_strength_rationale="Evidence",
                source_url=cc.source_url,
                canonical_url=cc.canonical_url,
                published_at=now,
                collected_at=now,
                extraction_model="qwen/qwen3.8-27b",
                extracted_at=now,
                hindsight_bank_id="competitoriq-intel",
                hindsight_document_id="ciq-test",
                hindsight_status="retained",
                hindsight_items_count=1,
                hindsight_retained_at=now,
                created_at=now,
                updated_at=now,
            )
        )
        db.commit()

    # strict=true refuses deletion with 409
    assert client.delete(f"/api/competitors/{c2_id}?strict=true").status_code == 409

    # default safe delete archives competitor & preserves historical intelligence
    archive_resp = client.delete(f"/api/competitors/{c2_id}")
    assert archive_resp.status_code == 200
    assert archive_resp.json()["archived"] is True
    assert archive_resp.json()["deleted"] is False
    assert archive_resp.json()["preserved_event_count"] == 1
    assert client.get(f"/api/competitors/{c2_id}").json()["is_active"] is False
    assert client.get("/api/intelligence/events").json()["total"] == 1


# ---------------------------------------------------------------------------
# 3. Monitoring Pipeline, Duplicate Prevention & Hindsight Failure Handling
# ---------------------------------------------------------------------------


def test_monitoring_run_saves_events_handles_hindsight_failure_and_skips_duplicates(
    isolated_db_and_client,
):
    app, client, SessionFactory = isolated_db_and_client

    # Seed two competitors with sources
    c_openai = client.post(
        "/api/competitors",
        json={
            "name": "OpenAI",
            "sources": [
                {
                    "source_name": "OpenAI News RSS",
                    "source_type": "rss",
                    "url": "https://openai.com/news/rss.xml",
                    "max_items": 3,
                }
            ],
        },
    ).json()
    c_anthropic = client.post(
        "/api/competitors",
        json={
            "name": "Anthropic",
            "sources": [
                {
                    "source_name": "Anthropic News",
                    "source_type": "webpage",
                    "url": "https://www.anthropic.com/news",
                    "max_items": 3,
                }
            ],
        },
    ).json()

    item1 = _make_collected_item(
        "OpenAI",
        "OpenAI News RSS",
        "GPT-6.3 Astra Launch",
        "OpenAI launched GPT-6.3 Astra with enhanced coding capabilities.",
        "https://openai.com/index/gpt-6-3-astra",
        datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc),
        source_type="rss",
    )
    item2 = _make_collected_item(
        "Anthropic",
        "Anthropic News",
        "Model Hardware Standard with Arm",
        "Anthropic partnered with Arm on robotics hardware standards.",
        "https://www.anthropic.com/news/arm-standard",
        datetime(2026, 12, 15, 10, 0, tzinfo=timezone.utc),
        source_type="webpage",
    )

    ev1 = _make_extracted_event(item1, category="product_launch", confidence="high")
    ev2 = _make_extracted_event(item2, category="partnership", confidence="high")

    mock_groq = MagicMock(spec=GroqService)
    mock_groq.extract_competitor_event = AsyncMock(
        side_effect=lambda it: ev1 if "OpenAI" in it.competitor_name else ev2
    )

    # First item succeeds in Hindsight; second item FAILS in Hindsight!
    mock_hindsight = MagicMock(spec=HindsightService)
    mock_hindsight.default_bank_id = "competitoriq-intel"
    mock_hindsight.ensure_persistent_bank = AsyncMock(
        return_value=SimpleNamespace(
            bank_id="competitoriq-intel",
            success=True,
            existed=True,
            created=False,
            reused=True,
            name="CompetitorIQ",
            error=None,
        )
    )
    # Build real Pydantic responses on hindsight mock
    from ai_engine.schemas import BankEnsureResult, MemoryRetainOutcome

    mock_hindsight.ensure_persistent_bank = AsyncMock(
        return_value=BankEnsureResult(
            bank_id="competitoriq-intel",
            success=True,
            existed=True,
            created=False,
            reused=True,
            name="CompetitorIQ",
        )
    )
    mock_hindsight.has_document = AsyncMock(return_value=False)

    async def fake_retain(event, bank_id=None, skip_if_exists=True, known_document_ids=None):
        doc_id = build_event_document_id(event.content_hash)
        if event.competitor_name == "OpenAI":
            return MemoryRetainOutcome(
                status="retained",
                success=True,
                bank_id="competitoriq-intel",
                document_id=doc_id,
                items_count=1,
            )
        return MemoryRetainOutcome(
            status="failed",
            success=False,
            bank_id="competitoriq-intel",
            document_id=doc_id,
            items_count=0,
            error="Hindsight Cloud 503 Unavailable",
        )

    mock_hindsight.retain_competitor_event = AsyncMock(side_effect=fake_retain)

    orchestrator = CompetitorIntelligenceOrchestrator(
        groq_service=mock_groq,
        hindsight_service=mock_hindsight,
    )
    app.dependency_overrides[get_monitoring_service] = lambda: MonitoringService(
        orchestrator=orchestrator
    )

    fake_collection = CollectionResult(
        items=[item1, item2],
        reports=[
            SourceCollectionReport(
                competitor_name="OpenAI",
                source_name="OpenAI News RSS",
                source_type="rss",
                source_url="https://openai.com/news/rss.xml",
                items_collected=1,
            ),
            SourceCollectionReport(
                competitor_name="Anthropic",
                source_name="Anthropic News",
                source_type="webpage",
                source_url="https://www.anthropic.com/news",
                items_collected=1,
            ),
        ],
        total_collected=2,
        total_duplicates_skipped=0,
        total_robots_blocked=0,
    )

    with patch("backend.services.monitoring_service.DataCollectorPipeline") as MockPipeline:
        ctx = MockPipeline.return_value.__enter__.return_value
        ctx.collect_all.return_value = fake_collection

        run_resp = client.post("/api/monitoring/run")
        assert run_resp.status_code == 200
        run_data = run_resp.json()
        assert run_data["status"] == "completed_with_errors"
        assert run_data["sources_checked"] == 2
        assert run_data["items_collected"] == 2
        assert run_data["items_successfully_extracted"] == 2
        assert run_data["events_saved"] == 2
        assert run_data["hindsight_retention_successes"] == 1
        assert run_data["hindsight_retention_failures"] == 1

    # Verify BOTH events are persisted in MySQL with accurate Hindsight statuses
    events_resp = client.get("/api/intelligence/events")
    assert events_resp.status_code == 200
    events_data = events_resp.json()
    assert events_data["total"] == 2
    by_comp = {e["competitor_name"]: e for e in events_data["items"]}
    assert by_comp["OpenAI"]["hindsight_status"] == "retained"
    assert by_comp["OpenAI"]["hindsight_retained_at"] is not None
    assert by_comp["Anthropic"]["hindsight_status"] == "failed"
    assert by_comp["Anthropic"]["hindsight_retained_at"] is None
    assert "503" in by_comp["Anthropic"]["hindsight_error"]

    # High-importance events generated unread notifications in MySQL
    with SessionFactory() as db:
        notif_count = len(db.scalars(select(Notification)).all())
        assert notif_count == 2

    # Second monitoring run receiving identical items must skip duplicates & NOT re-extract
    mock_groq.extract_competitor_event.reset_mock()
    with patch("backend.services.monitoring_service.DataCollectorPipeline") as MockPipeline:
        ctx = MockPipeline.return_value.__enter__.return_value
        ctx.collect_all.return_value = CollectionResult(
            items=[],
            reports=[
                SourceCollectionReport(
                    competitor_name="OpenAI",
                    source_name="OpenAI News RSS",
                    source_type="rss",
                    source_url="https://openai.com/news/rss.xml",
                    items_collected=0,
                    duplicates_skipped=1,
                ),
                SourceCollectionReport(
                    competitor_name="Anthropic",
                    source_name="Anthropic News",
                    source_type="webpage",
                    source_url="https://www.anthropic.com/news",
                    items_collected=0,
                    duplicates_skipped=1,
                ),
            ],
            total_collected=0,
            total_duplicates_skipped=2,
        )
        run2 = client.post("/api/monitoring/run").json()
        assert run2["items_collected"] == 0
        assert run2["duplicate_items_skipped"] == 2
        assert run2["events_saved"] == 0
        mock_groq.extract_competitor_event.assert_not_called()

    # Verify GET /api/monitoring/status reflects durable DB state
    status_resp = client.get("/api/monitoring/status")
    assert status_resp.status_code == 200
    status_data = status_resp.json()
    assert status_data["total_sources"] == 2
    assert status_data["total_collected_content"] == 2
    assert status_data["total_events"] == 2
    assert status_data["hindsight_retained_events"] == 1
    assert status_data["hindsight_failed_events"] == 1
    assert status_data["status"] == "completed_with_errors"

    # Dashboard metrics reflect real DB counts
    dash_resp = client.get("/api/dashboard")
    assert dash_resp.status_code == 200
    dash = dash_resp.json()
    assert dash["total_competitors"] == 2
    assert dash["total_collected_announcements"] == 2
    assert dash["total_extracted_events"] == 2
    assert dash["new_events"] == 2
    assert dash["high_importance_events"] == 2
    assert len(dash["category_distribution"]) == 2
    assert len(dash["competitor_activity_counts"]) == 2
    assert len(dash["activity_timeline"]) == 2
    assert len(dash["important_changes"]) == 2
    assert dash["hindsight_summary"]["bank_id"] == "competitoriq-intel"
    assert dash["hindsight_summary"]["retained_documents"] == 1
    assert dash["hindsight_summary"]["failed_retentions"] == 1
    assert dash["hindsight_summary"]["historical_memory_available"] is True

    act_by_name = {c["competitor_name"]: c for c in dash["competitor_activity_counts"]}
    assert act_by_name["OpenAI"]["monitoring_status"] == "ok"
    assert act_by_name["OpenAI"]["latest_activity_at"] is not None

    # Date-filtered dashboard metrics
    filtered_dash = client.get(
        "/api/dashboard?start_date=2026-12-16T00:00:00Z&end_date=2026-12-17T00:00:00Z"
    ).json()
    assert filtered_dash["total_extracted_events"] == 1
    assert filtered_dash["total_collected_announcements"] == 1
    assert client.get(
        "/api/dashboard?start_date=2026-12-17T00:00:00Z&end_date=2026-12-15T00:00:00Z"
    ).status_code == 422

    # Filtering & search on GET /api/intelligence/events
    assert (
        client.get(f"/api/intelligence/events?competitor_id={c_openai['id']}").json()["total"]
        == 1
    )
    assert client.get("/api/intelligence/events?category=partnership").json()["total"] == 1
    assert client.get("/api/intelligence/events?importance=high").json()["total"] == 2
    assert client.get("/api/intelligence/events?search=Astra").json()["total"] == 1
    assert (
        client.get(
            "/api/intelligence/events?start_date=2026-12-16T00:00:00Z&end_date=2026-12-17T00:00:00Z"
        ).json()["total"]
        == 1
    )
    paginated = client.get("/api/intelligence/events?limit=1&offset=0").json()
    assert len(paginated["items"]) == 1
    assert paginated["has_more"] is True

    # Invalid filter inputs return clean 422
    assert client.get("/api/intelligence/events?importance=critical").status_code == 422
    assert (
        client.get(
            "/api/intelligence/events?start_date=2026-12-17T00:00:00Z&end_date=2026-12-15T00:00:00Z"
        ).status_code
        == 422
    )


def test_monitoring_does_not_fabricate_event_on_groq_extraction_failure(isolated_db_and_client):
    app, client, SessionFactory = isolated_db_and_client
    client.post(
        "/api/competitors",
        json={
            "name": "OpenAI",
            "sources": [
                {
                    "source_name": "OpenAI RSS",
                    "source_type": "rss",
                    "url": "https://openai.com/news/rss.xml",
                }
            ],
        },
    )

    item = _make_collected_item(
        "OpenAI",
        "OpenAI RSS",
        "Announcement Title",
        "Announcement body content.",
        "https://openai.com/index/sample",
        datetime(2026, 12, 16, tzinfo=timezone.utc),
    )

    mock_groq = MagicMock(spec=GroqService)
    mock_groq.extract_competitor_event = AsyncMock(
        side_effect=GroqExtractionError("Simulated Groq failure")
    )
    mock_hindsight = MagicMock(spec=HindsightService)
    mock_hindsight.default_bank_id = "competitoriq-intel"
    from ai_engine.schemas import BankEnsureResult

    mock_hindsight.ensure_persistent_bank = AsyncMock(
        return_value=BankEnsureResult(bank_id="competitoriq-intel", success=True, reused=True)
    )
    mock_hindsight.has_document = AsyncMock(return_value=False)

    orchestrator = CompetitorIntelligenceOrchestrator(
        groq_service=mock_groq,
        hindsight_service=mock_hindsight,
    )
    app.dependency_overrides[get_monitoring_service] = lambda: MonitoringService(
        orchestrator=orchestrator
    )

    with patch("backend.services.monitoring_service.DataCollectorPipeline") as MockPipeline:
        ctx = MockPipeline.return_value.__enter__.return_value
        ctx.collect_all.return_value = CollectionResult(
            items=[item],
            reports=[
                SourceCollectionReport(
                    competitor_name="OpenAI",
                    source_name="OpenAI RSS",
                    source_type="rss",
                    source_url="https://openai.com/news/rss.xml",
                    items_collected=1,
                )
            ],
            total_collected=1,
        )
        run = client.post("/api/monitoring/run").json()
        assert run["items_collected"] == 1
        assert run["extraction_failures"] == 1
        assert run["events_saved"] == 0

    # CollectedContent is preserved with failed status, and NO fake CompetitorEvent was created
    with SessionFactory() as db:
        contents = db.scalars(select(CollectedContent)).all()
        events = db.scalars(select(CompetitorEvent)).all()
        assert len(contents) == 1
        assert contents[0].processing_status == "failed"
        assert len(events) == 0


# ---------------------------------------------------------------------------
# 4. Empty Dashboard, Health, System Status & Error Handling
# ---------------------------------------------------------------------------


def test_empty_dashboard_health_root_cors_and_system_status_resilience(isolated_db_and_client):
    app, client, _SessionFactory = isolated_db_and_client

    root = client.get("/", headers={"Origin": "http://localhost:5173"})
    assert root.status_code == 200
    assert root.headers.get("access-control-allow-origin") == "http://localhost:5173"

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    dash = client.get("/api/dashboard")
    assert dash.status_code == 200
    dash_json = dash.json()
    assert dash_json["total_competitors"] == 0
    assert dash_json["total_extracted_events"] == 0
    assert dash_json["category_distribution"] == []
    assert dash_json["latest_monitoring"]["status"] == "never_run"

    # Simulate external Groq + Hindsight outage without crashing /api/system/status or leaking secrets
    bad_groq = MagicMock(spec=GroqService)
    bad_groq._api_key = "gsk_secret_token_999"
    bad_groq.check_connectivity = AsyncMock(
        side_effect=RuntimeError("Auth error with gsk_secret_token_999")
    )

    bad_hs = MagicMock(spec=HindsightService)
    bad_hs._api_key = "hs_secret_token_999"
    bad_hs.base_url = "https://api.hindsight.vectorize.io"
    bad_hs.default_bank_id = "competitoriq-intel"
    bad_hs.get_version = AsyncMock(
        side_effect=RuntimeError("Timeout using hs_secret_token_999")
    )

    app.dependency_overrides[_get_groq_service] = lambda: bad_groq
    app.dependency_overrides[_get_hindsight_service] = lambda: bad_hs

    status_resp = client.get("/api/system/status")
    assert status_resp.status_code == 200
    body = status_resp.json()
    assert body["overall_status"] == "degraded"
    assert body["services"]["backend"]["status"] == "ok"
    assert body["services"]["mysql"]["status"] == "ok"
    assert body["services"]["collector"]["status"] == "ok"
    assert body["services"]["groq"]["status"] == "error"
    assert body["services"]["hindsight"]["status"] == "error"
    assert "gsk_secret_token_999" not in str(body)
    assert "hs_secret_token_999" not in str(body)


def test_api_returns_503_json_on_database_error_without_leaking_secrets(isolated_db_and_client):
    from sqlalchemy.exc import OperationalError

    app, client, _SessionFactory = isolated_db_and_client

    def _broken_db():
        bad_db = MagicMock(spec=Session)
        bad_db.execute.side_effect = OperationalError("SELECT 1", {}, Exception("db down"))
        bad_db.scalar.side_effect = OperationalError("SELECT 1", {}, Exception("db down"))
        yield bad_db

    app.dependency_overrides[get_db] = _broken_db
    with TestClient(app, raise_server_exceptions=False) as err_client:
        resp = err_client.get("/api/competitors")
        assert resp.status_code == 503
        assert resp.json()["error"] == "database_error"
