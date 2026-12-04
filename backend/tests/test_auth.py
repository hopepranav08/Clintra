from sqlalchemy import func, select

from app.models import ChatSession, RefreshToken, User, Workspace, WorkspaceMember
from tests.helpers import DEFAULT_PASSWORD, login, make_user, prime_csrf, signup


async def test_register_sets_httponly_cookies(client):
    await prime_csrf(client)
    r = await client.post(
        "/api/auth/register",
        json={"email": "Bob@Example.com", "username": "bob_1", "password": DEFAULT_PASSWORD},
    )
    assert r.status_code == 201
    body = r.json()
    assert body["email"] == "bob@example.com"
    assert body["role"] == "user"
    assert "password" not in r.text and "hash" not in r.text
    set_cookies = r.headers.get_list("set-cookie")
    access = next(c for c in set_cookies if c.startswith("clintra_access="))
    refresh = next(c for c in set_cookies if c.startswith("clintra_refresh="))
    for c in (access, refresh):
        assert "HttpOnly" in c and "SameSite=lax" in c
    assert "Path=/api/auth" in refresh


async def test_register_duplicate_email_conflict(client):
    await signup(client)
    r = await client.post(
        "/api/auth/register",
        json={"email": "ALICE@example.com", "username": "other", "password": DEFAULT_PASSWORD},
    )
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "email_taken"


async def test_register_duplicate_username_case_insensitive(client):
    await signup(client)
    r = await client.post(
        "/api/auth/register",
        json={"email": "x@example.com", "username": "ALICE", "password": DEFAULT_PASSWORD},
    )
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "username_taken"


async def test_register_weak_password_422(client):
    await prime_csrf(client)
    for bad in ["short", "x" * 129]:
        r = await client.post(
            "/api/auth/register",
            json={"email": "c@example.com", "username": "carol", "password": bad},
        )
        assert r.status_code == 422


async def test_register_bad_username_422(client):
    await prime_csrf(client)
    r = await client.post(
        "/api/auth/register",
        json={"email": "c@example.com", "username": "no spaces!", "password": DEFAULT_PASSWORD},
    )
    assert r.status_code == 422


async def test_signup_limited_per_ip(client):
    for i in range(3):
        await signup(client, email=f"u{i}@example.com", username=f"user{i}")
    r = await client.post(
        "/api/auth/register",
        json={"email": "u9@example.com", "username": "user9", "password": DEFAULT_PASSWORD},
    )
    assert r.status_code == 429


async def test_login_by_email_and_username(client, db):
    await make_user(db, "dana@example.com", "dana")
    assert (await login(client, "dana@example.com"))["username"] == "dana"
    assert (await login(client, "DANA"))["username"] == "dana"
    me = await client.get("/api/auth/me")
    assert me.status_code == 200 and me.json()["email"] == "dana@example.com"


async def test_login_wrong_password_generic_error(client, db):
    await make_user(db, "erin@example.com", "erin")
    await prime_csrf(client)
    wrong = await client.post(
        "/api/auth/login", json={"identifier": "erin", "password": "not-the-password"}
    )
    unknown = await client.post(
        "/api/auth/login", json={"identifier": "nobody", "password": "not-the-password"}
    )
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["error"]["code"] == unknown.json()["error"]["code"] == "invalid_credentials"
    assert wrong.json()["error"]["message"] == unknown.json()["error"]["message"]


async def test_login_lockout_after_5_failures(client, db):
    await make_user(db, "finn@example.com", "finn")
    await prime_csrf(client)
    for _ in range(5):
        r = await client.post("/api/auth/login", json={"identifier": "finn", "password": "nope"})
        assert r.status_code == 401
    r = await client.post(
        "/api/auth/login", json={"identifier": "finn", "password": DEFAULT_PASSWORD}
    )
    assert r.status_code == 429


async def test_me_requires_auth(client):
    r = await client.get("/api/auth/me")
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "not_authenticated"


async def test_refresh_rotates(client):
    await signup(client)
    old_refresh = client.cookies.get("clintra_refresh", path="/api/auth")
    r = await client.post("/api/auth/refresh")
    assert r.status_code == 204
    new_refresh = client.cookies.get("clintra_refresh", path="/api/auth")
    assert new_refresh and new_refresh != old_refresh
    assert (await client.get("/api/auth/me")).status_code == 200


async def test_refresh_without_cookie_401(client):
    await prime_csrf(client)
    r = await client.post("/api/auth/refresh")
    assert r.status_code == 401


async def test_logout_revokes_refresh(client, db):
    await signup(client)
    refresh = client.cookies.get("clintra_refresh", path="/api/auth")
    r = await client.post("/api/auth/logout")
    assert r.status_code == 204
    assert (await client.get("/api/auth/me")).status_code == 401
    # The old refresh token is dead even if replayed.
    client.cookies.set("clintra_refresh", refresh, path="/api/auth")
    assert (await client.post("/api/auth/refresh")).status_code == 401


async def test_change_password_revokes_other_sessions(app, client, db):
    import httpx

    await signup(client)
    other = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")
    async with other:
        await login(other, "alice")
        r = await client.post(
            "/api/auth/change-password",
            json={"current_password": DEFAULT_PASSWORD, "new_password": "brand-new-password-1"},
        )
        assert r.status_code == 204
        assert (await other.post("/api/auth/refresh")).status_code == 401
    # The session that changed the password keeps working and can log in with the new one.
    assert (await client.get("/api/auth/me")).status_code == 200
    assert (await client.post("/api/auth/refresh")).status_code == 204
    await login(client, "alice", "brand-new-password-1")


async def test_change_password_wrong_current_401(client):
    await signup(client)
    r = await client.post(
        "/api/auth/change-password",
        json={"current_password": "wrong-password-x", "new_password": "brand-new-password-1"},
    )
    assert r.status_code == 401


async def test_delete_account_removes_data(client, db):
    user = await signup(client)
    db.add(ChatSession(user_id=user["id"], title="t"))
    ws = Workspace(name="lab", owner_id=user["id"])
    db.add(ws)
    await db.flush()
    db.add(WorkspaceMember(workspace_id=ws.id, user_id=user["id"], role="owner"))
    await db.commit()

    bad = await client.request("DELETE", "/api/auth/me", json={"password": "wrong-password-x"})
    assert bad.status_code == 401

    r = await client.request("DELETE", "/api/auth/me", json={"password": DEFAULT_PASSWORD})
    assert r.status_code == 204
    for model in (User, ChatSession, Workspace, WorkspaceMember, RefreshToken):
        count = (await db.execute(select(func.count()).select_from(model))).scalar_one()
        assert count == 0, model.__name__
    assert (await client.get("/api/auth/me")).status_code == 401
