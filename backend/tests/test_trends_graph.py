import json
from datetime import UTC, datetime
from pathlib import Path

import respx

from app.services.graph import build_graph
from tests.helpers import signup

FIX = Path(__file__).parent / "fixtures"
EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
PUBTATOR = "https://www.ncbi.nlm.nih.gov/research/pubtator3-api/publications/export/biocjson"


def _count_responder(request):
    import httpx

    year = int(request.url.params["mindate"])
    return httpx.Response(200, json={"esearchresult": {"count": str(year - 2000)}})


@respx.mock
async def test_trends_counts_per_year(client):
    await signup(client)
    route = respx.get(f"{EUTILS}/esearch.fcgi").mock(side_effect=_count_responder)
    r = await client.get("/api/trends", params={"q": "metformin AND cancer"})
    assert r.status_code == 200
    body = r.json()
    this_year = datetime.now(UTC).year
    years = [y["year"] for y in body["years"]]
    assert years == list(range(this_year - 14, this_year + 1))
    assert body["years"][-1]["count"] == this_year - 2000
    assert route.call_count == 15
    assert body["query"] == "metformin AND cancer"


@respx.mock
async def test_trends_cached(client):
    await signup(client)
    route = respx.get(f"{EUTILS}/esearch.fcgi").mock(side_effect=_count_responder)
    await client.get("/api/trends", params={"q": "aspirin"})
    await client.get("/api/trends", params={"q": "  ASPIRIN "})
    assert route.call_count == 15


@respx.mock
async def test_trends_source_down(client):
    await signup(client)
    respx.get(f"{EUTILS}/esearch.fcgi").respond(503)
    r = await client.get("/api/trends", params={"q": "aspirin"})
    assert r.status_code == 502
    assert r.json()["error"]["code"] == "source_unavailable"


async def test_trends_validation_and_auth(client):
    assert (await client.get("/api/trends", params={"q": "x"})).status_code == 401
    await signup(client)
    assert (await client.get("/api/trends", params={"q": ""})).status_code == 422
    assert (await client.get("/api/trends", params={"q": "x" * 501})).status_code == 422


def test_build_graph_cooccurrence():
    data = json.loads((FIX / "pubtator.json").read_text("utf-8"))
    graph = build_graph(data["PubTator3"])
    labels = {n["label"].lower() for n in graph["nodes"]}
    assert "metformin" in labels
    assert len(graph["nodes"]) <= 40
    types = {n["type"] for n in graph["nodes"]}
    assert types <= {"Gene", "Chemical", "Disease", "Variant", "Species"}
    metformin = next(n for n in graph["nodes"] if n["label"].lower() == "metformin")
    assert metformin["count"] == 2  # mentioned in both papers
    ids = {n["id"] for n in graph["nodes"]}
    for e in graph["edges"]:
        assert e["source"] in ids and e["target"] in ids and e["weight"] >= 1
        assert set(e["pmids"]) <= {"24393785", "37344841"}
    assert any(e["weight"] == 2 for e in graph["edges"])


@respx.mock
async def test_graph_endpoint(client):
    await signup(client)
    route = respx.get(PUBTATOR).respond(json=json.loads((FIX / "pubtator.json").read_text("utf-8")))
    r = await client.get("/api/graph", params={"pmids": "24393785,37344841"})
    assert r.status_code == 200
    assert route.calls.last.request.url.params["pmids"] == "24393785,37344841"
    assert r.json()["nodes"]


async def test_graph_validates_pmids(client):
    await signup(client)
    for bad in ["", "abc", "1,2,x", ",".join(str(i) for i in range(1, 22)), "1;DROP"]:
        r = await client.get("/api/graph", params={"pmids": bad})
        assert r.status_code == 422, bad


@respx.mock
async def test_pubtator_down_source_unavailable(client):
    await signup(client)
    respx.get(PUBTATOR).respond(500)
    r = await client.get("/api/graph", params={"pmids": "24393785"})
    assert r.status_code == 502
    assert "PubTator" in r.json()["error"]["message"]
