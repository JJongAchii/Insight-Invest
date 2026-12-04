"""Read the first-party publication lists used by the research library."""

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime
from email.utils import parsedate_to_datetime
from threading import Lock
from urllib.parse import urlencode, urljoin, urlsplit, urlunsplit
from xml.etree import ElementTree

from time import monotonic
from urllib.error import HTTPError

from bs4 import BeautifulSoup
from qdata.radar_http import fetch_public as _fetch_raw

ROBOTS_TOKEN = "researchradar"
ROBOTS_TTL = 6 * 3600
_ROBOTS: dict[str, tuple[float, str]] = {}
_ROBOTS_LOCK = Lock()


class RobotsDisallowed(PermissionError):
    """The publisher's robots.txt excludes this path for our client. Never retried another way."""


def _robots_text(host):
    with _ROBOTS_LOCK:
        cached = _ROBOTS.get(host)
        if cached and cached[0] > monotonic():
            return cached[1]
    try:
        raw, _ = _fetch_raw(f"https://{host}/robots.txt", allowed_hosts={host},
                            mime_types={"text/plain", "text/html", "application/octet-stream"})
        text = raw.decode("utf-8", "replace")
    except HTTPError as exc:
        if not 400 <= exc.code < 500:
            raise
        text = ""  # RFC 9309: an unavailable (4xx) robots.txt places no restriction.
    with _ROBOTS_LOCK:
        _ROBOTS[host] = (monotonic() + ROBOTS_TTL, text)
    return text


def robots_allows(text, path):
    """RFC 9309: our product token's group, else "*"; longest pattern wins; Allow wins a tie."""
    groups, agents, open_group = {}, [], False
    for line in text.splitlines():
        key, sep, value = line.split("#", 1)[0].partition(":")
        key, value = key.strip().lower(), value.strip()
        if not sep:
            continue
        if key == "user-agent":
            if open_group:
                agents, open_group = [], False
            agents.append(value.split("/", 1)[0].strip().lower())
        elif key in {"allow", "disallow"} and agents:
            open_group = True
            for agent in agents:
                groups.setdefault(agent, [])
                if value:
                    groups[agent].append((key == "allow", value))
    rules = groups.get(ROBOTS_TOKEN, groups.get("*", []))
    best = None
    for allow, pattern in rules:
        anchored = pattern.endswith("$")
        regex = "".join(".*" if ch == "*" else re.escape(ch) for ch in pattern.rstrip("$"))
        if re.match(regex + (r"\Z" if anchored else ""), path):
            rank = (len(pattern), allow)
            if best is None or rank > best:
                best = rank
    return best is None or best[1]


def fetch_public(url, *, allowed_hosts, mime_types):
    """Every library request honours the publisher's robots.txt before it is sent."""
    parts = urlsplit(url)
    path = (parts.path or "/") + ("?" + parts.query if parts.query else "")
    if parts.hostname in allowed_hosts and not robots_allows(_robots_text(parts.hostname), path):
        raise RobotsDisallowed(url)
    return _fetch_raw(url, allowed_hosts=allowed_hosts, mime_types=mime_types)


JPM_SITE = "https://www.jpmorganchase.com/about/technology/research/ai/ai-research-publications"
MAN_QUERY = urlencode({"audience[field_flexible_topics:1540]": "field_flexible_topics:1540"})


@dataclass(frozen=True)
class Source:
    name: str
    url: str
    listing: str
    scope: str
    # "institution": research a top institution publishes itself. "reference": top journals and
    # official working papers, shown on their own shelf without push alerts.
    shelf: str = "institution"


JOURNALS = {
    "rfs": ("0893-9454", "10.1093/rfs/"),
    "jf": ("0022-1082", "10.1111/jofi."),
    "jfec": ("1479-8409", "10.1093/jjfinec/"),
}

# These lists share Crossref's public pool. The other publishers can be checked in parallel.
_CROSSREF_LIST = Lock()
DC = "{http://purl.org/dc/elements/1.1/}"


