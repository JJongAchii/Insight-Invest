"""Read the first-party publication lists used by the research library."""

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urlencode, urljoin, urlsplit, urlunsplit
from xml.etree import ElementTree

from bs4 import BeautifulSoup
from qdata.radar_http import fetch_public

JPM_SITE = "https://www.jpmorganchase.com/about/technology/research/ai/ai-research-publications"
MAN_QUERY = urlencode({"audience[field_flexible_topics:1540]": "field_flexible_topics:1540"})


@dataclass(frozen=True)
class Source:
    name: str
    url: str
    listing: str
    scope: str


SOURCES = {
    "jpm": Source(
        "JPMorganChase AI Research", JPM_SITE,
        "https://www.jpmorganchase.com/content/dam/jpmorgan/air-publications/html/AIR-publications.bib",
        "공개 논문 목록 중 거래·자산가격·포트폴리오·금융위험 연구",
    ),
    "aqr": Source(
        "AQR", "https://www.aqr.com/Insights/Research/Journal-Article",
        "https://www.aqr.com/Insights/Research/Journal-Article", "Journal Article에 실린 기명 연구",
    ),
    "oxford": Source(
        "Oxford-Man Institute", "https://oxford-man.ox.ac.uk/research/papers",
        "https://oxford-man.ox.ac.uk/research/papers", "연구소 논문 목록에 저자와 원문이 있는 자료",
    ),
    "two-sigma": Source(
        "Two Sigma", "https://www.twosigma.com/topic/markets-economy/",
        "https://www.twosigma.com/topic/markets-economy/feed/",
        "Markets & Economy에 실린 글 중 연구 원문을 제공하는 자료",
    ),
    "man": Source(
        "Man Group", "https://www.man.com/insights?" + MAN_QUERY,
        "https://www.man.com/insights?" + MAN_QUERY,
        "학술 협력 자료 중 저자·도표·원문을 갖춘 시장 및 포트폴리오 연구",
    ),
    "rfs": Source(
        "The Review of Financial Studies", "https://academic.oup.com/rfs",
        "https://api.crossref.org/journals/0893-9454/works?" + urlencode({
            "sort": "published-online", "order": "desc", "rows": 100,
            "select": "DOI,title,author,published-online,ISSN,type",
        }),
        "출판사가 Crossref에 등록한 금융 AI·자산가격·계량투자 논문. 전문은 구독이 필요할 수 있음",
    ),
}

# This bibliography includes computer vision, watermarking and general NLP. Scope the
# investment question at the title, independently of the authors' employer.
JPM_FINANCE = re.compile(
    r"\b(?:portfolios?|asset pric(?:es?|ing)|market mak(?:ers?|ing)|"
    r"hedg(?:e|es|ing)|invest(?:ing|ment|ments|ors?)|stocks?|equit(?:y|ies)|"
    r"market liquidity|order books?|(?:trade|order|optimal) execution|derivative pric(?:e|ing)|"
    r"trading (?:strategies|agents|networks|via)|volatility|risk premi\w*|"
    r"credit risk|financial markets?|option pric(?:e|ing)|fixed income)\b", re.I,
)
QUANT_METHODS = re.compile(
    r"\b(?:machine learning|deep learning|neural networks?|large language models?|"
    r"return predict\w*|factor (?:model\w*|loadings?|investing)|momentum|term structure|"
    r"regimes?|trend following|capital market assumptions|systematic strateg\w*|inflation)\b", re.I,
)
NON_PAPERS = re.compile(r"\b(?:interview|podcast|webinar|office hours|over coffee)\b", re.I)


def _link(value, base=""):
    value = str(value or "").strip()
    if not value or value.startswith("#"):
        return ""
    url = urljoin(base, value)
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        return ""
    return urlunsplit((parts.scheme, parts.netloc, parts.path, parts.query, ""))


def identity(url):
    """Normalize only aliases that the publisher treats as the same work."""
    p = urlsplit(url)
    host = (p.hostname or "").lower()
    path = p.path.rstrip("/")
    if host in {"arxiv.org", "www.arxiv.org"}:
        match = re.fullmatch(r"/(?:abs|pdf)/(.+?)(?:v\d+)?(?:\.pdf)?", path)
        if match:
            return "arxiv:" + match[1]
    if host in {"doi.org", "dx.doi.org"}:
        return "doi:" + path.lstrip("/").lower()
    if host in {"aqr.com", "www.aqr.com"}:
        host, path = "www.aqr.com", path.lower()
    return urlunsplit(("https", host, path, p.query, ""))


