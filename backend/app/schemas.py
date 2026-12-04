"""Pydantic schemas shared across services and the API."""

from typing import Literal

from pydantic import BaseModel, Field

SourceKind = Literal["paper", "trial", "file", "compound", "protein"]


class SourceRef(BaseModel):
    """One numbered piece of evidence shown to the model and to the user.

    `n` is the citation number used in answers (`[n]`).
    """

    n: int
    kind: SourceKind
    id: str
    title: str
    url: str | None = None
    year: int | None = None
    venue: str | None = None  # journal for papers, recruitment status for trials
    snippet: str = Field(default="", max_length=2000)
    authors: list[str] = Field(default_factory=list)
    # Longer text given to the model only; never serialized to clients or storage.
    context: str | None = Field(default=None, exclude=True)


class CompoundCard(BaseModel):
    cid: int
    name: str
    iupac_name: str | None = None
    formula: str | None = None
    molecular_weight: float | None = None
    smiles: str | None = None
    inchikey: str | None = None
    xlogp: float | None = None
    tpsa: float | None = None
    hbd: int | None = None
    hba: int | None = None
    synonyms: list[str] = Field(default_factory=list)
    image_url: str
    pubchem_url: str
    downloads: dict[str, str] = Field(default_factory=dict)


class Structure(BaseModel):
    pdb_id: str
    title: str
    method: str | None = None
    resolution: float | None = None
    organism: str | None = None
    release_year: int | None = None
    url: str
    download_pdb: str
    download_cif: str


class AlphaFoldModel(BaseModel):
    entry_id: str
    pdb_url: str
    cif_url: str
    plddt: float | None = None


class ProteinCard(BaseModel):
    query: str
    uniprot: str | None = None
    protein_name: str | None = None
    gene: str | None = None
    organism: str | None = None
    structures: list[Structure] = Field(default_factory=list)
    alphafold: AlphaFoldModel | None = None
