import json
from datetime import UTC, datetime, timedelta

import pytest

from app.routers import institutions_briefing as routes
from module import institutions_briefing as briefing
from module.institutions_analyst import analysis_key
from module.institutions_extraction import PROMPT_VERSION
from test_institutions_poller import FakeS3

NOW = datetime(2026, 12, 4, 1, tzinfo=UTC)
EVIDENCE = [{"page": 3, "text": "We expect the Fed to keep rates unchanged."}]


def _item(n, *, days=1, firm="Firm", division="", **fields):
    item = {
        "doc_id": f"{n:064x}",
        "latest_sha": f"{n + 100:064x}",
        "first_seen_at": (NOW - timedelta(days=days)).isoformat(),
        "firm": firm,
        "division": division,
        "title": f"Outlook {n}",
        "series_id": "series",
        "series_title": "Outlook",
        "display": "full",
        "ai_use": "allowed",
        "text_status": "ok",
        "parser_version": "parser",
        "analysis_status": "ok",
        "house_view": True,
        "view_count": 1,
        "topics": ["fed_policy"],
        **fields,
    }
    item["analysis_key"] = analysis_key(item)
    return item


def _view(index, *, horizon="tactical", speaker="house"):
    return {
        "topic": "fed_policy",
        "stance": briefing.TOPIC_BY_ID["fed_policy"].stances[index],
        "stance_index": index,
        "speaker": speaker,
        "horizon": horizon,
        "reason": "연준 정책금리 전망",
        "evidence": EVIDENCE,
    }


def _forecast(value, *, high=None, basis="year_end", period="2027"):
    return {
        "variable": "us_core_pce",
        "period": period,
        "basis": basis,
        "unit": "pct",
        "value": value,
        "value_high": high,
        "comparable": basis != "unclear",
        "speaker": "house",
        "evidence": EVIDENCE,
    }


def _claims(item, *, views=(), forecasts=()):
    return {
        "key": item["analysis_key"],
        "sha256": item["latest_sha"],
        "prompt_version": PROMPT_VERSION,
        "views": list(views),
        "forecasts": list(forecasts),
        "korea_mentions": [],
    }


def _publish(*pairs):
    documents = [item for item, _ in pairs]
    s3 = FakeS3(
        {f"app/institutions/views/{item['latest_sha']}.json": claim for item, claim in pairs}
    )
    result = briefing.refresh(s3=s3, bucket="test", documents=documents, now=NOW, budget_seconds=25)
    return documents, s3, result


def _build(documents, s3, *, horizon="tactical", korea=False):
    return briefing.build(documents, s3.json(briefing.KEY), now=NOW, horizon=horizon, korea=korea)


def _fed(data):
    return next(topic for topic in data["topics"] if topic["id"] == "fed_policy")


def test_latest_stance_uses_current_accepted_house_views_and_one_division():
    live = _item(1, days=2, firm="J.P. Morgan", division="Asset Management", korea=True)
    other_division = _item(2, firm="J.P. Morgan", division="Private Bank")
    opinion = _item(3, days=0, firm=live["firm"], division=live["division"], house_view=False)
    guest = _item(4, firm="Guest firm")
    stale = _item(5, days=91, firm="Older firm")
    docs, s3, result = _publish(
        (live, _claims(live, views=[_view(1), _view(0, horizon="strategic")])),
        (other_division, _claims(other_division, views=[_view(2)])),
        (opinion, _claims(opinion, views=[_view(2)])),
        (guest, _claims(guest, views=[_view(2, speaker="guest")])),
        (stale, _claims(stale, views=[_view(0)])),
    )
    assert result["pending"] == 0
    tactical = _build(docs, s3)
    assert _fed(tactical)["counts"] == [0, 1, 0]
    assert _fed(tactical)["agreement"] is None
    assert [v["doc"]["doc_id"] for v in tactical["opinions"]] == [opinion["doc_id"]]
    assert next(view for view in tactical["views"] if view["doc"]["doc_id"] == stale["doc_id"])[
        "stale"
    ]
    assert _fed(_build(docs, s3, horizon="strategic", korea=True))["counts"] == [
        1,
        0,
        0,
    ]
    live["display"] = "metadata_only"
    assert _fed(_build(docs, s3))["counts"] == [0, 0, 0]


