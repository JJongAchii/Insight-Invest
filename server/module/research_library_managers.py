"""Research and capital market assumptions from the largest asset managers."""

import json
import re
from datetime import UTC, datetime
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from module.research_library_web import Source, entry, iso_date, link, page_meta, pdf_links, sitemap_entries

# --- State Street Markets (State Street Associates: Kritzman, Kinlaw, Turkington ...) ---------------

SSA_HOST = "globalmarkets.statestreet.com"
SSA_URL = f"https://{SSA_HOST}/research/portal/insights/research-papers"
SSA_SITEMAP = f"https://{SSA_HOST}/research/portal/insights/sitemap.xml"
SSA_ARTICLE = re.compile(r"/research/portal/insights/article/[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
SSA_TYPES = {"journal articles", "working papers", "research papers"}


def _ssa_list(root):
    """Article pages of the research portal sitemap. The sitemap carries no titles or dates."""
    rows, seen = [], set()
    for loc, _ in sitemap_entries(root):
        url = link(loc)
        p = urlsplit(url)
        if p.hostname == SSA_HOST and SSA_ARTICLE.fullmatch(p.path.rstrip("/")) and url not in seen:
            seen.add(url)
            rows.append(entry("State Street Markets research", url))
    if not rows:
        raise ValueError("State Street 연구 포털 사이트맵에서 글 주소를 찾을 수 없음")
    return rows


def ssa_paper(row, fetch):
    soup = fetch.soup(row["url"])
    h1 = soup.find("h1")
    if not h1:
        raise ValueError("State Street 연구 글 제목을 확인할 수 없음")
    title = h1.get_text(" ", strip=True)
    header = h1.find_previous_sibling("div")
    kind = header.find("div").get_text(" ", strip=True) if header and header.find("div") else ""
    if kind.casefold() not in SSA_TYPES:
        return None
    byline = soup.find(string=re.compile(r"^\s*By:\s*$"))
    names = byline.parent.find("span") if byline else None
    authors = [n.strip() for n in names.get_text(" ", strip=True).split(",") if n.strip()] if names else []
    issued = ""
    for node in soup.find_all(string=re.compile(r"^\s*[A-Z][a-z]+ \d{1,2}, \d{4}\s*$")):
        if issued := iso_date(node.strip()):
            break
    pdf = ""
    for a in soup.select("a[href]"):
        url = link(a["href"], row["url"])
        if urlsplit(url).hostname == SSA_HOST and "/article/insights/pdf/" in url:
            pdf = url
            break
    if not authors:
        return None
    return {**row, "title": title, "authors": " · ".join(authors), "issued": issued,
            "pdf": pdf, "venue": "State Street " + kind.title().removesuffix("s")}


# --- Amundi Investment Institute ------------------------------------------------------------------

AMUNDI = "https://research-center.amundi.com"
AMUNDI_WP = AMUNDI + "/publications/working-paper"
AMUNDI_CMA = AMUNDI + "/topics/capital-market-assumptions"
AMUNDI_CMA_TOPIC = "Capital Market Assumptions"


def _amundi(raw, base, topic=None):
    cards = BeautifulSoup(raw, "html.parser").select("article[about]")
    if not cards:
        raise ValueError("Amundi 연구 목록을 읽을 수 없음")
    rows = []
    for card in cards:
        name = card.select_one('span[property="schema:name"][content]')
        url = link(card["about"], base)
        if not name or urlsplit(url).hostname != "research-center.amundi.com" or "/article/" not in url:
            continue
        label = card.select_one(".card-topic")
        if topic and (not label or label.get_text(" ", strip=True).casefold() != topic.casefold()):
            continue
        stamp = card.select_one("time[datetime]")
        rows.append(entry(name["content"], url, issued=iso_date(stamp["datetime"]) if stamp else ""))
    return rows


def _amundi_name(name):
    """The site writes family names in capitals (Roberto RENO); show them as names."""
    return " ".join(word.title() if word.isupper() and len(word) > 1 else word for word in name.split())


def _amundi_page_properties(soup):
    tag = soup.select_one('script[data-drupal-selector="drupal-settings-json"]')
    try:
        settings = json.loads(tag.string or "") if tag else {}
    except ValueError:
        settings = {}
    found = []

    def walk(node):
        if isinstance(node, dict):
            if isinstance(node.get("page_properties"), dict):
                found.append(node["page_properties"])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(settings)
    return found[0] if found else None


def amundi_paper(row, fetch, kind):
    """`kind`: the publication type the item page must declare; None when the listing already decided."""
    soup = fetch.soup(row["url"])
    props = _amundi_page_properties(soup)
    if props is None:
        raise ValueError("Amundi 글 정보(page_properties)를 확인할 수 없음")
    if kind and str(props.get("publication_type", "")).casefold() != kind.casefold():
        return None
    authors = [_amundi_name(a) for a in props.get("authors") or [] if isinstance(a, str) and a.strip()]
    if not authors:
        return None
    downloads = soup.select('a[href*="/files/nuxeo/dl/"]')
    english = [a for a in downloads if a.get("data-pdf-language", "").upper() == "EN"] or downloads
    if kind is None:
        full_report = [a for a in english if re.search(
            r"^\d{4}\.\d{2}\s+-\s+Capital Market Assumptions 20\d{2}\s+-\s+EN$",
            a.get("data-pa-props-click", ""), re.I,
        )]
        english = full_report or english
    pdf = link(english[0]["href"], row["url"]) if english else ""
    meta = page_meta(soup, row["url"])
    return {**row, "title": meta["title"] or row["title"], "authors": " · ".join(authors),
            "issued": row["issued"] or meta["issued"], "pdf": pdf,
            "venue": "Amundi " + kind if kind == "Working Paper" else ""}


# --- Vanguard research library --------------------------------------------------------------------

VANGUARD_HOST = "corporate.vanguard.com"
VANGUARD = f"https://{VANGUARD_HOST}/content/corporatesite/us/en/corp/what-we-think/investing-insights/research-library.html"
VANGUARD_TYPES = {"portfolio considerations", "asset classes", "economics & markets", "behavioral research"}


def _vanguard(raw):
    sections = BeautifulSoup(raw, "html.parser").select("section.cmp-contentListEntry")
    if not sections:
        raise ValueError("Vanguard 연구 목록을 읽을 수 없음")
    rows = []
    for section in sections:
        a = section.select_one("a.cmp-contentListEntry__headlineLink[href]")
        kind = section.select_one("p[data-result-contenttype]")
        date = section.select_one("p[data-result-date]")
        if not a or not kind or kind["data-result-contenttype"].strip().casefold() not in VANGUARD_TYPES:
            continue
        url = link(a["href"], VANGUARD)
        p = urlsplit(url)
        # Reprints hosted by journal publishers are left out: only Vanguard's own research PDFs.
        if p.hostname != VANGUARD_HOST or not p.path.lower().endswith(".pdf"):
            continue
        title = a.get("data-result-headline") or a.get_text(" ", strip=True)
        rows.append(entry(title, url, issued=iso_date(date["data-result-date"]) if date else "", pdf=url))
    return rows


# --- BlackRock ------------------------------------------------------------------------------------

BLACKROCK_HOST = "www.blackrock.com"
BII = f"https://{BLACKROCK_HOST}/institutions/en-global/institutional-insights/thought-leadership/research"
BR_SYSTEMATIC = f"https://{BLACKROCK_HOST}/institutions/en-global/investment-capabilities/strategies/systematic-investing"
BR_TEAMS = re.compile(r"^(?:systematic investing|blackrock\b.*)$", re.I)
BR_NOT_RESEARCH = re.compile(r"\b(?:outlook|webcasts?|webinars?|podcasts?|decoding the markets)\b", re.I)


def _blackrock(raw):
    cards = BeautifulSoup(raw, "html.parser").select('walrus-render-on-client[componentkey="BagPageCard"][componentprops]')
    if not cards:
        raise ValueError("BlackRock 연구 카드 목록을 읽을 수 없음")
    rows = []
    for card in cards:
        try:
            props = json.loads(card["componentprops"])
        except ValueError:
            continue
        url = link(props.get("link"))
        title = str(props.get("title") or "")
        p = urlsplit(url)
        if (p.hostname != BLACKROCK_HOST or "/thought-leadership/" not in p.path or not title
                or BR_NOT_RESEARCH.search(title) or props.get("contentType", "text") != "text"):
            continue
        names = [str(a.get("label", "")).strip() for a in props.get("authors") or [] if isinstance(a, dict)]
        people = [n for n in dict.fromkeys(names) if n and not BR_TEAMS.match(n)]
        stamp = props.get("publicationDate")
        issued = datetime.fromtimestamp(stamp / 1000, UTC).date().isoformat() if isinstance(stamp, int) else ""
        rows.append(entry(title, url, " · ".join(people), issued))
    return rows


def _blackrock_pdf(soup, url):
    files = pdf_links(soup, url, {BLACKROCK_HOST})
    return next((f for f in files if "/literature/" in f), files[0] if files else "")


def blackrock_paper(row, fetch, *, institute):
    """BII research is signed by the institute; systematic pieces must name authors or carry a paper."""
    soup = fetch.soup(row["url"])
    if not soup.find("h1") and not soup.select_one('meta[property="og:url"]'):
        raise ValueError("BlackRock 글 본문을 확인할 수 없음")
    authors = row["authors"]
    if not authors:
        experts = []
        for card in soup.select('walrus-render-on-client[componentkey="BagExpertCard"][componentprops]'):
            try:
                experts.append(str(json.loads(card["componentprops"]).get("expertName") or "").strip())
            except ValueError:
                continue
        authors = " · ".join(n for n in dict.fromkeys(experts) if n and not BR_TEAMS.match(n))
    pdf = _blackrock_pdf(soup, row["url"])
    if institute:
        authors = authors or "BlackRock Investment Institute"
    elif not authors and not pdf:
        return None
    return {**row, "authors": authors, "pdf": pdf}


# --- PIMCO ----------------------------------------------------------------------------------------

PIMCO_HOST = "www.pimco.com"
PIMCO_SITEMAP = f"https://{PIMCO_HOST}/us/en/sitemap.xml"
PIMCO_URL = f"https://{PIMCO_HOST}/us/en/insights"
PIMCO_ITEM = re.compile(r"/us/en/insights/[a-z0-9-]+")
PIMCO_RESEARCH = re.compile(r"/media/global-assets/insights/research/\d{4}/")


def _slug_title(url):
    return urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1].replace("-", " ").capitalize()


