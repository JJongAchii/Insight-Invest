"""Systematic managers and quant research groups that publish named research themselves."""

import json
import re
from email.utils import parsedate_to_datetime
from urllib.parse import urlencode, urlsplit

from bs4 import BeautifulSoup

from module.research_library_topics import INVESTMENT_RESEARCH, JPM_FINANCE, NON_PAPERS, QUANT_METHODS
from module.research_library_web import RSS_MIME, Source, entry, iso_date, link, page_meta, pdf_links, sitemap_entries

JPM_SITE = "https://www.jpmorganchase.com/about/technology/research/ai/ai-research-publications"
JPM_BIB = "https://www.jpmorganchase.com/content/dam/jpmorgan/air-publications/html/AIR-publications.bib"
# Man's systematic research filter (risk parity, systematic investing, technology & AI, trend
# following), articles only. These checkbox values are verified on the page before reading.
MAN_TOPICS = ("field_flexible_topics:1481", "field_flexible_topics:1482", "field_flexible_topics:1483",
              "field_investment_themes:1493")
MAN_QUERY = urlencode([*((f"topic[{t}]", t) for t in MAN_TOPICS), ("format[1484]", "1484")])
MAN_URL = "https://www.man.com/insights?" + MAN_QUERY
MAN_SERIES_EXCLUDED = re.compile(r"\b(?:Views From the Floor|Global Outlook)\b", re.I)


def _jpm(raw):
    import bibtexparser

    works = bibtexparser.loads(raw.decode("utf-8-sig")).entries
    if not works or not any("title" in work and "year" in work for work in works):
        raise ValueError("JPM 서지 목록을 읽을 수 없음")
    rows = []
    for work in works:
        title = work.get("title", "").replace("{", "").replace("}", "")
        url = link(work.get("url")) or (link("https://doi.org/" + work["doi"]) if work.get("doi") else "")
        if url and JPM_FINANCE.search(title):
            rows.append(entry(title, url, work.get("author", "").replace(" and ", " · "),
                              work.get("year", ""), venue=work.get("journal") or work.get("booktitle", "")))
    return rows


def _aqr(raw, base, working=False, category=None):
    """AQR's research lists. They are ordered by AQR's curation rather than strictly by date, which
    does not matter here: the scan compares the whole listed set with what it has already seen."""
    category = category or ("/working-paper/" if working else "/journal-article/")
    cards = BeautifulSoup(raw, "html.parser").select(".search-list__item, .search-list-v2__item")
    rows = []
    for card in cards:
        a = card.select_one("h2 a[href]")
        if not a:
            continue
        title = a.get_text(" ", strip=True)
        url = link(a["href"], base)
        if urlsplit(url).hostname != "www.aqr.com" or f"/research{category}" not in url.lower():
            continue
        summary = card.select_one(".article__summary") if working else None
        subject = title + " " + summary.get_text(" ", strip=True) if summary else title
        if NON_PAPERS.search(title) or (working and not INVESTMENT_RESEARCH.search(subject)
                                        and not QUANT_METHODS.search(subject)):
            continue
        date = card.select_one(".article__date")
        author = " · ".join(n.get_text(" ", strip=True) for n in card.select(".article__author a"))
        stamp = next(date.stripped_strings, "") if date else ""
        if title and author:
            rows.append(entry(title, url, author, iso_date(stamp), venue="AQR Working Paper" if working else ""))
    if not cards or not any(c.select_one("h2 a[href]") for c in cards):
        raise ValueError("AQR 논문 목록을 읽을 수 없음")
    return rows


def aqr_alternative_paper(row, fetch):
    soup = fetch.soup(row["url"])
    pdf = next((url for url in pdf_links(soup, row["url"], {"www.aqr.com"})
                if "/documents/alternative-thinking/" in urlsplit(url).path.lower()), "")
    return {**row, "pdf": pdf} if pdf else None


