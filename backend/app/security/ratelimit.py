"""Rate limiting.

Two layers:
* `IPRateLimitMiddleware`: cheap in-memory sliding window per IP for all API traffic.
  Per instance, so with N Cloud Run instances the effective limit is N times higher; that
  is fine for a flood guard.
* `hit()`: fixed-window counters in Postgres for limits that must hold across instances
  and restarts (login attempts, sign-ups, AI budgets).
"""

import json
import time
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import Request
from starlette.types import ASGIApp, Receive, Scope, Send

from ..config import Settings
from ..errors import RateLimited
from ..log import request_id_var


class IPRateLimitMiddleware:
    def __init__(self, app: ASGIApp, settings: Settings, window_s: float = 60.0):
        self.app = app
        self.settings = settings
        self.limit = settings.ip_requests_per_minute
        self.window = window_s
        self.hits: dict[str, deque[float]] = defaultdict(deque)
        self._last_sweep = time.monotonic()

    def _sweep(self, now: float) -> None:
        if now - self._last_sweep < self.window:
            return
        self._last_sweep = now
        for ip in [ip for ip, q in self.hits.items() if not q or now - q[-1] > self.window]:
            del self.hits[ip]

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith("/api/"):
            await self.app(scope, receive, send)
            return
        from .deps import client_ip  # local import: deps imports models/db

        ip = client_ip(Request(scope), self.settings)
        now = time.monotonic()
        self._sweep(now)
        q = self.hits[ip]
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= self.limit:
            retry = max(1, int(self.window - (now - q[0])) + 1)
            body = json.dumps(
                {
                    "error": {
                        "code": "rate_limited",
                        "message": "Too many requests. Please slow down.",
                        "request_id": request_id_var.get(),
                    }
                }
            ).encode()
            await send(
                {
                    "type": "http.response.start",
                    "status": 429,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"retry-after", str(retry).encode()),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": body})
            return
        q.append(now)
        await self.app(scope, receive, send)


def _window_start(window: timedelta, now: datetime) -> datetime:
    seconds = int(window.total_seconds())
    epoch = int(now.timestamp())
    return datetime.fromtimestamp(epoch - epoch % seconds, UTC)


async def hit(db: AsyncSession, key: str, window: timedelta, limit: int) -> int:
    """Count one event for `key` in the current window; raise RateLimited above `limit`."""
    now = datetime.now(UTC)
    start = _window_start(window, now)
    count = (
        await db.execute(
            text(
                "INSERT INTO counters (key, window_start, count) VALUES (:k, :w, 1) "
                "ON CONFLICT (key, window_start) DO UPDATE SET count = counters.count + 1 "
                "RETURNING count"
            ),
            {"k": key, "w": start},
        )
    ).scalar_one()
    await db.commit()
    if count > limit:
        retry_after = int((start + window - now).total_seconds()) + 1
        raise RateLimited(retry_after)
    return count


async def peek(db: AsyncSession, key: str, window: timedelta) -> int:
    start = _window_start(window, datetime.now(UTC))
    value = (
        await db.execute(
            text("SELECT count FROM counters WHERE key = :k AND window_start = :w"),
            {"k": key, "w": start},
        )
    ).scalar_one_or_none()
    return value or 0


async def refund(db: AsyncSession, key: str, window: timedelta) -> None:
    start = _window_start(window, datetime.now(UTC))
    await db.execute(
        text(
            "UPDATE counters SET count = GREATEST(count - 1, 0) "
            "WHERE key = :k AND window_start = :w"
        ),
        {"k": key, "w": start},
    )
    await db.commit()


async def purge_old_counters(db: AsyncSession, older_than: timedelta = timedelta(days=2)) -> None:
    await db.execute(
        text("DELETE FROM counters WHERE window_start < :cutoff"),
        {"cutoff": datetime.now(UTC) - older_than},
    )
    await db.commit()
