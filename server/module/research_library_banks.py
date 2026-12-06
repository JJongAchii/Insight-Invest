"""Research that global banks and their asset managers publish openly under named authors."""

import base64
import html
import json
import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from module.research_library_topics import INVESTMENT_RESEARCH, NON_PAPERS, QUANT_METHODS, dashes
from module.research_library_web import XML, Source, entry, iso_date, link, page_meta, sitemap_entries


def _slug_title(url):
    slug = urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1].removesuffix(".html")
    return slug.replace("-", " ").strip().capitalize()


def _sitemap_rows(fetch, listing, pattern, label, exclude=None):
    """Item pages of one series in a sitemap. Dates come from the item page (lastmod is not publication)."""
    entries = sitemap_entries(fetch.xml(listing, XML))
    if not entries:
        raise ValueError(f"{label} 사이트맵을 읽을 수 없음")
    rows, seen = [], set()
    for loc, _ in entries:
        url = link(loc)
        if url and url not in seen and pattern.search(url) and not (exclude and exclude.search(url)):
            seen.add(url)
            rows.append(entry(_slug_title(url), url))
    return rows


def _articles(soup):
    found = []
    for tag in soup.select('script[type="application/ld+json"]'):
        try:
            data = json.loads(tag.string or tag.get_text() or "null")
        except ValueError:
            continue
        for node in data if isinstance(data, list) else [data]:
            if isinstance(node, dict) and str(node.get("@type", "")).lower() in {"article", "newsarticle", "report"}:
                found.append(node)
    return found


# Morgan Stanley Investment Management · Counterpoint Global (published on eatonvance.com)
EV_SITEMAP = "https://www.eatonvance.com/sitemap.xml"
EV_SERIES = "https://www.eatonvance.com/insights/series/consilient-observer.html"
EV_ITEM = re.compile(r"^https://www\.eatonvance\.com/insights/consilient-observer/[a-z0-9-]+\.html$")


def consilient_paper(row, fetch):
    soup = fetch.soup(row["url"])
    title, authors, stamp = (soup.select_one(f"#{key}-data") for key in ("pageTitle", "author", "publish_date"))
    if not title or not stamp:
        raise ValueError("Consilient Observer 문서 정보를 확인할 수 없음")
    names = [" ".join(n.split()) for n in authors.get_text().split(",")] if authors else []
    pdfs = [a["href"] for a in soup.select(".cmp-actionmenu_item.download a[href]")]
    pdfs += [a["href"] for a in soup.select("a[href]")]
    pdf = next((url for href in pdfs if (url := link(href, row["url"]))
                and "/thought-leadership/consilient-observer/" in url and url.lower().endswith(".pdf")), "")
    return {**row, "title": " ".join(title.get_text().split()), "authors": " · ".join(filter(None, names)),
            "issued": iso_date(stamp.get_text().strip()), "pdf": pdf,
            "venue": "Morgan Stanley Counterpoint Global · Consilient Observer"}


# UBS · Global Investment Returns Yearbook (Dimson, Marsh and Staunton), one page per yearly edition
UBS_SITEMAP = "https://www.ubs.com/global/en.sitemap.xml"
UBS_ITEM = re.compile(
    r"^https://www\.ubs\.com/global/en/(?:wealthmanagement/insights|investment-bank/insights-and-data)/"
    r"(?:(\d{4})|articles)/global-investment-returns-yearbook(?:-(\d{4}))?\.html$"
)
UBS_AUTHORS = "Elroy Dimson · Paul Marsh · Mike Staunton"


def _ubs(fetch):
    rows = _sitemap_rows(fetch, UBS_SITEMAP, UBS_ITEM, "UBS")
    editions = {}
    for row in rows:
        match = UBS_ITEM.search(row["url"])
        year = match[1] or match[2]
        # Wealth Management keeps the same address every year; prefer it over the bank's article.
        if year and (year not in editions or "/wealthmanagement/" in row["url"]):
            editions[year] = entry(f"Global Investment Returns Yearbook {year}", row["url"], UBS_AUTHORS)
    return [editions[year] for year in sorted(editions, reverse=True)]


