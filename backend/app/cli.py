"""Admin command line.

uv run python -m app.cli ingest "metformin colorectal cancer" --max 100
uv run python -m app.cli make-admin you@example.com
uv run python -m app.cli list-models
uv run python -m app.cli llm-smoke
uv run python -m app.cli purge
"""

import argparse
import asyncio
import sys

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .config import Settings, get_settings
from .connectors import pubmed, trials
from .connectors.http import close_http
from .db import make_engine, make_sessionmaker
from .llm import prompts
from .llm.base import LLMClient, LLMRateLimited, Plan
from .llm.factory import make_llm
from .models import Document, User
from .security.ratelimit import purge_old_counters
from .services.ingestion import embed_text, ingest
from .services.retrieval import purge_cache


async def make_admin(sessionmaker: async_sessionmaker[AsyncSession], email: str) -> bool:
    async with sessionmaker() as db:
        result = await db.execute(
            update(User)
            .where(func.lower(User.email) == email.strip().lower())
            .values(role="admin")
            .returning(User.id)
        )
        await db.commit()
        return result.first() is not None


async def ingest_topic(
    sessionmaker: async_sessionmaker[AsyncSession],
    llm: LLMClient,
    settings: Settings,
    topic: str,
    limit: int = 100,
) -> dict:
    ids = await pubmed.search(settings, topic, retmax=limit)
    papers = []
    for i in range(0, len(ids), 100):  # EFetch accepts many ids, but keep requests modest
        papers += await pubmed.fetch(settings, ids[i : i + 100])
    found = await trials.search(settings, topic, page_size=min(limit, 100))
    async with sessionmaker() as db:
        result = await ingest(db, llm, papers, found, topic=topic, trigger="cli")
    return result.stats


async def embed_missing(
    sessionmaker: async_sessionmaker[AsyncSession],
    llm: LLMClient,
    batch: int = 40,
    pause: float = 20.0,
    max_waits: int = 30,
) -> int:
    """Embed stored papers/trials that have no embedding yet, pacing for free-tier limits."""
    done = waits = 0
    while True:
        async with sessionmaker() as db:
            rows = list(
                (
                    await db.execute(
                        select(Document)
                        .where(Document.embedding.is_(None), Document.source != "upload")
                        .limit(batch)
                    )
                ).scalars()
            )
            if not rows:
                return done
            try:
                vectors = await llm.embed([embed_text(d) for d in rows], kind="document")
            except LLMRateLimited:
                waits += 1
                if waits > max_waits:
                    return done
                print(f"rate limited; waiting {pause:.0f}s ({done} embedded so far)")
                await asyncio.sleep(pause)
                continue
            for doc, vec in zip(rows, vectors, strict=True):
                doc.embedding = vec
            await db.commit()
            done += len(rows)
            print(f"embedded {done}")


async def purge(sessionmaker: async_sessionmaker[AsyncSession]) -> None:
    async with sessionmaker() as db:
        await purge_cache(db)
        await purge_old_counters(db)


async def llm_smoke(llm: LLMClient) -> None:
    plan = await llm.generate_json(
        prompts.PLANNER_SYSTEM,
        prompts.render_planner_prompt("Does metformin lower colorectal cancer risk?", "research"),
        Plan,
    )
    print("plan:", plan.model_dump())
    vec = (await llm.embed(["metformin"], kind="query"))[0]
    print("embedding dims:", len(vec))
    text = "".join([c async for c in llm.stream_text(prompts.SMALLTALK_SYSTEM, "MESSAGE:\nhi")])
    print("stream:", text.strip()[:200])


async def _main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="app.cli")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_ingest = sub.add_parser("ingest", help="bulk-ingest a topic from PubMed and trials")
    p_ingest.add_argument("topic")
    p_ingest.add_argument("--max", type=int, default=100)
    p_admin = sub.add_parser("make-admin", help="grant the admin role")
    p_admin.add_argument("email")
    sub.add_parser("list-models", help="Gemini models available to GEMINI_API_KEY")
    sub.add_parser("llm-smoke", help="one plan, one embedding and one short stream")
    sub.add_parser("purge", help="delete expired cache entries and old counters")
    sub.add_parser("embed-missing", help="embed stored documents that have no embedding yet")
    args = parser.parse_args(argv)

    settings = get_settings()
    engine = make_engine(settings.database_url)
    sessionmaker = make_sessionmaker(engine)
    try:
        if args.cmd == "ingest":
            stats = await ingest_topic(
                sessionmaker, make_llm(settings), settings, args.topic, max(1, min(args.max, 1000))
            )
            print(stats)
        elif args.cmd == "make-admin":
            ok = await make_admin(sessionmaker, args.email)
            print("done" if ok else "no user with that email")
            return 0 if ok else 1
        elif args.cmd == "list-models":
            from .llm.gemini import GeminiLLM

            for name, actions in await GeminiLLM(settings).list_models():
                if {"generateContent", "embedContent"} & set(actions):
                    print(f"{name:55} {', '.join(actions)}")
        elif args.cmd == "llm-smoke":
            await llm_smoke(make_llm(settings))
        elif args.cmd == "embed-missing":
            print("embedded", await embed_missing(sessionmaker, make_llm(settings)))
        elif args.cmd == "purge":
            await purge(sessionmaker)
            print("purged")
        return 0
    finally:
        await close_http()
        await engine.dispose()


def main() -> None:
    sys.exit(asyncio.run(_main(sys.argv[1:])))


if __name__ == "__main__":
    main()


__all__ = ["ingest_topic", "llm_smoke", "make_admin", "purge"]
