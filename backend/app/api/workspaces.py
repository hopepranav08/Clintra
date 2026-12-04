"""Team workspaces: members, shared answers and comment threads.

Authorization rule: anyone who is not a member gets 404 for everything in a workspace, so
outsiders can't even learn that it exists. Members who lack a permission get 403.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, EmailStr, StringConstraints
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_db
from ..errors import Conflict, Forbidden, NotFound
from ..models import (
    ChatMessage,
    ChatSession,
    Comment,
    SharedItem,
    User,
    Workspace,
    WorkspaceMember,
)
from ..security.deps import current_user
from ..security.ratelimit import hit

router = APIRouter(tags=["workspaces"])

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Desc = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
INVITE_WINDOW = timedelta(hours=1)
INVITES_PER_HOUR = 30


class WorkspaceIn(BaseModel):
    name: Name
    description: Desc | None = None


class WorkspacePatch(BaseModel):
    name: Name | None = None
    description: Desc | None = None


class InviteIn(BaseModel):
    email: EmailStr


class ShareIn(BaseModel):
    message_id: uuid.UUID
    note: Note | None = None


class CommentIn(BaseModel):
    content: Text


async def workspace_for(
    db: AsyncSession, user: User, workspace_id: int, *, owner: bool = False
) -> tuple[Workspace, str]:
    row = (
        await db.execute(
            select(Workspace, WorkspaceMember.role)
            .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
            .where(Workspace.id == workspace_id, WorkspaceMember.user_id == user.id)
        )
    ).first()
    if row is None:
        raise NotFound("Workspace not found.")
    ws, role = row
    if owner and role != "owner":
        raise Forbidden("Only the workspace owner can do that.")
    return ws, role


async def _ws_out(db: AsyncSession, ws: Workspace, role: str) -> dict:
    members = (
        await db.execute(
            select(func.count())
            .select_from(WorkspaceMember)
            .where(WorkspaceMember.workspace_id == ws.id)
        )
    ).scalar_one()
    items = (
        await db.execute(
            select(func.count()).select_from(SharedItem).where(SharedItem.workspace_id == ws.id)
        )
    ).scalar_one()
    return {
        "id": ws.id,
        "name": ws.name,
        "description": ws.description,
        "role": role,
        "member_count": members,
        "item_count": items,
        "created_at": ws.created_at,
    }


# --- workspaces ---------------------------------------------------------------------


@router.get("/api/workspaces")
async def list_workspaces(
    user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
) -> list[dict]:
    rows = await db.execute(
        select(Workspace, WorkspaceMember.role)
        .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
        .where(WorkspaceMember.user_id == user.id)
        .order_by(Workspace.created_at.desc())
    )
    return [await _ws_out(db, ws, role) for ws, role in rows.all()]


@router.post("/api/workspaces", status_code=201)
async def create_workspace(
    body: WorkspaceIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
) -> dict:
    ws = Workspace(name=body.name, description=body.description or None, owner_id=user.id)
    db.add(ws)
    await db.flush()
    db.add(WorkspaceMember(workspace_id=ws.id, user_id=user.id, role="owner"))
    await db.commit()
    await db.refresh(ws)
    return await _ws_out(db, ws, "owner")


@router.get("/api/workspaces/{workspace_id}")
async def get_workspace(
    workspace_id: int, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
) -> dict:
    ws, role = await workspace_for(db, user, workspace_id)
    return await _ws_out(db, ws, role)


@router.patch("/api/workspaces/{workspace_id}")
async def update_workspace(
    workspace_id: int,
    body: WorkspacePatch,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    ws, role = await workspace_for(db, user, workspace_id, owner=True)
    if body.name is not None:
        ws.name = body.name
    if body.description is not None:
        ws.description = body.description or None
    await db.commit()
    return await _ws_out(db, ws, role)


@router.delete("/api/workspaces/{workspace_id}", status_code=204)
async def delete_workspace(
    workspace_id: int, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
) -> Response:
    ws, _ = await workspace_for(db, user, workspace_id, owner=True)
    await db.delete(ws)
    await db.commit()
    return Response(status_code=204)


# --- members -------------------------------------------------------------------------


@router.get("/api/workspaces/{workspace_id}/members")
async def list_members(
    workspace_id: int, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
) -> list[dict]:
    await workspace_for(db, user, workspace_id)
    rows = await db.execute(
        select(
            User.id, User.username, User.full_name, WorkspaceMember.role, WorkspaceMember.joined_at
        )
        .join(WorkspaceMember, WorkspaceMember.user_id == User.id)
        .where(WorkspaceMember.workspace_id == workspace_id)
        .order_by(WorkspaceMember.joined_at)
    )
    return [
        {"user_id": uid, "username": un, "full_name": fn, "role": role, "joined_at": j}
        for uid, un, fn, role, j in rows.all()
    ]


@router.post("/api/workspaces/{workspace_id}/members", status_code=201)
async def invite_member(
    workspace_id: int,
    body: InviteIn,
    request: Request,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await workspace_for(db, user, workspace_id, owner=True)
    await hit(db, f"invite:user:{user.id}", INVITE_WINDOW, INVITES_PER_HOUR)
    invitee = (
        await db.execute(select(User).where(User.email == body.email.lower()))
    ).scalar_one_or_none()
    if invitee is None:
        raise NotFound(
            "No Clintra account uses that email. Ask them to sign up first.", code="user_not_found"
        )
    if await db.get(WorkspaceMember, (workspace_id, invitee.id)):
        raise Conflict("They're already a member.", code="already_member")
    member = WorkspaceMember(workspace_id=workspace_id, user_id=invitee.id, role="member")
    db.add(member)
    await db.commit()
    return {
        "user_id": invitee.id,
        "username": invitee.username,
        "full_name": invitee.full_name,
        "role": "member",
        "joined_at": member.joined_at,
    }


@router.delete("/api/workspaces/{workspace_id}/members/{user_id}", status_code=204)
async def remove_member(
    workspace_id: int,
    user_id: int,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    _, role = await workspace_for(db, user, workspace_id)
    if user_id == user.id:
        if role == "owner":
            raise Conflict(
                "Owners can't leave their workspace; delete it instead.", code="owner_cannot_leave"
            )
    elif role != "owner":
        raise Forbidden("Only the workspace owner can remove members.")
    member = await db.get(WorkspaceMember, (workspace_id, user_id))
    if member is None:
        raise NotFound("Member not found.")
    await db.delete(member)
    await db.commit()
    return Response(status_code=204)


# --- shared items ----------------------------------------------------------------------


async def _item(db: AsyncSession, workspace_id: int, item_id: int) -> SharedItem:
    item = await db.get(SharedItem, item_id)
    if item is None or item.workspace_id != workspace_id:
        raise NotFound("Shared item not found.")
    return item


@router.get("/api/workspaces/{workspace_id}/items")
async def list_items(
    workspace_id: int, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
) -> list[dict]:
    await workspace_for(db, user, workspace_id)
    comment_count = (
        select(func.count())
        .select_from(Comment)
        .where(Comment.shared_item_id == SharedItem.id)
        .scalar_subquery()
    )
    rows = await db.execute(
        select(SharedItem, User.username, comment_count)
        .join(User, User.id == SharedItem.shared_by)
        .where(SharedItem.workspace_id == workspace_id)
        .order_by(SharedItem.created_at.desc())
    )
    return [
        {
            "id": it.id,
            "snapshot": it.snapshot,
            "note": it.note,
            "shared_by": name,
            "shared_by_id": it.shared_by,
            "comment_count": n,
            "created_at": it.created_at,
        }
        for it, name, n in rows.all()
    ]


@router.post("/api/workspaces/{workspace_id}/items", status_code=201)
async def share_item(
    workspace_id: int,
    body: ShareIn,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await workspace_for(db, user, workspace_id)
    row = (
        await db.execute(
            select(ChatMessage)
            .join(ChatSession, ChatSession.id == ChatMessage.session_id)
            .where(
                ChatMessage.id == body.message_id,
                ChatSession.user_id == user.id,
                ChatMessage.role == "assistant",
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise NotFound("Answer not found.")
    question = (
        await db.execute(
            select(ChatMessage.content)
            .where(
                ChatMessage.session_id == row.session_id,
                ChatMessage.role == "user",
                ChatMessage.created_at < row.created_at,
            )
            .order_by(ChatMessage.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    meta = row.meta or {}
    snapshot = {
        "question": question or "",
        "answer": row.content,
        "sources": row.sources,
        "mode": row.mode,
        "hypotheses": meta.get("hypotheses"),
        "cards": meta.get("cards"),
    }
    item = SharedItem(
        workspace_id=workspace_id, shared_by=user.id, snapshot=snapshot, note=body.note or None
    )
    db.add(item)
    await db.commit()
    await db.refresh(item)
    return {
        "id": item.id,
        "snapshot": item.snapshot,
        "note": item.note,
        "shared_by": user.username,
        "shared_by_id": user.id,
        "comment_count": 0,
        "created_at": item.created_at,
    }


@router.delete("/api/workspaces/{workspace_id}/items/{item_id}", status_code=204)
async def delete_item(
    workspace_id: int,
    item_id: int,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    _, role = await workspace_for(db, user, workspace_id)
    item = await _item(db, workspace_id, item_id)
    if item.shared_by != user.id and role != "owner":
        raise Forbidden("Only the person who shared it or the owner can remove it.")
    await db.delete(item)
    await db.commit()
    return Response(status_code=204)


# --- comments ------------------------------------------------------------------------


def _comment_out(c: Comment, author: str) -> dict:
    return {
        "id": c.id,
        "content": c.content,
        "author": author,
        "author_id": c.user_id,
        "created_at": c.created_at,
        "updated_at": c.updated_at,
    }


@router.get("/api/workspaces/{workspace_id}/items/{item_id}/comments")
async def list_comments(
    workspace_id: int,
    item_id: int,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    await workspace_for(db, user, workspace_id)
    await _item(db, workspace_id, item_id)
    rows = await db.execute(
        select(Comment, User.username)
        .join(User, User.id == Comment.user_id)
        .where(Comment.shared_item_id == item_id)
        .order_by(Comment.created_at, Comment.id)
    )
    return [_comment_out(c, name) for c, name in rows.all()]


@router.post("/api/workspaces/{workspace_id}/items/{item_id}/comments", status_code=201)
async def add_comment(
    workspace_id: int,
    item_id: int,
    body: CommentIn,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await workspace_for(db, user, workspace_id)
    await _item(db, workspace_id, item_id)
    comment = Comment(shared_item_id=item_id, user_id=user.id, content=body.content)
    db.add(comment)
    await db.commit()
    await db.refresh(comment)
    return _comment_out(comment, user.username)


async def _comment_with_role(db: AsyncSession, user: User, comment_id: int) -> tuple[Comment, str]:
    row = (
        await db.execute(
            select(Comment, WorkspaceMember.role)
            .join(SharedItem, SharedItem.id == Comment.shared_item_id)
            .join(WorkspaceMember, WorkspaceMember.workspace_id == SharedItem.workspace_id)
            .where(Comment.id == comment_id, WorkspaceMember.user_id == user.id)
        )
    ).first()
    if row is None:
        raise NotFound("Comment not found.")
    return row[0], row[1]


@router.patch("/api/comments/{comment_id}")
async def edit_comment(
    comment_id: int,
    body: CommentIn,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    comment, _ = await _comment_with_role(db, user, comment_id)
    if comment.user_id != user.id:
        raise Forbidden("You can only edit your own comments.")
    comment.content = body.content
    comment.updated_at = datetime.now(UTC)
    await db.commit()
    return _comment_out(comment, user.username)


@router.delete("/api/comments/{comment_id}", status_code=204)
async def delete_comment(
    comment_id: int, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
) -> Response:
    comment, role = await _comment_with_role(db, user, comment_id)
    if comment.user_id != user.id and role != "owner":
        raise Forbidden("Only the author or the workspace owner can delete this comment.")
    await db.delete(comment)
    await db.commit()
    return Response(status_code=204)
