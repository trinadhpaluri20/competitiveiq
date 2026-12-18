"""Stage 3 live integration tests for real Groq extraction and Hindsight operations."""

import uuid
from datetime import datetime, timezone

import pytest

from ai_engine.groq_client import GroqService
from ai_engine.hindsight_service import HindsightService
from ai_engine.orchestrator import CompetitorIntelligenceOrchestrator
from backend.config import get_settings
from data_collector.models import CollectedItem
from data_collector.normalizer import compute_content_hash


def _require_live_ai_secrets():
    """Skip live AI tests until GROQ_API_KEY and HINDSIGHT_API_KEY are configured."""
    get_settings.cache_clear()
    settings = get_settings()
    missing = [
        name
        for name in ("GROQ_API_KEY", "HINDSIGHT_API_KEY")
        if name in settings.missing_required_secrets()
    ]
    if missing:
        pytest.skip(f"Missing live credentials in backend/.env: {', '.join(missing)}")
    return settings


@pytest.mark.asyncio
async def test_live_groq_structured_event_extraction():
    """Verify real Groq extraction produces valid source-grounded intelligence."""
    _require_live_ai_secrets()
    title = "Advancing frontier cyber defense with Gemini Titanium"
    content = (
        "On December 16, 2026, Google DeepMind announced Gemini Titanium, "
        "a frontier cybersecurity model designed for cyber defense workflows "
        "including vulnerability discovery and remediation."
    )
    url = "https://deepmind.google/blog/advancing-frontier-cyber-defense-with-gemini-titanium/"
    pub = datetime(2026, 12, 16, 16, 0, 35, tzinfo=timezone.utc)
    item = CollectedItem(
        competitor_name="Google / Google DeepMind",
        source_name="Google DeepMind Blog RSS",
        source_type="rss",
        source_url=url,
        canonical_url=url.rstrip("/"),
        title=title,
        content=content,
        published_at=pub,
        published_at_raw=pub.isoformat(),
        content_hash=compute_content_hash(title, content),
    )

    groq = GroqService()
    event = await groq.extract_competitor_event(item)
    assert event.competitor_name == "Google / Google DeepMind"
    assert event.source_url == url
    assert event.published_at == pub
    assert event.is_relevant is True
    assert event.event_category in ("product_launch", "research_development", "feature_update")
    assert event.prices_or_metrics == []
    assert len(event.verified_facts) >= 1
    assert len(event.evidence_quotes) >= 1


@pytest.mark.asyncio
async def test_live_hindsight_bank_reuse_retain_dedup_recall_reflect_and_orchestrator():
    """Verify real Hindsight bank create/reuse, Retain, dedup, Recall, and Reflect via Orchestrator."""
    _require_live_ai_secrets()
    temp_bank_id = f"competitoriq-stage3-test-{uuid.uuid4().hex[:8]}"
    hindsight = HindsightService()
    orchestrator = CompetitorIntelligenceOrchestrator(
        groq_service=GroqService(),
        hindsight_service=hindsight,
        bank_id=temp_bank_id,
    )

    title = "Advancing the Model Hardware Standard with Arm"
    content = (
        "On December 16, 2026, Anthropic announced a collaboration with Arm to "
        "establish the Model Hardware Standard for robotics and tool-use agents."
    )
    url = "https://www.anthropic.com/news/model-hardware-standard-arm"
    pub = datetime(2026, 12, 16, 0, 0, tzinfo=timezone.utc)
    item = CollectedItem(
        competitor_name="Anthropic",
        source_name="Anthropic News",
        source_type="webpage",
        source_url=url,
        canonical_url=url,
        title=title,
        content=content,
        published_at=pub,
        published_at_raw=pub.isoformat(),
        content_hash=compute_content_hash(title, content),
    )

    try:
        # 1. Bank creation on first ensure, reuse on second ensure
        first_bank = await hindsight.ensure_persistent_bank(bank_id=temp_bank_id)
        assert first_bank.success is True
        assert first_bank.created is True

        second_bank = await hindsight.ensure_persistent_bank(bank_id=temp_bank_id)
        assert second_bank.success is True
        assert second_bank.reused is True
        assert second_bank.created is False

        # 2. Orchestrator first run: extracts via Groq and retains in Hindsight
        res1 = await orchestrator.process_items([item], bank_id=temp_bank_id)
        assert res1.bank_status.success is True
        assert res1.extracted_count == 1
        assert res1.retained_count == 1
        assert res1.retain_failures == 0
        assert res1.processed_items[0].status == "retained"

        # 3. Duplicate prevention on second orchestrator instance (tests remote alist_documents check)
        fresh_orchestrator = CompetitorIntelligenceOrchestrator(
            groq_service=GroqService(),
            hindsight_service=hindsight,
            bank_id=temp_bank_id,
        )
        res2 = await fresh_orchestrator.process_items([item], bank_id=temp_bank_id)
        assert res2.retained_count == 0
        assert res2.duplicates_skipped == 1
        assert res2.processed_items[0].status == "skipped_duplicate"

        # 4. Live Recall
        recall_res = await orchestrator.recall_intelligence(
            "What partnership did Anthropic announce with Arm?",
            bank_id=temp_bank_id,
        )
        assert recall_res.success is True
        assert recall_res.count >= 1

        # 5. Live Reflect
        reflect_res = await orchestrator.reflect_strategy(
            "Summarize Anthropic's Model Hardware Standard collaboration with Arm.",
            bank_id=temp_bank_id,
        )
        assert reflect_res.success is True
        assert len(reflect_res.text.strip()) > 0
        assert reflect_res.based_on_count >= 1
    finally:
        try:
            await hindsight.delete_bank(temp_bank_id)
        except Exception:
            pass
