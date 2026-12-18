"""Stage 5D backend tests for Competitor details, Source CRUD, logo_url, and Feed filters."""

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.database import Base, get_db, init_db
from backend.main import create_app
from backend.models import CollectedContent, CompetitorEvent
from data_collector.normalizer import compute_content_hash


@pytest.fixture()
def isolated_stage5d_client():
    """Isolated SQLite DB with FK enforcement + FastAPI TestClient."""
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
    with TestClient(app) as client:
        yield client, TestingSessionLocal

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=test_engine)
    test_engine.dispose()


def test_competitor_logo_url_and_source_management_lifecycle(isolated_stage5d_client):
    client, SessionFactory = isolated_stage5d_client

    # Reject unsafe non-http(s) logo URL
    bad_logo = client.post(
        "/api/competitors",
        json={"name": "BadCo", "logo_url": "javascript:alert(1)"},
    )
    assert bad_logo.status_code == 422

    # Create competitor with optional logo_url
    created = client.post(
        "/api/competitors",
        json={
            "name": "Mistral AI",
            "website_url": "https://mistral.ai",
            "logo_url": "https://mistral.ai/favicon.ico",
            "industry": "Artificial Intelligence",
            "description": "European frontier AI research lab.",
        },
    )
    assert created.status_code == 201
    comp = created.json()
    comp_id = comp["id"]
    assert comp["logo_url"] == "https://mistral.ai/favicon.ico"
    assert comp["monitoring_status"] == "no_sources"

    # Add a source via POST /api/competitors/{id}/sources
    src_resp = client.post(
        f"/api/competitors/{comp_id}/sources",
        json={
            "source_name": "Mistral News",
            "source_type": "webpage",
            "url": "https://mistral.ai/news/",
            "max_items": 5,
        },
    )
    assert src_resp.status_code == 201
    src = src_resp.json()
    src_id = src["id"]
    assert src["canonical_url"] == "https://mistral.ai/news"
    assert src["is_active"] is True

    # Duplicate source URL conflicts cleanly (409)
    dup_src = client.post(
        f"/api/competitors/{comp_id}/sources",
        json={
            "source_name": "Duplicate News",
            "source_type": "webpage",
            "url": "https://mistral.ai/news/?utm_source=test",
        },
    )
    assert dup_src.status_code == 409

    # Edit and deactivate source via PUT
    upd_src = client.put(
        f"/api/competitors/{comp_id}/sources/{src_id}",
        json={
            "source_name": "Mistral Official News",
            "max_items": 8,
            "is_active": False,
        },
    )
    assert upd_src.status_code == 200
    assert upd_src.json()["source_name"] == "Mistral Official News"
    assert upd_src.json()["max_items"] == 8
    assert upd_src.json()["is_active"] is False

    # Re-activate source
    react_src = client.put(
        f"/api/competitors/{comp_id}/sources/{src_id}",
        json={"is_active": True},
    )
    assert react_src.status_code == 200
    assert react_src.json()["is_active"] is True

    # Attach collected announcement & event linked to source_id, then delete source safely
    now = datetime.now(timezone.utc)
    with SessionFactory() as db:
        cc = CollectedContent(
            competitor_id=comp_id,
            source_id=src_id,
            source_type="webpage",
            source_url="https://mistral.ai/news/model-next",
            canonical_url="https://mistral.ai/news/model-next",
            url_dedup_key="https://mistral.ai/news/model-next",
            title="Mistral Releases Next Model",
            content="Mistral announced a new reasoning model.",
            summary="New reasoning model announcement.",
            content_hash=compute_content_hash("Mistral Releases Next Model", "Mistral announced a new reasoning model."),
            published_at=now,
            collected_at=now,
            processing_status="processed",
        )
        db.add(cc)
        db.flush()
        db.add(
            CompetitorEvent(
                competitor_id=comp_id,
                content_id=cc.id,
                title="Mistral Releases Next Model",
                summary="Mistral announced a new reasoning model.",
                description="Mistral announced a new reasoning model.",
                category="product_launch",
                importance="high",
                confidence="high",
                is_relevant=True,
                business_significance="Expands frontier reasoning lineup.",
                potential_competitive_impact="Increases pressure in open-weight enterprise models.",
                evidence_strength_rationale="Official announcement.",
                source_url=cc.source_url,
                canonical_url=cc.canonical_url,
                published_at=now,
                collected_at=now,
                extraction_model="qwen/qwen3.8-27b",
                extracted_at=now,
                hindsight_bank_id="competitoriq-intel",
                hindsight_document_id="ciq-mistral-1",
                hindsight_status="retained",
                hindsight_items_count=1,
                hindsight_retained_at=now,
                created_at=now,
                updated_at=now,
            )
        )
        db.commit()

    # Check detail endpoint returns recent_announcements, recent_events, category_counts, importance_counts
    detail = client.get(f"/api/competitors/{comp_id}").json()
    assert detail["collected_count"] == 1
    assert detail["event_count"] == 1
    assert len(detail["recent_announcements"]) == 1
    assert len(detail["recent_events"]) == 1
    assert detail["category_counts"] == {"product_launch": 1}
    assert detail["importance_counts"] == {"high": 1}

    # Remove source -> preserved_content_count == 1 and historical event remains intact!
    del_src = client.delete(f"/api/competitors/{comp_id}/sources/{src_id}")
    assert del_src.status_code == 200
    assert del_src.json()["deleted"] is True
    assert del_src.json()["preserved_content_count"] == 1

    with SessionFactory() as db:
        preserved_cc = db.scalars(select(CollectedContent)).all()
        preserved_ev = db.scalars(select(CompetitorEvent)).all()
        assert len(preserved_cc) == 1
        assert preserved_cc[0].source_id is None
        assert len(preserved_ev) == 1

    # Missing source / competitor returns 404
    assert client.delete(f"/api/competitors/{comp_id}/sources/{src_id}").status_code == 404
    assert (
        client.post(
            "/api/competitors/9999/sources",
            json={"source_name": "X", "source_type": "rss", "url": "https://x.test/rss"},
        ).status_code
        == 404
    )


