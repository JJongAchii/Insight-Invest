from datetime import UTC, datetime, timedelta

import pytest

from module.institutions_alerts import (
    ALERT_WINDOW,
    COLLECTOR_STALL,
    DECISION_KEEP,
    NEW_DOC_WINDOW,
    STANCE_WINDOW,
    AlertSettings,
    alert_events,
    is_annual_outlook,
    issue_events,
    outlook_events,
    parse_settings,
    settings_payload,
    stance_events,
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
        "topics": [],
        "outlooks": False,
        "updated_at": "2026-11-30T09:00:00+00:00",
    }
    assert parse_settings(payload) == settings


FED = AlertSettings(topics=frozenset({"fed_policy"}))
OUTLOOKS = AlertSettings(outlooks=True)
DECIDED_AT = NOW.isoformat(timespec="seconds")


def _change(n=1, *, topic="fed_policy", topic_name="연준 정책", horizon="tactical", **overrides):
    change = {
        "id": f"institutions-stance-{n:016x}",
        "firm": "J.P. Morgan",
        "topic": topic,
        "topic_name": topic_name,
        "horizon": horizon,
        "before": "동결",
        "after": "인하 지속",
        "doc_id": f"{n:064x}",
        "first_seen_at": (NOW - timedelta(hours=1)).isoformat(timespec="seconds"),
        "backfill": False,
    }
    change.update(overrides)
    return change


def _outlook(title, *, n=7, seen=NOW, **overrides):
    item = {
        "doc_id": f"{n:064x}",
        "firm": "Morgan Stanley",
        "series_id": "ms-investment-outlooks",
        "title": title,
        "house_view": True,
        "is_data": False,
        "backfill": False,
        "first_seen_at": seen.isoformat(timespec="seconds"),
    }
    item.update(overrides)
    return item


def test_new_settings_default_off_and_round_trip():
    v1 = {"schema_version": 1, "collection": True, "series": ["gs-insights"]}
    old = parse_settings(v1)
    assert (old.collection, old.series, old.topics, old.outlooks) == (
        True,
        frozenset({"gs-insights"}),
        frozenset(),
        False,
    )
    full = AlertSettings(
        series=frozenset({"gs-insights"}),
        topics=frozenset({"fed_policy", "us_equities"}),
        outlooks=True,
    )
    payload = settings_payload(full, NOW)
    assert payload["topics"] == ["fed_policy", "us_equities"] and payload["outlooks"] is True
    assert parse_settings(payload) == full
    for bad in (
        {**v1, "topics": "fed_policy"},
        {**v1, "outlooks": "yes"},
        {**v1, "topics": ["Fed Policy!"]},
    ):
        assert parse_settings(bad) == AlertSettings()


def test_a_followed_topic_change_is_announced_with_its_stances():
    changes = [_change(1), _change(2, horizon="strategic")]

    events, decided = stance_events(settings=FED, changes=changes, decided={}, now=NOW)

    assert [e["title"] for e in events] == [
        "J.P. Morgan · 연준 정책: 동결 → 인하 지속",
        "J.P. Morgan · 연준 정책: 동결 → 인하 지속 · 장기",
    ]
    assert _ids(events) == [_change(1)["id"], _change(2)["id"]]
    assert (events[0]["link"], events[0]["severity"]) == (f"/institutions/docs/{1:064x}", "medium")
    assert decided[_change(1)["id"]] == {"announce": True, "at": DECIDED_AT}


def test_switching_a_topic_on_does_not_announce_changes_already_seen():
    _, decided = stance_events(settings=AlertSettings(), changes=[_change(1)], decided={}, now=NOW)

    events, _ = stance_events(
        settings=FED, changes=[_change(1)], decided=decided, now=NOW + timedelta(minutes=10)
    )

    assert events == []


def test_backfill_old_or_unfollowed_changes_are_not_announced():
    old_seen = (NOW - STANCE_WINDOW - timedelta(hours=1)).isoformat(timespec="seconds")
    changes = [
        _change(1, backfill=True),
        _change(2, first_seen_at=old_seen),
        _change(3, topic="oil", topic_name="원유"),
    ]

    events, decided = stance_events(settings=FED, changes=changes, decided={}, now=NOW)

    assert events == []
    assert _change(2)["id"] not in decided  # too old to ever be news: nothing to remember
    assert not any(entry["announce"] for entry in decided.values())


def test_a_fresh_state_announces_no_stance_change():
    events, decided = stance_events(settings=FED, changes=[_change(1)], decided=None, now=NOW)

    assert events == []
    assert decided == {_change(1)["id"]: {"announce": False, "at": DECIDED_AT}}


def test_an_announced_change_is_offered_for_a_day_and_forgotten_after_two_weeks():
    _, decided = stance_events(settings=FED, changes=[_change(1)], decided={}, now=NOW)

    later, _ = stance_events(
        settings=FED, changes=[_change(1)], decided=decided, now=NOW + timedelta(hours=23)
    )
    gone, kept = stance_events(
        settings=FED, changes=[_change(1)], decided=decided, now=NOW + timedelta(hours=25)
    )
    _, forgotten = stance_events(
        settings=FED, changes=[], decided=decided, now=NOW + DECISION_KEEP + timedelta(days=1)
    )

    assert _ids(later) == [_change(1)["id"]]
    assert gone == [] and _change(1)["id"] in kept
    assert forgotten == {}


