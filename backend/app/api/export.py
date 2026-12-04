"""Search across your chats, export a chat or its citations, import a chat."""

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response, UploadFile
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, literal_column, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_db
from ..errors import AppError
from ..models import ChatMessage, ChatSession, User
from ..schemas import SourceRef
from ..security.deps import current_user
from ..services import exporters
from .chat import SessionOut, owned_session

router = APIRouter(prefix="/api/chat", tags=["chat"])

MAX_IMPORT_MESSAGES = 500
MAX_IMPORT_CONTENT = 20_000


async def _messages(db: AsyncSession, session_id: uuid.UUID) -> list[ChatMessage]:
    rows = await db.execute(
        select(ChatMessage)
        .where(ChatMessage.session_id == session_id)
        .order_by(ChatMessage.created_at)
    )
    return list(rows.scalars())


@router.get("/search")
async def search(
    q: Annotated[str, Query(min_length=2, max_length=200)],
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    term = q.strip()
    tsq = func.websearch_to_tsquery("english", term)
    like = "%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    headline = func.ts_headline(
        "english",
        ChatMessage.content,
        tsq,
        literal_column("'StartSel=«, StopSel=», MaxWords=30, MinWords=12, MaxFragments=1'"),
    )
    rows = await db.execute(
        select(
            ChatMessage,
            ChatSession.title,
            headline.label("snippet"),
            func.ts_rank(ChatMessage.search_vector, tsq).label("rank"),
        )
        .join(ChatSession, ChatSession.id == ChatMessage.session_id)
        .where(
            ChatSession.user_id == user.id,
            or_(ChatMessage.search_vector.op("@@")(tsq), ChatMessage.content.ilike(like)),
        )
        .order_by(text("rank DESC"), ChatMessage.created_at.desc())
        .limit(30)
    )
    return [
        {
            "session_id": str(m.session_id),
            "session_title": title,
            "message_id": str(m.id),
            "role": m.role,
            "snippet": snippet if "«" in snippet else m.content[:200],
            "created_at": m.created_at.isoformat(),
        }
        for m, title, snippet, _ in rows.all()
    ]


@router.get("/sessions/{session_id}/export")
async def export_session(
    session_id: uuid.UUID,
    format: Literal["md", "json", "pdf"],
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    session = await owned_session(db, user, session_id)
    messages = await _messages(db, session_id)
    disp = {"Content-Disposition": f'attachment; filename="{exporters.filename(session, format)}"'}
    if format == "md":
        return Response(
            exporters.to_markdown(session, messages),
            media_type="text/markdown; charset=utf-8",
            headers=disp,
        )
    if format == "json":
        return Response(
            json.dumps(exporters.to_json(session, messages), indent=2),
            media_type="application/json",
            headers=disp,
        )
    return Response(exporters.to_pdf(session, messages), media_type="application/pdf", headers=disp)


@router.get("/sessions/{session_id}/citations")
async def export_citations(
    session_id: uuid.UUID,
    format: Literal["bibtex", "ris", "csv"],
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    session = await owned_session(db, user, session_id)
    sources = exporters.unique_sources(await _messages(db, session_id))
    ext, media, body = {
        "bibtex": ("bib", "application/x-bibtex", exporters.to_bibtex),
        "ris": ("ris", "application/x-research-info-systems", exporters.to_ris),
        "csv": ("csv", "text/csv", exporters.to_csv),
    }[format]
    name = exporters.filename(session, ext).replace("clintra-", "clintra-citations-")
    return Response(
        body(sources),
        media_type=f"{media}; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


class ImportedMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=MAX_IMPORT_CONTENT)
    mode: Literal["research", "hypothesis", "data"] = "research"
    sources: list[SourceRef] = Field(default_factory=list, max_length=50)


class ImportedChat(BaseModel):
    clintra_export: Literal[1]
    title: str = Field(default="Imported chat", max_length=500)
    messages: list[ImportedMessage] = Field(max_length=MAX_IMPORT_MESSAGES)


@router.post("/import", status_code=201, response_model=SessionOut)
async def import_session(
    file: UploadFile,
    request: Request,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
) -> ChatSession:
    limit = request.app.state.settings.max_import_mb * 1024 * 1024
    raw = await file.read(limit + 1)
    if len(raw) > limit:
        raise AppError(
            f"Import files can be at most {request.app.state.settings.max_import_mb} MB.",
            code="file_too_large",
            status=413,
        )
    try:
        data: Any = json.loads(raw)
        chat = ImportedChat.model_validate(data)
    except (ValueError, ValidationError) as exc:
        raise AppError(
            "That isn't a valid Clintra export file.", code="invalid_import", status=422
        ) from exc

    title = (" ".join(chat.title.split()) or "Imported chat")[:100]
    session = ChatSession(user_id=user.id, title=title)
    db.add(session)
    await db.flush()
    base = datetime.now(UTC)
    db.add_all(
        ChatMessage(
            session_id=session.id,
            role=m.role,
            content=m.content,
            mode=m.mode,
            sources=[s.model_dump() for s in m.sources],
            meta={"imported": True},
            created_at=base + timedelta(microseconds=i),
        )
        for i, m in enumerate(chat.messages)
    )
    await db.commit()
    await db.refresh(session)
    return session
