import io
import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from botocore.exceptions import ClientError

from module import institutions_analyst as analyst
from module import institutions_extraction as extraction
from module.institutions_projection import DOCUMENTS_KEY, TEXT_PREFIX

BUCKET = "insight-invest-datalake"
NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
PAGE = (
    "We remain overweight U.S. equities over the next 12 months. "
    "We expect the S&P 500 to end 2027 at 7,400. "
    "Korean exporters benefit from the AI build-out. "
    "Credit spreads look tight to us."
)  # sentences 0-3


class FakeS3:
    def __init__(self):
        self.objects: dict[str, bytes] = {}
        self.fail_get: dict[str, str] = {}

    def get_object(self, *, Bucket, Key):  # noqa: N803, ARG002
        if Key in self.fail_get:
            raise ClientError({"Error": {"Code": self.fail_get[Key]}}, "GetObject")
        if Key not in self.objects:
            raise ClientError(
                {"Error": {"Code": "NoSuchKey"}, "ResponseMetadata": {"HTTPStatusCode": 404}},
                "GetObject",
            )
        return {"Body": io.BytesIO(self.objects[Key])}

    def put_object(self, *, Bucket, Key, Body, **kwargs):  # noqa: N803, ARG002
        self.objects[Key] = Body if isinstance(Body, bytes) else Body.encode()
        return {}

    def json(self, key):
        return json.loads(self.objects[key])


def _item(n, **overrides):
    item = {
        "doc_id": f"{n:064x}",
        "series_id": "jpm-am-outlook-2027",
        "firm": "J.P. Morgan",
        "series_title": "Outlook 2027",
        "title": f"Document {n}",
        "format": "pdf",
        "is_data": False,
        "ai_use": "allowed",
        "text_status": "ok",
        "latest_sha": f"{n + 1000:064x}",
        "parser_version": "pypdf-6.18.0+1",
        "house_view": False,
        "first_seen_at": (NOW - timedelta(hours=n)).isoformat(timespec="seconds"),
    }
    item.update(overrides)
    return item


def _store(s3, items, *, pages=(PAGE,)):
    s3.objects[DOCUMENTS_KEY] = json.dumps(
        {"schema_version": 1, "generated_at": NOW.isoformat(), "documents": items}
    ).encode()
    for item in items:
        s3.objects[f"{TEXT_PREFIX}{item['latest_sha']}.json"] = json.dumps(
            {"status": "ok", "pages": list(pages), "parser_version": item["parser_version"]}
        ).encode()


def _documents(s3):
    return {d["doc_id"]: d for d in s3.json(DOCUMENTS_KEY)["documents"]}


RAW = {
    "summary_ko": [{"text_ko": "미국 주식 비중 확대를 유지한다.", "evidence_ids": [0]}],
    "views": [
        {
            "topic": "us_equities",
            "stance": "확대",
            "horizon": "tactical",
            "speaker": "house",
            "reason_ko": "이익 성장이 이어진다.",
            "evidence_ids": [0],
        },
        {
            "topic": "credit",
            "stance": "축소",
            "horizon": "tactical",
            "speaker": "guest",
            "reason_ko": "스프레드가 좁다.",
            "evidence_ids": [3],
        },
    ],
    "mentions": [{"topic": "ai_cycle", "evidence_ids": [2]}],
    "forecasts": [
        {
            "variable": "sp500_level",
            "period": "2027",
            "basis": "year_end",
            "value": 7400,
            "value_high": None,
            "unit": "index",
            "speaker": "house",
            "evidence_ids": [1],
        }
    ],
    "korea_mentions": [{"text_ko": "한국 기업이 수혜를 본다.", "evidence_ids": [2]}],
}
EXTRACT_USAGE = {"input_tokens": 1_000, "output_tokens": 500}  # 3,500,000 nanoUSD
REVIEW_USAGE = {"input_tokens": 200, "output_tokens": 50}  # 450,000 nanoUSD


class Model:
    """Fake extraction and review calls; records titles, payloads and the ledger at call time."""

    def __init__(self, s3, *, fail=None, review_fail=None, usage=None):
        self.s3 = s3
        self.fail = fail  # an exception for every extraction, or {title: exception}
        self.review_fail = review_fail
        self.usage = usage or EXTRACT_USAGE
        self.titles: list[str] = []
        self.payloads: list[dict] = []
        self.review_payloads: list[dict] = []
        self.reserved_at_call: list[int] = []
        self.timeouts: list[float] = []
        self.reviews = 0

    def _reserved(self):
        key = f"{analyst.LEDGER_PREFIX}budget-{NOW:%Y-%m}.json"
        return self.s3.json(key)["reserved_nanousd"] if key in self.s3.objects else 0

    def extract(self, payload, api_key, *, timeout):
        assert api_key == "test-key"
        self.timeouts.append(timeout)
        title = json.loads(payload["input"])["title"]
        self.titles.append(title)
        self.payloads.append(payload)
        self.reserved_at_call.append(self._reserved())
        failure = self.fail.get(title) if isinstance(self.fail, dict) else self.fail
        if failure is not None:
            raise failure
        return json.loads(json.dumps(RAW)), dict(self.usage)

    def review(self, payload, api_key, *, timeout):
        self.timeouts.append(timeout)
        self.reviews += 1
        self.review_payloads.append(json.loads(payload["input"]))
        if self.review_fail is not None:
            raise self.review_fail
        forecasts = iter(
            {field: forecast[field] for field in ("period", "basis", "speaker")}
            for forecast in RAW["forecasts"]
        )
        verdicts = [
            {
                "index": claim["index"],
                "supported": True,
                "forecast": next(forecasts) if claim["kind"] == "forecast" else None,
            }
            for claim in self.review_payloads[-1]["claims"]
        ]
        return {"verdicts": verdicts}, dict(REVIEW_USAGE)


def _http_error(status, error=None):
    request = httpx.Request("POST", extraction.RESPONSES_URL)
    content = json.dumps({"error": error}) if error else ""
    response = httpx.Response(status, request=request, content=content)
    return httpx.HTTPStatusError(f"HTTP {status}", request=request, response=response)


