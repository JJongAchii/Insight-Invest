import io
import json
from datetime import UTC, datetime, timedelta

import pytest
from botocore.exceptions import ClientError

from app import institutions_poller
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


def test_run_sends_followed_series_alerts_through_web_push(monkeypatch):
    old, new = _item(1, hours_ago=30), _item(2)
    s3 = FakeS3(
        {
            DOCUMENTS: _projection([old]),
            institutions_alerts.SETTINGS_KEY: _settings(series=["gs-insights"]),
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
    s3.puts.clear()
    institutions_poller.run(s3=s3, now=NOW + timedelta(minutes=10))

    first, second = (events[0]["event_id"] for events, _ in dispatch.calls)
    assert first == second == "institutions-stop-stifel-sightlines-202611300900"
    assert s3.json(institutions_alerts.STATE_KEY)["stopped_since"] == {
        "stifel-sightlines": "2026-11-30T09:00:00+00:00"
    }
    assert institutions_alerts.STATE_KEY not in s3.puts  # unchanged state is not rewritten


def test_a_rebuilt_projection_does_not_alert_on_documents_already_there(monkeypatch):
    # documents.json missing before the run: every document looks new, so none is announced
    s3 = FakeS3({institutions_alerts.SETTINGS_KEY: _settings(series=["gs-insights"])})
    dispatch = Dispatch()
    monkeypatch.setattr(
        institutions_poller.institutions_projection, "reconcile", _reconcile_writing([_item(1)])
    )
    monkeypatch.setattr(institutions_poller.action_push, "dispatch", dispatch)

    result = institutions_poller.run(s3=s3, now=NOW)

    assert dispatch.calls == []
    assert result["alerts"] == {"events": 0, "push": None}
