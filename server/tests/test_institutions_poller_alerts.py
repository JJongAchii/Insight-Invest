"""The poller's alert step with the views screens' data: stance changes and annual outlooks."""

import json

from app import institutions_poller
from module import institutions_alerts, institutions_briefing
from test_institutions_briefing import EVIDENCE, NOW, _claims, _item, _publish, _view
from test_institutions_poller import NOW as ISSUE_NOW
from test_institutions_poller import DOCUMENTS, Dispatch, FakeS3, _projection
from test_institutions_poller import _item as _issue

NOW_TEXT = NOW.isoformat(timespec="seconds")


def _state(**decisions):
    return {"schema_version": 1, "stopped_since": {}, "documents": {}, **decisions}


def _ready(s3, documents, *, settings, state):
    s3.objects[DOCUMENTS] = json.dumps(_projection(documents)).encode()
    s3.objects[institutions_alerts.SETTINGS_KEY] = json.dumps(
        {"schema_version": 1, **settings}
    ).encode()
    s3.objects[institutions_alerts.STATE_KEY] = json.dumps(state).encode()


def _jpm(n, days):
    return _item(n, days=days, firm="J.P. Morgan", division="Asset Management")


def test_the_alert_step_pushes_a_followed_topic_stance_change(monkeypatch):
    old, new = _jpm(1, 6), _jpm(2, 0)
    docs, s3, _ = _publish(
        (old, _claims(old, views=[_view(1)])), (new, _claims(new, views=[_view(0)]))
    )
    _ready(s3, docs, settings={"topics": ["fed_policy"]}, state=_state(stances={}))
    dispatch = Dispatch()
    monkeypatch.setattr(institutions_poller.action_push, "dispatch", dispatch)

    result = institutions_poller._alerts(s3, "test", NOW)

    ((events, _),) = dispatch.calls
    assert [e["title"] for e in events] == ["J.P. Morgan · 연준 정책: 동결 → 인하 지속"]
    assert events[0]["link"] == f"/institutions/docs/{new['doc_id']}"
    assert result["events"] == 1
    assert list(s3.json(institutions_alerts.STATE_KEY)["stances"].values()) == [
        {"announce": True, "at": NOW_TEXT}
    ]


def test_an_incomplete_snapshot_leaves_stance_decisions_alone(monkeypatch):
    old, new = _jpm(1, 6), _jpm(2, 0)
    docs, s3, _ = _publish(
        (old, _claims(old, views=[_view(1)])), (new, _claims(new, views=[_view(0)]))
    )
    remembered = {"institutions-stance-0123456789abcdef": {"announce": False, "at": NOW_TEXT}}
    waiting = _jpm(3, 0)  # accepted, but its result is not in the views snapshot yet
    _ready(
        s3,
        docs + [waiting],
        settings={"topics": ["fed_policy"]},
        state=_state(stances=remembered),
    )
    dispatch = Dispatch()
    monkeypatch.setattr(institutions_poller.action_push, "dispatch", dispatch)

    result = institutions_poller._alerts(s3, "test", NOW)

    assert dispatch.calls == [] and result["events"] == 0
    assert s3.json(institutions_alerts.STATE_KEY)["stances"] == remembered


def test_a_first_run_on_an_incomplete_snapshot_only_remembers_later(monkeypatch):
    old, new = _jpm(1, 6), _jpm(2, 0)
    docs, s3, _ = _publish(
        (old, _claims(old, views=[_view(1)])), (new, _claims(new, views=[_view(0)]))
    )
    waiting = _jpm(3, 0)  # accepted, but its result is not in the views snapshot yet
    # the state an earlier release wrote: no stance decisions at all
    _ready(s3, docs + [waiting], settings={"topics": ["fed_policy"]}, state=_state())
    dispatch = Dispatch()
    monkeypatch.setattr(institutions_poller.action_push, "dispatch", dispatch)

    institutions_poller._alerts(s3, "test", NOW)

    assert s3.json(institutions_alerts.STATE_KEY)["stances"] is None

    s3.objects[DOCUMENTS] = json.dumps(_projection(docs)).encode()  # the snapshot is complete
    institutions_poller._alerts(s3, "test", NOW)

    assert dispatch.calls == []
    assert list(s3.json(institutions_alerts.STATE_KEY)["stances"].values()) == [
        {"announce": False, "at": NOW_TEXT}
    ]


def test_the_alert_step_sends_an_annual_outlook_with_its_conclusion(monkeypatch):
    outlook = _item(
        7,
        days=0,
        firm="Morgan Stanley",
        title="2027 Global Investment Outlook: The Year to Embrace Risk",
    )
    result_file = {
        **_claims(outlook, views=[_view(0)]),
        "summary": [{"text": "위험자산을 늘릴 해로 봅니다.", "evidence": EVIDENCE}],
    }
    docs, s3, _ = _publish((outlook, result_file))
    _ready(s3, docs, settings={"outlooks": True}, state=_state(outlooks={}))
    dispatch = Dispatch()
    monkeypatch.setattr(institutions_poller.action_push, "dispatch", dispatch)

    institutions_poller._alerts(s3, "test", NOW)

    ((events, _),) = dispatch.calls
    assert [e["title"] for e in events] == [
        "Morgan Stanley 2027 전망 · 2027 Global Investment Outlook: The Year to Embrace Risk"
        " — 위험자산을 늘릴 해로 봅니다."
    ]
    assert institutions_briefing.KEY in s3.objects  # the step read the published snapshot


def test_a_failed_stance_comparison_does_not_stop_other_alerts(monkeypatch):
    issue = _issue(2)  # a new issue of a followed series
    s3 = FakeS3()
    _ready(
        s3,
        [issue],
        settings={"series": ["gs-insights"], "topics": ["fed_policy"]},
        state=_state(stances={}),
    )

    def broken(*args, **kwargs):
        raise KeyError("division")

    monkeypatch.setattr(institutions_poller.institutions_briefing, "stance_changes", broken)
    dispatch = Dispatch()
    monkeypatch.setattr(institutions_poller.action_push, "dispatch", dispatch)

    result = institutions_poller._alerts(s3, "test", ISSUE_NOW)

    ((events, _),) = dispatch.calls
    assert [e["event_id"] for e in events] == [f"institutions-doc-{issue['doc_id']}"]
    assert "KeyError" in result["stances_error"]
    assert s3.json(institutions_alerts.STATE_KEY)["stances"] == {}
