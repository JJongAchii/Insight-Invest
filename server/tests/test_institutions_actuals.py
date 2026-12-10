"""Institutional forecasts against our own data (spec 2026-12-10 §2, §7). Synthetic numbers."""

from datetime import date

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.routers import institutions_briefing as routes
from module import institutions_actuals as actuals
from module import institutions_briefing as briefing
from test_institutions_briefing import NOW, _build, _claims, _item, _publish

client = TestClient(app)

TODAY = date(2026, 12, 8)


@pytest.fixture(autouse=True)
def clear_cache():
    actuals._series_for_bucket.cache_clear()
    yield
    actuals._series_for_bucket.cache_clear()


def _daily(values: dict[str, float]) -> pd.Series:
    return pd.Series(list(values.values()), index=pd.to_datetime(list(values)))


def _level(variable: str, values: dict[str, float]) -> actuals.Actual:
    unit = actuals.UNITS[variable]
    return actuals.Actual(variable, "level", "test source", unit, _daily(values))


def _forecast(value, high=None, *, variable="sp500_level", period="2026", basis="year_end"):
    return {
        "variable": variable,
        "period": period,
        "basis": basis,
        "unit": actuals.UNITS[variable],
        "value": value,
        "value_high": high,
    }


INDEX = _level("sp500_level", {"2026-12-04": 7300.0, "2026-12-08": 7257.08})


def test_a_level_below_a_range_counts_the_change_to_its_low_end():
    result = actuals.check(_forecast(7800, 8000), INDEX, today=TODAY)
    assert result == {
        "state": "open",
        "position": "below",
        "distance": pytest.approx((7800 / 7257.08 - 1) * 100, abs=1e-4),  # +7.5%
        "distance_unit": "pct",
        "period_end": "2026-12-31",
        "weekdays_left": 17,
        "actual": {"value": 7257.08, "date": "2026-12-08"},
    }


def test_a_rate_above_its_range_is_measured_in_points_to_the_high_end():
    rate = _level("us_10y", {"2026-12-07": 5.01})
    result = actuals.check(_forecast(4.25, 4.75, variable="us_10y"), rate, today=TODAY)
    assert (result["state"], result["position"], result["distance_unit"]) == ("open", "above", "pp")
    assert result["distance"] == pytest.approx(-0.26)
    assert result["actual"] == {"value": 5.01, "date": "2026-12-07"}


def test_inside_the_range_has_no_distance():
    yen = _level("usdjpy", {"2026-12-04": 160.55})
    result = actuals.check(_forecast(160, 164, variable="usdjpy"), yen, today=TODAY)
    assert (result["position"], result["distance"]) == ("within", None)
    assert result["distance_unit"] == "pct"


def test_a_point_forecast_is_a_range_of_one_value():
    result = actuals.check(_forecast(8700, period="2027"), INDEX, today=TODAY)
    assert result["position"] == "below"
    assert result["distance"] == pytest.approx((8700 / 7257.08 - 1) * 100, abs=1e-4)
    assert result["period_end"] == "2027-12-31"
    exact = actuals.check(_forecast(7257.08), INDEX, today=TODAY)
    assert (exact["position"], exact["distance"]) == ("within", None)
    high = actuals.check(_forecast(7000), INDEX, today=TODAY)
    assert high["position"] == "above"
    assert high["distance"] == pytest.approx((7000 / 7257.08 - 1) * 100, abs=1e-4)


def test_remaining_weekdays_ignore_holidays():
    assert actuals.weekdays_between(TODAY, date(2026, 12, 31)) == 17
    assert actuals.weekdays_between(date(2026, 12, 31), date(2026, 12, 31)) == 0
    assert actuals.weekdays_between(date(2027, 1, 2), date(2026, 12, 31)) == 0


def test_period_ends_of_years_quarters_and_halves():
    assert actuals.period_end("2026") == date(2026, 12, 31)
    assert actuals.period_end("2027-Q2") == date(2027, 6, 30)
    assert actuals.period_end("2027-Q1") == date(2027, 3, 31)
    assert actuals.period_end("2027-H1") == date(2027, 6, 30)
    assert actuals.period_end("2027-H2") == date(2027, 12, 31)
    assert actuals.period_end("next year") is None


