async def test_health_ok(client):
    r = await client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "database": "ok"}


async def test_unknown_api_route_is_json_404(client):
    r = await client.get("/api/nope")
    assert r.status_code == 404
    body = r.json()
    assert body["error"]["code"] == "not_found"
    assert body["error"]["request_id"]


async def test_response_has_request_id_header(client):
    r = await client.get("/api/health")
    assert r.headers.get("X-Request-ID")


async def test_unhandled_error_is_generic_500_with_request_id(app, client):
    @app.get("/api/_boom")
    async def boom():
        raise RuntimeError("secret internal detail")

    r = await client.get("/api/_boom")
    assert r.status_code == 500
    body = r.json()
    assert body["error"]["code"] == "internal_error"
    assert "secret" not in r.text
    assert body["error"]["request_id"] == r.headers["X-Request-ID"]


async def test_validation_error_shape(app, client):
    @app.get("/api/_needs_int")
    async def needs_int(n: int):
        return {"n": n}

    r = await client.get("/api/_needs_int?n=abc")
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"
