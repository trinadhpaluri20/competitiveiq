"""Production security helpers: Admin key auth, rate limiting, trusted proxy IP, sanitization."""

from __future__ import annotations

import hmac
import ipaddress
import logging
import re
import threading
import time
from collections import defaultdict, deque
from typing import Any, Callable, Deque, Dict, Optional, Sequence, Tuple

from fastapi import Depends, Header, HTTPException, Request, status

from backend.config import get_settings, is_placeholder

logger = logging.getLogger(__name__)

_CGNAT_NETWORK = ipaddress.ip_network("100.64.0.0/10")

# Patterns scrubbed from public API error details & stored failure summaries.
_SENSITIVE_ERROR_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bgsk_[A-Za-z0-9_-]{8,}\b"), "***REDACTED_KEY***"),
    (re.compile(r"\bhsk_[A-Za-z0-9_-]{8,}\b"), "***REDACTED_KEY***"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{8,}\b"), "***REDACTED_KEY***"),
    (re.compile(r"\borg_[A-Za-z0-9_-]{6,}\b"), "[redacted-org]"),
    (re.compile(r"\bBearer\s+[A-Za-z0-9._-]{8,}\b", re.IGNORECASE), "Bearer ***REDACTED***"),
    (re.compile(r"\bmysql\+\w+://[^@\s]+@[^\s'\"]+", re.IGNORECASE), "[redacted-db-url]"),
    (re.compile(r"\bhttps?://[^:/@\s]+:[^/@\s]+@[^\s'\"]+", re.IGNORECASE), "[redacted-url]"),
    (re.compile(r"\bhttps?://[^/\s]+:\d+[^\s'\",)]*", re.IGNORECASE), "[redacted-internal-url]"),
    (re.compile(r"\b(?:[A-Za-z]:\\|/app/|/usr/src/)[^\s'\",)]+"), "[internal-path]"),
    (re.compile(r"Error code:\s*\d+\s*-\s*\{.*\}", re.DOTALL), "Upstream API request rejected."),
)


def _is_trusted_proxy_peer(peer_host: Optional[str]) -> bool:
    """Return True when the immediate TCP peer is a trusted loopback/private/CGNAT proxy."""
    if not peer_host:
        return True
    cleaned = peer_host.strip().lower()
    if cleaned in ("testclient", "localhost", "127.0.0.1", "::1"):
        return True
    try:
        ip_obj = ipaddress.ip_address(cleaned)
    except ValueError:
        return False
    return bool(
        ip_obj.is_loopback
        or ip_obj.is_private
        or ip_obj.is_link_local
        or (isinstance(ip_obj, ipaddress.IPv4Address) and ip_obj in _CGNAT_NETWORK)
    )


def extract_client_ip(request: Request) -> str:
    """Resolve client IP safely behind Railway's single-hop reverse proxy.

    Trusted proxy assumption:
    Railway's edge proxy appends the connecting client IP to the RIGHT of any
    incoming `X-Forwarded-For` header. Blindly reading the leftmost IP enables
    trivial client spoofing. When `TRUST_PROXY_HEADERS=true` and the immediate
    socket peer is a private/loopback/CGNAT proxy peer, we select `valid_ips[-hops]`
    from the right (default `TRUSTED_PROXY_HOPS=1`), discarding spoofed leftmost
    values. If `X-Forwarded-For` is missing or invalid, client-controllable headers
    such as `X-Real-IP` are NEVER trusted; we fall back directly to the socket peer.
    """
    settings = get_settings()
    peer_host = request.client.host if request.client else ""

    if settings.trust_proxy_headers and _is_trusted_proxy_peer(peer_host):
        xff_raw = request.headers.get("x-forwarded-for", "")
        valid_ips = []
        for token in xff_raw.split(","):
            candidate = token.strip()
            if not candidate:
                continue
            try:
                ip_obj = ipaddress.ip_address(candidate)
                valid_ips.append(str(ip_obj))
            except ValueError:
                continue

        if valid_ips:
            hops = max(1, int(settings.trusted_proxy_hops))
            idx = len(valid_ips) - hops
            return valid_ips[idx] if idx >= 0 else valid_ips[0]

    if peer_host:
        return peer_host
    return "unknown"


