import io
import json
from datetime import UTC, datetime, timedelta

import pytest
from botocore.exceptions import ClientError

from app import institutions_poller
from datastore import notifications
from module import institutions_alerts


def _summary(**overrides):
    summary = {
        "documents": 40,
        "refetched": 2,
        "extracted": 2,
        "text_failed": [],
        "backlog": 0,
        "invalid": [],
        "wrote_documents": True,
        "wrote_status": False,
    }
    summary.update(overrides)
    return summary


def test_handler_prints_one_summary_line(monkeypatch, capsys):
    monkeypatch.setattr(institutions_poller, "_client", lambda: object())
    monkeypatch.setattr(
        institutions_poller.institutions_projection, "reconcile", lambda **kwargs: _summary()
    )

    result = institutions_poller.handler({}, None)

    (line,) = capsys.readouterr().out.strip().splitlines()
    assert json.loads(line) == result
    assert result["ok"] is True and result["documents"] == 40


def test_handler_raises_when_records_are_invalid(monkeypatch, capsys):
    monkeypatch.setattr(institutions_poller, "_client", lambda: object())
    invalid = [{"key": "institutions/docs/x.json", "error": "schema_version 2 is not 1"}]
    monkeypatch.setattr(
        institutions_poller.institutions_projection,
        "reconcile",
        lambda **kwargs: _summary(invalid=invalid),
    )

    with pytest.raises(RuntimeError, match="invalid institutions records"):
        institutions_poller.handler({}, None)
    assert json.loads(capsys.readouterr().out)["ok"] is False


def test_run_reads_the_bucket_from_the_environment(monkeypatch):
    seen = {}

    def reconcile(**kwargs):
        seen.update(kwargs)
        return _summary()

    monkeypatch.setenv("INSTITUTIONS_BUCKET", "other-bucket")
    monkeypatch.setattr(institutions_poller.institutions_projection, "reconcile", reconcile)

    institutions_poller.run(s3=object())

    assert seen["bucket"] == "other-bucket"


def test_the_poller_keeps_time_after_text_extraction(monkeypatch):
    seen = {}

    def reconcile(**kwargs):
        seen.update(kwargs)
        return _summary()

    monkeypatch.setattr(institutions_poller.institutions_projection, "reconcile", reconcile)

    institutions_poller.run(s3=object(), remaining=lambda: 500.0)

    assert seen["text_seconds_left"]() == 380.0  # 120 s kept for search, alerts and analysis


class _Context:
    def __init__(self, remaining_ms):
        self.remaining_ms = remaining_ms

    def get_remaining_time_in_millis(self):
        return self.remaining_ms


def test_handler_budgets_extraction_from_the_remaining_lambda_time(monkeypatch, capsys):
    seen = {}

    def reconcile(**kwargs):
        seen.update(kwargs)
        return _summary()

    monkeypatch.setattr(institutions_poller, "_client", lambda: object())
    monkeypatch.setattr(institutions_poller.institutions_projection, "reconcile", reconcile)

    institutions_poller.handler({}, _Context(150_000))
    assert seen["extract_budget_seconds"] == 90.0  # 60 s kept for the projection writes
    institutions_poller.handler({}, _Context(30_000))
    assert seen["extract_budget_seconds"] == 10.0
    institutions_poller.handler({}, None)
    assert seen["extract_budget_seconds"] == 200.0
    capsys.readouterr()


class FakeS3:
    """get_object / put_object over a dict: missing keys are 404, `fail_get` keys raise."""

    def __init__(self, objects=None, fail_get=None):
        self.objects = {k: json.dumps(v).encode() for k, v in (objects or {}).items()}
        self.fail_get = dict(fail_get or {})
        self.puts: list[str] = []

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
        self.puts.append(Key)
        self.objects[Key] = Body if isinstance(Body, bytes) else Body.encode()
        return {}

    def json(self, key):
        return json.loads(self.objects[key])


NOW = datetime(2026, 11, 30, 9, 0, tzinfo=UTC)
DOCUMENTS = institutions_poller.institutions_projection.DOCUMENTS_KEY
STATUS = institutions_poller.institutions_projection.STATUS_KEY


