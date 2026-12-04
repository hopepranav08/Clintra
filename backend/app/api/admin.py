"""Admin dashboard data."""

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_db
from ..models import ChatMessage, ChatSession, Document, IngestionRun, User
from ..security.deps import require_admin
from ..security.ratelimit import peek
from ..services.quotas import DAY, GLOBAL_KEY

router = APIRouter(prefix="/api/admin", tags=["admin"])


async def _count(db: AsyncSession, stmt) -> int:
    return (await db.execute(stmt)).scalar_one()


@router.get("/stats")
async def stats(
    request: Request, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
) -> dict:
    settings = request.app.state.settings
    by_source = await db.execute(
        select(Document.source, func.count())
        .where(Document.source != "upload")
        .group_by(Document.source)
    )
    runs = await db.execute(select(IngestionRun).order_by(IngestionRun.started_at.desc()).limit(10))
    since = datetime.now(UTC) - timedelta(days=1)
    return {
        "documents_by_source": dict(by_source.all()),
        "uploads": await _count(
            db, select(func.count()).select_from(Document).where(Document.source == "upload")
        ),
        "embedded": await _count(
            db, select(func.count()).select_from(Document).where(Document.embedding.is_not(None))
        ),
        "users": await _count(db, select(func.count()).select_from(User)),
        "sessions": await _count(db, select(func.count()).select_from(ChatSession)),
        "messages_24h": await _count(
            db, select(func.count()).select_from(ChatMessage).where(ChatMessage.created_at >= since)
        ),
        "ai_used_today": await peek(db, GLOBAL_KEY, DAY),
        "global_limit": settings.global_daily_ai_limit,
        "admin_reserved": settings.admin_reserved_ai,
        "recent_runs": [
            {
                "id": r.id,
                "topic": r.topic,
                "trigger": r.trigger,
                "status": r.status,
                "started_at": r.started_at,
                "finished_at": r.finished_at,
                "stats": r.stats,
            }
            for r in runs.scalars()
        ],
    }
