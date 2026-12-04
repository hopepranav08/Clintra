import httpx
import pytest

from tests.helpers import login, make_user, new_session, signup


async def test_session_crud(client):
    await signup(client)
    sid = await new_session(client)

    listed = (await client.get("/api/chat/sessions")).json()
    assert [s["id"] for s in listed] == [sid]
    assert listed[0]["title"] == "New chat" and listed[0]["mode"] == "research"

    r = await client.patch(f"/api/chat/sessions/{sid}", json={"title": "  Metformin notes  "})
    assert r.status_code == 200 and r.json()["title"] == "Metformin notes"

    assert (await client.get(f"/api/chat/sessions/{sid}/messages")).json() == []

    assert (await client.delete(f"/api/chat/sessions/{sid}")).status_code == 204
    assert (await client.get("/api/chat/sessions")).json() == []


async def test_session_list_newest_first(client):
    await signup(client)
    a = await new_session(client)
    b = await new_session(client)
    ids = [s["id"] for s in (await client.get("/api/chat/sessions")).json()]
    assert ids == [b, a]


async def test_rename_validation(client):
    await signup(client)
    sid = await new_session(client)
    for bad in ["", "   ", "x" * 101]:
        r = await client.patch(f"/api/chat/sessions/{sid}", json={"title": bad})
        assert r.status_code == 422


async def test_sessions_require_auth(client):
    assert (await client.get("/api/chat/sessions")).status_code == 401


@pytest.fixture
async def other_client(app):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as c:
        yield c


async def test_other_users_session_404(client, other_client, db):
    await signup(client)
    sid = await new_session(client)
    await make_user(db, "mallory@example.com", "mallory")
    await login(other_client, "mallory")

    calls = [
        other_client.get(f"/api/chat/sessions/{sid}/messages"),
        other_client.patch(f"/api/chat/sessions/{sid}", json={"title": "pwned"}),
        other_client.delete(f"/api/chat/sessions/{sid}"),
        other_client.post(
            f"/api/chat/sessions/{sid}/messages", json={"content": "hi", "mode": "research"}
        ),
    ]
    for call in calls:
        r = await call
        assert r.status_code == 404, r.request.method
    # Still intact for its owner.
    assert len((await client.get("/api/chat/sessions")).json()) == 1


async def test_bad_session_id_is_404_or_422(client):
    await signup(client)
    r = await client.get("/api/chat/sessions/not-a-uuid/messages")
    assert r.status_code == 422
    r = await client.get("/api/chat/sessions/00000000-0000-0000-0000-000000000000/messages")
    assert r.status_code == 404
