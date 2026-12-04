import json
from pathlib import Path

import httpx
import pytest
import respx

from app.connectors import alphafold, pdb, pubchem, uniprot
from tests.helpers import ask, new_session, signup

FIX = Path(__file__).parent / "fixtures"
PUG = "https://pubchem.ncbi.nlm.nih.gov/rest/pug"


def _j(name: str):
    return json.loads((FIX / name).read_text("utf-8"))


def mock_pubchem(router):
    router.get(f"{PUG}/compound/name/aspirin/cids/JSON").respond(json=_j("pubchem_cids.json"))
    router.get(url__regex=rf"{PUG}/compound/cid/2244/property/.*").respond(
        json=_j("pubchem_props.json")
    )
    router.get(f"{PUG}/compound/cid/2244/synonyms/JSON").respond(json=_j("pubchem_synonyms.json"))
    router.get(url__regex=rf"{PUG}/compound/name/.*/cids/JSON").respond(
        404, json={"Fault": {"Code": "PUGREST.NotFound"}}
    )


def mock_protein(router):
    router.get(url__startswith="https://rest.uniprot.org/uniprotkb/search").respond(
        json=_j("uniprot.json")
    )
    router.post("https://search.rcsb.org/rcsbsearch/v2/query").respond(json=_j("rcsb_search.json"))
    router.post("https://data.rcsb.org/graphql").respond(json=_j("rcsb_graphql.json"))
    router.get("https://alphafold.ebi.ac.uk/api/prediction/P00533").respond(
        json=_j("alphafold.json")
    )


@respx.mock
async def test_compound_card_from_name(settings):
    mock_pubchem(respx.mock)
    card = await pubchem.compound(settings, "aspirin")
    assert card is not None
    assert card.cid == 2244 and card.name == "Aspirin"
    assert card.formula == "C9H8O4" and card.molecular_weight == pytest.approx(180.16)
    assert card.smiles == "CC(=O)OC1=CC=CC=C1C(=O)O"
    assert card.inchikey == "BSYNRYMUTXBXSQ-UHFFFAOYSA-N"
    assert (card.xlogp, card.tpsa, card.hbd, card.hba) == (1.2, 63.6, 1, 4)
    assert "ACETYLSALICYLIC ACID" in card.synonyms and len(card.synonyms) <= 8
    assert card.image_url.endswith("/compound/cid/2244/PNG")
    assert card.pubchem_url == "https://pubchem.ncbi.nlm.nih.gov/compound/2244"
    assert set(card.downloads) == {"sdf_2d", "sdf_3d", "json"}


@respx.mock
async def test_unknown_compound_returns_none(settings):
    mock_pubchem(respx.mock)
    assert await pubchem.compound(settings, "notarealcompoundzz") is None


@respx.mock
async def test_protein_card_with_alphafold(settings):
    mock_protein(respx.mock)
    card = await pdb.protein_card(settings, "EGFR")
    assert card.uniprot == "P00533"
    assert card.protein_name == "Epidermal growth factor receptor"
    first = card.structures[0]
    assert first.pdb_id == "8A27" and first.method == "X-RAY DIFFRACTION"
    assert first.resolution == pytest.approx(1.07)
    assert first.download_pdb == "https://files.rcsb.org/download/8A27.pdb"
    assert len(card.structures) <= 5
    assert card.alphafold is not None
    assert card.alphafold.entry_id == "AF-P00533-F1"
    assert card.alphafold.plddt == pytest.approx(75.94)


def test_validators():
    assert pubchem.valid_cid("2244") and not pubchem.valid_cid("22a4")
    assert not pubchem.valid_cid("12345678901")
    assert pdb.valid_pdb_id("1M17") and pdb.valid_pdb_id("8a27")
    assert not pdb.valid_pdb_id("1M17;") and not pdb.valid_pdb_id("../etc")
    assert uniprot.valid_accession("P00533") and uniprot.valid_accession("A0A0B4J2F0")
    assert not uniprot.valid_accession("P0053")
    assert alphafold  # module exists


async def test_structure_proxy_validates_ids(client):
    await signup(client)
    for source, bad in [
        ("pubchem", "../etc"),
        ("pdb", "1M17;"),
        ("pubchem", "12345678901"),
        ("alphafold", "notanid"),
        ("smiles", "CCO"),
    ]:
        r = await client.get("/api/molecules/structure", params={"source": source, "id": bad})
        assert r.status_code == 422, (source, bad)