def _ledger(s3, now=NOW):
    return s3.json(f"{analyst.LEDGER_PREFIX}budget-{now:%Y-%m}.json")


@pytest.fixture(autouse=True)
def budget(monkeypatch):
    monkeypatch.setenv("INSTITUTIONS_ANALYSIS_MONTHLY_BUDGET_USD", "10.00")
    monkeypatch.setattr(analyst, "ACCEPTANCE_SAMPLE", ())


def _run(s3, model, *, now=NOW, remaining=280.0, api_key="test-key"):
    return analyst.run(
        s3=s3,
        bucket=BUCKET,
        now=now,
        remaining=lambda: remaining,
        api_key=api_key,
        extract_call=model.extract,
        review_call=model.review,
    )


def test_documents_that_may_not_or_cannot_be_read_never_reach_the_model():
    s3 = FakeS3()
    items = [
        _item(1, ai_use="metadata_only"),
        _item(2, is_data=True, format="csv"),
        _item(3, text_status="pending"),
        _item(4, text_status="failed"),
    ]
    _store(s3, items)
    model = Model(s3)

    _run(s3, model)

    assert model.titles == []
    statuses = [d["analysis_status"] for d in _documents(s3).values()]
    assert statuses == ["not_allowed", "not_applicable", "waiting_text", "no_text"]


def test_the_acceptance_sample_and_house_views_go_first(monkeypatch):
    s3 = FakeS3()
    items = [
        _item(1),  # newest, standard
        _item(2, house_view=True),
        _item(3, priority="flagship"),
        _item(4),  # standard, older than 1: the fifth, past the per-run cap
        _item(9),  # oldest, but in the sample
    ]
    _store(s3, items)
    monkeypatch.setattr(analyst, "ACCEPTANCE_SAMPLE", (items[4]["doc_id"],))
    model = Model(s3)

    summary = _run(s3, model)

    assert model.titles == ["Document 9", "Document 2", "Document 3", "Document 1"]
    assert summary["reason"] == "max_documents"
    assert _documents(s3)[items[3]["doc_id"]]["analysis_status"] == "pending"


def test_a_call_is_reserved_before_it_starts_and_the_cap_is_never_crossed(monkeypatch):
    s3 = FakeS3()
    _store(s3, [_item(1)])
    model = Model(
        s3,
        usage={
            **EXTRACT_USAGE,
            "cached_input_tokens": 200,
            "cache_write_30m_tokens": 300,
            "cache_write_12h_tokens": 100,
        },
    )

    summary = _run(s3, model)

    reservation = extraction.reservation_nanousd(model.payloads[0])
    assert model.reserved_at_call[0] >= reservation  # reserved and written before the call
    assert summary["reserved_nanousd"] == 3_535_000 + 450_000  # settled to the real cost
    ledger = s3.json(f"{analyst.LEDGER_PREFIX}budget-{NOW:%Y-%m}.json")
    assert ledger["reserved_nanousd"] == 3_985_000

    near_cap = FakeS3()
    _store(near_cap, [_item(1)])
    monkeypatch.setenv("INSTITUTIONS_ANALYSIS_MONTHLY_BUDGET_USD", "0.001")
    capped = Model(near_cap)

    summary = _run(near_cap, capped)

    assert capped.titles == []
    assert summary["reason"] == "monthly_budget_reached" and summary["waiting_budget"] == 1
    assert _documents(near_cap)[_item(1)["doc_id"]]["analysis_status"] == "waiting_budget"


def test_provider_errors_pause_analysis_for_an_hour():
    s3 = FakeS3()
    _store(s3, [_item(1)])
    request = httpx.Request("POST", extraction.RESPONSES_URL)
    error = httpx.HTTPStatusError(
        "server error", request=request, response=httpx.Response(500, request=request)
    )
    failing = Model(s3, fail=error)

    first = _run(s3, failing)
    later = Model(s3)
    second = _run(s3, later, now=NOW + timedelta(minutes=10))

    ledger = s3.json(f"{analyst.LEDGER_PREFIX}budget-{NOW:%Y-%m}.json")
    assert ledger["provider_pause_until"] == (NOW + timedelta(hours=1)).isoformat()
    assert first["reason"] == second["reason"] == "provider_paused"
    assert later.titles == []
    item = _documents(s3)[_item(1)["doc_id"]]
    assert item["analysis_status"] == "pending" and not item.get("analysis_attempts")


def test_a_failing_document_is_retried_then_held():
    s3 = FakeS3()
    _store(s3, [_item(1)])
    failing = Model(s3, fail=extraction.ExtractionError("response was not valid JSON"))
    doc_id = _item(1)["doc_id"]

    _run(s3, failing)
    after_one = _documents(s3)[doc_id]
    _run(s3, failing, now=NOW + timedelta(minutes=10))  # too early to retry
    _run(s3, failing, now=NOW + timedelta(minutes=31))
    _run(s3, failing, now=NOW + timedelta(minutes=62))
    held = _documents(s3)[doc_id]
    _run(s3, failing, now=NOW + timedelta(hours=5))

    assert after_one["analysis_status"] == "failed" and after_one["analysis_attempts"] == 1
    assert after_one["analysis_retry_at"] == (NOW + timedelta(minutes=30)).isoformat()
    assert "not valid JSON" in after_one["analysis_error"]
    assert held["analysis_status"] == "held" and held["analysis_attempts"] == 3
    assert len(failing.titles) == 3


def test_stale_analysis_is_redone_and_a_finished_one_is_never_paid_twice():
    s3 = FakeS3()
    old = _item(1, analysis_status="ok", analysis_key="older-prompt")
    crashed = _item(2)
    _store(s3, [old, crashed])
    # A run wrote this result file and died before updating the document list.
    s3.objects[f"{analyst.VIEWS_PREFIX}{crashed['latest_sha']}.json"] = json.dumps(
        {
            "key": analyst.analysis_key(crashed),
            "summary": [],
            "views": [],
            "mentions": [],
            "forecasts": [],
            "korea_mentions": [],
        }
    ).encode()
    model = Model(s3)

    summary = _run(s3, model)

    assert model.titles == ["Document 1"]
    assert summary["cached"] == 1 and summary["analyzed"] == 1
    documents = _documents(s3)
    assert documents[crashed["doc_id"]]["analysis_status"] == "ok"
    assert documents[old["doc_id"]]["analysis_key"] == analyst.analysis_key(old)


