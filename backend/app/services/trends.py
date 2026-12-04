"""Publication trend: PubMed records per publication year for a query."""

import asyncio
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from ..config import Settings
from ..connectors import pubmed
from .retrieval import cache_get, cache_put


async def publication_trend(db: AsyncSession, settings: Settings, query: str) -> dict:
    query = " ".join(query.split())
    cached = await cache_get(db, "trends", query)
    if cached is not None:
        return cached
    this_year = datetime.now(UTC).year
    years = list(range(this_year - settings.trends_years + 1, this_year + 1))
    counts = await asyncio.gather(*[pubmed.count(settings, query, y) for y in years])
    result = {
        "query": query,
        "years": [{"year": y, "count": c} for y, c in zip(years, counts, strict=True)],
        "partial_year": this_year,
    }
    await cache_put(db, "trends", query, result, settings.search_cache_hours)
    return result
