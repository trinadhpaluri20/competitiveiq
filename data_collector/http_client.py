"""Polite HTTP client enforcing robots.txt compliance, timeouts, and per-domain rate limits."""

import time
from dataclasses import dataclass
from typing import Callable, Dict, Optional, Tuple, Union
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import requests

DEFAULT_USER_AGENT = "CompetitorIQ-Collector/0.1 (+public-rss-and-announcement-monitor)"
DEFAULT_TIMEOUT: Tuple[float, float] = (5.0, 15.0)
DEFAULT_RATE_LIMIT_SECONDS = 1.0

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
    ) -> None:
        self._session = session
        self.user_agent = user_agent
        self.timeout = timeout
        self._rate_limiter = rate_limiter
        self._cache: Dict[str, _RobotsCacheEntry] = {}

    def _load_policy(self, origin: str, host: str) -> _RobotsCacheEntry:
        if origin in self._cache:
            return self._cache[origin]

        robots_url = f"{origin}/robots.txt"
        if self._rate_limiter is not None:
            self._rate_limiter.wait_if_needed(host)

        try:
            resp = self._session.get(robots_url, timeout=self.timeout, allow_redirects=True)
        except requests.RequestException:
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
    """HTTP GET client with strict robots.txt enforcement, rate limiting, and timeouts."""

    def __init__(
        self,
        user_agent: str = DEFAULT_USER_AGENT,
        timeout: Union[float, Tuple[float, float]] = DEFAULT_TIMEOUT,
        rate_limit_seconds: float = DEFAULT_RATE_LIMIT_SECONDS,
        session: Optional[requests.Session] = None,
        rate_limiter: Optional[DomainRateLimiter] = None,
        robots_checker: Optional[RobotsPolicyChecker] = None,
    ) -> None:
        self.user_agent = user_agent
        self.timeout = timeout
        self.session = session or requests.Session()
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
        )

    def get(self, url: str) -> requests.Response:
        """Fetch a public URL after checking robots.txt and domain rate limits."""
        parts = urlsplit(url)
        if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
            raise CollectorHttpError(f"Invalid HTTP(S) URL: {url!r}")

        allowed, crawl_delay = self.robots_checker.is_allowed(url)
        if not allowed:
            raise RobotsDisallowedError(f"Disallowed by robots.txt: {url}")

        host = (parts.hostname or parts.netloc).lower()
        self.rate_limiter.wait_if_needed(host, crawl_delay=crawl_delay)

        try:
            resp = self.session.get(url, timeout=self.timeout, allow_redirects=True)
        except requests.RequestException as exc:
            raise CollectorHttpError(f"HTTP request failed for {url}: {exc}") from exc

        if resp.url and resp.url != url:
            redirect_allowed, _ = self.robots_checker.is_allowed(resp.url)
            if not redirect_allowed:
                raise RobotsDisallowedError(f"Redirect target disallowed by robots.txt: {resp.url}")

        if _looks_like_bot_challenge(resp):
            raise AccessRestrictedError(
                f"Access restricted or bot challenge encountered (HTTP {resp.status_code}) at {resp.url or url}"
            )

        try:
            resp.raise_for_status()
        except requests.HTTPError as exc:
            raise CollectorHttpError(
                f"HTTP error {resp.status_code} for {resp.url or url}: {exc}"
            ) from exc

        return resp

    def close(self) -> None:
        """Close the underlying requests session."""
        self.session.close()

    def __enter__(self) -> "PoliteHttpClient":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()
