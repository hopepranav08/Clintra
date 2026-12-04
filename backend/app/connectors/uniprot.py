"""UniProt: resolve a gene/protein name to a reviewed accession (human first)."""

import re
from dataclasses import dataclass

from ..config import Settings
from .http import get_json

BASE = "https://rest.uniprot.org/uniprotkb/search"
SOURCE = "UniProt"
_ACC = re.compile(r"^([OPQ][0-9][A-Z0-9]{3}[0-9]|[A-NR-Z][0-9]([A-Z][A-Z0-9]{2}[0-9]){1,2})$")
_SAFE = re.compile(r"[^A-Za-z0-9 \-_.]")


def valid_accession(value: str) -> bool:
    return bool(_ACC.match(value))


@dataclass
class Protein:
    accession: str
    name: str | None
    gene: str | None
    organism: str | None


def _first(data) -> Protein | None:
    results = (data or {}).get("results") or []
    if not results:
        return None
    r = results[0]
    desc = r.get("proteinDescription", {})
    name = (desc.get("recommendedName") or {}).get("fullName", {}).get("value")
    if not name:
        subs = desc.get("submissionNames") or [{}]
        name = subs[0].get("fullName", {}).get("value")
    genes = r.get("genes") or [{}]
    return Protein(
        accession=r["primaryAccession"],
        name=name,
        gene=(genes[0].get("geneName") or {}).get("value"),
        organism=(r.get("organism") or {}).get("scientificName"),
    )


async def lookup(settings: Settings, name: str) -> Protein | None:
    term = _SAFE.sub("", name).strip()[:60]
    if not term:
        return None
    if valid_accession(term.upper()):
        queries = [f"accession:{term.upper()}"]
    else:
        queries = [
            f"gene_exact:{term} AND organism_id:9606 AND reviewed:true",
            f'protein_name:"{term}" AND reviewed:true',
        ]
    for q in queries:
        data = await get_json(
            settings,
            BASE,
            source=SOURCE,
            params={
                "query": q,
                "fields": "accession,protein_name,gene_primary,organism_name",
                "format": "json",
                "size": 1,
            },
        )
        found = _first(data)
        if found:
            return found
    return None
