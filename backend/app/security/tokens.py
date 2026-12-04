"""Session tokens.

* Access token: short-lived JWT (15 min) in an HttpOnly cookie. Stateless, checked on
  every request.
* Refresh token: random 32 bytes in an HttpOnly cookie scoped to `/api/auth`. Only its
  SHA-256 is stored, so a database leak doesn't leak sessions. Each use rotates it; using
  an already-rotated token means it was stolen, so every session of that user is revoked.
"""

import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.responses import Response

from ..config import Settings
from ..models import RefreshToken, User

ACCESS_COOKIE = "clintra_access"
REFRESH_COOKIE = "clintra_refresh"
CSRF_COOKIE = "clintra_csrf"
REFRESH_PATH = "/api/auth"
_ALG = "HS256"


@dataclass(frozen=True)
class AccessClaims:
    user_id: int
    role: str


def _now() -> datetime:
    return datetime.now(UTC)


def create_access_token(settings: Settings, user_id: int, role: str) -> str:
    now = _now()
    payload = {
        "sub": str(user_id),
        "role": role,
        "type": "access",
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=_ALG)


def decode_access_token(settings: Settings, token: str) -> AccessClaims | None:
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[_ALG],
            options={"require": ["exp", "sub", "type"]},
        )
    except jwt.PyJWTError:
        return None
    if payload.get("type") != "access":
        return None
    try:
        return AccessClaims(user_id=int(payload["sub"]), role=str(payload.get("role", "user")))
    except (TypeError, ValueError):
        return None


def _hash(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def new_refresh_token() -> tuple[str, str]:
    raw = secrets.token_urlsafe(32)
    return raw, _hash(raw)


async def issue_refresh(db: AsyncSession, settings: Settings, user: User) -> str:
    raw, digest = new_refresh_token()
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=digest,
            expires_at=_now() + timedelta(days=settings.refresh_token_days),
        )
    )
    await db.commit()
    return raw


async def revoke_all(db: AsyncSession, user_id: int) -> None:
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=_now())
    )
    await db.commit()


async def revoke_refresh(db: AsyncSession, raw: str) -> None:
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.token_hash == _hash(raw), RefreshToken.revoked_at.is_(None))
        .values(revoked_at=_now())
    )
    await db.commit()


async def rotate_refresh(db: AsyncSession, settings: Settings, raw: str) -> tuple[User, str] | None:
    row = (
        await db.execute(
            select(RefreshToken).where(RefreshToken.token_hash == _hash(raw)).with_for_update()
        )
    ).scalar_one_or_none()
    if row is None:
        return None
    if row.revoked_at is not None:
        await revoke_all(db, row.user_id)  # reuse of a rotated token: assume theft
        return None
    if row.expires_at <= _now():
        return None
    user = await db.get(User, row.user_id)
    if user is None:
        return None
    row.revoked_at = _now()
    await db.flush()
    return user, await issue_refresh(db, settings, user)


def set_auth_cookies(response: Response, settings: Settings, access: str, refresh: str) -> None:
    common = {"httponly": True, "secure": settings.cookie_secure, "samesite": "lax"}
    response.set_cookie(
        ACCESS_COOKIE, access, max_age=settings.access_token_minutes * 60, path="/", **common
    )
    response.set_cookie(
        REFRESH_COOKIE,
        refresh,
        max_age=settings.refresh_token_days * 86400,
        path=REFRESH_PATH,
        **common,
    )


def clear_auth_cookies(response: Response, settings: Settings) -> None:
    common = {"httponly": True, "secure": settings.cookie_secure, "samesite": "lax"}
    response.delete_cookie(ACCESS_COOKIE, path="/", **common)
    response.delete_cookie(REFRESH_COOKIE, path=REFRESH_PATH, **common)
