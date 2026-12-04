"""AlphaFold Protein Structure Database: predicted models by UniProt accession."""

from ..config import Settings
from ..schemas import AlphaFoldModel
from .http import fetch
from .uniprot import valid_accession

BASE = "https://alphafold.ebi.ac.uk/api/prediction"
SOURCE = "AlphaFold DB"


async def model(settings: Settings, accession: str) -> AlphaFoldModel | None:
    if not valid_accession(accession):
        return None
    resp = await fetch(settings, "GET", f"{BASE}/{accession}", source=SOURCE, allow_404=True)
    if resp is None:
        return None
    entries = resp.json() or []
    if not entries:
        return None
    main = next((e for e in entries if e.get("entryId") == f"AF-{accession}-F1"), entries[0])
    if not main.get("pdbUrl"):
        return None
    return AlphaFoldModel(
        entry_id=main["entryId"],
        pdb_url=main["pdbUrl"],
        cif_url=main.get("cifUrl", ""),
        plddt=main.get("globalMetricValue"),
    )


async def structure_pdb(settings: Settings, accession: str) -> str | None:
    found = await model(settings, accession)
    if found is None:
        return None
    resp = await fetch(settings, "GET", found.pdb_url, source=SOURCE, allow_404=True)
    return resp.text if resp is not None else None