def verify_admin_api_key(provided_key: Optional[str]) -> Tuple[bool, str]:
    """Validate `X-Admin-Key` with constant-time compare and production fail-closed semantics."""
    settings = get_settings()
    configured = settings.admin_api_key.get_secret_value().strip()
    configured_missing = not configured or is_placeholder(configured)

    if configured_missing:
        if settings.is_development():
            logger.debug(
                "ADMIN_API_KEY is unset while APP_ENV=development; allowing local dev bypass."
            )
            return True, "development_bypass"

        logger.warning(
            "Rejected admin operation: ADMIN_API_KEY is not configured in APP_ENV=%s.",
            settings.app_env,
        )
        return False, "missing_server_config"

    candidate = (provided_key or "").strip()
    if not candidate:
        return False, "missing_header"

    if hmac.compare_digest(candidate.encode("utf-8"), configured.encode("utf-8")):
        return True, "authenticated"

    return False, "invalid_key"


def require_admin_key(
    request: Request,
    x_admin_key: Optional[str] = Header(default=None, alias="X-Admin-Key"),
) -> str:
    """FastAPI dependency protecting state-mutating and expensive admin endpoints."""
    ok, mode = verify_admin_api_key(x_admin_key)
    if not ok:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Administrator key required. Provide a valid X-Admin-Key header.",
            headers={"WWW-Authenticate": "ApiKey"},
        )
    return mode


class SlidingWindowRateLimiter:
    """Thread-safe in-memory per-IP dual-window (minute + hour) sliding-window rate limiter."""

    def __init__(
        self,
        *,
        per_minute: int,
        per_hour: int,
        clock_fn: Callable[[], float] = time.monotonic,
        max_keys: int = 5000,
    ) -> None:
        self.per_minute = max(1, int(per_minute))
        self.per_hour = max(1, int(per_hour))
        self.clock_fn = clock_fn
        self.max_keys = max(100, int(max_keys))
        self._lock = threading.Lock()
        self._minute_hits: Dict[str, Deque[float]] = defaultdict(deque)
        self._hour_hits: Dict[str, Deque[float]] = defaultdict(deque)

    @staticmethod
    def _prune(dq: Deque[float], cutoff: float) -> None:
        while dq and dq[0] <= cutoff:
            dq.popleft()

    def _evict_if_full(self) -> None:
        if len(self._hour_hits) <= self.max_keys:
            return
        stale_keys = [k for k, dq in self._hour_hits.items() if not dq]
        for k in stale_keys:
            self._hour_hits.pop(k, None)
            self._minute_hits.pop(k, None)
        while len(self._hour_hits) > self.max_keys:
            oldest_key = next(iter(self._hour_hits))
            self._hour_hits.pop(oldest_key, None)
            self._minute_hits.pop(oldest_key, None)

    def check_and_consume(self, key: str) -> Tuple[bool, int, str]:
        """Atomically verify per-minute and per-hour limits and record the attempt if allowed."""
        now = float(self.clock_fn())
        with self._lock:
            m_dq = self._minute_hits[key]
            h_dq = self._hour_hits[key]
            self._prune(m_dq, now - 60.0)
            self._prune(h_dq, now - 3600.0)

            if len(m_dq) >= self.per_minute:
                retry_after = max(1, int(60.0 - (now - m_dq[0])) + 1)
                return False, retry_after, "per_minute_exceeded"

            if len(h_dq) >= self.per_hour:
                retry_after = max(1, int(3600.0 - (now - h_dq[0])) + 1)
                return False, retry_after, "per_hour_exceeded"

            m_dq.append(now)
            h_dq.append(now)
            self._evict_if_full()
            return True, 0, "ok"


