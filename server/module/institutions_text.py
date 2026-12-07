"""Text from archived institutional documents (ADR-0038, ADR-0039).

PDFs are cut to the span between ``%PDF-`` and the last ``%%EOF`` (some hosts serve an upload
envelope around the file) and opened with pypdf; an encrypted PDF is tried with the empty
password (Wells Fargo protects permissions only). CSV and JSON files get one preview page.
Web articles keep their main text only (trafilatura), and a podcast episode reads its show
notes or transcript from the episode metadata the collector stored; both are cut into parts of
at most ``PAGE_CHARS`` characters.
"""

from __future__ import annotations

import io
import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from pypdf import PdfReader

# One version per format: changing how one format is read re-extracts only that format's text.
PARSER_VERSIONS = {
    "pdf": "pypdf-6.18.0+1",
    "csv": "csv+1",
    "json": "json+1",
    "html": "trafilatura-2.0.0+1",
    "podcast": "podcast+1",
}
CSV_PREVIEW_LINES = 200
PREVIEW_CHARS = 100_000
PAGE_CHARS = 4_000

Status = Literal["ok", "empty", "encrypted", "failed", "unsupported"]

# pypdf reports recoverable damage through logging; a malformed file must not flood the logs.
logging.getLogger("pypdf").setLevel(logging.ERROR)

_TOOL_TITLE = re.compile(
    r"^(microsoft (word|powerpoint|excel)|untitled|notebook|default title)", re.I
)
_FILE_SUFFIX = re.compile(r"\.(pptx?|docx?|xlsx?|indd|pdf)$", re.I)
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_PARAGRAPH_BREAK = re.compile(r"\n+")


@dataclass(frozen=True)
class Extracted:
    status: Status
    pages: tuple[str, ...]
    title_meta: str
    error: str
    source_pages: int = 0  # the document's own page count; more than len(pages) when cut
    media_url: str = ""  # podcast episodes: the audio
    media_type: str = ""


def parser_version(fmt: str) -> str:
    return PARSER_VERSIONS.get(fmt, "none")


def paginate(text: str, limit: int = PAGE_CHARS) -> tuple[str, ...]:
    """Parts of at most ``limit`` characters, cut between paragraphs, else between sentences,
    else at a space. Only whitespace changes."""
    pieces: list[tuple[str, str]] = []  # (text, separator before it)
    for raw_paragraph in _PARAGRAPH_BREAK.split(text):
        paragraph = " ".join(raw_paragraph.split())
        if not paragraph:
            continue
        if len(paragraph) <= limit:
            pieces.append((paragraph, "\n\n"))
            continue
        separator = "\n\n"
        for sentence in _SENTENCE_END.split(paragraph):
            for chunk in _hard_cut(sentence, limit):
                pieces.append((chunk, separator))
                separator = " "
    pages: list[str] = []
    current = ""
    for piece, separator in pieces:
        joined = f"{current}{separator}{piece}" if current else piece
        if len(joined) <= limit:
            current = joined
        else:
            pages.append(current)
            current = piece
    if current:
        pages.append(current)
    return tuple(pages)


def _hard_cut(sentence: str, limit: int) -> list[str]:
    chunks = []
    while len(sentence) > limit:
        cut = sentence.rfind(" ", 0, limit + 1)
        cut = cut if cut > 0 else limit
        chunks.append(sentence[:cut])
        sentence = sentence[cut:].lstrip()
    if sentence:
        chunks.append(sentence)
    return chunks


def _failure(exc: Exception) -> str:
    return f"{type(exc).__name__}: {exc}"[:300]


def _pdf_title(reader: PdfReader) -> str:
    metadata = reader.metadata or {}
    return " ".join(str(metadata.get("/Title") or "").split())


def _pdf(raw: bytes, max_pages: int | None, seconds_left: Callable[[], float] | None) -> Extracted:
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
        total = len(reader.pages)
        count = total if max_pages is None else min(total, max_pages)
        pages, unreadable = [], 0
        for i in range(count):
            if seconds_left is not None and seconds_left() <= 0:
                # The run must finish its other steps; the document keeps the reason.
                error = f"ran out of time after {i} of {total} pages"
                return Extracted("failed", (), title, error, source_pages=total)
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
        return Extracted("empty", (), title, "", source_pages=total)
    note = f"{unreadable} page(s) could not be read" if unreadable else ""
    return Extracted("ok", tuple(pages), title, note, source_pages=total)


def _csv(raw: bytes) -> Extracted:
    lines = raw.decode("utf-8-sig", errors="replace").splitlines()[:CSV_PREVIEW_LINES]
    preview = "\n".join(lines).strip()[:PREVIEW_CHARS]
    return Extracted("ok", (preview,), "", "", 1) if preview else Extracted("empty", (), "", "")


def _json(raw: bytes) -> Extracted:
    try:
        payload = json.loads(raw)
    except ValueError as exc:
        return Extracted("failed", (), "", _failure(exc))
    preview = json.dumps(payload, indent=2, ensure_ascii=False)[:PREVIEW_CHARS]
    return Extracted("ok", (preview,), "", "", 1)


def _html(raw: bytes) -> Extracted:
    try:
        import trafilatura  # imported here: the API serves text and never extracts it

        # Balanced mode: precision mode dropped whole article bodies on production pages.
        # deduplicate stays off: its cache lives for the whole process, so a warm poller
        # reading a page again would lose the paragraphs it had already seen.
        text = trafilatura.extract(
            raw,
            output_format="txt",
            include_comments=False,
            include_tables=True,
            deduplicate=False,
        )
    except Exception as exc:  # a page the parser cannot read
        return Extracted("failed", (), "", _failure(exc))
    pages = paginate(text or "")
    if not pages:
        return Extracted("empty", (), "", "")
    return Extracted("ok", pages, "", "", len(pages))


def _podcast(raw: bytes) -> Extracted:
    try:
        payload = json.loads(raw)
    except ValueError as exc:
        return Extracted("failed", (), "", _failure(exc))
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        return Extracted("failed", (), "", "not a schema 1 episode record")
    media_url = str(payload.get("media_url") or "")
    media_type = str(payload.get("media_type") or "")
    if not media_url.startswith(("https://", "http://")):  # from someone else's feed
        media_url = media_type = ""
    pages = paginate(str(payload.get("summary") or ""))
    return Extracted(
        "ok" if pages else "empty",
        pages,
        "",
        "",
        len(pages),
        media_url=media_url,
        media_type=media_type,
    )


def extract(
    raw: bytes,
    *,
    fmt: str,
    max_pages: int | None = None,
    seconds_left: Callable[[], float] | None = None,
) -> Extracted:
    """The document's text. Institutional PDFs have no page cap; the research library passes its
    own. With seconds_left, a PDF stops before a page when the run has no time left."""
    if fmt == "pdf":
        return _pdf(raw, max_pages, seconds_left)
    if fmt == "csv":
        return _csv(raw)
    if fmt == "json":
        return _json(raw)
    if fmt == "html":
        return _html(raw)
    if fmt == "podcast":
        return _podcast(raw)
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
