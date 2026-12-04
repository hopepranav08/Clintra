"""Chat export (Markdown, JSON, PDF) and citation export (BibTeX, RIS, CSV)."""

import csv
import io
import re
from datetime import UTC, datetime
from pathlib import Path

from fpdf import FPDF
from fpdf.enums import XPos, YPos

from ..models import ChatMessage, ChatSession

FONTS = Path(__file__).resolve().parents[1] / "assets" / "fonts"
EXPORT_VERSION = 1


def slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:40] or "chat"


def filename(session: ChatSession, ext: str) -> str:
    return f"clintra-{slug(session.title)}-{datetime.now(UTC):%Y-%m-%d}.{ext}"


def _source_line(s: dict) -> str:
    bits = [s.get("title", "")]
    if s.get("authors"):
        bits.append(", ".join(s["authors"][:3]))
    if s.get("venue"):
        bits.append(s["venue"])
    if s.get("year"):
        bits.append(str(s["year"]))
    ident = s.get("id", "")
    label = {"paper": f"PMID {ident}", "trial": ident}.get(s.get("kind", ""), ident)
    line = " — ".join(b for b in bits if b) + f". {label}"
    return line + (f" {s['url']}" if s.get("url") else "")


def to_markdown(session: ChatSession, messages: list[ChatMessage]) -> str:
    out = [
        f"# {session.title}",
        "",
        f"_Exported from Clintra on {datetime.now(UTC):%Y-%m-%d %H:%M} UTC. "
        "Summaries of published research, not medical advice._",
        "",
    ]
    for m in messages:
        out += [f"## {'You' if m.role == 'user' else 'Clintra'}", "", m.content.strip(), ""]
        if m.sources:
            out += ["**Sources**", ""]
            out += [f"{s.get('n', i)}. {_source_line(s)}" for i, s in enumerate(m.sources, 1)]
            out.append("")
    return "\n".join(out).rstrip() + "\n"


def to_json(session: ChatSession, messages: list[ChatMessage]) -> dict:
    return {
        "clintra_export": EXPORT_VERSION,
        "title": session.title,
        "exported_at": datetime.now(UTC).isoformat(),
        "messages": [
            {
                "role": m.role,
                "content": m.content,
                "mode": m.mode,
                "sources": m.sources,
                "created_at": m.created_at.isoformat(),
            }
            for m in messages
        ],
    }


def _para(pdf: FPDF, h: float, txt: str, **kw) -> None:
    pdf.multi_cell(0, h, txt, new_x=XPos.LMARGIN, new_y=YPos.NEXT, **kw)


def to_pdf(session: ChatSession, messages: list[ChatMessage]) -> bytes:
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_font("DejaVu", "", str(FONTS / "DejaVuSans.ttf"))
    pdf.add_font("DejaVu", "B", str(FONTS / "DejaVuSans-Bold.ttf"))
    pdf.add_page()
    pdf.set_font("DejaVu", "B", 16)
    _para(pdf, 9, session.title)
    pdf.set_font("DejaVu", "", 8)
    _para(
        pdf,
        5,
        f"Exported from Clintra on {datetime.now(UTC):%Y-%m-%d %H:%M} UTC. "
        "Summaries of published research, not medical advice.",
    )
    pdf.ln(3)
    for m in messages:
        pdf.set_font("DejaVu", "B", 11)
        _para(pdf, 7, "You" if m.role == "user" else "Clintra")
        pdf.set_font("DejaVu", "", 10)
        _para(pdf, 5.5, m.content.strip(), markdown=True)
        if m.sources:
            pdf.ln(1)
            pdf.set_font("DejaVu", "B", 9)
            _para(pdf, 5, "Sources")
            pdf.set_font("DejaVu", "", 8)
            for i, s in enumerate(m.sources, 1):
                _para(pdf, 4.5, f"{s.get('n', i)}. {_source_line(s)}")
        pdf.ln(4)
    return bytes(pdf.output())


# --- citations -----------------------------------------------------------------------


def unique_sources(messages: list[ChatMessage]) -> list[dict]:
    seen: set[tuple[str, str]] = set()
    out = []
    for m in messages:
        for s in m.sources or []:
            key = (s.get("kind", ""), s.get("id", ""))
            if key not in seen:
                seen.add(key)
                out.append(s)
    return out


def _bib(value: str) -> str:
    return value.replace("\\", "").replace("{", "(").replace("}", ")")


def to_bibtex(sources: list[dict]) -> str:
    entries = []
    for s in sources:
        kind, ident = s.get("kind"), str(s.get("id", ""))
        fields = {"title": s.get("title", "")}
        if kind == "paper":
            key, typ = f"pmid{ident}", "article"
            if s.get("authors"):
                fields["author"] = " and ".join(s["authors"])
            if s.get("venue"):
                fields["journal"] = s["venue"]
            fields["note"] = f"PMID: {ident}"
        else:
            key, typ = re.sub(r"[^A-Za-z0-9]", "", ident) or "source", "misc"
            fields["howpublished"] = {
                "trial": "ClinicalTrials.gov",
                "compound": "PubChem",
                "protein": "RCSB PDB / UniProt",
            }.get(kind, "Uploaded file")
        if s.get("year"):
            fields["year"] = str(s["year"])
        if s.get("url"):
            fields["url"] = s["url"]
        body = ",\n".join(f"  {k} = {{{_bib(v)}}}" for k, v in fields.items())
        entries.append(f"@{typ}{{{key},\n{body}\n}}")
    return "\n\n".join(entries) + "\n"


def to_ris(sources: list[dict]) -> str:
    lines = []
    for s in sources:
        lines.append("TY  - JOUR" if s.get("kind") == "paper" else "TY  - ELEC")
        lines.append(f"TI  - {s.get('title', '')}")
        lines += [f"AU  - {a}" for a in s.get("authors") or []]
        if s.get("venue"):
            lines.append(f"{'JO' if s.get('kind') == 'paper' else 'PB'}  - {s['venue']}")
        if s.get("year"):
            lines.append(f"PY  - {s['year']}")
        if s.get("url"):
            lines.append(f"UR  - {s['url']}")
        lines.append(f"ID  - {s.get('id', '')}")
        lines.append("ER  - ")
        lines.append("")
    return "\n".join(lines)


def to_csv(sources: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["kind", "id", "title", "authors", "venue", "year", "url"])
    for s in sources:
        w.writerow(
            [
                s.get("kind"),
                s.get("id"),
                s.get("title"),
                "; ".join(s.get("authors") or []),
                s.get("venue") or "",
                s.get("year") or "",
                s.get("url") or "",
            ]
        )
    return buf.getvalue()
