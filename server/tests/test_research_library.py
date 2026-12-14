"""A publication appearing in a trusted list is a different event from the first import."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.routers.research import get_reading_library
from datastore import storage
from module import research_library as library
from module import research_library_quant as quant
from module import research_library_reference as reference
from module import research_library_sources as sources
from module import research_library_web as web


NOW = datetime(2026, 12, 4, 8, tzinfo=UTC)
DELIVERED = {"enabled": True, "subscriptions": 1, "sent": 1, "failed": 0, "disabled": 0}


def article(suffix, issued="2026-12-04", **extra):
    return {
        "title": "Portfolio study " + suffix, "authors": "A. Writer",
        "issued": issued, "url": "https://example.org/" + suffix, **extra,
    }


@pytest.fixture
def shelf(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    return {key: [] for key in sources.SOURCES}


def scan(listings, *, day=0, detail=lambda _, row: row, push=None):
    def read(key):
        response = listings[key]
        if isinstance(response, Exception):
            raise response
        return response

    def no_push(*_args, **_kwargs):
        pytest.fail("unexpected historical or duplicate notification")

    return library.refresh(now=NOW + timedelta(days=day), read_listing=read, read_paper=detail, dispatch=push or no_push)


def test_catalog_is_readable_before_first_poll(shelf):
    view = get_reading_library()
    assert len(view["papers"]) == len({p["slug"] for p in view["papers"]}) == 17
    assert all(p["pdf"].startswith("https://") and all(n["page"] > 0 and n["text"] for n in p["notes"]) for p in view["papers"])
    assert {n["page"] for p in view["papers"] if p["slug"] == "jpm-factor-timing" for n in p["notes"]} == {90, 91, 92}
    assert view["arrivals"] == [] and all(not s["last_success"] for s in view["sources"])


def test_bootstrap_duplicates_backfills_and_real_new_item(shelf):
    existing = article("first")
    shelf["aqr"] = [existing]
    bootstrap = scan(shelf)
    assert bootstrap["added"] == 1 and bootstrap["push"] is None
    status = next(src for src in library.view()["sources"] if src["id"] == "aqr")
    assert status["listed_count"] == status["registered_count"] == 1
    assert status["latest_issue"] == "2026-12-04"
    duplicate = {**existing, "url": library.catalog()[0]["url"]}
    new = article("new", pdf="https://arxiv.org/pdf/2601.00001")
    old = article("backfill", issued="2018")
    shelf["aqr"] = [existing, duplicate, old, new]
    shelf["oxford"] = [{**new, "url": "https://arxiv.org/abs/2601.00001v1"}]
    sent = []

    def send(events, **routing):
        sent.extend(events)
        assert len(library.view()["arrivals"]) == 3
        assert routing["digest_url"] == "/research/library?section=new"
        return DELIVERED

    result = scan(shelf, push=send)
    assert result["added"] == 2 and result["pending"] == 0
    assert [event["title"] for event in sent] == [new["title"]]
    assert sent[0]["link"].endswith("?paper=" + sources.entry_id(new["url"]))
    assert scan(shelf)["added"] == 0


def test_partial_listing_failure_and_detail_retry_after_rollover(shelf):
    shelf["man"] = ValueError("layout")
    assert scan(shelf)["source_errors"] == {"man": "ValueError"}
    shelf["man"] = [article("old-man", issued="2015")]
    assert scan(shelf)["added"] == 0
    shelf["two-sigma"] = [article("delayed", issued="2025")]

    def fail_detail(*_args):
        raise TimeoutError()

    assert scan(shelf, detail=fail_detail)["source_errors"] == {"two-sigma": "원문 링크 재확인 중"}
    shelf["two-sigma"] = []
    recovered = scan(shelf, day=1)
    assert recovered["ok"] and recovered["added"] == 1
    assert library.view()["arrivals"][0]["title"] == "Portfolio study delayed"


def test_history_upgrade_imports_two_recent_papers_and_alerts_only_on_new_publication(shelf):
    date = NOW.isoformat(timespec="seconds")
    older = [
        article("this-week", issued="2026-12-04"), article("last-month", issued="2026-11-01"),
        article("the-month-before", issued="2026-10-04"), article("out-of-window", issued="2025-11-04"),
    ]
    state = library.load()
    state["sources"]["aqr"] = {
        "baseline": date, "seen": [sources.entry_id(row["url"]) for row in older], "recent_imported": True,
    }
    storage.write_json(state, library.STATE_FILE)
    shelf["aqr"] = [*older, article("genuinely-new", issued="2026-12-05")]
    events = []

    def send(rows, **kwargs):
        events.extend(rows)
        return DELIVERED

    result = scan(shelf, day=1, push=send)
    rows = library.view()["arrivals"]
    assert result["added"] == 3
    assert [r["issued"] for r in rows if r["backfilled"]] == ["2026-12-04", "2026-11-01"]
    assert len(events) == 1 and events[0]["title"].endswith("genuinely-new")
    assert scan(shelf, day=2)["added"] == 0


def test_coverage_revision_makes_progress_on_undated_archives_without_alerting(shelf):
    key = "deshaw-library"
    recent = article("latest", issued="", _listing_date_hint="2026")
    old = [article(f"archive-{number}", issued="", _listing_date_hint="2020") for number in range(10)]
    shelf[key] = [*old, recent]
    state = library.load()
    state["sources"][key] = {
        "baseline": "2026-11-01", "listing": sources.SOURCES[key].listing, "revision": 1,
        "history_imported": True, "seen": [sources.entry_id(row["url"]) for row in shelf[key]],
    }
    storage.write_json(state, library.STATE_FILE)

    def detail(_, row):
        assert "_listing_date_hint" not in row
        return {**row, "issued": "2026-12-01" if row["url"] == recent["url"] else "2020-12-01"}

    assert scan(shelf, detail=detail)["added"] == 1
    assert [r["issued"] for r in library.view()["arrivals"]] == ["2026-12-01"]
    assert library.load()["sources"][key]["revision"] == 2
    assert scan(shelf, day=1, detail=detail)["added"] == 0


def test_reference_shelf_is_silent_and_shows_only_investment_research(shelf):
    scan(shelf)
    stored = [
        article("factor", title="A Sparsity Test of the Factor Loading Matrix"),
        article("bond-stock", title="The Real Channel for Nominal Bond\u2010Stock Puzzles"),
        article("corporate", title="The Horizon of Investors' Information and Corporate Investment"),
        article("household", title="Inflation Expectations, AI Advice, and Household Spending"),
        article("macro-ai", title="Artificial Intelligence and the U.S. Economy: Current Evidence"),
        article("llm", title="Large Language Models and Stock Returns"),
    ]
    shelf["rfs"] = stored
    result = scan(shelf, day=1)  # dispatch would fail the test: reference arrivals never alert
    assert result["pending"] == 0
    view = library.view()
    assert {r["title"] for r in view["arrivals"]} == {
        "A Sparsity Test of the Factor Loading Matrix", "The Real Channel for Nominal Bond\u2010Stock Puzzles",
        "Large Language Models and Stock Returns",
    }
    assert {r["shelf"] for r in view["arrivals"]} == {"reference"}
    assert next(s for s in view["sources"] if s["id"] == "rfs")["registered_count"] == 3
    assert {s["shelf"] for s in view["sources"]} == {"institution", "reference"}


def test_rules_hide_stored_items_without_deleting_them(shelf):
    state = library.load()
    off = {**article("off"), "title": "Climate Risk Disclosure and Risk Sharing", "id": "off", "source": "rfs",
           "added": NOW.isoformat(), "backfilled": True}
    gone = {**article("gone"), "id": "gone", "source": "retired-source", "added": NOW.isoformat()}
    state["arrivals"].update(off=off, gone=gone)
    storage.write_json(state, library.STATE_FILE)
    assert library.view()["arrivals"] == []
    assert set(library.load()["arrivals"]) == {"off", "gone"}


def test_catalog_marks_each_paper_with_its_shelf_and_standing():
    papers = library.catalog()
    assert {p["shelf"] for p in papers} == {"institution", "reference"}
    assert all(p["standing"] for p in papers)
    assert {p["slug"] for p in papers if p["shelf"] == "institution"} >= {
        "two-sigma-market-regimes", "jpm-factor-timing", "deep-hedging", "aqr-volatility-surfaces",
    }


def test_robots_rules_follow_rfc9309():
    text = "User-agent: *\nDisallow: /private\nAllow: /private/ok\nDisallow: /*.pdf$\n"
    assert not sources.robots_allows(text, "/private/x") and sources.robots_allows(text, "/private/ok/1")
    assert not sources.robots_allows(text, "/a/x.pdf") and sources.robots_allows(text, "/a/x.pdf?view=1")
    own = text + "\nUser-agent: ResearchRadar/1.0\nDisallow: /blocked\n"
    assert sources.robots_allows(own, "/private/x") and not sources.robots_allows(own, "/blocked/1")
    assert sources.robots_allows("", "/anything")


def test_fetch_checks_robots_before_the_request(monkeypatch):
    calls = []

    def raw(url, **kwargs):
        calls.append(url)
        if url.endswith("/robots.txt"):
            return b"User-agent: *\nDisallow: /research/private\n", {}
        return b"ok", {}

    monkeypatch.setattr(web, "_fetch_raw", raw)
    monkeypatch.setattr(web, "_ROBOTS", {})
    host = {"www.example.org"}
    assert sources.fetch_public("https://www.example.org/research/open", allowed_hosts=host, mime_types={"text/html"})[0] == b"ok"
    with pytest.raises(sources.RobotsDisallowed):
        sources.fetch_public("https://www.example.org/research/private/1", allowed_hosts=host, mime_types={"text/html"})
    assert calls == ["https://www.example.org/robots.txt", "https://www.example.org/research/open"]


def test_durable_failed_delivery_then_retry_or_expiry(shelf):
    scan(shelf)
    shelf["aqr"] = [article("fresh")]
    failed = lambda *_, **__: {**DELIVERED, "failed": 1, "sent": 0}
    assert scan(shelf, push=failed)["pending"] == 1
    assert scan(shelf, day=1, push=lambda *_, **__: DELIVERED)["pending"] == 0
    shelf["aqr"].append(article("expires", issued="2026-12-05"))
    assert scan(shelf, day=1, push=failed)["pending"] == 1
    assert scan(shelf, day=4)["pending"] == 0
    assert len(library.view()["arrivals"]) == 2


def test_scholarly_sources_need_investment_context_and_real_urls():
    good = "Optimal execution in an equity market"
    bib = (f"@article{{a, title={{{good}}}, year={{2025}}, url={{https://example.org/a}}}}\n"
           "@article{b, title={Execution traces for program repair}, year={2025}, url={https://example.org/b}}\n"
           "@article{c, title={Trading social welfare for incentive compatibility}, year={2025}, url={https://example.org/c}}")
    assert [r["title"] for r in quant._jpm(bib.encode())] == [good]
    assert sources._link(None, "https://example.org/") == ""
    assert sources.identity("https://arxiv.org/abs/2401.00001v1") == sources.identity("https://arxiv.org/pdf/2401.00001.pdf")
    assert sources.entry_id("https://www.aqr.com/Insights/Research/Q/") == sources.entry_id("https://aqr.com/insights/research/q")


def test_pdf_link_requires_an_original_in_the_article(monkeypatch):
    row = {**article("example"), "url": "https://www.man.com/insights/factor-risk"}
    html = """
    <main><div id="article-authors"><a><span class="fw-600">Researcher</span></a></div>
      <h3 class="chart-header">Figure 1</h3>
      <a href="/legal.pdf">Terms</a><a aria-label="Open article as PDF" href="/documents/download/paper.pdf?type=view"></a>
    </main>"""
    monkeypatch.setattr(web, "fetch_public", lambda *_, **__: (html.encode(), row["url"]))
    enriched = sources.paper_from_article("man", row)
    assert enriched["pdf"].endswith("paper.pdf?type=view") and enriched["authors"] == "Researcher"
    monkeypatch.setattr(web, "fetch_public", lambda *_, **__: (b'<main><a href="/file.pdf">Terms</a></main>', row["url"]))
    assert sources.paper_from_article("two-sigma", {"url": "https://www.twosigma.com/articles/test/"}) is None


def test_journal_and_publisher_families_are_bound_to_verified_sources(monkeypatch):
    work = {
        "type": "journal-article", "DOI": "10.1093/jjfinec/nbag027", "ISSN": ["1479-8409"],
        "title": ["Short-Term VIX Futures"], "author": [{"given": "A.", "family": "Writer"}],
        "published-online": {"date-parts": [[2026, 11, 10]]},
    }
    raw = json.dumps({"message": {"items": [work, {**work, "ISSN": ["0000-0000"]}]}}).encode()
    rows = reference._journal(raw, "jfec")
    assert [(row["title"], row["issued"]) for row in rows] == [("Short-Term VIX Futures", "2026-11-10")]

    listing = {"results": [{"title": "Return Prediction at the Portfolio Level", "url": "/papers/w12345",
                            "type": "working_paper", "displaydate": "December 2026",
                            "authors": ['<a href="/people/a">A. Writer</a>']}]}
    row = reference._nber_listing(listing)[0]
    page = b"""<meta name="citation_doi" content="10.3386/w12345">
      <meta name="citation_publication_date" content="2026/12/01">
      <meta name="citation_pdf_url" content="https://www.nber.org/system/files/working_papers/w12345/w12345.pdf">"""
    monkeypatch.setattr(web, "fetch_public", lambda *a, **kw: (page, {}))
    enriched = sources.paper_from_article("nber", row)
    assert enriched["url"] == "https://www.nber.org/papers/w12345"
    assert enriched["issued"] == "2026-12-01" and enriched["pdf"].endswith("/w12345.pdf")


def test_library_poll_has_own_scheduled_event_and_write_grant():
    template = (Path(__file__).parents[2] / "infra/template.yaml").read_text()
    assert template.count("/app/research_library.json") == 2
    assert 'Input: \'{"collection":"reading-library"}\'' in template
    assert 'Input: \'{"collection":"reading-library-analysis"}\'' in template
    assert "cron(36 0,6,12,18 * * ? *)" in template
    assert "RESEARCH_PUSH_SOURCE: library" in template


def test_subscription_worker_can_only_publish_library_receipts():
    template = (Path(__file__).parents[2] / "infra/template.yaml").read_text()
    policy = template.split("  MarketDeskLibraryCodexAccess:", 1)[1].split("\n\n  ", 1)[0]
    assert "Roles: [!Ref MarketDeskPublisherRole]" in policy
    writes = policy.split("Action: s3:PutObject", 1)[1]
    assert "app/research_analysis/library/codex/results/*" in writes
    assert "request.json" not in writes and "s3:*" not in policy
