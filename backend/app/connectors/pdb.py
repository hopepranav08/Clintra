"""RCSB Protein Data Bank: structure search, details and files."""

import asyncio
import re

from ..config import Settings
from ..schemas import ProteinCard, Structure
from . import alphafold, uniprot
from .http import fetch

SEARCH = "https://search.rcsb.org/rcsbsearch/v2/query"
GRAPHQL = "https://data.rcsb.org/graphql"
FILES = "https://files.rcsb.org/download"
SOURCE = "RCSB PDB"
MAX_STRUCTURES = 5
_PDB = re.compile(r"^[0-9][A-Za-z0-9]{3}$")

_DETAILS = """
query($ids: [String!]!) {
  entries(entry_ids: $ids) {
    rcsb_id
    struct { title }
    exptl { method }
    rcsb_entry_info { resolution_combined }
    rcsb_accession_info { initial_release_date }
    polymer_entities { rcsb_entity_source_organism { scientific_name } }
  }
}
"""


def valid_pdb_id(value: str) -> bool:
    return bool(_PDB.match(value))


def _options(rows: int, sort_by: str, direction: str) -> dict:
    return {
        "paginate": {"start": 0, "rows": rows},
        "results_content_type": ["experimental"],
        "sort": [{"sort_by": sort_by, "direction": direction}],
    }


async def _search(settings: Settings, body: dict) -> list[str]:
    resp = await fetch(settings, "POST", SEARCH, source=SOURCE, json=body, allow_404=True)
    if resp is None or resp.status_code == 204 or not resp.content:
        return []  # RCSB answers 204 No Content when nothing matches
    return [r["identifier"] for r in resp.json().get("result_set", [])]


async def search_by_uniprot(settings: Settings, accession: str) -> list[str]:
    attr = "rcsb_polymer_entity_container_identifiers.reference_sequence_identifiers"
    body = {
        "query": {
            "type": "group",
            "logical_operator": "and",
            "nodes": [
                {
                    "type": "terminal",
                    "service": "text",
                    "parameters": {
                        "attribute": f"{attr}.database_accession",
                        "operator": "exact_match",
                        "value": accession,
                    },
                },
                {
                    "type": "terminal",
                    "service": "text",
                    "parameters": {
                        "attribute": f"{attr}.database_name",
                        "operator": "exact_match",
                        "value": "UniProt",
                    },
                },
            ],
        },
        "return_type": "entry",
        "request_options": _options(MAX_STRUCTURES, "rcsb_entry_info.resolution_combined", "asc"),
    }
    return await _search(settings, body)


async def search_text(settings: Settings, text: str) -> list[str]:
    body = {
        "query": {"type": "terminal", "service": "full_text", "parameters": {"value": text[:100]}},
        "return_type": "entry",
        "request_options": _options(MAX_STRUCTURES, "score", "desc"),
    }
    return await _search(settings, body)


async def details(settings: Settings, ids: list[str]) -> list[Structure]:
    if not ids:
        return []
    resp = await fetch(
        settings,
        "POST",
        GRAPHQL,
        source=SOURCE,
        json={"query": _DETAILS, "variables": {"ids": ids}},
    )
    entries = ((resp.json() if resp else {}).get("data") or {}).get("entries") or []
    by_id = {}
    for e in entries:
        pid = e["rcsb_id"]
        res = (e.get("rcsb_entry_info") or {}).get("resolution_combined") or [None]
        released = (e.get("rcsb_accession_info") or {}).get("initial_release_date") or ""
        organism = None
        for ent in e.get("polymer_entities") or []:
            for org in ent.get("rcsb_entity_source_organism") or []:
                organism = organism or org.get("scientific_name")
        by_id[pid] = Structure(
            pdb_id=pid,
            title=(e.get("struct") or {}).get("title") or pid,
            method=((e.get("exptl") or [{}])[0]).get("method"),
            resolution=res[0],
            organism=organism.capitalize() if organism else None,
            release_year=int(released[:4]) if released[:4].isdigit() else None,
            url=f"https://www.rcsb.org/structure/{pid}",
            download_pdb=f"{FILES}/{pid}.pdb",
            download_cif=f"{FILES}/{pid}.cif",
        )
    return [by_id[i] for i in ids if i in by_id]


async def protein_card(settings: Settings, name: str) -> ProteinCard | None:
    protein = await uniprot.lookup(settings, name)
    if protein:
        ids, af = await asyncio.gather(
            search_by_uniprot(settings, protein.accession),
            alphafold.model(settings, protein.accession),
        )
    else:
        ids, af = [], None
    if not ids:
        ids = await search_text(settings, name)
    structures = await details(settings, ids[:MAX_STRUCTURES])
    if not protein and not structures:
        return None
    return ProteinCard(
        query=name,
        uniprot=protein.accession if protein else None,
        protein_name=protein.name if protein else None,
        gene=protein.gene if protein else None,
        organism=protein.organism if protein else None,
        structures=structures,
        alphafold=af,
    )


async def structure_file(settings: Settings, pdb_id: str) -> tuple[str, str] | None:
    """(text, "pdb"|"cif"); very large entries exist only as mmCIF."""
    pid = pdb_id.upper()
    for fmt in ("pdb", "cif"):
        resp = await fetch(settings, "GET", f"{FILES}/{pid}.{fmt}", source=SOURCE, allow_404=True)
        if resp is not None:
            return resp.text, fmt
    return None
