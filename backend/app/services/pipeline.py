"""One chat message, end to end, as a stream of events.

plan -> retrieve (parallel) -> ingest/embed -> rank -> generate (streamed) -> persist.

Events (Server-Sent Events, names are part of the API contract):
  status {stage, text} · plan {...} · sources {sources, failures} · cards {...}
  hypotheses {items} · token {text} · done {message_id, user_message_id, content, title,
  timings_ms} · error {code, message, resets_at?}
"""

import asyncio
import re
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..config import Settings
from ..errors import QuotaExceeded
from ..llm import prompts
from ..llm.base import (
    HypothesisSet,
    LLMClient,
    LLMError,
    LLMRateLimited,
    LLMUnavailable,
    Plan,
    Title,
)
from ..log import get_logger
from ..models import ChatMessage, ChatSession, User
from .cards import card_sources, cards_for_plan
from .citations import clean_citations
from .quotas import QuotaTicket, consume_ai, refund_ai
from .retrieval import retrieve

log = get_logger("pipeline")

LOCK_SECONDS = 120
HISTORY_MESSAGES = 6
HISTORY_CHARS = 1500
DEFAULT_TITLE = "New chat"
MSG_SOURCES_DOWN = (
    "Couldn't reach {sources}. No answer was generated, so nothing is made up. "
    "Please try again in a minute."
)
MSG_CAPACITY = "The AI model is at capacity right now. Please try again shortly."
MSG_LLM_FAILED = "The AI model failed to respond. Please try again."
_SMALLTALK = re.compile(
    r"^\s*(hi|hello|hey|hiya|yo|thanks|thank you|thx|ty|good (morning|afternoon|evening)|"
    r"bye|goodbye|who are you|what can you do|how are you)\b[\s!.?]*$",
    re.IGNORECASE,
)


_STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "between",
    "by",
    "can",
    "could",
    "do",
    "does",
    "for",
    "from",
    "has",
    "have",
    "how",
    "in",
    "is",
    "it",
    "its",
    "may",
    "might",
    "of",
    "on",
    "or",
    "should",
    "that",
    "the",
    "their",
    "there",
    "this",
    "to",
    "was",
    "what",
    "when",
    "where",
    "which",
    "who",
    "why",
    "will",
    "with",
    "would",
    "about",
    "any",
}


def keyword_query(text: str) -> str:
    """Fallback PubMed query when the planner is unavailable: AND the content words.

    Searching a whole sentence ("Why might X reduce Y?") usually matches nothing.
    """
    words = re.findall(r"[A-Za-z0-9][A-Za-z0-9-]*", text.lower())
    keep = [w for w in words if w not in _STOPWORDS and len(w) > 1][:6]
    return " AND ".join(keep) if keep else text


@dataclass
class Event:
    name: str
    data: dict[str, Any]


Emit = Callable[[Event], Awaitable[None]]


@dataclass
class Deps:
    sessionmaker: async_sessionmaker[AsyncSession]
    llm: LLMClient
    settings: Settings


@dataclass
class _Run:
    timings: dict[str, int] = field(default_factory=dict)
    started: float = field(default_factory=time.monotonic)

    def mark(self, name: str) -> None:
        self.timings[name] = int((time.monotonic() - self.started) * 1000)


class _CapacityError(Exception):
    pass


# --- session lock --------------------------------------------------------------------


async def acquire_lock(db: AsyncSession, session_id: uuid.UUID, user_id: int) -> bool:
    now = datetime.now(UTC)
    row = await db.execute(
        update(ChatSession)
        .where(
            ChatSession.id == session_id,
            ChatSession.user_id == user_id,
            (ChatSession.busy_until.is_(None)) | (ChatSession.busy_until < now),
        )
        .values(busy_until=now + timedelta(seconds=LOCK_SECONDS))
        .returning(ChatSession.id)
    )
    await db.commit()
    return row.first() is not None


