"""Reference shelf: top finance journals and official working-paper series, without push alerts."""

import json
import re
from datetime import UTC, date, datetime, timedelta
from threading import Lock
from urllib.error import HTTPError
from urllib.parse import quote, urlencode, urlsplit, urlunsplit
from xml.etree import ElementTree

from bs4 import BeautifulSoup

from module.research_library_topics import CORRECTION, dashes
from module.research_library_web import HTML, JSON, RSS_MIME, Deferred, Source, entry, iso_date, link

DC = "{http://purl.org/dc/elements/1.1/}"
RSS1 = "{http://purl.org/rss/1.0/}"
CB = "{http://www.cbwiki.net/wiki/index.php/Specification_1.1}"

# The reference shelf keeps only investment research: asset pricing, return predictability, factors,
# portfolio choice, volatility and options, term structure, trading and microstructure, ML in finance
# and regimes. Journals and official working papers also publish corporate, household, banking and
# macro papers that a broad title match lets in.
REFERENCE_CORE = re.compile(
    r"\b(?:asset pric\w*|pricing kernels?|stochastic discount factors?|"
    r"(?:expected|stock|equity|bond|option|excess|portfolio|factor|fund|currency|market) returns?|"
    r"return predict\w*|predict\w* (?:stock |equity |bond |currency )?returns?|predictability|"
    r"risk premi\w*|equity premium|sharpe ratios?|alphas?|betas?|"
    r"factors?|anomal(?:y|ies)|momentum|reversals?|value premium|carry trades?|carry|trend following|"
    r"volatility|VIX|variance risk|tail risk|crash risk|skewness|covariance matri(?:x|ces)|"
    r"cross[- ]section\w*|arbitrage|mispricing|convenience yields?|"
    r"portfolios?|asset allocation|portfolio choice|hedge funds?|mutual funds?|ETFs?|"
    r"(?:trading|transaction) costs?|market microstructure|order (?:flow|books?)|market makers?|"
    r"high[- ]frequency|market liquidity|illiquidity|price impact|short selling|"
    r"term structure|yield curves?|bond[- ]stock|stock[- ]bond|credit spreads?|"
    r"options?(?: markets?| pricing)?|derivatives|futures|backtest\w*|"
    r"(?:market|bull|bear) regimes?|regime[- ](?:switching|shifts?)|bubbles?)\b", re.I,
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
    r"\b(?:corporate (?:investment|governance|policy|policies|finance)|CEOs?|CFOs?|executives?|boards?|"
    r"managerial|family firms?|households?|retirees?|retirement|mortgages?|housing|refinanc\w*|"
    r"bank lending|lending|loans?|banks?|banking|deposits?|mergers?|acquisitions?|M&As?|"
    r"bankruptc\w*|labou?r|employ\w*|wages?|disclosure|tax(?:es|ation)?|municipal|fiscal sustainability|"
    r"monetary policy transmission|transmission of monetary policy)\b", re.I,
)
# Journal front matter and notices: issue information, announcements, obituaries, editor reports.
FRONT_MATTER = re.compile(
    r"^(?:issue information|announcements?|american finance association|editorial|editor'?s (?:note|letter)|"
    r"front matter|back matter|masthead|reports? of the|minutes of|in memoriam|obituary|books? received|"
    r"book reviews?|call for papers|presidential address|to the editor|(?:a )?(?:reply|response|comment) (?:to|on)\b|acknowledg\w*|(?:list of )?referees|.*\b(?:prize|awards?)\b)"
    r"|^\p{Lu}[\w'-]+(?: \p{Lu}\.)+ \p{Lu}[\w'-]+$".replace(r"\p{Lu}", "[A-Z]"), re.I,
)


def investment_title(row):
    """The reference shelf's title rule, applied to listed and already stored items alike."""
    title = dashes(row.get("title", ""))
    if FRONT_MATTER.search(title) or CORRECTION.search(title) or REFERENCE_EXCLUDE.search(title):
        return False
    return bool(REFERENCE_CORE.search(title)) or bool(
        REFERENCE_METHODS.search(title) and REFERENCE_MARKETS.search(title)
    )


