"""Shared fetching rules and page metadata for the research library's sources."""

import gzip
from datetime import UTC, datetime, timedelta
from xml.etree import ElementTree

import pytest
from bs4 import BeautifulSoup

from module import research_library as library
from module import research_library_sources as sources
from module import research_library_web as web

NOW = datetime(2026, 12, 4, 8, tzinfo=UTC)


@pytest.fixture
def robots(monkeypatch):
    calls = []
    texts = {}

    def raw(url, **kwargs):
        calls.append(url)
        if url.endswith("/robots.txt"):
            return texts.get(url.split("/")[2], "").encode(), {}
        return b"ok", {}

    monkeypatch.setattr(web, "_fetch_raw", raw)
    monkeypatch.setattr(web, "_ROBOTS", {})
    monkeypatch.setattr(web, "_LAST", {})
    return calls, texts


def test_crawl_delay_spaces_requests_to_one_host(robots, monkeypatch):
    calls, texts = robots
    texts["slow.example.org"] = "User-agent: *\nCrawl-delay: 10\nDisallow: /private\n"
    waits = []
    monkeypatch.setattr(web, "sleep", waits.append)
    fetch = web.Fetcher({"slow.example.org", "fast.example.org"})
    fetch.get("https://slow.example.org/a")
    fetch.get("https://slow.example.org/b")
    fetch.get("https://fast.example.org/c")
    assert len(waits) == 1 and 9 < waits[0] <= 10
    assert web.crawl_delay("User-agent: *\nCrawl-delay: 500\n") == web.MAX_CRAWL_DELAY
    assert web.crawl_delay("") == web.MIN_INTERVAL
    with pytest.raises(web.RobotsDisallowed):
        fetch.get("https://slow.example.org/private/1")


def test_requests_past_the_run_budget_wait_for_the_next_run(robots, monkeypatch):
    calls, texts = robots
    texts["slow.example.org"] = "User-agent: *\nCrawl-delay: 20\n"
    fetch = web.Fetcher({"slow.example.org"})
    with web.time_budget(5):
        fetch.get("https://slow.example.org/a")
        with pytest.raises(web.Deferred):
            fetch.get("https://slow.example.org/b")
    assert calls[-1] == "https://slow.example.org/a"


def test_gzip_bodies_without_a_header_are_inflated(robots, monkeypatch):
    body = b'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://x.org/a</loc>' \
           b"<lastmod>2026-11-30</lastmod></url><url><loc>https://x.org/b</loc></url></urlset>"
    monkeypatch.setattr(web, "fetch_public", lambda *a, **k: (gzip.compress(body), {}))
    root = web.Fetcher({"x.org"}).xml("https://x.org/sitemap.xml")
    assert web.sitemap_entries(root) == [("https://x.org/a", "2026-11-30"), ("https://x.org/b", "")]
    index = ElementTree.fromstring('<sitemapindex><sitemap><loc>https://x.org/s1.xml</loc></sitemap></sitemapindex>')
    assert web.sitemap_entries(index) == [("https://x.org/s1.xml", "")]


def test_page_meta_reads_scholarly_tags_json_ld_and_open_graph():
    scholarly = BeautifulSoup("""<meta name="citation_title" content="Factor Timing">
      <meta name="citation_author" content="A. Writer"><meta name="citation_author" content="B. Writer">
      <meta name="citation_publication_date" content="2026/11/03">
      <meta name="citation_pdf_url" content="/files/ft.pdf"><meta name="citation_doi" content="10.1/abc">""", "html.parser")
    meta = web.page_meta(scholarly, "https://www.example.org/paper")
    assert meta["title"] == "Factor Timing" and meta["authors"] == "A. Writer · B. Writer"
    assert meta["issued"] == "2026-11-03" and meta["pdf"] == "https://www.example.org/files/ft.pdf"
    assert meta["doi"] == "10.1/abc"
    article = BeautifulSoup("""<meta property="og:title" content="Fallback">
      <script type="application/ld+json">{"@graph": [{"@type": "WebPage"}, {"@type": ["Article"],
       "headline": "Regimes in Rates", "datePublished": "2026-10-01T09:00:00Z",
       "author": [{"@type": "Person", "name": "C. Writer"}]}]}</script>""", "html.parser")
    meta = web.page_meta(article, "https://www.example.org/a")
    assert (meta["title"], meta["authors"], meta["issued"]) == ("Regimes in Rates", "C. Writer", "2026-10-01")
    assert [web.iso_date(t) for t in ("November 3, 2026", "Sept 3, 2026", "3 November 2026", "Nov 2026", "soon")] == [
        "2026-11-03", "2026-09-03", "2026-11-03", "2026-11", ""]


