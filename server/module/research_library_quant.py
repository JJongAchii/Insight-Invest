"""Systematic managers and quant research groups that publish named research themselves."""

import re
from email.utils import parsedate_to_datetime
from urllib.parse import urlencode, urlsplit

from bs4 import BeautifulSoup

from module.research_library_topics import INVESTMENT_RESEARCH, JPM_FINANCE, NON_PAPERS, QUANT_METHODS
from module.research_library_web import RSS_MIME, Source, entry, iso_date, link

JPM_SITE = "https://www.jpmorganchase.com/about/technology/research/ai/ai-research-publications"
JPM_BIB = "https://www.jpmorganchase.com/content/dam/jpmorgan/air-publications/html/AIR-publications.bib"
MAN_QUERY = urlencode({"audience[field_flexible_topics:1540]": "field_flexible_topics:1540"})
MAN_URL = "https://www.man.com/insights?" + MAN_QUERY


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


def _aqr(raw, base, working=False):
    category = "/working-paper/" if working else "/journal-article/"
    cards = BeautifulSoup(raw, "html.parser").select(".search-list__item")
    rows = []
    for card in cards:
        a = card.select_one("h2 a[href]")
        if not a:
            continue
        title = a.get_text(" ", strip=True)
        url = link(a["href"], base)
        if urlsplit(url).hostname != "www.aqr.com" or f"/research{category}" not in url.lower():
            continue
        if NON_PAPERS.search(title) or (working and not INVESTMENT_RESEARCH.search(title)
                                        and not QUANT_METHODS.search(title)):
            continue
        date = card.select_one(".article__date")
        author = " · ".join(n.get_text(" ", strip=True) for n in card.select(".article__author a"))
        stamp = next(date.stripped_strings, "") if date else ""
        if title and author:
            rows.append(entry(title, url, author, iso_date(stamp), venue="AQR Working Paper" if working else ""))
    if not cards or not any(c.select_one("h2 a[href]") for c in cards):
        raise ValueError("AQR 논문 목록을 읽을 수 없음")
    return rows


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
        authors = item.findtext("{http://purl.org/dc/elements/1.1/}creator", "")
        date = item.findtext("pubDate")
        rows.append(entry(title, url, authors, parsedate_to_datetime(date).date().isoformat() if date else ""))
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
        url = link(a["href"], MAN_URL)
        if h and urlsplit(url).hostname == "www.man.com":
            title = h.get_text(" ", strip=True)
            if NON_PAPERS.search(title) or not (QUANT_METHODS.search(title) or JPM_FINANCE.search(title)):
                continue
            stamp = re.search(r"\b([A-Z][a-z]{2} 20\d\d)\b", a.get("aria-label", ""))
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
        authors = " · ".join(n.get_text(" ", strip=True) for n in body.select("#article-authors a .fw-600"))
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


BIB_MIME = {"", "text/plain", "application/x-bibtex", "application/octet-stream"}
AQR_JOURNAL = "https://www.aqr.com/Insights/Research/Journal-Article"
AQR_WORKING = "https://www.aqr.com/insights/research/working-paper"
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
        read=lambda fetch: _two_sigma(fetch.get(TS_MARKETS, RSS_MIME)), detail=article_paper,
    ),
    "two-sigma-data": Source(
        "Two Sigma · Data Science", "https://www.twosigma.com/topic/data-science/", TS_DATA,
        "데이터 과학 발행 목록 중 투자 연구 원문을 제공하는 글",
        read=lambda fetch: _two_sigma(fetch.get(TS_DATA, RSS_MIME)), detail=article_paper,
    ),
    "man": Source(
        "Man Group · 학술 협력", MAN_URL, MAN_URL,
        "학술 협력 자료 중 저자·도표·원문을 갖춘 시장 및 포트폴리오 연구",
        read=lambda fetch: _man(fetch.get(MAN_URL)),
        detail=lambda row, fetch: article_paper(row, fetch, man=True),
    ),
    "aqr-working": Source(
        "AQR Working Papers", AQR_WORKING, AQR_WORKING,
        "기명 워킹페이퍼 중 금융 머신러닝·투자 팩터·포트폴리오 연구",
        read=lambda fetch: _aqr(fetch.get(AQR_WORKING), AQR_WORKING, working=True),
    ),
}
