from datetime import UTC, datetime, timedelta

import pytest

from module.institutions_alerts import (
    ALERT_WINDOW,
    COLLECTOR_STALL,
    NEW_DOC_WINDOW,
    AlertSettings,
    alert_events,
    issue_events,
    parse_settings,
    settings_payload,
)

NOW = datetime(2026, 11, 30, 9, 0, tzinfo=UTC)
ON = AlertSettings(collection=True)
GS = AlertSettings(series=frozenset({"gs-insights"}))


def _status(*, stopped=(), last_collected_at="2026-11-30T08:53:00+00:00", **lists):
    return {
        "last_collected_at": last_collected_at,
        "stopped": [
            {
                "series_id": series_id,
                "firm": firm,
                "title": title,
                "status": "blocked",
                "reason": "challenge page",
            }
            for series_id, firm, title in stopped
        ],
        **lists,
    }


def _doc(n, *, series_id="gs-insights", backfill=False, age=timedelta(hours=1)):
    return {
        "doc_id": f"{n:064x}",
        "series_id": series_id,
        "firm": "Goldman Sachs",
        "title": f"Outlook {n}",
        "backfill": backfill,
        "first_seen_at": (NOW - age).isoformat(timespec="seconds"),
    }


STIFEL = ("stifel-sightlines", "Stifel", "Sightlines")


def _ids(events):
    return [event["event_id"] for event in events]


def test_alerts_are_off_by_default():
    settings = parse_settings(None)

    events, stopped_since = alert_events(
        settings=settings,
        status=_status(stopped=[STIFEL], last_collected_at="2026-11-28T00:00:00+00:00"),
        stopped_since={},
        now=NOW,
    )
    issues, tracked = issue_events(settings=settings, documents=[_doc(1)], tracked={}, now=NOW)

    assert settings == AlertSettings(collection=False, series=frozenset())
    assert events == [] and issues == []
    assert stopped_since == {"stifel-sightlines": "2026-11-30T09:00:00+00:00"}
    assert tracked == {_doc(1)["doc_id"]: False}


def test_a_stopped_series_alerts_once_per_stop():
    first, since = alert_events(
        settings=ON, status=_status(stopped=[STIFEL]), stopped_since={}, now=NOW
    )
    again, since = alert_events(
        settings=ON,
        status=_status(stopped=[STIFEL]),
        stopped_since=since,
        now=NOW + timedelta(minutes=10),
    )
    cleared, since = alert_events(
        settings=ON, status=_status(), stopped_since=since, now=NOW + timedelta(minutes=20)
    )
    later, _ = alert_events(
        settings=ON,
        status=_status(stopped=[STIFEL]),
        stopped_since=since,
        now=NOW + timedelta(hours=2),
    )

    assert first == [
        {
            "event_id": "institutions-stop-stifel-sightlines-202611300900",
            "title": "수집 멈춤 · Stifel Sightlines",
            "link": "/institutions",
            "severity": "high",
            "state": "new",
        }
    ]
    assert _ids(again) == _ids(first)
    assert cleared == []
    assert _ids(later) == ["institutions-stop-stifel-sightlines-202611301100"]


@pytest.mark.parametrize(
    "gap", [{"failed": ["stifel-sightlines"]}, {"unreadable": ["stifel-sightlines"]}]
)
def test_a_stop_survives_a_run_where_its_series_failed_or_could_not_be_read(gap):
    # Neither a failed attempt nor an unreadable health file says the series recovered.
    first, since = alert_events(
        settings=ON, status=_status(stopped=[STIFEL]), stopped_since={}, now=NOW
    )
    during, since = alert_events(
        settings=ON, status=_status(**gap), stopped_since=since, now=NOW + timedelta(minutes=10)
    )
    back, since = alert_events(
        settings=ON,
        status=_status(stopped=[STIFEL]),
        stopped_since=since,
        now=NOW + timedelta(minutes=20),
    )

    assert during == []
    assert _ids(back) == _ids(first)
    assert since == {"stifel-sightlines": "2026-11-30T09:00:00+00:00"}


def test_an_old_stop_is_not_announced_when_alerts_are_switched_on():
    # Stop times are kept while alerts are off; a stop older than the window is not news.
    began = (NOW - ALERT_WINDOW - timedelta(minutes=1)).isoformat(timespec="seconds")

    events, since = alert_events(
        settings=ON,
        status=_status(stopped=[STIFEL]),
        stopped_since={"stifel-sightlines": began},
        now=NOW,
    )

    assert events == []
    assert since == {"stifel-sightlines": began}