def test_no_call_starts_without_time_to_finish_it(monkeypatch):
    monkeypatch.setattr(extraction, "estimated_seconds", lambda payload: 100.0)
    s3 = FakeS3()
    _store(s3, [_item(1)])
    model = Model(s3)

    summary = _run(s3, model, remaining=205.0)

    assert model.titles == [] and summary["reason"] == "time"
    assert _documents(s3)[_item(1)["doc_id"]]["analysis_status"] == "pending"

    _run(s3, model, remaining=215.0)
    assert model.titles == ["Document 1"]


def test_each_call_waits_for_the_rest_of_the_run():
    s3 = FakeS3()
    _store(s3, [_item(1)])
    model = Model(s3)

    _run(s3, model, remaining=500.0)

    assert model.timeouts == [490.0, 490.0]


def test_without_codex_a_stage_too_long_for_this_run_waits_for_a_fresh_one(monkeypatch):
    monkeypatch.setattr(extraction, "estimated_seconds", lambda payload: 500.0)
    s3 = FakeS3()
    _store(s3, [_item(1)])
    model = Model(s3)

    late = _run(s3, model, remaining=700.0)
    assert model.titles == [] and late["reason"] == "time"

    _run(s3, model, remaining=800.0)
    assert model.timeouts == [790.0, 790.0]


def test_no_key_or_a_zero_budget_means_off(monkeypatch):
    s3 = FakeS3()
    _store(s3, [_item(1)])
    model = Model(s3)
    before = dict(s3.objects)

    no_key = _run(s3, model, api_key=None)
    monkeypatch.setenv("INSTITUTIONS_ANALYSIS_MONTHLY_BUDGET_USD", "0")
    zero = _run(s3, model)

    assert (no_key["reason"], zero["reason"]) == ("missing_api_key", "budget_disabled")
    assert no_key["enabled"] is zero["enabled"] is False
    assert model.titles == [] and s3.objects == before
    monkeypatch.setenv("INSTITUTIONS_ANALYSIS_MONTHLY_BUDGET_USD", "ten dollars")
    with pytest.raises(ValueError):
        analyst.budget_limit_nanousd()


def test_results_land_in_the_views_file_and_the_document_list():
    s3 = FakeS3()
    item = _item(1, house_view=True)
    _store(s3, [item])
    model = Model(s3)

    summary = _run(s3, model)

    result = s3.json(f"{analyst.VIEWS_PREFIX}{item['latest_sha']}.json")
    assert result["key"] == analyst.analysis_key(item)
    assert result["prompt_version"] == extraction.PROMPT_VERSION
    assert (result["scope"], result["pages"]) == ("full", [1, 1])
    assert [v["speaker"] for v in result["views"]] == ["house", "guest"]  # stored, shown later
    assert result["forecasts"][0]["value"] == 7400
    assert result["cost_nanousd"] == 3_950_000 and result["review"]["checked"] == 3
    listed = _documents(s3)[item["doc_id"]]
    assert listed["analysis_status"] == "ok" and listed["analysis_attempts"] == 0
    assert listed["topics"] == ["us_equities", "ai_cycle"]  # guest views do not count
    assert (listed["korea"], listed["view_count"], listed["forecast_count"]) == (True, 1, 1)
    assert summary["analyzed"] == 1 and model.reviews == 1


def test_a_timeout_counts_against_the_document_and_the_queue_moves_on():
    s3 = FakeS3()
    _store(s3, [_item(1), _item(2)])
    model = Model(s3, fail={"Document 1": httpx.ReadTimeout("no answer")})

    summary = _run(s3, model)

    documents = _documents(s3)
    slow = documents[_item(1)["doc_id"]]
    assert model.titles == ["Document 1", "Document 2"]
    assert (slow["analysis_status"], slow["analysis_attempts"]) == ("failed", 1)
    assert documents[_item(2)["doc_id"]]["analysis_status"] == "ok"
    assert summary["reason"] != "provider_paused" and "provider_pause_until" not in _ledger(s3)
    assert (summary["calls"][0]["stage"], summary["calls"][0]["outcome"]) == ("extract", "timeout")


def test_a_request_refused_for_one_document_is_released_and_counted():
    s3 = FakeS3()
    _store(s3, [_item(1), _item(2)])
    refused = _http_error(
        400,
        {"type": "invalid_request_error", "code": "context_length_exceeded", "message": "too long"},
    )
    model = Model(s3, fail={"Document 1": refused})

    _run(s3, model)

    documents = _documents(s3)
    rejected = documents[_item(1)["doc_id"]]
    assert rejected["analysis_status"] == "failed"
    assert "HTTP 400 context_length_exceeded" in rejected["analysis_error"]
    assert documents[_item(2)["doc_id"]]["analysis_status"] == "ok"
    assert _ledger(s3)["reserved_nanousd"] == 3_950_000  # the refused call is not billed


@pytest.mark.parametrize(
    ("status", "error", "expected"),
    [
        (401, {"code": "invalid_api_key", "message": "Incorrect key"}, "HTTP 401 invalid_api_key"),
        (
            400,
            {"code": "invalid_json_schema", "param": "text.format.schema", "message": "bad schema"},
            "HTTP 400 invalid_json_schema (text.format.schema): bad schema",
        ),
        (429, {"code": "insufficient_quota", "message": "quota"}, "HTTP 429 insufficient_quota"),
    ],
)
def test_provider_wide_errors_pause_and_say_why(status, error, expected):
    s3 = FakeS3()
    _store(s3, [_item(1), _item(2)])
    model = Model(s3, fail=_http_error(status, error))

    summary = _run(s3, model)

    ledger = _ledger(s3)
    assert model.titles == ["Document 1"]
    assert ledger["provider_pause_until"] == (NOW + timedelta(hours=1)).isoformat()
    assert expected in ledger["provider_error"]
    assert summary["provider_error"] == ledger["provider_error"]
    assert summary["reason"] == "provider_paused"
    assert ledger["reserved_nanousd"] == 0  # a refused request is not billed


