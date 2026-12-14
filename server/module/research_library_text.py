"""Load a bounded, citable extract from a publication already in the library."""

import html
import json
import re
from dataclasses import dataclass, replace
from urllib.error import HTTPError
from urllib.parse import quote, unquote, urlencode, urlsplit

from bs4 import BeautifulSoup

from module import (
    institutions_text,
    research_analysis as analysis,
    research_library_sources as sources,
)

# Raise when the loader learns to read something it could not before: items it once found
# unreadable are then tried again, once per version.
VERSION = 3
PAGE_LIMIT = 22
PAGE_TEXT_LIMIT = 16000
# Publisher hosts of stored items, plus the scholarly hosts their originals link to.
HTML_HOSTS = {
    "www.aqr.com", "ora.ox.ac.uk", "ojs.aaai.org", "aclanthology.org",
    "www.nber.org", "www.bis.org", "www.sciencedirect.com", "www.federalreserve.gov",
} | (sources.content_hosts() - {"api.crossref.org", "api.openalex.org"})
ABSTRACT_SELECTORS = {
    "www.aqr.com": ".article-page-body__wrapper > p",
    "www.nber.org": ".page-header__intro",
    "www.bis.org": ".publication-summary, .publication__abstract",
}
PDF_HOSTS = HTML_HOSTS | {
    "arxiv.org",
    "www.man.com",
    "www.twosigma.com",
    "www.jpmorganchase.com",
}


@dataclass(frozen=True)
class Extract:
    url: str
    scope: str
    pages: dict[str, str]
    page_count: int = 0

    @property
    def text(self) -> str:
        return " ".join(self.pages.values())


def _fragment(text: str, limit: int) -> str:
    """End at a sentence in the received text, retaining all intervening context."""
    head = " ".join(text.split())
    end = start = 0
    for passage in analysis._source_passages(head[: limit + 1]):
        size = len(passage["text"])
        if start + size > limit:
            break
        if passage["citable"]:
            end = start + size
        start += size + 1
    return head[:end]