def entry_id(url):
    return hashlib.sha256(identity(url).encode()).hexdigest()


def _entry(title, url, authors="", issued="", **extra):
    return dict(title=" ".join(title.split()), url=url, authors=authors, issued=issued, **extra)


def _jpm(raw):
    import bibtexparser

    works = bibtexparser.loads(raw.decode("utf-8-sig")).entries
    if not works or not any("title" in work and "year" in work for work in works):
        raise ValueError("JPM 서지 목록을 읽을 수 없음")
    rows = []
    for work in works:
        title = work.get("title", "").replace("{", "").replace("}", "")
        url = _link(work.get("url")) or (_link("https://doi.org/" + work["doi"]) if work.get("doi") else "")
        if url and JPM_FINANCE.search(title):
            rows.append(_entry(title, url, work.get("author", "").replace(" and ", " · "),
                               work.get("year", ""), venue=work.get("journal") or work.get("booktitle", "")))
    return rows


def _aqr(raw):
    base = SOURCES["aqr"].url
    cards = BeautifulSoup(raw, "html.parser").select(".search-list__item")
    rows = []
    for card in cards:
        a = card.select_one("h2 a[href]")
        if not a:
            continue
        title = a.get_text(" ", strip=True)
        url = _link(a["href"], base)
        if urlsplit(url).hostname != "www.aqr.com" or "/research/journal-article/" not in url.lower():
            continue
        if NON_PAPERS.search(title):
            continue
        date = card.select_one(".article__date")
        author = " · ".join(n.get_text(" ", strip=True) for n in card.select(".article__author a"))
        stamp = next(date.stripped_strings, "") if date else ""
        if title and author:
            rows.append(_entry(title, url, author, _us_date(stamp)))
    if not cards or not any(c.select_one("h2 a[href]") for c in cards):
        raise ValueError("AQR 논문 목록을 읽을 수 없음")
    return rows


def _us_date(text):
    for fmt in ("%B %d, %Y", "%b %d, %Y", "%b %Y"):
        try:
            date = datetime.strptime(text.strip(), fmt)
            return date.strftime("%Y-%m" if fmt == "%b %Y" else "%Y-%m-%d")
        except ValueError:
            pass
    return ""


def _oxford(raw):
    cards = BeautifulSoup(raw, "html.parser").select("article[aria-labelledby]")
    rows = []
    for card in cards:
        h = card.select_one("h2")
        a = card.select_one(".actions a[href]")
        authors = " · ".join(n.get_text(" ", strip=True) for n in card.select("ul li"))
        if h and a and authors and (url := _link(a["href"])):
            date = card.find("strong", string=re.compile("Date Written"))
            stamp = date.parent.get_text(" ", strip=True).split(":", 1)[-1] if date else ""
            download = card.select_one('.actions a[aria-label^="Download"][href]')
            rows.append(_entry(h.get_text(" ", strip=True), url, authors, _us_date(stamp),
                               pdf=_link(download["href"]) if download else ""))
    if not rows:
        raise ValueError("Oxford-Man 논문 목록을 읽을 수 없음")
    return rows


def _two_sigma(raw):
    items = ElementTree.fromstring(raw).findall("./channel/item")
    if not items:
        raise ValueError("Two Sigma 발행 목록을 읽을 수 없음")
    rows = []
    for item in items:
        title = item.findtext("title", "").strip()
        url = _link(item.findtext("link", ""))
        if urlsplit(url).hostname != "www.twosigma.com" or NON_PAPERS.search(title):
            continue
        authors = item.findtext("{http://purl.org/dc/elements/1.1/}creator", "")
        date = item.findtext("pubDate")
        rows.append(_entry(title, url, authors, parsedate_to_datetime(date).date().isoformat() if date else ""))
    return rows