class GlobalAiBudgetLimiter:
    """Global process-wide hourly AI circuit breaker across all client IPs."""

    def __init__(
        self,
        *,
        max_requests_per_hour: int,
        clock_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self.max_requests_per_hour = max(1, int(max_requests_per_hour))
        self.clock_fn = clock_fn
        self._lock = threading.Lock()
        self._timestamps: Deque[float] = deque()

    def check_and_consume(self) -> Tuple[bool, int]:
        now = float(self.clock_fn())
        with self._lock:
            while self._timestamps and self._timestamps[0] <= now - 3600.0:
                self._timestamps.popleft()
            if len(self._timestamps) >= self.max_requests_per_hour:
                retry_after = max(1, int(3600.0 - (now - self._timestamps[0])) + 1)
                return False, retry_after
            self._timestamps.append(now)
            return True, 0


class AppRateLimitState:
    """Per-process rate-limit, budget, and probe-cache container bound to app.state.

    Deployment note:
    Counters and TTL caches use thread-safe in-memory locks for a single-worker
    FastAPI process (`workers=1`, aligned with APScheduler). Counters reset on
    process restarts and do not synchronize across multiple replicas without an
    external shared store (e.g., Redis).
    """

    def __init__(self) -> None:
        settings = get_settings()
        self.public_ai_ip_limiter = SlidingWindowRateLimiter(
            per_minute=settings.public_ai_rate_limit_per_minute,
            per_hour=settings.public_ai_rate_limit_per_hour,
        )
        self.public_ai_global_budget = GlobalAiBudgetLimiter(
            max_requests_per_hour=settings.global_ai_max_requests_per_hour,
        )
        self.secondary_read_ip_limiter = SlidingWindowRateLimiter(
            per_minute=settings.hindsight_read_rate_limit_per_minute,
            per_hour=settings.hindsight_read_rate_limit_per_hour,
        )
        self.hindsight_read_global_budget = GlobalAiBudgetLimiter(
            max_requests_per_hour=settings.global_hindsight_max_requests_per_hour,
        )
        self.system_status_cache_lock = threading.Lock()
        self.system_status_cache: Optional[Tuple[float, Any]] = None
        self.provider_probe_lock = threading.Lock()
        self.groq_probe_cache: Optional[Tuple[float, Any, Tuple[str, str]]] = None
        self.hindsight_inventory_cache: Optional[Tuple[float, Any, Dict[str, Any]]] = None

    def reconfigure_from_settings(self) -> None:
        """Refresh limits when Settings change (helpful in tests)."""
        settings = get_settings()
        self.public_ai_ip_limiter = SlidingWindowRateLimiter(
            per_minute=settings.public_ai_rate_limit_per_minute,
            per_hour=settings.public_ai_rate_limit_per_hour,
        )
        self.public_ai_global_budget = GlobalAiBudgetLimiter(
            max_requests_per_hour=settings.global_ai_max_requests_per_hour,
        )
        self.secondary_read_ip_limiter = SlidingWindowRateLimiter(
            per_minute=settings.hindsight_read_rate_limit_per_minute,
            per_hour=settings.hindsight_read_rate_limit_per_hour,
        )
        self.hindsight_read_global_budget = GlobalAiBudgetLimiter(
            max_requests_per_hour=settings.global_hindsight_max_requests_per_hour,
        )


def get_rate_limit_state(request: Request) -> AppRateLimitState:
    """Return or lazily initialize AppRateLimitState on `request.app.state`."""
    state = getattr(request.app.state, "rate_limit_state", None)
    if state is None:
        state = AppRateLimitState()
        request.app.state.rate_limit_state = state
    return state


def enforce_public_ai_limits(request: Request, bucket: str = "public_ai") -> None:
    """Enforce per-IP (5/min, 15/hr default) and global hourly AI circuit breaker cleanly."""
    state = get_rate_limit_state(request)
    client_ip = extract_client_ip(request)
    allowed_ip, retry_after_ip, reason = state.public_ai_ip_limiter.check_and_consume(
        f"{bucket}:{client_ip}"
    )
    if not allowed_ip:
        logger.warning(
            "Rate limit triggered (%s) for public AI endpoint %s (client_ip=%s).",
            reason,
            request.url.path,
            client_ip,
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded for AI requests. Please wait before trying again.",
            headers={"Retry-After": str(retry_after_ip)},
        )

    allowed_global, retry_after_global = state.public_ai_global_budget.check_and_consume()
    if not allowed_global:
        logger.warning(
            "Global AI hourly budget reached on %s (client_ip=%s).",
            request.url.path,
            client_ip,
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="AI capacity budget temporarily reached. Please try again later.",
            headers={"Retry-After": str(retry_after_global)},
        )


def rate_limit_public_ai(request: Request) -> None:
    """FastAPI dependency protecting public Chat & Comparison AI endpoints."""
    enforce_public_ai_limits(request, bucket="public_ai")


def rate_limit_pdf_export(request: Request) -> None:
    """FastAPI dependency throttling automated PDF rendering abuse."""
    state = get_rate_limit_state(request)
    client_ip = extract_client_ip(request)
    allowed, retry_after, _ = state.secondary_read_ip_limiter.check_and_consume(
        f"pdf:{client_ip}"
    )
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many PDF export requests. Please retry shortly.",
            headers={"Retry-After": str(retry_after)},
        )


