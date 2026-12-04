import uuid

import httpx
import pytest
from sqlalchemy import func, select

from app.models import ChatMessage, ChatSession, Comment, SharedItem, WorkspaceMember
from tests.helpers import login, make_user


@pytest.fixture
async def clients(app, db):
    """owner, member and outsider clients, each logged in as a different user."""
    users = {}
    for name in ("owner", "member", "outsider"):
        users[name] = await make_user(db, f"{name}@example.com", name)
    out = {}
    for name in users:
        c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")
        await login(c, name)
        out[name] = c
    out["users"] = users
    yield out
    for name in ("owner", "member", "outsider"):
        await out[name].aclose()


async def make_answer(db, user_id: int) -> str:
    session = ChatSession(user_id=user_id, title="Notes")
    db.add(session)
    await db.flush()
    db.add(ChatMessage(session_id=session.id, role="user", content="Does aspirin help?"))
    await db.flush()
    answer = ChatMessage(
        session_id=session.id,
        role="assistant",
        content="Yes, partly [1].",
        sources=[{"n": 1, "kind": "paper", "id": "1", "title": "Paper"}],
        meta={"hypotheses": [{"title": "H1"}]},
    )
    db.add(answer)
    await db.commit()
    return str(answer.id)


async def make_workspace(c, name="Lab") -> int:
    r = await c.post("/api/workspaces", json={"name": name, "description": "Our lab"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def test_create_and_list_workspaces(clients):
    owner = clients["owner"]
    wid = await make_workspace(owner)
    listed = (await owner.get("/api/workspaces")).json()
    assert [w["id"] for w in listed] == [wid]
    assert listed[0]["role"] == "owner" and listed[0]["member_count"] == 1
    detail = (await owner.get(f"/api/workspaces/{wid}")).json()
    assert detail["name"] == "Lab" and detail["role"] == "owner"


async def test_create_validation(clients):
    r = await clients["owner"].post("/api/workspaces", json={"name": "  "})
    assert r.status_code == 422


async def test_invite_by_email_and_member_sees_workspace(clients):
    owner, member = clients["owner"], clients["member"]
    wid = await make_workspace(owner)
    r = await owner.post(f"/api/workspaces/{wid}/members", json={"email": "MEMBER@example.com"})
    assert r.status_code == 201
    assert [w["id"] for w in (await member.get("/api/workspaces")).json()] == [wid]
    members = (await member.get(f"/api/workspaces/{wid}/members")).json()
    assert {m["username"] for m in members} == {"owner", "member"}
    assert all("email" not in m for m in members)

    again = await owner.post(f"/api/workspaces/{wid}/members", json={"email": "member@example.com"})
    assert again.status_code == 409
    unknown = await owner.post(f"/api/workspaces/{wid}/members", json={"email": "no@example.com"})
    assert unknown.status_code == 404 and unknown.json()["error"]["code"] == "user_not_found"


async def test_member_cannot_rename_delete_or_invite(clients):
    owner, member = clients["owner"], clients["member"]
    wid = await make_workspace(owner)
    await owner.post(f"/api/workspaces/{wid}/members", json={"email": "member@example.com"})
    assert (await member.patch(f"/api/workspaces/{wid}", json={"name": "X"})).status_code == 403
    assert (await member.delete(f"/api/workspaces/{wid}")).status_code == 403
    r = await member.post(f"/api/workspaces/{wid}/members", json={"email": "outsider@example.com"})
    assert r.status_code == 403
    r = await owner.patch(f"/api/workspaces/{wid}", json={"name": "Renamed lab"})
    assert r.status_code == 200 and r.json()["name"] == "Renamed lab"


async def test_share_requires_own_assistant_message(clients, db):
    owner, member = clients["owner"], clients["member"]
    users = clients["users"]
    wid = await make_workspace(owner)
    await owner.post(f"/api/workspaces/{wid}/members", json={"email": "member@example.com"})

    mine = await make_answer(db, users["owner"].id)
    theirs = await make_answer(db, users["outsider"].id)
    r = await owner.post(f"/api/workspaces/{wid}/items", json={"message_id": theirs})
    assert r.status_code == 404
    r = await owner.post(f"/api/workspaces/{wid}/items", json={"message_id": str(uuid.uuid4())})
    assert r.status_code == 404

    r = await owner.post(
        f"/api/workspaces/{wid}/items", json={"message_id": mine, "note": "Worth a look"}
    )
    assert r.status_code == 201, r.text
    items = (await member.get(f"/api/workspaces/{wid}/items")).json()
    assert len(items) == 1
    snap = items[0]["snapshot"]
    assert snap["question"] == "Does aspirin help?" and snap["answer"] == "Yes, partly [1]."
    assert snap["sources"][0]["id"] == "1" and snap["hypotheses"] == [{"title": "H1"}]
    assert items[0]["shared_by"] == "owner" and items[0]["note"] == "Worth a look"


async def test_comment_edit_delete_permissions(clients, db):
    owner, member, users = clients["owner"], clients["member"], clients["users"]
    wid = await make_workspace(owner)
    await owner.post(f"/api/workspaces/{wid}/members", json={"email": "member@example.com"})
    item = (
        await owner.post(
            f"/api/workspaces/{wid}/items",
            json={"message_id": await make_answer(db, users["owner"].id)},
        )
    ).json()
    base = f"/api/workspaces/{wid}/items/{item['id']}/comments"

    c1 = (await member.post(base, json={"content": "Interesting!"})).json()
    c2 = (await owner.post(base, json={"content": "Agreed."})).json()
    listed = (await member.get(base)).json()
    assert [c["content"] for c in listed] == ["Interesting!", "Agreed."]
    assert listed[0]["author"] == "member"

    assert (
        await owner.patch(f"/api/comments/{c1['id']}", json={"content": "x"})
    ).status_code == 403
    r = await member.patch(f"/api/comments/{c1['id']}", json={"content": "Very interesting!"})
    assert r.status_code == 200 and r.json()["content"] == "Very interesting!"
    assert (await member.delete(f"/api/comments/{c2['id']}")).status_code == 403
    assert (await owner.delete(f"/api/comments/{c1['id']}")).status_code == 204  # owner moderates
    assert (await owner.post(base, json={"content": " "})).status_code == 422


async def test_leave_workspace(clients):
    owner, member, users = clients["owner"], clients["member"], clients["users"]
    wid = await make_workspace(owner)
    await owner.post(f"/api/workspaces/{wid}/members", json={"email": "member@example.com"})
    r = await member.delete(f"/api/workspaces/{wid}/members/{users['member'].id}")
    assert r.status_code == 204
    assert (await member.get("/api/workspaces")).json() == []
    # The owner can't leave their own workspace (they delete it instead).
    r = await owner.delete(f"/api/workspaces/{wid}/members/{users['owner'].id}")
    assert r.status_code == 409


async def test_owner_removes_member(clients):
    owner, member, users = clients["owner"], clients["member"], clients["users"]
    wid = await make_workspace(owner)
    await owner.post(f"/api/workspaces/{wid}/members", json={"email": "member@example.com"})
    r = await owner.delete(f"/api/workspaces/{wid}/members/{users['member'].id}")
    assert r.status_code == 204
    assert (await member.get(f"/api/workspaces/{wid}")).status_code == 404


async def test_owner_delete_cascades(clients, db):
    owner, users = clients["owner"], clients["users"]
    wid = await make_workspace(owner)
    item = (
        await owner.post(
            f"/api/workspaces/{wid}/items",
            json={"message_id": await make_answer(db, users["owner"].id)},
        )
    ).json()
    await owner.post(f"/api/workspaces/{wid}/items/{item['id']}/comments", json={"content": "hi"})
    assert (await owner.delete(f"/api/workspaces/{wid}")).status_code == 204
    for model in (SharedItem, Comment, WorkspaceMember):
        n = (await db.execute(select(func.count()).select_from(model))).scalar_one()
        assert n == 0, model.__name__


async def test_non_member_gets_404_everywhere(clients, db):
    owner, outsider, users = clients["owner"], clients["outsider"], clients["users"]
    wid = await make_workspace(owner)
    item = (
        await owner.post(
            f"/api/workspaces/{wid}/items",
            json={"message_id": await make_answer(db, users["owner"].id)},
        )
    ).json()
    comment = (
        await owner.post(
            f"/api/workspaces/{wid}/items/{item['id']}/comments", json={"content": "secret"}
        )
    ).json()
    mine = await make_answer(db, users["outsider"].id)
    calls = [
        ("GET", f"/api/workspaces/{wid}", None),
        ("PATCH", f"/api/workspaces/{wid}", {"name": "x"}),
        ("DELETE", f"/api/workspaces/{wid}", None),
        ("GET", f"/api/workspaces/{wid}/members", None),
        ("POST", f"/api/workspaces/{wid}/members", {"email": "outsider@example.com"}),
        ("DELETE", f"/api/workspaces/{wid}/members/{users['owner'].id}", None),
        ("GET", f"/api/workspaces/{wid}/items", None),
        ("POST", f"/api/workspaces/{wid}/items", {"message_id": mine}),
        ("DELETE", f"/api/workspaces/{wid}/items/{item['id']}", None),
        ("GET", f"/api/workspaces/{wid}/items/{item['id']}/comments", None),
        ("POST", f"/api/workspaces/{wid}/items/{item['id']}/comments", {"content": "x"}),
        ("PATCH", f"/api/comments/{comment['id']}", {"content": "x"}),
        ("DELETE", f"/api/comments/{comment['id']}", None),
    ]
    for method, url, body in calls:
        r = await outsider.request(method, url, json=body)
        assert r.status_code == 404, (method, url, r.status_code)