# OpenAlex primary topics that are investment research (subfield Finance):
# T10047 Financial Markets and Investment Strategies, T10282 Financial Risk and Volatility Modeling,
# T11413 Risk and Portfolio Optimization, T10067 Stochastic processes and financial applications,
# T11326 Stock Market Forecasting Methods, T11059 Market Dynamics and Volatility.
# T11918 (Forecasting Techniques and Applications) is generic forecasting, so it falls to the title rule.
FINANCE_TOPICS = frozenset({"T10047", "T10282", "T11413", "T10067", "T11326", "T11059"})
PENDING = "pending"  # a listed journal article whose topic is read at detail time
CLASSIFY_WAIT_DAYS = 7


def journal_article(row):
    """Journals: an OpenAlex finance topic keeps a paper unless its title is excluded; else the title rule."""
    title = dashes(row.get("title", ""))
    if FRONT_MATTER.search(title) or CORRECTION.search(title) or REFERENCE_EXCLUDE.search(title):
        return False
    topic = row.get("topic")
    if topic == PENDING or topic in FINANCE_TOPICS:
        return True
    return investment_title(row)


# Crossref: (ISSN, DOI prefix, extra listing fields, row predicate on the Crossref record).
FINANCE_DEPARTMENT = re.compile(r"accepted by [^<]{0,150}?\bfinanc", re.I)
JOURNALS = {
    "rfs": ("0893-9454", "10.1093/rfs/", ()),
    "jf": ("0022-1082", "10.1111/jofi.", ()),
    "jfe": ("0304-405X", "10.1016/j.jfineco.", ()),
    "jfec": ("1479-8409", "10.1093/jjfinec/", ()),
    "jfqa": ("0022-1090", "10.1017/s0022109", ()),
    "raps": ("2045-9920", "10.1093/rapstu/", ()),
    "ms": ("0025-1909", "10.1287/mnsc.", ("abstract",)),
    "faj": ("0015-198X", "10.1080/0015198x.", ()),
}

# These lists share Crossref's public pool; requests to one host are already serialized.
_CROSSREF_LIST = Lock()


def journal_listing(key):
    issn, _, extra = JOURNALS[key]
    # Elsevier and OUP records carry no online date and an issue-level "published" date; "created"
    # is the date the article's DOI was registered and orders every publisher's new articles.
    return f"https://api.crossref.org/journals/{issn}/works?" + urlencode({
        "filter": "type:journal-article", "sort": "created", "order": "desc", "rows": 100,
        "select": ",".join(("DOI", "title", "author", "published-online", "created", "ISSN", "type", *extra)),
    })


def _parts(value):
    parts = (value or {}).get("date-parts", [[]])[0] or []
    return "-".join(str(n).zfill(2) for n in parts if n) if len(parts) >= 2 else ""


def _journal(raw, source_id):
    issn, doi_prefix, _ = JOURNALS[source_id]
    items = json.loads(raw)["message"]["items"]
    if not items or not any(issn in work.get("ISSN", []) for work in items):
        raise ValueError("학술지 발행 서지를 확인할 수 없음")
    rows = []
    for work in items:
        if issn not in work.get("ISSN", []) or work.get("type") != "journal-article":
            continue
        if source_id == "ms" and not FINANCE_DEPARTMENT.search(work.get("abstract") or ""):
            continue
        title = BeautifulSoup(next(iter(work.get("title", [])), ""), "html.parser").get_text(" ", strip=True)
        doi = work.get("DOI", "")
        if not doi.casefold().startswith(doi_prefix.casefold()) or not title:
            continue
        authors = [" ".join(filter(None, (a.get("given"), a.get("family")))) for a in work.get("author", [])]
        issued = _parts(work.get("published-online")) or _parts(work.get("created"))
        row = entry(title, "https://doi.org/" + doi, " · ".join(filter(None, authors)), issued,
                    doi=doi, topic=PENDING)
        if any(authors) and issued and journal_article(row):
            rows.append(row)
    return rows


OPENALEX = "https://api.openalex.org/works/doi:"


