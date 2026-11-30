"""Text from archived institutional documents (ADR-0038).

PDFs are cut to the span between ``%PDF-`` and the last ``%%EOF`` (some hosts serve an upload
envelope around the file) and opened with pypdf; an encrypted PDF is tried with the empty
password (Wells Fargo protects permissions only). CSV and JSON files get one preview page.
"""

from __future__ import annotations

import io
import json
import logging
import re
from dataclasses import dataclass
from typing import Literal

from pypdf import PdfReader

PARSER_VERSION = "pypdf-6.18.0+1"
CSV_PREVIEW_LINES = 200
PREVIEW_CHARS = 100_000

Status = Literal["ok", "empty", "encrypted", "failed", "unsupported"]

# pypdf reports recoverable damage through logging; a malformed file must not flood the logs.
logging.getLogger("pypdf").setLevel(logging.ERROR)

_TOOL_TITLE = re.compile(
    r"^(microsoft (word|powerpoint|excel)|untitled|notebook|default title)", re.I
)
_FILE_SUFFIX = re.compile(r"\.(pptx?|docx?|xlsx?|indd|pdf)$", re.I)


@dataclass(frozen=True)
class Extracted:
    status: Status
    pages: tuple[str, ...]
    title_meta: str
    error: str


def _failure(exc: Exception) -> str:
    return f"{type(exc).__name__}: {exc}"[:300]


def _pdf_title(reader: PdfReader) -> str:
    metadata = reader.metadata or {}
    return " ".join(str(metadata.get("/Title") or "").split())


def _pdf(raw: bytes, max_pages: int) -> Extracted:
    start = raw.find(b"%PDF-")
    if start < 0:
        return Extracted("failed", (), "", "no %PDF- header")
    end = raw.rfind(b"%%EOF")
    body = raw[start : end + len(b"%%EOF")] if end > start else raw[start:]
    try:
        reader = PdfReader(io.BytesIO(body), strict=False)
        if reader.is_encrypted:
            try:
                if not reader.decrypt(""):
                    return Extracted("encrypted", (), "", "the PDF needs a password")
            except Exception as exc:  # unsupported crypto handler, damaged dictionary
                return Extracted("encrypted", (), "", _failure(exc))
        title = _pdf_title(reader)
        count = min(len(reader.pages), max_pages)
        pages, unreadable = [], 0
        for i in range(count):
            # One damaged page must not cost the rest of the document.
            try:
                pages.append((reader.pages[i].extract_text() or "").strip())
            except Exception:
                pages.append("")
                unreadable += 1
    except Exception as exc:
        return Extracted("failed", (), "", _failure(exc))
    if not any(pages):
        if unreadable:
            return Extracted("failed", (), title, f"{unreadable} page(s) could not be read")
        return Extracted("empty", (), title, "")
    note = f"{unreadable} page(s) could not be read" if unreadable else ""
    return Extracted("ok", tuple(pages), title, note)


def _csv(raw: bytes) -> Extracted:
    lines = raw.decode("utf-8-sig", errors="replace").splitlines()[:CSV_PREVIEW_LINES]
    preview = "\n".join(lines).strip()[:PREVIEW_CHARS]
    return Extracted("ok", (preview,), "", "") if preview else Extracted("empty", (), "", "")


def _json(raw: bytes) -> Extracted:
    try:
        payload = json.loads(raw)
    except ValueError as exc:
        return Extracted("failed", (), "", _failure(exc))
    preview = json.dumps(payload, indent=2, ensure_ascii=False)[:PREVIEW_CHARS]
    return Extracted("ok", (preview,), "", "")


def extract(raw: bytes, *, fmt: str, max_pages: int = 300) -> Extracted:
    if fmt == "pdf":
        return _pdf(raw, max_pages)
    if fmt == "csv":
        return _csv(raw)
    if fmt == "json":
        return _json(raw)
    return Extracted("unsupported", (), "", f"no text extractor for {fmt!r}")


def display_title(
    title_meta: str, *, series_title: str, firm: str, division: str
) -> tuple[str, Literal["pdf_metadata", "series"]]:
    """The publisher's own title when the PDF metadata carries one, else the series title.

    Metadata often holds tool or template names ("Microsoft PowerPoint - …pptx", "Notebook") or
    only the firm; those fall back to the series title.
    """
    title = " ".join((title_meta or "").split())
    firm_names = {firm.casefold(), f"{firm} {division}".casefold()}
    if (
        6 <= len(title) <= 200
        and not _TOOL_TITLE.match(title)
        and not _FILE_SUFFIX.search(title)
        and title.casefold() not in firm_names
    ):
        return title, "pdf_metadata"
    return series_title, "series"
