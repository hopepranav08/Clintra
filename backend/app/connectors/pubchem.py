"""PubChem PUG-REST: compound lookup and properties."""

import asyncio
import re
from urllib.parse import quote

from ..config import Settings
from ..schemas import CompoundCard
from .http import fetch, get_json

PUG = "https://pubchem.ncbi.nlm.nih.gov/rest/pug"
SOURCE = "PubChem"
PROPERTIES = (
    "Title,IUPACName,MolecularFormula,MolecularWeight,SMILES,ConnectivitySMILES,InChIKey,"
    "XLogP,TPSA,HBondDonorCount,HBondAcceptorCount"
)
_CID = re.compile(r"^\d{1,10}$")
MAX_NAME = 100
MAX_SYNONYMS = 8


def valid_cid(value: str) -> bool:
    return bool(_CID.match(value))


async def cid_for(settings: Settings, name: str) -> int | None:
    name = name.strip()[:MAX_NAME]
    if not name:
        return None
    if valid_cid(name):
        return int(name)
    data = await get_json(
        settings,
        f"{PUG}/compound/name/{quote(name, safe='')}/cids/JSON",
        source=SOURCE,
        allow_404=True,
    )
    cids = (data or {}).get("IdentifierList", {}).get("CID") or []
    return int(cids[0]) if cids else None


def _float(v) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


async def compound(settings: Settings, name_or_cid: str) -> CompoundCard | None:
    cid = await cid_for(settings, name_or_cid)
    if cid is None:
        return None
    props_data, syn_data = await asyncio.gather(
        get_json(
            settings,
            f"{PUG}/compound/cid/{cid}/property/{PROPERTIES}/JSON",
            source=SOURCE,
            allow_404=True,
        ),
        get_json(
            settings, f"{PUG}/compound/cid/{cid}/synonyms/JSON", source=SOURCE, allow_404=True
        ),
    )
    rows = (props_data or {}).get("PropertyTable", {}).get("Properties") or []
    if not rows:
        return None
    p = rows[0]
    info = (syn_data or {}).get("InformationList", {}).get("Information") or [{}]
    synonyms = [s for s in info[0].get("Synonym", []) if len(s) <= 60][:MAX_SYNONYMS]
    base = f"{PUG}/compound/cid/{cid}"
    return CompoundCard(
        cid=cid,
        name=p.get("Title") or (synonyms[0] if synonyms else f"CID {cid}"),
        iupac_name=p.get("IUPACName"),
        formula=p.get("MolecularFormula"),
        molecular_weight=_float(p.get("MolecularWeight")),
        smiles=p.get("SMILES") or p.get("ConnectivitySMILES") or p.get("CanonicalSMILES"),
        inchikey=p.get("InChIKey"),
        xlogp=_float(p.get("XLogP")),
        tpsa=_float(p.get("TPSA")),
        hbd=p.get("HBondDonorCount"),
        hba=p.get("HBondAcceptorCount"),
        synonyms=synonyms,
        image_url=f"{base}/PNG",
        pubchem_url=f"https://pubchem.ncbi.nlm.nih.gov/compound/{cid}",
        downloads={
            "sdf_2d": f"{base}/SDF?record_type=2d",
            "sdf_3d": f"{base}/SDF?record_type=3d",
            "json": f"https://pubchem.ncbi.nlm.nih.gov/rest/pug_view/data/compound/{cid}/JSON",
        },
    )


async def structure_sdf(settings: Settings, cid: int) -> tuple[str, str] | None:
    """(sdf text, "3d"|"2d"), preferring the 3D conformer."""
    for dim in ("3d", "2d"):
        resp = await fetch(
            settings,
            "GET",
            f"{PUG}/compound/cid/{cid}/SDF",
            source=SOURCE,
            params={"record_type": dim},
            allow_404=True,
        )
        if resp is not None and resp.text.strip():
            return resp.text, dim
    return None
