import base64
import io

import httpx
import pytest
import respx
from docx import Document as DocxDocument
from fpdf import FPDF
from sqlalchemy import func, select

from app.models import Document, DocumentChunk
from app.services.files import chunk_text, detect_kind
from tests.helpers import ask, login, make_user, mock_literature, new_session, signup

# A valid 1x1 transparent PNG.
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
)


def make_pdf(pages: int = 2) -> bytes:
    pdf = FPDF()
    pdf.set_font("helvetica", size=11)
    for i in range(pages):
        pdf.add_page()
        pdf.multi_cell(
            0,
            6,
            f"Page {i + 1}. Metformin activates AMPK and inhibits mTOR signalling in colorectal "
            "cancer cells. In a cohort of 1,200 patients, metformin users had lower incidence. "
            * 3,
        )
    return bytes(pdf.output())


def make_docx() -> bytes:
    doc = DocxDocument()
    doc.add_heading("Aspirin study notes", 1)
    doc.add_paragraph("Low-dose aspirin reduced colorectal adenoma recurrence in two trials.")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


async def upload(client, sid: str, name: str, data: bytes, mime: str = "application/octet-stream"):
    return await client.post(f"/api/chat/sessions/{sid}/files", files={"file": (name, data, mime)})


# --- unit -------------------------------------------------------------------------------


def test_detect_kind_uses_magic_bytes():
    assert detect_kind(make_pdf(1), "x.bin") == "pdf"
    assert detect_kind(make_docx(), "notes.docx") == "docx"
    assert detect_kind(PNG, "photo.pdf") == "image"
    assert detect_kind(b"plain notes", "notes.md") == "text"
    assert detect_kind(b"plain notes", "paper.pdf") is None
    assert detect_kind(b"MZ\x90\x00binary", "pic.png") is None
    assert detect_kind(b"\xff\xfe\x00bad utf", "notes.txt") is None


def test_chunk_text_overlaps_and_bounds():
    text = "\n\n".join(f"Paragraph {i}. " + "word " * 120 for i in range(10))
    chunks = chunk_text(text, size=1200, overlap=150)
    assert len(chunks) > 3
    assert all(len(c) <= 1200 for c in chunks)
    assert chunks[1][:40] in chunks[0] or chunks[0][-60:].split()[-1] in chunks[1]
    assert chunk_text("   ") == []


# --- api --------------------------------------------------------------------------------


@pytest.fixture
async def chat(client):
    await signup(client)
    return await new_session(client)


async def test_upload_pdf_creates_chunks_and_summary(client, chat, db):
    r = await upload(client, chat, "metformin.pdf", make_pdf(2), "application/pdf")
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["document"]["kind"] == "pdf" and body["document"]["pages"] == 2
    assert body["document"]["chunks"] >= 1
    chunks = (await db.execute(select(func.count()).select_from(DocumentChunk))).scalar_one()
    assert chunks == body["document"]["chunks"]

    msgs = (await client.get(f"/api/chat/sessions/{chat}/messages")).json()
    assert [m["role"] for m in msgs] == ["user", "assistant"]
    assert "metformin.pdf" in msgs[0]["content"]
    assert msgs[1]["sources"] and msgs[1]["sources"][0]["kind"] == "file"
    assert body["message"]["id"] == msgs[1]["id"]

    listed = (await client.get(f"/api/chat/sessions/{chat}/files")).json()
    assert [f["title"] for f in listed] == ["metformin.pdf"]


async def test_upload_docx(client, chat):
    r = await upload(client, chat, "notes.docx", make_docx())
    assert r.status_code == 201, r.text
    assert r.json()["document"]["kind"] == "docx"


async def test_upload_spoofed_extension_rejected(client, chat):
    r = await upload(client, chat, "paper.pdf", b"just some text pretending to be a pdf")
    assert r.status_code == 415
    assert r.json()["error"]["code"] == "unsupported_file"
    r = await upload(client, chat, "pic.png", b"MZ\x90\x00" + b"\x00" * 100)
    assert r.status_code == 415


async def test_upload_too_large_413(client, chat, app, settings):
    app.state.settings = settings.model_copy(update={"max_upload_mb": 1})
    r = await upload(client, chat, "big.txt", b"a" * (1024 * 1024 + 10))
    assert r.status_code == 413


async def test_upload_too_many_pages(client, chat, app, settings):
    app.state.settings = settings.model_copy(update={"max_pdf_pages": 3})
    r = await upload(client, chat, "long.pdf", make_pdf(4))
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "too_many_pages"


async def test_upload_pdf_without_text(client, chat):
    pdf = FPDF()
    pdf.add_page()
    r = await upload(client, chat, "scan.pdf", bytes(pdf.output()))
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "no_text"


async def test_upload_other_users_session_404(app, client, chat, db):
    await make_user(db, "mallory@example.com", "mallory")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as other:
        await login(other, "mallory")
        r = await upload(other, chat, "x.txt", b"hello world notes", "text/plain")
        assert r.status_code == 404
        assert (await other.get(f"/api/chat/sessions/{chat}/files")).status_code == 404


async def test_image_upload_describes(client, chat, app):
    r = await upload(client, chat, "figure.png", PNG, "image/png")
    assert r.status_code == 201, r.text
    assert r.json()["document"]["kind"] == "image"
    assert ("image", False) in app.state.llm.calls
    assert (await client.get("/api/me/usage")).json()["used"] == 1


async def test_delete_file(client, chat, db):
    r = await upload(client, chat, "notes.txt", b"some notes about statins", "text/plain")
    doc_id = r.json()["document"]["id"]
    assert (await client.delete(f"/api/chat/sessions/{chat}/files/{doc_id}")).status_code == 204
    assert (await db.execute(select(func.count()).select_from(Document))).scalar_one() == 0
    assert (await db.execute(select(func.count()).select_from(DocumentChunk))).scalar_one() == 0


@respx.mock
async def test_chunks_used_as_sources_in_followup(client, chat):
    await upload(client, chat, "metformin.pdf", make_pdf(1), "application/pdf")
    mock_literature(respx.mock)
    _, events = await ask(client, chat, "What does the uploaded paper say about AMPK?")
    sources = next(d for e, d in events if e == "sources")["sources"]
    kinds = [s["kind"] for s in sources]
    assert "file" in kinds and kinds[-1] == "file"
    file_src = next(s for s in sources if s["kind"] == "file")
    assert file_src["title"] == "metformin.pdf"
