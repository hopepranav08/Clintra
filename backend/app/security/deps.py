"""FastAPI dependencies for identity and client info."""

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import Settings
from ..db import get_db
from ..errors import Forbidden, Unauthorized
from ..models import User
from .tokens import ACCESS_COOKIE, decode_access_token


def client_ip(request: Request, settings: Settings) -> str:
    """The caller's IP. Behind N trusted proxies (Cloud Run: 1), the real client is the
    N-th entry from the right of X-Forwarded-For; entries further left are client-supplied
    and spoofable, so they are ignored."""
    hops = settings.trusted_proxy_hops
    if hops > 0:
        parts = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",")]
        parts = [p for p in parts if p]
        if len(parts) >= hops:
            return parts[-hops]
    return request.client.host if request.client else "unknown"


def get_settings_dep(request: Request) -> Settings:
    return request.app.state.settings


async def current_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
) -> User:
    token = request.cookies.get(ACCESS_COOKIE)
    claims = decode_access_token(settings, token) if token else None
    if claims is None:
        raise Unauthorized()
    user = await db.get(User, claims.user_id)
    if user is None:
        raise Unauthorized()
    return user


async def require_admin(user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        raise Forbidden()
    return user