def classify(row, fetch, today=None):
    """Store the work's OpenAlex primary topic on the row. A just-published work waits to be indexed."""
    today = today or datetime.now(UTC).date()
    try:
        work = fetch.json(OPENALEX + quote(row["doi"], safe="/:;()") + "?select=id,primary_topic")
    except HTTPError as exc:
        if exc.code != 404:
            raise
        work = {}
    topic = ((work.get("primary_topic") or {}).get("id") or "").rsplit("/", 1)[-1]
    if not topic:
        issued = row.get("issued", "")
        try:
            recent = date.fromisoformat(issued[:10]) > today - timedelta(days=CLASSIFY_WAIT_DAYS)
        except ValueError:
            recent = False
        if recent:
            raise Deferred(row["url"])  # tried again next run, without marking the source failed
    return {**row, "topic": topic}


def _journal_source(name, url, key, scope):
    listing = journal_listing(key)

    def read(fetch):
        with _CROSSREF_LIST:
            raw = fetch.get(listing, JSON)
        return _journal(raw, key)

    return Source(name, url, listing, scope, read=read, detail=classify, shelf="reference",
                  hosts=("api.openalex.org",), keep=journal_article)


# NBER: the "Portfolio Selection and Asset Pricing" topic (526), plus the Asset Pricing program.
NBER_API = "https://www.nber.org/api/v1/generic_listing/{}/contentType/working_paper/search?" + urlencode(
    {"page": 1, "perPage": 50, "sortBy": "public_date"})
NBER_TOPIC = NBER_API.format("itm_topics_term_id/526")
NBER_PROGRAM = NBER_API.format("nid/11546")
NBER_PROGRAM_TITLES = re.compile(
    r"asset pric|returns?\b|sharpe|premi(?:um|a)|factor|portfolio|volatil|arbitrage|predictab|anomal|"
    r"momentum|option|yield curve|term structure", re.I,
)


def _nber_listing(data, *, program=False):
    results = data.get("results") if isinstance(data, dict) else None
    if not results:
        raise ValueError("NBER 작업논문 목록을 읽을 수 없음")
    rows = []
    for item in results:
        title = " ".join(str(item.get("title") or "").split())
        url = link(item.get("url"), "https://www.nber.org/")
        p = urlsplit(url)
        authors = " · ".join(BeautifulSoup(a, "html.parser").get_text(" ", strip=True) for a in item.get("authors") or [])
        if (item.get("type") != "working_paper" or p.hostname != "www.nber.org"
                or not re.fullmatch(r"/papers/w\d{4,6}", p.path) or not title or not authors
                or (program and not NBER_PROGRAM_TITLES.search(title))):
            continue
        rows.append(entry(title, url, authors, iso_date(item.get("displaydate", "")), venue="NBER Working Paper"))
    return rows


def _nber_read(fetch):
    rows = {row["url"]: row for row in _nber_listing(fetch.json(NBER_TOPIC))}
    for row in _nber_listing(fetch.json(NBER_PROGRAM), program=True):
        rows.setdefault(row["url"], row)
    return list(rows.values())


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
    return {**row, "issued": stamp or row.get("issued", ""), "pdf": pdf, "original": "https://doi.org/10.3386/" + number}


# Central-bank series are filtered by the paper's own JEL codes, then by the title rule.
CORE_JEL = re.compile(r"^(?:G1\d?|E4[34]|C58)$")


def jel_paper(row):
    """Working papers with JEL codes need a core finance code; stored rows without codes use the title rule."""
    codes = row.get("jel")
    if codes and not any(CORE_JEL.match(code) for code in codes.split()):
        return False
    return investment_title(row)


def _bis(raw):
    tree = ElementTree.fromstring(raw)
    items = tree.findall(f"./{RSS1}item")
    if not items:
        raise ValueError("BIS 작업논문 목록을 읽을 수 없음")
    rows = []
    for item in items:
        title = " ".join(item.findtext(RSS1 + "title", "").split())
        url = link(item.findtext(RSS1 + "link", ""))
        p = urlsplit(url)
        stamp = item.findtext(DC + "date", "")[:10]
        authors = " · ".join(c.text.strip() for c in item.findall(DC + "creator") if c.text)
        codes = " ".join(c.text.strip() for c in item.iter(CB + "JELCode") if c.text)
        pdf = next((u for c in item.iter(CB + "link") if (u := link(c.text)).endswith(".pdf")
                    and urlsplit(u).hostname == "www.bis.org"), "")
        if p.hostname != "www.bis.org" or not re.fullmatch(r"/publications/working-paper-\d+[^/]*", p.path) or not authors:
            continue
        row = entry(title, url, authors, stamp, venue="BIS Working Paper", jel=codes, pdf=pdf)
        if jel_paper(row):
            rows.append(row)
    return rows