def _item(n, *, series_id="gs-insights", hours_ago=1, backfill=False):
    return {
        "doc_id": f"{n:064x}",
        "latest_sha": f"{n + 100:064x}",
        "series_id": series_id,
        "firm": "Goldman Sachs",
        "title": f"Outlook {n}",
        "backfill": backfill,
        "first_seen_at": (NOW - timedelta(hours=hours_ago)).isoformat(timespec="seconds"),
    }


def _projection(items):
    return {"schema_version": 1, "generated_at": NOW.isoformat(), "documents": items}


def _status_file(*, stopped=()):
    return {
        "schema_version": 1,
        "last_collected_at": "2026-11-30T08:53:00+00:00",
        "series": {},
        "stopped": [
            {"series_id": s, "firm": "Stifel", "title": "Sightlines", "status": "blocked"}
            for s in stopped
        ],
    }


def _reconcile_writing(after_items, *, stopped=()):
    def reconcile(*, s3, bucket, now, **kwargs):  # noqa: ARG001
        s3.put_object(Bucket=bucket, Key=DOCUMENTS, Body=json.dumps(_projection(after_items)))
        s3.put_object(Bucket=bucket, Key=STATUS, Body=json.dumps(_status_file(stopped=stopped)))
        return _summary()

    return reconcile


class Dispatch:
    def __init__(self):
        self.calls = []

    def __call__(self, events, **kwargs):
        self.calls.append((events, kwargs))
        return {"enabled": True, "subscriptions": 1, "sent": 1, "failed": 0}


def _settings(*, collection=False, series=()):
    return {"schema_version": 1, "collection": collection, "series": list(series)}


def _state(*, documents=None, stopped_since=None):
    return {
        "schema_version": 1,
        "stopped_since": stopped_since or {},
        "documents": documents if documents is not None else {},
    }


def test_run_sends_followed_series_alerts_through_web_push(monkeypatch):
    old, new = _item(1, hours_ago=3), _item(2)
    s3 = FakeS3(
        {
            DOCUMENTS: _projection([old]),
            institutions_alerts.SETTINGS_KEY: _settings(series=["gs-insights"]),
            institutions_alerts.STATE_KEY: _state(documents={old["doc_id"]: False}),
        }
    )
    dispatch = Dispatch()
    monkeypatch.setattr(
        institutions_poller.institutions_projection, "reconcile", _reconcile_writing([new, old])
    )
    monkeypatch.setattr(institutions_poller.action_push, "dispatch", dispatch)

    result = institutions_poller.run(s3=s3, now=NOW)

    ((events, kwargs),) = dispatch.calls
    assert [e["event_id"] for e in events] == [f"institutions-doc-{new['doc_id']}"]
    assert kwargs == {
        "notification_title": "기관 리서치",
        "digest_url": "/institutions",
        "tag_prefix": "insight-institutions",
    }
    assert result["ok"] is True
    assert result["alerts"] == {
        "events": 1,
        "push": {"enabled": True, "subscriptions": 1, "sent": 1, "failed": 0},
    }


def test_alert_errors_do_not_fail_the_poller(monkeypatch):
    s3 = FakeS3(
        {DOCUMENTS: _projection([])},
        fail_get={institutions_alerts.SETTINGS_KEY: "InternalError"},
    )
    dispatch = Dispatch()
    monkeypatch.setattr(
        institutions_poller.institutions_projection, "reconcile", _reconcile_writing([_item(1)])
    )
    monkeypatch.setattr(institutions_poller.action_push, "dispatch", dispatch)

    result = institutions_poller.run(s3=s3, now=NOW)

    assert result["ok"] is True
    assert "InternalError" in result["alerts"]["error"]
    assert [d["doc_id"] for d in s3.json(DOCUMENTS)["documents"]] == [_item(1)["doc_id"]]
    assert STATUS in s3.objects
    assert dispatch.calls == []