def test_a_failed_review_keeps_the_paid_extraction():
    s3 = FakeS3()
    _store(s3, [_item(1)], pages=(PAGE, "Endnotes\n1. Source: Example Institute."))
    cut = extraction.ExtractionError(
        "response was incomplete: max_output_tokens",
        usage={"input_tokens": 300, "output_tokens": 4_000},
    )
    failing = Model(s3, review_fail=cut)

    _run(s3, failing)
    later = Model(s3)
    _run(s3, later, now=NOW + timedelta(minutes=31))

    assert failing.titles == ["Document 1"] and later.titles == []  # not paid for again
    assert later.reviews == 1
    assert failing.review_payloads == later.review_payloads
    assert later.review_payloads[0]["source"]["source_notes"] == [
        {"page": 2, "text": "1. Source: Example Institute."}
    ]
    assert _documents(s3)[_item(1)["doc_id"]]["analysis_status"] == "ok"


def test_held_documents_return_after_a_contract_revision():
    s3 = FakeS3()
    older, current = _item(1), _item(2)
    held = {"analysis_status": "held", "analysis_attempts": 3}
    _store(
        s3,
        [
            {
                **older,
                **held,
                "analysis_key": analyst.analysis_key(older),
                "analysis_contract": analyst.CONTRACT_REVISION - 1,
            },
            {
                **current,
                **held,
                "analysis_key": analyst.analysis_key(current),
                "analysis_contract": analyst.CONTRACT_REVISION,
            },
        ],
    )
    model = Model(s3)

    _run(s3, model)

    documents = _documents(s3)
    assert model.titles == ["Document 1"]
    assert documents[older["doc_id"]]["analysis_status"] == "ok"
    assert documents[current["doc_id"]]["analysis_status"] == "held"


def test_a_review_that_does_not_fit_the_budget_waits_without_losing_the_extraction(monkeypatch):
    probe = FakeS3()
    _store(probe, [_item(1)])
    sizing = Model(probe)
    _run(probe, sizing)
    reservation = extraction.reservation_nanousd(sizing.payloads[0])
    monkeypatch.setattr(analyst, "REVIEW_RESERVE_BOUND", 0)
    monkeypatch.setenv(
        "INSTITUTIONS_ANALYSIS_MONTHLY_BUDGET_USD", f"{reservation / 1_000_000_000:.9f}"
    )
    s3 = FakeS3()
    _store(s3, [_item(1)])
    expensive = Model(s3, usage={"input_tokens": 1_000, "output_tokens": 10_000})

    first = _run(s3, expensive)
    next_month = Model(s3)
    _run(s3, next_month, now=datetime(2027, 1, 1, 9, 0, tzinfo=UTC))

    assert first["reason"] == "monthly_budget_reached"
    assert expensive.reviews == 0 and next_month.titles == []  # the extraction was kept
    assert next_month.reviews == 1
    assert _documents(s3)[_item(1)["doc_id"]]["analysis_status"] == "ok"


def test_usage_above_the_reservation_freezes_the_ledger_at_the_cap():
    s3 = FakeS3()
    _store(s3, [_item(1)])
    model = Model(s3, usage={"input_tokens": 10**9, "output_tokens": 10**9})

    with pytest.raises(ValueError, match="exceeded the conservative reservation"):
        _run(s3, model)

    assert _ledger(s3)["reserved_nanousd"] == 10_000_000_000


def test_a_failed_call_that_reports_its_usage_is_settled_to_it():
    s3 = FakeS3()
    _store(s3, [_item(1)])
    cut = extraction.ExtractionError(
        "response was incomplete: max_output_tokens",
        usage={"input_tokens": 500, "output_tokens": 9_000},
    )

    _run(s3, Model(s3, fail=cut))

    assert _ledger(s3)["reserved_nanousd"] == 500 * 1_000 + 9_000 * 5_000


def test_guest_forecasts_do_not_count_in_the_document_list(monkeypatch):
    s3 = FakeS3()
    item = _item(1, house_view=True)
    _store(s3, [item])
    guest = {**RAW["forecasts"][0], "speaker": "guest"}
    monkeypatch.setitem(RAW, "forecasts", [*RAW["forecasts"], guest])

    _run(s3, Model(s3))

    result = s3.json(f"{analyst.VIEWS_PREFIX}{item['latest_sha']}.json")
    assert [f["speaker"] for f in result["forecasts"]] == ["house", "guest"]  # stored
    assert _documents(s3)[item["doc_id"]]["forecast_count"] == 1


def _run_with_fallback(s3, model, *, now=NOW, api_key=None):
    return analyst.run(
        s3=s3,
        bucket=BUCKET,
        now=now,
        remaining=lambda: 280,
        api_key=api_key,
        extract_call=model.extract,
        review_call=model.review,
    )


def _finish_codex(s3, output):
    from module.institutions_codex import REQUEST_KEY, RESULT_PREFIX

    job = s3.json(REQUEST_KEY)
    s3.objects[RESULT_PREFIX + job["id"] + ".json"] = json.dumps(
        {
            "version": 1,
            "id": job["id"],
            "state": "complete",
            "output": output,
            "model": "gpt-6.1-sol",
            "usage": {"input_tokens": 100, "output_tokens": 50},
        }
    ).encode()
    return job


