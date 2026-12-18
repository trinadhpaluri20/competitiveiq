"""Stage 3 mocked unit tests for Groq extraction, Hindsight operations, and Orchestrator."""

import json
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from ai_engine.groq_client import GroqExtractionError, GroqService, parse_groq_json_payload
from ai_engine.hindsight_service import (
    HindsightService,
    build_event_document_id,
    format_event_memory_content,
)
from ai_engine.orchestrator import CompetitorIntelligenceOrchestrator
from ai_engine.schemas import (
    EVENT_CATEGORIES,
    BankEnsureResult,
    ExtractedCompetitorEvent,
    MemoryRetainOutcome,
    normalize_event_category,
)
from data_collector.models import CollectedItem
from data_collector.normalizer import compute_content_hash


def _sample_collected_item(
    competitor: str = "Anthropic",
    title: str = "Advancing the Model Hardware Standard with Arm",
    content: str = "Anthropic announced a partnership with Arm on December 16, 2026 to define hardware standards for robotics and tool-use agents.",
    url: str = "https://www.anthropic.com/news/model-hardware-standard-arm",
    published_at: datetime | None = datetime(2026, 12, 16, 0, 0, tzinfo=timezone.utc),
) -> CollectedItem:
    return CollectedItem(
        competitor_name=competitor,
        source_name=f"{competitor} News",
        source_type="webpage",
        source_url=url,
        canonical_url=url.rstrip("/"),
        title=title,
        content=content,
        published_at=published_at,
        published_at_raw=published_at.isoformat() if published_at else None,
        content_hash=compute_content_hash(title, content),
    )


def _valid_groq_dict(**overrides) -> dict:
    payload = {
        "competitor_name": "Anthropic",
        "announcement_title": "Advancing the Model Hardware Standard with Arm",
        "summary": "Anthropic partnered with Arm to define a Model Hardware Standard for robotics and tool-use agents.",
        "event_category": "partnership",
        "is_relevant": True,
        "key_features_or_changes": ["Partnership with Arm", "Model Hardware Standard"],
        "verified_facts": ["Anthropic announced a partnership with Arm on December 16, 2026."],
        "evidence_quotes": ["Anthropic announced a partnership with Arm to define hardware standards."],
        "prices_or_metrics": [],
        "business_significance": "Signals strategic alignment with chip IP providers for agentic hardware.",
        "potential_competitive_impact": "Could strengthen ecosystem adoption across edge robotics deployments.",
        "confidence": "high",
        "evidence_strength_rationale": "Official announcement explicitly confirms the partnership and objective.",
    }
    payload.update(overrides)
    return payload


class _Fake404Error(Exception):
    status = 404


class _Fake503Error(Exception):
    status = 503


# ---------------------------------------------------------------------------
# 1. Groq Response Parsing, Validation & Classification
# ---------------------------------------------------------------------------


def test_parse_groq_json_payload_handles_think_tags_and_fences():
    raw = (
        "<think>analyzing event...</think>\n```json\n"
        + json.dumps(_valid_groq_dict(event_category="Product Launch"))
        + "\n```"
    )
    parsed = parse_groq_json_payload(raw)
    assert parsed.event_category == "product_launch"
    assert parsed.confidence == "high"
    assert parsed.prices_or_metrics == []


def test_event_category_classification_covers_all_eight_categories():
    for cat in EVENT_CATEGORIES:
        assert normalize_event_category(cat) == cat
        assert normalize_event_category(cat.replace("_", " ").title()) == cat

    with pytest.raises(ValueError):
        normalize_event_category("unknown_category")


def test_parse_groq_json_payload_rejects_missing_and_malformed_fields():
    with pytest.raises(GroqExtractionError):
        parse_groq_json_payload("")

    with pytest.raises(GroqExtractionError):
        parse_groq_json_payload("{not valid json")

    with pytest.raises(GroqExtractionError):
        parse_groq_json_payload('["not", "an", "object"]')

    missing_summary = _valid_groq_dict()
    del missing_summary["summary"]
    with pytest.raises(GroqExtractionError):
        parse_groq_json_payload(json.dumps(missing_summary))

    bad_category = _valid_groq_dict(event_category="rumor")
    with pytest.raises(GroqExtractionError):
        parse_groq_json_payload(json.dumps(bad_category))


