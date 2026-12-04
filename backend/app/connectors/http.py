"""Shared HTTP plumbing for external data sources.

One pooled client, polite per-source rate limits, bounded retries, and a single failure
mode: `SourceUnavailable(source)`. Connectors never invent data when a source fails.
"""

import asyncio
import time
from typing import Any

import httpx

from ..config import Settings
from ..errors import SourceUnavailable
from ..log import get_logger

log = get_logger("connectors")

RETRY_BACKOFF: tuple[float, ...] = (0.5, 1.5)
USER_AGENT = "Clintra/2.0 (biomedical research assistant)"

_client: httpx.AsyncClient | None = None


def get_http(settings: Settings) -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(
            timeout=httpx.Timeout(settings.http_timeout_s, connect=5.0),
            headers={"User-Agent": USER_AGENT},
            follow_redirects=True,
            limits=httpx.Limits(max_connections=40, max_keepalive_connections=20),
        )
    return _client


async def close_http() -> None:
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None


class HostLimiter:
    """Spaces requests to one source at least `1/rate` seconds apart."""

    def __init__(self, per_second: float):
        self.interval = 1.0 / per_second
        self._lock = asyncio.Lock()
        self._next = 0.0

    async def wait(self) -> None:
        async with self._lock:
            now = time.monotonic()
            delay = self._next - now
            self._next = max(now, self._next) + self.interval
        if delay > 0:
            await asyncio.sleep(delay)


_limiters: dict[str, HostLimiter] = {}


def reset_limiters() -> None:
    _limiters.clear()


def _limiter(source: str, settings: Settings) -> HostLimiter:
    if source not in _limiters:
        if source in ("PubMed", "PubTator"):
            rate = 9.0 if settings.ncbi_api_key else 3.0
        else:
            rate = 5.0
        _limiters[source] = HostLimiter(rate)
    return _limiters[source]


def _retryable(resp: httpx.Response) -> bool:
    return resp.status_code == 429 or resp.status_code >= 500


async def fetch(
    settings: Settings,
    method: str,
    url: str,
    *,
    source: str,
    params: dict[str, Any] | None = None,
    json: Any = None,
    allow_404: bool = False,
) -> httpx.Response | None:
    """Request with retries. Returns None for a 404 when `allow_404` (record not found)."""
    client = get_http(settings)
    attempts = len(RETRY_BACKOFF) + 1
    for attempt in range(attempts):
        await _limiter(source, settings).wait()
        try:
            resp = await client.request(method, url, params=params, json=json)
        except httpx.HTTPError as exc:
            log.warning(
                "source request failed",
                extra={"data": {"source": source, "error": type(exc).__name__}},
            )
            resp = None
        if resp is not None:
            if allow_404 and resp.status_code == 404:
                return None
            if resp.is_success:
                return resp
            if not _retryable(resp):
                log.warning(
                    "source rejected request",
                    extra={"data": {"source": source, "status": resp.status_code}},
                )
                raise SourceUnavailable(source)
        if attempt < attempts - 1:
            await asyncio.sleep(RETRY_BACKOFF[attempt])
    raise SourceUnavailable(source)


async def get_json(settings: Settings, url: str, *, source: str, **kw) -> Any:
    resp = await fetch(settings, "GET", url, source=source, **kw)
    if resp is None:
        return None
    try:
        return resp.json()
    except ValueError as exc:
        raise SourceUnavailable(source) from exc


async def get_text(settings: Settings, url: str, *, source: str, **kw) -> str | None:
    resp = await fetch(settings, "GET", url, source=source, **kw)
    return None if resp is None else resp.text
