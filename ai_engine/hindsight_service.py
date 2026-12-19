"""Official Hindsight Cloud client wrapper using hindsight-client async methods."""

import importlib.metadata
import re
from datetime import datetime
from typing import Any, Dict, List, Literal, Optional, Set

from hindsight_client import Hindsight
from hindsight_client_api.models.bank_profile_response import BankProfileResponse
from hindsight_client_api.models.recall_response import RecallResponse
from hindsight_client_api.models.reflect_response import ReflectResponse
from hindsight_client_api.models.retain_response import RetainResponse
from hindsight_client_api.models.version_response import VersionResponse

from ai_engine.schemas import (
    BankEnsureResult,
    ExtractedCompetitorEvent,
    MemoryRecallOutcome,
    MemoryReflectOutcome,
    MemoryRetainOutcome,
    RecalledMemoryItem,
)
from backend.config import get_settings

DEFAULT_RETAIN_MISSION = (
    "Extract verifiable competitive intelligence facts including product launches, "
    "feature updates, pricing changes, partnerships, research milestones, dates, "
    "and source URLs. Keep factual observations distinct from analytical interpretations."
)

DEFAULT_REFLECT_MISSION = (
    "You are an evidence-grounded competitive intelligence analyst. "
    "Synthesize competitor product launches, pricing changes, partnerships, "
    "research breakthroughs, and strategic developments across time while strictly "
    "distinguishing verified historical facts from strategic interpretations."
)


class HindsightOperationError(Exception):
    """Raised when a Hindsight Cloud API operation fails."""


def _scrub_secret(message: str, secret: str) -> str:
    """Ensure the Hindsight API key never appears in returned error strings."""
    if secret and len(secret) >= 4:
        return message.replace(secret, "***REDACTED***")
    return message


def _is_not_found_error(exc: Exception) -> bool:
    """Return True if an exception represents HTTP 404 Not Found."""
    return getattr(exc, "status", None) == 404 or getattr(exc, "status_code", None) == 404


def _slugify(value: str) -> str:
    """Convert a competitor name into a clean lowercase tag slug."""
    return re.sub(r"[^a-z0-9]+", "-", (value or "").strip().lower()).strip("-") or "unknown"


def build_event_document_id(content_hash: str) -> str:
    """Build a deterministic Hindsight document_id from an announcement's SHA-256 hash."""
    return f"ciq-{content_hash[:32]}"


def format_event_memory_content(event: ExtractedCompetitorEvent) -> str:
    """Render an ExtractedCompetitorEvent with clear fact vs interpretation separation."""
    pub_str = (
        event.published_at.isoformat()
        if event.published_at is not None
        else (event.published_at_raw or "unspecified")
    )
    sections = [
        f"Competitor: {event.competitor_name}",
        f"Announcement Title: {event.announcement_title}",
        f"Event Category: {event.event_category}",
        f"Publication Date: {pub_str}",
        f"Source URL: {event.source_url}",
        f"Canonical URL: {event.canonical_url}",
        "",
        "[VERIFIED FACTS & SOURCE SUMMARY]",
        f"Summary: {event.summary}",
    ]
    if event.key_features_or_changes:
        sections.append("Key Features or Changes:")
        sections.extend(f"- {item}" for item in event.key_features_or_changes)
    if event.verified_facts:
        sections.append("Verified Facts:")
        sections.extend(f"- {fact}" for fact in event.verified_facts)
    if event.prices_or_metrics:
        sections.append("Stated Prices or Metrics:")
        sections.extend(f"- {metric}" for metric in event.prices_or_metrics)
    if event.evidence_quotes:
        sections.append("Supporting Evidence Quotes:")
        sections.extend(f'- "{quote}"' for quote in event.evidence_quotes)

    sections.extend(
        [
            "",
            "[AI ANALYTICAL INTERPRETATION — NOT A CONFIRMED EVENT]",
            f"Business Significance (Interpretation): {event.business_significance}",
            f"Potential Competitive Impact (Hypothesis): {event.potential_competitive_impact}",
            f"Confidence: {event.confidence} ({event.evidence_strength_rationale})",
        ]
    )
    return "\n".join(sections)