async def release_lock(db: AsyncSession, session_id: uuid.UUID) -> None:
    await db.execute(
        update(ChatSession).where(ChatSession.id == session_id).values(busy_until=None)
    )
    await db.commit()


# --- helpers -------------------------------------------------------------------------


async def _history(db: AsyncSession, session_id: uuid.UUID) -> list[tuple[str, str]]:
    rows = await db.execute(
        select(ChatMessage.role, ChatMessage.content)
        .where(ChatMessage.session_id == session_id)
        .order_by(ChatMessage.created_at.desc())
        .limit(HISTORY_MESSAGES)
    )
    return [(r, c[:HISTORY_CHARS]) for r, c in reversed(rows.all())]


async def _stream(llm: LLMClient, system: str, prompt: str, emit: Emit, run: _Run) -> str:
    """Stream an answer. A 429 before any output retries once on the fast model."""
    for fast in (False, True):
        parts: list[str] = []
        try:
            async for chunk in llm.stream_text(system, prompt, fast=fast):
                if not parts:
                    run.mark("first_token")
                parts.append(chunk)
                await emit(Event("token", {"text": chunk}))
            return "".join(parts)
        except (LLMRateLimited, LLMUnavailable) as exc:
            if parts or fast:
                raise _CapacityError() from None
            log.info(
                "main model failed; retrying on fast model",
                extra={"data": {"error": type(exc).__name__}},
            )
    raise _CapacityError()


async def _title_for(llm: LLMClient, question: str) -> str:
    try:
        t = await llm.generate_json(
            prompts.TITLE_SYSTEM, f"QUESTION:\n{question}", Title, fast=True
        )
        title = " ".join(t.title.split()).strip(" .\"'")
    except LLMError:
        title = ""
    if not title:
        title = " ".join(question.split())
    return title[:60]


MAX_HYPOTHESES = 5


def hypothesis_markdown(items: list[dict]) -> str:
    if not items:
        return (
            "The retrieved sources didn't support a testable hypothesis for this question. "
            "Try a more specific question."
        )
    lines = [f"Here are {len(items)} testable hypotheses grounded in the retrieved sources:", ""]
    for i, h in enumerate(items, 1):
        cites = "".join(f"[{c}]" for c in h["citations"])
        lines.append(
            f"{i}. **{h['title']}** {cites} — *{h['confidence']} confidence.* {h['rationale']}"
        )
        lines.append(f"   - *Test it:* {h['experiment']}")
    return "\n".join(lines)


async def _hypotheses(
    llm: LLMClient,
    plan: Plan,
    sources: list,
    history: list[tuple[str, str]],
    emit: Emit,
    run: _Run,
) -> tuple[str, list[dict]]:
    await emit(Event("status", {"stage": "writing", "text": "Generating hypotheses…"}))
    prompt = prompts.render_answer_prompt(plan.corrected_query, sources, history)
    result: HypothesisSet | None = None
    for fast in (False, True):
        try:
            result = await llm.generate_json(
                prompts.HYPOTHESIS_SYSTEM, prompt, HypothesisSet, fast=fast
            )
            break
        except (LLMRateLimited, LLMUnavailable):
            if fast:
                raise _CapacityError() from None
    assert result is not None
    valid = set(range(1, len(sources) + 1))
    items = []
    for h in result.hypotheses[:MAX_HYPOTHESES]:
        h.citations = [c for c in dict.fromkeys(h.citations) if c in valid]
        items.append(h.model_dump())
    run.mark("first_token")
    await emit(Event("hypotheses", {"items": items}))
    text = hypothesis_markdown(items)
    await emit(Event("token", {"text": text}))
    return text, items