@respx.mock
async def test_structure_proxy_pdb(client):
    await signup(client)
    respx.get("https://files.rcsb.org/download/8A27.pdb").respond(
        text=(FIX / "tiny.pdb").read_text()
    )
    r = await client.get("/api/molecules/structure", params={"source": "pdb", "id": "8a27"})
    assert r.status_code == 200
    assert r.headers["x-structure-format"] == "pdb"
    assert r.text.startswith("HEADER")
    assert "max-age" in r.headers["cache-control"]


@respx.mock
async def test_structure_proxy_pubchem_falls_back_to_2d(client):
    await signup(client)
    respx.get(f"{PUG}/compound/cid/2244/SDF", params={"record_type": "3d"}).respond(404)
    respx.get(f"{PUG}/compound/cid/2244/SDF", params={"record_type": "2d"}).respond(
        text=(FIX / "tiny.sdf").read_text()
    )
    r = await client.get("/api/molecules/structure", params={"source": "pubchem", "id": "2244"})
    assert r.status_code == 200 and r.headers["x-structure-format"] == "sdf"
    assert r.headers["x-structure-dimension"] == "2d"


@respx.mock
async def test_structure_proxy_not_found(client):
    await signup(client)
    respx.get("https://files.rcsb.org/download/9ZZZ.pdb").respond(404)
    respx.get("https://files.rcsb.org/download/9ZZZ.cif").respond(404)
    r = await client.get("/api/molecules/structure", params={"source": "pdb", "id": "9ZZZ"})
    assert r.status_code == 404


async def test_molecule_endpoints_require_auth(client):
    r = await client.get("/api/molecules/resolve", params={"q": "aspirin"})
    assert r.status_code == 401


@respx.mock
async def test_resolve_endpoint(client):
    await signup(client)
    mock_pubchem(respx.mock)
    mock_protein(respx.mock)
    r = await client.get("/api/molecules/resolve", params={"q": "aspirin"})
    assert r.status_code == 200
    body = r.json()
    assert body["compounds"][0]["cid"] == 2244


@respx.mock
async def test_data_mode_emits_cards_event(client):
    await signup(client)
    sid = await new_session(client, mode="data")
    mock_pubchem(respx.mock)
    mock_protein(respx.mock)
    _, events = await ask(client, sid, "aspirin and EGFR structures", mode="data")
    names = [e for e, _ in events]
    assert names.index("cards") < names.index("sources") < names.index("done")
    cards = next(d for e, d in events if e == "cards")
    assert cards["compounds"][0]["name"] == "Aspirin"
    assert cards["proteins"][0]["uniprot"] == "P00533"
    sources = next(d for e, d in events if e == "sources")["sources"]
    assert {s["kind"] for s in sources} == {"compound", "protein"}
    msgs = (await client.get(f"/api/chat/sessions/{sid}/messages")).json()
    assert msgs[-1]["meta"]["cards"]["compounds"][0]["cid"] == 2244


@respx.mock
async def test_data_mode_nothing_found(client):
    await signup(client)
    sid = await new_session(client, mode="data")
    respx.get(url__regex=rf"{PUG}/compound/name/.*/cids/JSON").respond(404)
    _, events = await ask(client, sid, "zzqx unknown thing", mode="data")
    done = next(d for e, d in events if e == "done")
    assert "couldn't find" in done["content"].lower()


@respx.mock
async def test_protein_card_falls_back_to_text_search(settings):
    respx.get(url__startswith="https://rest.uniprot.org/uniprotkb/search").respond(
        json=_j("uniprot.json")
    )
    search = respx.post("https://search.rcsb.org/rcsbsearch/v2/query")
    search.side_effect = [
        httpx.Response(204),  # accession search: nothing
        httpx.Response(200, json=_j("rcsb_search.json")),  # full-text search
    ]
    respx.post("https://data.rcsb.org/graphql").respond(json=_j("rcsb_graphql.json"))
    respx.get("https://alphafold.ebi.ac.uk/api/prediction/P00533").respond(
        json=_j("alphafold.json")
    )
    card = await pdb.protein_card(settings, "EGFR")
    assert search.call_count == 2
    assert card.structures and card.structures[0].pdb_id == "8A27"
