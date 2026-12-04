from datetime import UTC, datetime, timedelta

import pytest
import respx
from sqlalchemy import select, update

from app.connectors import http as http_mod
from app.models import ChatMessage, ChatSession
from app.services.citations import clean_citations
from tests.helpers import ask, mock_literature, new_session, signup


@pytest.fixture(autouse=True)
def fast_retries(monkeypatch):
    monkeypatch.setattr(http_mod, "RETRY_BACKOFF", (0.0, 0.0))
    http_mod.reset_limiters()


@pytest.fixture
async def chat(client):
    await signup(client)
    return client, await new_session(client)


def names(events):
    return [e for e, _ in events]


def payload(events, name):
    return next(d for e, d in events if e == name)


# --- citations ---------------------------------------------------------------------


def test_clean_citations_removes_out_of_range():
    text, invalid = clean_citations("A [1]. B [7]. C [2, 9]. D [3][0].", 3)
    assert text == "A [1]. B. C [2]. D [3]."
    assert invalid == [7, 9, 0]


def test_clean_citations_keeps_markdown_links():
    text, invalid = clean_citations("See [the paper](https://x.org) [2].", 2)
    assert text == "See [the paper](https://x.org) [2]."
    assert invalid == []


# --- validation ----------------------------------------------------------------------


async def test_question_validation(chat):
    client, sid = chat
    for bad in ["", "   \n ", "x" * 2001]:
        r, _ = await ask(client, sid, bad)
        assert r.status_code == 422
    r, _ = await ask(client, sid, "valid question", mode="nonsense")
    assert r.status_code == 422


# --- the happy path ------------------------------------------------------------------


@respx.mock
async def test_stream_event_order(chat):
    client, sid = chat
    mock_literature(respx.mock)
    r, events = await ask(client, sid, "Does metformin reduce cancer risk?")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/event-stream")
    seq = names(events)
    assert seq[0] == "status" and payload(events, "status")["stage"] == "planning"
    assert seq.index("plan") < seq.index("sources") < seq.index("token") < seq.index("done")
    assert seq[-1] == "done"
    assert "error" not in seq
    sources = payload(events, "sources")["sources"]
    assert [s["n"] for s in sources] == list(range(1, len(sources) + 1))
    assert {s["kind"] for s in sources} == {"paper", "trial"}
    assert all("context" not in s for s in sources)


@respx.mock
async def test_messages_persisted_with_sources(chat, db):
    client, sid = chat
    mock_literature(respx.mock)
    _, events = await ask(client, sid, "metformin and cancer")
    done = payload(events, "done")
    msgs = (await client.get(f"/api/chat/sessions/{sid}/messages")).json()
    assert [m["role"] for m in msgs] == ["user", "assistant"]
    assert msgs[1]["id"] == done["message_id"] and msgs[0]["id"] == done["user_message_id"]
    assert msgs[1]["sources"] and msgs[1]["content"] == done["content"]
    assert "[1]" in msgs[1]["content"]
    assert msgs[1]["meta"]["plan"]["pubmed_query"]


@respx.mock
async def test_first_message_sets_title(chat):
    client, sid = chat
    mock_literature(respx.mock)
    _, events = await ask(client, sid, "metformin and colorectal cancer prevention")
    assert payload(events, "done")["title"]
    session = (await client.get("/api/chat/sessions")).json()[0]
    assert session["title"] != "New chat"


@respx.mock
async def test_smalltalk_skips_retrieval(chat):
    client, sid = chat
    routes = mock_literature(respx.mock)
    _, events = await ask(client, sid, "hello!")
    assert "sources" not in names(events) and names(events)[-1] == "done"
    assert routes["esearch"].call_count == 0 and routes["ctgov"].call_count == 0
    assert payload(events, "done")["content"]


@respx.mock
async def test_non_english_question_streams(chat):
    client, sid = chat
    mock_literature(respx.mock)
    _, events = await ask(client, sid, "¿La metformina reduce el riesgo de cáncer? 🧪")
    assert names(events)[-1] == "done"


# --- honesty when sources fail -----------------------------------------------------


@respx.mock
async def test_pubmed_down_reports_failure_and_uses_trials(chat):
    client, sid = chat
    mock_literature(respx.mock, pubmed="down")
    _, events = await ask(client, sid, "metformin cancer")
    src = payload(events, "sources")
    assert src["failures"] == ["PubMed"]
    assert src["sources"] and {s["kind"] for s in src["sources"]} == {"trial"}
    assert names(events)[-1] == "done"