def _no_results_message(plan: Plan) -> str:
    if plan.intent == "data":
        return (
            "I couldn't find matching compound or protein records in PubChem, RCSB PDB or "
            "UniProt. Try the generic drug name, a gene symbol (e.g. EGFR) or a PDB ID."
        )
    return (
        "I couldn't find any PubMed papers or ClinicalTrials.gov studies for this question "
        f"(PubMed search: `{plan.pubmed_query or plan.corrected_query}`). Try broader terms, "
        "a different spelling, or fewer concepts at once."
    )


# --- the pipeline ----------------------------------------------------------------------


async def run_pipeline(
    deps: Deps, user: User, session_id: uuid.UUID, content: str, mode: str, emit: Emit
) -> None:
    llm, settings = deps.llm, deps.settings
    run = _Run()
    ticket: QuotaTicket | None = None
    async with deps.sessionmaker() as db:
        try:
            ticket = await consume_ai(db, settings, user)
        except QuotaExceeded as exc:
            await emit(
                Event(
                    "error",
                    {
                        "code": exc.code,
                        "message": exc.message,
                        "resets_at": exc.resets_at.isoformat(),
                    },
                )
            )
            return

        session = await db.get(ChatSession, session_id)
        assert session is not None
        history = await _history(db, session_id)
        is_first = not history
        user_msg = ChatMessage(session_id=session_id, role="user", content=content, mode=mode)
        db.add(user_msg)
        session.updated_at = datetime.now(UTC)
        await db.commit()

        produced_output = False
        try:
            # 1. Plan
            if _SMALLTALK.match(content):
                plan = Plan(
                    intent="smalltalk", corrected_query=content, pubmed_query="", trials_query=""
                )
            else:
                await emit(Event("status", {"stage": "planning", "text": "Planning the search…"}))
                try:
                    plan = await llm.generate_json(
                        prompts.PLANNER_SYSTEM,
                        prompts.render_planner_prompt(content, mode, history),
                        Plan,
                        fast=True,
                    )
                except LLMError as exc:
                    # The plan is a nicety; fall back to keywords from the question.
                    log.warning(
                        "planner failed; using keyword query",
                        extra={"data": {"error": type(exc).__name__}},
                    )
                    kw = keyword_query(content)
                    plan = Plan(
                        intent=mode,
                        corrected_query=content,
                        pubmed_query=kw,
                        trials_query=kw.replace(" AND ", " "),
                    )
                if plan.intent != "smalltalk":
                    plan.intent = mode  # the user's chosen mode wins
            run.mark("plan")

            sources: list = []
            failures: list[str] = []
            extra: dict[str, Any] = {}
            if plan.intent == "smalltalk":
                await emit(Event("status", {"stage": "writing", "text": "Replying…"}))
                text = await _stream(
                    llm, prompts.SMALLTALK_SYSTEM, f"MESSAGE:\n{content}", emit, run
                )
                produced_output = True
            else:
                await emit(
                    Event(
                        "plan",
                        plan.model_dump(
                            include={"intent", "corrected_query", "pubmed_query", "trials_query"}
                        ),
                    )
                )

                async def status(stage: str, text: str) -> None:
                    await emit(Event("status", {"stage": stage, "text": text}))

                if plan.intent == "data":
                    await status("searching", "Looking up PubChem, RCSB PDB and AlphaFold…")
                    cards = await cards_for_plan(settings, plan)
                    extra["cards"] = cards.as_dict()
                    await emit(Event("cards", extra["cards"]))
                    sources, failures = card_sources(cards), cards.failures
                else:
                    await status("searching", "Searching PubMed and ClinicalTrials.gov…")
                    retrieval = await retrieve(db, llm, settings, plan, session_id, status)
                    sources, failures = retrieval.sources, retrieval.failures
                run.mark("retrieval")
                await emit(
                    Event(
                        "sources",
                        {"sources": [s.model_dump() for s in sources], "failures": failures},
                    )
                )

                if not sources and failures:
                    await refund_ai(db, ticket)
                    ticket = None
                    await emit(
                        Event(
                            "error",
                            {
                                "code": "sources_unavailable",
                                "message": MSG_SOURCES_DOWN.format(sources=" and ".join(failures)),
                            },
                        )
                    )
                    return
                if not sources:
                    text = _no_results_message(plan)
                    await emit(Event("token", {"text": text}))
                elif plan.intent == "data":
                    await status("writing", "Summarising the records…")
                    text = await _stream(
                        llm,
                        prompts.DATA_SYSTEM,
                        prompts.render_answer_prompt(plan.corrected_query, sources, history),
                        emit,
                        run,
                    )
                    produced_output = True
                elif plan.intent == "hypothesis":
                    text, extra["hypotheses"] = await _hypotheses(
                        llm, plan, sources, history, emit, run
                    )
                    produced_output = True
                else:
                    await emit(Event("status", {"stage": "writing", "text": "Writing the answer…"}))
                    text = await _stream(
                        llm,
                        prompts.ANSWER_SYSTEM,
                        prompts.render_answer_prompt(plan.corrected_query, sources, history),
                        emit,
                        run,
                    )
                    produced_output = True

            # 2. Clean and persist
            text, invalid = clean_citations(text, len(sources))
            await emit(Event("status", {"stage": "saving", "text": "Saving…"}))
            assistant = ChatMessage(
                session_id=session_id,
                role="assistant",
                content=text,
                mode=mode,
                sources=[s.model_dump() for s in sources],
                meta={
                    "plan": plan.model_dump(),
                    "failures": failures,
                    "invalid_citations": invalid,
                    "timings_ms": run.timings,
                    **extra,
                },
            )
            db.add(assistant)
            title = None
            if is_first and session.title == DEFAULT_TITLE:
                title = await _title_for(llm, plan.corrected_query or content)
                session.title = title
            session.updated_at = datetime.now(UTC)
            await db.commit()
            run.mark("total")
            await emit(
                Event(
                    "done",
                    {
                        "message_id": str(assistant.id),
                        "user_message_id": str(user_msg.id),
                        "content": text,
                        "title": title,
                        "timings_ms": run.timings,
                    },
                )
            )
        except _CapacityError:
            if ticket and not produced_output:
                await refund_ai(db, ticket)
            await emit(
                Event(
                    "error",
                    {
                        "code": "capacity",
                        "message": MSG_CAPACITY,
                    },
                )
            )
        except LLMError:
            log.exception("llm failure")
            if ticket and not produced_output:
                await refund_ai(db, ticket)
            await emit(
                Event(
                    "error",
                    {
                        "code": "internal",
                        "message": MSG_LLM_FAILED,
                    },
                )
            )