def test_page_text_is_read_when_an_article_has_no_pdf(monkeypatch):
    from module import research_library_text as text

    paragraph = "We estimate expected returns across asset classes using a long sample of prices. " * 4
    page = f"<main><h1>Title</h1>{''.join(f'<p>{paragraph}</p>' for _ in range(5))}</main>".encode()
    monkeypatch.setattr(text.sources, "fetch_public", lambda *a, **k: (page, {}))
    host = next(iter(sources.content_hosts() - {"api.crossref.org"}))
    document = text.load({"url": f"https://{host}/insights/article"})
    assert document.scope == "page_text" and len(document.pages["0"]) >= 800


def _scan(tmp_path, monkeypatch, listings, day=0, listing=None):
    monkeypatch.setenv("APP_DATA", str(tmp_path))

    def read(key):
        return listings.get(key, [])

    if listing:
        source = sources.SOURCES["aqr"]
        monkeypatch.setitem(sources.SOURCES, "aqr", web.Source(
            source.name, source.url, listing, source.scope, read=source.read))
    return library.refresh(now=NOW + timedelta(days=day), read_listing=read,
                           read_paper=lambda _, row: row, dispatch=lambda *a, **k: pytest.fail("no push expected"))


def row(n, issued="2026-12-01"):
    return {"title": f"Portfolio paper {n}", "authors": "A. Writer", "issued": issued,
            "url": f"https://www.aqr.com/insights/research/journal-article/p{n}"}


def test_a_new_listing_address_rebaselines_without_flooding(tmp_path, monkeypatch):
    _scan(tmp_path, monkeypatch, {"aqr": [row(1)]})
    catalogue = [row(n, f"2026-{10 + n % 2:02d}-0{n % 9 + 1}") for n in range(2, 30)]
    result = _scan(tmp_path, monkeypatch, {"aqr": catalogue}, day=1, listing="https://www.aqr.com/new-list")
    state = library.load()
    assert result["pending"] == 0 and result["added"] <= library.HISTORY_LIMIT
    assert state["sources"]["aqr"]["listing"] == "https://www.aqr.com/new-list"
    assert all(r["backfilled"] for r in state["arrivals"].values() if r["source"] == "aqr" and r["title"] != row(1)["title"])


def test_states_without_a_recorded_listing_rebaseline_once_when_named(tmp_path, monkeypatch):
    """A widened rule shows older items on the same list; they are not new publications."""
    monkeypatch.setattr(library, "RELISTED_BEFORE_RECORDING", frozenset({"aqr"}))
    _scan(tmp_path, monkeypatch, {"aqr": [row(1)]})
    state = library.load()
    state["sources"]["aqr"].pop("listing")
    library.storage.write_json(state, library.STATE_FILE)
    older = [row(n, "2025-01-10") for n in range(2, 12)]
    result = _scan(tmp_path, monkeypatch, {"aqr": [row(1), *older]}, day=1)
    assert result["added"] == 0 and library.load()["sources"]["aqr"]["listing"] == sources.SOURCES["aqr"].listing
    pushed = []
    library.refresh(now=NOW + timedelta(days=2), read_listing=lambda k: [row(1), *older, row(20, "2026-12-06")] if k == "aqr" else [],
                    read_paper=lambda _, r: r, dispatch=lambda events, **k: pushed.extend(events) or {})
    assert [e["title"] for e in pushed] == ["Portfolio paper 20"]