def _oxford(raw):
    cards = BeautifulSoup(raw, "html.parser").select("article[aria-labelledby]")
    rows = []
    for card in cards:
        h = card.select_one("h2")
        a = card.select_one(".actions a[href]")
        authors = " · ".join(n.get_text(" ", strip=True) for n in card.select("ul li"))
        if h and a and authors and (url := link(a["href"])):
            date = card.find("strong", string=re.compile("Date Written"))
            stamp = date.parent.get_text(" ", strip=True).split(":", 1)[-1] if date else ""
            download = card.select_one('.actions a[aria-label^="Download"][href]')
            rows.append(entry(h.get_text(" ", strip=True), url, authors, iso_date(stamp),
                              pdf=link(download["href"]) if download else ""))
    if not rows:
        raise ValueError("Oxford-Man 논문 목록을 읽을 수 없음")
    return rows


def _two_sigma(raw):
    from xml.etree import ElementTree

    items = ElementTree.fromstring(raw).findall("./channel/item")
    if not items:
        raise ValueError("Two Sigma 발행 목록을 읽을 수 없음")
    rows = []
    for item in items:
        title = item.findtext("title", "").strip()
        url = link(item.findtext("link", ""))
        if urlsplit(url).hostname != "www.twosigma.com" or NON_PAPERS.search(title):
            continue
        # The feed's dc:creator is the site editor who posted the item, never the research authors.
        date = item.findtext("pubDate")
        rows.append(entry(title, url, "", parsedate_to_datetime(date).date().isoformat() if date else ""))
    return rows


CORPORATE_BYLINE = re.compile(r"^(?:two sigma|the d\. e\. shaw group|d\. e\. shaw|man group|robeco|gmo)$", re.I)


def _byline(names):
    """People named in a byline; the firm's own name is not an author."""
    found = []
    for raw in names:
        for name in re.split(r"\s*(?:,|&|\band\b)\s*", " ".join(raw.replace("\xa0", " ").split())):
            name = name.strip(" ,&")
            if name and not CORPORATE_BYLINE.match(name) and name not in found:
                found.append(name)
    return " · ".join(found)


def two_sigma_paper(row, fetch):
    """A Two Sigma article with a research original and the people its byline names."""
    soup = fetch.soup(row["url"])
    authors = _byline(b.get_text(" ", strip=True) for b in soup.select(".article-byline-author b"))
    paper = article_paper(row, _Parsed(soup))
    if not paper or not authors:
        return None
    return {**paper, "authors": authors}


class _Parsed:
    """A fetch stand-in that serves an already parsed page to `article_paper`."""

    def __init__(self, soup):
        self._soup = soup

    def soup(self, _url):
        return self._soup


def _man(raw):
    soup = BeautifulSoup(raw, "html.parser")
    wanted = {*MAN_TOPICS, "1484"}
    # The page holds several filter blocks; only the one showing exactly our checked filter is read.
    control = next((form for form in soup.select('form[id^="views-exposed-form-content-blocks-block"]')
                    if {i.get("value") for i in form.select("input[checked]")} == wanted), None)
    if not control:
        raise ValueError("Man 시스템 운용 연구 목록의 선택 상태를 확인할 수 없음")
    cards = control.parent.select('a[aria-label][href*="/insights/"]')
    if not cards:
        raise ValueError("Man 시스템 운용 연구 목록을 읽을 수 없음")
    rows = []
    for a in cards:
        h = a.select_one("h2, h3, h4, h5")
        url = link(a["href"], MAN_URL)
        label = a.get("aria-label", "")
        if h and urlsplit(url).hostname == "www.man.com":
            title = h.get_text(" ", strip=True)
            if NON_PAPERS.search(title) or MAN_SERIES_EXCLUDED.search(label):
                continue
            stamp = re.search(r"\b([A-Z][a-z]{2} 20\d\d)\b", label)
            rows.append(entry(title, url, issued=iso_date(stamp[1]) if stamp else ""))
    return rows


