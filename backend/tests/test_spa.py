import httpx
import pytest

from app.main import create_app


@pytest.fixture
async def spa_client(settings, tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><title>Clintra</title>")
    (tmp_path / "assets" / "app-abc123.js").write_text("console.log(1)")
    (tmp_path / "favicon.svg").write_text("<svg/>")
    app = create_app(settings.model_copy(update={"static_dir": str(tmp_path)}))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as c:
        yield c
    await app.state.engine.dispose()


async def test_spa_fallback_serves_index(spa_client):
    for path in ("/", "/app/c/123", "/molecules/pdb/1M17"):
        r = await spa_client.get(path)
        assert r.status_code == 200 and "<title>Clintra</title>" in r.text
        assert r.headers["cache-control"] == "no-cache"
        assert "default-src 'self'" in r.headers["content-security-policy"]


async def test_hashed_assets_cached_long(spa_client):
    r = await spa_client.get("/assets/app-abc123.js")
    assert r.status_code == 200 and "immutable" in r.headers["cache-control"]
    assert (await spa_client.get("/favicon.svg")).status_code == 200


async def test_api_404_not_swallowed_by_spa(spa_client):
    r = await spa_client.get("/api/nope")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


async def test_path_traversal_blocked(spa_client):
    r = await spa_client.get("/..%2F..%2Fpyproject.toml")
    assert "pyproject" not in r.text
