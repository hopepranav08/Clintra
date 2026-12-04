"""Uploaded files: type detection by content, text extraction, chunking.

Files are processed in memory and never written to disk or stored; only the extracted
text (as chunks with embeddings) is kept, scoped to one chat session.
"""

import io
import re
import unicodedata

import filetype
from docx import Document as DocxDocument
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from ..errors import AppError

IMAGE_MIMES = {"image/png", "image/jpeg", "image/webp"}
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
TEXT_SUFFIXES = (".txt", ".md", ".markdown", ".csv")
MAX_CHUNKS = 200
STORED_TEXT_CHARS = 20_000


def detect_kind(data: bytes, filename: str) -> str | None:
    """pdf | docx | image | text, decided by the bytes, not the client's name or MIME."""
    guess = filetype.guess(data)
    if guess is not None:
        if guess.mime == "application/pdf":
            return "pdf"
        if guess.mime == DOCX_MIME:
            return "docx"
        if guess.mime in IMAGE_MIMES:
            return "image"
        return None
    if filename.lower().endswith(TEXT_SUFFIXES):
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            return None
        return "text"
    return None


def image_mime(data: bytes) -> str:
    guess = filetype.guess(data)
    return guess.mime if guess else "application/octet-stream"


def clean_filename(name: str | None) -> str:
    base = re.split(r"[\\/]", name or "")[-1]
    base = "".join(ch for ch in base if unicodedata.category(ch)[0] != "C").strip()
    return (base or "upload")[:100]


def extract_text(data: bytes, kind: str, max_pages: int) -> tuple[str, int | None]:
    """(text, page count). Raises AppError for unreadable or oversized documents."""
    if kind == "pdf":
        try:
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted:
                raise AppError(
                    "Password-protected PDFs aren't supported.", code="unsupported_file", status=415
                )
            pages = len(reader.pages)
            if pages > max_pages:
                raise AppError(
                    f"PDFs can have at most {max_pages} pages.", code="too_many_pages", status=422
                )
            text = "\n\n".join((p.extract_text() or "") for p in reader.pages)
        except (PdfReadError, ValueError, KeyError) as exc:
            raise AppError(
                "That PDF couldn't be read.", code="unreadable_file", status=422
            ) from exc
        return text, pages
    if kind == "docx":
        try:
            doc = DocxDocument(io.BytesIO(data))
        except Exception as exc:
            raise AppError(
                "That Word file couldn't be read.", code="unreadable_file", status=422
            ) from exc
        parts = [p.text for p in doc.paragraphs]
        for table in doc.tables:
            for row in table.rows:
                parts.append(" | ".join(cell.text for cell in row.cells))
        return "\n".join(parts), None
    if kind == "text":
        return data.decode("utf-8"), None
    raise AppError("Unsupported file.", code="unsupported_file", status=415)


def chunk_text(text: str, size: int = 1200, overlap: int = 150) -> list[str]:
    """Split on paragraph boundaries into chunks of at most `size` chars, with overlap."""
    text = re.sub(r"[ \t]+", " ", text).strip()
    if not text:
        return []
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    pieces: list[str] = []
    for p in paragraphs:  # hard-split paragraphs longer than a chunk
        while len(p) > size:
            cut = p.rfind(" ", 0, size)
            cut = cut if cut > size // 2 else size
            pieces.append(p[:cut].strip())
            p = p[cut:].strip()
        if p:
            pieces.append(p)

    chunks: list[str] = []
    current = ""
    for piece in pieces:
        candidate = f"{current}\n\n{piece}" if current else piece
        if len(candidate) <= size:
            current = candidate
            continue
        chunks.append(current)
        tail = current[-overlap:]
        tail = tail[tail.find(" ") + 1 :] if " " in tail else tail
        current = f"{tail} {piece}" if len(tail) + 1 + len(piece) <= size else piece
    if current:
        chunks.append(current)
    return chunks
