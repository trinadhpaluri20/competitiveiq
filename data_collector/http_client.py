"""Polite, SSRF-hardened HTTP client enforcing robots.txt, rate limits, and size caps."""

import inspect
import os
import socket
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional, Tuple, Union
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import requests
import urllib3
from requests.adapters import DEFAULT_POOLBLOCK, HTTPAdapter

from data_collector.url_security import (
    SSRFBlockedError,
    safe_create_connection,
    validate_public_http_url,
)

DEFAULT_USER_AGENT = "CompetitorIQ-Collector/0.1 (+public-rss-and-announcement-monitor)"
DEFAULT_TIMEOUT: Tuple[float, float] = (5.0, 15.0)
DEFAULT_RATE_LIMIT_SECONDS = 1.0
DEFAULT_MAX_RESPONSE_BYTES = 2 * 1024 * 1024  # 2 MB cap
DEFAULT_MAX_REDIRECTS = 5
DEFAULT_ROBOTS_MAX_BYTES = 512 * 1024  # 512 KB cap for robots.txt

_REDIRECT_STATUS_CODES = frozenset({301, 302, 303, 307, 308})

_BOT_CHALLENGE_MARKERS = (
    "cf-turnstile",
    "attention required! | cloudflare",
    "verify you are human",
    "just a moment...",
)


class CollectorHttpError(Exception):
    """Base error for HTTP fetching issues in data_collector."""


class RobotsDisallowedError(CollectorHttpError):
    """Raised when a URL is disallowed by the site's robots.txt policy."""


class AccessRestrictedError(CollectorHttpError):
    """Raised when a target responds with access restrictions or bot protection."""


class CollectorSSRFError(CollectorHttpError):
    """Raised when a URL or redirect target fails public-destination SSRF validation."""


def _resolve_default_max_response_bytes() -> int:
    """Resolve COLLECTOR_MAX_RESPONSE_BYTES from backend Settings or environment cleanly."""
    try:
        from backend.config import get_settings

        return int(get_settings().collector_max_response_bytes)
    except Exception:
        pass
    raw = os.getenv("COLLECTOR_MAX_RESPONSE_BYTES")
    if raw:
        try:
            return max(1024, int(raw))
        except ValueError:
            pass
    return DEFAULT_MAX_RESPONSE_BYTES


def _extract_ssrf_cause(exc: BaseException) -> Optional[SSRFBlockedError]:
    """Walk exception cause/args chain to surface wrapped SSRFBlockedError cleanly."""
    seen: set[int] = set()
    stack: list[BaseException] = [exc]
    while stack:
        cur = stack.pop()
        if id(cur) in seen:
            continue
        seen.add(id(cur))
        if isinstance(cur, SSRFBlockedError):
            return cur
        if cur.__cause__ is not None:
            stack.append(cur.__cause__)
        if cur.__context__ is not None:
            stack.append(cur.__context__)
        for arg in getattr(cur, "args", ()):
            if isinstance(arg, BaseException):
                stack.append(arg)
    return None


def _connect_ssrf_safe(conn: urllib3.connection.HTTPConnection) -> socket.socket:
    """Connect urllib3 HTTP(S)Connection strictly to SSRF-validated resolved sockets."""
    try:
        return safe_create_connection(
            (conn._dns_host, conn.port),
            conn.timeout,
            source_address=conn.source_address,
            socket_options=conn.socket_options,
            family=urllib3.util.connection.allowed_gai_family(),
        )
    except SSRFBlockedError as exc:
        raise urllib3.exceptions.NewConnectionError(conn, str(exc)) from exc
    except socket.gaierror as exc:
        raise urllib3.exceptions.NameResolutionError(conn.host, conn, exc) from exc
    except TimeoutError as exc:
        raise urllib3.exceptions.ConnectTimeoutError(
            conn,
            f"Connection to {conn.host} timed out. (connect timeout={conn.timeout})",
        ) from exc
    except OSError as exc:
        raise urllib3.exceptions.NewConnectionError(
            conn, f"Failed to establish a new connection: {exc}"
        ) from exc


class _SSRFGuardedHTTPConnection(urllib3.connection.HTTPConnection):
    def _new_conn(self) -> socket.socket:
        return _connect_ssrf_safe(self)


class _SSRFGuardedHTTPSConnection(urllib3.connection.HTTPSConnection):
    def _new_conn(self) -> socket.socket:
        return _connect_ssrf_safe(self)


class _SSRFHTTPConnectionPool(urllib3.connectionpool.HTTPConnectionPool):
    ConnectionCls = _SSRFGuardedHTTPConnection


class _SSRFHTTPSConnectionPool(urllib3.connectionpool.HTTPSConnectionPool):
    ConnectionCls = _SSRFGuardedHTTPSConnection


