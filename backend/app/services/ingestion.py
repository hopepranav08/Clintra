"""Ingestion pipeline: normalize -> validate -> dedupe -> upsert -> embed.

Every search runs its results through here, so the document store (and the Library's
semantic search) grows with use, and nothing is embedded twice.
"""

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..connectors.pubmed import Paper
from ..connectors.trials import Trial
from ..llm.base import LLMClient, LLMError
from ..log import get_logger
from ..models import Document, IngestionRun

log = get_logger("ingestion")

_NCT = re.compile(r"^NCT\d{8}$")
EMBED_TEXT_CHARS = 2000


def validate_paper(p: Paper) -> str | None:
    if not p.pmid.isdigit():
        return "invalid_pmid"
    if not p.title.strip():
        return "missing_title"
    if p.year is not None and not (1800 <= p.year <= datetime.now(UTC).year + 1):
        return "invalid_year"
    return None


def validate_trial(t: Trial) -> str | None:
    if not _NCT.match(t.nct_id):
        return "invalid_nct_id"
    if not t.title.strip():
        return "missing_title"
    return None


def _paper_doc(p: Paper) -> Document:
    return Document(
        source="pubmed",
        external_id=p.pmid,
        title=p.title.strip(),
        authors=p.authors,
        journal=p.journal,
        year=p.year,
        url=p.url,
        text=p.abstract,
        meta={"doi": p.doi, "publication_types": p.publication_types},
    )


def _trial_doc(t: Trial) -> Document:
    return Document(
        source="ctgov",
        external_id=t.nct_id,
        title=t.title.strip(),
        authors=[],
        journal=None,
        year=t.start_year,
        url=t.url,
        text=t.summary,
        meta={
            "status": t.status,
            "phase": t.phase,
            "conditions": t.conditions,
            "interventions": t.interventions,
            "start_date": t.start_date,
        },
    )


def embed_text(doc: Document) -> str:
    return f"{doc.title}\n{doc.text}"[:EMBED_TEXT_CHARS]


@dataclass
class IngestResult:
    documents: list[Document]
    stats: dict[str, Any] = field(default_factory=dict)


async def ingest(
    db: AsyncSession,
    llm: LLMClient,
    papers: list[Paper],
    trials: list[Trial],
    *,
    topic: str,
    trigger: str,
) -> IngestResult:
    run = IngestionRun(topic=topic[:500], trigger=trigger)
    db.add(run)
    stats = {
        "fetched": len(papers) + len(trials),
        "valid": 0,
        "rejected": 0,
        "new": 0,
        "duplicates": 0,
        "embedded": 0,
        "reject_reasons": {},
    }

    candidates: list[Document] = []
    seen_ids: set[tuple[str, str]] = set()
    seen_dois: set[str] = set()
    for item in [*papers, *trials]:
        reason = validate_paper(item) if isinstance(item, Paper) else validate_trial(item)
        if reason:
            stats["rejected"] += 1
            stats["reject_reasons"][reason] = stats["reject_reasons"].get(reason, 0) + 1
            continue
        doc = _paper_doc(item) if isinstance(item, Paper) else _trial_doc(item)
        doi = (doc.meta.get("doi") or "").lower()
        key = (doc.source, doc.external_id)
        if key in seen_ids or (doi and doi in seen_dois):
            stats["duplicates"] += 1
            continue
        seen_ids.add(key)
        if doi:
            seen_dois.add(doi)
        candidates.append(doc)
    stats["valid"] = len(candidates)

    # Reuse rows we already have; insert the rest.
    existing: dict[tuple[str, str], Document] = {}
    for source in ("pubmed", "ctgov"):
        ids = [d.external_id for d in candidates if d.source == source]
        if ids:
            rows = await db.execute(
                select(Document).where(Document.source == source, Document.external_id.in_(ids))
            )
            existing.update({(d.source, d.external_id): d for d in rows.scalars()})

    documents: list[Document] = []
    for doc in candidates:
        found = existing.get((doc.source, doc.external_id))
        if found is not None:
            documents.append(found)
        else:
            db.add(doc)
            documents.append(doc)
            stats["new"] += 1
    await db.flush()

    status = "ok"
    to_embed = [d for d in documents if d.embedding is None]
    if to_embed:
        try:
            vectors = await llm.embed([embed_text(d) for d in to_embed], kind="document")
            for doc, vec in zip(to_embed, vectors, strict=True):
                doc.embedding = vec
            stats["embedded"] = len(to_embed)
        except LLMError as exc:
            # Keep the documents; ranking falls back to source order for unembedded ones.
            log.warning("embedding failed", extra={"data": {"error": type(exc).__name__}})
            status = "partial"
            stats["embed_error"] = type(exc).__name__

    run.status = status
    run.stats = stats
    run.finished_at = datetime.now(UTC)
    await db.commit()
    return IngestResult(documents=documents, stats=stats)