def test_stop_times_are_remembered_so_one_stop_keeps_one_event(monkeypatch):
    s3 = FakeS3(
        {DOCUMENTS: _projection([]), institutions_alerts.SETTINGS_KEY: _settings(collection=True)}
    )
    dispatch = Dispatch()
    monkeypatch.setattr(
        institutions_poller.institutions_projection,
        "reconcile",
        _reconcile_writing([], stopped=["stifel-sightlines"]),
    )
    monkeypatch.setattr(institutions_poller.action_push, "dispatch", dispatch)

    institutions_poller.run(s3=s3, now=NOW)
    institutions_poller.run(s3=s3, now=NOW + timedelta(minutes=10))

    first, second = (events[0]["event_id"] for events, _ in dispatch.calls)
    assert first == second == "institutions-stop-stifel-sightlines-202611300900"
    assert s3.json(institutions_alerts.STATE_KEY)["stopped_since"] == {
        "stifel-sightlines": "2026-11-30T09:00:00+00:00"
    }
    # The first run published the views snapshot, so the second made the first complete stance
    # comparison and the state settled there; a run with nothing new writes nothing.
    s3.puts.clear()
    institutions_poller.run(s3=s3, now=NOW + timedelta(minutes=20))
    assert institutions_alerts.STATE_KEY not in s3.puts  # unchanged state is not rewritten


def test_a_fresh_start_announces_nothing(monkeypatch):
    # No remembered documents (the first run, a lost state file): none is announced.
    s3 = FakeS3({institutions_alerts.SETTINGS_KEY: _settings(series=["gs-insights"])})
    dispatch = Dispatch()
    monkeypatch.setattr(
        institutions_poller.institutions_projection, "reconcile", _reconcile_writing([_item(1)])
    )
    monkeypatch.setattr(institutions_poller.action_push, "dispatch", dispatch)

    result = institutions_poller.run(s3=s3, now=NOW)

    assert dispatch.calls == []
    assert result["alerts"] == {"events": 0, "push": None}


# The runs below go through the real dispatch and its delivery receipts (a temporary APP_DATA);
# only the network send is replaced.
PHONE = "https://push.example.com/send/phone-1"


