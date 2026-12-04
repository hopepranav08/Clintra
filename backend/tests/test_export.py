import csv
import io
import json

import httpx
import pytest

from app.models import ChatMessage
from tests.helpers import login, make_user, new_session, signup

PAPER = {
    "n": 1,
    "kind": "paper",
    "id": "24393785",
    "title": "Metformin--mode of action",
    "url": "https://pubmed.ncbi.nlm.nih.gov/24393785/",
    "year": 2014,
    "venue": "Nature reviews. Endocrinology",
    "snippet": "Abstract text.",
    "authors": ["Pernicova I", "Korbonits M"],
}
TRIAL = {
    "n": 2,
    "kind": "trial",
    "id": "NCT01632020",
    "title": "Metformin in pancreatic cancer",
    "url": "https://clinicaltrials.gov/study/NCT01632020",
    "year": 2012,
    "venue": "Terminated · Phase 2",
    "snippet": "Summary.",
    "authors": [],
}


async def seed(db, session_id: str, answer: str = "Metformin activates AMPK [1] and β-cells [2]."):
    import uuid

    sid = uuid.UUID(session_id)
    db.add(ChatMessage(session_id=sid, role="user", content="How does metformin work?"))
    await db.flush()
    db.add(ChatMessage(session_id=sid, role="assistant", content=answer, sources=[PAPER, TRIAL]))
    await db.commit()


@pytest.fixture
async def chat(client, db):
    await signup(client)
    sid = await new_session(client)
    await seed(db, sid)
    return sid


# --- search ----------------------------------------------------------------------------


async def test_search_finds_own_messages_only(app, client, chat, db):
    r = await client.get("/api/chat/search", params={"q": "AMPK"})
    assert r.status_code == 200
    hits = r.json()
    assert len(hits) == 1 and hits[0]["session_id"] == chat
    assert "AMPK" in hits[0]["snippet"] and hits[0]["role"] == "assistant"

    await make_user(db, "eve@example.com", "eve")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as other:
        await login(other, "eve")
        assert (await other.get("/api/chat/search", params={"q": "AMPK"})).json() == []


async def test_search_stemming_and_validation(client, chat):
    hits = (await client.get("/api/chat/search", params={"q": "activate"})).json()
    assert hits, "full-text search should match 'activates' for 'activate'"
    assert (await client.get("/api/chat/search", params={"q": "a"})).status_code == 422


# --- export ----------------------------------------------------------------------------


async def test_export_markdown_contains_citations(client, chat):
    r = await client.get(f"/api/chat/sessions/{chat}/export", params={"format": "md"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/markdown")
    assert "attachment;" in r.headers["content-disposition"]
    assert ".md" in r.headers["content-disposition"]
    body = r.text
    assert "How does metformin work?" in body and "activates AMPK [1]" in body
    assert "1. Metformin--mode of action" in body and "24393785" in body


async def test_export_json_schema(client, chat):
    r = await client.get(f"/api/chat/sessions/{chat}/export", params={"format": "json"})
    data = r.json()
    assert data["clintra_export"] == 1 and data["title"] == "New chat"
    assert [m["role"] for m in data["messages"]] == ["user", "assistant"]
    assert data["messages"][1]["sources"][0]["id"] == "24393785"


async def test_export_pdf_is_pdf(client, chat):
    r = await client.get(f"/api/chat/sessions/{chat}/export", params={"format": "pdf"})
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF")


async def test_export_bad_format_and_other_user(app, client, chat, db):
    r = await client.get(f"/api/chat/sessions/{chat}/export", params={"format": "exe"})
    assert r.status_code == 422
    await make_user(db, "eve@example.com", "eve")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as other:
        await login(other, "eve")
        r = await other.get(f"/api/chat/sessions/{chat}/export", params={"format": "md"})
        assert r.status_code == 404


async def test_citations_bibtex_and_ris(client, chat):
    bib = (
        await client.get(f"/api/chat/sessions/{chat}/citations", params={"format": "bibtex"})
    ).text
    assert "@article{pmid24393785," in bib
    assert "author = {Pernicova I and Korbonits M}" in bib
    assert "@misc{NCT01632020," in bib

    ris = (await client.get(f"/api/chat/sessions/{chat}/citations", params={"format": "ris"})).text
    assert "TY  - JOUR" in ris and "AU  - Pernicova I" in ris and "ER  -" in ris

    raw = (await client.get(f"/api/chat/sessions/{chat}/citations", params={"format": "csv"})).text
    rows = list(csv.DictReader(io.StringIO(raw)))
    assert [r["id"] for r in rows] == ["24393785", "NCT01632020"]


# --- import ----------------------------------------------------------------------------


async def test_import_roundtrip(client, chat):
    exported = (
        await client.get(f"/api/chat/sessions/{chat}/export", params={"format": "json"})
    ).content
    r = await client.post(
        "/api/chat/import", files={"file": ("chat.json", exported, "application/json")}
    )
    assert r.status_code == 201, r.text
    new_id = r.json()["id"]
    assert new_id != chat
    msgs = (await client.get(f"/api/chat/sessions/{new_id}/messages")).json()
    assert [m["role"] for m in msgs] == ["user", "assistant"]
    assert msgs[1]["sources"][1]["id"] == "NCT01632020"


async def test_import_rejects_bad_schema_and_oversize(client, chat, app, settings):
    bad_docs = [
        b"not json",
        json.dumps({"clintra_export": 2, "title": "x", "messages": []}).encode(),
        json.dumps(
            {"clintra_export": 1, "title": "x", "messages": [{"role": "system", "content": "hi"}]}
        ).encode(),
        json.dumps(
            {
                "clintra_export": 1,
                "title": "x",
                "messages": [{"role": "user", "content": "x" * 20001}],
            }
        ).encode(),
    ]
    for doc in bad_docs:
        r = await client.post(
            "/api/chat/import", files={"file": ("c.json", doc, "application/json")}
        )
        assert r.status_code == 422, doc[:40]

    app.state.settings = settings.model_copy(update={"max_import_mb": 1})
    big = b'{"x": "' + b"a" * (1024 * 1024 + 10) + b'"}'
    r = await client.post("/api/chat/import", files={"file": ("c.json", big, "application/json")})
    assert r.status_code == 413
