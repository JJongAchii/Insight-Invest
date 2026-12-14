"""The new shelf exposes only reviewed, source-linked analysis."""

import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from datastore import storage
from module import research_analysis as draft_model, research_library as library, research_review
from module import research_library_analysis as reader
from module import research_library_codex as codex
from module import research_library_text as source

NOW = datetime(2026, 12, 4, 8, tzinfo=UTC)
PAPER_ID = "d" * 64
METHOD = "The authors compare a baseline allocation with an alternative allocation using simulated monthly returns."
RESULT = "The alternative allocation shows lower dispersion under the simulations specified in the study."


@pytest.fixture
def arrival(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.setenv("RADAR_ANALYSIS_ENABLED", "true")
    monkeypatch.setenv("RADAR_ANALYSIS_MONTHLY_BUDGET_USD", "0.90")
    row = {
        "id": PAPER_ID,
        "source": "aqr",
        "title": "Portfolio allocation simulations",
        "url": "https://www.aqr.com/example",
        "added": NOW.isoformat(),
        "authors": "Author",
        "issued": "2026-12-04",
    }
    state = library.load()
    state["arrivals"][PAPER_ID] = row
    storage.write_json(state, library.STATE_FILE)
    return row


def pdf(row):
    return source.Extract(row["url"] + ".pdf", "pdf_excerpt", {"2": METHOD, "7": RESULT}, 12)


def fake_draft():
    return {
        **dict.fromkeys(draft_model.FIELDS),
        "title_ko": "포트폴리오 배분 모의실험",
        "reviewer_note": "",
        "content_kind": "research",
        "quant_relevant": True,
        "substantive": True,
        "method_data": {
            "evidence_ids": [0],
            "text_ko": "월별 모의 수익률로 기준 배분과 대안 배분을 비교한다.",
        },
        "finding": {
            "evidence_ids": [1],
            "text_ko": "해당 모의실험에서 대안 배분의 분산도가 낮았다.",
        },
    }


def test_independent_review_releases_only_supported_notes_with_page_links(arrival):
    calls = []

    def provider(request, _key, **_kwargs):
        stage = request["text"]["format"]["name"]
        calls.append(stage)
        assert request["store"] is False
        assert request["model"] == "gpt-6-luna" and request["service_tier"] == "default"
        ledger = storage.read_json("research_analysis/budget-2026-12.json")
        assert ledger["reserved_nanousd"] > 1_000_000
        if stage == "research_reading_brief":
            reply = fake_draft()
        else:
            data = json.loads(request["input"])
            assert data["point_evidence_ids"] == {"method_data": [0], "finding": [1]}
            reply = {}
            for name in research_review.FIELDS:
                applicable = data["draft"][name] not in (None, "")
                reply[name] = {
                    "status": "supported" if applicable else "not_applicable",
                    "evidence_ids": data["point_evidence_ids"].get(name, [0]) if applicable else [],
                    "reason_ko": "원문에 명시" if applicable else "",
                }
            reply["finding"]["status"] = "unsupported"
        return reply, {"input_tokens": 100, "output_tokens": 200}

    assert reader.run(now=NOW, load_document=pdf, call=provider)["status"] == "review_pending"
    unpublished = library.view()["arrivals"][0]
    assert "analysis" not in unpublished and "_analysis_attempt" not in unpublished
    assert reader.run(now=NOW + timedelta(minutes=10), call=provider)["status"] == "partial"
    row = library.view()["arrivals"][0]
    assert row["analysis"]["points"] == {
        "method_data": {"text": fake_draft()["method_data"]["text_ko"], "pages": [2]},
    }
    assert row["analysis"]["sampled_pages"] == 2 and row["analysis"]["page_count"] == 12
    assert row["analysis"]["url"] == arrival["url"] + ".pdf"
    assert reader.run(now=NOW + timedelta(minutes=20), call=provider)["status"] == "idle"
    assert calls == ["research_reading_brief", "research_source_review"]


def test_exhausted_budget_does_not_call_provider_or_hide_original(arrival, monkeypatch):
    monkeypatch.setenv("RADAR_ANALYSIS_MONTHLY_BUDGET_USD", "0.90")
    path = "research_analysis/budget-2026-12.json"
    storage.write_json({"reserved_nanousd": 900_000_000}, path)

    def no_model(*_args, **_kwargs):
        pytest.fail("should not bypass the existing production cap")

    assert reader.run(now=NOW, load_document=pdf, call=no_model)["status"] == "budget_wait"
    assert storage.read_json(path) == {"reserved_nanousd": 900_000_000}
    assert library.view()["arrivals"][0]["url"] == arrival["url"]


def test_billing_rejections_keep_paper_queued_and_preserve_budget(arrival):
    calls = 0

    def refused(*_args, **_kwargs):
        nonlocal calls
        calls += 1
        request = httpx.Request("POST", "https://api.openai.com/v1/responses")
        response = httpx.Response(
            429, request=request, json={"error": {"code": "billing_not_active"}}
        )
        response.raise_for_status()

    for hours in range(4):
        result = reader.run(now=NOW + timedelta(hours=hours), load_document=pdf, call=refused)
        assert (
            result["status"] == "billing_wait" and result["provider_code"] == "billing_not_active"
        )
    result = reader.run(now=NOW + timedelta(hours=3, minutes=10), call=refused)
    assert calls == 4 and result["status"] == "billing_wait"
    assert storage.read_json("research_analysis/budget-2026-12.json")["reserved_nanousd"] == 0
    assert library.view()["arrivals"][0]["url"] == arrival["url"]


def test_credit_rejection_queues_both_stages_and_reuses_receipts(arrival):
    attempted = []

    def credit_error(request, *_args, **_kwargs):
        attempted.append(request["text"]["format"]["name"])
        httpx.Response(
            429,
            request=httpx.Request("POST", "https://api.openai.com/v1/responses"),
            json={"error": {"type": "billing_not_active"}},
        ).raise_for_status()

    def complete_stage(output):
        task = storage.read_json(codex.REQUEST)
        storage.write_json(
            {
                "version": 1,
                "id": task["id"],
                "state": "complete",
                "output": output,
                "model": "gpt-6.1-sol",
            },
            codex.RESULTS + task["id"] + ".json",
        )

    def tick(minutes=0):
        return reader.run(
            now=NOW + timedelta(minutes=minutes),
            load_document=pdf,
            call=credit_error,
            use_subscription=True,
        )["status"]

    assert tick() == "subscription_pending"
    first = storage.read_json(codex.REQUEST)
    assert first["stage"] == "draft"
    assert tick(1) == "subscription_pending" and storage.read_json(codex.REQUEST) == first
    complete_stage(fake_draft())
    assert tick(2) == "review_pending"
    assert tick(3) == "subscription_pending"
    task = storage.read_json(codex.REQUEST)
    assert task["stage"] == "review" and task["id"] != first["id"]
    draft = json.loads(task["input"])["draft"]
    complete_stage(
        {
            key: {
                "status": "supported" if draft[key] not in (None, "") else "not_applicable",
                "reason_ko": "원문에 명시" if draft[key] not in (None, "") else "",
                "evidence_ids": [int(key == "finding")] if draft[key] not in (None, "") else [],
            }
            for key in research_review.FIELDS
        }
    )
    assert tick(4) == "ready"
    note = library.view()["arrivals"][0]["analysis"]
    assert note["draft_backend"] == note["review_backend"] == "subscription"
    assert attempted == ["research_reading_brief"]


def test_ambiguous_paid_call_cannot_switch_to_subscription(arrival, monkeypatch):
    def timeout(*_args, **_kwargs):
        raise httpx.ReadTimeout("response lost after request")

    args = {"load_document": pdf, "call": timeout, "use_subscription": True}
    assert reader.run(now=NOW, **args)["status"] == "api_result_unknown"
    monkeypatch.delenv("OPENAI_API_KEY")
    assert reader.run(now=NOW + timedelta(hours=2), **args)["status"] == "idle"
    assert not storage.exists(codex.REQUEST)


def test_missing_api_key_uses_subscription_without_a_reservation(arrival, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY")
    assert (
        reader.run(now=NOW, load_document=pdf, use_subscription=True)["status"]
        == "subscription_pending"
    )
    assert storage.exists(codex.REQUEST)
    assert not storage.exists("research_analysis/budget-2026-12.json")


def test_abstract_is_read_from_confirmed_doi_metadata(monkeypatch):
    url = "https://doi.org/10.1093/rfs/hhag102"

    def fetch(target, **options):
        assert target == "https://api.crossref.org/works/10.1093/rfs/hhag102"
        assert options["allowed_hosts"] == {"api.crossref.org"}
        return (
            json.dumps(
                {
                    "message": {
                        "DOI": "10.1093/rfs/hhag102",
                        "abstract": (
                            "<jats:title>Abstract</jats:title><jats:p>"
                            + METHOD
                            + " "
                            + RESULT
                            + "</jats:p>"
                        ),
                    }
                }
            ).encode(),
            {},
        )

    monkeypatch.setattr(source.sources, "fetch_public", fetch)
    document = source.load({"url": url})
    assert document.scope == "abstract"
    assert document.pages == {"0": METHOD + " " + RESULT}
    assert document.page_count == 0 and document.url == url


def test_jpmam_text_reads_editorial_body_instead_of_related_article_tiles(monkeypatch):
    url = "https://am.jpmorgan.com/gb/en/asset-management/adv/insights/portfolio-insights/equity/example/"
    body = " ".join(f"Research sample {i} covers the effect of dispersion on momentum across markets."
                    for i in range(16))
    page = f'<div class="AMMEditorial_body"><p>{body}</p></div><article><p>Related item only</p></article>'
    monkeypatch.setattr(source.sources, "fetch_public", lambda *_args, **_kwargs: (page.encode(), {}))
    document = source.load({"url": url})
    assert document.scope == "page_text"
    assert document.text == body


def test_hidden_items_are_never_analyzed_and_institutions_go_first(arrival):
    state = library.load()
    state["arrivals"]["off"] = {**arrival, "id": "off", "source": "rfs", "title": "Corporate Investment and Disclosure",
                                "added": (NOW - timedelta(days=3)).isoformat()}
    state["arrivals"]["ref"] = {**arrival, "id": "ref", "source": "rfs", "title": "Factor Returns and Volatility",
                                "added": (NOW - timedelta(days=2)).isoformat()}
    storage.write_json(state, library.STATE_FILE)
    loaded = []

    def load_document(row):
        loaded.append(row["id"])
        return None

    for _ in range(3):
        reader.run(now=NOW, load_document=load_document, use_subscription=False)
    assert loaded == [PAPER_ID, "ref"]
    assert "analysis_status" not in library.load()["arrivals"]["off"]


def test_unreadable_items_are_tried_again_once_the_loader_improves(arrival, monkeypatch):
    loaded = []

    def load_document(row):
        loaded.append(row["id"])
        return None

    assert reader.run(now=NOW, load_document=load_document, use_subscription=False)["status"] == "source_unavailable"
    assert reader.run(now=NOW, load_document=load_document, use_subscription=False)["status"] == "idle"
    row = library.load()["arrivals"][PAPER_ID]
    assert row["_source_loader"] == source.VERSION
    assert all(not key.startswith("_") for key in library.view()["arrivals"][0])

    monkeypatch.setattr(source, "VERSION", source.VERSION + 1)
    reader.run(now=NOW, load_document=load_document, use_subscription=False)
    assert reader.run(now=NOW, load_document=load_document, use_subscription=False)["status"] == "idle"
    assert loaded == [PAPER_ID, PAPER_ID]

    # Items unreadable before the loader recorded its version count as the first version.
    state = library.load()
    state["arrivals"][PAPER_ID].pop("_source_loader")
    storage.write_json(state, library.STATE_FILE)
    reader.run(now=NOW, load_document=load_document, use_subscription=False)
    assert loaded == [PAPER_ID] * 3
