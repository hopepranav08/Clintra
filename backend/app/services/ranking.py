"""Semantic ranking with pgvector cosine distance."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Document, DocumentChunk
from ..schemas import SourceRef

SNIPPET_CHARS = 400
CONTEXT_CHARS = 1500


async def rank_documents(
    db: AsyncSession,
    query_vec: list[float] | None,
    doc_ids: list[uuid.UUID],
    source: str,
    k: int,
) -> list[Document]:
    """Top-k of the given documents by similarity to the query.

    Without a query vector (embedding service down) the caller's order is kept, which is
    the source's own relevance order.
    """
    if not doc_ids:
        return []
    if query_vec is None:
        rows = await db.execute(
            select(Document).where(Document.id.in_(doc_ids), Document.source == source)
        )
        by_id = {d.id: d for d in rows.scalars()}
        return [by_id[i] for i in doc_ids if i in by_id][:k]
    distance = Document.embedding.cosine_distance(query_vec)
    rows = await db.execute(
        select(Document)
        .where(Document.id.in_(doc_ids), Document.source == source)
        .order_by(distance.asc().nulls_last())
        .limit(k)
    )
    return list(rows.scalars())


async def rank_chunks(
    db: AsyncSession, query_vec: list[float] | None, session_id: uuid.UUID, k: int
) -> list[tuple[DocumentChunk, Document]]:
    """Best-matching chunks of the files uploaded to one chat session."""
    stmt = (
        select(DocumentChunk, Document)
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(Document.session_id == session_id, Document.source == "upload")
    )
    if query_vec is not None:
        stmt = stmt.order_by(DocumentChunk.embedding.cosine_distance(query_vec).asc().nulls_last())
    else:
        stmt = stmt.order_by(Document.created_at, DocumentChunk.chunk_index)
    rows = await db.execute(stmt.limit(k))
    return [(c, d) for c, d in rows.all()]


def snippet_of(text: str) -> str:
    return _cut(text, SNIPPET_CHARS)


def _cut(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def document_to_ref(doc: Document, n: int) -> SourceRef:
    if doc.source == "ctgov":
        meta = doc.meta or {}
        venue = " · ".join(x for x in (meta.get("status"), meta.get("phase")) if x)
        return SourceRef(
            n=n,
            kind="trial",
            id=doc.external_id,
            title=doc.title,
            url=doc.url,
            year=doc.year,
            venue=venue or None,
            snippet=snippet_of(doc.text),
            context=_cut(doc.text, CONTEXT_CHARS),
        )
    return SourceRef(
        n=n,
        kind="paper",
        id=doc.external_id,
        title=doc.title,
        url=doc.url,
        year=doc.year,
        venue=doc.journal,
        snippet=snippet_of(doc.text),
        authors=list(doc.authors or [])[:3],
        context=_cut(doc.text, CONTEXT_CHARS),
    )


def chunk_to_ref(chunk: DocumentChunk, doc: Document, n: int) -> SourceRef:
    return SourceRef(
        n=n,
        kind="file",
        id=str(doc.id),
        title=doc.title,
        url=None,
        venue=f"Uploaded file · part {chunk.chunk_index + 1}",
        snippet=snippet_of(chunk.text),
        context=_cut(chunk.text, CONTEXT_CHARS),
    )
