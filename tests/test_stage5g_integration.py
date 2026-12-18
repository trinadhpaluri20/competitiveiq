"""Stage 5G application-wide integration, notifications API, URL safety, and OpenAPI checks."""

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.database import Base, get_db, init_db
from backend.main import create_app
from backend.models import Competitor, Notification
from backend.services.pdf_export_service import _wrap_url_for_pdf


@pytest.fixture()
def isolated_stage5g_env():
    """Isolated SQLite DB + TestClient for Stage 5G integration tests."""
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


def test_notifications_lifecycle_and_safe_read_marking(isolated_stage5g_env):
    _app, client, SessionFactory = isolated_stage5g_env

    # Empty initial list
    empty = client.get("/api/notifications")
    assert empty.status_code == 200
    assert empty.json() == {"items": [], "total": 0, "unread_count": 0}

    t1 = datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 12, 17, 10, 0, tzinfo=timezone.utc)
    with SessionFactory() as db:
        comp = Competitor(
            name="OpenAI",
            slug="openai",
            website_url="https://openai.com",
            industry="AI",
            is_active=True,
        )
        db.add(comp)
        db.flush()
        n1 = Notification(
            competitor_id=comp.id,
            title="High-Impact OpenAI Update: GPT-6.3 Astra",
            message="Released GPT-6.3 Astra.",
            severity="high",
            is_read=False,
            created_at=t1,
        )
        n2 = Notification(
            competitor_id=comp.id,
            title="High-Impact OpenAI Update: Daybreak Security",
            message="Testing Daybreak with Brex.",
            severity="high",
            is_read=False,
            created_at=t2,
        )
        db.add_all([n1, n2])
        db.commit()
        n1_id, n2_id = n1.id, n2.id

    listed = client.get("/api/notifications")
    assert listed.status_code == 200
    body = listed.json()
    assert body["total"] == 2
    assert body["unread_count"] == 2
    assert body["items"][0]["id"] == n2_id  # Newest first
    assert body["items"][0]["competitor_name"] == "OpenAI"

    # Mark single notification read
    r1 = client.post(f"/api/notifications/{n2_id}/read")
    assert r1.status_code == 200
    assert r1.json() == {"updated_count": 1, "unread_count": 1}

    unread_only = client.get("/api/notifications?unread_only=true")
    assert unread_only.status_code == 200
    assert unread_only.json()["total"] == 1
    assert unread_only.json()["items"][0]["id"] == n1_id

    # Mark invalid ID -> 422 / 404
    assert client.post("/api/notifications/0/read").status_code == 422
    assert client.post("/api/notifications/9999/read").status_code == 404

    # Mark all remaining read (records stay persisted for audit history)
    r_all = client.post("/api/notifications/read-all")
    assert r_all.status_code == 200
    assert r_all.json() == {"updated_count": 1, "unread_count": 0}
    with SessionFactory() as db:
        assert len(db.scalars(select(Notification)).all()) == 2


def test_pdf_external_url_scheme_validation_and_complete_openapi_routes(
    isolated_stage5g_env,
):
    app, client, _SessionFactory = isolated_stage5g_env

    # Dangerous javascript: or data: URIs must NOT render clickable <a> links in ReportLab XML
    unsafe = _wrap_url_for_pdf("javascript:alert('xss')")
    assert "<a href" not in unsafe
    assert "javascript:alert" in unsafe

    safe = _wrap_url_for_pdf("https://openai.com/news/?a=1&b=2")
    assert safe.startswith('<a href="https://openai.com/news/?a=1&amp;b=2"')

    # OpenAPI exposes all integrated Stage 4–5G routes cleanly
    spec = client.get("/openapi.json")
    assert spec.status_code == 200
    paths = set(spec.json().get("paths", {}).keys())
    required_paths = {
        "/api/health",
        "/api/system/status",
        "/api/dashboard",
        "/api/competitors",
        "/api/competitors/{competitor_id}",
        "/api/monitoring/run",
        "/api/monitoring/status",
        "/api/intelligence/events",
        "/api/insights",
        "/api/insights/analyze",
        "/api/comparison",
        "/api/timeline",
        "/api/timeline/events/{event_id}/connections",
        "/api/chat",
        "/api/reports",
        "/api/reports/generate",
        "/api/reports/{report_id}",
        "/api/reports/{report_id}/pdf",
        "/api/settings",
        "/api/notifications",
        "/api/notifications/{notification_id}/read",
        "/api/notifications/read-all",
    }
    missing = required_paths - paths
    assert not missing, f"Missing expected API routes: {missing}"