@pytest.mark.asyncio
async def test_groq_service_extracts_and_anchors_source_metadata():
    item = _sample_collected_item()
    # Even if LLM output alters competitor_name or title, source-grounded fields stay anchored.
    llm_json = json.dumps(_valid_groq_dict(competitor_name="Anthropic PBC", event_category="partnership"))

    fake_client = MagicMock()
    fake_client.chat.completions.create = AsyncMock(
        return_value=SimpleNamespace(
            model="qwen/qwen3.8-27b",
            choices=[SimpleNamespace(message=SimpleNamespace(content=llm_json))],
        )
    )
    fake_client.close = AsyncMock()

    svc = GroqService(api_key="gsk_secret_test_value", model="qwen/qwen3.8-27b")
    svc._create_client = MagicMock(return_value=fake_client)

    event = await svc.extract_competitor_event(item)
    assert event.competitor_name == item.competitor_name
    assert event.announcement_title == item.title
    assert event.source_url == item.source_url
    assert event.canonical_url == item.canonical_url
    assert event.published_at == item.published_at
    assert event.content_hash == item.content_hash
    assert event.event_category == "partnership"
    assert event.extraction_model == "qwen/qwen3.8-27b"
    fake_client.close.assert_awaited_once()


@pytest.mark.asyncio
async def test_groq_service_scrubs_secrets_on_api_failure():
    item = _sample_collected_item()
    fake_client = MagicMock()
    fake_client.chat.completions.create = AsyncMock(
        side_effect=RuntimeError("Upstream failed with key gsk_super_secret_1234")
    )
    fake_client.close = AsyncMock()

    svc = GroqService(api_key="gsk_super_secret_1234", model="qwen/qwen3.8-27b")
    svc._create_client = MagicMock(return_value=fake_client)

    with pytest.raises(GroqExtractionError) as exc_info:
        await svc.extract_competitor_event(item)

    assert "gsk_super_secret_1234" not in str(exc_info.value)
    assert "***REDACTED***" in str(exc_info.value)
    fake_client.close.assert_awaited_once()


# ---------------------------------------------------------------------------
# 2. Hindsight Bank Creation/Reuse, Retain, Dedup, Recall, Reflect & Failures
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_hindsight_ensure_persistent_bank_creates_when_missing_and_reuses_when_present():
    # Case A: Bank does not exist (404) -> created once
    client_create = MagicMock()
    client_create.aget_bank_config = AsyncMock(side_effect=_Fake404Error("Not Found"))
    client_create.acreate_bank = AsyncMock(
        return_value=SimpleNamespace(bank_id="competitoriq-intel", name="CompetitorIQ Persistent")
    )
    client_create.aclose = AsyncMock()

    svc = HindsightService(
        base_url="https://api.hindsight.vectorize.io",
        api_key="hs_secret_1234",
        default_bank_id="competitoriq-intel",
    )
    svc._create_client = MagicMock(return_value=client_create)

    res_create = await svc.ensure_persistent_bank()
    assert res_create.success is True
    assert res_create.created is True
    assert res_create.reused is False
    client_create.acreate_bank.assert_awaited_once()

    # Case B: Bank already exists -> reused without calling acreate_bank
    client_reuse = MagicMock()
    client_reuse.aget_bank_config = AsyncMock(return_value={"bank_id": "competitoriq-intel", "config": {}})
    client_reuse.acreate_bank = AsyncMock()
    client_reuse.aclose = AsyncMock()
    svc._create_client = MagicMock(return_value=client_reuse)

    res_reuse = await svc.ensure_persistent_bank()
    assert res_reuse.success is True
    assert res_reuse.reused is True
    assert res_reuse.created is False
    client_reuse.acreate_bank.assert_not_called()

    # Case C: Server error -> returns success=False honestly
    client_err = MagicMock()
    client_err.aget_bank_config = AsyncMock(side_effect=_Fake503Error("Service unavailable hs_secret_1234"))
    client_err.aclose = AsyncMock()
    svc._create_client = MagicMock(return_value=client_err)

    res_err = await svc.ensure_persistent_bank()
    assert res_err.success is False
    assert "hs_secret_1234" not in (res_err.error or "")
    assert "***REDACTED***" in (res_err.error or "")