def _journal_listing(issn):
    return f"https://api.crossref.org/journals/{issn}/works?" + urlencode({
        "sort": "published-online", "order": "desc", "rows": 100,
        "select": "DOI,title,author,published-online,ISSN,type",
    })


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
        "Two Sigma · Markets & Economy", "https://www.twosigma.com/topic/markets-economy/",
        "https://www.twosigma.com/topic/markets-economy/feed/",
        "Markets & Economy에 실린 글 중 연구 원문을 제공하는 자료",
    ),
    "two-sigma-data": Source(
        "Two Sigma · Data Science", "https://www.twosigma.com/topic/data-science/",
        "https://www.twosigma.com/topic/data-science/feed/",
        "데이터 과학 발행 목록 중 투자 연구 원문을 제공하는 글",
    ),
    "man": Source(
        "Man Group · 학술 협력", "https://www.man.com/insights?" + MAN_QUERY,
        "https://www.man.com/insights?" + MAN_QUERY,
        "학술 협력 자료 중 저자·도표·원문을 갖춘 시장 및 포트폴리오 연구",
    ),
    "rfs": Source(
        "The Review of Financial Studies", "https://academic.oup.com/rfs",
        _journal_listing(JOURNALS["rfs"][0]),
        "출판사가 Crossref에 등록한 금융 AI·자산가격·계량투자 논문",
        shelf="reference",
    ),
    "jf": Source(
        "The Journal of Finance", "https://afajof.org/journal-of-finance/",
        _journal_listing(JOURNALS["jf"][0]),
        "온라인 선게재 논문 중 자산가격·수익률 예측·포트폴리오 연구",
        shelf="reference",
    ),
    "jfe": Source(
        "Journal of Financial Economics", "https://www.jfinec.com/papers",
        "https://rss.sciencedirect.com/publication/science/0304405X",
        "Elsevier 공식 RSS 중 팩터·거래·자본시장 논문. 발행처 공개 범위에 따라 원문 링크로 제공",
        shelf="reference",
    ),
    "jfec": Source(
        "Journal of Financial Econometrics", "https://academic.oup.com/jfec",
        _journal_listing(JOURNALS["jfec"][0]),
        "온라인 선게재 논문 중 국면 전환·변동성·금융 계량과 머신러닝 연구",
        shelf="reference",
    ),
    "nber": Source(
        "NBER Working Papers", "https://www.nber.org/papers",
        "https://back.nber.org/rss/new.xml",
        "공식 주간 목록 중 자산가격·금융시장·경기 국면 연구. 워킹페이퍼",
        shelf="reference",
    ),
    "bis": Source(
        "BIS Working Papers", "https://www.bis.org/rss",
        "https://www.bis.org/doclist/bis_fsi_publs.rss",
        "공식 연구 RSS 중 금리·금융 여건·경기·금융기관 위험을 다룬 BIS 워킹페이퍼",
        shelf="reference",
    ),
    "feds": Source(
        "Federal Reserve · FEDS", "https://www.federalreserve.gov/econres/feds/",
        "https://www.federalreserve.gov/feeds/feds.xml",
        "연준 공식 워킹페이퍼 중 경기·금융시장·AI 연구와 공개 PDF",
        shelf="reference",
    ),
    "aqr-working": Source(
        "AQR Working Papers", "https://www.aqr.com/insights/research/working-paper",
        "https://www.aqr.com/insights/research/working-paper",
        "기명 워킹페이퍼 중 금융 머신러닝·투자 팩터·포트폴리오 연구",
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
    r"\b(?:machine learning|deep learning|artificial intelligence|neural networks?|large language models?|"
    r"return predict\w*|factor (?:model\w*|loadings?|investing)|momentum|term structure|"
    r"regimes?|trend following|capital market assumptions|systematic strateg\w*|inflation|"
    r"risk premi\w*|volatility|VIX|asset allocation|portfolio (?:construction|optimization))\b", re.I,
)
NON_PAPERS = re.compile(r"\b(?:interview|podcast|webinar|office hours|over coffee)\b", re.I)
INVESTMENT_RESEARCH = re.compile(
    r"\b(?:asset pric(?:e|es|ing)|financial markets?|financial conditions|macro[- ]?finance|"
    r"risk premi\w*|factor (?:model\w*|loadings?|investing)|"
    r"(?:systematic|efficient|equity|stock|return) factors?|factor (?:timing|replication|zoo)|"
    r"(?:stock|equity|bond|option) returns?|equities|stocks?|stock market|"
    r"volatility|VIX|order flow|order books?|market microstructure|market makers?|"
    r"portfolios?|asset allocation|yield curves?|term spreads?|term structure|"
    r"recessions?|business cycles?|monetary policy|inflation|financial crises|"
    r"market (?:regimes?|liquidity)|hedge funds?|(?:trading|transaction) costs?|"
    r"return predict\w*|investment strateg\w*|momentum|credit risk|"
    r"asset management|algorithmic trading|time[- ]series|alpha|virtue of complexity)\b", re.I,
)
CORRECTION = re.compile(r"^(?:corrigendum|erratum|correction|retraction|editorial board)\b", re.I)

