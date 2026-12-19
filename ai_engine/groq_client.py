"""Official Groq SDK client wrapper with rate-limit pacing and controlled retries."""

import asyncio
import json
import logging
import random
import re
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Dict, Mapping, Optional, Tuple, Type, TypeVar

from groq import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AsyncGroq,
    BadRequestError,
    GroqError,
    RateLimitError,
)
from pydantic import BaseModel, ValidationError

from ai_engine.schemas import (
    GROQ_EXTRACTION_JSON_SCHEMA,
    ExtractedCompetitorEvent,
    GroqExtractionPayload,
)
from backend.config import get_settings
from data_collector.models import CollectedItem

logger = logging.getLogger(__name__)

_MAX_INPUT_CHARS = 8000
_THINK_TAG_RE = re.compile(r"<think>.*?</think>", flags=re.DOTALL | re.IGNORECASE)
_CODE_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", flags=re.IGNORECASE)
_DURATION_TOKEN_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(ms|h|m|s)", flags=re.IGNORECASE)
_MESSAGE_RETRY_IN_RE = re.compile(
    r"try again in\s+((?:\d+(?:\.\d+)?\s*(?:h|m|s|ms)\s*)+)",
    flags=re.IGNORECASE,
)

_EXTRACTION_SYSTEM_PROMPT = """You are a rigorous competitive-intelligence extraction analyst.
Extract structured intelligence strictly from the provided official announcement text.

Strict accuracy rules:
1. Never invent facts, product names, prices, dates, metrics, benchmarks, or URLs.
2. Put ONLY explicitly stated facts in `summary`, `key_features_or_changes`, `verified_facts`, `evidence_quotes`, and `prices_or_metrics`. Leave `prices_or_metrics` empty (`[]`) if no explicit prices or metrics appear in the text.
3. Put verbatim supporting sentences/phrases from the source text in `evidence_quotes`.
4. Clearly separate verified facts from AI interpretation:
   - `business_significance` must explain analytical business significance as interpretation, grounded in the stated facts.
   - `potential_competitive_impact` must be framed cautiously as potential strategic impact / hypothesis, NEVER as a confirmed future event or guaranteed outcome.
5. Classify `event_category` as exactly one of:
   - product_launch
   - feature_update
   - pricing_change
   - partnership
   - research_development
   - hiring
   - business_strategy
   - other
6. Set `is_relevant` to false ONLY if the text is boilerplate, navigation/error text, or contains no substantive company announcement.
7. Keep output concise so the full JSON completes cleanly: write 1-2 concise sentences for `summary`, `business_significance`, `potential_competitive_impact`, and `evidence_strength_rationale`, and include at most 4 concise items per array.
8. Respond ONLY with a single valid JSON object matching the required output schema."""


class GroqExtractionError(Exception):
    """Raised when Groq API call fails or returns malformed/invalid structured output."""


class GroqRateLimitError(GroqExtractionError):
    """Raised when Groq rejects requests with HTTP 429 rate limits after bounded retries."""

    def __init__(
        self,
        message: str,
        retry_after_seconds: Optional[float] = None,
        is_daily_limit: bool = False,
    ) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds
        self.is_daily_limit = is_daily_limit


def _scrub_secret(message: str, secret: str) -> str:
    """Ensure the Groq API key never leaks into exception strings."""
    if secret and len(secret) >= 4:
        return message.replace(secret, "***REDACTED***")
    return message