def test_an_ended_period_is_judged_on_its_last_observation():
    closing = _level(
        "sp500_level", {"2026-12-30": 7380.0, "2026-12-31": 7412.0, "2027-01-04": 7500.0}
    )
    result = actuals.check(_forecast(7800, 8000), closing, today=date(2027, 1, 5))
    assert result["state"] == "ended"
    assert result["actual"] == {"value": 7412.0, "date": "2026-12-31"}
    assert result["position"] == "below"
    assert result["distance"] == pytest.approx((7412 / 7800 - 1) * 100, abs=1e-4)  # −4.97
    assert result["weekdays_left"] is None
    inside = actuals.check(_forecast(7400, 7500), closing, today=date(2027, 1, 5))
    assert (inside["position"], inside["distance"]) == ("within", None)
    rate = _level("us_10y", {"2026-12-31": 4.9, "2027-01-04": 4.8})
    above = actuals.check(_forecast(4.25, 4.75, variable="us_10y"), rate, today=date(2027, 1, 5))
    assert above["distance"] == pytest.approx(0.15) and above["distance_unit"] == "pp"


def test_the_end_value_waits_until_the_lake_has_it():
    # The last observation is a week before the end: the lake has not received the year end yet.
    gap = _level("sp500_level", {"2026-12-24": 7300.0, "2027-01-04": 7500.0})
    assert actuals.check(_forecast(7800, 8000), gap, today=date(2027, 1, 5))["state"] == "awaiting"
    # Five days before the end, with the lake already past it (a long holiday): judged.
    holiday = _level("sp500_level", {"2026-12-26": 7300.0, "2027-01-04": 7500.0})
    ended = actuals.check(_forecast(7800, 8000), holiday, today=date(2027, 1, 5))
    assert ended["state"] == "ended" and ended["actual"]["date"] == "2026-12-26"
    # The day before the end, with nothing after it yet: the end value may still arrive.
    early = _level("sp500_level", {"2026-12-30": 7380.0})
    waiting = actuals.check(_forecast(7800, 8000), early, today=date(2027, 1, 1))
    assert (waiting["state"], waiting["actual"]) == ("awaiting", None)
    nothing = _level("sp500_level", {"2027-01-04": 7500.0})
    assert (
        actuals.check(_forecast(7800, 8000), nothing, today=TODAY.replace(year=2027))["state"]
        == "awaiting"
    )


def test_averages_and_rolling_windows_are_not_judged():
    for basis in ("annual_average", "next_12_months", "unclear", "q4_over_q4"):
        result = actuals.check(_forecast(7800, basis=basis), INDEX, today=TODAY)
        assert (result["state"], result["position"], result["distance"]) == (
            "basis_differs",
            None,
            None,
        )
        assert result["actual"] == {"value": 7257.08, "date": "2026-12-08"}


def test_a_macro_rate_is_observed_only_and_a_variable_without_a_source_has_no_data():
    cpi = actuals.Actual(
        "us_cpi", "macro", "FRED CPIAUCSL", "pct", _daily({"2026-09-01": 3.0, "2026-10-01": 2.9})
    )
    result = actuals.check(_forecast(3.0, variable="us_cpi", period="2027"), cpi, today=TODAY)
    assert result["state"] == "observed_only"
    assert (result["position"], result["distance"]) == (None, None)
    assert result["actual"] == {"value": 2.9, "date": "2026-10-01"}
    oil = actuals.load("wti")
    assert oil.kind == "none"
    assert actuals.check(_forecast(80, 90, variable="wti"), oil, today=TODAY)["state"] == "no_data"


def test_a_unit_other_than_the_sources_is_not_compared():
    forecast = {**_forecast(7800, 8000), "unit": "usd"}
    assert actuals.check(forecast, INDEX, today=TODAY)["state"] == "no_data"


