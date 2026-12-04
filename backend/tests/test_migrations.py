"""The Alembic migration builds the whole schema on an empty database and tears it down."""

import asyncio

import asyncpg
import pytest

from app.db import normalize_db_url
from tests.utils import alembic_config, run_alembic

EXPECTED_TABLES = {
    "users",
    "refresh_tokens",
    "chat_sessions",
    "chat_messages",
    "documents",
    "document_chunks",
    "query_cache",
    "counters",
    "workspaces",
    "workspace_members",
    "shared_items",
    "comments",
    "ingestion_runs",
}

SCRATCH_DB = "clintra_migration_check"


def _dsn(settings, db: str) -> str:
    url = normalize_db_url(settings.database_url).replace("postgresql+asyncpg://", "postgresql://")
    base = url.rsplit("/", 1)[0]
    return f"{base}/{db}"


@pytest.fixture
async def scratch_db(settings):
    admin = await asyncpg.connect(_dsn(settings, "postgres"))
    await admin.execute(f'DROP DATABASE IF EXISTS "{SCRATCH_DB}" WITH (FORCE)')
    await admin.execute(f'CREATE DATABASE "{SCRATCH_DB}"')
    await admin.close()
    yield _dsn(settings, SCRATCH_DB)
    admin = await asyncpg.connect(_dsn(settings, "postgres"))
    await admin.execute(f'DROP DATABASE IF EXISTS "{SCRATCH_DB}" WITH (FORCE)')
    await admin.close()


async def _tables(dsn: str) -> set[str]:
    conn = await asyncpg.connect(dsn)
    try:
        rows = await conn.fetch("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        return {r["tablename"] for r in rows} - {"alembic_version"}
    finally:
        await conn.close()


async def test_upgrade_head_on_empty_db(scratch_db):
    cfg = alembic_config(scratch_db)
    await asyncio.to_thread(run_alembic, cfg, "upgrade", "head")

    assert await _tables(scratch_db) == EXPECTED_TABLES
    conn = await asyncpg.connect(scratch_db)
    try:
        ext = await conn.fetchval("SELECT extname FROM pg_extension WHERE extname = 'vector'")
    finally:
        await conn.close()
    assert ext == "vector"

    await asyncio.to_thread(run_alembic, cfg, "downgrade", "base")
    assert await _tables(scratch_db) == set()


async def test_models_match_migrations(engine):
    """Autogenerate against the migrated test DB must find nothing to change."""
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    from app.models import Base

    def _diff(sync_conn):
        ctx = MigrationContext.configure(sync_conn, opts={"compare_type": True})
        return compare_metadata(ctx, Base.metadata)

    async with engine.connect() as conn:
        diff = await conn.run_sync(_diff)
    assert diff == []