def test_intelligence_feed_filters_search_and_pagination(isolated_stage5d_client):
    client, SessionFactory = isolated_stage5d_client

    comp_a = client.post(
        "/api/competitors",
        json={"name": "Alpha AI", "website_url": "https://alpha.example.com"},
    ).json()
    comp_b = client.post(
        "/api/competitors",
        json={"name": "Beta Labs", "website_url": "https://beta.example.com"},
    ).json()

    t_old = datetime(2026, 1, 10, 12, 0, tzinfo=timezone.utc)
    t_mid = datetime(2026, 2, 15, 12, 0, tzinfo=timezone.utc)
    t_new = datetime(2026, 3, 20, 12, 0, tzinfo=timezone.utc)

    fixtures = [
        (comp_a["id"], "Alpha Launch X1", "product_launch", "high", "retained", t_new, "https://alpha.example.com/x1"),
        (comp_a["id"], "Alpha API Pricing Cut", "pricing_change", "medium", "retained", t_mid, "https://alpha.example.com/pricing"),
        (comp_b["id"], "Beta Safety Benchmark", "research_development", "low", "failed", t_old, "https://beta.example.com/safety"),
    ]

    with SessionFactory() as db:
        for cid, title, category, importance, h_status, dt, url in fixtures:
            cc = CollectedContent(
                competitor_id=cid,
                source_type="rss",
                source_url=url,
                canonical_url=url,
                url_dedup_key=url,
                title=title,
                content=f"Announcement text for {title}",
                summary=f"Summary of {title}",
                content_hash=compute_content_hash(title, f"Announcement text for {title}"),
                published_at=dt,
                collected_at=dt,
                processing_status="processed",
            )
            db.add(cc)
            db.flush()
            db.add(
                CompetitorEvent(
                    competitor_id=cid,
                    content_id=cc.id,
                    title=title,
                    summary=f"Summary of {title}",
                    description=f"Factual announcement covering {title}.",
                    category=category,
                    importance=importance,
                    confidence="high",
                    is_relevant=True,
                    verified_facts_json=[f"{title} verified from official announcement."],
                    evidence_quotes_json=[f"Official release of {title}."],
                    business_significance=f"Strategic impact note for {title}.",
                    potential_competitive_impact="Shifts enterprise buyer evaluation.",
                    evidence_strength_rationale="Direct primary release.",
                    source_url=url,
                    canonical_url=url,
                    published_at=dt,
                    collected_at=dt,
                    extraction_model="qwen/qwen3.8-27b",
                    extracted_at=dt,
                    hindsight_bank_id="competitoriq-intel",
                    hindsight_document_id=f"ciq-{cid}-{cc.id}",
                    hindsight_status=h_status,
                    hindsight_items_count=1 if h_status == "retained" else 0,
                    hindsight_error="Timeout connecting to Hindsight" if h_status == "failed" else None,
                    created_at=dt,
                    updated_at=dt,
                )
            )
        db.commit()

    # Filter by competitor_id
    by_comp = client.get(f"/api/intelligence/events?competitor_id={comp_a['id']}").json()
    assert by_comp["total"] == 2
    assert {item["title"] for item in by_comp["items"]} == {
        "Alpha Launch X1",
        "Alpha API Pricing Cut",
    }

    # Filter by category and importance
    by_cat = client.get("/api/intelligence/events?category=pricing_change&importance=medium").json()
    assert by_cat["total"] == 1
    assert by_cat["items"][0]["title"] == "Alpha API Pricing Cut"

    # Filter by date range
    by_date = client.get(
        "/api/intelligence/events?start_date=2026-02-01T00:00:00Z&end_date=2026-03-31T23:59:59Z"
    ).json()
    assert by_date["total"] == 2

    # Filter by search text
    by_search = client.get("/api/intelligence/events?search=Benchmark").json()
    assert by_search["total"] == 1
    assert by_search["items"][0]["competitor_name"] == "Beta Labs"
    assert by_search["items"][0]["hindsight_status"] == "failed"

    # Pagination
    page1 = client.get("/api/intelligence/events?limit=2&offset=0").json()
    assert page1["total"] == 3
    assert len(page1["items"]) == 2
    assert page1["has_more"] is True

    page2 = client.get("/api/intelligence/events?limit=2&offset=2").json()
    assert page2["total"] == 3
    assert len(page2["items"]) == 1
    assert page2["has_more"] is False