class SSRFSafeHTTPAdapter(HTTPAdapter):
    """Requests HTTPAdapter enforcing atomic connect-time DNS validation with TLS SNI."""

    def init_poolmanager(
        self,
        connections: int,
        maxsize: int,
        block: bool = DEFAULT_POOLBLOCK,
        **pool_kwargs: Any,
    ) -> None:
        super().init_poolmanager(connections, maxsize, block=block, **pool_kwargs)
        self.poolmanager.pool_classes_by_scheme = {
            "http": _SSRFHTTPConnectionPool,
            "https": _SSRFHTTPSConnectionPool,
        }


def _session_supports_stream(session: object) -> bool:
    """Return True if session.get accepts `stream=True` (real Session or kwargs mock)."""
    get_fn = getattr(session, "get", None)
    if get_fn is None:
        return False
    try:
        sig = inspect.signature(get_fn)
    except (TypeError, ValueError):
        return True
    if "stream" in sig.parameters:
        return True
    return any(
        param.kind == inspect.Parameter.VAR_KEYWORD
        for param in sig.parameters.values()
    )


def _safe_close_response(resp: requests.Response) -> None:
    """Close response connection safely without crashing on synthetic test mocks."""
    try:
        if getattr(resp, "raw", None) is not None:
            resp.close()
    except Exception:
        pass


def _read_bounded_response(
    resp: requests.Response,
    url: str,
    max_bytes: int,
    streamed: bool,
) -> requests.Response:
    """Enforce a hard byte limit on HTTP response payloads without unbounded buffering."""
    raw_cl = resp.headers.get("Content-Length") or resp.headers.get("content-length")
    if raw_cl:
        try:
            declared_size = int(raw_cl.strip())
            if declared_size > max_bytes:
                _safe_close_response(resp)
                raise CollectorHttpError(
                    f"Response exceeded maximum size limit ({max_bytes} bytes) for {url}"
                )
        except ValueError:
            pass

    has_buffered_bytes = isinstance(getattr(resp, "_content", None), (bytes, bytearray))
    if streamed and not has_buffered_bytes:
        chunks = bytearray()
        for chunk in resp.iter_content(chunk_size=65536):
            if not chunk:
                continue
            chunks.extend(chunk)
            if len(chunks) > max_bytes:
                _safe_close_response(resp)
                raise CollectorHttpError(
                    f"Response exceeded maximum size limit ({max_bytes} bytes) for {url}"
                )
        resp._content = bytes(chunks)
        resp._content_consumed = True
    else:
        if len(resp.content) > max_bytes:
            _safe_close_response(resp)
            raise CollectorHttpError(
                f"Response exceeded maximum size limit ({max_bytes} bytes) for {url}"
            )

    return resp


@dataclass
class _RobotsCacheEntry:
    parser: Optional[RobotFileParser]
    disallow_all: bool
    crawl_delay: Optional[float]