def test_backfill_keeps_the_observed_change_and_a_revision_replaces_the_document():
    old = _item(1, days=6)
    new = _item(2, days=2)
    backfill = _item(3, days=1, backfill=True, issue_date="2026-11-30")
    docs, s3, _ = _publish(
        (old, _claims(old, views=[_view(0)])),
        (new, _claims(new, views=[_view(2)])),
        (backfill, _claims(backfill, views=[_view(1)])),
    )
    data = _build(docs, s3)
    assert _fed(data)["counts"] == [0, 0, 1]
    (change,) = [event for event in data["week_views"] if event["before"]]
    assert (change["before"]["stance_index"], change["after"]["stance_index"]) == (0, 2)
    assert _fed(data)["changes"] == 1
    original_snapshot = s3.json(briefing.KEY)
    new["latest_sha"] = "a" * 64
    new["analysis_key"] = analysis_key(new)
    data = _build(docs, s3)
    assert data["state"] == "updating"
    assert not data["week_views"]
    s3.objects[f"app/institutions/views/{new['latest_sha']}.json"] = json.dumps(
        _claims(new, views=[_view(0)])
    ).encode()
    briefing.refresh(s3=s3, bucket="test", documents=docs, now=NOW, budget_seconds=25)
    assert new["analysis_key"] not in original_snapshot["analyses"]
    assert len(s3.json(briefing.KEY)["analyses"]) == len(docs)
    assert _fed(_build(docs, s3))["counts"] == [1, 0, 0]
    assert _fed(_build(docs, s3))["changes"] == 0


def test_forecast_comparison_separates_basis_range_and_rolling_windows(monkeypatch):
    a = _item(1, days=3, firm="Firm A", view_count=0, forecast_count=1)
    revision = _item(2, firm="Firm A", view_count=0, forecast_count=3)
    b = _item(3, firm="Firm B", view_count=0, forecast_count=1)
    docs, s3, result = _publish(
        (a, _claims(a, forecasts=[_forecast(2.3)])),
        (
            revision,
            _claims(
                revision,
                forecasts=[
                    _forecast(2.4),
                    _forecast(3.0, basis="annual_average"),
                    _forecast(2.9, basis="next_12_months"),
                ],
            ),
        ),
        (b, _claims(b, forecasts=[_forecast(2.5, high=2.8)])),
    )
    assert result == {"analyses": 3, "pending": 0, "wrote": True}
    repeat = briefing.refresh(s3=s3, bucket="test", documents=docs, now=NOW, budget_seconds=25)
    assert not repeat["wrote"]
    monkeypatch.setattr(
        routes,
        "_briefing",
        lambda horizon, korea: _build(docs, s3, horizon=horizon, korea=korea),
    )
    result = routes.get_forecasts("us_core_pce")
    end, average = result["groups"]
    assert (end["basis"], end["median"], end["min"], end["max"]) == (
        "year_end",
        2.4,
        2.4,
        2.8,
    )
    assert average["basis"] == "annual_average"
    assert [row["basis"] for row in result["other"]] == ["next_12_months"]
    (change,) = result["changes"]
    assert (change["before"]["value"], change["after"]["value"]) == (2.3, 2.4)


def test_stance_changes_are_representative_real_changes_for_both_horizons():
    jpm = {"firm": "J.P. Morgan", "division": "Asset Management"}
    old = _item(1, days=6, **jpm)
    new = _item(2, days=1, **jpm)
    bank = {"firm": "J.P. Morgan", "division": "Private Bank"}
    bank_old, bank_new = _item(3, days=6, **bank), _item(4, days=1, **bank)
    first = _item(5, days=1, firm="Solo firm")
    docs, s3, _ = _publish(
        (old, _claims(old, views=[_view(1), _view(1, horizon="strategic")])),
        (new, _claims(new, views=[_view(0), _view(1, horizon="strategic")])),
        (bank_old, _claims(bank_old, views=[_view(2)])),
        (bank_new, _claims(bank_new, views=[_view(0)])),
        (first, _claims(first, views=[_view(2)])),
    )

    (change,) = briefing.stance_changes(docs, s3.json(briefing.KEY), now=NOW)

    assert (change["firm"], change["topic"], change["topic_name"], change["horizon"]) == (
        "J.P. Morgan",
        "fed_policy",
        "연준 정책",
        "tactical",
    )
    assert (change["before"], change["after"], change["doc_id"]) == (
        "동결",
        "인하 지속",
        new["doc_id"],
    )
    assert (change["first_seen_at"], change["backfill"]) == (new["first_seen_at"], False)
    assert change["id"].startswith("institutions-stance-") and len(change["id"]) == 36