def _pdf(url: str) -> Extract | None:
    try:
        raw, _ = sources.fetch_public(url, allowed_hosts=PDF_HOSTS, mime_types={"application/pdf"})
    except HTTPError as exc:
        if exc.code in {401, 403, 404, 410}:
            return None
        raise
    except ValueError:
        return None
    document = institutions_text.extract(raw, fmt="pdf", max_pages=PAGE_LIMIT)
    if document.status != "ok":
        return None
    sampled = {}
    per_page = min(4800, analysis.MAX_INPUT_CHARS // max(len(document.pages), 1) - 2)
    for index, text in enumerate(document.pages, 1):
        if page := _fragment(text, per_page):
            sampled[str(index)] = page
    if sampled:
        return Extract(url, "pdf_excerpt", sampled, document.source_pages)
    return None


DB_HOST = "www.dbresearch.com"
DB_REPORT = re.compile(r"/PROD/IE-PROD/(PROD\d{16})(?:/[^/]+)?\.pdf", re.I)


def _db_pdf(url: str) -> Extract | None:
    """Deutsche Bank Research sends a report's address to its PDF viewer, which names the file's download address."""
    report = DB_REPORT.fullmatch(urlsplit(url).path)
    if not report:
        return None
    viewer = f"https://{DB_HOST}/PROD/IE-PROD/PDFVIEWER.calias?pdfViewerPdfUrl={report[1]}&rwnode=REPORT"
    try:
        raw, _ = sources.fetch_public(viewer, allowed_hosts=HTML_HOSTS, mime_types={"text/html"})
    except HTTPError as exc:
        if exc.code in {401, 403, 404, 410}:
            return None
        raise
    text = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw
    found = re.search(r"\bvar pdfUrl\s*=\s*'([^']+)'", text)
    if not found:
        return None
    target = sources._link(html.unescape(found[1]), viewer)
    parts = urlsplit(target)
    if parts.hostname != DB_HOST or parts.path != f"/PROD/IE-PROD/{report[1]}.pdf":
        return None
    document = _pdf(target)
    # Readers follow the report's lasting address; the download address is only good for a while.
    return replace(document, url=url) if document else None


def _abstract(url: str, text: str) -> Extract | None:
    excerpt = _fragment(text, 6000)
    return Extract(url, "abstract", {"0": excerpt}) if len(excerpt) >= 180 else None


def _doi_abstract(url: str) -> Extract | None:
    doi = unquote(urlsplit(url).path.lstrip("/"))
    if not re.fullmatch(r"10\.\d{4,9}/\S+", doi):
        return None
    endpoint = "https://api.crossref.org/works/" + quote(doi, safe="/")
    try:
        raw, _ = sources.fetch_public(
            endpoint, allowed_hosts={"api.crossref.org"}, mime_types={"application/json"}
        )
    except HTTPError as exc:
        if exc.code == 404:
            return None
        raise
    work = json.loads(raw)["message"]
    if work.get("DOI", "").casefold() != doi.casefold():
        return None
    markup = BeautifulSoup(work.get("abstract") or "", "html.parser")
    for heading in markup.find_all(["title", "jats:title"]):
        heading.decompose()
    return _abstract(url, markup.get_text(" ", strip=True))


def _landing(url: str) -> Extract | None:
    try:
        raw, _ = sources.fetch_public(url, allowed_hosts=HTML_HOSTS, mime_types={"text/html"})
    except HTTPError as exc:
        if exc.code in {401, 403, 404, 410}:
            return None
        raise
    soup = BeautifulSoup(raw, "html.parser")
    parsed = urlsplit(url)
    # These pages put the article in an editorial body, while HTML <article> marks related tiles.
    editorial = soup.select_one(".AMMEditorial_body") if parsed.hostname == "am.jpmorgan.com" else None
    main = editorial or soup.find("main") or soup.find("article") or soup
    citation = soup.select_one('meta[name="citation_pdf_url"][content]')
    pdf_links = [citation["content"]] if citation else []
    if parsed.hostname == "www.aqr.com":
        pdf_links.extend(
            a["href"]
            for a in main.select("a[href]")
            if a["href"].lower().split("?")[0].endswith(".pdf")
            and re.search(r"/documents/(?:journal-articles|working-papers)/", a["href"], re.I)
            and "download" in a.get_text(" ", strip=True).lower()
        )
    if parsed.hostname == "www.bis.org":
        expected = re.sub(r"\.htm$", "", parsed.path) + ".pdf"
        pdf_links.extend(a["href"] for a in main.select("a[href]")
                         if urlsplit(sources._link(a["href"], url)).path == expected)
    for target in pdf_links[:2]:
        link = sources._link(target, url)
        if urlsplit(link).hostname in PDF_HOSTS and (document := _pdf(link)):
            return document
    selector = "#abstract, .abstract-content, .abstract, [role='doc-abstract'], [itemprop='abstract']"
    if publisher_selector := ABSTRACT_SELECTORS.get(parsed.hostname):
        selector += ", " + publisher_selector
    abstract = main.select_one(selector)
    if abstract:
        return _abstract(url, abstract.get_text(" ", strip=True))
    return _page_text(url, main)


OPENALEX_WORKS = "https://api.openalex.org/works"


def _words(text: str) -> list[str]:
    return re.sub(r"[^\w]+", " ", text.casefold()).split()


def _surnames(names) -> set[str]:
    return {words[-1] for name in names if (words := _words(name))}


def _openalex_abstract(row: dict) -> Extract | None:
    """A paper whose publisher shows no text: its abstract as OpenAlex indexes it, matched by title and author."""
    title = _words(row.get("title") or "")
    authors = _surnames(re.split(r"\s*·\s*", row.get("authors") or ""))
    if len(title) < 2 or not authors:
        return None
    query = urlencode({
        "filter": "title.search:" + " ".join(title),
        "select": "id,title,abstract_inverted_index,authorships",
        "per-page": "5",
    })
    raw, _ = sources.fetch_public(
        f"{OPENALEX_WORKS}?{query}", allowed_hosts={"api.openalex.org"}, mime_types={"application/json"}
    )
    for work in json.loads(raw).get("results") or []:
        names = (author.get("author", {}).get("display_name") or "" for author in work.get("authorships") or [])
        index = work.get("abstract_inverted_index") or {}
        if _words(work.get("title") or "") != title or not authors & _surnames(names) or not index:
            continue
        placed = sorted((position, word) for word, positions in index.items() for position in positions)
        excerpt = _fragment(" ".join(word for _, word in placed), 6000)
        if len(excerpt) >= 180:
            return Extract(work["id"], "index_abstract", {"0": excerpt})
    return None


def _page_text(url: str, main) -> Extract | None:
    """Research published as an official web article, read from its own paragraphs."""
    paragraphs = [" ".join(p.get_text(" ", strip=True).split()) for p in main.select("p, li")]
    body = " ".join(text for text in paragraphs if len(text) >= 60)
    excerpt = _fragment(body, PAGE_TEXT_LIMIT)
    return Extract(url, "page_text", {"0": excerpt}) if len(excerpt) >= 800 else None


def load(row: dict) -> Extract | None:
    seen = set()
    for url in (row.get("pdf"), row.get("original"), row["url"]):
        if not url or url in seen:
            continue
        seen.add(url)
        parts = urlsplit(url)
        document = None
        if parts.hostname == DB_HOST and DB_REPORT.fullmatch(parts.path):
            document = _db_pdf(url)
        elif parts.hostname == "arxiv.org" and re.fullmatch(r"/abs/[\w./-]+", parts.path):
            # One request at a time to arXiv. The scheduled worker makes calls minutes apart.
            document = _pdf("https://arxiv.org/pdf/" + parts.path.removeprefix("/abs/"))
        elif parts.hostname in PDF_HOSTS and (
            url == row.get("pdf") or parts.path.lower().endswith(".pdf")
        ):
            document = _pdf(url)
        elif parts.hostname in {"doi.org", "dx.doi.org"}:
            document = _doi_abstract(url)
        elif parts.hostname in HTML_HOSTS:
            document = _landing(url)
        if document:
            return document
    return _openalex_abstract(row)