def _pimco(root):
    entries = sitemap_entries(root)
    if not entries:
        raise ValueError("PIMCO 사이트맵을 읽을 수 없음")
    rows = []
    for loc, _ in entries:
        url = link(loc)
        p = urlsplit(url)
        if p.hostname == PIMCO_HOST and PIMCO_ITEM.fullmatch(p.path.rstrip("/")):
            rows.append(entry(_slug_title(url), url))
    return rows


def _person(name):
    return " ".join(w.capitalize() if w.islower() else w for w in name.split())


def pimco_paper(row, fetch):
    """Only pages filed under PIMCO's research collection, with named authors."""
    soup = fetch.soup(row["url"])
    image = soup.select_one('meta[property="og:image"][content]')
    if not image:
        raise ValueError("PIMCO 글 정보를 확인할 수 없음")
    if not PIMCO_RESEARCH.search(image["content"]):
        return None
    meta = page_meta(soup, row["url"])
    authors = [_person(a) for a in meta["authors"].split(",") if a.strip()]
    if not authors:
        return None
    title = re.sub(r"\s*\|\s*PIMCO$", "", meta["title"])
    return {**row, "title": title, "authors": " · ".join(authors), "issued": meta["issued"],
            "pdf": _first_pdf(soup, row["url"], PIMCO_HOST)}