@pytest.fixture
def push(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    monkeypatch.setenv("WEB_PUSH_PUBLIC_KEY", "test-public-key")
    monkeypatch.setenv("WEB_PUSH_PRIVATE_KEY", "test-private-key")
    notifications.upsert_subscription(PHONE, "p" * 40, "a" * 16)
    sent = {"bodies": [], "fail": 0}

    def send(subscription, payload):
        if sent["fail"]:
            sent["fail"] -= 1
            raise RuntimeError("push service unavailable")
        sent["bodies"].append(payload["body"])

    monkeypatch.setattr(institutions_poller.action_push, "send_to_subscription", send)
    return sent


class Collector:
    """reconcile stand-in: writes the documents and status the next run should see."""

    def __init__(self, items=(), stopped=(), **lists):
        self.items, self.stopped, self.lists = list(items), list(stopped), lists

    def __call__(self, *, s3, bucket, now, **kwargs):  # noqa: ARG002
        status = {**_status_file(stopped=self.stopped), **self.lists}
        s3.put_object(Bucket=bucket, Key=DOCUMENTS, Body=json.dumps(_projection(self.items)))
        s3.put_object(Bucket=bucket, Key=STATUS, Body=json.dumps(status))
        return _summary()


def test_one_stop_is_pushed_once_even_after_a_failed_attempt_in_between(monkeypatch, push):
    s3 = FakeS3({institutions_alerts.SETTINGS_KEY: _settings(collection=True)})
    collector = Collector(stopped=["stifel-sightlines"])
    monkeypatch.setattr(institutions_poller.institutions_projection, "reconcile", collector)

    institutions_poller.run(s3=s3, now=NOW)
    collector.stopped, collector.lists = [], {"failed": ["stifel-sightlines"]}
    institutions_poller.run(s3=s3, now=NOW + timedelta(minutes=10))
    collector.stopped, collector.lists = ["stifel-sightlines"], {}
    institutions_poller.run(s3=s3, now=NOW + timedelta(minutes=20))

    assert push["bodies"] == ["수집 멈춤 · Stifel Sightlines"]


def test_a_stop_from_days_ago_is_not_pushed_when_alerts_are_switched_on(monkeypatch, push):
    s3 = FakeS3({institutions_alerts.SETTINGS_KEY: _settings()})
    monkeypatch.setattr(
        institutions_poller.institutions_projection,
        "reconcile",
        Collector(stopped=["stifel-sightlines"]),
    )

    institutions_poller.run(s3=s3, now=NOW - timedelta(days=3))
    s3.objects[institutions_alerts.SETTINGS_KEY] = json.dumps(_settings(collection=True)).encode()
    result = institutions_poller.run(s3=s3, now=NOW)

    assert push["bodies"] == []
    assert result["alerts"] == {"events": 0, "push": None}


def test_a_new_issue_whose_push_failed_is_sent_on_the_next_run(monkeypatch, push):
    old, new = _item(1, hours_ago=3), _item(2)
    s3 = FakeS3({institutions_alerts.SETTINGS_KEY: _settings(series=["gs-insights"])})
    collector = Collector(items=[old])
    monkeypatch.setattr(institutions_poller.institutions_projection, "reconcile", collector)
    institutions_poller.run(s3=s3, now=NOW - timedelta(minutes=10))  # remembers what is there
    collector.items = [new, old]
    push["fail"] = 1

    first = institutions_poller.run(s3=s3, now=NOW)
    institutions_poller.run(s3=s3, now=NOW + timedelta(minutes=10))
    institutions_poller.run(s3=s3, now=NOW + timedelta(minutes=20))

    assert first["alerts"]["push"]["failed"] == 1
    assert push["bodies"] == ["Goldman Sachs · Outlook 2"]


def test_a_new_issue_is_announced_after_an_alert_step_that_failed(monkeypatch, push):
    old, new = _item(1, hours_ago=3), _item(2)
    s3 = FakeS3({institutions_alerts.SETTINGS_KEY: _settings(series=["gs-insights"])})
    collector = Collector(items=[old])
    monkeypatch.setattr(institutions_poller.institutions_projection, "reconcile", collector)
    institutions_poller.run(s3=s3, now=NOW - timedelta(minutes=10))
    collector.items = [new, old]
    s3.fail_get[institutions_alerts.SETTINGS_KEY] = "InternalError"

    failed = institutions_poller.run(s3=s3, now=NOW)
    del s3.fail_get[institutions_alerts.SETTINGS_KEY]
    institutions_poller.run(s3=s3, now=NOW + timedelta(minutes=10))

    assert "InternalError" in failed["alerts"]["error"]
    assert push["bodies"] == ["Goldman Sachs · Outlook 2"]


def test_analysis_runs_last_and_its_errors_do_not_fail_the_poller(monkeypatch):
    order = []
    seen = {}
    s3 = FakeS3({DOCUMENTS: _projection([])})

    def reconcile(*, s3, bucket, now, **kwargs):  # noqa: ARG001
        order.append("projection")
        return _reconcile_writing([])(s3=s3, bucket=bucket, now=now)

    def alerts(*args):
        order.append("alerts")
        return {"events": 0, "push": None}

    def analysis(*, s3, bucket, now, remaining, api_key):  # noqa: ARG001
        order.append("analysis")
        seen.update(remaining=remaining(), api_key=api_key)
        return {"enabled": True, "reason": "settled", "analyzed": 1}

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(institutions_poller.institutions_projection, "reconcile", reconcile)
    monkeypatch.setattr(institutions_poller, "_alerts", alerts)
    monkeypatch.setattr(institutions_poller.institutions_analyst, "run", analysis)

    result = institutions_poller.run(s3=s3, now=NOW)

    assert order == ["projection", "alerts", "analysis"]
    assert result["analysis"]["analyzed"] == 1
    assert seen["api_key"] == "test-key" and 0 < seen["remaining"] <= 280

    def broken(**kwargs):
        raise RuntimeError("ledger unreadable")

    monkeypatch.setattr(institutions_poller.institutions_analyst, "run", broken)
    result = institutions_poller.run(s3=s3, now=NOW)

    assert result["ok"] is True
    assert result["analysis"] == {"error": "RuntimeError: ledger unreadable"}
    assert STATUS in s3.objects


def test_handler_gives_the_analysis_the_lambda_time_left(monkeypatch, capsys):
    seen = {}
    monkeypatch.setattr(institutions_poller, "_client", lambda: FakeS3())
    monkeypatch.setattr(
        institutions_poller.institutions_projection, "reconcile", lambda **kwargs: _summary()
    )
    monkeypatch.setattr(institutions_poller, "_alerts", lambda *args: {"events": 0, "push": None})

    def analysis(*, remaining, **kwargs):
        seen["remaining"] = remaining()
        return {}

    monkeypatch.setattr(institutions_poller.institutions_analyst, "run", analysis)

    institutions_poller.handler({}, _Context(150_000))
    capsys.readouterr()

    assert seen["remaining"] == 130.0  # 20 s kept for the summary and the document list