# --- SSE transport ---------------------------------------------------------------------

_background: set[asyncio.Task] = set()
HEARTBEAT_S = 15.0


def format_sse(event: Event) -> str:
    import json

    return f"event: {event.name}\ndata: {json.dumps(event.data, default=str)}\n\n"


async def sse_stream(
    deps: Deps, user: User, session_id: uuid.UUID, content: str, mode: str
) -> AsyncIterator[str]:
    """Run the pipeline in its own task so the answer is saved even if the client leaves."""
    queue: asyncio.Queue[Event | None] = asyncio.Queue()

    async def produce() -> None:
        try:
            await run_pipeline(deps, user, session_id, content, mode, queue.put)
        except Exception:
            log.exception("pipeline crashed")
            await queue.put(
                Event("error", {"code": "internal", "message": "Something went wrong on our side."})
            )
        finally:
            async with deps.sessionmaker() as db:
                await release_lock(db, session_id)
            await queue.put(None)

    task = asyncio.create_task(produce())
    _background.add(task)
    task.add_done_callback(_background.discard)

    while True:
        try:
            event = await asyncio.wait_for(queue.get(), timeout=HEARTBEAT_S)
        except TimeoutError:
            yield ": keep-alive\n\n"
            continue
        if event is None:
            return
        yield format_sse(event)
