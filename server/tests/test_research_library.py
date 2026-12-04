"""A publication appearing in a trusted list is a different event from the first import."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.routers.research import get_reading_library
from datastore import storage
from module import research_library as library
from module import research_library_sources as sources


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
    assert len(view["papers"]) == len({p["slug"] for p in view["papers"]}) == 7
    assert all(p["pdf"].startswith("https://") and all(n["page"] > 0 and n["text"] for n in p["notes"]) for p in view["papers"])
    assert {n["page"] for p in view["papers"] if p["slug"] == "jpm-factor-timing" for n in p["notes"]} == {90, 91, 92}
    assert view["arrivals"] == [] and all(not s["last_success"] for s in view["sources"])


def test_bootstrap_duplicates_backfills_and_real_new_item(shelf):
    existing = article("first")
    shelf["aqr"] = [existing]
    assert scan(shelf)["added"] == 0
    duplicate = {**existing, "url": library.catalog()[0]["url"]}
    new = article("new", pdf="https://arxiv.org/pdf/2601.00001")
    old = article("backfill", issued="2018")
    shelf["aqr"] = [existing, duplicate, old, new]
    shelf["oxford"] = [{**new, "url": "https://arxiv.org/abs/2601.00001v1"}]
    sent = []

    def send(events, **routing):
        sent.extend(events)
        assert len(library.view()["arrivals"]) == 2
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
    shelf["man"] = [article("old-man")]
    assert scan(shelf)["added"] == 0
    shelf["two-sigma"] = [article("delayed", issued="2025")]

    def fail_detail(*_args):
        raise TimeoutError()

    assert scan(shelf, detail=fail_detail)["source_errors"] == {"two-sigma": "원문 링크 재확인 중"}
    shelf["two-sigma"] = []
    recovered = scan(shelf, day=1)
    assert recovered["ok"] and recovered["added"] == 1
    assert library.view()["arrivals"][0]["title"] == "Portfolio study delayed"


def test_analysis_rollout_imports_only_recent_known_papers_silently(shelf):
    shelf["rfs"] = [article("this-week"), article("older", issued="2026-11-01")]
    scan(shelf)
    state = library.load()
    del state["sources"]["rfs"]["recent_imported"]  # State from the metadata-only release.
    storage.write_json(state, library.STATE_FILE)

    result = scan(shelf, day=1)

    assert result["added"] == 1 and result["push"] is None
    assert [p["title"] for p in library.view()["arrivals"]] == ["Portfolio study this-week"]
    assert scan(shelf, day=2)["added"] == 0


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
    assert [r["title"] for r in sources._jpm(bib.encode())] == [good]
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
    monkeypatch.setattr(sources, "fetch_public", lambda *_, **__: (html.encode(), row["url"]))
    enriched = sources.paper_from_article("man", row)
    assert enriched["pdf"].endswith("paper.pdf?type=view") and enriched["authors"] == "Researcher"
    monkeypatch.setattr(sources, "fetch_public", lambda *_, **__: (b'<main><a href="/file.pdf">Terms</a></main>', row["url"]))
    assert sources.paper_from_article("two-sigma", {"url": "https://www.twosigma.com/articles/test/"}) is None


def test_library_poll_has_own_scheduled_event_and_write_grant():
    template = (Path(__file__).parents[2] / "infra/template.yaml").read_text()
    assert template.count("/app/research_library.json") == 2
    assert 'Input: \'{"collection":"reading-library"}\'' in template
    assert 'Input: \'{"collection":"reading-library-analysis"}\'' in template
    assert "cron(36 0,6,12,18 * * ? *)" in template
    assert "RESEARCH_PUSH_SOURCE: library" in template


def test_subscription_worker_can_only_publish_library_receipts():
    template = (Path(__file__).parents[2] / "infra/template.yaml").read_text()
    policy = template.split("  MarketDeskLibraryCodexAccess:", 1)[1].split("  ApiRole:", 1)[0]
    assert "Roles: [!Ref MarketDeskPublisherRole]" in policy
    writes = policy.split("Action: s3:PutObject", 1)[1]
    assert "app/research_analysis/library/codex/results/*" in writes
    assert "request.json" not in writes and "s3:*" not in policy
