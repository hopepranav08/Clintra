"""Async SQLAlchemy engine and session factory."""

from collections.abc import AsyncIterator

from fastapi import Request
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)


def normalize_db_url(url: str) -> str:
    """Accept plain `postgres://` / `postgresql://` URLs (as Neon gives them) and use asyncpg.

    asyncpg does not understand libpq's `sslmode`/`channel_binding` query params, so they
    are translated to its `ssl` argument.
    """
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            url = "postgresql+asyncpg://" + url[len(prefix) :]
    if "sslmode=" in url or "channel_binding=" in url:
        base, _, query = url.partition("?")
        params = [p for p in query.split("&") if p]
        kept = [p for p in params if not p.startswith(("sslmode=", "channel_binding="))]
        needs_ssl = any(p in params for p in ("sslmode=require", "sslmode=verify-full"))
        if needs_ssl:
            kept.append("ssl=require")
        url = base + ("?" + "&".join(kept) if kept else "")
    return url


def make_engine(database_url: str) -> AsyncEngine:
    return create_async_engine(
        normalize_db_url(database_url),
        pool_size=5,
        max_overflow=5,
        pool_pre_ping=True,
        pool_recycle=300,
    )


def make_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    """FastAPI dependency: one session per request, committed by the handler."""
    async with request.app.state.sessionmaker() as session:
        yield session
