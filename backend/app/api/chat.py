"""Chat sessions and the streamed message endpoint."""

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_db
from ..errors import Conflict, NotFound
from ..models import ChatMessage, ChatSession, User
from ..security.deps import current_user
from ..services.pipeline import Deps, acquire_lock, sse_stream

router = APIRouter(prefix="/api/chat", tags=["chat"])

Mode = Literal["research", "hypothesis", "data"]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class SessionIn(BaseModel):
    title: Title | None = None
    mode: Mode = "research"


class SessionPatch(BaseModel):
    title: Title


class SessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    mode: str
    created_at: datetime
    updated_at: datetime


class MessageIn(BaseModel):
    content: Question
    mode: Mode = "research"


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    role: str
    content: str
    mode: str
    sources: list[Any]
    meta: dict[str, Any]
    created_at: datetime


async def owned_session(db: AsyncSession, user: User, session_id: uuid.UUID) -> ChatSession:
    session = await db.get(ChatSession, session_id)
    if session is None or session.user_id != user.id:
        raise NotFound("Chat not found.")
    return session


@router.get("/sessions", response_model=list[SessionOut])
async def list_sessions(
    user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
) -> list[ChatSession]:
    rows = await db.execute(
        select(ChatSession)
        .where(ChatSession.user_id == user.id)
        .order_by(ChatSession.updated_at.desc(), ChatSession.created_at.desc())
        .limit(200)
    )
    return list(rows.scalars())


@router.post("/sessions", status_code=201, response_model=SessionOut)
async def create_session(
    body: SessionIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
) -> ChatSession:
    session = ChatSession(user_id=user.id, title=body.title or "New chat", mode=body.mode)
    db.add(session)
    await db.commit()
    await db.refresh(session)
    return session


@router.patch("/sessions/{session_id}", response_model=SessionOut)
async def rename_session(
    session_id: uuid.UUID,
    body: SessionPatch,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
) -> ChatSession:
    session = await owned_session(db, user, session_id)
    session.title = body.title
    await db.commit()
    await db.refresh(session)
    return session


@router.delete("/sessions/{session_id}", status_code=204)
async def delete_session(
    session_id: uuid.UUID, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
) -> Response:
    session = await owned_session(db, user, session_id)
    await db.delete(session)
    await db.commit()
    return Response(status_code=204)


@router.get("/sessions/{session_id}/messages", response_model=list[MessageOut])
async def list_messages(
    session_id: uuid.UUID, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
) -> list[ChatMessage]:
    await owned_session(db, user, session_id)
    rows = await db.execute(
        select(ChatMessage)
        .where(ChatMessage.session_id == session_id)
        .order_by(ChatMessage.created_at)
    )
    return list(rows.scalars())


@router.post("/sessions/{session_id}/messages")
async def send_message(
    session_id: uuid.UUID,
    body: MessageIn,
    request: Request,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    await owned_session(db, user, session_id)
    if not await acquire_lock(db, session_id, user.id):
        raise Conflict("This chat is still answering your last question.", code="session_busy")
    state = request.app.state
    deps = Deps(sessionmaker=state.sessionmaker, llm=state.llm, settings=state.settings)
    return StreamingResponse(
        sse_stream(deps, user, session_id, body.content, body.mode),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