def _first_pdf(soup, url, host):
    files = pdf_links(soup, url, {host})
    return files[0] if files else ""


# --- Schroders ------------------------------------------------------------------------------------

SCHRODERS_HOST = "www.schroders.com"
SCHRODERS_SITEMAP = f"https://{SCHRODERS_HOST}/en-gb/uk/institutional/sitemap.xml"
SCHRODERS_URL = f"https://{SCHRODERS_HOST}/en-gb/uk/institutional/insights/"
SCHRODERS_CMA = re.compile(
    r"/insights/[^/]*(?:10-year-(?:[a-z-]+-)?forecasts|30-year-(?:asset-class-)?returns?-forecasts?-20\d\d)[^/]*/?$"
)


def _schroders(root):
    entries = sitemap_entries(root)
    if not entries:
        raise ValueError("Schroders 사이트맵을 읽을 수 없음")
    rows, seen = [], set()
    for loc, _ in entries:
        url = link(loc)
        p = urlsplit(url)
        if p.hostname == SCHRODERS_HOST and SCHRODERS_CMA.search(p.path) and url not in seen:
            seen.add(url)
            rows.append(entry(_slug_title(url), url))
    return rows


def schroders_paper(row, fetch):
    soup = fetch.soup(row["url"])
    meta = page_meta(soup, row["url"])
    if not meta["title"]:
        raise ValueError("Schroders 글 제목을 확인할 수 없음")
    if not meta["authors"]:
        return None
    # The full PDFs sit on mybrand.schroders.com, which robots.txt closes; the page text is read instead.
    return {**row, "title": meta["title"], "authors": meta["authors"].replace(", ", " · "), "issued": meta["issued"]}