def article_paper(row, fetch, *, man=False):
    """Only dedicated paper links on mixed-format sites qualify for the reading shelf."""
    site = urlsplit(row["url"]).hostname
    soup = fetch.soup(row["url"])
    body = soup.find("main") or soup.find("article")
    if not body:
        raise ValueError("공식 기사 본문을 확인할 수 없음")
    if man:
        # A manager's name can carry a "| rating" badge inside the same span.
        authors = _byline(n.get_text(" ", strip=True).split("|", 1)[0] for n in body.select("#article-authors a .fw-600"))
        if not authors or not body.select_one(".chart-header, figure, table"):
            return None
        row = {**row, "authors": authors}
    for a in body.select("a[href]"):
        url = link(a["href"], row["url"])
        p = urlsplit(url)
        label = a.get("aria-label") or " ".join(a.stripped_strings)
        is_pdf = p.path.lower().endswith(".pdf")
        if p.hostname == site and is_pdf and re.search(r"download|paper|research|report|full|as PDF", label, re.I):
            return {**row, "pdf": url}
        if p.hostname in {"papers.ssrn.com", "arxiv.org", "doi.org"} and re.search(
            r"(?:full|read|download|view) (?:the |our )?(?:research )?paper|^ssrn$", label, re.I
        ):
            return {**row, "original": url}
    return None


def _rss_items(raw, host, what):
    from xml.etree import ElementTree

    items = ElementTree.fromstring(raw).findall("./channel/item")
    if not items:
        raise ValueError(f"{what} 발행 목록을 읽을 수 없음")
    rows = []
    for item in items:
        title = " ".join(item.findtext("title", "").split())
        url = link(item.findtext("link", ""))
        date = item.findtext("pubDate")
        if title and urlsplit(url).hostname == host and not NON_PAPERS.search(title):
            rows.append(entry(title, url, "", parsedate_to_datetime(date).date().isoformat() if date else ""))
    return rows


# AIA Labs also publishes general machine-learning work (text-to-SQL, RL benchmarks). The shelf
# keeps the posts whose title or summary is about markets, economies or investing.
AIA_INVESTING = re.compile(
    r"\b(?:invest\w*|markets?|econom\w*|macro\w*|financ\w*|forecast\w*|trad(?:e|es|ing)|portfolios?|"
    r"assets?|asset allocation|equit(?:y|ies)|bonds?|inflation|rates?|risk|returns?|alpha)\b", re.I,
)


def _aia(raw):
    from xml.etree import ElementTree

    summaries = {link(item.findtext("link", "")): BeautifulSoup(item.findtext("description", ""), "html.parser")
                 .get_text(" ", strip=True) for item in ElementTree.fromstring(raw).findall("./channel/item")}
    return [row for row in _rss_items(raw, "www.bridgewater.com", "Bridgewater AIA Labs")
            if AIA_INVESTING.search(row["title"] + " " + summaries.get(row["url"], ""))]


def named_page(row, fetch):
    """An item page that names its authors; its own date and PDF when it declares them."""
    soup = fetch.soup(row["url"])
    meta = page_meta(soup, row["url"])
    authors = _byline(meta["authors"].split(" · ")) if meta["authors"] else ""
    if not authors:
        return None
    return {**row, "title": meta["title"] or row["title"], "authors": authors,
            "issued": row.get("issued") or meta["issued"], **({"pdf": meta["pdf"]} if meta["pdf"] else {})}


BRIDGE_AI = "https://www.bridgewater.com/research-and-insights/artificial-intelligence"


def _bridgewater_topic(raw, base):
    cards = BeautifulSoup(raw, "html.parser").select("main .PromoC-text")
    if not cards:
        raise ValueError("Bridgewater 연구 주제 목록을 읽을 수 없음")
    rows = []
    for card in cards:
        a = card.select_one(".PromoC-title a[href]")
        stamp = card.select_one(".PromoC-date")
        if not a or not stamp:
            continue
        title = a.get_text(" ", strip=True)
        url = link(a["href"], base)
        p = urlsplit(url)
        if (p.hostname == "www.bridgewater.com" and re.fullmatch(r"/research-and-insights/[a-z0-9-]+/?", p.path)
                and title and not NON_PAPERS.search(title)):
            rows.append(entry(title, url, issued=iso_date(stamp.get_text(" ", strip=True))))
    return rows


