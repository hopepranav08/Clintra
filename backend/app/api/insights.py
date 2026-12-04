"""Research trends and the entity graph for an answer's papers."""

import re
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import Settings
from ..connectors import pubtator
from ..db import get_db
from ..errors import AppError
from ..models import User
from ..security.deps import current_user, get_settings_dep
from ..security.ratelimit import hit
from ..services.graph import build_graph
from ..services.retrieval import cache_get, cache_put
from ..services.trends import publication_trend

router = APIRouter(prefix="/api", tags=["insights"])

HOUR = timedelta(hours=1)
_PMIDS = re.compile(r"^\d{1,9}(,\d{1,9}){0,19}$")


@router.get("/trends")
async def trends(
    q: Annotated[str, Query(min_length=1, max_length=500)],
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
) -> dict:
    if not q.strip():
        raise AppError("Query is empty.", code="validation_error", status=422)
    await hit(db, f"insights:user:{user.id}", HOUR, settings.trends_per_user_hourly)
    return await publication_trend(db, settings, q)


@router.get("/graph")
async def graph(
    pmids: Annotated[str, Query(max_length=220)],
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
) -> dict:
    if not _PMIDS.match(pmids):
        raise AppError("Give 1-20 comma-separated PubMed IDs.", code="validation_error", status=422)
    ids = sorted(set(pmids.split(",")), key=int)
    key = ",".join(ids)
    cached = await cache_get(db, "graph", key)
    if cached is not None:
        return cached
    await hit(db, f"insights:user:{user.id}", HOUR, settings.trends_per_user_hourly)
    result = build_graph(await pubtator.annotations(settings, ids))
    await cache_put(db, "graph", key, result, settings.search_cache_hours)
    return result
