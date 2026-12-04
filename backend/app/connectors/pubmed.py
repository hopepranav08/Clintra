"""PubMed via NCBI E-utilities (ESearch, EFetch)."""

import re
from dataclasses import dataclass, field
from typing import Any
from xml.etree.ElementTree import Element

from defusedxml import ElementTree

from ..config import Settings
from ..errors import SourceUnavailable
from .http import get_json, get_text

BASE = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
SOURCE = "PubMed"
MAX_AUTHORS = 10


@dataclass
class Paper:
    pmid: str
    title: str
    abstract: str = ""
    authors: list[str] = field(default_factory=list)
    journal: str | None = None
    year: int | None = None
    doi: str | None = None
    publication_types: list[str] = field(default_factory=list)

    @property
    def url(self) -> str:
        return f"https://pubmed.ncbi.nlm.nih.gov/{self.pmid}/"


def _params(settings: Settings, **extra: Any) -> dict[str, Any]:
    p: dict[str, Any] = {"db": "pubmed", "tool": "clintra", **extra}
    if settings.ncbi_email:
        p["email"] = settings.ncbi_email
    if settings.ncbi_api_key:
        p["api_key"] = settings.ncbi_api_key
    return p


async def search(settings: Settings, query: str, retmax: int = 25) -> list[str]:
    data = await get_json(
        settings,
        f"{BASE}/esearch.fcgi",
        source=SOURCE,
        params=_params(settings, term=query, retmax=retmax, retmode="json", sort="relevance"),
    )
    try:
        return [str(i) for i in data["esearchresult"].get("idlist", [])]
    except (KeyError, TypeError) as exc:
        raise SourceUnavailable(SOURCE) from exc


async def count(settings: Settings, query: str, year: int) -> int:
    data = await get_json(
        settings,
        f"{BASE}/esearch.fcgi",
        source=SOURCE,
        params=_params(
            settings,
            term=query,
            retmode="json",
            rettype="count",
            datetype="pdat",
            mindate=year,
            maxdate=year,
        ),
    )
    try:
        return int(data["esearchresult"]["count"])
    except (KeyError, TypeError, ValueError) as exc:
        raise SourceUnavailable(SOURCE) from exc


def _text(el: Element | None) -> str:
    return re.sub(r"\s+", " ", "".join(el.itertext())).strip() if el is not None else ""


def _year(article: Element) -> int | None:
    for path in (
        "MedlineCitation/Article/Journal/JournalIssue/PubDate/Year",
        "MedlineCitation/Article/ArticleDate/Year",
    ):
        y = article.findtext(path)
        if y and y.isdigit():
            return int(y)
    medline = article.findtext("MedlineCitation/Article/Journal/JournalIssue/PubDate/MedlineDate")
    m = re.search(r"\b(1[89]\d{2}|20\d{2})\b", medline or "")
    return int(m.group(1)) if m else None


def _authors(article: Element) -> list[str]:
    names = []
    for a in article.findall("MedlineCitation/Article/AuthorList/Author"):
        collective = a.findtext("CollectiveName")
        if collective:
            names.append(collective.strip())
            continue
        last, initials = a.findtext("LastName"), a.findtext("Initials")
        if last:
            names.append(f"{last} {initials}".strip() if initials else last)
    return names[:MAX_AUTHORS]


def _abstract(article: Element) -> str:
    parts = []
    for node in article.findall("MedlineCitation/Article/Abstract/AbstractText"):
        text = _text(node)
        if not text:
            continue
        label = node.get("Label")
        parts.append(f"{label}: {text}" if label else text)
    return "\n".join(parts)


def _doi(article: Element) -> str | None:
    for el in article.findall("PubmedData/ArticleIdList/ArticleId"):
        if el.get("IdType") == "doi" and el.text:
            return el.text.strip()
    for el in article.findall("MedlineCitation/Article/ELocationID"):
        if el.get("EIdType") == "doi" and el.text:
            return el.text.strip()
    return None


def parse_articles(xml: str) -> list[Paper]:
    try:
        root = ElementTree.fromstring(xml)
    except ElementTree.ParseError as exc:
        raise SourceUnavailable(SOURCE) from exc
    papers = []
    for art in root.findall("PubmedArticle"):
        pmid = art.findtext("MedlineCitation/PMID")
        title = _text(art.find("MedlineCitation/Article/ArticleTitle"))
        if not pmid or not title:
            continue
        papers.append(
            Paper(
                pmid=pmid.strip(),
                title=title,
                abstract=_abstract(art),
                authors=_authors(art),
                journal=(art.findtext("MedlineCitation/Article/Journal/Title") or "").strip()
                or None,
                year=_year(art),
                doi=_doi(art),
                publication_types=[
                    t.text.strip()
                    for t in art.findall(
                        "MedlineCitation/Article/PublicationTypeList/PublicationType"
                    )
                    if t.text
                ],
            )
        )
    return papers


async def fetch(settings: Settings, pmids: list[str]) -> list[Paper]:
    if not pmids:
        return []
    xml = await get_text(
        settings,
        f"{BASE}/efetch.fcgi",
        source=SOURCE,
        params=_params(settings, id=",".join(pmids), retmode="xml"),
    )
    papers = parse_articles(xml or "")
    order = {p: i for i, p in enumerate(pmids)}
    return sorted(papers, key=lambda p: order.get(p.pmid, len(order)))