def ubs_yearbook(row, fetch):
    soup = fetch.soup(row["url"])
    meta = page_meta(soup, row["url"])
    if not meta["title"] or "Dimson" not in soup.get_text(" "):
        return None
    pdf = ""
    for a in soup.select('a[href$=".pdf"]'):
        url = link(a["href"], row["url"])
        # AEM download links carry the asset path in base64; read the asset itself.
        for part in urlsplit(url).path.split("/"):
            try:
                asset = base64.b64decode(part + "=" * (-len(part) % 4), validate=True).decode()
            except ValueError:
                continue
            asset = asset.lstrip("=")  # AEM prefixes the path with "="
            if asset.startswith("/content/dam/") and asset.endswith(".pdf"):
                url = "https://www.ubs.com" + asset
        if urlsplit(url).hostname == "www.ubs.com":
            pdf = url
            break
    return {**row, "title": meta["title"], "issued": meta["issued"], "pdf": pdf,
            "venue": "UBS Global Investment Returns Yearbook"}


# J.P. Morgan Asset Management · Portfolio Insights research series
JPMAM_SITEMAP = "https://am.jpmorgan.com/us/en/asset-management/institutional/sitemap.xml"
JPMAM_BASE = "https://am.jpmorgan.com/us/en/asset-management/institutional/insights/portfolio-insights/"
JPMAM_ITEM = re.compile(
    "^" + re.escape(JPMAM_BASE)
    + r"(?:ltcma|strategic-investment-advisory-group|portfolio-strategy/allocation-spotlight)/[a-z0-9-]+/$"
)
JPMAM_EXCLUDE = re.compile(r"/(?:interactive-assumptions-matrices|form-thankyou|thankyou|[a-z0-9-]+-paid-media)/$")


def jpmam_paper(row, fetch):
    soup = fetch.soup(row["url"])
    article = next(iter(_articles(soup)), None)
    meta = page_meta(soup, row["url"])
    if not meta["title"]:
        raise ValueError("J.P. Morgan 자산운용 문서 정보를 확인할 수 없음")
    if not article or not meta["issued"]:
        return None  # pages without a dated article record are hubs or forms, not reports
    page = html.unescape(str(soup))
    reports = re.findall(r'"reportDestination"\s*:\s*"(https://cdn\.jpmorganfunds\.com/[^"]+?\.pdf)"', page)
    pdf = next((url for url in reports
                if "/protected/" not in url), "")
    section = str(article.get("articleSection") or "Portfolio Insights")
    return {**row, "title": meta["title"], "authors": meta["authors"], "issued": meta["issued"], "pdf": pdf,
            "venue": f"J.P. Morgan Asset Management · {section}"}


# Goldman Sachs Research · thematic reports (outlooks are collected elsewhere)
GS_SITEMAP = "https://www.goldmansachs.com/sitemap-1.xml"
GS_ITEM = re.compile(r"^https://www\.goldmansachs\.com/insights/goldman-sachs-research/[a-z0-9-]+/?$")
GS_EXCLUDE = re.compile(
    r"/goldman-sachs-research/(?:[a-z0-9-]*outlook[a-z0-9-]*|global-markets-daily[a-z0-9-]*|gs-sustain[a-z0-9-]*)/?$"
)
GS_KEEP = re.compile(
    r"\b(?:AI|artificial intelligence|macroeconomics|markets?|econom(?:y|ic|ics)|productivity|bubbles?|cycles?|"
    r"rates?|dollar|currenc\w*|equit(?:y|ies)|stocks?|bonds?|credit|recessions?|growth|capex|investment|valuations?)\b",
    re.I,
)
GS_DROP = re.compile(
    r"\b(?:ESG|sustainab\w*|sustain|climate|carbon\w*|decarboni[sz]\w*|biodiversity|nature|COP\d*|green|"
    r"music|streaming|video|HBCUs?|social (?:mobility|capital)|womenomics|aluminium|telecoms?)\b",
    re.I,
)