# The reference shelf keeps only investment research. Journals and official working papers
# also publish corporate finance, household and macro papers that a broad title match lets in.
REFERENCE_CORE = re.compile(
    r"\b(?:asset pric\w*|(?:expected|stock|equity|bond|option|excess|portfolio|factor|fund) returns?|"
    r"return predict\w*|predict\w* (?:stock |equity |bond )?returns?|risk premi\w*|equity premium|"
    r"factors?|anomal(?:y|ies)|momentum|reversals?|value premium|carry trades?|trend following|"
    r"volatility|VIX|variance risk|tail risk|crash risk|cross[- ]section\w*|"
    r"portfolios?|asset allocation|portfolio choice|hedge funds?|mutual funds?|ETFs?|"
    r"(?:trading|transaction) costs?|market microstructure|order (?:flow|books?)|market makers?|"
    r"high[- ]frequency|market liquidity|illiquidity|price impact|"
    r"term structure|yield curves?|bond[- ]stock|stock[- ]bond|credit spreads?|"
    r"options?(?: markets?| pricing)?|derivatives|futures|backtest\w*|"
    r"(?:market|bull|bear) regimes?|regime[- ]switching|bubbles?)\b", re.I,
)
REFERENCE_MARKETS = re.compile(
    r"\b(?:stocks?|equit(?:y|ies)|bonds?|treasur(?:y|ies)|markets?|investors?|returns?|prices?|trading|"
    r"portfolios?|assets?|securities|firms' returns)\b", re.I,
)
REFERENCE_METHODS = re.compile(
    r"\b(?:machine learning|deep learning|neural networks?|artificial intelligence|AI|large language models?|"
    r"LLMs?|ChatGPT|textual analysis|text|news|sentiment|regimes?)\b", re.I,
)
REFERENCE_EXCLUDE = re.compile(
    r"\b(?:corporate (?:investment|governance|policy|policies|finance)|CEOs?|executives?|boards?|"
    r"households?|mortgages?|refinanc\w*|bank lending|lending|loans?|mergers?|acquisitions?|"
    r"bankruptc\w*|labou?r|employment|wages?|disclosure|tax(?:es|ation)?|"
    r"monetary policy transmission|transmission of monetary policy)\b", re.I,
)


def qualifies(source_id, row):
    """Whether a listed or stored item belongs on the library's shelves under the current rules."""
    source = SOURCES.get(source_id)
    if not source:
        return False
    if source.shelf != "reference":
        return True
    title = re.sub(r"[‐-―]", "-", row.get("title", ""))
    if REFERENCE_EXCLUDE.search(title):
        return False
    return bool(REFERENCE_CORE.search(title)) or bool(
        REFERENCE_METHODS.search(title) and REFERENCE_MARKETS.search(title)
    )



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


def _aqr(raw, source_id="aqr"):
    base = SOURCES[source_id].url
    category = "/working-paper/" if source_id == "aqr-working" else "/journal-article/"
    cards = BeautifulSoup(raw, "html.parser").select(".search-list__item")
    rows = []
    for card in cards:
        a = card.select_one("h2 a[href]")
        if not a:
            continue
        title = a.get_text(" ", strip=True)
        url = _link(a["href"], base)
        if urlsplit(url).hostname != "www.aqr.com" or f"/research{category}" not in url.lower():
            continue
        if NON_PAPERS.search(title) or (source_id == "aqr-working" and not INVESTMENT_RESEARCH.search(title)
                                        and not QUANT_METHODS.search(title)):
            continue
        date = card.select_one(".article__date")
        author = " · ".join(n.get_text(" ", strip=True) for n in card.select(".article__author a"))
        stamp = next(date.stripped_strings, "") if date else ""
        if title and author:
            rows.append(_entry(title, url, author, _us_date(stamp),
                               venue="AQR Working Paper" if source_id == "aqr-working" else ""))
    if not cards or not any(c.select_one("h2 a[href]") for c in cards):
        raise ValueError("AQR 논문 목록을 읽을 수 없음")
    return rows


