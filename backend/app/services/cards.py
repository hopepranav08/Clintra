"""Data mode: compound and protein cards for the entities in a question."""

import asyncio
from dataclasses import dataclass, field

from ..config import Settings
from ..connectors import pdb, pubchem
from ..errors import SourceUnavailable
from ..llm.base import Plan
from ..schemas import CompoundCard, ProteinCard, SourceRef

MAX_COMPOUNDS = 3
MAX_PROTEINS = 2


@dataclass
class Cards:
    compounds: list[CompoundCard] = field(default_factory=list)
    proteins: list[ProteinCard] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "compounds": [c.model_dump() for c in self.compounds],
            "proteins": [p.model_dump() for p in self.proteins],
        }


async def _captured(coro):
    try:
        return await coro
    except SourceUnavailable as exc:
        return exc


async def fetch_cards(settings: Settings, compounds: list[str], targets: list[str]) -> Cards:
    compounds = list(dict.fromkeys(c.strip() for c in compounds if c.strip()))[:MAX_COMPOUNDS]
    targets = list(dict.fromkeys(t.strip() for t in targets if t.strip()))[:MAX_PROTEINS]
    results = await asyncio.gather(
        *[_captured(pubchem.compound(settings, c)) for c in compounds],
        *[_captured(pdb.protein_card(settings, t)) for t in targets],
    )
    cards = Cards()
    for r in results:
        if isinstance(r, SourceUnavailable):
            if r.source not in cards.failures:
                cards.failures.append(r.source)
        elif isinstance(r, CompoundCard):
            if all(c.cid != r.cid for c in cards.compounds):
                cards.compounds.append(r)
        elif isinstance(r, ProteinCard):
            cards.proteins.append(r)
    return cards


async def cards_for_plan(settings: Settings, plan: Plan) -> Cards:
    compounds, targets = plan.compounds, plan.targets
    if not compounds and not targets:
        compounds = [plan.corrected_query]  # a bare name like "imatinib"
    return await fetch_cards(settings, compounds, targets)


def _num(v: float | int | None, unit: str = "") -> str:
    return "n/a" if v is None else f"{v:g}{unit}"


def card_sources(cards: Cards) -> list[SourceRef]:
    refs: list[SourceRef] = []
    for c in cards.compounds:
        refs.append(
            SourceRef(
                n=len(refs) + 1,
                kind="compound",
                id=str(c.cid),
                title=c.name,
                url=c.pubchem_url,
                venue="PubChem",
                snippet=(
                    f"{c.name} (CID {c.cid}), formula {c.formula}, molecular weight "
                    f"{_num(c.molecular_weight, ' g/mol')}, XLogP {_num(c.xlogp)}, TPSA "
                    f"{_num(c.tpsa, ' Å²')}, H-bond donors {_num(c.hbd)}, acceptors {_num(c.hba)}. "
                    f"IUPAC name: {c.iupac_name or 'n/a'}. SMILES: {c.smiles or 'n/a'}."
                ),
            )
        )
    for p in cards.proteins:
        lines = [
            f"{s.pdb_id}: {s.title} ({s.method or 'method n/a'}, "
            f"{_num(s.resolution, ' Å')} resolution, {s.organism or 'organism n/a'})"
            for s in p.structures
        ]
        af = (
            f" AlphaFold model {p.alphafold.entry_id} with mean pLDDT {_num(p.alphafold.plddt)}."
            if p.alphafold
            else ""
        )
        refs.append(
            SourceRef(
                n=len(refs) + 1,
                kind="protein",
                id=p.uniprot or p.query,
                title=p.protein_name or p.query,
                url=f"https://www.uniprot.org/uniprotkb/{p.uniprot}" if p.uniprot else None,
                venue="RCSB PDB / UniProt / AlphaFold DB",
                snippet=(
                    f"{p.protein_name or p.query} (gene {p.gene or 'n/a'}, UniProt "
                    f"{p.uniprot or 'n/a'}, {p.organism or 'organism n/a'}). Experimental "
                    f"structures: " + ("; ".join(lines) or "none found") + "." + af
                )[:2000],
            )
        )
    return refs