def test_missing_key_uses_codex_for_both_stages_even_after_api_recovers(monkeypatch):
    from module.institutions_codex import REQUEST_KEY

    monkeypatch.setenv(analyst.BUDGET_ENV, "10.00")
    monkeypatch.setenv(analyst.FALLBACK_ENV, "true")
    s3 = FakeS3()
    item = _item(101)
    _store(s3, [item])
    model = Model(s3)

    first = _run_with_fallback(s3, model)
    assert first["reason"] == "waiting_codex"
    request = s3.json(REQUEST_KEY)
    assert request["document"] == item["doc_id"] and request["stage"] == "extract"
    assert _run_with_fallback(s3, model, api_key="test-key")["reason"] == "waiting_codex"
    assert s3.json(REQUEST_KEY) == request and not model.titles

    _finish_codex(s3, RAW)
    assert _run_with_fallback(s3, model)["reason"] == "waiting_codex"
    review = s3.json(REQUEST_KEY)
    assert review["stage"] == "review" and review["id"] != request["id"]
    assert _run_with_fallback(s3, model, api_key="test-key")["reason"] == "waiting_codex"
    assert not model.reviews

    claims = json.loads(review["input"])["claims"]
    verdicts = [
        {
            "index": claim["index"],
            "supported": True,
            "forecast": (
                {"period": "2027", "basis": "year_end", "speaker": "house"}
                if claim["kind"] == "forecast"
                else None
            ),
        }
        for claim in claims
    ]
    _finish_codex(s3, {"verdicts": verdicts})

    result = _run_with_fallback(s3, model, api_key="test-key")
    saved = s3.json(f"{analyst.VIEWS_PREFIX}{item['latest_sha']}.json")
    assert result["analyzed"] == 1 and result["reserved_nanousd"] == 0
    assert saved["model"] == "gpt-6.1-sol" and saved["cost_nanousd"] == 0
    assert saved["forecasts"][0]["value"] == 7400
    assert {u["billing_mode"] for u in saved["usage"].values()} == {"subscription"}
    assert not model.titles and not model.reviews


@pytest.mark.parametrize("code", ["credit_balance_exhausted", "billing_not_active"])
def test_api_review_credit_refusal_keeps_the_paid_extraction(monkeypatch, code):
    from module.institutions_codex import REQUEST_KEY

    monkeypatch.setenv(analyst.BUDGET_ENV, "10.00")
    monkeypatch.setenv(analyst.FALLBACK_ENV, "true")
    s3 = FakeS3()
    item = _item(102)
    _store(s3, [item])
    model = Model(s3, review_fail=_http_error(429, {"code": code}))

    report = _run_with_fallback(s3, model, api_key="test-key")
    assert report["reason"] == "waiting_codex" and report["reserved_nanousd"] > 0
    assert report["provider_error"] is None and code in report["api_provider_error"]
    assert len(model.titles) == model.reviews == 1
    assert s3.json(REQUEST_KEY)["stage"] == "review"
    assert (
        s3.json(f"{analyst.LEDGER_PREFIX}budget-{NOW:%Y-%m}.json")["provider_credit_blocked"]
        is True
    )

    review = s3.json(REQUEST_KEY)
    _finish_codex(
        s3,
        {
            "verdicts": [
                {
                    "index": claim["index"],
                    "supported": True,
                    "forecast": (
                        {"period": "2027", "basis": "year_end", "speaker": "house"}
                        if claim["kind"] == "forecast"
                        else None
                    ),
                }
                for claim in json.loads(review["input"])["claims"]
            ]
        },
    )
    complete = _run_with_fallback(s3, model, api_key="test-key")
    saved = s3.json(f"{analyst.VIEWS_PREFIX}{item['latest_sha']}.json")
    assert complete["analyzed"] == 1 and saved["forecasts"][0]["value"] == 7400
    assert complete["reserved_nanousd"] == report["reserved_nanousd"] == saved["cost_nanousd"]
    assert saved["usage"]["review"]["backend"] == "codex_cli"
    assert len(model.titles) == model.reviews == 1


@pytest.mark.parametrize(
    ("code", "reason"),
    [
        ("billing_not_active", "waiting_codex"),
        ("rate_limit_exceeded", "provider_paused"),
    ],
)
def test_previous_ledger_pause_only_routes_confirmed_billing_refusals(monkeypatch, code, reason):
    from module.institutions_codex import REQUEST_KEY

    monkeypatch.setenv(analyst.BUDGET_ENV, "10.00")
    monkeypatch.setenv(analyst.FALLBACK_ENV, "true")
    s3 = FakeS3()
    _store(s3, [_item(106)])
    s3.objects[f"{analyst.LEDGER_PREFIX}budget-{NOW:%Y-%m}.json"] = json.dumps(
        {
            "provider_pause_until": (NOW + timedelta(hours=1)).isoformat(),
            "provider_error": f"HTTP 429 {code}: request refused",
            "reserved_nanousd": 900,
        }
    ).encode()
    model = Model(s3)

    result = _run_with_fallback(s3, model, api_key="test-key")

    assert result["reason"] == reason and not model.titles
    assert result["reserved_nanousd"] == 900
    if reason == "waiting_codex":
        assert s3.json(REQUEST_KEY)["stage"] == "extract"
        assert result["provider_error"] is None
        assert code in result["api_provider_error"]
    else:
        assert REQUEST_KEY not in s3.objects
        assert code in result["provider_error"]
        assert result["api_provider_error"] is None


@pytest.mark.parametrize(
    "failure, reason",
    [
        (_http_error(429, {"code": "rate_limit_exceeded"}), "provider_paused"),
    ],
)
def test_nonbilling_api_fault_does_not_submit_codex(monkeypatch, failure, reason):
    from module.institutions_codex import REQUEST_KEY

    monkeypatch.setenv(analyst.BUDGET_ENV, "10.00")
    monkeypatch.setenv(analyst.FALLBACK_ENV, "true")
    s3 = FakeS3()
    item = _item(103)
    _store(s3, [item])
    model = Model(s3, fail=failure)
    assert _run_with_fallback(s3, model, api_key="test-key")["reason"] == reason
    assert REQUEST_KEY not in s3.objects


