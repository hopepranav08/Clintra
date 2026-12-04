"""Shared pytest fixtures.

Tests run against a real Postgres (docker compose service `db`, port 5433, database
`clintra_test`) and the deterministic fake LLM. No test talks to the internet: external
HTTP is mocked with respx.
"""

import os

os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://clintra:clintra@localhost:5433/clintra_test"
)
os.environ.setdefault("LLM_PROVIDER", "fake")
_TEST_JWT = "test-secret-that-is-long-enough-for-hs256-signing"  # gitleaks:allow
os.environ.setdefault("JWT_SECRET", _TEST_JWT)
os.environ.setdefault("APP_ORIGIN", "http://testserver")
os.environ.setdefault("COOKIE_SECURE", "false")
os.environ.setdefault("APP_ENV", "test")

import asyncio
from collections.abc import AsyncIterator

import asyncpg
import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.db import make_engine, make_sessionmaker, normalize_db_url
from app.main import create_app
from tests.utils import alembic_config, run_alembic


@pytest.fixture(scope="session")
def settings() -> Settings:
    return get_settings()


def _asyncpg_dsn(settings: Settings) -> str:
    return normalize_db_url(settings.database_url).replace("postgresql+asyncpg://", "postgresql://")


@pytest.fixture(scope="session", autouse=True)
async def _schema(settings: Settings):
    """Build the test schema once per run from the real migrations."""
    conn = await asyncpg.connect(_asyncpg_dsn(settings))
    await conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
    await conn.close()
    await asyncio.to_thread(run_alembic, alembic_config(settings.database_url), "upgrade", "head")
    yield


@pytest.fixture(autouse=True)
async def _clean_tables(settings: Settings, _schema):
    conn = await asyncpg.connect(_asyncpg_dsn(settings))
    try:
        tables = await conn.fetch(
            "SELECT tablename FROM pg_tables WHERE schemaname='public' "
            "AND tablename <> 'alembic_version'"
        )
        names = ", ".join(f'"{t["tablename"]}"' for t in tables)
        await conn.execute(f"TRUNCATE {names} RESTART IDENTITY CASCADE")
    finally:
        await conn.close()


@pytest.fixture(scope="session")
async def engine(settings: Settings):
    eng = make_engine(settings.database_url)
    yield eng
    await eng.dispose()


@pytest.fixture
async def db(engine) -> AsyncIterator[AsyncSession]:
    async with make_sessionmaker(engine)() as session:
        yield session


@pytest.fixture
async def app(settings: Settings):
    application = create_app(settings)
    yield application
    await application.state.engine.dispose()


@pytest.fixture
async def client(app) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c


@pytest.fixture(autouse=True)
def _no_network_pacing(monkeypatch):
    """External calls are mocked in tests, so skip retry backoff and per-source pacing."""
    from app.connectors import http as http_mod

    class _NoWait:
        async def wait(self) -> None:
            return None

    monkeypatch.setattr(http_mod, "RETRY_BACKOFF", (0.0, 0.0))
    monkeypatch.setattr(http_mod, "_limiter", lambda source, settings: _NoWait())