def parse_groq_duration_seconds(raw: Optional[str]) -> Optional[float]:
    """Parse HTTP Retry-After or Groq Go-style reset durations ('449ms', '4.29s', '1m5s', '10h48m0s')."""
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None

    try:
        numeric = float(text)
        return max(0.0, numeric)
    except ValueError:
        pass

    matches = _DURATION_TOKEN_RE.findall(text)
    if matches:
        total = 0.0
        for num_str, unit in matches:
            val = float(num_str)
            u = unit.lower()
            if u == "ms":
                total += val / 1000.0
            elif u == "s":
                total += val
            elif u == "m":
                total += val * 60.0
            elif u == "h":
                total += val * 3600.0
        return max(0.0, total)

    try:
        dt = parsedate_to_datetime(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        delta = (dt - datetime.now(timezone.utc)).total_seconds()
        return max(0.0, delta)
    except (TypeError, ValueError):
        return None


def extract_rate_limit_hint(
    headers: Optional[Mapping[str, str]],
    error_message: str = "",
) -> Tuple[Optional[float], bool]:
    """Extract (wait_seconds_hint, is_daily_limit) cleanly from Groq 429 headers or body."""
    norm: Dict[str, str] = {}
    if headers:
        norm = {str(k).lower(): str(v) for k, v in headers.items()}

    retry_after = parse_groq_duration_seconds(norm.get("retry-after"))
    rem_req = norm.get("x-ratelimit-remaining-requests")
    reset_req = parse_groq_duration_seconds(norm.get("x-ratelimit-reset-requests"))
    reset_tok = parse_groq_duration_seconds(norm.get("x-ratelimit-reset-tokens"))

    is_daily = False
    lowered_msg = (error_message or "").lower()
    if (
        (rem_req is not None and rem_req.strip() == "0")
        or "requests per day" in lowered_msg
        or "(rpd)" in lowered_msg
        or "daily quota" in lowered_msg
    ):
        is_daily = True
        if retry_after is None and reset_req is not None:
            retry_after = reset_req

    if retry_after is not None:
        return retry_after, is_daily

    if reset_tok is not None:
        return reset_tok, is_daily

    msg_match = _MESSAGE_RETRY_IN_RE.search(error_message or "")
    if msg_match:
        compact_dur = "".join(msg_match.group(1).split())
        return parse_groq_duration_seconds(compact_dur), is_daily

    return None, is_daily


class GroqRateLimiter:
    """Async per-process pacing and cooldown coordinator across Groq extraction calls."""

    def __init__(self, min_interval_seconds: float = 0.0) -> None:
        self.min_interval_seconds = max(0.0, float(min_interval_seconds))
        self._last_request_monotonic: Optional[float] = None
        self._cooldown_until_monotonic: float = 0.0
        self._lock: Optional[asyncio.Lock] = None
        self._lock_loop: Optional[asyncio.AbstractEventLoop] = None

    def _get_lock(self) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        if self._lock is None or self._lock_loop is not loop:
            self._lock = asyncio.Lock()
            self._lock_loop = loop
        return self._lock

    def reset(self) -> None:
        """Reset recorded timestamps and cooldown state cleanly."""
        self._last_request_monotonic = None
        self._cooldown_until_monotonic = 0.0

    def record_cooldown(self, delay_seconds: float) -> None:
        """Push shared cooldown forward after receiving an upstream 429 rate-limit signal."""
        if delay_seconds > 0:
            until = time.monotonic() + delay_seconds
            if until > self._cooldown_until_monotonic:
                self._cooldown_until_monotonic = until

    async def wait_turn(self) -> float:
        """Space calls cleanly according to min_interval_seconds and any active 429 cooldown."""
        lock = self._get_lock()
        async with lock:
            now = time.monotonic()
            target = self._cooldown_until_monotonic
            if self._last_request_monotonic is not None and self.min_interval_seconds > 0:
                target = max(target, self._last_request_monotonic + self.min_interval_seconds)

            waited = 0.0
            if target > now:
                waited = target - now
                logger.debug("GroqRateLimiter pacing sleep: %.2fs", waited)
                await asyncio.sleep(waited)

            self._cooldown_until_monotonic = 0.0
            self._last_request_monotonic = time.monotonic()
            return waited


_SHARED_RATE_LIMITER: Optional[GroqRateLimiter] = None


def get_shared_groq_rate_limiter() -> GroqRateLimiter:
    """Return process-wide shared GroqRateLimiter configured from Settings."""
    global _SHARED_RATE_LIMITER
    configured_interval = get_settings().groq_min_request_interval_seconds
    if (
        _SHARED_RATE_LIMITER is None
        or _SHARED_RATE_LIMITER.min_interval_seconds != configured_interval
    ):
        _SHARED_RATE_LIMITER = GroqRateLimiter(min_interval_seconds=configured_interval)
    return _SHARED_RATE_LIMITER


_ModelT = TypeVar("_ModelT", bound=BaseModel)


def parse_groq_json_model(raw_text: str, model_cls: Type[_ModelT]) -> _ModelT:
    """Parse raw JSON text (stripping <think> tags/fences) and validate with a Pydantic model."""
    if not raw_text or not raw_text.strip():
        raise GroqExtractionError("Groq returned an empty response.")

    cleaned = _THINK_TAG_RE.sub("", raw_text).strip()
    cleaned = _CODE_FENCE_RE.sub("", cleaned).strip()

    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if not match:
            raise GroqExtractionError(f"Malformed JSON from Groq: {exc}") from exc
        try:
            parsed = json.loads(match.group(0))
        except json.JSONDecodeError as inner_exc:
            raise GroqExtractionError(f"Malformed JSON from Groq: {inner_exc}") from inner_exc

    if not isinstance(parsed, dict):
        raise GroqExtractionError("Groq response JSON must be an object.")

    try:
        return model_cls.model_validate(parsed)
    except ValidationError as exc:
        raise GroqExtractionError(f"Groq response failed schema validation: {exc}") from exc


def parse_groq_json_payload(raw_text: str) -> GroqExtractionPayload:
    """Parse and Pydantic-validate raw JSON text returned by Groq extraction."""
    return parse_groq_json_model(raw_text, GroqExtractionPayload)


def _build_extraction_user_prompt(item: CollectedItem) -> str:
    """Construct source-grounded prompt text for Groq structured extraction."""
    pub_display = (
        item.published_at.isoformat()
        if item.published_at is not None
        else (item.published_at_raw or "unspecified")
    )
    body = item.content.strip()
    if len(body) > _MAX_INPUT_CHARS:
        body = body[:_MAX_INPUT_CHARS].rstrip() + "\n[TRUNCATED]"

    lines = [
        f"Competitor (verified): {item.competitor_name}",
        f"Source Name: {item.source_name} ({item.source_type})",
        f"Announcement Title (verified): {item.title}",
        f"Source URL (verified): {item.source_url}",
        f"Canonical URL (verified): {item.canonical_url}",
        f"Publication Date (verified): {pub_display}",
    ]
    if item.author:
        lines.append(f"Author: {item.author}")
    if item.tags:
        lines.append(f"Tags: {', '.join(item.tags)}")
    if item.summary and item.summary.strip() and item.summary.strip() != body:
        lines.append(f"Source Summary:\n{item.summary.strip()}")
    lines.append(f"Announcement Content:\n{body}")
    return "\n\n".join(lines)


class GroqService:
    """Async Groq client wrapper with pacing, bounded 429 backoff, and secret scrubbing."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        default_max_tokens: Optional[int] = None,
        max_retries: Optional[int] = None,
        retry_base_seconds: Optional[float] = None,
        retry_max_seconds: Optional[float] = None,
        min_request_interval_seconds: Optional[float] = None,
        rate_limiter: Optional[GroqRateLimiter] = None,
    ) -> None:
        settings = get_settings()
        self._api_key = api_key if api_key is not None else settings.groq_api_key.get_secret_value()
        self.model = model or settings.groq_model
        self.default_max_tokens = (
            default_max_tokens
            if default_max_tokens is not None
            else settings.groq_extraction_max_tokens
        )
        self.max_retries = max_retries if max_retries is not None else settings.groq_max_retries
        self.retry_base_seconds = (
            retry_base_seconds
            if retry_base_seconds is not None
            else settings.groq_retry_base_seconds
        )
        self.retry_max_seconds = (
            retry_max_seconds
            if retry_max_seconds is not None
            else settings.groq_retry_max_seconds
        )
        interval = (
            min_request_interval_seconds
            if min_request_interval_seconds is not None
            else settings.groq_min_request_interval_seconds
        )
        self.rate_limiter = rate_limiter or GroqRateLimiter(min_interval_seconds=interval)
        self._connectivity_task: Optional[asyncio.Task[Dict[str, Any]]] = None
        self._connectivity_task_loop: Optional[asyncio.AbstractEventLoop] = None

    def _create_client(self) -> AsyncGroq:
        """Instantiate an async Groq client with SDK hidden retries disabled."""
        return AsyncGroq(api_key=self._api_key, max_retries=0)

    def _compute_retry_wait(
        self,
        attempt: int,
        hint_seconds: Optional[float],
    ) -> float:
        """Compute bounded exponential backoff with jitter respecting provider reset hints."""
        exp_delay = self.retry_base_seconds * (2 ** attempt)
        base_wait = max(exp_delay, hint_seconds or 0.0)
        if base_wait <= 0.0:
            return 0.0
        jitter = random.uniform(0.0, min(5.0, base_wait * 0.25))
        return min(self.retry_max_seconds, base_wait + jitter)

    async def _probe_models_catalog(self) -> Dict[str, Any]:
        """Query the Groq /openai/v1/models endpoint without spending completion quota."""
        client = self._create_client()
        try:
            try:
                models_resp = await client.models.list()
            except RateLimitError as rl_exc:
                raw_msg = _scrub_secret(str(rl_exc), self._api_key)
                resp_obj = getattr(rl_exc, "response", None)
                headers = getattr(resp_obj, "headers", None) if resp_obj is not None else None
                hint_seconds, is_daily = extract_rate_limit_hint(headers, raw_msg)
                raise GroqRateLimitError(
                    f"Groq models check rate-limited (429): {raw_msg}",
                    retry_after_seconds=hint_seconds,
                    is_daily_limit=is_daily,
                ) from rl_exc
            except (APIConnectionError, APITimeoutError, APIStatusError, GroqError) as exc:
                raise GroqExtractionError(
                    f"Groq models check failed: {_scrub_secret(str(exc), self._api_key)}"
                ) from exc

            entries = list(getattr(models_resp, "data", None) or [])
            matched = next(
                (item for item in entries if getattr(item, "id", None) == self.model),
                None,
            )
            model_active = (
                matched is not None and getattr(matched, "active", True) is not False
            )
            if not model_active:
                return {
                    "ok": False,
                    "model": self.model,
                    "model_available": False,
                    "available_models_count": len(entries),
                    "detail": (
                        f"Configured Groq model '{self.model}' is not available in the Groq models catalog."
                    ),
                }
            return {
                "ok": True,
                "model": self.model,
                "model_available": True,
                "available_models_count": len(entries),
                "parsed": {"status": "ok", "model": self.model},
            }
        finally:
            await client.close()

    async def check_connectivity(self) -> Dict[str, Any]:
        """Run a quota-free, single-flight connectivity and model availability check."""
        loop = asyncio.get_running_loop()
        if (
            self._connectivity_task is not None
            and not self._connectivity_task.done()
            and self._connectivity_task_loop is loop
        ):
            return await asyncio.shield(self._connectivity_task)

        task = loop.create_task(self._probe_models_catalog())
        self._connectivity_task = task
        self._connectivity_task_loop = loop
        try:
            return await asyncio.shield(task)
        finally:
            if self._connectivity_task is task and task.done():
                self._connectivity_task = None
                self._connectivity_task_loop = None

    async def _send_structured_completion(
        self,
        client: AsyncGroq,
        system_prompt: str,
        user_prompt: str,
        json_schema: Dict[str, Any],
        schema_name: str,
        max_tokens: int,
    ) -> Any:
        """Issue one completion call with strict json_schema and fallback json_object."""
        try:
            return await client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                response_format={
                    "type": "json_schema",
                    "json_schema": {
                        "name": schema_name,
                        "strict": True,
                        "schema": json_schema,
                    },
                },
                temperature=0.0,
                max_tokens=max_tokens,
            )
        except BadRequestError as bad_req:
            if "json_validate_failed" not in str(bad_req):
                raise
            fallback_system = (
                f"{system_prompt}\n\n"
                f"Output valid JSON with these exact keys and types:\n"
                f"{json.dumps(json_schema.get('properties', {}))}"
            )
            await self.rate_limiter.wait_turn()
            return await client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": fallback_system},
                    {"role": "user", "content": user_prompt},
                ],
                response_format={"type": "json_object"},
                temperature=0.0,
                max_tokens=max_tokens,
            )

    async def _execute_with_retry(
        self,
        operation_label: str,
        system_prompt: str,
        user_prompt: str,
        json_schema: Dict[str, Any],
        schema_name: str,
        max_tokens: int,
    ) -> Any:
        """Execute a structured Groq chat completion using shared rate pacing and bounded retry."""
        client = self._create_client()
        response: Any = None
        try:
            for attempt in range(self.max_retries + 1):
                await self.rate_limiter.wait_turn()
                try:
                    response = await self._send_structured_completion(
                        client=client,
                        system_prompt=system_prompt,
                        user_prompt=user_prompt,
                        json_schema=json_schema,
                        schema_name=schema_name,
                        max_tokens=max_tokens,
                    )
                    break
                except RateLimitError as rl_exc:
                    raw_msg = _scrub_secret(str(rl_exc), self._api_key)
                    resp_obj = getattr(rl_exc, "response", None)
                    headers = getattr(resp_obj, "headers", None) if resp_obj is not None else None
                    hint_seconds, is_daily = extract_rate_limit_hint(headers, raw_msg)

                    if is_daily and (hint_seconds is None or hint_seconds > self.retry_max_seconds):
                        logger.warning(
                            "Groq daily request quota exhausted for %s (reset_hint=%ss): %s",
                            operation_label,
                            hint_seconds,
                            raw_msg,
                        )
                        raise GroqRateLimitError(
                            f"Groq rate limit (429 daily quota) for {operation_label}: {raw_msg}",
                            retry_after_seconds=hint_seconds,
                            is_daily_limit=True,
                        ) from rl_exc

                    if hint_seconds is not None and hint_seconds > self.retry_max_seconds:
                        logger.warning(
                            "Groq 429 reset hint (%.1fs) exceeds retry_max_seconds (%.1fs); deferring %s.",
                            hint_seconds,
                            self.retry_max_seconds,
                            operation_label,
                        )
                        raise GroqRateLimitError(
                            f"Groq rate limit (429) for {operation_label}: {raw_msg}",
                            retry_after_seconds=hint_seconds,
                            is_daily_limit=is_daily,
                        ) from rl_exc

                    if attempt >= self.max_retries:
                        raise GroqRateLimitError(
                            f"Groq rate limit (429) persisted after {self.max_retries} retries for {operation_label}: {raw_msg}",
                            retry_after_seconds=hint_seconds,
                            is_daily_limit=is_daily,
                        ) from rl_exc

                    wait_seconds = self._compute_retry_wait(attempt, hint_seconds)
                    logger.warning(
                        "Groq 429 rate limit on attempt %d/%d for %s (hint=%ss); cooling down %.2fs before retry.",
                        attempt + 1,
                        self.max_retries + 1,
                        operation_label,
                        hint_seconds,
                        wait_seconds,
                    )
                    self.rate_limiter.record_cooldown(wait_seconds)
                except (APIConnectionError, APITimeoutError, APIStatusError) as net_exc:
                    if isinstance(net_exc, APIStatusError) and net_exc.status_code < 500:
                        raise GroqExtractionError(
                            f"Groq API error during {operation_label}: {_scrub_secret(str(net_exc), self._api_key)}"
                        ) from net_exc

                    err_msg = _scrub_secret(str(net_exc), self._api_key)
                    if attempt >= self.max_retries:
                        raise GroqExtractionError(
                            f"Groq API error during {operation_label}: {err_msg}"
                        ) from net_exc

                    base_net = min(max(self.retry_base_seconds, 1.0), 4.0) * (2 ** attempt)
                    jitter = random.uniform(0.0, 1.0)
                    wait_seconds = min(self.retry_max_seconds, base_net + jitter)
                    logger.warning(
                        "Transient Groq network/server error on attempt %d/%d for %s: %s; retrying after %.2fs.",
                        attempt + 1,
                        self.max_retries + 1,
                        operation_label,
                        err_msg,
                        wait_seconds,
                    )
                    self.rate_limiter.record_cooldown(wait_seconds)
                except GroqError as exc:
                    raise GroqExtractionError(
                        f"Groq API error during {operation_label}: {_scrub_secret(str(exc), self._api_key)}"
                    ) from exc
                except Exception as exc:
                    raise GroqExtractionError(
                        f"Unexpected error calling Groq API: {_scrub_secret(str(exc), self._api_key)}"
                    ) from exc
        finally:
            await client.close()

        usage = getattr(response, "usage", None)
        if usage is not None:
            logger.info(
                "Groq usage (model=%s, op=%s): prompt=%s completion=%s total=%s",
                getattr(response, "model", self.model),
                operation_label,
                getattr(usage, "prompt_tokens", None),
                getattr(usage, "completion_tokens", None),
                getattr(usage, "total_tokens", None),
            )

        choices = getattr(response, "choices", None) or []
        if not choices or getattr(choices[0], "message", None) is None:
            raise GroqExtractionError("Groq API returned no completion choices.")
        return response

    async def generate_structured_json(
        self,
        *,
        operation_label: str,
        system_prompt: str,
        user_prompt: str,
        json_schema: Dict[str, Any],
        schema_name: str,
        model_cls: Type[_ModelT],
        max_tokens: Optional[int] = None,
    ) -> Tuple[_ModelT, str]:
        """Execute structured JSON synthesis via Groq and return (validated_model, model_used)."""
        resolved_max_tokens = max_tokens if max_tokens is not None else self.default_max_tokens
        response = await self._execute_with_retry(
            operation_label=operation_label,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            json_schema=json_schema,
            schema_name=schema_name,
            max_tokens=resolved_max_tokens,
        )
        raw_content = response.choices[0].message.content or ""
        validated = parse_groq_json_model(raw_content, model_cls)
        model_used = getattr(response, "model", None) or self.model
        return validated, model_used

    async def extract_competitor_event(
        self,
        item: CollectedItem,
        max_tokens: Optional[int] = None,
    ) -> ExtractedCompetitorEvent:
        """Extract and validate structured competitive intelligence with controlled 429 retry."""
        if not item.title.strip() or not item.content.strip():
            raise GroqExtractionError("Announcement title and content must be non-empty.")

        resolved_max_tokens = max_tokens if max_tokens is not None else self.default_max_tokens
        user_prompt = _build_extraction_user_prompt(item)
        response = await self._execute_with_retry(
            operation_label=item.canonical_url,
            system_prompt=_EXTRACTION_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            json_schema=GROQ_EXTRACTION_JSON_SCHEMA,
            schema_name="competitor_event_extraction",
            max_tokens=resolved_max_tokens,
        )

        raw_content = response.choices[0].message.content or ""
        payload = parse_groq_json_payload(raw_content)

        return ExtractedCompetitorEvent(
            competitor_name=item.competitor_name,
            announcement_title=item.title,
            source_url=item.source_url,
            canonical_url=item.canonical_url,
            published_at=item.published_at,
            published_at_raw=item.published_at_raw,
            content_hash=item.content_hash,
            summary=payload.summary,
            event_category=payload.event_category,
            is_relevant=payload.is_relevant,
            key_features_or_changes=payload.key_features_or_changes,
            verified_facts=payload.verified_facts,
            evidence_quotes=payload.evidence_quotes,
            prices_or_metrics=payload.prices_or_metrics,
            business_significance=payload.business_significance,
            potential_competitive_impact=payload.potential_competitive_impact,
            confidence=payload.confidence,
            evidence_strength_rationale=payload.evidence_strength_rationale,
            extraction_model=getattr(response, "model", None) or self.model,
        )