def _us_date(text):
    for fmt in ("%B %d, %Y", "%b %d, %Y", "%B %Y", "%b %Y"):
        try:
            date = datetime.strptime(text.strip(), fmt)
            return date.strftime("%Y-%m-%d" if "%d" in fmt else "%Y-%m")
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


def _journal(raw, source_id):
    issn, doi_prefix = JOURNALS[source_id]
    items = json.loads(raw)["message"]["items"]
    if not items or not any(issn in work.get("ISSN", []) for work in items):
        raise ValueError("학술지 발행 서지를 확인할 수 없음")
    rows = []
    for work in items:
        if issn not in work.get("ISSN", []) or work.get("type") != "journal-article":
            continue
        title = BeautifulSoup(next(iter(work.get("title", [])), ""), "html.parser").get_text(" ", strip=True)
        doi = work.get("DOI", "")
        focused = (QUANT_METHODS.search(title) or JPM_FINANCE.search(title)) if source_id == "rfs" else (
            INVESTMENT_RESEARCH.search(title) or QUANT_METHODS.search(title)
        )
        if not doi.casefold().startswith(doi_prefix) or not focused or CORRECTION.search(title):
            continue
        authors = [" ".join(filter(None, (a.get("given"), a.get("family")))) for a in work.get("author", [])]
        date = work.get("published-online", {}).get("date-parts", [[]])[0]
        if any(authors) and date:
            issued = "-".join(str(n).zfill(2) for n in date)
            rows.append(_entry(title, "https://doi.org/" + doi, " · ".join(filter(None, authors)), issued))
    return rows


def _jfe(raw):
    items = ElementTree.fromstring(raw).findall("./channel/item")
    if not items:
        raise ValueError("JFE 발행 목록을 읽을 수 없음")
    rows = []
    for item in items:
        title = item.findtext("title", "").strip()
        url = _link(item.findtext("guid", "") or item.findtext("link", ""))
        p = urlsplit(url)
        if (p.hostname != "www.sciencedirect.com" or not re.fullmatch(r"/science/article/pii/S0304405X[0-9X]+", p.path)
                or not INVESTMENT_RESEARCH.search(title) or CORRECTION.search(title)):
            continue
        description = BeautifulSoup(item.findtext("description", ""), "html.parser")
        fields = dict((key, value.strip()) for x in description.select("p")
                      if (text := x.get_text(" ", strip=True)) and ":" in text
                      for key, value in [text.split(":", 1)])
        if not fields.get("Source", "").startswith("Journal of Financial Economics") or not fields.get("Author(s)"):
            continue
        rows.append(_entry(title, url, fields["Author(s)"].replace(", ", " · "), _us_date(fields.get("Publication date", ""))))
    return rows


def _nber(raw):
    items = ElementTree.fromstring(raw).findall("./channel/item")
    if not items:
        raise ValueError("NBER 주간 작업논문 목록을 읽을 수 없음")
    rows = []
    for item in items:
        title, _, authors = item.findtext("title", "").rpartition(" -- by ")
        url = _link(item.findtext("link", ""))
        p = urlsplit(url)
        if (authors and p.hostname == "www.nber.org" and re.fullmatch(r"/papers/w\d{4,6}", p.path)
                and INVESTMENT_RESEARCH.search(title)):
            rows.append(_entry(title, url, authors.replace(", ", " · "), venue="NBER Working Paper"))
    return rows


def _bis(raw):
    tree = ElementTree.fromstring(raw)
    items = tree.findall("./{http://purl.org/rss/1.0/}item")
    if not items:
        raise ValueError("BIS 연구 발행 목록을 읽을 수 없음")
    rss = "{http://purl.org/rss/1.0/}"
    rows = []
    for item in items:
        title = item.findtext(rss + "title", "").strip()
        url = _link(item.findtext(rss + "link", ""))
        p = urlsplit(url)
        stamp = item.findtext(DC + "date", "")[:10]
        authors = " · ".join(c.text.strip() for c in item.findall(DC + "creator") if c.text)
        if (p.hostname == "www.bis.org" and re.fullmatch(r"/(?:publications/working-paper-\d+[^/]*|publ/work\d+\.htm)", p.path)
                and authors and INVESTMENT_RESEARCH.search(title)):
            rows.append(_entry(title, url, authors, stamp, venue="BIS Working Paper"))
    return rows