def test_budget_exhaustion_queues_codex_and_healthy_api_stays_primary(monkeypatch):
    from module.institutions_codex import REQUEST_KEY

    monkeypatch.setenv(analyst.FALLBACK_ENV, "true")
    monkeypatch.setenv(analyst.BUDGET_ENV, "10.00")
    s3 = FakeS3()
    _store(s3, [_item(104)])
    model = Model(s3)
    assert _run_with_fallback(s3, model, api_key="test-key")["analyzed"] == 1
    assert REQUEST_KEY not in s3.objects and len(model.titles) == model.reviews == 1

    monkeypatch.setenv(analyst.BUDGET_ENV, "0.0001")
    _store(s3, [_item(105)])
    assert _run_with_fallback(s3, model, api_key="test-key")["reason"] == "waiting_codex"
    assert s3.json(REQUEST_KEY)["stage"] == "extract" and len(model.titles) == 1


def test_a_stage_too_long_for_any_run_goes_straight_to_codex(monkeypatch):
    from module.institutions_codex import REQUEST_KEY

    monkeypatch.setenv(analyst.FALLBACK_ENV, "true")
    monkeypatch.setattr(extraction, "estimated_seconds", lambda payload: 500.0)
    s3 = FakeS3()
    _store(s3, [_item(107)])
    model = Model(s3)

    summary = _run_with_fallback(s3, model, api_key="test-key")

    assert not model.titles and summary["reason"] == "waiting_codex"
    assert s3.json(REQUEST_KEY)["stage"] == "extract"


def test_an_api_timeout_is_handed_to_codex_and_never_called_again(monkeypatch):
    from module.institutions_codex import PREFIX, REQUEST_KEY

    monkeypatch.setenv(analyst.FALLBACK_ENV, "true")
    s3 = FakeS3()
    item = _item(108)
    _store(s3, [item])
    model = Model(s3, fail=httpx.ReadTimeout("no answer"))

    summary = _run_with_fallback(s3, model, api_key="test-key")

    request = s3.json(REQUEST_KEY)
    assert summary["reason"] == "waiting_codex" and request["stage"] == "extract"
    assert s3.json(f"{PREFIX}api/{request['id']}.json")["state"] == "timed_out"
    assert _documents(s3)[item["doc_id"]]["analysis_status"] == "pending"
    assert summary["calls"][0]["outcome"] == "timeout"
    # The answer may still be billed: the reservation made for the call stays spent.
    assert _ledger(s3)["reserved_nanousd"] == model.reserved_at_call[0] > 0

    _finish_codex(s3, RAW)
    done = _run_with_fallback(s3, model, api_key="test-key")

    assert len(model.titles) == 1 and model.reviews == 1  # extraction only by Codex now
    assert done["analyzed"] == 1
    assert _documents(s3)[item["doc_id"]]["analysis_status"] == "ok"


def test_an_interrupted_api_call_goes_to_codex_instead_of_held(monkeypatch):
    from module.institutions_codex import PREFIX, REQUEST_KEY

    monkeypatch.setenv(analyst.FALLBACK_ENV, "true")
    s3 = FakeS3()
    item = _item(109)
    _store(s3, [item])

    with pytest.raises(RuntimeError, match="the run died"):
        _run_with_fallback(s3, Model(s3, fail=RuntimeError("the run died")), api_key="test-key")
    receipts = [key for key in s3.objects if key.startswith(f"{PREFIX}api/")]
    assert [s3.json(key)["state"] for key in receipts] == ["running"]

    healthy = Model(s3)
    summary = _run_with_fallback(s3, healthy, api_key="test-key")

    assert not healthy.titles and s3.json(REQUEST_KEY)["stage"] == "extract"
    assert _documents(s3)[item["doc_id"]]["analysis_status"] == "pending"
    assert summary["held"] == 0


def _fail_codex(s3, reason):
    from module.institutions_codex import REQUEST_KEY, RESULT_PREFIX

    job = s3.json(REQUEST_KEY)
    s3.objects[RESULT_PREFIX + job["id"] + ".json"] = json.dumps(
        {"version": 1, "id": job["id"], "state": "failed", "reason": reason}
    ).encode()
    return job


def test_a_failed_codex_stage_is_retried_as_a_new_request_then_held_with_its_reason(monkeypatch):
    from module.institutions_codex import REQUEST_KEY

    monkeypatch.setenv(analyst.FALLBACK_ENV, "true")
    s3 = FakeS3()
    item = _item(110)
    _store(s3, [item])
    model = Model(s3)

    _run_with_fallback(s3, model)
    first = _fail_codex(s3, "uncertain")
    assert "attempt" not in first
    _run_with_fallback(s3, model)
    doc = _documents(s3)[item["doc_id"]]
    assert (doc["analysis_status"], doc["analysis_attempts"]) == ("failed", 1)
    assert doc["analysis_error"] == "institutional Codex request failed: uncertain"

    later = NOW + timedelta(minutes=31)
    _run_with_fallback(s3, model, now=later)
    second = _fail_codex(s3, "uncertain")
    assert second["attempt"] == 1 and second["id"] != first["id"]
    _run_with_fallback(s3, model, now=later)
    assert _documents(s3)[item["doc_id"]]["analysis_attempts"] == 2

    last = later + timedelta(minutes=31)
    _run_with_fallback(s3, model, now=last)
    third = _fail_codex(s3, "uncertain")
    assert third["attempt"] == 2 and third["id"] not in {first["id"], second["id"]}
    _run_with_fallback(s3, model, now=last)
    doc = _documents(s3)[item["doc_id"]]
    assert (doc["analysis_status"], doc["analysis_attempts"]) == ("held", 3)
    assert "uncertain" in doc["analysis_error"]

    _run_with_fallback(s3, model, now=last + timedelta(hours=2))
    assert s3.json(REQUEST_KEY)["id"] == third["id"] and not model.titles


