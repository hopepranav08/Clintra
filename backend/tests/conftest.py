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
os.environ.setdefault("JWT_SECRET", "test-secret-that-is-long-enough-for-hs256-signing")
os.environ.setdefault("APP_ORIGIN", "http://testserver")
os.environ.setdefault("COOKIE_SECURE", "false")
os.environ.setdefault("APP_ENV", "test")

from collections.abc import AsyncIterator

import httpx
import pytest

from app.config import Settings, get_settings
from app.main import create_app


@pytest.fixture(scope="session")
def settings() -> Settings:
    return get_settings()


@pytest.fixture
async def app(settings: Settings):
    return create_app(settings)


@pytest.fixture
async def client(app) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c
