import io
import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from botocore.exceptions import ClientError

from app import institutions_poller as poller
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
        self.reviews = 0

    def _reserved(self):
        key = f"{analyst.LEDGER_PREFIX}budget-{NOW:%Y-%m}.json"
        return self.s3.json(key)["reserved_nanousd"] if key in self.s3.objects else 0

    def extract(self, payload, api_key, *, timeout):
        assert api_key == "test-key" and timeout == analyst.EXTRACT_TIMEOUT
        title = json.loads(payload["input"])["title"]
        self.titles.append(title)
        self.payloads.append(payload)
        self.reserved_at_call.append(self._reserved())
        failure = self.fail.get(title) if isinstance(self.fail, dict) else self.fail
        if failure is not None:
            raise failure
        return json.loads(json.dumps(RAW)), dict(self.usage)

    def review(self, payload, api_key, *, timeout):
        assert timeout == analyst.REVIEW_TIMEOUT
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
    model = Model(s3, usage={
        **EXTRACT_USAGE,
        "cached_input_tokens": 200,
        "cache_write_30m_tokens": 300,
        "cache_write_12h_tokens": 100,
    })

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


def test_no_call_starts_without_time_to_finish_it():
    s3 = FakeS3()
    _store(s3, [_item(1)])
    model = Model(s3)

    summary = _run(s3, model, remaining=analyst.DOC_SECONDS - 1)

    assert model.titles == [] and summary["reason"] == "time"
    assert _documents(s3)[_item(1)["doc_id"]]["analysis_status"] == "pending"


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


def test_a_started_document_has_time_for_both_calls_and_its_writes():
    # Each call may also wait out its connect timeout; the poller keeps a margin after this stage.
    worst = analyst.EXTRACT_TIMEOUT + analyst.REVIEW_TIMEOUT + 2 * extraction.CONNECT_TIMEOUT
    assert analyst.DOC_SECONDS + poller.ANALYSIS_MARGIN_SECONDS >= worst + 10


def test_a_full_review_fits_its_timeout():
    # v1 reviews wrote about 69 tokens a second; 65 leaves room for a slow answer.
    assert extraction.REVIEW_MAX_OUTPUT_TOKENS <= analyst.REVIEW_TIMEOUT * 65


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
    return analyst.run(s3=s3, bucket=BUCKET, now=now, remaining=lambda: 280,
                       api_key=api_key, extract_call=model.extract, review_call=model.review)


def _finish_codex(s3, output):
    from module.institutions_codex import REQUEST_KEY, RESULT_PREFIX

    job = s3.json(REQUEST_KEY)
    s3.objects[RESULT_PREFIX + job["id"] + ".json"] = json.dumps({
        "version": 1, "id": job["id"], "state": "complete", "output": output, "model": "gpt-6.1-sol",
        "usage": {"input_tokens": 100, "output_tokens": 50},
    }).encode()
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
        {"index": claim["index"], "supported": True,
         "forecast": {"period": "2027", "basis": "year_end", "speaker": "house"}
         if claim["kind"] == "forecast" else None}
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
    assert s3.json(f"{analyst.LEDGER_PREFIX}budget-{NOW:%Y-%m}.json")["provider_credit_blocked"] is True

    review = s3.json(REQUEST_KEY)
    _finish_codex(s3, {"verdicts": [
        {"index": claim["index"], "supported": True,
         "forecast": {"period": "2027", "basis": "year_end", "speaker": "house"}
         if claim["kind"] == "forecast" else None}
        for claim in json.loads(review["input"])["claims"]
    ]})
    complete = _run_with_fallback(s3, model, api_key="test-key")
    saved = s3.json(f"{analyst.VIEWS_PREFIX}{item['latest_sha']}.json")
    assert complete["analyzed"] == 1 and saved["forecasts"][0]["value"] == 7400
    assert complete["reserved_nanousd"] == report["reserved_nanousd"] == saved["cost_nanousd"]
    assert saved["usage"]["review"]["backend"] == "codex_cli"
    assert len(model.titles) == model.reviews == 1


@pytest.mark.parametrize(("code", "reason"), [
    ("billing_not_active", "waiting_codex"),
    ("rate_limit_exceeded", "provider_paused"),
])
def test_previous_ledger_pause_only_routes_confirmed_billing_refusals(monkeypatch, code, reason):
    from module.institutions_codex import REQUEST_KEY

    monkeypatch.setenv(analyst.BUDGET_ENV, "10.00")
    monkeypatch.setenv(analyst.FALLBACK_ENV, "true")
    s3 = FakeS3()
    _store(s3, [_item(106)])
    s3.objects[f"{analyst.LEDGER_PREFIX}budget-{NOW:%Y-%m}.json"] = json.dumps({
        "provider_pause_until": (NOW + timedelta(hours=1)).isoformat(),
        "provider_error": f"HTTP 429 {code}: request refused",
        "reserved_nanousd": 900,
    }).encode()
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


@pytest.mark.parametrize("failure, reason", [
    (_http_error(429, {"code": "rate_limit_exceeded"}), "provider_paused"),
    (httpx.ReadTimeout("answer may have been billed"), "settled"),
])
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
    if isinstance(failure, httpx.ReadTimeout):
        resumed = _run_with_fallback(s3, model, now=NOW + timedelta(minutes=31))
        assert resumed["held"] == 1 and REQUEST_KEY not in s3.objects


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
