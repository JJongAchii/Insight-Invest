from datetime import UTC, datetime, timedelta

import pytest

from module.institutions_alerts import (
    COLLECTOR_STALL,
    NEW_DOC_WINDOW,
    AlertSettings,
    alert_events,
    parse_settings,
    settings_payload,
)

NOW = datetime(2026, 11, 30, 9, 0, tzinfo=UTC)
ON = AlertSettings(collection=True)


def _status(*, stopped=(), last_collected_at="2026-11-30T08:53:00+00:00"):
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


def test_alerts_are_off_by_default():
    settings = parse_settings(None)

    events, stopped_since = alert_events(
        settings=settings,
        status=_status(stopped=[STIFEL], last_collected_at="2026-11-28T00:00:00+00:00"),
        added=[_doc(1)],
        stopped_since={},
        now=NOW,
    )

    assert settings == AlertSettings(collection=False, series=frozenset())
    assert events == []
    assert stopped_since == {"stifel-sightlines": "2026-11-30T09:00:00+00:00"}


def test_a_stopped_series_alerts_once_per_stop():
    first, since = alert_events(
        settings=ON, status=_status(stopped=[STIFEL]), added=[], stopped_since={}, now=NOW
    )
    again, since = alert_events(
        settings=ON,
        status=_status(stopped=[STIFEL]),
        added=[],
        stopped_since=since,
        now=NOW + timedelta(minutes=10),
    )
    cleared, since = alert_events(
        settings=ON,
        status=_status(),
        added=[],
        stopped_since=since,
        now=NOW + timedelta(minutes=20),
    )
    later, _ = alert_events(
        settings=ON,
        status=_status(stopped=[STIFEL]),
        added=[],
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
    assert [e["event_id"] for e in again] == [first[0]["event_id"]]
    assert cleared == []
    assert [e["event_id"] for e in later] == ["institutions-stop-stifel-sightlines-202611301100"]


def test_a_silent_collector_alerts_after_26_hours():
    quiet = NOW - timedelta(hours=25)
    silent = NOW - timedelta(hours=27)

    none, _ = alert_events(
        settings=ON,
        status=_status(last_collected_at=quiet.isoformat()),
        added=[],
        stopped_since={},
        now=NOW,
    )
    one, _ = alert_events(
        settings=ON,
        status=_status(last_collected_at=silent.isoformat()),
        added=[],
        stopped_since={},
        now=NOW,
    )

    assert COLLECTOR_STALL == timedelta(hours=26)
    assert none == []
    assert one == [
        {
            "event_id": "institutions-stall-2026112906",
            "title": "기관 수집기가 27시간째 새 기록이 없습니다",
            "link": "/institutions",
            "severity": "high",
            "state": "new",
        }
    ]


def test_followed_series_new_issue_alerts_but_backfill_and_old_do_not():
    settings = AlertSettings(series=frozenset({"gs-insights"}))
    fresh = _doc(1)
    added = [
        fresh,
        _doc(2, backfill=True),
        _doc(3, age=NEW_DOC_WINDOW + timedelta(minutes=1)),
        _doc(4, series_id="pimco-insights"),
    ]

    events, _ = alert_events(
        settings=settings, status=_status(), added=added, stopped_since={}, now=NOW
    )

    assert events == [
        {
            "event_id": f"institutions-doc-{fresh['doc_id']}",
            "title": "Goldman Sachs · Outlook 1",
            "link": f"/institutions/docs/{fresh['doc_id']}",
            "severity": "medium",
            "state": "new",
        }
    ]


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
