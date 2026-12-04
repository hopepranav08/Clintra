"""Library: semantic search over every paper and trial Clintra has ingested, plus the
caller's own uploaded files."""

from datetime import timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_db
from ..errors import AppError
from ..llm.base import LLMError
from ..models import Document, DocumentChunk, User
from ..security.deps import current_user
from ..security.ratelimit import hit
from ..services.ranking import snippet_of

router = APIRouter(prefix="/api/library", tags=["library"])

MAX_RESULTS = 20
KIND = {"pubmed": "paper", "ctgov": "trial"}


@router.get("/search")
async def search_library(
    request: Request,
    q: Annotated[str, Query(min_length=1, max_length=300)],
    source: Literal["all", "pubmed", "ctgov", "files"] = "all",
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    settings = request.app.state.settings
    await hit(db, f"library:user:{user.id}", timedelta(hours=1), settings.library_per_user_hourly)
    try:
        [qvec] = await request.app.state.llm.embed([q.strip()], kind="query")
    except LLMError as exc:
        raise AppError("Search is unavailable right now.", code="capacity", status=503) from exc

    results: list[dict] = []
    if source in ("all", "pubmed", "ctgov"):
        sources = ["pubmed", "ctgov"] if source == "all" else [source]
        distance = Document.embedding.cosine_distance(qvec)
        rows = await db.execute(
            select(Document, distance.label("d"))
            .where(Document.source.in_(sources), Document.embedding.is_not(None))
            .order_by(distance)
            .limit(MAX_RESULTS)
        )
        for doc, d in rows.all():
            results.append(
                {
                    "kind": KIND[doc.source],
                    "id": doc.external_id,
                    "title": doc.title,
                    "url": doc.url,
                    "year": doc.year,
                    "venue": doc.journal or (doc.meta or {}).get("status"),
                    "snippet": snippet_of(doc.text),
                    "score": round(max(0.0, 1 - float(d)), 4),
                }
            )
    if source in ("all", "files"):
        distance = DocumentChunk.embedding.cosine_distance(qvec)
        rows = await db.execute(
            select(DocumentChunk, Document, distance.label("d"))
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(
                Document.owner_id == user.id,
                Document.source == "upload",
                DocumentChunk.embedding.is_not(None),
            )
            .order_by(distance)
            .limit(MAX_RESULTS * 3)
        )
        seen: set = set()
        for chunk, doc, d in rows.all():
            if doc.id in seen:
                continue  # best chunk per file only
            seen.add(doc.id)
            results.append(
                {
                    "kind": "file",
                    "id": str(doc.id),
                    "title": doc.title,
                    "url": None,
                    "year": None,
                    "venue": "Your upload",
                    "session_id": str(doc.session_id),
                    "snippet": snippet_of(chunk.text),
                    "score": round(max(0.0, 1 - float(d)), 4),
                }
            )
    results.sort(key=lambda r: -r["score"])
    return results[:MAX_RESULTS]