def rate_limit_hindsight_read(request: Request) -> None:
    """FastAPI dependency enforcing per-IP and global hourly budget on public Hindsight reads."""
    state = get_rate_limit_state(request)
    client_ip = extract_client_ip(request)
    allowed, retry_after, _ = state.secondary_read_ip_limiter.check_and_consume(
        f"hindsight_read:{client_ip}"
    )
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many memory lookup requests. Please retry shortly.",
            headers={"Retry-After": str(retry_after)},
        )

    allowed_global, retry_global = state.hindsight_read_global_budget.check_and_consume()
    if not allowed_global:
        logger.warning(
            "Global Hindsight read budget reached on %s (client_ip=%s).",
            request.url.path,
            client_ip,
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Memory lookup capacity temporarily reached. Please try again later.",
            headers={"Retry-After": str(retry_global)},
        )


def escape_like_pattern(value: str, escape_char: str = "!") -> str:
    """Escape SQL LIKE/ILIKE wildcard characters (`%`, `_`, and escape_char)."""
    if not value:
        return ""
    return (
        value.replace(escape_char, escape_char + escape_char)
        .replace("%", f"{escape_char}%")
        .replace("_", f"{escape_char}_")
    )


def sanitize_public_error(
    raw_message: Optional[str],
    *,
    fallback: str = "Service temporarily unavailable.",
    secrets: Sequence[str] = (),
    max_length: int = 240,
) -> str:
    """Sanitize internal/upstream exception strings so credentials, org IDs, and paths never leak."""
    text = (raw_message or "").strip()
    if not text:
        return fallback

    for secret in secrets:
        if secret and len(secret) >= 4:
            text = text.replace(secret, "***REDACTED***")

    for pattern, repl in _SENSITIVE_ERROR_PATTERNS:
        text = pattern.sub(repl, text)

    lowered = text.lower()
    if any(
        tok in lowered
        for tok in (
            "429",
            "rate limit",
            "too many requests",
            "tokens per minute",
            "requests per minute",
            "quota",
        )
    ):
        return "Upstream AI service is temporarily rate-limited. Please retry shortly."
    if any(tok in lowered for tok in ("timeout", "timed out")):
        return "Upstream service request timed out. Please retry shortly."
    if "503" in lowered:
        return "Upstream service temporarily unavailable (HTTP 503)."
    if "502" in lowered:
        return "Upstream service temporarily unavailable (HTTP 502)."
    if "504" in lowered:
        return "Upstream service gateway timed out (HTTP 504)."
    if any(
        tok in lowered
        for tok in (
            "connectionerror",
            "apiconnectionerror",
            "connection error",
            "connection refused",
            "name resolution",
            "failed to resolve",
            "dns",
            "unreachable",
        )
    ):
        return "Upstream service temporarily unreachable."
    if any(
        tok in lowered
        for tok in (
            "sqlalchemy",
            "pymysql",
            "mysql",
            "sqlite",
            "traceback",
            "operationalerror",
            "integrityerror",
        )
    ):
        return fallback
    if any(tok in lowered for tok in ("401", "403", "unauthorized", "invalid_api_key", "authentication")):
        return "Upstream service credentials could not be verified."
    if "malformed json" in lowered or "schema validation" in lowered or "empty response" in lowered:
        return "Upstream AI returned an invalid structured response."

    compact = " ".join(text.split())
    if not compact:
        return fallback
    if len(compact) > max_length:
        return compact[: max_length - 3].rstrip() + "..."
    return compact
