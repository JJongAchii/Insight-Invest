import hashlib
import io
import json
from datetime import UTC, datetime

from botocore.exceptions import ClientError
from institutions_pdf import make_pdf

from module import institutions_projection as projection
from module.institutions_text import parser_version

BUCKET = "insight-invest-datalake"
NOW = datetime(2026, 11, 30, 9, 0, tzinfo=UTC)


class FakeS3:
    """list_objects_v2 / get_object / put_object over a dict, with injected read failures."""

    def __init__(self, objects=None, fail_get=None):
        self.objects: dict[str, bytes] = dict(objects or {})
        self.fail_get = dict(fail_get or {})
        self.reads: list[str] = []
        self.puts: list[str] = []

    def list_objects_v2(self, *, Bucket, Prefix, ContinuationToken=None):  # noqa: N803, ARG002
        return {
            "Contents": [
                {"Key": key, "ETag": hashlib.sha256(body).hexdigest()}
                for key, body in sorted(self.objects.items())
                if key.startswith(Prefix)
            ],
            "IsTruncated": False,
        }

    def get_object(self, *, Bucket, Key):  # noqa: N803, ARG002
        self.reads.append(Key)
        if Key in self.fail_get:
            raise ClientError({"Error": {"Code": self.fail_get[Key]}}, "GetObject")
        if Key not in self.objects:
            raise ClientError(
                {"Error": {"Code": "NoSuchKey"}, "ResponseMetadata": {"HTTPStatusCode": 404}},
                "GetObject",
            )
        return {"Body": io.BytesIO(self.objects[Key])}

    def put_object(self, *, Bucket, Key, Body, **kwargs):  # noqa: N803, ARG002
        self.puts.append(Key)
        self.objects[Key] = Body if isinstance(Body, bytes) else Body.encode()
        return {}


class Clock:
    def __init__(self, step=0.0):
        self.t = 0.0
        self.step = step

    def __call__(self):
        self.t += self.step
        return self.t