def test_an_incomplete_comparison_changes_nothing():
    decided = {_change(1)["id"]: {"announce": True, "at": DECIDED_AT}}

    events, kept = stance_events(settings=FED, changes=None, decided=decided, now=NOW)

    assert events == [] and kept == decided


def test_an_incomplete_first_comparison_stays_a_first_run():
    # Nothing remembered yet and nothing to compare: remembering {} would make the next
    # complete run announce changes that were there before anyone followed them.
    events, kept = stance_events(settings=FED, changes=None, decided=None, now=NOW)

    assert events == [] and kept is None


@pytest.mark.parametrize(
    ("title", "overrides", "expected"),
    [
        ("2027 Year-Ahead Investment Outlook", {}, True),
        ("Global Investment Outlook 2027", {}, True),
        ("Outlook 2027 The Price of Progress", {}, True),
        ("2027 Global Investment Outlook", {}, True),
        ("Charting the Year Ahead: Investment Ideas for 2027", {}, True),
        ("UK Outlook 2027: Cyclical Headwinds, Strengthening Fundamentals", {}, True),
        ("Monthly Economic Outlook", {}, False),
        ("Q4 2026 Equity Market Outlook", {}, False),
        ("Capital Market Outlook", {}, False),
        ("2026 Midyear Outlook", {}, False),
        ("Global Market Outlook", {}, False),
        ("AI and jobs: Still in an ATM phase", {}, False),
        (
            "Steady Global Economic Growth in 2027 Outlook But Risks Tilted to Down",
            {"house_view": False},
            False,
        ),
        ("2027 Global Investment Outlook", {"backfill": True}, False),
        ("2026 Outlook", {"first_seen_at": "2027-01-05T09:00:00+00:00"}, False),
        ("2027 Outlook", {"first_seen_at": "2027-01-05T09:00:00+00:00"}, True),
        # A year that dates part of a year or a day is not the year an outlook covers.
        ("Fourth Quarter 2026 Equity Outlook", {}, False),
        ("4Q 2026 Outlook", {}, False),
        ("2026 Q4 Outlook", {}, False),
        ("2026 Mid Year Outlook", {}, False),
        ("Half year outlook 2026", {}, False),
        ("Semi-annual Outlook 2026", {}, False),
        ("Outlook for the second half of 2026", {}, False),
        ("December 2026 Market Outlook", {}, False),
        ("Fall 2026 Investment Outlook", {}, False),
        ("Market Outlook | December 1, 2026", {}, False),
        ("Outlook 2027 | December 1, 2026", {}, True),
        ("2027 Outlook: Recovery in the second half", {}, True),
    ],
)
def test_annual_outlook_titles(title, overrides, expected):
    assert is_annual_outlook(_outlook(title, **overrides)) is expected


def test_an_outlook_waits_for_its_conclusion_up_to_twelve_hours():
    doc = _outlook("2027 Global Investment Outlook: The Year to Embrace Risk")
    lead = "위험자산을 늘릴 해로 봅니다."
    _, tracked = outlook_events(settings=OUTLOOKS, documents=[doc], leads={}, tracked={}, now=NOW)

    waiting, _ = outlook_events(
        settings=OUTLOOKS, documents=[doc], leads={}, tracked=tracked, now=NOW + timedelta(hours=11)
    )
    ready, _ = outlook_events(
        settings=OUTLOOKS,
        documents=[doc],
        leads={doc["doc_id"]: lead},
        tracked=tracked,
        now=NOW + timedelta(hours=2),
    )
    plain, _ = outlook_events(
        settings=OUTLOOKS, documents=[doc], leads={}, tracked=tracked, now=NOW + timedelta(hours=13)
    )
    late, _ = outlook_events(
        settings=OUTLOOKS,
        documents=[doc],
        leads={doc["doc_id"]: lead},
        tracked=tracked,
        now=NOW + timedelta(hours=37),
    )

    name = "Morgan Stanley 2027 전망 · 2027 Global Investment Outlook: The Year to Embrace Risk"
    assert waiting == [] and late == []
    assert [e["title"] for e in ready] == [f"{name} — {lead}"]
    assert [e["title"] for e in plain] == [name]
    assert _ids(ready) == _ids(plain) == [f"institutions-outlook-{doc['doc_id']}"]
    assert ready[0]["link"] == f"/institutions/docs/{doc['doc_id']}"


def test_outlooks_are_decided_once_and_backfill_is_never_announced():
    doc = _outlook("2027 Global Investment Outlook")
    backfill = _outlook("2027 Global Investment Outlook", n=8, backfill=True)
    _, tracked = outlook_events(
        settings=AlertSettings(), documents=[doc], leads={}, tracked={}, now=NOW
    )

    switched_on, _ = outlook_events(
        settings=OUTLOOKS,
        documents=[doc],
        leads={doc["doc_id"]: "결론"},
        tracked=tracked,
        now=NOW + timedelta(minutes=10),
    )
    backfilled, kept = outlook_events(
        settings=OUTLOOKS,
        documents=[backfill],
        leads={backfill["doc_id"]: "결론"},
        tracked={},
        now=NOW,
    )
    _, fresh = outlook_events(settings=OUTLOOKS, documents=[doc], leads={}, tracked=None, now=NOW)

    assert switched_on == [] and backfilled == []
    assert backfill["doc_id"] not in kept
    assert fresh[doc["doc_id"]]["announce"] is False