def test_deferred_items_retry_without_an_error(tmp_path, monkeypatch):
    _scan(tmp_path, monkeypatch, {})
    monkeypatch.setenv("APP_DATA", str(tmp_path))

    def later(_, r):
        raise web.Deferred(r["url"])

    library.refresh(now=NOW + timedelta(days=1), read_listing=lambda k: [row(3)] if k == "aqr" else [],
                    read_paper=later, dispatch=lambda *a, **k: {})
    saved = library.load()["sources"]["aqr"]
    assert saved["error"] is None and list(saved["retry"]) == [sources.entry_id(row(3)["url"])]


def test_a_trickling_publisher_cannot_hold_the_run_past_its_budget(tmp_path, monkeypatch):
    import threading

    monkeypatch.setenv("APP_DATA", str(tmp_path))
    monkeypatch.setattr(library, "SCAN_BUDGET_SECONDS", 0.2)
    monkeypatch.setattr(library, "SCAN_GRACE_SECONDS", 0.1)
    release = threading.Event()

    def read(key):
        if key == "oxford":
            release.wait(5)
        return [row(1)] if key == "aqr" else []

    try:
        result = library.refresh(now=NOW, read_listing=read, read_paper=lambda _, r: r, dispatch=lambda *a, **k: {})
    finally:
        release.set()
    state = library.load()
    assert result["source_errors"] == {"oxford": "응답 지연"} and result["added"] == 1
    assert state["sources"]["aqr"]["baseline"] and "baseline" not in state["sources"]["oxford"]


def _refresh(tmp_path, monkeypatch, listing, detail=lambda _, r: r, day=0):
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    pushed = []
    result = library.refresh(now=NOW + timedelta(days=day), read_listing=lambda k: listing if k == "aqr" else [],
                             read_paper=detail, dispatch=lambda events, **k: pushed.extend(events) or {})
    return result, pushed


def test_an_item_page_that_keeps_failing_is_given_up_after_a_day(tmp_path, monkeypatch):
    _refresh(tmp_path, monkeypatch, [row(1)])

    def broken(_, r):
        raise ValueError("layout")

    for day in range(1, library.RETRY_LIMIT + 1):
        _refresh(tmp_path, monkeypatch, [row(1), row(2, "2026-12-05")], broken, day=day)
    saved = library.load()["sources"]["aqr"]
    assert saved["retry"] == {} and saved["error"] is None
    assert sources.entry_id(row(2)["url"]) in saved["seen"]


def test_a_reorganised_list_or_an_undated_item_never_alerts(tmp_path, monkeypatch):
    _refresh(tmp_path, monkeypatch, [row(1)])
    reshuffled = [row(1)] + [row(n, "2026-12-05") for n in range(2, library.MASS_CHANGE + 3)]
    result, pushed = _refresh(tmp_path, monkeypatch, reshuffled, day=1)
    assert pushed == [] and result["added"] <= library.HISTORY_LIMIT
    result, pushed = _refresh(tmp_path, monkeypatch, [*reshuffled, row(99, "")], day=2)
    assert pushed == [] and result["added"] == 1
    assert library.load()["arrivals"][sources.entry_id(row(99)["url"])]["backfilled"]


def test_an_unreachable_robots_file_is_not_asked_again_for_every_item(robots, monkeypatch):
    calls, _ = robots

    def down(url, **kwargs):
        calls.append(url)
        raise TimeoutError("robots")

    monkeypatch.setattr(web, "_fetch_raw", down)
    fetch = web.Fetcher({"down.example.org"})
    for path in ("a", "b"):
        with pytest.raises((TimeoutError, ConnectionError)):
            fetch.get(f"https://down.example.org/{path}")
    assert calls == ["https://down.example.org/robots.txt"]


def test_a_thread_left_behind_by_a_finished_run_stops_early(robots):
    calls, _ = robots
    web.bind_deadline(web.monotonic() - 1)
    try:
        with pytest.raises(web.Deferred):
            web.Fetcher({"x.example.org"}).get("https://x.example.org/a")
    finally:
        web.bind_deadline(None)
    assert calls == []