SOURCES = {
    "ssa-research": Source(
        "State Street Markets · Research Papers", SSA_URL, SSA_SITEMAP,
        "State Street Associates 연구진의 Journal Articles·Working Papers 기명 논문과 공개 PDF",
        read=lambda fetch: _ssa_list(fetch.xml(SSA_SITEMAP)), detail=ssa_paper,
    ),
    "amundi-working-papers": Source(
        "Amundi Investment Institute · Working Papers", AMUNDI_WP, AMUNDI_WP,
        "Amundi Investment Institute의 기명 워킹페이퍼(자산가격·포트폴리오·머신러닝)와 공개 PDF",
        read=lambda fetch: _amundi(fetch.get(AMUNDI_WP), AMUNDI_WP),
        detail=lambda row, fetch: amundi_paper(row, fetch, "Working Paper"),
    ),
    "amundi-cma": Source(
        "Amundi Investment Institute · Capital Market Assumptions", AMUNDI_CMA, AMUNDI_CMA,
        "Capital Market Assumptions 전용 주제의 연례 보고서·중간 개정·장기 자산배분 연구",
        read=lambda fetch: _amundi(fetch.get(AMUNDI_CMA), AMUNDI_CMA, topic=AMUNDI_CMA_TOPIC),
        detail=lambda row, fetch: amundi_paper(row, fetch, None),
    ),
    "vanguard-research": Source(
        "Vanguard · Research library", VANGUARD, VANGUARD,
        "연구 라이브러리 중 포트폴리오·자산군·경제와 시장·행동재무 분야의 Vanguard 연구 PDF",
        read=lambda fetch: _vanguard(fetch.get(VANGUARD)),
    ),
    "bii-research": Source(
        "BlackRock Investment Institute · Research", BII, BII,
        "BlackRock Investment Institute 연구 목록의 포트폴리오 설계·자본시장 가정 연구(전망·웨비나 제외)",
        read=lambda fetch: _blackrock(fetch.get(BII)),
        detail=lambda row, fetch: blackrock_paper(row, fetch, institute=True),
    ),
    "blackrock-systematic": Source(
        "BlackRock · Systematic investing insights", BR_SYSTEMATIC, BR_SYSTEMATIC,
        "BlackRock Systematic 글 중 저자나 보고서 원문이 있는 계량·머신러닝 연구(전망·웨비나 제외)",
        read=lambda fetch: _blackrock(fetch.get(BR_SYSTEMATIC)),
        detail=lambda row, fetch: blackrock_paper(row, fetch, institute=False),
    ),
    "pimco-research": Source(
        "PIMCO · Research", PIMCO_URL, PIMCO_SITEMAP,
        "PIMCO 인사이트 중 연구 자료로 분류되고 저자가 명시된 자산배분·계량 연구",
        read=lambda fetch: _pimco(fetch.xml(PIMCO_SITEMAP)), detail=pimco_paper,
    ),
    "schroders-cma": Source(
        "Schroders · Capital market assumptions", SCHRODERS_URL, SCHRODERS_SITEMAP,
        "Schroders 멀티에셋 팀의 10년·30년 자산군 수익률 전망(자본시장 가정)",
        read=lambda fetch: _schroders(fetch.xml(SCHRODERS_SITEMAP)), detail=schroders_paper,
    ),
}
