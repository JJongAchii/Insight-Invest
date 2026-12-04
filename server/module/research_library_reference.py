"""Reference shelf: top finance journals and official working-paper series, without push alerts."""

import json
import re
from email.utils import parsedate_to_datetime
from threading import Lock
from urllib.parse import urlencode, urlsplit
from xml.etree import ElementTree

from bs4 import BeautifulSoup

from module.research_library_topics import CORRECTION, INVESTMENT_RESEARCH, JPM_FINANCE, QUANT_METHODS, dashes
from module.research_library_web import JSON, RSS_MIME, Source, entry, iso_date, link

DC = "{http://purl.org/dc/elements/1.1/}"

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


def investment_title(row):
    """The reference shelf's rule, applied to listed and already stored items alike."""
    title = dashes(row.get("title", ""))
    if REFERENCE_EXCLUDE.search(title):
        return False
    return bool(REFERENCE_CORE.search(title)) or bool(
        REFERENCE_METHODS.search(title) and REFERENCE_MARKETS.search(title)
    )


JOURNALS = {
    "rfs": ("0893-9454", "10.1093/rfs/"),
    "jf": ("0022-1082", "10.1111/jofi."),
    "jfec": ("1479-8409", "10.1093/jjfinec/"),
}

# These lists share Crossref's public pool; requests to one host are already serialized.
_CROSSREF_LIST = Lock()


def journal_listing(issn):
    return f"https://api.crossref.org/journals/{issn}/works?" + urlencode({
        "sort": "published-online", "order": "desc", "rows": 100,
        "select": "DOI,title,author,published-online,ISSN,type",
    })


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
            rows.append(entry(title, "https://doi.org/" + doi, " · ".join(filter(None, authors)), issued))
    return rows


def _jfe(raw):
    items = ElementTree.fromstring(raw).findall("./channel/item")
    if not items:
        raise ValueError("JFE 발행 목록을 읽을 수 없음")
    rows = []
    for item in items:
        title = item.findtext("title", "").strip()
        url = link(item.findtext("guid", "") or item.findtext("link", ""))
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
        rows.append(entry(title, url, fields["Author(s)"].replace(", ", " · "), iso_date(fields.get("Publication date", ""))))
    return rows


def _nber(raw):
    items = ElementTree.fromstring(raw).findall("./channel/item")
    if not items:
        raise ValueError("NBER 주간 작업논문 목록을 읽을 수 없음")
    rows = []
    for item in items:
        title, _, authors = item.findtext("title", "").rpartition(" -- by ")
        url = link(item.findtext("link", ""))
        p = urlsplit(url)
        if (authors and p.hostname == "www.nber.org" and re.fullmatch(r"/papers/w\d{4,6}", p.path)
                and INVESTMENT_RESEARCH.search(title)):
            rows.append(entry(title, url, authors.replace(", ", " · "), venue="NBER Working Paper"))
    return rows


def nber_paper(row, fetch):
    url = row["url"]
    soup = fetch.soup(url)
    metadata = {tag.get("name"): tag.get("content", "") for tag in soup.select('meta[name^="citation_"]')}
    number = urlsplit(url).path.rsplit("/", 1)[-1]
    if metadata.get("citation_doi", "").casefold() != "10.3386/" + number:
        raise ValueError("NBER 작업논문 번호를 확인할 수 없음")
    stamp = metadata.get("citation_publication_date", "").replace("/", "-")
    paper_url = link(metadata.get("citation_pdf_url"), url)
    pdf_parts = urlsplit(paper_url)
    pdf = paper_url if pdf_parts.hostname == "www.nber.org" and pdf_parts.path.endswith("/" + number + ".pdf") else ""
    return {**row, "issued": stamp, "pdf": pdf, "original": "https://doi.org/10.3386/" + number}


def _bis(raw):
    tree = ElementTree.fromstring(raw)
    rss = "{http://purl.org/rss/1.0/}"
    items = tree.findall(f"./{rss}item")
    if not items:
        raise ValueError("BIS 연구 발행 목록을 읽을 수 없음")
    rows = []
    for item in items:
        title = item.findtext(rss + "title", "").strip()
        url = link(item.findtext(rss + "link", ""))
        p = urlsplit(url)
        stamp = item.findtext(DC + "date", "")[:10]
        authors = " · ".join(c.text.strip() for c in item.findall(DC + "creator") if c.text)
        if (p.hostname == "www.bis.org" and re.fullmatch(r"/(?:publications/working-paper-\d+[^/]*|publ/work\d+\.htm)", p.path)
                and authors and INVESTMENT_RESEARCH.search(title)):
            rows.append(entry(title, url, authors, stamp, venue="BIS Working Paper"))
    return rows


