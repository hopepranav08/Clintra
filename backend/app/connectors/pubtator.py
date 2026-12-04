"""PubTator3 (NCBI): genes, chemicals, diseases and variants annotated in PubMed abstracts."""

from ..config import Settings
from ..errors import SourceUnavailable
from .http import get_json

BASE = "https://www.ncbi.nlm.nih.gov/research/pubtator3-api/publications/export/biocjson"
SOURCE = "PubTator"


async def annotations(settings: Settings, pmids: list[str]) -> list[dict]:
    """BioC documents (title/abstract passages with annotations) for up to 100 PMIDs."""
    if not pmids:
        return []
    data = await get_json(settings, BASE, source=SOURCE, params={"pmids": ",".join(pmids)})
    if not isinstance(data, dict) or not isinstance(data.get("PubTator3"), list):
        raise SourceUnavailable(SOURCE)
    return data["PubTator3"]