def bridgewater_topic_paper(row, fetch):
    soup = fetch.soup(row["url"])
    a = soup.select_one(".ArticlePage-pdfDownload a[href]")
    pdf = link(a["href"], row["url"]) if a else ""
    p = urlsplit(pdf)
    if p.hostname != "www.bridgewater.com" or not p.path.startswith("/_document/"):
        return None
    paper = named_page(row, _Parsed(soup))
    return {**paper, "pdf": pdf} if paper and paper["issued"] else None


DES_LIBRARY = "https://www.deshaw.com/library"
DES_SERIES = {"Market Insights", "Market Briefing"}


def _deshaw(raw):
    """D. E. Shaw's library is a Next.js page; its article list is the page's own JSON."""
    tag = BeautifulSoup(raw, "html.parser").select_one("script#__NEXT_DATA__")
    try:
        articles = json.loads(tag.string)["props"]["pageProps"]["articles"]
    except (AttributeError, TypeError, KeyError, ValueError):
        articles = None
    if not articles or not all("linkUrl" in a and "type" in a for a in articles):
        raise ValueError("D. E. Shaw 자료실 목록을 읽을 수 없음")
    rows = []
    for article in articles:
        url = link(article["linkUrl"], DES_LIBRARY)
        # Older issues link straight to a PDF; new research has its own library page.
        if article["type"] not in DES_SERIES or article.get("video") or "/library/" not in url:
            continue
        title = BeautifulSoup((article.get("linkText") or "") + (article.get("text") or ""), "html.parser")
        rows.append(entry(title.get_text(), url, _listing_date_hint=str(article.get("year") or "")))
    return rows


def deshaw_paper(row, fetch):
    """D. E. Shaw signs its research as the firm; the page gives the date and the report PDF."""
    soup = fetch.soup(row["url"])
    meta = page_meta(soup, row["url"])
    pdf = next((u for u in pdf_links(soup, row["url"], {"www.deshaw.com"}) if "/assets/articles/" in u), "")
    if not meta["issued"]:
        raise ValueError("D. E. Shaw 자료 발행일을 확인할 수 없음")
    return {**row, "title": meta["title"] or row["title"], "authors": "", "issued": meta["issued"],
            **({"pdf": pdf} if pdf else {})}


RA_SITE = "https://www.syzygyassetmanagement.com"
RA_INSIGHTS = RA_SITE + "/insights"
RA_MEDIA = "media.syzygyassetmanagement.com"
RA_QUANT_TAGS = {"Factor Investing", "AI & Machine Learning", "Smart Beta", "Asset Allocation"}


def _flight_objects(raw, marker):
    """JSON objects that a Next.js app-router page streams in its `self.__next_f` payload."""
    text = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw
    chunks = re.findall(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)', text)
    flight = "".join(json.loads(chunk) for chunk in chunks)
    decoder, found = json.JSONDecoder(), []
    for match in re.finditer(re.escape(marker), flight):
        try:
            found.append(decoder.raw_decode(flight, match.start())[0])
        except ValueError:
            continue
    return found


def _research_affiliates(raw):
    items = [o for o in _flight_objects(raw, '{"documentId"') if o.get("relative_page_path")]
    if not items:
        raise ValueError("Research Affiliates 연구 목록을 읽을 수 없음")
    rows, seen = [], set()
    for item in items:
        kinds = set(item.get("content_types") or [])
        title = " ".join(str(item.get("title") or "").split())
        url = link(item["relative_page_path"], RA_SITE)
        if not title or url in seen or NON_PAPERS.search(title):
            continue
        # Journal papers are the firm's peer-reviewed research; articles must be investment research.
        if "Journal Papers" in kinds:
            pass
        elif "Articles" in kinds and (INVESTMENT_RESEARCH.search(title) or QUANT_METHODS.search(title)
                                      or RA_QUANT_TAGS & set(item.get("tags") or [])):
            pass
        else:
            continue
        seen.add(url)
        authors = " · ".join(" ".join(str(a).split()) for a in item.get("authors") or [] if str(a).strip())
        rows.append(entry(title, url, authors, iso_date(item.get("published_date")),
                          venue=", ".join(item.get("journal_outlets") or [])))
    return rows


