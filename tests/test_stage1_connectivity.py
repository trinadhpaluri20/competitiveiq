"""Stage 1 offline config security tests and live service connectivity tests."""

import uuid

import pytest

from ai_engine.groq_client import GroqService
from ai_engine.hindsight_service import HindsightService
from backend.config import Settings, get_settings, is_placeholder
from backend.database import check_mysql_connectivity


def test_placeholder_detection():
    """Ensure template placeholders and empty strings are detected cleanly."""
    assert is_placeholder(None) is True
    assert is_placeholder("") is True
    assert is_placeholder("   ") is True
    assert is_placeholder("YOUR_GROQ_API_KEY_HERE") is True
    assert is_placeholder("valid_configured_value") is False


def test_secret_str_prevents_accidental_exposure():
    """Ensure sensitive credentials are masked in Settings repr and URL escaping works."""
    settings = Settings(
        _env_file=None,
        MYSQL_USER="ciq_user",
        MYSQL_PASSWORD="p@ss:word/123",
        GROQ_API_KEY="gsk_test_fake_secret_value",
        HINDSIGHT_API_KEY="hs_test_fake_secret_value",
    )
    rendered = repr(settings)
    assert "p@ss:word/123" not in rendered
    assert "gsk_test_fake_secret_value" not in rendered
    assert "hs_test_fake_secret_value" not in rendered

    url = settings.build_mysql_url()
    assert url.username == "ciq_user"
    assert url.password == "p@ss:word/123"
    assert url.database == "competitoriq"


def _require_configured_secrets():
    """Skip live connectivity tests until user populates backend/.env."""
    get_settings.cache_clear()
    settings = get_settings()
    missing = settings.missing_required_secrets()
    if missing:
        pytest.skip(f"Live credentials not yet populated in backend/.env: {', '.join(missing)}")
    return settings


def test_live_mysql_connectivity():
    """Verify MySQL 8 connection and target competitoriq database."""
    _require_configured_secrets()
    ok, detail = check_mysql_connectivity()
    assert ok, f"MySQL connectivity failed: {detail}"


@pytest.mark.asyncio
async def test_live_groq_connectivity():
    """Verify Groq API connectivity with structured JSON response."""
    _require_configured_secrets()
    service = GroqService()
    result = await service.check_connectivity()
    assert result["ok"] is True


@pytest.mark.asyncio
async def test_live_hindsight_retain_recall_reflect():
    """Verify Hindsight Cloud Retain, Recall, and Reflect using official async SDK methods."""
    _require_configured_secrets()
    service = HindsightService()
    smoke_bank_id = f"competitoriq-pytest-smoke-{uuid.uuid4().hex[:8]}"

    try:
        version_res = await service.get_version()
        assert version_res.api_version

        bank = await service.ensure_bank(
            bank_id=smoke_bank_id,
            name="CompetitorIQ Pytest Smoke Bank",
        )
        assert bank.bank_id == smoke_bank_id

        retain_res = await service.retain_memory(
            bank_id=smoke_bank_id,
            content="Smoke verification fact: Hindsight persistent memory tracks historical timelines.",
            context="Stage 1 pytest verification",
            document_id="pytest-smoke-1",
            tags=["pytest-smoke"],
            retain_async=False,
        )
        assert retain_res.success is True
        assert retain_res.items_count >= 1

        recall_res = await service.recall_memories(
            bank_id=smoke_bank_id,
            query="What does Hindsight persistent memory track?",
            tags=["pytest-smoke"],
            tags_match="any",
        )
        assert recall_res.results is not None
        assert len(recall_res.results) >= 1

        reflect_res = await service.reflect_on_memories(
            bank_id=smoke_bank_id,
            query="Summarize what Hindsight tracks based on retained memory.",
            tags=["pytest-smoke"],
            tags_match="any",
            include_facts=True,
        )
        assert isinstance(reflect_res.text, str) and len(reflect_res.text.strip()) > 0
    finally:
        try:
            await service.delete_bank(smoke_bank_id)
        except Exception:
            pass