def _sha(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def _add_doc(
    s3,
    *,
    n: int,
    series_id="jpm-am-weekly-market-recap",
    firm="J.P. Morgan",
    division="Asset Management",
    title="Weekly Market Recap",
    fmt="pdf",
    channel="fixed_snapshot",
    first_seen_at="2026-11-27T08:12:20+00:00",
    issue_key=None,
    raw: bytes | None = None,
    display="full",
    extra: dict | None = None,
):
    raw = raw if raw is not None else make_pdf([f"Document {n} body"])
    sha = _sha(raw)
    doc_id = hashlib.sha256(f"{series_id}\n{n}".encode()).hexdigest()
    raw_key = f"institutions/raw/{series_id}/2026/11/{sha}.{fmt}"
    record = {
        "schema_version": 1,
        "doc_id": doc_id,
        "series_id": series_id,
        "firm": firm,
        "division": division,
        "title": title,
        "title_source": "series",
        "format": fmt,
        "channel": channel,
        "url": f"https://example.com/{series_id}.{fmt}",
        "final_url": f"https://example.com/{series_id}.{fmt}",
        "first_seen_at": first_seen_at,
        "issue_key": issue_key or f"sha:{sha[:16]}",
        "house_view": False,
        "rights": {"tier": "A", "ai_use": "allowed", "display": display, "retention": "raw"},
        "revisions": [
            {
                "sha256": sha,
                "raw_key": raw_key,
                "seen_at": first_seen_at,
                "bytes": len(raw),
                "final_url": f"https://example.com/{series_id}.{fmt}",
            }
        ],
    }
    record.update(extra or {})
    s3.objects[raw_key] = raw
    s3.objects[f"institutions/docs/{doc_id}.json"] = json.dumps(record).encode()
    return doc_id, record


def _health(
    s3,
    series_id,
    *,
    status="ok",
    overdue=False,
    last_attempt_at="2026-11-30T08:53:00+00:00",
    firm="J.P. Morgan",
    title="Weekly Market Recap",
):
    s3.objects[f"institutions/health/{series_id}.json"] = json.dumps(
        {
            "series_id": series_id,
            "firm": firm,
            "title": title,
            "status": status,
            "overdue": overdue,
            "reason": "" if status == "ok" else f"{status} reason",
            "last_attempt_at": last_attempt_at,
        }
    ).encode()


def _run(s3, clock=None, budget=200.0):
    return projection.reconcile(
        s3=s3,
        bucket=BUCKET,
        now=NOW,
        clock=clock or Clock(),
        extract_budget_seconds=budget,
    )


def _documents(s3):
    return json.loads(s3.objects[projection.DOCUMENTS_KEY])["documents"]


def test_first_run_projects_every_document_newest_first():
    s3 = FakeS3()
    older, _ = _add_doc(s3, n=1, first_seen_at="2026-11-27T08:12:20+00:00")
    newer, _ = _add_doc(
        s3,
        n=2,
        series_id="ssga-chart-pack",
        firm="State Street",
        first_seen_at="2026-11-28T00:00:00+00:00",
    )
    data, _ = _add_doc(
        s3,
        n=3,
        series_id="cboe-vix-history",
        firm="Cboe",
        fmt="csv",
        raw=b"Date,Close\n11/25/2026,28.29\n",
        first_seen_at="2026-11-26T00:00:00+00:00",
    )

    summary = _run(s3)

    documents = _documents(s3)
    assert [d["doc_id"] for d in documents] == [newer, older, data]
    assert documents[2]["is_data"] is True and documents[0]["is_data"] is False
    assert documents[0]["text_status"] == "ok"
    assert documents[0]["latest_sha"] == documents[0]["revisions"][-1]["sha256"]
    assert summary["documents"] == 3 and summary["extracted"] == 3 and summary["invalid"] == []


def test_only_changed_etags_are_refetched():
    s3 = FakeS3()
    first, record = _add_doc(s3, n=1)
    _add_doc(s3, n=2, series_id="ssga-chart-pack")
    _run(s3)
    record["house_view"] = True
    s3.objects[f"institutions/docs/{first}.json"] = json.dumps(record).encode()
    s3.reads.clear()

    summary = _run(s3)

    doc_reads = [key for key in s3.reads if key.startswith("institutions/docs/")]
    assert doc_reads == [f"institutions/docs/{first}.json"]
    assert summary["refetched"] == 1


def test_new_revision_text_is_extracted_once_and_reused():
    s3 = FakeS3()
    doc_id, record = _add_doc(s3, n=1)
    sha = record["revisions"][-1]["sha256"]
    _run(s3)
    assert f"{projection.TEXT_PREFIX}{sha}.json" in s3.objects
    s3.objects.pop(projection.DOCUMENTS_KEY)  # rebuild the projection from scratch
    s3.reads.clear()

    summary = _run(s3)

    assert record["revisions"][-1]["raw_key"] not in s3.reads
    assert summary["extracted"] == 0
    assert _documents(s3)[0]["text_status"] == "ok"


def test_title_comes_from_good_pdf_metadata():
    s3 = FakeS3()
    _add_doc(s3, n=1, raw=make_pdf(["body"], title="Q4 2026 Equity Market Outlook"))

    _run(s3)

    item = _documents(s3)[0]
    assert item["title"] == "Q4 2026 Equity Market Outlook"
    assert item["title_source"] == "pdf_metadata"
    assert item["series_title"] == "Weekly Market Recap"


def test_unreadable_raw_marks_only_that_text_failed():
    s3 = FakeS3()
    broken, record = _add_doc(s3, n=1)
    fine, _ = _add_doc(s3, n=2, series_id="ssga-chart-pack")
    s3.fail_get[record["revisions"][-1]["raw_key"]] = "AccessDenied"

    summary = _run(s3)

    statuses = {d["doc_id"]: d["text_status"] for d in _documents(s3)}
    assert statuses == {broken: "failed", fine: "ok"}
    assert summary["text_failed"] == [broken]


def test_extraction_stops_at_the_budget_and_leaves_pending():
    s3 = FakeS3()
    for n in range(3):
        _add_doc(s3, n=n, series_id=f"series-{n}", first_seen_at=f"2026-11-2{n}T00:00:00+00:00")

    summary = _run(s3, clock=Clock(step=150.0), budget=200.0)

    statuses = [d["text_status"] for d in _documents(s3)]
    assert statuses.count("pending") == summary["backlog"] > 0
    assert statuses[0] == "ok"  # the newest document is extracted first


def test_documents_are_rewritten_only_when_they_change_and_status_is_a_heartbeat():
    s3 = FakeS3()
    _add_doc(s3, n=1)
    _health(s3, "jpm-am-weekly-market-recap")
    _run(s3)
    s3.puts.clear()

    summary = _run(s3)

    assert s3.puts == [projection.STATUS_KEY]
    assert summary["wrote_documents"] is False and summary["wrote_status"] is True
    assert json.loads(s3.objects[projection.STATUS_KEY])["checked_at"] == NOW.isoformat(
        timespec="seconds"
    )


def test_invalid_record_is_reported_not_projected():
    s3 = FakeS3()
    good, _ = _add_doc(s3, n=1)
    bad, record = _add_doc(s3, n=2, series_id="ssga-chart-pack")
    record["schema_version"] = 2
    s3.objects[f"institutions/docs/{bad}.json"] = json.dumps(record).encode()

    summary = _run(s3)

    assert [d["doc_id"] for d in _documents(s3)] == [good]
    assert summary["invalid"][0]["key"] == f"institutions/docs/{bad}.json"


def test_status_counts_from_health():
    s3 = FakeS3()
    _health(s3, "a", last_attempt_at="2026-11-30T08:43:00+00:00")
    _health(s3, "b", overdue=True)
    _health(s3, "c", status="blocked")
    _health(s3, "d", status="failed", last_attempt_at="2026-11-30T08:58:00+00:00")

    _run(s3)

    status = json.loads(s3.objects[projection.STATUS_KEY])
    assert status["series"] == {
        "total": 4,
        "ok": 1,
        "overdue": 1,
        "stopped": 1,
        "failed": 1,
        "waiting": 0,
        "unreadable": 0,
    }
    assert status["last_collected_at"] == "2026-11-30T08:58:00+00:00"
    assert status["stopped"] == [
        {
            "series_id": "c",
            "firm": "J.P. Morgan",
            "title": "Weekly Market Recap",
            "status": "blocked",
            "reason": "blocked reason",
        }
    ]
    assert status["overdue"] == ["b"]
    # named so an alert can tell a failed attempt or an unreadable file from a recovery
    assert (status["failed"], status["unreadable"]) == (["d"], [])


class Killed(BaseException):
    """Stands in for a Lambda timeout or out-of-memory kill in the middle of one extraction."""


def test_a_document_whose_extraction_never_finishes_is_not_retried(monkeypatch):
    s3 = FakeS3()
    stuck, _ = _add_doc(s3, n=1, first_seen_at="2026-11-29T00:00:00+00:00")
    fine, _ = _add_doc(
        s3, n=2, series_id="ssga-chart-pack", first_seen_at="2026-11-28T00:00:00+00:00"
    )
    real_extract = projection.extract

    def killed(raw, *, fmt, **kwargs):
        raise Killed()

    monkeypatch.setattr(projection, "extract", killed)
    try:
        _run(s3)
    except Killed:
        pass
    monkeypatch.setattr(projection, "extract", real_extract)

    _run(s3)

    statuses = {d["doc_id"]: d["text_status"] for d in _documents(s3)}
    assert statuses == {stuck: "failed", fine: "ok"}
    stuck_item = next(d for d in _documents(s3) if d["doc_id"] == stuck)
    assert stuck_item["text_error"] == projection.UNFINISHED


def test_records_with_bad_timestamps_unsafe_addresses_or_no_rights_are_invalid():
    s3 = FakeS3()
    good, _ = _add_doc(s3, n=1)
    broken = []
    for n, change in enumerate(
        [
            {"first_seen_at": "yesterday"},
            {"url": "javascript:alert(1)"},
            {"rights": None},
        ],
        start=2,
    ):
        doc_id, record = _add_doc(s3, n=n, series_id=f"series-{n}")
        record.update(change)
        s3.objects[f"institutions/docs/{doc_id}.json"] = json.dumps(record).encode()
        broken.append(doc_id)
    raw_doc, raw_record = _add_doc(s3, n=9, series_id="series-9")
    raw_record["revisions"][0]["raw_key"] = "app/watchlist.parquet"
    s3.objects[f"institutions/docs/{raw_doc}.json"] = json.dumps(raw_record).encode()
    broken.append(raw_doc)

    summary = _run(s3)

    assert [d["doc_id"] for d in _documents(s3)] == [good]
    assert sorted(i["key"] for i in summary["invalid"]) == sorted(
        f"institutions/docs/{doc_id}.json" for doc_id in broken
    )


def test_health_with_a_bad_timestamp_does_not_block_status():
    s3 = FakeS3()
    _health(s3, "a", last_attempt_at="2026-11-30T08:43:00+00:00")
    _health(s3, "b", last_attempt_at="garbage")

    _run(s3)

    status = json.loads(s3.objects[projection.STATUS_KEY])
    assert status["last_collected_at"] == "2026-11-30T08:43:00+00:00"
    assert status["series"]["total"] == 2


def test_text_with_lone_surrogates_is_saved(monkeypatch):
    s3 = FakeS3()
    _add_doc(s3, n=1)
    monkeypatch.setattr(
        projection,
        "extract",
        lambda raw, *, fmt, **kwargs: projection.Extracted("ok", ("bad \ud800 text",), "", ""),
    )

    summary = _run(s3)

    assert summary["text_failed"] == []
    assert _documents(s3)[0]["text_status"] == "ok"


LISTING = {
    "series_title": "The Daily Spark",
    "title_source": "listing",
    "published_at": "2026-11-27T13:00:00+00:00",
    "backfill": True,
}


def test_listing_documents_keep_their_title_and_name_their_series():
    s3 = FakeS3()
    page = (
        b"<html><head><title>Rates</title></head><body><p>Policy is restrictive.</p></body></html>"
    )
    _add_doc(
        s3,
        n=1,
        series_id="apollo-daily-spark",
        firm="Apollo",
        division="Apollo Academy",
        title="Rates Are Still Restrictive",
        fmt="html",
        channel="feed",
        raw=page,
        issue_key="item:0123456789abcdef",
        extra=LISTING,
    )

    _run(s3)

    item = _documents(s3)[0]
    assert (item["title"], item["title_source"]) == ("Rates Are Still Restrictive", "listing")
    assert item["series_title"] == "The Daily Spark"
    assert (item["published_at"], item["backfill"]) == ("2026-11-27T13:00:00+00:00", True)
    assert (item["text_status"], item["issue_date"]) == ("ok", None)  # articles are read since 1-C


def test_listing_titles_are_not_replaced_by_pdf_metadata():
    s3 = FakeS3()
    _add_doc(
        s3,
        n=1,
        title="Sea Change Revisited",
        channel="html_listing",
        raw=make_pdf(["body"], title="Q4 2026 Equity Market Outlook"),
        extra={**LISTING, "series_title": "Memos from Howard Marks"},
    )

    _run(s3)

    item = _documents(s3)[0]
    assert (item["title"], item["title_source"]) == ("Sea Change Revisited", "listing")
    assert item["text_status"] == "ok"


def test_records_without_a_series_title_still_use_the_title():
    s3 = FakeS3()
    _add_doc(s3, n=1)

    _run(s3)

    item = _documents(s3)[0]
    assert item["series_title"] == item["title"] == "Weekly Market Recap"
    assert (item["published_at"], item["backfill"]) == (None, False)


def test_retired_series_are_left_out_of_the_status_counts():
    s3 = FakeS3()
    _health(s3, "a")
    _health(
        s3,
        "merrill-cio-weekly-letter",
        status="retired",
        last_attempt_at="2026-11-20T00:00:00+00:00",
    )

    _run(s3)

    status = json.loads(s3.objects[projection.STATUS_KEY])
    assert status["series"] == {
        "total": 1,
        "ok": 1,
        "overdue": 0,
        "stopped": 0,
        "failed": 0,
        "waiting": 0,
        "unreadable": 0,
    }
    assert (status["stopped"], status["overdue"]) == ([], [])


ARTICLE_PAGE = (
    "<!DOCTYPE html><html><head><title>Rates note</title></head><body><article>"
    "<h1>Rates are still restrictive</h1>"
    "<p>Real policy rates remain well above most estimates of neutral, and the gap has widened "
    "since the summer as inflation expectations eased faster than the policy rate itself.</p>"
    "<p>Credit spreads tell the same story: investment-grade spreads sit near their tightest "
    "levels of the cycle while default rates in leveraged loans keep drifting higher.</p>"
    "</article></body></html>"
).encode()
NEW_ITEM_FIELDS = ("parser_version", "source_pages", "media_url", "media_type")


def _text_key(record) -> str:
    return f"{projection.TEXT_PREFIX}{record['revisions'][-1]['sha256']}.json"


def test_stale_text_is_extracted_again_but_current_pdf_text_is_kept():
    s3 = FakeS3()
    _, article = _add_doc(
        s3,
        n=1,
        series_id="gs-insights",
        firm="Goldman Sachs",
        title="Rates Are Still Restrictive",
        fmt="html",
        channel="sitemap",
        raw=ARTICLE_PAGE,
        issue_key="item:0123456789abcdef",
        extra=LISTING,
    )
    _, report = _add_doc(s3, n=2)
    _run(s3)
    # What 1-B left behind: the article unsupported under the one parser version it had, and
    # items that carry no parser version at all.
    stale = json.loads(s3.objects[_text_key(article)])
    stale.update(parser_version="pypdf-6.18.0+1", status="unsupported", pages=[])
    s3.objects[_text_key(article)] = json.dumps(stale).encode()
    payload = json.loads(s3.objects[projection.DOCUMENTS_KEY])
    for item in payload["documents"]:
        for field in NEW_ITEM_FIELDS:
            item.pop(field, None)
        if item["format"] == "html":
            item.update(text_status="unsupported", pages=None)
    s3.objects[projection.DOCUMENTS_KEY] = json.dumps(payload).encode()
    s3.puts.clear()
    s3.reads.clear()

    summary = _run(s3)

    items = {d["format"]: d for d in _documents(s3)}
    assert items["html"]["text_status"] == "ok"
    assert items["html"]["parser_version"] == parser_version("html")
    assert items["pdf"]["parser_version"] == parser_version("pdf")
    assert items["pdf"]["text_status"] == "ok"
    assert _text_key(article) in s3.puts and _text_key(report) not in s3.puts
    assert report["revisions"][-1]["raw_key"] not in s3.reads
    assert summary["extracted"] == 1


def test_stale_text_waiting_for_the_budget_keeps_its_old_state():
    s3 = FakeS3()
    _, article = _add_doc(
        s3,
        n=1,
        series_id="gs-insights",
        fmt="html",
        channel="sitemap",
        raw=ARTICLE_PAGE,
        issue_key="item:0123456789abcdef",
        extra=LISTING,
    )
    _run(s3)
    stale = json.loads(s3.objects[_text_key(article)])
    stale.update(parser_version="pypdf-6.18.0+1", status="unsupported", pages=[])
    s3.objects[_text_key(article)] = json.dumps(stale).encode()
    payload = json.loads(s3.objects[projection.DOCUMENTS_KEY])
    payload["documents"][0].update(text_status="unsupported", pages=None, parser_version=None)
    s3.objects[projection.DOCUMENTS_KEY] = json.dumps(payload).encode()

    summary = _run(s3, clock=Clock(step=150.0), budget=100.0)

    item = _documents(s3)[0]
    assert item["text_status"] == "unsupported"  # not pending while it waits
    assert summary["backlog"] == 1 and summary["extracted"] == 0


def _episode(media_url="https://cdn.example.com/ep-1.mp3") -> bytes:
    return json.dumps(
        {
            "schema_version": 1,
            "title": "Giving Thanks After a Bumpy Year in Markets",
            "url": "",
            "published_at": "2026-11-27T15:00:00+00:00",
            "media_url": media_url,
            "media_type": "audio/mpeg",
            "summary": "The hosts look back on a bumpy year for rates, credit and equities.",
        }
    ).encode()


def test_items_carry_source_pages_and_audio():
    s3 = FakeS3()
    _add_doc(s3, n=1, raw=make_pdf(["p1", "p2", "p3"]))
    _, episode = _add_doc(
        s3,
        n=2,
        series_id="gs-the-markets",
        firm="Goldman Sachs",
        title="Giving Thanks After a Bumpy Year in Markets",
        fmt="podcast",
        channel="podcast",
        raw=_episode(),
        issue_key="item:fedcba9876543210",
        extra={**LISTING, "series_title": "The Markets"},
    )

    _run(s3)

    items = {d["format"]: d for d in _documents(s3)}
    assert items["pdf"]["source_pages"] == 3
    assert items["podcast"]["source_pages"] == 1
    assert (items["podcast"]["media_url"], items["podcast"]["media_type"]) == (
        "https://cdn.example.com/ep-1.mp3",
        "audio/mpeg",
    )
    text = json.loads(s3.objects[_text_key(episode)])
    assert (text["source_pages"], text["media_url"], text["media_type"]) == (
        1,
        "https://cdn.example.com/ep-1.mp3",
        "audio/mpeg",
    )

    episode["house_view"] = True  # a changed record keeps them without reading the original
    s3.objects[f"institutions/docs/{episode['doc_id']}.json"] = json.dumps(episode).encode()
    s3.reads.clear()
    _run(s3)

    item = next(d for d in _documents(s3) if d["format"] == "podcast")
    assert (item["media_url"], item["source_pages"]) == ("https://cdn.example.com/ep-1.mp3", 1)
    assert episode["revisions"][-1]["raw_key"] not in s3.reads


def test_a_record_that_cannot_be_read_keeps_its_last_projection():
    s3 = FakeS3()
    kept, record = _add_doc(s3, n=1)
    _add_doc(s3, n=2, series_id="ssga-chart-pack")
    _run(s3)
    record["house_view"] = True  # a new ETag, so the next run reads this record again
    key = f"institutions/docs/{kept}.json"
    s3.objects[key] = json.dumps(record).encode()
    s3.fail_get[key] = "InternalError"

    summary = _run(s3)

    items = {d["doc_id"]: d for d in _documents(s3)}
    assert kept in items
    assert items[kept]["house_view"] is False  # the last projection, not the unread change
    assert [entry["key"] for entry in summary["unreadable"]] == [key]
    assert summary["invalid"] == []


def test_a_record_that_is_not_json_is_still_invalid():
    s3 = FakeS3()
    broken, _ = _add_doc(s3, n=1)
    s3.objects[f"institutions/docs/{broken}.json"] = b"{not json"

    summary = _run(s3)

    assert [entry["key"] for entry in summary["invalid"]] == [f"institutions/docs/{broken}.json"]
    assert summary["unreadable"] == []


def test_status_counts_waiting_and_unreadable_series_and_names_stopped_ones():
    s3 = FakeS3()
    _health(s3, "a")
    _health(s3, "b", status="never_run")
    _health(s3, "c", status="blocked", firm="Stifel", title="Sightlines")
    _health(s3, "d")
    s3.fail_get["institutions/health/d.json"] = "InternalError"
    s3.objects["institutions/health/e.json"] = b"{not json"

    _run(s3)

    status = json.loads(s3.objects[projection.STATUS_KEY])
    assert status["series"] == {
        "total": 5,
        "ok": 1,
        "overdue": 0,
        "stopped": 1,
        "failed": 0,
        "waiting": 1,
        "unreadable": 2,
    }
    assert status["stopped"] == [
        {
            "series_id": "c",
            "firm": "Stifel",
            "title": "Sightlines",
            "status": "blocked",
            "reason": "blocked reason",
        }
    ]
    assert (status["failed"], status["unreadable"]) == ([], ["d", "e"])


def test_records_carry_their_priority_when_the_collector_sends_it():
    s3 = FakeS3()
    flagship, _ = _add_doc(s3, n=1, extra={"priority": "flagship"})
    odd, _ = _add_doc(s3, n=2, series_id="ssga-chart-pack", extra={"priority": "urgent"})
    plain, _ = _add_doc(s3, n=3, series_id="cboe-vix-history")

    _run(s3)

    priorities = {d["doc_id"]: d["priority"] for d in _documents(s3)}
    assert priorities == {flagship: "flagship", odd: None, plain: None}


ANALYSIS = {
    "analysis_status": "ok",
    "analysis_key": "sha:parser:prompt:review",
    "analysis_attempts": 0,
    "analysis_retry_at": None,
    "analysis_error": "",
    "topics": ["us_equities"],
    "korea": True,
    "view_count": 2,
    "forecast_count": 1,
}


def test_analysis_fields_survive_a_refreshed_record_but_reset_on_a_new_revision():
    s3 = FakeS3()
    doc_id, record = _add_doc(s3, n=1)
    _run(s3)
    payload = json.loads(s3.objects[projection.DOCUMENTS_KEY])
    payload["documents"][0].update(ANALYSIS)  # what the analysis step writes
    s3.objects[projection.DOCUMENTS_KEY] = json.dumps(payload).encode()

    record["house_view"] = True  # a refreshed record of the same revision
    s3.objects[f"institutions/docs/{doc_id}.json"] = json.dumps(record).encode()
    _run(s3)
    refreshed = _documents(s3)[0]

    revised = make_pdf(["A revised body"])
    sha = _sha(revised)
    raw_key = f"institutions/raw/{record['series_id']}/2026/11/{sha}.pdf"
    s3.objects[raw_key] = revised
    record["revisions"].append(
        {"sha256": sha, "raw_key": raw_key, "seen_at": "2026-11-29T00:00:00+00:00", "bytes": 9}
    )
    s3.objects[f"institutions/docs/{doc_id}.json"] = json.dumps(record).encode()
    _run(s3)
    new_revision = _documents(s3)[0]

    assert {k: refreshed.get(k) for k in ANALYSIS} == ANALYSIS
    assert all(new_revision.get(k) is None for k in ANALYSIS)


def test_text_extraction_waits_when_the_run_has_no_time_left():
    s3 = FakeS3()
    _add_doc(s3, n=1)

    summary = projection.reconcile(
        s3=s3, bucket=BUCKET, now=NOW, clock=Clock(), text_seconds_left=lambda: 0.0
    )

    (item,) = _documents(s3)
    assert item["text_status"] == "pending"
    assert not any(key.startswith(projection.TEXT_PREFIX) for key in s3.objects)
    assert summary["backlog"] == 1 and summary["extracted"] == 0


def test_a_pdf_that_runs_out_of_time_mid_document_fails_and_the_run_finishes():
    s3 = FakeS3()
    _add_doc(s3, n=1, raw=make_pdf(["one", "two", "three"]))
    left = iter([10.0, 10.0, 0.0])

    summary = projection.reconcile(
        s3=s3, bucket=BUCKET, now=NOW, clock=Clock(), text_seconds_left=lambda: next(left)
    )

    (item,) = _documents(s3)
    assert item["text_status"] == "failed"
    assert item["text_error"] == "ran out of time after 1 of 3 pages"
    assert summary["extracted"] == 1 and projection.DOCUMENTS_KEY in s3.objects
