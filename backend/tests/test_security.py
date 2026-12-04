from datetime import timedelta

import httpx
import pytest
import time_machine
from starlette.requests import Request

from app.config import Settings
from app.errors import RateLimited
from app.main import create_app
from app.models import User
from app.security.deps import client_ip
from app.security.passwords import hash_password, verify_password
from app.security.ratelimit import hit, peek, refund
from app.security.tokens import (
    create_access_token,
    decode_access_token,
    issue_refresh,
    rotate_refresh,
)


def test_password_roundtrip_and_wrong_password():
    hashed = hash_password("correct horse battery")
    assert hashed.startswith("$argon2id$")
    assert verify_password("correct horse battery", hashed)
    assert not verify_password("wrong horse battery", hashed)


def test_access_token_roundtrip(settings):
    token = create_access_token(settings, user_id=7, role="admin")
    claims = decode_access_token(settings, token)
    assert claims is not None
    assert (claims.user_id, claims.role) == (7, "admin")


def test_access_token_expired_rejected(settings):
    with time_machine.travel("2026-01-01 12:00:00+00:00", tick=False):
        token = create_access_token(settings, user_id=1, role="user")
    with time_machine.travel("2026-01-01 12:16:00+00:00", tick=False):
        assert decode_access_token(settings, token) is None


def test_access_token_wrong_secret_rejected(settings):
    token = create_access_token(settings, user_id=1, role="user")
    other = settings.model_copy(update={"jwt_secret": "x" * 40})
    assert decode_access_token(other, token) is None


async def _make_user(db) -> User:
    user = User(email="a@example.com", username="alice", password_hash=hash_password("pw" * 6))
    db.add(user)
    await db.commit()
    return user


async def test_refresh_rotation_and_reuse_detection(db, settings):
    user = await _make_user(db)
    raw1 = await issue_refresh(db, settings, user)

    rotated = await rotate_refresh(db, settings, raw1)
    assert rotated is not None
    same_user, raw2 = rotated
    assert same_user.id == user.id and raw2 != raw1

    # Reusing the already-rotated token is treated as theft: it fails and kills raw2 too.
    assert await rotate_refresh(db, settings, raw1) is None
    assert await rotate_refresh(db, settings, raw2) is None


async def test_refresh_expired_rejected(db, settings):
    user = await _make_user(db)
    with time_machine.travel("2026-01-01 00:00:00+00:00", tick=False):
        raw = await issue_refresh(db, settings, user)
    with time_machine.travel("2026-01-09 00:00:00+00:00", tick=False):
        assert await rotate_refresh(db, settings, raw) is None


# --- middleware -------------------------------------------------------------------


@pytest.fixture
def echo_app(app):
    @app.post("/api/_echo")
    async def echo():
        return {"ok": True}

    @app.get("/api/_ping")
    async def ping():
        return {"ok": True}

    return app


async def test_csrf_cookie_issued_on_get(echo_app, client):
    r = await client.get("/api/_ping")
    assert r.status_code == 200
    assert client.cookies.get("clintra_csrf")


async def test_csrf_blocks_post_without_header(echo_app, client):
    await client.get("/api/_ping")
    r = await client.post("/api/_echo")
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "csrf_failed"


async def test_csrf_blocks_wrong_header(echo_app, client):
    await client.get("/api/_ping")
    r = await client.post("/api/_echo", headers={"X-CSRF-Token": "nope"})
    assert r.status_code == 403


async def test_csrf_blocks_foreign_origin(echo_app, client):
    await client.get("/api/_ping")
    token = client.cookies["clintra_csrf"]
    r = await client.post(
        "/api/_echo", headers={"X-CSRF-Token": token, "Origin": "https://evil.example"}
    )
    assert r.status_code == 403


async def test_csrf_allows_matching_header(echo_app, client, settings):
    await client.get("/api/_ping")
    token = client.cookies["clintra_csrf"]
    r = await client.post(
        "/api/_echo", headers={"X-CSRF-Token": token, "Origin": settings.app_origin}
    )
    assert r.status_code == 200


async def test_security_headers_present(echo_app, client):
    r = await client.get("/api/_ping")
    csp = r.headers["Content-Security-Policy"]
    assert "default-src 'self'" in csp and "frame-ancestors 'none'" in csp
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert "camera=()" in r.headers["Permissions-Policy"]


def _request(headers: dict[str, str], peer: str = "10.0.0.1") -> Request:
    scope = {
        "type": "http",
        "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
        "client": (peer, 1234),
    }
    return Request(scope)


def test_client_ip_uses_trusted_hop(settings):
    s = settings.model_copy(update={"trusted_proxy_hops": 1})
    req = _request({"X-Forwarded-For": "6.6.6.6, 1.2.3.4"})
    assert client_ip(req, s) == "1.2.3.4"


def test_client_ip_ignores_header_without_trusted_proxy(settings):
    s = settings.model_copy(update={"trusted_proxy_hops": 0})
    req = _request({"X-Forwarded-For": "6.6.6.6"}, peer="10.0.0.9")
    assert client_ip(req, s) == "10.0.0.9"


async def test_ip_rate_limit_returns_429(settings):
    app = create_app(Settings(**{**settings.model_dump(), "ip_requests_per_minute": 3}))

    @app.get("/api/_ping")
    async def ping():
        return {"ok": True}

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
        codes = [(await c.get("/api/_ping")).status_code for _ in range(4)]
    await app.state.engine.dispose()
    assert codes == [200, 200, 200, 429]


async def test_counter_hit_limit_and_refund(db):
    window = timedelta(minutes=15)
    assert await hit(db, "login:ip:1.2.3.4", window, limit=2) == 1
    assert await hit(db, "login:ip:1.2.3.4", window, limit=2) == 2
    with pytest.raises(RateLimited) as exc:
        await hit(db, "login:ip:1.2.3.4", window, limit=2)
    assert exc.value.retry_after > 0
    await refund(db, "login:ip:1.2.3.4", window)
    assert await peek(db, "login:ip:1.2.3.4", window) == 2


async def test_csrf_allows_same_origin_when_app_origin_differs(settings):
    """Cloud Run serves one service on two hostnames; same-origin requests must pass."""
    app = create_app(settings.model_copy(update={"app_origin": "https://other-name.example"}))

    @app.post("/api/_echo")
    async def echo():
        return {"ok": True}

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
        token = (await c.get("/api/auth/csrf")).json()["csrf"]
        same = await c.post(
            "/api/_echo", headers={"X-CSRF-Token": token, "Origin": "http://testserver"}
        )
        evil = await c.post(
            "/api/_echo", headers={"X-CSRF-Token": token, "Origin": "https://evil.example"}
        )
    await app.state.engine.dispose()
    assert same.status_code == 200
    assert evil.status_code == 403