def research_affiliates_paper(row, fetch):
    soup = fetch.soup(row["url"])
    pdf = next(iter(pdf_links(soup, row["url"], {RA_MEDIA})), "")
    return {**row, **({"pdf": pdf} if pdf else {})}


ROBECO_SITE = "https://www.robeco.com"
ROBECO_QUANT = ROBECO_SITE + "/en-int/themes/quantitative-research"
# The Insights page's public "Quantitative investing" focus-theme filter.
ROBECO_QUANT_INSIGHTS = ROBECO_SITE + "/en-int/insights?f=1lGPFVTmAOlbZWzlCrQHg0"
ROBECO_QUANT_ROLE = re.compile(r"\b(?:next.gen research|quant(?:itative| equity)? research|chief researcher)\b", re.I)


def _robeco(raw, *, insights=False):
    soup = BeautifulSoup(raw, "html.parser")
    root = soup.select_one('[data-testid="insights-list"]') if insights else soup
    links = root.select('a.stretched[href*="/insights/20"]') if root else []
    if not links:
        raise ValueError("Robeco 퀀트 연구 목록을 읽을 수 없음")
    rows = []
    for a in links:
        card = a.find_parent(class_="card")
        if insights:
            date = card.select_one("time") if card else None
            if not date or not date.parent.get_text(" ", strip=True).endswith(("Insight", "Research")):
                continue
        url = link(a["href"], ROBECO_SITE)
        title = a.get_text(" ", strip=True)
        text = card.get_text(" | ", strip=True) if card else ""
        stamp = re.search(r"\b(\d\d)-(\d\d)-(20\d\d)\b", text)
        if not title or urlsplit(url).hostname != "www.robeco.com" or NON_PAPERS.search(title):
            continue
        rows.append(entry(title, url, "", f"{stamp[3]}-{stamp[2]}-{stamp[1]}" if stamp else ""))
    return rows


def robeco_paper(row, fetch, *, insights=False):
    """A Robeco insight signed by its researchers."""
    soup = fetch.soup(row["url"])
    bylines = soup.select('.authors [data-testid="person-insight-list-item"]')
    names = [name.get_text(" ", strip=True) for byline in bylines for name in byline.select(".title")]
    authors = _byline(names)
    if not authors:
        return None
    meta = page_meta(soup, row["url"])
    body = soup.find("main") or soup
    original = next((link(a["href"]) for a in body.select('a[href*="papers.ssrn.com"]') if link(a["href"])), "")
    pdf = ""
    if insights:
        if not any(ROBECO_QUANT_ROLE.search(byline.get_text(" ", strip=True)) for byline in bylines):
            return None
        pdf = next((url for url in pdf_links(body, row["url"], {"www.robeco.com"})
                    if "/files/docm/" in url and "fact-sheet" not in url), "")
        captions = body.select('[data-testid="block-insights-image"] h4, figcaption, table caption')
        exhibit = any(re.match(r"(?:figure|chart|exhibit|table)\s+\d", el.get_text(" ", strip=True), re.I)
                      for el in captions)
        if not (pdf or original or exhibit):
            return None
    return {**row, "title": meta["title"] or row["title"], "authors": authors,
            "issued": meta["issued"] or row.get("issued"), **({"original": original} if original else {}),
            **({"pdf": pdf} if pdf else {})}


GMO_SITEMAP = "https://www.gmo.com/sitemap.xml"
GMO_LIBRARY = "https://www.gmo.com/americas/research-library/"
# The institutions collector already follows GMO's 7-year asset class forecast.
GMO_EXCLUDED = re.compile(r"7-?year|asset-?class-?forecast|quarterly-?letter", re.I)


def _gmo(root):
    found = sitemap_entries(root)
    if not found:
        raise ValueError("GMO 사이트맵을 읽을 수 없음")
    rows = []
    for loc, _lastmod in found:  # lastmod is the page's edit time, not its publication date
        url = link(loc)
        path = urlsplit(url).path
        if (urlsplit(url).hostname != "www.gmo.com" or not path.startswith("/americas/research-library/")
                or not path.endswith("_whitepaper/") or GMO_EXCLUDED.search(path)):
            continue
        slug = path.rstrip("/").rsplit("/", 1)[-1].removesuffix("_whitepaper")
        rows.append(entry(slug.replace("-", " ").replace("_", " ").capitalize(), url))
    return rows