def _feds(raw):
    items = ElementTree.fromstring(raw).findall("./channel/item")
    if not items:
        raise ValueError("연준 FEDS 목록을 읽을 수 없음")
    rows = []
    for item in items:
        title = item.findtext("title", "").removeprefix("FEDS Paper: ").strip()
        url = _link(item.findtext("link", ""))
        p = urlsplit(url)
        stamp = item.findtext("pubDate")
        if (p.hostname != "www.federalreserve.gov" or not re.fullmatch(r"/econres/feds/[^/]+\.htm", p.path)
                or not stamp or item.findtext("category") != "FEDS Paper" or title.endswith("(Revised)")
                or not (INVESTMENT_RESEARCH.search(title) or QUANT_METHODS.search(title))):
            continue
        byline = re.split(r"<br\s*/?>", item.findtext("description", ""), maxsplit=1, flags=re.I)[0]
        authors = BeautifulSoup(byline, "html.parser").get_text(" ", strip=True)
        if authors:
            rows.append(_entry(title, url, authors, parsedate_to_datetime(stamp).date().isoformat(),
                               venue="Federal Reserve Board FEDS Working Paper"))
    return rows


PARSERS = {
    "jpm": _jpm, "aqr": _aqr, "aqr-working": lambda raw: _aqr(raw, "aqr-working"),
    "oxford": _oxford, "two-sigma": _two_sigma, "two-sigma-data": _two_sigma,
    "man": _man, "jfe": _jfe, "nber": _nber, "bis": _bis, "feds": _feds,
}
RSS_MIME = {"application/rss+xml", "application/xml", "text/xml"}


def read_listing(source_id):
    return [row for row in _read_listing(source_id) if qualifies(source_id, row)]


def _read_listing(source_id):
    source = SOURCES[source_id]
    host = urlsplit(source.listing).hostname
    if source_id in JOURNALS:
        with _CROSSREF_LIST:
            raw, _ = fetch_public(source.listing, allowed_hosts={host}, mime_types={"application/json"})
        return _journal(raw, source_id)
    mime = {"text/html"}
    if source_id == "jpm":
        # The fixed .bib resource currently omits Content-Type; its parser validates the body.
        mime = {"", "text/plain", "application/x-bibtex", "application/octet-stream"}
    elif source_id in {"two-sigma", "two-sigma-data", "nber", "bis", "jfe", "feds"}:
        mime = RSS_MIME
    raw, _ = fetch_public(source.listing, allowed_hosts={host}, mime_types=mime)
    return PARSERS[source_id](raw)


def _nber_paper(entry):
    url = entry["url"]
    host = urlsplit(url).hostname
    raw, _ = fetch_public(url, allowed_hosts={host}, mime_types={"text/html"})
    soup = BeautifulSoup(raw, "html.parser")
    metadata = {tag.get("name"): tag.get("content", "") for tag in soup.select('meta[name^="citation_"]')}
    number = urlsplit(url).path.rsplit("/", 1)[-1]
    if metadata.get("citation_doi", "").casefold() != "10.3386/" + number:
        raise ValueError("NBER 작업논문 번호를 확인할 수 없음")
    stamp = metadata.get("citation_publication_date", "").replace("/", "-")
    paper_url = _link(metadata.get("citation_pdf_url"), url)
    pdf_parts = urlsplit(paper_url)
    pdf = paper_url if pdf_parts.hostname == host and pdf_parts.path.endswith("/" + number + ".pdf") else ""
    return {**entry, "issued": stamp, "pdf": pdf, "original": "https://doi.org/10.3386/" + number}


def paper_from_article(source_id, entry):
    """Only dedicated paper links on mixed-format sites qualify for the reading shelf."""
    if source_id == "nber":
        return _nber_paper(entry)
    if source_id not in {"two-sigma", "two-sigma-data", "man"}:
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
