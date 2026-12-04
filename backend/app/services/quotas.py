"""Daily AI budgets.

The Gemini free tier is a per-project allowance shared by every user, so two budgets apply:
* per user: `ai_per_user_daily` requests per UTC day (admins exempt);
* global: `global_daily_ai_limit` per UTC day, of which the last `admin_reserved_ai` units
  can only be used by admins, so the owner can always demo.
One "unit" is one user action that calls the model (a question, an image description).
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from ..config import Settings
from ..errors import QuotaExceeded, RateLimited
from ..models import User
from ..security.ratelimit import hit, peek, refund, window_start

DAY = timedelta(days=1)
GLOBAL_KEY = "ai:global"


def _user_key(user_id: int) -> str:
    return f"ai:user:{user_id}"


def resets_at() -> datetime:
    return window_start(DAY, datetime.now(UTC)) + DAY


@dataclass(frozen=True)
class QuotaTicket:
    user_key: str | None
    global_key: str


async def consume_ai(db: AsyncSession, settings: Settings, user: User) -> QuotaTicket:
    is_admin = user.role == "admin"
    user_key = None if is_admin else _user_key(user.id)
    if user_key:
        try:
            await hit(db, user_key, DAY, settings.ai_per_user_daily)
        except RateLimited:
            await refund(db, user_key, DAY)
            raise QuotaExceeded("user", resets_at()) from None

    global_cap = settings.global_daily_ai_limit
    if not is_admin:
        global_cap -= settings.admin_reserved_ai
    try:
        await hit(db, GLOBAL_KEY, DAY, max(global_cap, 0))
    except RateLimited:
        await refund(db, GLOBAL_KEY, DAY)
        if user_key:
            await refund(db, user_key, DAY)
        raise QuotaExceeded("global", resets_at()) from None
    return QuotaTicket(user_key=user_key, global_key=GLOBAL_KEY)


async def refund_ai(db: AsyncSession, ticket: QuotaTicket) -> None:
    """Give back a unit when the request failed before the model produced anything."""
    if ticket.user_key:
        await refund(db, ticket.user_key, DAY)
    await refund(db, ticket.global_key, DAY)


async def usage(db: AsyncSession, settings: Settings, user: User) -> dict:
    is_admin = user.role == "admin"
    used = await peek(db, _user_key(user.id), DAY) if not is_admin else 0
    global_used = await peek(db, GLOBAL_KEY, DAY)
    cap = settings.global_daily_ai_limit - (0 if is_admin else settings.admin_reserved_ai)
    remaining_pct = 0 if cap <= 0 else max(0, round(100 * (cap - global_used) / cap))
    return {
        "used": used,
        "limit": None if is_admin else settings.ai_per_user_daily,
        "global_remaining_pct": remaining_pct,
        "resets_at": resets_at().isoformat(),
    }
