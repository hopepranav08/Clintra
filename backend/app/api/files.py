"""File uploads inside a chat: extract, chunk, embed, summarise."""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request, Response, UploadFile
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_db
from ..errors import AppError, Conflict, NotFound
from ..llm import prompts
from ..llm.base import LLMClient, LLMError, LLMRateLimited
from ..models import ChatMessage, Document, DocumentChunk, User
from ..security.deps import current_user
from ..services.citations import clean_citations
from ..services.files import (
    MAX_CHUNKS,
    STORED_TEXT_CHARS,
    chunk_text,
    clean_filename,
    detect_kind,
    extract_text,
    image_mime,
)
from ..services.pipeline import acquire_lock, release_lock
from ..services.quotas import consume_ai, refund_ai
from ..services.ranking import chunk_to_ref
from .chat import MessageOut, owned_session

router = APIRouter(prefix="/api/chat", tags=["files"])

MAX_FILES_PER_SESSION = 10
SUMMARY_CHUNKS = 8
KIND_LABEL = {"pdf": "PDF", "docx": "Word document", "text": "text file", "image": "image"}


def _file_out(doc: Document) -> dict:
    meta = doc.meta or {}
    return {
        "id": str(doc.id),
        "title": doc.title,
        "kind": meta.get("kind"),
        "pages": meta.get("pages"),
        "chunks": meta.get("chunks", 0),
        "truncated": meta.get("truncated", False),
        "created_at": doc.created_at,
    }


async def _summarise(llm: LLMClient, prompt: str) -> str | None:
    for fast in (False, True):
        try:
            return "".join(
                [c async for c in llm.stream_text(prompts.FILE_SUMMARY_SYSTEM, prompt, fast=fast)]
            )
        except LLMRateLimited:
            continue
        except LLMError:
            return None
    return None


@router.post("/sessions/{session_id}/files", status_code=201)
async def upload_file(
    session_id: uuid.UUID,
    file: UploadFile,
    request: Request,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    settings = request.app.state.settings
    llm: LLMClient = request.app.state.llm
    session = await owned_session(db, user, session_id)

    limit = settings.max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise AppError(
            f"Files can be at most {settings.max_upload_mb} MB.", code="file_too_large", status=413
        )
    if not data:
        raise AppError("The file is empty.", code="empty_file", status=422)
    name = clean_filename(file.filename)
    kind = detect_kind(data, name)
    if kind is None:
        raise AppError(
            "Upload a PDF, Word (.docx), text/Markdown file, or PNG/JPEG/WebP image.",
            code="unsupported_file",
            status=415,
        )
    existing = await db.execute(
        select(func.count())
        .select_from(Document)
        .where(Document.session_id == session_id, Document.source == "upload")
    )
    if existing.scalar_one() >= MAX_FILES_PER_SESSION:
        raise Conflict(
            f"A chat can hold at most {MAX_FILES_PER_SESSION} files.", code="too_many_files"
        )

    if not await acquire_lock(db, session_id, user.id):
        raise Conflict("This chat is busy. Try again in a moment.", code="session_busy")
    ticket = None
    try:
        ticket = await consume_ai(db, settings, user)
        pages = None
        if kind == "image":
            try:
                text = await llm.describe_image(
                    data, image_mime(data), prompts.IMAGE_DESCRIBE_PROMPT
                )
            except LLMError as exc:
                raise AppError(
                    "The AI model couldn't read the image right now.", code="capacity", status=503
                ) from exc
        else:
            text, pages = extract_text(data, kind, settings.max_pdf_pages)
        if not text.strip():
            raise AppError(
                "No text could be extracted (scanned PDFs need OCR first).",
                code="no_text",
                status=422,
            )

        all_chunks = chunk_text(text)
        chunks = all_chunks[:MAX_CHUNKS]
        try:
            vectors: list[list[float] | None] = list(await llm.embed(chunks, kind="document"))
        except LLMError:
            vectors = [None] * len(chunks)

        doc = Document(
            source="upload",
            external_id=uuid.uuid4().hex,
            title=name,
            text=text[:STORED_TEXT_CHARS],
            meta={
                "kind": kind,
                "pages": pages,
                "size": len(data),
                "chunks": len(chunks),
                "truncated": len(all_chunks) > len(chunks),
            },
            owner_id=user.id,
            session_id=session_id,
        )
        db.add(doc)
        await db.flush()
        rows = [
            DocumentChunk(document_id=doc.id, chunk_index=i, text=c, embedding=v)
            for i, (c, v) in enumerate(zip(chunks, vectors, strict=True))
        ]
        db.add_all(rows)
        await db.flush()

        refs = [chunk_to_ref(c, doc, i + 1) for i, c in enumerate(rows[:SUMMARY_CHUNKS])]
        if kind == "image":
            summary = text
        else:
            prompt = prompts.render_answer_prompt(f"Summarise the uploaded file {name}.", refs)
            summary = await _summarise(llm, prompt)
            if summary is None:
                await refund_ai(db, ticket)
                ticket = None
                summary = (
                    f"Saved **{name}**, but the AI model is busy so I couldn't summarise it "
                    "yet. You can still ask questions about it."
                )
        summary, invalid = clean_citations(summary, len(refs))

        label = KIND_LABEL[kind] + (f", {pages} pages" if pages else "")
        user_msg = ChatMessage(
            session_id=session_id,
            role="user",
            mode="research",
            content=f"📎 Uploaded **{name}** ({label})",
            meta={"file_id": str(doc.id)},
        )
        db.add(user_msg)
        await db.flush()
        assistant = ChatMessage(
            session_id=session_id,
            role="assistant",
            mode="research",
            content=summary,
            sources=[r.model_dump() for r in refs],
            meta={"file_id": str(doc.id), "invalid_citations": invalid},
        )
        db.add(assistant)
        if session.title == "New chat":
            session.title = name[:60]
        session.updated_at = datetime.now(UTC)
        await db.commit()
        await db.refresh(assistant)
        await db.refresh(doc)
        return {
            "document": _file_out(doc),
            "message": MessageOut.model_validate(assistant).model_dump(mode="json"),
        }
    except Exception:
        await db.rollback()
        if ticket is not None:
            await refund_ai(db, ticket)
        raise
    finally:
        await release_lock(db, session_id)


@router.get("/sessions/{session_id}/files")
async def list_files(
    session_id: uuid.UUID, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
) -> list[dict]:
    await owned_session(db, user, session_id)
    rows = await db.execute(
        select(Document)
        .where(Document.session_id == session_id, Document.source == "upload")
        .order_by(Document.created_at)
    )
    return [_file_out(d) for d in rows.scalars()]


@router.delete("/sessions/{session_id}/files/{document_id}", status_code=204)
async def delete_file(
    session_id: uuid.UUID,
    document_id: uuid.UUID,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    await owned_session(db, user, session_id)
    doc = await db.get(Document, document_id)
    if doc is None or doc.session_id != session_id or doc.source != "upload":
        raise NotFound("File not found.")
    await db.delete(doc)
    await db.commit()
    return Response(status_code=204)