def gs_research(row, fetch):
    soup = fetch.soup(row["url"])
    meta = page_meta(soup, row["url"])
    article = next(iter(_articles(soup)), {})
    title = " ".join((soup.select_one('meta[property="og:title"]') or {}).get("content", meta["title"]).split())
    stamp = re.search(r'"publishDate"\s*:\s*"([0-9-]{10})', str(soup))
    issued = iso_date(stamp[1]) if stamp else meta["issued"] or iso_date(str(article.get("datePublished", "")))
    if not title or not issued:
        raise ValueError("Goldman Sachs Research 문서 정보를 확인할 수 없음")
    topics = " ".join(str(t) for t in (article.get("keywords") or []) if isinstance(t, str))
    text = dashes(f"{title} {topics}")
    if GS_DROP.search(title) or NON_PAPERS.search(title) or "outlook" in title.lower() or not (
        GS_KEEP.search(text) or INVESTMENT_RESEARCH.search(text) or QUANT_METHODS.search(text)
    ):
        return None
    slug = urlsplit(row["url"]).path.rstrip("/").rsplit("/", 1)[-1]
    pdf = next((url for a in soup.select("a[href]") if (url := link(a["href"], row["url"]))
                and urlsplit(url).hostname == "www.goldmansachs.com"
                and f"/goldman-sachs-research/{slug}/" in url and url.lower().endswith(".pdf")), "")
    return {**row, "title": title, "authors": meta["authors"], "issued": issued, "pdf": pdf,
            "venue": "Goldman Sachs Research"}


# Goldman Sachs Asset Management · Quantitative Investment Strategies
GSAM_SITEMAP = "https://am.gs.com/sitemap/en-us.xml"
GSAM_ITEM = re.compile(r"^https://am\.gs\.com/en-us/advisors/insights/article/\d{4}/[a-z0-9-]+$")
QIS = re.compile(r"Quantitative Investment Strategies|\bQIS\b")


def gsam_qis(row, fetch):
    soup = fetch.soup(row["url"])
    article = next(iter(_articles(soup)), None)
    meta = page_meta(soup, row["url"])
    if not article or not meta["title"] or not meta["issued"]:
        raise ValueError("GSAM 문서 정보를 확인할 수 없음")
    people = article.get("author") or []
    roles = " ".join(str(p.get("jobTitle", "")) for p in (people if isinstance(people, list) else [people])
                     if isinstance(p, dict))
    labels = {" ".join(x.get_text().split()) for x in soup.select(
        '[data-cy="gs-uitk-page-header__eyebrow"], [data-cy="gs-tag__button"], .gs-tag__button')}
    if not (QIS.search(roles) or "Quantitative Investing" in labels):
        return None
    return {**row, "title": meta["title"], "authors": meta["authors"], "issued": meta["issued"],
            "venue": "Goldman Sachs Asset Management · Quantitative Investment Strategies"}


# Deutsche Bank Research Institute · Featured Research
DB_LIST = "https://www.dbresearch.com/PROD/IE-PROD/RI_FEA.alias"
DB_KEEP = re.compile(
    r"\b(?:asset returns?|long-term asset|asset allocation|equit(?:y|ies)|stocks?|bonds?|yields?|credit|"
    r"dollar|currenc(?:y|ies)|FX|interest rates?|(?:financial|capital|debt|bond|equity) markets?|portfolios?|"
    r"investors?|valuations?|volatility|tokeni[sz]ation|bubbles?|risk premi\w*)\b", re.I,
)
DB_DROP = re.compile(r"\b(?:outlook|geopolitic\w*|this month in|risk radar|COP\d*|futurist|interview|podcast|"
                     r"elections?)\b", re.I)