def _feds(raw):
    items = ElementTree.fromstring(raw).findall("./channel/item")
    if not items:
        raise ValueError("연준 FEDS 목록을 읽을 수 없음")
    rows = []
    for item in items:
        title = item.findtext("title", "").removeprefix("FEDS Paper: ").strip()
        url = link(item.findtext("link", ""))
        p = urlsplit(url)
        stamp = item.findtext("pubDate")
        if (p.hostname != "www.federalreserve.gov" or not re.fullmatch(r"/econres/feds/[^/]+\.htm", p.path)
                or not stamp or item.findtext("category") != "FEDS Paper" or title.endswith("(Revised)")
                or not (INVESTMENT_RESEARCH.search(title) or QUANT_METHODS.search(title))):
            continue
        byline = re.split(r"<br\s*/?>", item.findtext("description", ""), maxsplit=1, flags=re.I)[0]
        authors = BeautifulSoup(byline, "html.parser").get_text(" ", strip=True)
        if authors:
            rows.append(entry(title, url, authors, parsedate_to_datetime(stamp).date().isoformat(),
                              venue="Federal Reserve Board FEDS Working Paper"))
    return rows


def _journal_source(name, url, key, scope):
    listing = journal_listing(JOURNALS[key][0])

    def read(fetch):
        with _CROSSREF_LIST:
            raw = fetch.get(listing, JSON)
        return _journal(raw, key)

    return Source(name, url, listing, scope, read=read, shelf="reference", keep=investment_title)


JFE_RSS = "https://rss.sciencedirect.com/publication/science/0304405X"
NBER_RSS = "https://back.nber.org/rss/new.xml"
BIS_RSS = "https://www.bis.org/doclist/bis_fsi_publs.rss"
FEDS_RSS = "https://www.federalreserve.gov/feeds/feds.xml"

SOURCES = {
    "rfs": _journal_source("The Review of Financial Studies", "https://academic.oup.com/rfs", "rfs",
                           "출판사가 Crossref에 등록한 금융 AI·자산가격·계량투자 논문"),
    "jf": _journal_source("The Journal of Finance", "https://afajof.org/journal-of-finance/", "jf",
                          "온라인 선게재 논문 중 자산가격·수익률 예측·포트폴리오 연구"),
    "jfe": Source(
        "Journal of Financial Economics", "https://www.jfinec.com/papers", JFE_RSS,
        "Elsevier 공식 RSS 중 팩터·거래·자본시장 논문. 발행처 공개 범위에 따라 원문 링크로 제공",
        read=lambda fetch: _jfe(fetch.get(JFE_RSS, RSS_MIME)), shelf="reference", keep=investment_title,
    ),
    "jfec": _journal_source("Journal of Financial Econometrics", "https://academic.oup.com/jfec", "jfec",
                            "온라인 선게재 논문 중 국면 전환·변동성·금융 계량과 머신러닝 연구"),
    "nber": Source(
        "NBER Working Papers", "https://www.nber.org/papers", NBER_RSS,
        "공식 주간 목록 중 자산가격·금융시장·경기 국면 연구. 워킹페이퍼",
        read=lambda fetch: _nber(fetch.get(NBER_RSS, RSS_MIME)), detail=nber_paper,
        shelf="reference", hosts=("www.nber.org",), keep=investment_title,
    ),
    "bis": Source(
        "BIS Working Papers", "https://www.bis.org/rss", BIS_RSS,
        "공식 연구 RSS 중 금리·금융 여건·경기·금융기관 위험을 다룬 BIS 워킹페이퍼",
        read=lambda fetch: _bis(fetch.get(BIS_RSS, RSS_MIME)), shelf="reference", keep=investment_title,
    ),
    "feds": Source(
        "Federal Reserve · FEDS", "https://www.federalreserve.gov/econres/feds/", FEDS_RSS,
        "연준 공식 워킹페이퍼 중 경기·금융시장·AI 연구와 공개 PDF",
        read=lambda fetch: _feds(fetch.get(FEDS_RSS, RSS_MIME)), shelf="reference", keep=investment_title,
    ),
}