class DomainRateLimiter:
    """Enforces a minimum delay between HTTP requests to the same hostname."""

    def __init__(
        self,
        default_delay_seconds: float = DEFAULT_RATE_LIMIT_SECONDS,
        clock_fn: Callable[[], float] = time.monotonic,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.default_delay_seconds = max(0.0, default_delay_seconds)
        self._clock = clock_fn
        self._sleep = sleep_fn
        self._last_request_at: Dict[str, float] = {}

    def wait_if_needed(self, domain: str, crawl_delay: Optional[float] = None) -> float:
        """Sleep if needed to satisfy per-domain rate limit; return seconds slept."""
        key = domain.lower()
        required_delay = max(self.default_delay_seconds, crawl_delay or 0.0)
        now = self._clock()
        slept = 0.0

        last = self._last_request_at.get(key)
        if last is not None and required_delay > 0.0:
            elapsed = now - last
            remaining = required_delay - elapsed
            if remaining > 0.0:
                self._sleep(remaining)
                slept = remaining
                now = self._clock()

        self._last_request_at[key] = now
        return slept


class RobotsPolicyChecker:
    """Fetches, caches, and evaluates robots.txt directives per origin."""

    def __init__(
        self,
        session: requests.Session,
        user_agent: str = DEFAULT_USER_AGENT,
        timeout: Union[float, Tuple[float, float]] = DEFAULT_TIMEOUT,
        rate_limiter: Optional[DomainRateLimiter] = None,
        max_redirects: int = DEFAULT_MAX_REDIRECTS,
    ) -> None:
        self._session = session
        self.user_agent = user_agent
        self.timeout = timeout
        self._rate_limiter = rate_limiter
        self.max_redirects = max_redirects
        self._cache: Dict[str, _RobotsCacheEntry] = {}

    def _fetch_robots_response(self, robots_url: str) -> requests.Response:
        current_url = robots_url
        supports_stream = _session_supports_stream(self._session)

        for hop in range(self.max_redirects + 1):
            try:
                validate_public_http_url(current_url, resolve_dns=True)
            except SSRFBlockedError as exc:
                raise CollectorSSRFError(str(exc)) from exc

            get_kwargs = {"timeout": self.timeout, "allow_redirects": False}
            if supports_stream:
                get_kwargs["stream"] = True

            try:
                resp = self._session.get(current_url, **get_kwargs)
            except requests.RequestException as exc:
                ssrf_cause = _extract_ssrf_cause(exc)
                if ssrf_cause is not None:
                    raise CollectorSSRFError(str(ssrf_cause)) from exc
                raise
            location = resp.headers.get("Location") or resp.headers.get("location")
            if resp.status_code in _REDIRECT_STATUS_CODES and location:
                _safe_close_response(resp)
                if hop >= self.max_redirects:
                    raise CollectorHttpError(f"Too many redirects fetching {robots_url}")
                next_url = urljoin(current_url, location)
                try:
                    validate_public_http_url(next_url, resolve_dns=True)
                except SSRFBlockedError as exc:
                    raise CollectorSSRFError(str(exc)) from exc
                if self._rate_limiter is not None:
                    next_host = (urlsplit(next_url).hostname or "").lower()
                    if next_host:
                        self._rate_limiter.wait_if_needed(next_host)
                current_url = next_url
                continue

            return _read_bounded_response(
                resp, current_url, max_bytes=DEFAULT_ROBOTS_MAX_BYTES, streamed=supports_stream
            )

        raise CollectorHttpError(f"Too many redirects fetching {robots_url}")

    def _load_policy(self, origin: str, host: str) -> _RobotsCacheEntry:
        if origin in self._cache:
            return self._cache[origin]

        robots_url = f"{origin}/robots.txt"
        try:
            validate_public_http_url(robots_url, resolve_dns=True)
        except SSRFBlockedError as exc:
            raise CollectorSSRFError(str(exc)) from exc

        if self._rate_limiter is not None:
            self._rate_limiter.wait_if_needed(host)

        try:
            resp = self._fetch_robots_response(robots_url)
        except CollectorSSRFError:
            raise
        except (CollectorHttpError, requests.RequestException):
            entry = _RobotsCacheEntry(parser=None, disallow_all=True, crawl_delay=None)
            self._cache[origin] = entry
            return entry

        if resp.status_code == 200:
            parser = RobotFileParser()
            parser.set_url(robots_url)
            parser.parse(resp.text.splitlines())
            raw_delay = parser.crawl_delay(self.user_agent)
            crawl_delay = float(raw_delay) if raw_delay is not None else None
            entry = _RobotsCacheEntry(parser=parser, disallow_all=False, crawl_delay=crawl_delay)
        elif resp.status_code == 404:
            entry = _RobotsCacheEntry(parser=None, disallow_all=False, crawl_delay=None)
        else:
            # Fail closed for 401/403/429/5xx so access restrictions are never bypassed.
            entry = _RobotsCacheEntry(parser=None, disallow_all=True, crawl_delay=None)

        self._cache[origin] = entry
        return entry

    def is_allowed(self, url: str) -> Tuple[bool, Optional[float]]:
        """Return (allowed, crawl_delay_seconds) for the target URL."""
        parts = urlsplit(url)
        if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
            return False, None

        origin = f"{parts.scheme.lower()}://{parts.netloc.lower()}"
        host = (parts.hostname or parts.netloc).lower()
        entry = self._load_policy(origin, host)

        if entry.disallow_all:
            return False, entry.crawl_delay
        if entry.parser is None:
            return True, entry.crawl_delay

        return entry.parser.can_fetch(self.user_agent, url), entry.crawl_delay


def _looks_like_bot_challenge(resp: requests.Response) -> bool:
    """Detect common anti-bot or access-restriction challenge responses."""
    if resp.headers.get("cf-mitigated", "").lower() == "challenge":
        return True
    if resp.status_code in (401, 403, 429):
        return True
    if resp.status_code == 503:
        snippet = (resp.text or "")[:4096].lower()
        return any(marker in snippet for marker in _BOT_CHALLENGE_MARKERS)
    return False


class PoliteHttpClient:
    """SSRF-hardened HTTP GET client with robots.txt compliance, rate limits, and size caps."""

    def __init__(
        self,
        user_agent: str = DEFAULT_USER_AGENT,
        timeout: Union[float, Tuple[float, float]] = DEFAULT_TIMEOUT,
        rate_limit_seconds: float = DEFAULT_RATE_LIMIT_SECONDS,
        session: Optional[requests.Session] = None,
        rate_limiter: Optional[DomainRateLimiter] = None,
        robots_checker: Optional[RobotsPolicyChecker] = None,
        max_response_bytes: Optional[int] = None,
        max_redirects: int = DEFAULT_MAX_REDIRECTS,
    ) -> None:
        self.user_agent = user_agent
        self.timeout = timeout
        resolved_max_bytes = (
            _resolve_default_max_response_bytes()
            if max_response_bytes is None
            else int(max_response_bytes)
        )
        self.max_response_bytes = max(1024, resolved_max_bytes)
        self.max_redirects = max(0, int(max_redirects))
        self.session = session or requests.Session()
        if isinstance(self.session, requests.Session):
            self.session.trust_env = False
            adapter = SSRFSafeHTTPAdapter()
            self.session.mount("http://", adapter)
            self.session.mount("https://", adapter)
        self.session.headers.setdefault("User-Agent", self.user_agent)
        self.session.headers.setdefault(
            "Accept",
            "application/rss+xml, application/atom+xml, application/xml, text/html, */*;q=0.8",
        )
        self.rate_limiter = rate_limiter or DomainRateLimiter(
            default_delay_seconds=rate_limit_seconds
        )
        self.robots_checker = robots_checker or RobotsPolicyChecker(
            session=self.session,
            user_agent=self.user_agent,
            timeout=self.timeout,
            rate_limiter=self.rate_limiter,
            max_redirects=self.max_redirects,
        )

    def get(self, url: str) -> requests.Response:
        """Fetch a public URL after strict SSRF validation, robots.txt check, and rate limiting."""
        try:
            current_url = validate_public_http_url(url, resolve_dns=True)
        except SSRFBlockedError as exc:
            raise CollectorSSRFError(f"Blocked unsafe URL destination for {url!r}: {exc}") from exc

        supports_stream = _session_supports_stream(self.session)
        resp: Optional[requests.Response] = None

        for hop in range(self.max_redirects + 1):
            parts = urlsplit(current_url)
            allowed, crawl_delay = self.robots_checker.is_allowed(current_url)
            if not allowed:
                raise RobotsDisallowedError(f"Disallowed by robots.txt: {current_url}")

            host = (parts.hostname or parts.netloc).lower()
            self.rate_limiter.wait_if_needed(host, crawl_delay=crawl_delay)

            get_kwargs = {"timeout": self.timeout, "allow_redirects": False}
            if supports_stream:
                get_kwargs["stream"] = True

            try:
                resp = self.session.get(current_url, **get_kwargs)
            except requests.RequestException as exc:
                ssrf_cause = _extract_ssrf_cause(exc)
                if ssrf_cause is not None:
                    raise CollectorSSRFError(
                        f"Blocked unsafe connection destination for {current_url}: {ssrf_cause}"
                    ) from exc
                raise CollectorHttpError(
                    f"HTTP request failed for {current_url}: {exc}"
                ) from exc

            location = resp.headers.get("Location") or resp.headers.get("location")
            if resp.status_code in _REDIRECT_STATUS_CODES and location:
                _safe_close_response(resp)
                if hop >= self.max_redirects:
                    raise CollectorHttpError(f"Too many redirects for {url}")
                next_url = urljoin(current_url, location)
                try:
                    validate_public_http_url(next_url, resolve_dns=True)
                except SSRFBlockedError as exc:
                    raise CollectorSSRFError(
                        f"Redirect target blocked by SSRF policy ({next_url}): {exc}"
                    ) from exc
                current_url = next_url
                continue

            if resp.url and resp.url != current_url:
                try:
                    validate_public_http_url(resp.url, resolve_dns=True)
                except SSRFBlockedError as exc:
                    _safe_close_response(resp)
                    raise CollectorSSRFError(
                        f"Resolved target blocked by SSRF policy ({resp.url}): {exc}"
                    ) from exc
                redirect_allowed, _ = self.robots_checker.is_allowed(resp.url)
                if not redirect_allowed:
                    _safe_close_response(resp)
                    raise RobotsDisallowedError(
                        f"Redirect target disallowed by robots.txt: {resp.url}"
                    )

            resp = _read_bounded_response(
                resp,
                resp.url or current_url,
                max_bytes=self.max_response_bytes,
                streamed=supports_stream,
            )
            break

        if resp is None:
            raise CollectorHttpError(f"No HTTP response received for {url}")

        if _looks_like_bot_challenge(resp):
            raise AccessRestrictedError(
                f"Access restricted or bot challenge encountered (HTTP {resp.status_code}) at {resp.url or current_url}"
            )

        try:
            resp.raise_for_status()
        except requests.HTTPError as exc:
            raise CollectorHttpError(
                f"HTTP error {resp.status_code} for {resp.url or current_url}: {exc}"
            ) from exc

        return resp

    def close(self) -> None:
        """Close the underlying requests session."""
        self.session.close()

    def __enter__(self) -> "PoliteHttpClient":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()