def _fred_lake(monkeypatch, frames: dict[str, pd.Series]):
    calls = []

    def load_fred(series, start=None, end=None):
        calls.append(tuple(series))
        missing = set(series) - set(frames)
        if missing:
            raise KeyError(f"레이크에 없는 FRED 시리즈: {sorted(missing)}")
        return pd.DataFrame({name: frames[name] for name in series})

    monkeypatch.setattr(actuals.qdata_api, "load_fred", load_fred)
    return calls


def test_fed_funds_upper_reads_dfedtaru_once_quant_data_has_it(monkeypatch):
    _fred_lake(monkeypatch, {"DFEDTARU": _daily({"2026-12-08": 4.0, "2026-12-09": 3.75})})
    fed = actuals.load("fed_funds_upper")
    assert (fed.kind, fed.source, fed.unit) == ("level", "FRED DFEDTARU", "pct")
    result = actuals.check(_forecast(3.75, variable="fed_funds_upper"), fed, today=TODAY)
    assert (result["state"], result["position"]) == ("open", "within")
    assert result["distance_unit"] == "pp"
    cut = actuals.check(_forecast(3.5, variable="fed_funds_upper"), fed, today=TODAY)
    assert cut["position"] == "above" and cut["distance"] == pytest.approx(-0.25)


def test_fed_funds_upper_has_no_data_before_quant_data_collects_it(monkeypatch):
    calls = _fred_lake(monkeypatch, {})
    fed = actuals.load("fed_funds_upper")
    assert (fed.kind, fed.observed) == ("none", None)
    result = actuals.check(_forecast(3.75, variable="fed_funds_upper"), fed, today=TODAY)
    assert result["state"] == "no_data"
    assert actuals.payload(fed) == {
        "variable": "fed_funds_upper",
        "kind": "none",
        "source": None,
        "unit": "pct",
        "latest": None,
        "series": [],
    }
    # A missing series is not read again within the same five-minute bucket.
    actuals.load("fed_funds_upper")
    assert calls == [("DFEDTARU",)]


def test_reads_are_cached_for_five_minutes(monkeypatch):
    clock = [600.0]
    monkeypatch.setattr(actuals.time, "time", lambda: clock[0])
    values = {"DGS10": _daily({"2026-12-07": 5.01})}
    calls = _fred_lake(monkeypatch, values)
    assert actuals.series("us_10y").iloc[-1] == 5.01
    clock[0] = 899.0
    values["DGS10"] = _daily({"2026-12-08": 4.99})
    assert actuals.series("us_10y").iloc[-1] == 5.01
    clock[0] = 900.0
    assert actuals.series("us_10y").iloc[-1] == 4.99
    assert len(calls) == 2


def test_a_failing_source_degrades_to_none(monkeypatch):
    def unavailable(*args, **kwargs):
        raise OSError("mirror unavailable")

    monkeypatch.setattr(actuals.qdata_api, "load_prices", unavailable)
    index = actuals.load("sp500_level")
    assert index.kind == "none"
    assert actuals.payload(index)["latest"] is None


def test_level_sources_read_the_named_series(monkeypatch):
    days = pd.to_datetime(["2026-12-07", "2026-12-08"])
    prices = pd.DataFrame({("adj_close", "^GSPC"): [7300.0, 7257.08]}, index=days)
    prices.columns = pd.MultiIndex.from_tuples(prices.columns)
    seen = {}

    def load_prices(tickers, start=None, end=None, fields=()):
        seen["prices"] = (tickers, fields)
        return prices

    def load_krx_index_prices(start=None, end=None, codes=None):
        seen["krx"] = codes
        return pd.DataFrame({"date": days, "index_code": "1001", "close": [5223.94, 5328.41]})

    def load_ecos(series, start=None, end=None):
        seen["ecos"] = series
        return pd.DataFrame({"usdkrw": [1317.3, 1315.2]}, index=days)

    monkeypatch.setattr(actuals.qdata_api, "load_prices", load_prices)
    monkeypatch.setattr(actuals.qdata_api, "load_krx_index_prices", load_krx_index_prices)
    monkeypatch.setattr(actuals.qdata_api, "load_ecos", load_ecos)
    assert actuals.payload(actuals.load("sp500_level"))["latest"] == {
        "value": 7257.08,
        "date": "2026-12-08",
    }
    kospi = actuals.payload(actuals.load("kospi"))
    assert kospi["latest"] == {"value": 5328.41, "date": "2026-12-08"}
    won = actuals.payload(actuals.load("usdkrw"))
    assert won["latest"] == {"value": 1315.2, "date": "2026-12-08"}
    assert seen == {
        "prices": (["^GSPC"], ("adj_close",)),
        "krx": ["1001"],
        "ecos": ["usdkrw"],
    }