@pytest.mark.parametrize(
    ("fields", "held"),
    [
        # 동결 (6 days) → this house view (3 days), still to be analysed → 인하 지속 (1 day). Once it
        # lands the change can move to it, and the change at the newest one would go out twice.
        ({"analysis_status": "pending"}, True),
        ({"analysis_status": "failed"}, True),
        ({"analysis_status": "waiting_budget"}, True),
        ({"analysis_status": "waiting_text"}, True),
        ({"analysis_status": None}, True),  # collected, not reached by the analyst yet
        ({"analysis_key": "an older revision"}, True),  # accepted for an older revision
        ({"analysis_status": "no_text"}, False),  # settled: it never adds a view
        ({"analysis_status": "held"}, False),
        ({"analysis_status": "pending", "house_view": False}, False),
        ({"analysis_status": "pending", "division": "Private Bank"}, False),
        (
            {"analysis_status": "pending", "backfill": True},
            False,
        ),  # a backfill never moves a change
        ({"analysis_status": "pending", "days": 0}, False),  # after the change
        ({"analysis_status": "pending", "days": 8}, False),  # its own change is never announced
    ],
)
def test_a_change_waits_for_an_earlier_house_view_still_to_be_analysed(fields, held):
    jpm = {"firm": "J.P. Morgan", "division": "Asset Management"}
    old, new = _item(1, days=6, **jpm), _item(2, days=1, **jpm)
    docs, s3, _ = _publish(
        (old, _claims(old, views=[_view(1)])), (new, _claims(new, views=[_view(0)]))
    )
    later = {"days": 3, **jpm, **fields}
    key = later.pop("analysis_key", None)
    middle = _item(3, **later)
    if key:
        middle["analysis_key"] = key

    changes = briefing.stance_changes(docs + [middle], s3.json(briefing.KEY), now=NOW)

    assert [change["doc_id"] for change in changes] == ([] if held else [new["doc_id"]])


def test_stance_changes_wait_for_a_complete_snapshot():
    old, new = _item(1, days=6), _item(2, days=1)
    docs, s3, _ = _publish(
        (old, _claims(old, views=[_view(1)])), (new, _claims(new, views=[_view(0)]))
    )
    waiting = _item(3, days=0)  # accepted, but not in the snapshot yet

    assert briefing.stance_changes(docs + [waiting], s3.json(briefing.KEY), now=NOW) is None
    assert briefing.stance_changes(docs, None, now=NOW) is None


def test_a_full_reread_replaces_the_cached_excerpt_analysis():
    item = _item(1, analysis_scope="excerpt")
    docs, s3, _ = _publish((item, {**_claims(item, views=[_view(0)]), "scope": "excerpt"}))
    assert s3.json(briefing.KEY)["analyses"][item["analysis_key"]]["scope"] == "excerpt"

    full = {**_claims(item, views=[_view(2)]), "scope": "full"}
    s3.objects[f"app/institutions/views/{item['latest_sha']}.json"] = json.dumps(full).encode()
    reread = {**item, "analysis_scope": "full"}
    result = briefing.refresh(s3=s3, bucket="test", documents=[reread], now=NOW, budget_seconds=25)

    # Entries carry no time of their own: the new one is known by its claims.
    entry = s3.json(briefing.KEY)["analyses"][item["analysis_key"]]
    assert result["wrote"] and "scope" not in entry
    assert [view["stance_index"] for view in entry["views"]] == [2]


def test_full_analyses_keep_their_cached_entries():
    item = _item(1)  # analysed before scopes were recorded
    claims = _claims(item, views=[_view(1)])
    snapshot = {
        "schema_version": briefing.VERSION,
        "generated_at": NOW.isoformat(),
        "analyses": {item["analysis_key"]: {f: claims[f] for f in briefing.RESULT_FIELDS}},
    }
    result_key = f"app/institutions/views/{item['latest_sha']}.json"
    s3 = FakeS3({briefing.KEY: snapshot}, fail_get={result_key: "AccessDenied"})

    result = briefing.refresh(s3=s3, bucket="test", documents=[item], now=NOW, budget_seconds=25)

    assert result == {"analyses": 1, "pending": 0, "wrote": False} and s3.puts == []