def test_a_first_try_keeps_todays_request_id():
    import hashlib

    from module.institutions_codex import CodexFallback

    request = {
        "instructions": "Read the passages.",
        "input": json.dumps({"title": "Outlook", "passages": []}),
        "text": {"format": {"schema": {"type": "object"}}},
    }
    job = CodexFallback.job("d" * 64, "key-1", "extract", request)
    payload = {name: value for name, value in job.items() if name != "id"}

    assert CodexFallback.attempt_job(job, attempt=0, revision=1) == job
    retried = CodexFallback.attempt_job(job, attempt=1, revision=1)
    encoded = json.dumps(
        {**payload, "attempt": 1}, sort_keys=True, separators=(",", ":"), allow_nan=False
    )
    assert retried == {**payload, "attempt": 1, "id": hashlib.sha256(encoded.encode()).hexdigest()}
    revised = CodexFallback.attempt_job(job, attempt=0, revision=2)
    assert revised["revision"] == 2 and "attempt" not in revised
    assert len({job["id"], retried["id"], revised["id"]}) == 3


def test_a_job_too_large_for_the_mailbox_is_never_queued(monkeypatch):
    from module import institutions_codex
    from module.institutions_codex import REQUEST_KEY

    monkeypatch.setenv(analyst.FALLBACK_ENV, "true")
    monkeypatch.setattr(institutions_codex, "MAX_JOB_BYTES", 1_000)
    s3 = FakeS3()
    item = _item(111)
    _store(s3, [item])

    _run_with_fallback(s3, Model(s3))

    doc = _documents(s3)[item["doc_id"]]
    assert REQUEST_KEY not in s3.objects and doc["analysis_status"] == "failed"
    assert "too large for the Codex mailbox" in doc["analysis_error"]


def _ok(n, scope="excerpt", **overrides):
    """A document analysed before full reads: ok under its current key."""
    item = _item(n, analysis_status="ok", view_count=1, **overrides)
    if scope is not None:
        item["analysis_scope"] = scope
    item.update(
        analysis_key=analyst.analysis_key(item), analysis_contract=analyst.CONTRACT_REVISION
    )
    return item


def _put_result(s3, item, scope):
    s3.objects[f"{analyst.VIEWS_PREFIX}{item['latest_sha']}.json"] = json.dumps(
        {
            "schema_version": 1,
            "doc_id": item["doc_id"],
            "sha256": item["latest_sha"],
            "key": item["analysis_key"],
            "scope": scope,
            "source_chars": 1_000,
            "analyzed_chars": 400 if scope == "excerpt" else 1_000,
            "pages": [1, 1],
            "summary": [],
            "views": [{"topic": "us_equities", "stance": "확대", "speaker": "house"}],
            "mentions": [],
            "forecasts": [],
            "korea_mentions": [],
        }
    ).encode()


def _verdicts(s3):
    from module.institutions_codex import REQUEST_KEY

    return {
        "verdicts": [
            {
                "index": claim["index"],
                "supported": True,
                "forecast": (
                    {"period": "2027", "basis": "year_end", "speaker": "house"}
                    if claim["kind"] == "forecast"
                    else None
                ),
            }
            for claim in json.loads(s3.json(REQUEST_KEY)["input"])["claims"]
        ]
    }


def test_an_excerpt_analysis_is_reread_in_full_while_it_stays_on_screen(monkeypatch):
    from module.institutions_codex import REQUEST_KEY
    from module.institutions_views import passages

    monkeypatch.setenv(analyst.FALLBACK_ENV, "true")
    s3 = FakeS3()
    item = _ok(120)
    _store(s3, [item])
    _put_result(s3, item, "excerpt")
    model = Model(s3)

    _run_with_fallback(s3, model)
    sent = json.loads(s3.json(REQUEST_KEY)["input"])["passages"]
    assert [p["text"] for p in sent] == [p.text for p in passages([PAGE])]
    doc = _documents(s3)[item["doc_id"]]
    assert (doc["analysis_status"], doc["view_count"]) == ("ok", 1)

    _finish_codex(s3, RAW)
    _run_with_fallback(s3, model)
    assert s3.json(REQUEST_KEY)["stage"] == "review"
    assert _documents(s3)[item["doc_id"]]["analysis_status"] == "ok"

    _finish_codex(s3, _verdicts(s3))
    summary = _run_with_fallback(s3, model)

    doc = _documents(s3)[item["doc_id"]]
    result = s3.json(f"{analyst.VIEWS_PREFIX}{item['latest_sha']}.json")
    assert (doc["analysis_status"], doc["analysis_scope"]) == ("ok", "full")
    assert result["scope"] == "full" and result["analyzed_chars"] == result["source_chars"]
    assert summary["reread"] == 1


def test_new_documents_go_before_rereads():
    s3 = FakeS3()
    reread, new = _ok(1), _item(2)  # the excerpt document is the more recent one
    _store(s3, [reread, new])
    _put_result(s3, reread, "excerpt")
    model = Model(s3)

    _run(s3, model)

    assert model.titles == ["Document 2", "Document 1"]


def test_the_scope_is_filled_from_existing_results(monkeypatch):
    from module.institutions_codex import REQUEST_KEY

    monkeypatch.setenv(analyst.FALLBACK_ENV, "true")
    s3 = FakeS3()
    excerpt, full, missing = _ok(121, scope=None), _ok(122, scope=None), _ok(123, scope=None)
    _store(s3, [excerpt, full, missing])
    _put_result(s3, excerpt, "excerpt")
    _put_result(s3, full, "full")

    _run_with_fallback(s3, Model(s3))

    documents = _documents(s3)
    scopes = [documents[d["doc_id"]]["analysis_scope"] for d in (excerpt, full, missing)]
    assert scopes == ["excerpt", "full", "full"]
    assert s3.json(REQUEST_KEY)["document"] == excerpt["doc_id"]


def test_an_unreadable_result_file_leaves_only_its_scope_for_later():
    s3 = FakeS3()
    old, new = _ok(124, scope=None), _item(125)
    _store(s3, [old, new])
    s3.objects[f"{analyst.VIEWS_PREFIX}{old['latest_sha']}.json"] = b"{not json"
    model = Model(s3)

    summary = _run(s3, model)

    assert model.titles == ["Document 125"] and summary["scope_read_errors"] == 1
    assert "analysis_scope" not in _documents(s3)[old["doc_id"]]

    _put_result(s3, old, "full")
    _run(s3, model)

    assert _documents(s3)[old["doc_id"]]["analysis_scope"] == "full"


