"""Load a bounded, citable extract from a publication already in the library."""

import json
import re
from dataclasses import dataclass
from urllib.error import HTTPError
from urllib.parse import quote, unquote, urlsplit

from bs4 import BeautifulSoup

from module import (
    institutions_text,
    research_analysis as analysis,
    research_library_sources as sources,
)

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
    main = soup.find("main") or soup.find("article") or soup
    citation = soup.select_one('meta[name="citation_pdf_url"][content]')
    pdf_links = [citation["content"]] if citation else []
    parsed = urlsplit(url)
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
        if parts.hostname == "arxiv.org" and re.fullmatch(r"/abs/[\w./-]+", parts.path):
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
    return None
