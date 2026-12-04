"""Helpers for API tests (not fixtures)."""

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User
from app.security.passwords import hash_password

DEFAULT_PASSWORD = "a-long-enough-password"


async def prime_csrf(client: httpx.AsyncClient) -> str:
    """Fetch the CSRF cookie and send it as a header on every later request."""
    r = await client.get("/api/auth/csrf")
    token = r.json()["csrf"]
    client.headers["X-CSRF-Token"] = token
    return token


async def signup(
    client: httpx.AsyncClient,
    email: str = "alice@example.com",
    username: str = "alice",
    password: str = DEFAULT_PASSWORD,
) -> dict:
    await prime_csrf(client)
    r = await client.post(
        "/api/auth/register",
        json={"email": email, "username": username, "password": password},
    )
    assert r.status_code == 201, r.text
    return r.json()


async def make_user(
    db: AsyncSession,
    email: str,
    username: str,
    password: str = DEFAULT_PASSWORD,
    role: str = "user",
) -> User:
    user = User(email=email, username=username, password_hash=hash_password(password), role=role)
    db.add(user)
    await db.commit()
    return user


async def login(client: httpx.AsyncClient, identifier: str, password: str = DEFAULT_PASSWORD):
    await prime_csrf(client)
    r = await client.post("/api/auth/login", json={"identifier": identifier, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


# --- chat / SSE ------------------------------------------------------------------------

import json as _json  # noqa: E402
from pathlib import Path  # noqa: E402

import respx  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"
EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
CTGOV = "https://clinicaltrials.gov/api/v2/studies"


def parse_sse(text: str) -> list[tuple[str, dict]]:
    events = []
    for block in text.replace("\r\n", "\n").split("\n\n"):
        name, data = None, []
        for line in block.split("\n"):
            if line.startswith("event:"):
                name = line[6:].strip()
            elif line.startswith("data:"):
                data.append(line[5:].strip())
        if name:
            events.append((name, _json.loads("\n".join(data)) if data else {}))
    return events


def mock_literature(
    router: respx.Router,
    *,
    pubmed: str = "ok",  # ok | empty | down
    trials: str = "ok",
) -> dict[str, respx.Route]:
    """Mock PubMed and ClinicalTrials.gov with recorded fixtures."""
    routes = {}
    if pubmed == "down":
        routes["esearch"] = router.get(f"{EUTILS}/esearch.fcgi").respond(503)
    elif pubmed == "empty":
        routes["esearch"] = router.get(f"{EUTILS}/esearch.fcgi").respond(
            json={"esearchresult": {"count": "0", "idlist": []}}
        )
    else:
        routes["esearch"] = router.get(f"{EUTILS}/esearch.fcgi").respond(
            json=_json.loads((FIXTURES / "esearch.json").read_text())
        )
    routes["efetch"] = router.get(f"{EUTILS}/efetch.fcgi").respond(
        text=(FIXTURES / "efetch.xml").read_text("utf-8")
    )
    if trials == "down":
        routes["ctgov"] = router.get(CTGOV).respond(503)
    elif trials == "empty":
        routes["ctgov"] = router.get(CTGOV).respond(json={"studies": []})
    else:
        routes["ctgov"] = router.get(CTGOV).respond(
            json=_json.loads((FIXTURES / "ctgov_studies.json").read_text())
        )
    return routes


async def new_session(client, mode: str = "research") -> str:
    r = await client.post("/api/chat/sessions", json={"mode": mode})
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def ask(client, session_id: str, content: str, mode: str = "research"):
    r = await client.post(
        f"/api/chat/sessions/{session_id}/messages", json={"content": content, "mode": mode}
    )
    return r, (
        parse_sse(r.text)
        if r.headers.get("content-type", "").startswith("text/event-stream")
        else []
    )
