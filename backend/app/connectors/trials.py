"""ClinicalTrials.gov API v2."""

from dataclasses import dataclass, field

from ..config import Settings
from ..errors import SourceUnavailable
from .http import get_json

BASE = "https://clinicaltrials.gov/api/v2/studies"
SOURCE = "ClinicalTrials.gov"
FIELDS = ",".join(
    [
        "protocolSection.identificationModule",
        "protocolSection.statusModule",
        "protocolSection.designModule.phases",
        "protocolSection.conditionsModule.conditions",
        "protocolSection.armsInterventionsModule.interventions",
        "protocolSection.descriptionModule.briefSummary",
    ]
)
_PHASES = {
    "EARLY_PHASE1": "Early Phase 1",
    "PHASE1": "Phase 1",
    "PHASE2": "Phase 2",
    "PHASE3": "Phase 3",
    "PHASE4": "Phase 4",
    "NA": "Not applicable",
}


@dataclass
class Trial:
    nct_id: str
    title: str
    status: str
    phase: str | None = None
    conditions: list[str] = field(default_factory=list)
    interventions: list[str] = field(default_factory=list)
    summary: str = ""
    start_date: str | None = None

    @property
    def url(self) -> str:
        return f"https://clinicaltrials.gov/study/{self.nct_id}"

    @property
    def start_year(self) -> int | None:
        if self.start_date and self.start_date[:4].isdigit():
            return int(self.start_date[:4])
        return None


def _parse(study: dict) -> Trial | None:
    ps = study.get("protocolSection") or {}
    ident = ps.get("identificationModule") or {}
    nct = ident.get("nctId")
    title = ident.get("briefTitle") or ident.get("officialTitle")
    if not nct or not title:
        return None
    status = (ps.get("statusModule") or {}).get("overallStatus", "UNKNOWN")
    phases = (ps.get("designModule") or {}).get("phases") or []
    interventions = (ps.get("armsInterventionsModule") or {}).get("interventions") or []
    return Trial(
        nct_id=nct,
        title=title,
        status=status.replace("_", " ").title(),
        phase=" / ".join(_PHASES.get(p, p) for p in phases) or None,
        conditions=(ps.get("conditionsModule") or {}).get("conditions") or [],
        interventions=[i["name"] for i in interventions if i.get("name")],
        summary=((ps.get("descriptionModule") or {}).get("briefSummary") or "").strip(),
        start_date=((ps.get("statusModule") or {}).get("startDateStruct") or {}).get("date"),
    )


async def search(settings: Settings, query: str, page_size: int = 10) -> list[Trial]:
    data = await get_json(
        settings,
        BASE,
        source=SOURCE,
        params={
            "query.term": query,
            "pageSize": page_size,
            "sort": "@relevance",
            "fields": FIELDS,
            "format": "json",
        },
    )
    if not isinstance(data, dict):
        raise SourceUnavailable(SOURCE)
    return [t for t in (_parse(s) for s in data.get("studies", [])) if t]