def _db(raw):
    cards = BeautifulSoup(raw, "html.parser").select("article[data-reweb-prodid]")
    if not cards:
        raise ValueError("Deutsche Bank Research 목록을 읽을 수 없음")
    rows = []
    for card in cards:
        a = card.select_one('div[class$="-title"] h2 a[title][href]')
        date = card.select_one('div[class$="-date"]')
        if not a or not date:
            continue
        title = " ".join(a["title"].split())
        url = link(a["href"], DB_LIST)
        p = urlsplit(url)
        prodid = card["data-reweb-prodid"]
        if p.hostname != "www.dbresearch.com" or f"/{prodid}/" not in p.path or not p.path.lower().endswith(".pdf"):
            continue
        if DB_DROP.search(title) or not DB_KEEP.search(dashes(title)):
            continue
        analysts = card.select_one('div[class*="-showtopic2"] .rfrwd-topic-value')
        names = analysts.get_text(" ", strip=True).split(",") if analysts else []
        authors = " · ".join(n.strip() for n in names if n.strip())
        pdf = f"https://www.dbresearch.com{p.path}"  # the query only names the list it was shown in
        rows.append(entry(title, pdf, authors, iso_date(date.get_text(" ", strip=True)), pdf=pdf,
                          venue="Deutsche Bank Research"))
    return rows



SOURCES = {
    "ms-consilient": Source(
        "Morgan Stanley Counterpoint Global · Consilient Observer", EV_SERIES, EV_SITEMAP,
        "Michael Mauboussin 등이 쓴 Consilient Observer 기명 연구 보고서와 공개 PDF",
        read=lambda fetch: _sitemap_rows(fetch, EV_SITEMAP, EV_ITEM, "Eaton Vance"), detail=consilient_paper,
    ),
    "ubs-yearbook": Source(
        "UBS · Global Investment Returns Yearbook", "https://www.ubs.com/global/en/wealthmanagement/insights.html",
        UBS_SITEMAP,
        "Dimson·Marsh·Staunton의 연간 글로벌 장기 자산수익률 연감(연도별 한 편)과 공개 요약본",
        read=_ubs, detail=ubs_yearbook,
    ),
    "jpmam-portfolio-insights": Source(
        "J.P. Morgan Asset Management · Portfolio Insights", JPMAM_BASE, JPMAM_SITEMAP,
        "장기 자본시장 가정(LTCMA)·전략투자자문그룹·Allocation Spotlight의 자산배분 연구",
        read=lambda fetch: _sitemap_rows(fetch, JPMAM_SITEMAP, JPMAM_ITEM, "J.P. Morgan 자산운용", JPMAM_EXCLUDE),
        detail=jpmam_paper, hosts=("cdn.jpmorganfunds.com",),
    ),
    "gs-research": Source(
        "Goldman Sachs · Goldman Sachs Research", "https://www.goldmansachs.com/insights/goldman-sachs-research",
        GS_SITEMAP,
        "전망 보고서를 뺀 거시·시장·AI 주제 연구 보고서와 공개 PDF",
        read=lambda fetch: _sitemap_rows(fetch, GS_SITEMAP, GS_ITEM, "Goldman Sachs", GS_EXCLUDE),
        detail=gs_research,
    ),
    "gsam-qis": Source(
        "Goldman Sachs Asset Management · Quantitative Investment Strategies",
        "https://am.gs.com/en-us/advisors/insights", GSAM_SITEMAP,
        "퀀트 운용팀(QIS)이 쓴 팩터·체계적 전략·포트폴리오 구성 기명 연구",
        read=lambda fetch: _sitemap_rows(fetch, GSAM_SITEMAP, GSAM_ITEM, "GSAM"), detail=gsam_qis,
    ),
    "db-research": Source(
        "Deutsche Bank Research · Featured Research", DB_LIST, DB_LIST,
        "주요 연구 중 장기 자산수익률·시장·자산배분·금융 기술을 다룬 기명 보고서",
        read=lambda fetch: _db(fetch.get(DB_LIST)),
    ),
}
