import json
from pathlib import Path

import httpx
import pytest
import respx

from app.connectors import http as http_mod
from app.connectors import pubmed, trials
from app.errors import SourceUnavailable

FIX = Path(__file__).parent / "fixtures"
EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
CTGOV = "https://clinicaltrials.gov/api/v2/studies"


@pytest.fixture(autouse=True)
def fast_retries(monkeypatch):
    monkeypatch.setattr(http_mod, "RETRY_BACKOFF", (0.0, 0.0))
    http_mod.reset_limiters()


@pytest.fixture
def keyed(settings):
    return settings.model_copy(update={"ncbi_api_key": "k123", "ncbi_email": "dev@example.org"})


@respx.mock
async def test_pubmed_search_returns_ids(settings):
    respx.get(f"{EUTILS}/esearch.fcgi").respond(json=json.loads((FIX / "esearch.json").read_text()))
    ids = await pubmed.search(settings, "metformin AND cancer", retmax=3)
    assert ids == ["24393785", "37344841", "42895896"]


@respx.mock
async def test_pubmed_empty_result_is_empty_list(settings):
    respx.get(f"{EUTILS}/esearch.fcgi").respond(
        json={"esearchresult": {"count": "0", "idlist": []}}
    )
    assert await pubmed.search(settings, "zzzqqq nothing") == []
    assert await pubmed.fetch(settings, []) == []


@respx.mock
async def test_pubmed_fetch_parses_structured_abstract(settings):
    respx.get(f"{EUTILS}/efetch.fcgi").respond(text=(FIX / "efetch.xml").read_text("utf-8"))
    papers = await pubmed.fetch(settings, ["24393785", "37344841", "42895896"])
    assert [p.pmid for p in papers] == ["24393785", "37344841", "42895896"]

    first = papers[0]
    assert first.title.startswith("Metformin--mode of action")
    assert first.year == 2014
    assert first.url == "https://pubmed.ncbi.nlm.nih.gov/24393785/"
    assert first.authors and all(a for a in first.authors)
    assert "Review" in first.publication_types
    assert first.doi

    structured = papers[2]
    assert "PURPOSE:" in structured.abstract and "RESULTS:" in structured.abstract
    assert len(structured.authors) <= 10


@respx.mock
async def test_pubmed_sends_tool_email_key(keyed):
    route = respx.get(f"{EUTILS}/esearch.fcgi").respond(
        json={"esearchresult": {"count": "0", "idlist": []}}
    )
    await pubmed.search(keyed, "aspirin")
    params = route.calls.last.request.url.params
    assert params["tool"] == "clintra"
    assert params["email"] == "dev@example.org"
    assert params["api_key"] == "k123"
    assert params["sort"] == "relevance"


@respx.mock
async def test_pubmed_5xx_retries_then_source_unavailable(settings):
    route = respx.get(f"{EUTILS}/esearch.fcgi").respond(status_code=503)
    with pytest.raises(SourceUnavailable) as exc:
        await pubmed.search(settings, "aspirin")
    assert exc.value.source == "PubMed"
    assert route.call_count == 3  # first try + 2 retries


@respx.mock
async def test_pubmed_retry_then_success(settings):
    respx.get(f"{EUTILS}/esearch.fcgi").mock(
        side_effect=[
            httpx.Response(429),
            httpx.Response(200, json={"esearchresult": {"count": "1", "idlist": ["1"]}}),
        ]
    )
    assert await pubmed.search(settings, "aspirin") == ["1"]


@respx.mock
async def test_pubmed_count(settings):
    route = respx.get(f"{EUTILS}/esearch.fcgi").respond(
        json={"esearchresult": {"count": "4821", "idlist": []}}
    )
    assert await pubmed.count(settings, "metformin", 2020) == 4821
    params = route.calls.last.request.url.params
    assert params["mindate"] == params["maxdate"] == "2020"
    assert params["datetype"] == "pdat"


@respx.mock
async def test_trials_search_parses_studies(settings):
    route = respx.get(CTGOV).respond(json=json.loads((FIX / "ctgov_studies.json").read_text()))
    found = await trials.search(settings, "metformin cancer", page_size=3)
    assert route.calls.last.request.url.params["sort"] == "@relevance"
    assert len(found) == 3
    t = found[0]
    assert t.nct_id.startswith("NCT") and len(t.nct_id) == 11
    assert t.url == f"https://clinicaltrials.gov/study/{t.nct_id}"
    assert t.title and t.status
    assert t.phase == "Phase 2"
    assert t.conditions and t.interventions
    assert t.summary


@respx.mock
async def test_trials_timeout_source_unavailable(settings):
    respx.get(CTGOV).mock(side_effect=httpx.ReadTimeout("slow"))
    with pytest.raises(SourceUnavailable) as exc:
        await trials.search(settings, "aspirin")
    assert exc.value.source == "ClinicalTrials.gov"


def test_no_fallback_data_anywhere():
    """Connectors must return real records, nothing, or raise. Never synthetic records."""
    src = "\n".join(
        p.read_text("utf-8")
        for p in (Path(__file__).parents[1] / "app" / "connectors").glob("*.py")
    )
    for banned in ("fallback", "12345678", "Doe, J", "mock_", "sample_data", "lorem"):
        assert banned.lower() not in src.lower(), banned