FIP_JEL = ("G11", "G12", "G13", "G14", "G17", "E43", "E44", "C58")
FIP_SEARCH = "https://www.fedinprint.org/search?sort=sort_date_text+desc&facets%5B%5D=jel_literal_array%3A{}" \
             "&facets%5B%5D=contenttype_literal_array%3AWorking+Paper"


def _fip(soup, code):
    anchors = soup.select('a.title[href^="/item/"]')
    if not anchors and not soup.select(".search-result-detail, .search-results"):
        raise ValueError("Fed in Print 검색 결과를 읽을 수 없음")
    rows = []
    for a in anchors:
        box = a.find_parent("p") or a.parent
        byline = box.select_one("span.byline")
        text = " ".join(byline.get_text(" ", strip=True).split()) if byline else ""
        stamp = re.search(r"\((\d{4}-\d{2}(?:-\d{2})?)\)\s*$", text)
        names = [" ".join(reversed([part.strip() for part in name.split(",", 1)]))
                 for name in re.sub(r"\(\d{4}-[\d-]+\)\s*$", "", text).split(";") if name.strip()]
        if a.get_text(strip=True) and names and stamp:
            rows.append(entry(a.get_text(" ", strip=True), link(a["href"], "https://www.fedinprint.org/"),
                              " · ".join(names), stamp[1], venue="Federal Reserve Working Paper", jel=code))
    return rows


def _fip_read(fetch):
    rows = {}
    for code in FIP_JEL:  # Respect the listing site's Crawl-delay without fetching item pages here.
        for row in _fip(fetch.soup(FIP_SEARCH.format(code)), code):
            if row["url"] in rows:
                rows[row["url"]]["jel"] += " " + code
            else:
                rows[row["url"]] = row
    return list(rows.values())


ECB_INDEX = "https://www.ecb.europa.eu/pub/research/working-papers/html/index.en.html"
ECB_YEAR = "https://www.ecb.europa.eu/pub/research/working-papers/html/papers-{}.include.en.html"
ECB_DISCUSSION = "https://www.ecb.europa.eu/press/research-publications/discussion-papers/html/index.en.html"
ECB_DISCUSSION_YEAR = ECB_DISCUSSION.replace("index.en.html", "papers-{}.include.en.html")
ECB_MIN_ROWS = 15


def _ecb(soup, *, discussion=False):
    terms = soup.select("dt[isodate]")
    if not terms:
        raise ValueError("ECB 연구 논문 목록을 읽을 수 없음")
    series = "Discussion Paper" if discussion else "Working Paper"
    pdf_pattern = (r"/pub/pdf/scpdps/ecb\.dp\d+[^/]*\.en\.pdf" if discussion
                   else r"/pub/pdf/scpwps/ecb\.wp\d+[^/]*\.en\.pdf")
    rows = []
    for dt in terms:
        dd = dt.find_next_sibling("dd")
        anchor = dd.select_one("div.title a[href]") if dd else None
        if not anchor:
            continue
        p = urlsplit(link(anchor["href"], "https://www.ecb.europa.eu/"))
        if p.hostname != "www.ecb.europa.eu" or not re.fullmatch(pdf_pattern, p.path):
            continue
        pdf = urlunsplit(("https", p.netloc, p.path, "", ""))
        authors = " · ".join(a.get_text(" ", strip=True) for a in dd.select("div.authors li"))
        codes = ""
        for label in dd.select("dl > dt"):
            if label.get_text(strip=True).casefold() == "jel code" and (value := label.find_next_sibling("dd")):
                codes = " ".join(s.get_text(strip=True) for s in value.select("strong"))
        row = entry(anchor.get_text(" ", strip=True), pdf, authors, iso_date(dt.get("isodate", "")),
                    pdf=pdf, venue="ECB " + series, jel=codes)
        if authors and jel_paper(row):
            rows.append(row)
    return rows, len(terms)