def test_macro_rates_are_year_over_year_by_date(monkeypatch):
    months = pd.date_range("2025-01-01", "2026-10-01", freq="MS")
    cpi = pd.Series([300.0 + n for n in range(len(months))], index=months)
    cpi = cpi.drop(pd.Timestamp("2025-09-01"))  # a missing month leaves a gap, not a shifted rate
    quarters = pd.date_range("2025-01-01", "2026-07-01", freq="QS")
    gdp = pd.Series([100.0, 101.0, 102.0, 103.0, 102.0, 103.0, 104.0], index=quarters)
    _fred_lake(monkeypatch, {"CPIAUCSL": cpi, "GDPC1": gdp})

    rate = actuals.load("us_cpi")
    assert (rate.kind, rate.unit) == ("macro", "pct")
    latest = actuals.payload(rate)["latest"]
    assert latest == {"value": round((321 / 309 - 1) * 100, 4), "date": "2026-10-01"}
    assert pd.Timestamp("2026-09-01") not in rate.observed.index
    assert actuals.payload(rate)["series"] == []
    growth = actuals.payload(actuals.load("us_real_gdp"))["latest"]
    assert growth == {"value": round((104 / 102 - 1) * 100, 4), "date": "2026-07-01"}


def test_the_chart_line_is_two_years_of_weekly_closes_ending_on_the_latest_day():
    days = pd.bdate_range("2024-06-03", "2026-12-08")
    values = pd.Series(range(len(days)), index=days, dtype=float)
    line = actuals.Actual("sp500_level", "level", "test", "index", values)
    weekly = actuals.payload(line)["series"]
    assert weekly[-1] == {"date": "2026-12-08", "value": float(len(days) - 1)}
    assert weekly[-2]["date"] == "2026-12-04"  # a Friday
    assert weekly[0]["date"] >= "2024-12-08"
    assert len(weekly) in (105, 106)


def test_attach_reads_each_variable_once_and_keeps_the_forecast(monkeypatch):
    loads = []

    def load(variable):
        loads.append(variable)
        if variable == "sp500_level":
            return INDEX
        return actuals.Actual(variable, "none", None, None, None)

    monkeypatch.setattr(actuals, "load", load)
    forecasts = [
        _forecast(7800, 8000),
        _forecast(8700, period="2027"),
        _forecast(80, 90, variable="wti"),
    ]
    checked = actuals.attach(forecasts, today=TODAY)
    assert sorted(loads) == ["sp500_level", "wti"]
    assert [row["check"]["state"] for row in checked] == ["open", "open", "no_data"]
    assert checked[0]["value"] == 7800 and "check" not in forecasts[0]
    assert actuals.attach([], today=TODAY) == []


# GET /institutions/forecasts


def _sp500(value, high=None, *, period="2026", basis="year_end"):
    return {
        **_forecast(value, high, period=period, basis=basis),
        "comparable": basis != "unclear",
        "speaker": "house",
        "evidence": [{"page": 4, "text": "A synthetic sentence with a synthetic number."}],
    }


@pytest.fixture
def board(monkeypatch):
    first = _item(1, days=3, firm="Firm A", view_count=0, forecast_count=2)
    second = _item(2, days=2, firm="Firm B", view_count=0, forecast_count=1)
    docs, s3, _ = _publish(
        (first, _claims(first, forecasts=[_sp500(7800, 8000), _sp500(7900, basis="unclear")])),
        (second, _claims(second, forecasts=[_sp500(8700, period="2027")])),
    )
    monkeypatch.setattr(
        routes, "_briefing", lambda horizon, korea: _build(docs, s3, horizon=horizon, korea=korea)
    )
    monkeypatch.setattr(actuals, "kst_today", lambda: TODAY)