def test_a_silent_collector_alerts_after_26_hours_for_a_day():
    def stall(hours):
        events, _ = alert_events(
            settings=ON,
            status=_status(last_collected_at=(NOW - timedelta(hours=hours)).isoformat()),
            stopped_since={},
            now=NOW,
        )
        return events

    assert COLLECTOR_STALL == timedelta(hours=26)
    assert stall(25) == []
    assert stall(27) == [
        {
            "event_id": "institutions-stall-2026112906",
            "title": "기관 수집기가 27시간째 새 기록이 없습니다",
            "link": "/institutions",
            "severity": "high",
            "state": "new",
        }
    ]
    assert stall(26 + 24 + 1) == []  # already a day old: not announced on switch-on


def test_followed_series_new_issue_alerts_but_backfill_and_old_do_not():
    fresh = _doc(1)
    documents = [
        fresh,
        _doc(2, backfill=True),
        _doc(3, age=NEW_DOC_WINDOW + timedelta(minutes=1)),
        _doc(4, series_id="pimco-insights"),
    ]

    events, tracked = issue_events(settings=GS, documents=documents, tracked={}, now=NOW)

    assert events == [
        {
            "event_id": f"institutions-doc-{fresh['doc_id']}",
            "title": "Goldman Sachs · Outlook 1",
            "link": f"/institutions/docs/{fresh['doc_id']}",
            "severity": "medium",
            "state": "new",
        }
    ]
    # documents older than the window are not remembered: they can never be announced
    assert tracked == {_doc(1)["doc_id"]: True, _doc(2)["doc_id"]: False, _doc(4)["doc_id"]: False}


def test_an_announced_issue_is_offered_again_until_it_leaves_the_window():
    # Offered on every run while young, so a failed send is retried; receipts stop repeats.
    fresh = _doc(1, age=timedelta(hours=1))
    _, tracked = issue_events(settings=GS, documents=[fresh], tracked={}, now=NOW)

    again, tracked = issue_events(
        settings=GS, documents=[fresh], tracked=tracked, now=NOW + timedelta(hours=1)
    )
    unfollowed, _ = issue_events(
        settings=AlertSettings(), documents=[fresh], tracked=tracked, now=NOW + timedelta(hours=2)
    )
    expired, tracked = issue_events(
        settings=GS, documents=[fresh], tracked=tracked, now=NOW + NEW_DOC_WINDOW
    )

    assert _ids(again) == [f"institutions-doc-{fresh['doc_id']}"]
    assert unfollowed == []
    assert expired == [] and tracked == {}


def test_following_a_series_does_not_announce_issues_already_seen():
    seen = _doc(1)
    _, tracked = issue_events(settings=AlertSettings(), documents=[seen], tracked={}, now=NOW)

    events, tracked = issue_events(
        settings=GS, documents=[seen], tracked=tracked, now=NOW + timedelta(minutes=10)
    )

    assert events == []
    assert tracked == {seen["doc_id"]: False}


def test_a_fresh_start_announces_nothing():
    # No remembered documents (the first run, a lost state file): every young document is
    # remembered unannounced, so a later run announces only what it sees first.
    events, tracked = issue_events(settings=GS, documents=[_doc(1)], tracked=None, now=NOW)
    later, _ = issue_events(
        settings=GS, documents=[_doc(2), _doc(1)], tracked=tracked, now=NOW + timedelta(minutes=10)
    )

    assert events == []
    assert tracked == {_doc(1)["doc_id"]: False}
    assert _ids(later) == [f"institutions-doc-{_doc(2)['doc_id']}"]


@pytest.mark.parametrize(
    "payload",
    [
        [],
        "on",
        {"schema_version": 2, "collection": True},
        {"schema_version": 1, "collection": "yes"},
        {"schema_version": 1, "series": "gs-insights"},
        {"schema_version": 1, "collection": True, "series": ["../app/watchlist"]},
        {"schema_version": 1, "collection": True, "series": [7]},
    ],
)
def test_bad_settings_mean_off(payload):
    assert parse_settings(payload) == AlertSettings()


def test_settings_payload_round_trips():
    settings = AlertSettings(collection=True, series=frozenset({"pimco-insights", "gs-insights"}))

    payload = settings_payload(settings, NOW)

    assert payload == {
        "schema_version": 1,
        "collection": True,
        "series": ["gs-insights", "pimco-insights"],
        "updated_at": "2026-11-30T09:00:00+00:00",
    }
    assert parse_settings(payload) == settings
