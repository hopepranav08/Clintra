"""Retrieval: fetch evidence in parallel, ingest it, rank it, number it."""

import asyncio
import dataclasses
import hashlib
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import Settings
from ..connectors import pubmed, trials
from ..connectors.pubmed import Paper
from ..connectors.trials import Trial
from ..errors import SourceUnavailable
from ..llm.base import LLMClient, LLMError, Plan
from ..models import Document, QueryCache
from ..schemas import SourceRef
from .ingestion import ingest
from .ranking import chunk_to_ref, document_to_ref, rank_chunks, rank_documents

StatusFn = Callable[[str, str], Awaitable[None]]


@dataclass
class Retrieval:
    sources: list[SourceRef] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)
    found: dict[str, int] = field(default_factory=dict)


# --- query cache ------------------------------------------------------------------


def _cache_key(kind: str, query: str) -> str:
    norm = " ".join(query.lower().split())
    return hashlib.sha256(f"{kind}:{norm}".encode()).hexdigest()


async def cache_get(db: AsyncSession, kind: str, query: str) -> Any | None:
    row = await db.get(QueryCache, _cache_key(kind, query))
    if row is None or row.expires_at <= datetime.now(UTC):
        return None
    return row.payload["value"]


async def cache_put(db: AsyncSession, kind: str, query: str, value: Any, hours: int) -> None:
    stmt = insert(QueryCache).values(
        key=_cache_key(kind, query),
        payload={"value": value},
        expires_at=datetime.now(UTC) + timedelta(hours=hours),
    )
    await db.execute(
        stmt.on_conflict_do_update(
            index_elements=[QueryCache.key],
            set_={"payload": stmt.excluded.payload, "expires_at": stmt.excluded.expires_at},
        )
    )
    await db.commit()


async def purge_cache(db: AsyncSession) -> None:
    await db.execute(delete(QueryCache).where(QueryCache.expires_at < datetime.now(UTC)))
    await db.commit()


# --- live fetches --------------------------------------------------------------------


async def _fetch_papers(settings: Settings, query: str) -> list[dict]:
    ids = await pubmed.search(settings, query, retmax=settings.pubmed_retmax)
    return [dataclasses.asdict(p) for p in await pubmed.fetch(settings, ids)]


async def _fetch_trials(settings: Settings, query: str) -> list[dict]:
    found = await trials.search(settings, query, page_size=settings.trials_page_size)
    return [dataclasses.asdict(t) for t in found]


async def _captured(coro: Awaitable[Any]) -> Any:
    """Await a fetch; a failed source becomes its SourceUnavailable instead of raising."""
    try:
        return await coro
    except SourceUnavailable as exc:
        return exc


async def _session_has_files(db: AsyncSession, session_id: uuid.UUID) -> bool:
    row = await db.execute(
        select(Document.id)
        .where(Document.session_id == session_id, Document.source == "upload")
        .limit(1)
    )
    return row.first() is not None


async def retrieve(
    db: AsyncSession,
    llm: LLMClient,
    settings: Settings,
    plan: Plan,
    session_id: uuid.UUID,
    status: StatusFn,
) -> Retrieval:
    question = plan.corrected_query
    queries = {
        "pubmed": plan.pubmed_query.strip() or question,
        "ctgov": plan.trials_query.strip() or question,
    }
    fetchers = {"pubmed": _fetch_papers, "ctgov": _fetch_trials}

    raw: dict[str, list[dict]] = {}
    jobs: dict[str, Awaitable[Any]] = {}
    for kind, query in queries.items():
        hit = await cache_get(db, kind, query)
        if hit is not None:
            raw[kind] = hit
        else:
            jobs[kind] = _captured(fetchers[kind](settings, query))

    async def embed_query() -> list[float] | None:
        try:
            return (await llm.embed([question], kind="query"))[0]
        except LLMError:
            return None

    *fetched, qvec = await asyncio.gather(*jobs.values(), embed_query())

    result = Retrieval()
    for kind, value in zip(jobs, fetched, strict=True):
        if isinstance(value, SourceUnavailable):
            result.failures.append(value.source)
            raw[kind] = []
        else:
            raw[kind] = value
            await cache_put(db, kind, queries[kind], value, settings.search_cache_hours)

    papers = [Paper(**r) for r in raw["pubmed"]]
    trial_list = [Trial(**r) for r in raw["ctgov"]]
    result.found = {"papers": len(papers), "trials": len(trial_list)}
    await status("ranking", f"Ranking {len(papers)} papers and {len(trial_list)} trials…")

    ingested = await ingest(db, llm, papers, trial_list, topic=question, trigger="search")
    ids = [d.id for d in ingested.documents]
    top_papers = await rank_documents(db, qvec, ids, "pubmed", settings.top_papers)
    top_trials = await rank_documents(db, qvec, ids, "ctgov", settings.top_trials)
    chunks = []
    if await _session_has_files(db, session_id):
        chunks = await rank_chunks(db, qvec, session_id, settings.top_chunks)

    n = 0
    for doc in [*top_papers, *top_trials]:
        n += 1
        result.sources.append(document_to_ref(doc, n))
    for chunk, doc in chunks:
        n += 1
        result.sources.append(chunk_to_ref(chunk, doc, n))
    return result