def test_the_forecasts_screen_gets_the_actual_and_a_check_per_forecast(board, monkeypatch):
    days = pd.bdate_range("2024-11-01", "2026-12-08")
    line = pd.Series([7000.0] * (len(days) - 1) + [7257.08], index=days)
    monkeypatch.setattr(
        actuals, "series", lambda variable: line if variable == "sp500_level" else None
    )

    response = client.get("/institutions/forecasts", params={"variable": "sp500_level"})

    assert response.status_code == 200
    body = response.json()
    actual = body["actual"]
    assert {key: actual[key] for key in ("variable", "kind", "source", "unit", "latest")} == {
        "variable": "sp500_level",
        "kind": "level",
        "source": "S&P 500 지수(^GSPC)",
        "unit": "index",
        "latest": {"value": 7257.08, "date": "2026-12-08"},
    }
    assert actual["series"][-1] == {"date": "2026-12-08", "value": 7257.08}
    assert len(actual["series"]) in (105, 106)
    checks = {
        (item["doc"]["firm"], item["period"]): item["check"]
        for group in body["groups"]
        for item in group["items"]
    }
    assert checks[("Firm A", "2026")]["position"] == "below"
    assert checks[("Firm A", "2026")]["weekdays_left"] == 17
    assert checks[("Firm B", "2027")]["state"] == "open"
    (unclear,) = body["other"]
    assert unclear["check"]["state"] == "basis_differs"


def test_a_failing_source_leaves_the_forecasts_screen_open(board, monkeypatch):
    def unavailable(*args, **kwargs):
        raise OSError("mirror unavailable")

    monkeypatch.setattr(actuals.qdata_api, "load_prices", unavailable)

    response = client.get("/institutions/forecasts", params={"variable": "sp500_level"})

    assert response.status_code == 200
    body = response.json()
    assert (body["actual"]["kind"], body["actual"]["latest"], body["actual"]["series"]) == (
        "none",
        None,
        [],
    )
    states = {item["check"]["state"] for group in body["groups"] for item in group["items"]}
    assert states == {"no_data"}


def test_no_forecasts_at_all_still_answers_with_an_empty_actual(monkeypatch):
    monkeypatch.setattr(
        routes,
        "_briefing",
        lambda horizon, korea: briefing.build([], None, now=NOW, horizon=horizon, korea=korea),
    )

    body = client.get("/institutions/forecasts").json()

    assert body["variable"] is None
    assert body["actual"] == {
        "variable": None,
        "kind": "none",
        "source": None,
        "unit": None,
        "latest": None,
        "series": [],
    }


def test_a_variable_without_forecasts_is_not_read(board, monkeypatch):
    reads = []
    monkeypatch.setattr(actuals, "series", lambda variable: reads.append(variable))

    body = client.get("/institutions/forecasts", params={"variable": "kospi"}).json()

    assert reads == []
    assert (body["groups"], body["other"]) == ([], [])
    assert body["actual"] == {
        "variable": "kospi",
        "kind": "none",
        "source": None,
        "unit": "index",
        "latest": None,
        "series": [],
    }


def test_the_overview_counts_the_whole_week_of_changes(monkeypatch):
    def event(n, before=True):
        return {"before": {"n": n} if before else None, "after": {"n": n}}

    week = {
        "state": "ready",
        "generated_at": None,
        "topics": [],
        "week_views": [event(n, before=n % 2 == 0) for n in range(14)],
        "week_forecasts": [event(n) for n in range(3)],
        "recent": [],
        "korea": [],
    }
    monkeypatch.setattr(routes, "_briefing", lambda horizon, korea: week)

    body = client.get("/institutions/overview").json()

    assert (len(body["view_changes"]), body["view_change_count"]) == (12, 14)
    assert (len(body["forecast_changes"]), body["forecast_change_count"]) == (3, 3)
