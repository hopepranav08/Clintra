import pytest

from app.errors import QuotaExceeded
from app.services.quotas import consume_ai, refund_ai, usage
from tests.helpers import make_user, signup


@pytest.fixture
def tight(settings):
    return settings.model_copy(
        update={"ai_per_user_daily": 2, "global_daily_ai_limit": 5, "admin_reserved_ai": 2}
    )


async def test_user_quota_exhausts_at_limit(db, tight):
    user = await make_user(db, "q@example.com", "quser")
    await consume_ai(db, tight, user)
    await consume_ai(db, tight, user)
    with pytest.raises(QuotaExceeded) as exc:
        await consume_ai(db, tight, user)
    assert exc.value.kind == "user"
    assert exc.value.resets_at.hour == 0 and exc.value.resets_at.minute == 0
    info = await usage(db, tight, user)
    assert info["used"] == 2  # the refused attempt is not counted


async def test_global_cap_blocks_users_but_not_admin_reserve(db, tight):
    users = [await make_user(db, f"g{i}@example.com", f"guser{i}") for i in range(2)]
    admin = await make_user(db, "admin@example.com", "admin1", role="admin")
    await consume_ai(db, tight, users[0])
    await consume_ai(db, tight, users[0])
    await consume_ai(db, tight, users[1])  # global now 3 = limit 5 - reserve 2
    with pytest.raises(QuotaExceeded) as exc:
        await consume_ai(db, tight, users[1])
    assert exc.value.kind == "global"
    # Admin can still use the reserved slice, up to the hard global limit.
    await consume_ai(db, tight, admin)
    await consume_ai(db, tight, admin)
    with pytest.raises(QuotaExceeded):
        await consume_ai(db, tight, admin)


async def test_refund_restores_unit(db, tight):
    user = await make_user(db, "r@example.com", "ruser")
    ticket = await consume_ai(db, tight, user)
    await refund_ai(db, ticket)
    assert (await usage(db, tight, user))["used"] == 0
    await consume_ai(db, tight, user)
    await consume_ai(db, tight, user)  # both units available again


async def test_usage_endpoint_shape(client):
    await signup(client)
    r = await client.get("/api/me/usage")
    assert r.status_code == 200
    body = r.json()
    assert body["used"] == 0
    assert body["limit"] == 20
    assert 0 <= body["global_remaining_pct"] <= 100
    assert body["resets_at"].endswith("+00:00") or body["resets_at"].endswith("Z")


async def test_usage_requires_auth(client):
    assert (await client.get("/api/me/usage")).status_code == 401