@pytest.mark.asyncio
async def test_hindsight_retain_prevents_duplicates_and_includes_metadata():
    item = _sample_collected_item()
    event = ExtractedCompetitorEvent(
        competitor_name=item.competitor_name,
        announcement_title=item.title,
        source_url=item.source_url,
        canonical_url=item.canonical_url,
        published_at=item.published_at,
        published_at_raw=item.published_at_raw,
        content_hash=item.content_hash,
        summary="Partnership with Arm.",
        event_category="partnership",
        is_relevant=True,
        key_features_or_changes=["Model Hardware Standard"],
        verified_facts=["Partnered with Arm."],
        evidence_quotes=["Anthropic announced a partnership with Arm"],
        prices_or_metrics=[],
        business_significance="Hardware alignment.",
        potential_competitive_impact="Potential robotics ecosystem leverage.",
        confidence="high",
        evidence_strength_rationale="Direct statement.",
        extraction_model="qwen/qwen3.8-27b",
    )
    expected_doc_id = build_event_document_id(event.content_hash)

    # First retain: document not in bank yet -> retained
    client_retain = MagicMock()
    client_retain.alist_documents = AsyncMock(return_value=SimpleNamespace(items=[]))
    client_retain.aretain = AsyncMock(
        return_value=SimpleNamespace(success=True, bank_id="competitoriq-intel", items_count=1)
    )
    client_retain.aclose = AsyncMock()

    svc = HindsightService(api_key="hs_secret_1234", default_bank_id="competitoriq-intel")
    svc._create_client = MagicMock(return_value=client_retain)

    outcome1 = await svc.retain_competitor_event(event)
    assert outcome1.status == "retained"
    assert outcome1.success is True
    assert outcome1.document_id == expected_doc_id
    retain_kwargs = client_retain.aretain.call_args.kwargs
    assert retain_kwargs["metadata"]["source_url"] == item.source_url
    assert retain_kwargs["metadata"]["published_at"] == item.published_at.isoformat()
    assert retain_kwargs["document_id"] == expected_doc_id
    assert "[AI ANALYTICAL INTERPRETATION" in format_event_memory_content(event)

    # Second retain: alist_documents finds existing document -> skipped_duplicate, no aretain
    client_dup = MagicMock()
    client_dup.alist_documents = AsyncMock(
        return_value=SimpleNamespace(items=[SimpleNamespace(id=expected_doc_id)])
    )
    client_dup.aretain = AsyncMock()
    client_dup.aclose = AsyncMock()
    svc._create_client = MagicMock(return_value=client_dup)

    outcome2 = await svc.retain_competitor_event(event)
    assert outcome2.status == "skipped_duplicate"
    assert outcome2.success is True
    client_dup.aretain.assert_not_called()


@pytest.mark.asyncio
async def test_hindsight_recall_reflect_and_failure_handling():
    svc = HindsightService(api_key="hs_secret_1234", default_bank_id="competitoriq-intel")

    # Recall success
    client_recall = MagicMock()
    client_recall.arecall = AsyncMock(
        return_value=SimpleNamespace(
            results=[
                SimpleNamespace(
                    id="m1",
                    text="Anthropic partnered with Arm.",
                    type="world",
                    context="CompetitorIQ",
                    document_id="ciq-123",
                    metadata={"source_url": "https://www.anthropic.com/news/model-hardware-standard-arm"},
                    tags=["competitoriq"],
                    occurred_start=datetime(2026, 12, 16, tzinfo=timezone.utc),
                    mentioned_at=None,
                )
            ]
        )
    )
    client_recall.aclose = AsyncMock()
    svc._create_client = MagicMock(return_value=client_recall)

    rec = await svc.recall_competitor_intelligence("Anthropic Arm partnership")
    assert rec.success is True
    assert rec.count == 1
    assert rec.results[0].document_id == "ciq-123"

    # Reflect failure -> success=False with scrubbed secret
    client_ref_err = MagicMock()
    client_ref_err.areflect = AsyncMock(
        side_effect=RuntimeError("Network timeout using hs_secret_1234")
    )
    client_ref_err.aclose = AsyncMock()
    svc._create_client = MagicMock(return_value=client_ref_err)

    ref = await svc.reflect_competitor_strategy("Analyze strategy")
    assert ref.success is False
    assert "hs_secret_1234" not in (ref.error or "")
    assert "***REDACTED***" in (ref.error or "")