def gmo_paper(row, fetch):
    """A GMO white paper page: banner title, 'By' line, 'White Papers | date' caption and PDF."""
    soup = fetch.soup(row["url"])
    banner = soup.select_one("#article-metadata")
    if not banner:
        raise ValueError("GMO 백서 머리말을 확인할 수 없음")
    caption = banner.select_one(".article-banner__caption")
    title = banner.select_one(".article-banner__title")
    byline = banner.select_one(".banner-subtitle")
    kind, _, stamp = (caption.get_text(" ", strip=True) if caption else "").partition("|")
    if "white paper" not in kind.lower():
        return None
    names = byline.get_text(" ", strip=True).removeprefix("By ") if byline else ""
    authors = _byline([names])
    if not authors or not title:
        return None
    pdf = next((u for u in pdf_links(soup, row["url"], {"www.gmo.com"}) if "/globalassets/articles/" in u), "")
    return {**row, "title": title.get_text(" ", strip=True), "authors": authors,
            "issued": iso_date(stamp.strip()), **({"pdf": pdf} if pdf else {})}


GRAHAM_FEED = "https://www.grahamcapital.com/quant-post/feed/"
GRAHAM_EXCLUDED = re.compile(r"\b(?:reading list|what to read)\b", re.I)


def _graham(raw):
    rows = _rss_items(raw, "www.grahamcapital.com", "Graham Capital 퀀트 연구")
    return [row for row in rows if "/quant-post/" in row["url"] and not GRAHAM_EXCLUDED.search(row["title"])]


def graham_paper(row, fetch):
    """A Graham quantitative research post: each byline entry is 'Name, Job title'."""
    soup = fetch.soup(row["url"])
    h1 = soup.find("h1")
    byline = h1.find_next(class_="post-authors") if h1 else None  # later blocks belong to related posts
    names = [n.get_text(" ", strip=True).split(",", 1)[0] for n in byline.select(".post-author .fn")] if byline else []
    authors = _byline(names)
    if not authors:
        return None
    pdf = next((u for u in pdf_links(soup, row["url"], {"www.grahamcapital.com"}) if "/wp-content/uploads/" in u), "")
    return {**row, "title": h1.get_text(" ", strip=True) if h1 else row["title"], "authors": authors,
            **({"pdf": pdf} if pdf else {})}


FTSE_PAGE = "https://www.lseg.com/en/ftse-russell/research"
FTSE_SEARCH = ("https://www.lseg.com/content/lseg/en_us/ftse-russell/research/jcr:content/root/container/"
               "page_content_region/page-content-region/search_402241909.searchresults.json")
FTSE_TOPICS = {"Asset Allocation", "Investment Strategies", "Index Methodology", "Quant Research", "Smart Beta",
               "Style", "Multi-asset", "Alternatively-weighted", "Fundamental Research"}
# Recurring chartbooks, monthly notes, surveys and product notes are not research papers.
FTSE_EXCLUDED = re.compile(r"\b(?:chartbooks?|monthly|quarterly|surveys?|pulse|webinars?|podcasts?|"
                           r"factsheets?|ground rules|WMR)\b|^FTSE\b.*\bInd(?:ex|ices)$", re.I)


def _ftse(data):
    results = data.get("searchResults") if isinstance(data, dict) else None
    if not isinstance(results, list) or (results and not all("path" in r and "title" in r for r in results)):
        raise ValueError("FTSE Russell 연구 목록을 읽을 수 없음")
    rows = []
    for item in results:
        title = " ".join(str(item.get("title") or "").split())
        url = link(item.get("path"))
        authors = re.sub(r"\s*(?:,|&|\band\b)\s*", " · ", " ".join(str(item.get("author") or "").split()))
        topics = set(str(item.get("topics") or "").split("|"))
        if (not title or not authors or item.get("isGated") or "/ftse-russell/" not in urlsplit(url).path
                or FTSE_EXCLUDED.search(title) or NON_PAPERS.search(title)):
            continue
        if not FTSE_TOPICS & topics:
            continue
        rows.append(entry(title, url, authors, iso_date(item.get("publishedDate"))))
    return rows