def _ecb_read(fetch, today=None, *, discussion=False):
    year = (today or datetime.now(UTC).date()).year
    listing = ECB_DISCUSSION_YEAR if discussion else ECB_YEAR
    minimum = 1 if discussion else ECB_MIN_ROWS
    rows, listed = [], 0
    for y in (year, year - 1):
        try:
            found, count = _ecb(fetch.soup(listing.format(y)), discussion=discussion)
        except HTTPError as exc:  # early January: the new year's file may not exist yet
            if exc.code != 404 or y != year:
                raise
            found, count = [], 0
        rows += found
        listed += count
        if listed >= minimum:
            break
    return rows


SOURCES = {
    "rfs": _journal_source("The Review of Financial Studies", "https://academic.oup.com/rfs", "rfs",
                           "새로 등록된 논문 중 자산가격·수익률 예측·팩터·포트폴리오·금융 머신러닝 연구"),
    "jf": _journal_source("The Journal of Finance", "https://afajof.org/journal-of-finance/", "jf",
                          "온라인 선게재 논문 중 자산가격·수익률 예측·포트폴리오 연구"),
    "jfe": _journal_source("Journal of Financial Economics", "https://www.jfinec.com/papers", "jfe",
                           "새로 등록된 논문 중 팩터·수익률·거래·자본시장 연구. 원문은 DOI 링크로 제공"),
    "jfec": _journal_source("Journal of Financial Econometrics", "https://academic.oup.com/jfec", "jfec",
                            "새로 등록된 논문 중 변동성·국면 전환·금융 계량과 머신러닝 연구"),
    "jfqa": _journal_source("Journal of Financial and Quantitative Analysis",
                            "https://www.cambridge.org/core/journals/journal-of-financial-and-quantitative-analysis",
                            "jfqa", "새로 등록된 논문 중 자산가격·수익률 예측·포트폴리오·시장 미시구조 연구"),
    "raps": _journal_source("The Review of Asset Pricing Studies", "https://academic.oup.com/raps", "raps",
                            "자산가격 전문 학술지의 새 논문 중 투자 연구"),
    "ms": _journal_source("Management Science · Finance", "https://pubsonline.informs.org/journal/mnsc", "ms",
                          "재무 분과 편집위원이 게재 승인한 논문 중 자산가격·포트폴리오·금융 머신러닝 연구"),
    "faj": _journal_source("Financial Analysts Journal", "https://rpc.cfainstitute.org/research/financial-analysts-journal",
                           "faj", "실무 투자 학술지의 새 논문 중 팩터·포트폴리오·수익률 연구. 원문은 DOI 링크로 제공"),
    "nber": Source(
        "NBER Working Papers", "https://www.nber.org/taxonomy/term/526", NBER_TOPIC,
        "포트폴리오 선택·자산가격 주제와 자산가격 프로그램의 워킹페이퍼 중 투자 연구",
        read=_nber_read, detail=nber_paper, shelf="reference", keep=investment_title,
    ),
    "bis": Source(
        "BIS Working Papers", "https://www.bis.org/publications/bis-working-paper", "https://www.bis.org/doclist/wppubls.rss",
        "BIS 워킹페이퍼 중 JEL 금융시장·자산가격 분류(G1·E43·E44)의 투자 연구",
        read=lambda fetch: _bis(fetch.get("https://www.bis.org/doclist/wppubls.rss", RSS_MIME)),
        shelf="reference", keep=jel_paper,
    ),
    "feds": Source(
        "Federal Reserve System · Working Papers (Fed in Print)", "https://www.fedinprint.org/",
        FIP_SEARCH.format("G12"),
        "연준 워킹페이퍼의 자산가격·포트폴리오·시장 미시구조·금리·금융계량 연구(G11–G14·G17·E43·E44·C58)",
        read=_fip_read, shelf="reference", keep=investment_title, revision=2,
    ),
    "ecb": Source(
        "European Central Bank · Working Papers", ECB_INDEX, ECB_INDEX,
        "ECB 워킹페이퍼 중 JEL 금융시장·자산가격 분류(G1·E43·E44·C58)의 투자 연구와 공개 PDF",
        read=_ecb_read, shelf="reference", keep=jel_paper,
    ),
    "ecb-discussion": Source(
        "European Central Bank · Discussion Papers", ECB_DISCUSSION, ECB_DISCUSSION,
        "Discussion Papers의 금융시장·자산가격·금융계량 관련 기명 연구와 공개 PDF",
        read=lambda fetch: _ecb_read(fetch, discussion=True), shelf="reference", keep=jel_paper,
    ),
}