def _man(raw):
    soup = BeautifulSoup(raw, "html.parser")
    control = soup.select_one('form[id^="views-exposed-form-content-blocks-block-3"]')
    if not control or not control.select_one('input[value="field_flexible_topics:1540"][checked]'):
        raise ValueError("Man 학술 협력 목록의 선택 상태를 확인할 수 없음")
    cards = control.parent.select('a[aria-label][href*="/insights/"]')
    if not cards:
        raise ValueError("Man 학술 협력 자료 목록을 읽을 수 없음")
    rows = []
    for a in cards:
        h = a.select_one("h2, h3, h4, h5")
        url = _link(a["href"], SOURCES["man"].url)
        if h and urlsplit(url).hostname == "www.man.com":
            title = h.get_text(" ", strip=True)
            if NON_PAPERS.search(title) or not (QUANT_METHODS.search(title) or JPM_FINANCE.search(title)):
                continue
            stamp = re.search(r"\b([A-Z][a-z]{2} 20\d\d)\b", a.get("aria-label", ""))
            rows.append(_entry(title, url, issued=_us_date(stamp[1]) if stamp else ""))
    return rows


def _rfs(raw):
    items = json.loads(raw)["message"]["items"]
    if not items or not any("0893-9454" in work.get("ISSN", []) for work in items):
        raise ValueError("RFS 발행 서지를 확인할 수 없음")
    rows = []
    for work in items:
        title = BeautifulSoup(next(iter(work.get("title", [])), ""), "html.parser").get_text(" ", strip=True)
        doi = work.get("DOI", "")
        if (work.get("type") != "journal-article" or not doi.startswith("10.1093/rfs/")
                or not (QUANT_METHODS.search(title) or JPM_FINANCE.search(title))
                or re.search(r"^(?:corrigendum|erratum|correction|retraction)\b", title, re.I)):
            continue
        authors = [" ".join(filter(None, (a.get("given"), a.get("family")))) for a in work.get("author", [])]
        date = work.get("published-online", {}).get("date-parts", [[]])[0]
        if any(authors) and date:
            issued = "-".join(str(n).zfill(2) for n in date)
            rows.append(_entry(title, "https://doi.org/" + doi, " · ".join(filter(None, authors)), issued))
    return rows


def read_listing(source_id):
    source = SOURCES[source_id]
    host = urlsplit(source.listing).hostname
    mime = {"text/html"}
    if source_id == "jpm":
        # The fixed .bib resource currently omits Content-Type; its parser validates the body.
        mime = {"", "text/plain", "application/x-bibtex", "application/octet-stream"}
    elif source_id == "two-sigma":
        mime = {"application/rss+xml", "application/xml", "text/xml"}
    elif source_id == "rfs":
        mime = {"application/json"}
    raw, _ = fetch_public(source.listing, allowed_hosts={host}, mime_types=mime)
    parse = {"jpm": _jpm, "aqr": _aqr, "oxford": _oxford, "two-sigma": _two_sigma, "man": _man, "rfs": _rfs}
    return parse[source_id](raw)


def paper_from_article(source_id, entry):
    """Only dedicated paper links on mixed-format sites qualify for the reading shelf."""
    if source_id not in {"two-sigma", "man"}:
        return entry
    site = urlsplit(SOURCES[source_id].url).hostname
    raw, _ = fetch_public(entry["url"], allowed_hosts={site}, mime_types={"text/html"})
    soup = BeautifulSoup(raw, "html.parser")
    body = soup.find("main") or soup.find("article")
    if not body:
        raise ValueError("공식 기사 본문을 확인할 수 없음")
    if source_id == "man":
        authors = " · ".join(n.get_text(" ", strip=True) for n in body.select("#article-authors a .fw-600"))
        if not authors or not body.select_one(".chart-header, figure, table"):
            return None
        entry = {**entry, "authors": authors}
    for a in body.select("a[href]"):
        url = _link(a["href"], entry["url"])
        p = urlsplit(url)
        label = a.get("aria-label") or " ".join(a.stripped_strings)
        is_pdf = p.path.lower().endswith(".pdf")
        if p.hostname == site and is_pdf and re.search(r"download|paper|research|report|full|as PDF", label, re.I):
            return {**entry, "pdf": url}
        if p.hostname in {"papers.ssrn.com", "arxiv.org", "doi.org"} and re.search(
            r"(?:full|read|download|view) (?:the |our )?(?:research )?paper|^ssrn$", label, re.I
        ):
            return {**entry, "original": url}
    return None