# ---------------------------------------------------------------------------
# 3. Orchestrator Workflow (Valid, Duplicate, Irrelevant, Failure Isolation)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_orchestrator_workflow_routes_valid_duplicate_irrelevant_and_failures():
    item_valid = _sample_collected_item(
        competitor="OpenAI",
        title="Introducing GPT-6.3 Astra",
        content="OpenAI released GPT-6.3 Astra for software engineering and audio intelligence.",
        url="https://openai.com/index/introducing-gpt-6-3-astra",
    )
    item_dup = item_valid.model_copy()
    item_irrelevant = _sample_collected_item(
        competitor="OpenAI",
        title="Cookie Notice",
        content="Manage your cookie preferences on this site.",
        url="https://openai.com/cookies",
    )
    item_bad_groq = _sample_collected_item(
        competitor="Google / Google DeepMind",
        title="Gemini Titanium Cyber Defense",
        content="Google DeepMind introduced Gemini Titanium for cyber defense.",
        url="https://deepmind.google/blog/advancing-frontier-cyber-defense-with-gemini-titanium",
    )
    item_empty = _sample_collected_item(
        competitor="Anthropic",
        title="",
        content="",
        url="https://www.anthropic.com/news/empty",
    )

    mock_groq = MagicMock(spec=GroqService)

    async def fake_extract(item: CollectedItem) -> ExtractedCompetitorEvent:
        if item.canonical_url == item_valid.canonical_url:
            return ExtractedCompetitorEvent(
                competitor_name=item.competitor_name,
                announcement_title=item.title,
                source_url=item.source_url,
                canonical_url=item.canonical_url,
                published_at=item.published_at,
                published_at_raw=item.published_at_raw,
                content_hash=item.content_hash,
                summary="OpenAI launched GPT-6.3 Astra.",
                event_category="product_launch",
                is_relevant=True,
                key_features_or_changes=["Software engineering", "Audio intelligence"],
                verified_facts=["OpenAI released GPT-6.3 Astra."],
                evidence_quotes=["OpenAI released GPT-6.3 Astra"],
                prices_or_metrics=[],
                business_significance="Flagship model upgrade.",
                potential_competitive_impact="May raise the capability bar in coding and multimodal tasks.",
                confidence="high",
                evidence_strength_rationale="Explicit launch statement.",
                extraction_model="qwen/qwen3.8-27b",
            )
        if item.canonical_url == item_irrelevant.canonical_url:
            return ExtractedCompetitorEvent(
                competitor_name=item.competitor_name,
                announcement_title=item.title,
                source_url=item.source_url,
                canonical_url=item.canonical_url,
                published_at=item.published_at,
                published_at_raw=item.published_at_raw,
                content_hash=item.content_hash,
                summary="Cookie preferences notice.",
                event_category="other",
                is_relevant=False,
                business_significance="Non-strategic legal banner.",
                potential_competitive_impact="None.",
                confidence="low",
                evidence_strength_rationale="Boilerplate cookie text.",
                extraction_model="qwen/qwen3.8-27b",
            )
        raise GroqExtractionError("Simulated Groq API error")

    mock_groq.extract_competitor_event = AsyncMock(side_effect=fake_extract)

    mock_hindsight = MagicMock(spec=HindsightService)
    mock_hindsight.default_bank_id = "competitoriq-intel"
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
    mock_hindsight.retain_competitor_event = AsyncMock(
        return_value=MemoryRetainOutcome(
            status="retained",
            success=True,
            bank_id="competitoriq-intel",
            document_id=build_event_document_id(item_valid.content_hash),
            items_count=1,
        )
    )

    orchestrator = CompetitorIntelligenceOrchestrator(
        groq_service=mock_groq,
        hindsight_service=mock_hindsight,
    )
    result = await orchestrator.process_items(
        [item_valid, item_dup, item_irrelevant, item_bad_groq, item_empty]
    )

    assert result.total_received == 5
    assert result.retained_count == 1
    assert result.duplicates_skipped == 1
    assert result.irrelevant_skipped == 1
    assert result.extraction_failures == 1
    assert result.validation_failures == 1
    assert result.retain_failures == 0
    assert result.extracted_count == 2  # valid + irrelevant both extracted, only valid retained
    assert [p.status for p in result.processed_items] == [
        "retained",
        "skipped_duplicate",
        "skipped_irrelevant",
        "extraction_failed",
        "validation_failed",
    ]
    # Irrelevant item was NOT retained into Hindsight
    mock_hindsight.retain_competitor_event.assert_awaited_once()


@pytest.mark.asyncio
async def test_orchestrator_records_retain_failure_when_hindsight_bank_unavailable():
    item = _sample_collected_item()
    mock_groq = MagicMock(spec=GroqService)
    mock_groq.extract_competitor_event = AsyncMock(
        return_value=ExtractedCompetitorEvent(
            competitor_name=item.competitor_name,
            announcement_title=item.title,
            source_url=item.source_url,
            canonical_url=item.canonical_url,
            published_at=item.published_at,
            published_at_raw=item.published_at_raw,
            content_hash=item.content_hash,
            summary="Anthropic partnered with Arm.",
            event_category="partnership",
            is_relevant=True,
            business_significance="Hardware alignment.",
            potential_competitive_impact="Potential ecosystem adoption.",
            confidence="high",
            evidence_strength_rationale="Direct announcement.",
            extraction_model="qwen/qwen3.8-27b",
        )
    )
    mock_hindsight = MagicMock(spec=HindsightService)
    mock_hindsight.default_bank_id = "competitoriq-intel"
    mock_hindsight.ensure_persistent_bank = AsyncMock(
        return_value=BankEnsureResult(
            bank_id="competitoriq-intel",
            success=False,
            error="Connection refused",
        )
    )

    orchestrator = CompetitorIntelligenceOrchestrator(
        groq_service=mock_groq,
        hindsight_service=mock_hindsight,
    )
    result = await orchestrator.process_items([item])
    assert result.bank_status.success is False
    assert result.extracted_count == 1
    assert result.retained_count == 0
    assert result.retain_failures == 1
    assert result.processed_items[0].status == "retain_failed"
    assert result.processed_items[0].retain_outcome.success is False
