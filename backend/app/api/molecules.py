"""Compound/protein lookup and a validated structure-file proxy for the 3D viewer."""

import asyncio
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import PlainTextResponse

from ..config import Settings
from ..connectors import alphafold, pdb, pubchem, uniprot
from ..errors import AppError, NotFound
from ..models import User
from ..security.deps import current_user, get_settings_dep
from ..services.cards import fetch_cards

router = APIRouter(prefix="/api/molecules", tags=["molecules"])

CACHE = "public, max-age=86400"


@router.get("/resolve")
async def resolve(
    q: Annotated[str, Query(min_length=1, max_length=100)],
    _: User = Depends(current_user),
    settings: Settings = Depends(get_settings_dep),
) -> dict:
    name = q.strip()
    compounds, proteins = await asyncio.gather(
        fetch_cards(settings, [name], []), fetch_cards(settings, [], [name])
    )
    return {
        "compounds": [c.model_dump() for c in compounds.compounds],
        "proteins": [p.model_dump() for p in proteins.proteins],
        "failures": sorted(set(compounds.failures + proteins.failures)),
    }


@router.get("/structure")
async def structure(
    request: Request,
    source: Literal["pubchem", "pdb", "alphafold"],
    id: Annotated[str, Query(min_length=1, max_length=20)],
    _: User = Depends(current_user),
    settings: Settings = Depends(get_settings_dep),
) -> PlainTextResponse:
    ident = id.strip()
    headers = {"Cache-Control": CACHE}
    if source == "pubchem":
        if not pubchem.valid_cid(ident):
            raise AppError("Invalid PubChem CID.", code="validation_error", status=422)
        found = await pubchem.structure_sdf(settings, int(ident))
        if found is None:
            raise NotFound("No structure for this compound.")
        text, dim = found
        headers |= {"X-Structure-Format": "sdf", "X-Structure-Dimension": dim}
        return PlainTextResponse(text, media_type="chemical/x-mdl-sdfile", headers=headers)
    if source == "pdb":
        if not pdb.valid_pdb_id(ident):
            raise AppError("Invalid PDB ID.", code="validation_error", status=422)
        found = await pdb.structure_file(settings, ident)
        if found is None:
            raise NotFound("No structure with this PDB ID.")
        text, fmt = found
        headers["X-Structure-Format"] = fmt
        return PlainTextResponse(text, media_type=f"chemical/x-{fmt}", headers=headers)
    if not uniprot.valid_accession(ident.upper()):
        raise AppError("Invalid UniProt accession.", code="validation_error", status=422)
    text = await alphafold.structure_pdb(settings, ident.upper())
    if text is None:
        raise NotFound("No AlphaFold model for this protein.")
    headers["X-Structure-Format"] = "pdb"
    return PlainTextResponse(text, media_type="chemical/x-pdb", headers=headers)