def test_deutsche_bank_reports_are_read_through_their_viewer(monkeypatch):
    from module import research_library_text as text

    report = "https://www.dbresearch.com/PROD/IE-PROD/PROD0000000000660330/Long-Term_Asset_Return_Study%3A.pdf"
    viewer = "<script>var pdfUrl = '/PROD/IE-PROD/PROD0000000000660330.pdf?download=true&amp;directLoad=a~b/c=';</script>"
    asked = []

    def fetch(url, **kwargs):
        asked.append(url)
        if "PDFVIEWER" in url:
            assert kwargs["mime_types"] == {"text/html"}
            return viewer.encode(), {}
        raise AssertionError(url)

    monkeypatch.setattr(text.sources, "fetch_public", fetch)
    monkeypatch.setattr(text, "_pdf", lambda url: text.Extract(url, "pdf_excerpt", {"1": "x"}, 1))
    document = text.load({"url": report, "pdf": report})
    assert asked == [
        "https://www.dbresearch.com/PROD/IE-PROD/PDFVIEWER.calias?pdfViewerPdfUrl=PROD0000000000660330&rwnode=REPORT"]
    read = []
    monkeypatch.setattr(text, "_pdf", lambda url: read.append(url) or text.Extract(url, "pdf_excerpt", {"1": "x"}, 1))
    asked.clear()
    document = text.load({"url": report, "pdf": report})
    assert read == ["https://www.dbresearch.com/PROD/IE-PROD/PROD0000000000660330.pdf?download=true&directLoad=a~b/c="]
    assert document.url == report

    # A viewer that names another report's file is not followed.
    viewer = "<script>var pdfUrl = '/PROD/IE-PROD/PROD0000000000000001.pdf?download=true';</script>"
    monkeypatch.setattr(text, "_openalex_abstract", lambda row: None)
    assert text.load({"url": report, "pdf": report}) is None


def test_a_paper_without_publisher_text_uses_its_indexed_abstract(monkeypatch):
    import json

    from module import research_library_text as text

    words = ("We build an adaptive macro regime signal and use it to time equity exposure, "
             "reporting returns and drawdowns over a long sample of monthly data.").split()
    index = {}
    for position, word in enumerate(words * 3):
        index.setdefault(word, []).append(position)
    works = {"results": [
        {"id": "https://openalex.org/W1", "title": "Adaptive Macro Regimes for Dynamic Equity Allocation",
         "authorships": [{"author": {"display_name": "Someone Else"}}], "abstract_inverted_index": index},
        {"id": "https://openalex.org/W2", "title": "Adaptive macro regimes for dynamic equity allocation.",
         "authorships": [{"author": {"display_name": "J. Masturzo"}}], "abstract_inverted_index": index},
    ]}
    page = b"<main><h1>Adaptive Macro Regimes</h1><a href='https://journal.example/paper'>Read Paper</a></main>"
    asked = []

    def fetch(url, **kwargs):
        asked.append(url)
        if url.startswith("https://api.openalex.org/works?"):
            assert kwargs["allowed_hosts"] == {"api.openalex.org"}
            return json.dumps(works).encode(), {}
        return page, {}

    monkeypatch.setattr(text.sources, "fetch_public", fetch)
    row = {"url": "https://www.syzygyassetmanagement.com/insights/journal-papers/1108-adaptive-macro-regimes",
           "title": "Adaptive Macro Regimes for Dynamic Equity Allocation",
           "authors": "Jim Masturzo · Omid Shakernia · Alex Pickard"}
    document = text.load(row)
    assert document.scope == "index_abstract" and document.url == "https://openalex.org/W2"
    assert document.pages["0"].startswith("We build an adaptive macro regime signal")
    assert "title.search%3Aadaptive+macro+regimes+for+dynamic+equity+allocation" in asked[-1]

    # Without a named author there is nothing to match the indexed work against.
    asked.clear()
    assert text.load({**row, "authors": ""}) is None
    assert not any("openalex" in url for url in asked)