@respx.mock
async def test_all_sources_down_no_fake_citations(chat):
    client, sid = chat
    mock_literature(respx.mock, pubmed="down", trials="down")
    _, events = await ask(client, sid, "metformin cancer")
    err = payload(events, "error")
    assert err["code"] == "sources_unavailable"
    assert "PubMed" in err["message"] and "ClinicalTrials.gov" in err["message"]
    assert "done" not in names(events)
    msgs = (await client.get(f"/api/chat/sessions/{sid}/messages")).json()
    assert all(m["role"] == "user" for m in msgs)


@respx.mock
async def test_zero_results_answers_honestly(chat):
    client, sid = chat
    mock_literature(respx.mock, pubmed="empty", trials="empty")
    _, events = await ask(client, sid, "zzqx unobtainium therapy")
    assert payload(events, "sources")["sources"] == []
    content = payload(events, "done")["content"]
    assert "couldn't find" in content.lower()
    assert "[" not in content


@respx.mock
async def test_invalid_citations_removed(chat, app):
    client, sid = chat
    mock_literature(respx.mock)
    app.state.llm.next_text = "Real claim [1]. Invented claim [42]."
    _, events = await ask(client, sid, "metformin cancer")
    done = payload(events, "done")
    assert done["content"] == "Real claim [1]. Invented claim."
    msgs = (await client.get(f"/api/chat/sessions/{sid}/messages")).json()
    assert msgs[1]["meta"]["invalid_citations"] == [42]


# --- concurrency, capacity and quota -------------------------------------------------


async def test_concurrent_send_rejected(chat, db):
    client, sid = chat
    await db.execute(
        update(ChatSession).values(busy_until=datetime.now(UTC) + timedelta(seconds=60))
    )
    await db.commit()
    r, _ = await ask(client, sid, "metformin cancer")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "session_busy"


@respx.mock
async def test_lock_released_after_answer(chat, db):
    client, sid = chat
    mock_literature(respx.mock)
    await ask(client, sid, "metformin cancer")
    busy = (await db.execute(select(ChatSession.busy_until))).scalar_one()
    assert busy is None
    r, _ = await ask(client, sid, "and in children?")
    assert r.status_code == 200


@respx.mock
async def test_rate_limited_llm_falls_back_to_fast_model(chat, app, client):
    _, sid = chat
    mock_literature(respx.mock)
    app.state.llm.fail_queue["stream"] = ["rate_limit"]
    _, events = await ask(client, sid, "metformin cancer")
    assert names(events)[-1] == "done"
    assert ("stream", True) in app.state.llm.calls
    assert (await client.get("/api/me/usage")).json()["used"] == 1


@respx.mock
async def test_rate_limited_llm_falls_back_then_refunds(chat, app, client):
    _, sid = chat
    mock_literature(respx.mock)
    app.state.llm.fail_queue["stream"] = ["rate_limit", "rate_limit"]
    _, events = await ask(client, sid, "metformin cancer")
    assert payload(events, "error")["code"] == "capacity"
    assert (await client.get("/api/me/usage")).json()["used"] == 0


@respx.mock
async def test_quota_exhausted_returns_error_event(chat, app, client, settings):
    _, sid = chat
    mock_literature(respx.mock)
    app.state.settings = settings.model_copy(update={"ai_per_user_daily": 1})
    await ask(client, sid, "metformin cancer")
    _, events = await ask(client, sid, "aspirin cancer")
    err = payload(events, "error")
    assert err["code"] == "quota" and err["resets_at"]
    assert names(events) == ["error"]


@respx.mock
async def test_history_passed_to_planner(chat, app, db):
    client, sid = chat
    mock_literature(respx.mock)
    await ask(client, sid, "metformin and colorectal cancer")
    await ask(client, sid, "what about in children?")
    rows = (await db.execute(select(ChatMessage).order_by(ChatMessage.created_at))).scalars()
    assert [m.role for m in rows] == ["user", "assistant", "user", "assistant"]


def test_keyword_query_fallback():
    from app.services.pipeline import keyword_query

    assert keyword_query("Why might GLP-1 agonists reduce alcohol use?") == (
        "glp-1 AND agonists AND reduce AND alcohol AND use"
    )
    assert keyword_query("???") == "???"


@respx.mock
async def test_planner_failure_searches_keywords(chat, app):
    client, sid = chat
    routes = mock_literature(respx.mock)
    app.state.llm.fail_queue["json"] = ["unavailable"]
    _, events = await ask(client, sid, "Why might GLP-1 agonists reduce alcohol use?")
    assert (
        payload(events, "plan")["pubmed_query"]
        == "glp-1 AND agonists AND reduce AND alcohol AND use"
    )
    assert routes["esearch"].called
    assert names(events)[-1] == "done"