class IndexedS3(FakeS3):
    """FakeS3 that also keeps object metadata, as the search index needs."""

    def __init__(self):
        super().__init__()
        self.metadata: dict[str, dict] = {}

    def head_object(self, *, Bucket, Key):  # noqa: N803, ARG002
        if Key not in self.objects:
            raise ClientError({"Error": {"Code": "404"}}, "HeadObject")
        return {"Metadata": self.metadata.get(Key, {})}

    def put_object(self, *, Bucket, Key, Body, Metadata=None, **kwargs):  # noqa: N803
        body = Body.read() if hasattr(Body, "read") else Body
        super().put_object(Bucket=Bucket, Key=Key, Body=body)
        if Metadata is not None:
            self.metadata[Key] = Metadata
        return {}


def _reread_in_the_first_run_after_deploy(s3):
    """An excerpt analysis from before the deploy, already in the views snapshot and the search
    index, re-read in full by the API in the run that records its scope. The re-read keeps its
    topics and Korea flag, so nothing but the analysis itself changes."""
    from module import institutions_briefing as briefing
    from module import institutions_search as search

    item = _ok(126, scope=None, display="full", topics=["us_equities", "ai_cycle"], korea=True)
    _store(s3, [item])
    result_key = f"{analyst.VIEWS_PREFIX}{item['latest_sha']}.json"
    _put_result(s3, item, "excerpt")
    excerpt = {**s3.json(result_key), "prompt_version": extraction.PROMPT_VERSION}
    s3.objects[result_key] = json.dumps(excerpt).encode()
    entry = {field: excerpt[field] for field in briefing.RESULT_FIELDS}
    s3.objects[briefing.KEY] = json.dumps(
        {
            "schema_version": briefing.VERSION,
            "generated_at": NOW.isoformat(),
            "analyses": {item["analysis_key"]: entry},
        }
    ).encode()
    indexed = search.refresh(s3=s3, bucket=BUCKET, documents=[item], budget_seconds=10)
    assert indexed["wrote"] and indexed["read_errors"] == 0

    summary = _run(s3, Model(s3))

    documents = list(_documents(s3).values())
    assert summary["reread"] == 1 and documents[0]["analysis_scope"] == "full"
    assert (documents[0]["topics"], documents[0]["korea"]) == (["us_equities", "ai_cycle"], True)
    return documents


def test_a_reread_in_the_first_run_after_deploy_replaces_the_briefing_entry():
    from module import institutions_briefing as briefing

    s3 = IndexedS3()
    documents = _reread_in_the_first_run_after_deploy(s3)

    briefing.refresh(s3=s3, bucket=BUCKET, documents=documents, now=NOW, budget_seconds=25)

    full = s3.json(f"{analyst.VIEWS_PREFIX}{documents[0]['latest_sha']}.json")
    entry = s3.json(briefing.KEY)["analyses"][documents[0]["analysis_key"]]
    assert full["scope"] == "full" and entry["views"] == full["views"]


def test_a_reread_in_the_first_run_after_deploy_refreshes_the_search_row(tmp_path):
    from module import institutions_search as search

    s3 = IndexedS3()
    documents = _reread_in_the_first_run_after_deploy(s3)

    receipt = search.refresh(s3=s3, bucket=BUCKET, documents=documents, budget_seconds=10)

    path = tmp_path.joinpath(*search.INDEX_PARTS)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(s3.objects[search.INDEX_KEY])
    hits = search.lookup(path, "유지한다")  # the full analysis's summary
    assert receipt["wrote"] and search.current_hit(documents[0], hits.get(documents[0]["doc_id"]))


def test_a_failing_reread_keeps_the_excerpt_and_stops_after_three():
    s3 = FakeS3()
    item = _ok(1)
    _store(s3, [item])
    _put_result(s3, item, "excerpt")
    model = Model(s3, fail=extraction.ExtractionError("bad output"))

    _run(s3, model)

    doc = _documents(s3)[item["doc_id"]]
    assert (doc["analysis_status"], doc["view_count"], doc["reread_attempts"]) == ("ok", 1, 1)
    assert doc["reread_retry_at"] == (NOW + timedelta(minutes=30)).isoformat()
    assert "bad output" in doc["reread_error"]

    _run(s3, model, now=NOW + timedelta(minutes=31))
    _run(s3, model, now=NOW + timedelta(minutes=62))
    doc = _documents(s3)[item["doc_id"]]
    assert (doc["analysis_status"], doc["reread_attempts"], doc["reread_retry_at"]) == (
        "ok",
        3,
        None,
    )

    _run(s3, model, now=NOW + timedelta(minutes=93))
    assert len(model.titles) == 3


def test_an_old_excerpt_draft_or_result_is_not_reused_for_a_reread():
    from module.institutions_views import passages

    s3 = FakeS3()
    item = _ok(1)
    _store(s3, [item])
    _put_result(s3, item, "excerpt")
    s3.objects[f"{analyst.DRAFTS_PREFIX}{item['latest_sha']}.json"] = json.dumps(
        {
            "schema_version": 1,
            "key": item["analysis_key"],
            "scope": {"scope": "excerpt", "source_chars": 1_000, "analyzed_chars": 400},
            "grounded": extraction.ground(json.loads(json.dumps(RAW)), passages([PAGE])),
            "review_source": {"firm": "J.P. Morgan", "title": "Document 1"},
            "usage": {},
            "cost_nanousd": 0,
        }
    ).encode()
    model = Model(s3)

    summary = _run(s3, model)

    assert model.titles == ["Document 1"] and summary["cached"] == 0
    assert s3.json(f"{analyst.VIEWS_PREFIX}{item['latest_sha']}.json")["scope"] == "full"


def test_a_reread_left_for_later_stays_ok():
    s3 = FakeS3()
    item = _ok(1)
    _store(s3, [item])
    _put_result(s3, item, "excerpt")

    summary = _run(s3, Model(s3), remaining=10.0)

    assert summary["reason"] == "time"
    assert _documents(s3)[item["doc_id"]]["analysis_status"] == "ok"