def ftse_paper(row, fetch):
    soup = fetch.soup(row["url"])
    pdf = next((u for u in pdf_links(soup, row["url"], {"www.lseg.com"})
                if "/content/dam/ftse-russell/" in u and "/research/" in u), "")
    return {**row, **({"pdf": pdf} if pdf else {})}


BIB_MIME = {"", "text/plain", "application/x-bibtex", "application/octet-stream"}
AQR_JOURNAL = "https://www.aqr.com/Insights/Research/Journal-Article"
AQR_WORKING = "https://www.aqr.com/insights/research/working-paper"
AQR_WHITE = "https://www.aqr.com/Insights/Research/White-Papers"
AQR_ALTERNATIVE = "https://www.aqr.com/Insights/Research/Alternative-Thinking"
AQR_ALTERNATIVE_LIST = "https://www.aqr.com/search?ContentTypes=Alternative+Thinking"
BW_AIA = "https://www.bridgewater.com/aia-labs.rss"
OXFORD = "https://oxford-man.ox.ac.uk/research/papers"
TS_MARKETS = "https://www.twosigma.com/topic/markets-economy/feed/"
TS_DATA = "https://www.twosigma.com/topic/data-science/feed/"

SOURCES = {
    "jpm": Source(
        "JPMorganChase AI Research", JPM_SITE, JPM_BIB,
        "공개 논문 목록 중 거래·자산가격·포트폴리오·금융위험 연구",
        # The fixed .bib resource currently omits Content-Type; its parser validates the body.
        read=lambda fetch: _jpm(fetch.get(JPM_BIB, BIB_MIME)),
    ),
    "aqr": Source(
        "AQR", AQR_JOURNAL, AQR_JOURNAL, "Journal Article에 실린 기명 연구",
        read=lambda fetch: _aqr(fetch.get(AQR_JOURNAL), AQR_JOURNAL),
    ),
    "oxford": Source(
        "Oxford-Man Institute", OXFORD, OXFORD, "연구소 논문 목록에 저자와 원문이 있는 자료",
        read=lambda fetch: _oxford(fetch.get(OXFORD)),
    ),
    "two-sigma": Source(
        "Two Sigma · Markets & Economy", "https://www.twosigma.com/topic/markets-economy/", TS_MARKETS,
        "Markets & Economy에 실린 글 중 연구 원문을 제공하는 자료",
        read=lambda fetch: _two_sigma(fetch.get(TS_MARKETS, RSS_MIME)), detail=two_sigma_paper,
    ),
    "two-sigma-data": Source(
        "Two Sigma · Data Science", "https://www.twosigma.com/topic/data-science/", TS_DATA,
        "데이터 과학 발행 목록 중 투자 연구 원문을 제공하는 글",
        read=lambda fetch: _two_sigma(fetch.get(TS_DATA, RSS_MIME)), detail=two_sigma_paper,
    ),
    "man": Source(
        "Man Group · Systematic research", MAN_URL, MAN_URL,
        "리스크 패리티·시스템 운용·기술과 AI·추세추종 글 중 저자·도표·원문을 갖춘 연구",
        read=lambda fetch: _man(fetch.get(MAN_URL)),
        detail=lambda row, fetch: article_paper(row, fetch, man=True),
    ),
    "aqr-white-papers": Source(
        "AQR White Papers", AQR_WHITE, AQR_WHITE,
        "백서 목록에 실린 기명 연구",
        read=lambda fetch: _aqr(fetch.get(AQR_WHITE), AQR_WHITE, category="/white-papers/"),
    ),
    "aqr-alternative-thinking": Source(
        "AQR · Alternative Thinking", AQR_ALTERNATIVE, AQR_ALTERNATIVE_LIST,
        "Alternative Thinking의 자산배분·팩터·시장 국면 연구와 AQR 보고서 PDF",
        read=lambda fetch: _aqr(fetch.get(AQR_ALTERNATIVE_LIST), AQR_ALTERNATIVE_LIST,
                              category="/alternative-thinking/"),
        detail=aqr_alternative_paper,
    ),
    "bridgewater-aia": Source(
        "Bridgewater · AIA Labs", "https://www.bridgewater.com/aia-labs", BW_AIA,
        "AIA Labs가 공개한 기명 AI 연구 중 시장·경제·투자를 다룬 글",
        read=lambda fetch: _aia(fetch.get(BW_AIA, RSS_MIME)),
        detail=named_page,
    ),
    "bridgewater-ai-research": Source(
        "Bridgewater · Artificial Intelligence 연구", BRIDGE_AI, BRIDGE_AI,
        "Research & Insights의 Artificial Intelligence 탭에서 저자·발행일·공개 보고서 PDF가 있는 연구",
        read=lambda fetch: _bridgewater_topic(fetch.get(BRIDGE_AI), BRIDGE_AI),
        detail=bridgewater_topic_paper,
    ),
    "deshaw-library": Source(
        "D. E. Shaw · Library", DES_LIBRARY, DES_LIBRARY,
        "자료실 중 Market Insights·Market Briefing 연구 보고서",
        read=lambda fetch: _deshaw(fetch.get(DES_LIBRARY)), detail=deshaw_paper, revision=2,
    ),
    "research-affiliates": Source(
        "Syzygy Asset Management (구 Research Affiliates) · Insights", RA_INSIGHTS, RA_INSIGHTS,
        "학술지 게재 논문과 팩터·자산배분·퀀트 방법론을 다룬 기명 연구 글",
        read=lambda fetch: _research_affiliates(fetch.get(RA_INSIGHTS)),
        detail=research_affiliates_paper, hosts=(RA_MEDIA,),
    ),
    "robeco-quant": Source(
        "Robeco · Quantitative research", ROBECO_QUANT, ROBECO_QUANT,
        "퀀트 연구 주제 페이지에 실린 연구원 기명 연구",
        read=lambda fetch: _robeco(fetch.get(ROBECO_QUANT)), detail=robeco_paper,
    ),
    "robeco-quant-insights": Source(
        "Robeco · Quantitative Investing Insights", ROBECO_QUANT_INSIGHTS, ROBECO_QUANT_INSIGHTS,
        "Insights의 Quantitative Investing 주제에서 퀀트 연구진이 쓴 도표·논문·보고서가 있는 글",
        read=lambda fetch: _robeco(fetch.get(ROBECO_QUANT_INSIGHTS), insights=True),
        detail=lambda row, fetch: robeco_paper(row, fetch, insights=True),
    ),
    "gmo-white-papers": Source(
        "GMO · White Papers", GMO_LIBRARY, GMO_SITEMAP,
        "연구 자료실의 기명 백서(7년 자산군 전망 제외)",
        read=lambda fetch: _gmo(fetch.xml(GMO_SITEMAP)), detail=gmo_paper,
    ),
    "graham-quant": Source(
        "Graham Capital · Quantitative research", "https://www.grahamcapital.com/quant-post/", GRAHAM_FEED,
        "퀀트 연구팀의 기명 연구 글(추천 도서 목록 제외)",
        read=lambda fetch: _graham(fetch.get(GRAHAM_FEED, RSS_MIME)), detail=graham_paper,
    ),
    "ftse-russell-research": Source(
        "FTSE Russell · Research", FTSE_PAGE, FTSE_SEARCH,
        "지수·팩터·자산배분을 다룬 기명 응용 연구(차트북·정기 노트·설문·상품 소개 제외)",
        read=lambda fetch: _ftse(fetch.json(FTSE_SEARCH)), detail=ftse_paper,
    ),
    "aqr-working": Source(
        "AQR Working Papers", AQR_WORKING, AQR_WORKING,
        "기명 워킹페이퍼 중 금융 머신러닝·투자 팩터·포트폴리오 연구",
        read=lambda fetch: _aqr(fetch.get(AQR_WORKING), AQR_WORKING, working=True), revision=2,
    ),
}