class HindsightService:
    """Wrapper over official hindsight-client SDK for Retain, Recall, and Reflect."""

    def __init__(
        self,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        default_bank_id: Optional[str] = None,
    ) -> None:
        settings = get_settings()
        self.base_url = (base_url or settings.hindsight_base_url).rstrip("/")
        self._api_key = api_key if api_key is not None else settings.hindsight_api_key.get_secret_value()
        self.default_bank_id = default_bank_id or settings.hindsight_bank_id

    def _create_client(self) -> Hindsight:
        """Instantiate a fresh Hindsight client without exposing the API key."""
        return Hindsight(
            base_url=self.base_url,
            api_key=self._api_key,
            user_agent="CompetitorIQ/0.1.0",
        )

    async def get_version(self) -> VersionResponse:
        """Check Hindsight Cloud API health and version via monitoring endpoint."""
        client = self._create_client()
        try:
            return await client.aget_version()
        finally:
            await client.aclose()

    async def get_bank_inventory(self, bank_id: Optional[str] = None) -> Dict[str, Any]:
        """Inspect Hindsight Cloud API health, SDK version, and bank inventory safely."""
        target_bank = bank_id or self.default_bank_id
        try:
            sdk_version = importlib.metadata.version("hindsight-client")
        except Exception:
            sdk_version = "unknown"

        result: Dict[str, Any] = {
            "bank_id": target_bank,
            "base_url": self.base_url,
            "sdk_version": sdk_version,
            "connected": False,
            "api_version": None,
            "documents_total": None,
            "documents_total_is_estimate": None,
            "memories_total": None,
            "error": None,
        }
        client = self._create_client()
        try:
            ver = await client.aget_version()
            result["connected"] = True
            result["api_version"] = getattr(ver, "api_version", None)
            try:
                docs = await client.alist_documents(bank_id=target_bank, limit=1)
                result["documents_total"] = getattr(docs, "total", None)
                result["documents_total_is_estimate"] = getattr(
                    docs, "total_is_estimate", None
                )
            except Exception as exc:
                if not _is_not_found_error(exc):
                    result["error"] = _scrub_secret(str(exc), self._api_key)
            try:
                mems = await client.alist_memories(bank_id=target_bank, limit=1)
                result["memories_total"] = getattr(mems, "total", None)
            except Exception as exc:
                if not _is_not_found_error(exc) and not result["error"]:
                    result["error"] = _scrub_secret(str(exc), self._api_key)
        except Exception as exc:
            result["error"] = _scrub_secret(str(exc), self._api_key)
        finally:
            await client.aclose()
        return result

    async def ensure_bank(
        self,
        bank_id: Optional[str] = None,
        name: str = "CompetitorIQ Intelligence Memory",
        reflect_mission: Optional[str] = None,
    ) -> BankProfileResponse:
        """Create or update a Hindsight memory bank asynchronously."""
        target_bank = bank_id or self.default_bank_id
        mission = reflect_mission or DEFAULT_REFLECT_MISSION
        client = self._create_client()
        try:
            return await client.acreate_bank(
                bank_id=target_bank,
                name=name,
                reflect_mission=mission,
            )
        finally:
            await client.aclose()

    async def ensure_persistent_bank(
        self,
        bank_id: Optional[str] = None,
        name: str = "CompetitorIQ Persistent Intelligence Memory",
        retain_mission: Optional[str] = None,
        reflect_mission: Optional[str] = None,
    ) -> BankEnsureResult:
        """Reuse an existing persistent bank if present; create it once if missing."""
        target_bank = bank_id or self.default_bank_id
        client = self._create_client()
        try:
            try:
                await client.aget_bank_config(target_bank)
                return BankEnsureResult(
                    bank_id=target_bank,
                    success=True,
                    existed=True,
                    created=False,
                    reused=True,
                    name=name,
                )
            except Exception as check_exc:
                if not _is_not_found_error(check_exc):
                    return BankEnsureResult(
                        bank_id=target_bank,
                        success=False,
                        error=_scrub_secret(str(check_exc), self._api_key),
                    )

            profile = await client.acreate_bank(
                bank_id=target_bank,
                name=name,
                retain_mission=retain_mission or DEFAULT_RETAIN_MISSION,
                reflect_mission=reflect_mission or DEFAULT_REFLECT_MISSION,
            )
            return BankEnsureResult(
                bank_id=profile.bank_id,
                success=True,
                existed=False,
                created=True,
                reused=False,
                name=profile.name,
            )
        except Exception as exc:
            return BankEnsureResult(
                bank_id=target_bank,
                success=False,
                error=_scrub_secret(str(exc), self._api_key),
            )
        finally:
            await client.aclose()

    async def has_document(
        self,
        document_id: str,
        bank_id: Optional[str] = None,
    ) -> bool:
        """Return True if document_id already exists in the persistent Hindsight bank."""
        target_bank = bank_id or self.default_bank_id
        client = self._create_client()
        try:
            try:
                listing = await client.alist_documents(
                    bank_id=target_bank,
                    q=document_id,
                    limit=20,
                )
            except Exception as exc:
                if _is_not_found_error(exc):
                    return False
                raise HindsightOperationError(
                    f"Failed to check existing documents in Hindsight: "
                    f"{_scrub_secret(str(exc), self._api_key)}"
                ) from exc

            for doc in getattr(listing, "items", None) or []:
                if getattr(doc, "id", None) == document_id:
                    return True
            return False
        finally:
            await client.aclose()

    async def retain_memory(
        self,
        content: str,
        bank_id: Optional[str] = None,
        timestamp: Optional[datetime | str] = None,
        context: Optional[str] = None,
        document_id: Optional[str] = None,
        metadata: Optional[Dict[str, str]] = None,
        entities: Optional[List[Dict[str, str]]] = None,
        tags: Optional[List[str]] = None,
        retain_async: bool = False,
    ) -> RetainResponse:
        """Store an event or observation into Hindsight persistent memory via aretain."""
        target_bank = bank_id or self.default_bank_id
        client = self._create_client()
        try:
            return await client.aretain(
                bank_id=target_bank,
                content=content,
                timestamp=timestamp,
                context=context,
                document_id=document_id,
                metadata=metadata,
                entities=entities,
                tags=tags,
                retain_async=retain_async,
            )
        finally:
            await client.aclose()

    async def retain_competitor_event(
        self,
        event: ExtractedCompetitorEvent,
        bank_id: Optional[str] = None,
        skip_if_exists: bool = True,
        known_document_ids: Optional[Set[str]] = None,
    ) -> MemoryRetainOutcome:
        """Retain an ExtractedCompetitorEvent safely with deduplication and metadata."""
        target_bank = bank_id or self.default_bank_id
        document_id = build_event_document_id(event.content_hash)

        if known_document_ids is not None and document_id in known_document_ids:
            return MemoryRetainOutcome(
                status="skipped_duplicate",
                success=True,
                bank_id=target_bank,
                document_id=document_id,
                items_count=0,
            )

        if skip_if_exists:
            try:
                if await self.has_document(document_id, bank_id=target_bank):
                    if known_document_ids is not None:
                        known_document_ids.add(document_id)
                    return MemoryRetainOutcome(
                        status="skipped_duplicate",
                        success=True,
                        bank_id=target_bank,
                        document_id=document_id,
                        items_count=0,
                    )
            except HindsightOperationError as exc:
                return MemoryRetainOutcome(
                    status="failed",
                    success=False,
                    bank_id=target_bank,
                    document_id=document_id,
                    error=_scrub_secret(str(exc), self._api_key),
                )

        pub_meta = (
            event.published_at.isoformat()
            if event.published_at is not None
            else (event.published_at_raw or "")
        )
        metadata: Dict[str, str] = {
            "competitor": event.competitor_name,
            "event_category": event.event_category,
            "source_url": event.source_url,
            "canonical_url": event.canonical_url,
            "published_at": pub_meta,
            "content_hash": event.content_hash,
            "confidence": event.confidence,
            "extraction_model": event.extraction_model,
        }
        tags = [
            "competitoriq",
            f"competitor:{_slugify(event.competitor_name)}",
            f"category:{event.event_category}",
        ]
        entities = [{"text": event.competitor_name, "type": "ORGANIZATION"}]
        content = format_event_memory_content(event)
        context = (
            f"CompetitorIQ {event.competitor_name} {event.event_category} "
            f"from {event.source_url}"
        )

        client = self._create_client()
        try:
            retain_res = await client.aretain(
                bank_id=target_bank,
                content=content,
                timestamp=event.published_at,
                context=context,
                document_id=document_id,
                metadata=metadata,
                entities=entities,
                tags=tags,
                retain_async=False,
            )
            if not getattr(retain_res, "success", False):
                return MemoryRetainOutcome(
                    status="failed",
                    success=False,
                    bank_id=target_bank,
                    document_id=document_id,
                    items_count=getattr(retain_res, "items_count", 0) or 0,
                    error="Hindsight aretain returned success=False.",
                )

            if known_document_ids is not None:
                known_document_ids.add(document_id)
            return MemoryRetainOutcome(
                status="retained",
                success=True,
                bank_id=retain_res.bank_id,
                document_id=document_id,
                items_count=retain_res.items_count,
            )
        except Exception as exc:
            return MemoryRetainOutcome(
                status="failed",
                success=False,
                bank_id=target_bank,
                document_id=document_id,
                error=_scrub_secret(str(exc), self._api_key),
            )
        finally:
            await client.aclose()

    async def recall_memories(
        self,
        query: str,
        bank_id: Optional[str] = None,
        tags: Optional[List[str]] = None,
        tags_match: Literal["any", "all", "any_strict", "all_strict", "exact"] = "any",
        max_tokens: int = 4096,
        budget: str = "mid",
        include_entities: bool = True,
        include_source_facts: bool = True,
        temporal_window: Optional[Dict[str, Any]] = None,
    ) -> RecallResponse:
        """Retrieve relevant historical memories using Hindsight TEMPR arecall."""
        target_bank = bank_id or self.default_bank_id
        client = self._create_client()
        try:
            call_kwargs: Dict[str, Any] = {
                "bank_id": target_bank,
                "query": query,
                "tags": tags,
                "tags_match": tags_match,
                "max_tokens": max_tokens,
                "budget": budget,
                "include_entities": include_entities,
                "include_source_facts": include_source_facts,
            }
            if temporal_window is not None:
                call_kwargs["temporal_window"] = temporal_window
            return await client.arecall(**call_kwargs)
        finally:
            await client.aclose()

    async def recall_competitor_intelligence(
        self,
        query: str,
        bank_id: Optional[str] = None,
        tags: Optional[List[str]] = None,
        tags_match: Literal["any", "all", "any_strict", "all_strict", "exact"] = "any",
        max_tokens: int = 4096,
        budget: str = "mid",
        temporal_window: Optional[Dict[str, Any]] = None,
    ) -> MemoryRecallOutcome:
        """Recall stored competitive intelligence safely with structured error handling."""
        target_bank = bank_id or self.default_bank_id
        try:
            call_kwargs: Dict[str, Any] = {
                "query": query,
                "bank_id": target_bank,
                "tags": tags,
                "tags_match": tags_match,
                "max_tokens": max_tokens,
                "budget": budget,
            }
            if temporal_window is not None:
                call_kwargs["temporal_window"] = temporal_window
            response = await self.recall_memories(**call_kwargs)
            items: List[RecalledMemoryItem] = []
            for entry in getattr(response, "results", None) or []:
                occ = getattr(entry, "occurred_start", None)
                ment = getattr(entry, "mentioned_at", None)
                items.append(
                    RecalledMemoryItem(
                        id=getattr(entry, "id", None),
                        text=getattr(entry, "text", ""),
                        type=getattr(entry, "type", None),
                        context=getattr(entry, "context", None),
                        document_id=getattr(entry, "document_id", None),
                        metadata=getattr(entry, "metadata", None),
                        tags=list(getattr(entry, "tags", None) or []),
                        occurred_start=occ.isoformat() if hasattr(occ, "isoformat") else (str(occ) if occ else None),
                        mentioned_at=ment.isoformat() if hasattr(ment, "isoformat") else (str(ment) if ment else None),
                    )
                )
            return MemoryRecallOutcome(
                success=True,
                bank_id=target_bank,
                query=query,
                count=len(items),
                results=items,
            )
        except Exception as exc:
            return MemoryRecallOutcome(
                success=False,
                bank_id=target_bank,
                query=query,
                error=_scrub_secret(str(exc), self._api_key),
            )

    async def reflect_on_memories(
        self,
        query: str,
        bank_id: Optional[str] = None,
        context: Optional[str] = None,
        tags: Optional[List[str]] = None,
        tags_match: Literal["any", "all", "any_strict", "all_strict", "exact"] = "any",
        budget: str = "low",
        include_facts: bool = True,
        response_schema: Optional[Dict[str, Any]] = None,
    ) -> ReflectResponse:
        """Synthesize longitudinal intelligence across retained memories via areflect."""
        target_bank = bank_id or self.default_bank_id
        client = self._create_client()
        try:
            return await client.areflect(
                bank_id=target_bank,
                query=query,
                context=context,
                tags=tags,
                tags_match=tags_match,
                budget=budget,
                include_facts=include_facts,
                response_schema=response_schema,
            )
        finally:
            await client.aclose()

    async def reflect_competitor_strategy(
        self,
        query: str,
        bank_id: Optional[str] = None,
        context: Optional[str] = None,
        tags: Optional[List[str]] = None,
        tags_match: Literal["any", "all", "any_strict", "all_strict", "exact"] = "any",
        budget: str = "low",
        response_schema: Optional[Dict[str, Any]] = None,
    ) -> MemoryReflectOutcome:
        """Synthesize strategic competitive patterns across retained Hindsight memories."""
        target_bank = bank_id or self.default_bank_id
        try:
            response = await self.reflect_on_memories(
                query=query,
                bank_id=target_bank,
                context=context,
                tags=tags,
                tags_match=tags_match,
                budget=budget,
                include_facts=True,
                response_schema=response_schema,
            )
            based_on = getattr(response, "based_on", None)
            memories = list(getattr(based_on, "memories", None) or []) if based_on else []
            mem_texts = [getattr(m, "text", str(m)) for m in memories]
            mem_items: List[RecalledMemoryItem] = []
            for m in memories:
                occ = getattr(m, "occurred_start", None)
                ment = getattr(m, "mentioned_at", None)
                mem_items.append(
                    RecalledMemoryItem(
                        id=getattr(m, "id", None),
                        text=getattr(m, "text", str(m)),
                        type=getattr(m, "type", None),
                        context=getattr(m, "context", None),
                        document_id=getattr(m, "document_id", None),
                        metadata=getattr(m, "metadata", None),
                        tags=list(getattr(m, "tags", None) or []),
                        occurred_start=(
                            occ.isoformat() if hasattr(occ, "isoformat") else (str(occ) if occ else None)
                        ),
                        mentioned_at=(
                            ment.isoformat() if hasattr(ment, "isoformat") else (str(ment) if ment else None)
                        ),
                    )
                )
            return MemoryReflectOutcome(
                success=True,
                bank_id=target_bank,
                query=query,
                text=getattr(response, "text", "") or "",
                based_on_count=len(memories),
                based_on_memories=mem_texts,
                based_on_items=mem_items,
                structured_output=getattr(response, "structured_output", None),
            )
        except Exception as exc:
            return MemoryReflectOutcome(
                success=False,
                bank_id=target_bank,
                query=query,
                error=_scrub_secret(str(exc), self._api_key),
            )

    async def delete_bank(self, bank_id: str) -> None:
        """Delete a memory bank (intended ONLY for temporary smoke-test cleanup)."""
        client = self._create_client()
        try:
            await client.adelete_bank(bank_id=bank_id)
        finally:
            await client.aclose()
