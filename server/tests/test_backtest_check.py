"""백테스트 결과의 점검 (설계 2026-12-30-backtest-check-design.md) — 통화, 첫해, 빠진 시세, 비용, 우연과의 비교."""

import os
import sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from datastore import fx, index_prices  # noqa: E402
from module import analytics  # noqa: E402
from module import backtest_check as bc  # noqa: E402
from module.backtest import US_RETURN_BASIS, Backtest  # noqa: E402
from module.util import calculate_nav  # noqa: E402


def _walk(n_assets=8, years=8, seed=1, start="2015-01-02"):
    idx = pd.bdate_range(start, periods=years * 261)
    rng = np.random.default_rng(seed)
    steps = rng.normal(0.0003, 0.012, (len(idx), n_assets))
    cols = [f"A{i}" for i in range(n_assets)]
    return pd.DataFrame(100 * np.exp(steps.cumsum(axis=0)), index=idx, columns=cols)


def _momentum(price, **kw):
    return Backtest("t").rebalance(price=price, method="momentum", params={"top_n": 2, **kw})


# ---------- 환율 ----------


@pytest.fixture
def usdkrw(monkeypatch):
    s = pd.Series(
        [1000.0, 1100.0, 1200.0], index=pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-05"])
    )
    monkeypatch.setattr(fx, "usdkrw", lambda: s)
    return s


def test_rate_known_between_two_price_days_is_used(usdkrw):
    """1월 3일은 시세가 없는 날이다. 1월 4일은 1월 3일에 나온 환율 1,100으로 바꾼다."""
    price = pd.DataFrame({"SPY": [1.0, 1.0]}, index=pd.to_datetime(["2024-01-02", "2024-01-04"]))
    out = fx.to_krw(price, {"SPY": "US"})
    assert out["SPY"].tolist() == [1000.0, 1100.0]


def test_benchmark_is_turned_into_the_strategy_currency(usdkrw, monkeypatch):
    idx = pd.to_datetime(["2024-01-02", "2024-01-05"])
    wide = pd.DataFrame({"SPY": [100.0, 100.0]}, index=idx)
    monkeypatch.setattr(index_prices.prices, "us_adj_close_wide", lambda *a, **k: wide)
    index = pd.DataFrame({"index_code": "1001", "date": idx, "close": [2400.0, 2400.0]})
    monkeypatch.setattr(
        index_prices.qdata_api,
        "load_krx_index_prices",
        lambda start, end, codes: index if codes == ["1001"] else index.iloc[:0],
    )

    assert index_prices.benchmark_nav("SPY").tolist() == [100.0, 100.0]
    assert index_prices.benchmark_nav("SPY", currency="USD").tolist() == [100.0, 100.0]
    assert index_prices.benchmark_nav("SPY", currency="KRW").tolist() == [100_000.0, 120_000.0]
    assert index_prices.benchmark_nav("KOSPI", currency="KRW").tolist() == [2400.0, 2400.0]
    assert index_prices.benchmark_nav("KOSPI", currency="USD").tolist() == [2.4, 2.0]


# ---------- 빠진 시세 ----------


def test_one_missing_price_does_not_make_a_crash():
    idx = pd.bdate_range("2024-01-02", periods=60)
    price = pd.DataFrame({"A": 100.0, "B": 100.0}, index=idx)
    price.iloc[30, 1] = np.nan
    weight = pd.DataFrame({"A": [0.5], "B": [0.5]}, index=[idx[0]])
    _, nav = calculate_nav(weight, price)
    assert len(nav) == 60
    assert nav["value"].tolist() == [1000.0] * 60


def test_a_price_that_stops_for_good_still_ends_the_curve():
    idx = pd.bdate_range("2024-01-02", periods=60)
    price = pd.DataFrame({"A": 100.0, "B": 100.0}, index=idx)
    price.iloc[40:, 1] = np.nan
    weight = pd.DataFrame({"A": [0.5], "B": [0.5]}, index=[idx[0]])
    _, nav = calculate_nav(weight, price)
    assert nav.index[-1] == idx[39]


# ---------- 기간 수익률 ----------


def test_first_and_last_partial_years_are_kept_and_marked():
    idx = pd.to_datetime(["2008-07-01", "2008-12-31", "2009-12-31", "2010-06-30"])
    nav = pd.Series([1000.0, 600.0, 900.0, 990.0], index=idx)
    out = analytics.period_returns(nav, "Y")
    assert out.index.tolist() == ["2008", "2009", "2010"]
    assert out["ret"].round(10).tolist() == [-0.4, 0.5, 0.1]
    assert out["partial"].tolist() == [True, False, True]


def test_a_year_begun_on_its_first_trading_day_is_full():
    idx = pd.to_datetime(["2023-01-02", "2023-12-28", "2024-12-30"])
    out = analytics.period_returns(pd.Series([1000.0, 1100.0, 1210.0], index=idx), "Y")
    assert out["partial"].tolist() == [False, False]


def test_a_period_that_has_not_passed_is_never_full(monkeypatch):
    """12월 29일에 돌리면 올해는 거래일이 남아 있다. 해가 바뀐 뒤에 같은 기록을 보면 다 찬 해다."""
    nav = pd.Series(
        [1000.0, 1100.0, 1210.0], index=pd.to_datetime(["2023-01-02", "2023-12-28", "2024-12-30"])
    )
    monkeypatch.setattr(analytics, "_today", lambda: pd.Timestamp("2024-12-31"))
    assert analytics.period_returns(nav, "Y")["partial"].tolist() == [False, True]
    assert analytics.period_returns(nav, "M")["partial"].tolist()[-1]
    monkeypatch.setattr(analytics, "_today", lambda: pd.Timestamp("2025-01-01"))
    assert analytics.period_returns(nav, "Y")["partial"].tolist() == [False, False]


def test_the_first_period_counts_the_cost_of_the_first_purchase():
    """첫 매수 비용은 첫날 값에 이미 빠져 있다. 넣은 돈 1,000에서 재야 그 몫이 보인다."""
    idx = pd.to_datetime(["2023-01-02", "2023-12-29"])
    out = analytics.period_returns(pd.Series([990.0, 1089.0], index=idx), "Y", base=1000.0)
    assert out["ret"].round(10).tolist() == [0.089]


def test_yearly_returns_multiply_to_the_whole():
    nav = _walk(1, 5, start="2016-04-04")["A0"] * 10
    out = analytics.period_returns(nav, "Y")
    assert (1 + out["ret"]).prod() == pytest.approx(nav.iloc[-1] / nav.iloc[0])


# ---------- 미래 가격 ----------


def test_momentum_weights_do_not_change_when_the_future_does():
    price = _walk()
    weight = _momentum(price)
    got = bc.future_blind(_momentum, price, weight)
    assert got["cuts"] == 5 and got["changed"] == 0
    assert got["compared"] > 100


def test_a_strategy_that_peeks_one_day_is_caught():
    price = _walk()

    def peek(p):
        return _momentum(p.shift(-1).ffill())

    assert bc.future_blind(peek, price, peek(price))["changed"] > 0


# ---------- 벡터 계산 ----------


@pytest.mark.parametrize("cost_bps", [0.0, 10.0, 30.0])
def test_growth_matches_the_nav_engine(cost_bps):
    price = _walk()
    weight = _momentum(price)
    _, nav = calculate_nav(weight.copy(), price, cost_bps=cost_bps)
    w, r = bc.interval_arrays(weight, price, nav.index[-1])
    growth, turnover = bc.growth(w[None], r, cost_bps)
    assert growth[0] == pytest.approx(nav["value"].iloc[-1] / 1000, rel=1e-12)
    assert turnover[0] > len(weight) * 0.1


def test_growth_keeps_idle_money_as_cash():
    price = _walk(2)
    weight = pd.DataFrame({"A0": [0.3, 0.6]}, index=[price.index[0], price.index[500]])
    _, nav = calculate_nav(weight.copy(), price, cost_bps=10.0)
    w, r = bc.interval_arrays(weight, price, nav.index[-1])
    assert bc.growth(w[None], r, 10.0)[0][0] == pytest.approx(nav["value"].iloc[-1] / 1000)


# ---------- 아무렇게나 골랐을 때 ----------


def test_random_picks_hold_the_same_weights_on_the_same_days():
    price = _walk()
    weight = _momentum(price)
    w, _ = bc.interval_arrays(weight, price, price.index[-1])
    draws = bc.shuffled(w, 50, np.random.default_rng(0))
    assert draws.shape == (50, *w.shape)
    assert np.allclose(np.sort(draws, axis=2), np.sort(w, axis=1)[None])
    assert len({d.tobytes() for d in draws}) == 50


def test_a_strategy_that_knows_the_winner_is_outside_the_band():
    price = _walk()
    price["A0"] = 100 * np.exp(np.linspace(0, 6, len(price)))
    weight = pd.DataFrame({"A0": 1.0}, index=_momentum(price).index)
    got = bc.random_pick(weight, price, price.index[-1], 10.0)
    assert got["strategy_pct"] > got["high_pct"]
    assert got["verdict"] == "above"
    assert got["beaten_pct"] == 100.0


def test_random_strategies_fall_outside_about_one_time_in_twenty():
    price = _walk(10, 6)
    dates = _momentum(price).index
    rng = np.random.default_rng(7)
    out = 0
    for _ in range(200):
        weight = pd.DataFrame(0.0, index=dates, columns=price.columns)
        for i in range(len(dates)):
            weight.iloc[i, rng.choice(10, 3, replace=False)] = 1 / 3
        out += bc.random_pick(weight, price, price.index[-1], 10.0, draws=200)["verdict"] != "inside"
    assert 2 <= out <= 22  # 기대 10


def test_nothing_was_picked_when_every_candidate_is_held():
    price = _walk(3)
    weight = pd.DataFrame(1 / 3, index=_momentum(price).index, columns=price.columns)
    got = bc.random_pick(weight, price, price.index[-1], 10.0)
    assert got["verdict"] is None and "모두 담" in got["text"]


@pytest.mark.parametrize(
    ("args", "want"),
    [
        ((6.54, 3.92, 9.43, 47.1, "inside"), "그 안에 있어"),
        ((12.0, 3.92, 9.43, 99.9, "above"), "99.9%보다 나았습니다"),
        ((-1.0, 3.92, 9.43, 0.2, "below"), "연 −1.00%로 그보다 낮습니다"),
    ],
)
def test_pick_sentence_follows_the_verdict(args, want):
    assert want in bc.pick_text(1000, *args)


@pytest.mark.parametrize(
    ("mean", "low", "high", "verdict", "want"),
    [
        (8.68, 3.19, 13.23, "above", "8.68%p 더 벌었고, 95% 구간이 +3.19%p에서 +13.23%p 사이로 모두 0보다 위"),
        (-8.48, -14.07, -2.63, "below", "8.48%p 덜 벌었고, 95% 구간이 −14.07%p에서 −2.63%p 사이로 모두 0보다 아래"),
        (-2.97, -7.1, 0.96, "inside", "2.97%p 덜 벌었지만, 95% 구간이 −7.10%p에서 +0.96%p 사이로 0을 품고"),
    ],
)
def test_excess_sentence_follows_the_verdict(mean, low, high, verdict, want):
    assert want in bc.excess_text(213, mean, low, high, verdict)


# ---------- 비교 기준과의 차이 ----------


def test_excess_interval_uses_full_months_only():
    price = _walk(2, 8, start="2015-01-20")
    got = bc.excess(price["A0"], price["A1"])
    first, last = price.index[0].to_period("M"), price.index[-1].to_period("M")
    full = (last - first).n - 1 + int(price.index[-1] >= last.end_time.normalize() - pd.Timedelta("3D"))
    assert got["months"] == full
    m = price.resample("ME").last().pct_change().dropna()
    m = m[m.index.to_period("M") <= (last if full == len(m) else last - 1)]
    assert got["mean_pct"] == pytest.approx((m["A0"] - m["A1"]).mean() * 1200, abs=0.005)
    assert got["low_pct"] < got["mean_pct"] < got["high_pct"]


def test_same_series_gives_no_excess():
    s = _walk(1)["A0"]
    got = bc.excess(s, s)
    assert (got["low_pct"], got["mean_pct"], got["high_pct"], got["verdict"]) == (0, 0, 0, "inside")


def test_short_record_gives_no_interval():
    price = _walk(2, 4)
    got = bc.excess(price["A0"], price["A1"])
    assert got["months"] < 60 and got["low_pct"] is None and got["verdict"] is None
    assert f"{got['months']}개월" in got["text"]


# ---------- 비용 ----------


def test_cost_cases_hold_zero_the_chosen_and_thirty():
    assert bc.cost_levels(10.0) == [0.0, 10.0, 30.0]
    assert bc.cost_levels(0.0) == [0.0, 10.0, 30.0]
    assert bc.cost_levels(30.0) == [0.0, 10.0, 30.0]
    assert bc.cost_levels(45.0) == [0.0, 30.0, 45.0]


def test_cost_cases_match_separate_runs():
    price = _walk()
    weight = _momentum(price)
    cases = bc.cost_cases(weight, price, None, 10.0, price["A7"])
    assert [c["cost_bps"] for c in cases] == [0.0, 10.0, 30.0]
    finals = [c["final"] for c in cases]
    assert finals[0] > finals[1] > finals[2]
    for c in cases:
        _, nav = calculate_nav(weight.copy(), price, cost_bps=c["cost_bps"])
        assert c["final"] == pytest.approx(nav["value"].iloc[-1], abs=0.005)
        years = np.prod([1 + y["strategy"] / 100 for y in c["yearly"]["rows"]])
        assert years * 1000 == pytest.approx(nav["value"].iloc[-1], rel=1e-3)


def test_losing_years_and_years_behind_are_counted_on_full_years():
    day = pd.to_datetime
    nav = pd.Series(
        [1000.0, 500.0, 550.0, 495.0, 594.0, 300.0],
        index=day(
            ["2018-07-02", "2018-12-31", "2019-12-31", "2020-12-31", "2021-12-31", "2022-06-30"]
        ),
    )
    bm = pd.Series([1000.0, 1200.0, 1320.0], index=day(["2019-12-31", "2020-12-31", "2021-12-31"]))
    got = bc.yearly(nav, bm)
    rows = {r["label"]: r for r in got["rows"]}
    assert (rows["2018"]["strategy"], rows["2018"]["partial"]) == (-50.0, True)
    assert (rows["2020"]["strategy"], rows["2020"]["gap"]) == (-10.0, -30.0)
    assert (rows["2021"]["strategy"], rows["2021"]["gap"]) == (20.0, 10.0)
    assert rows["2019"]["gap"] is None and rows["2022"]["gap"] is None
    # 반쪽 해(2018, 2022)의 손실은 표에는 있고 세지는 않는다
    assert (got["full"], got["lost"], got["compared"], got["behind"]) == (3, 1, 2, 1)


# ---------- 점검표 ----------


def _rows(**kw):
    price = kw.pop("price", _walk())
    weight = kw.pop("weight", None)
    weight = _momentum(price) if weight is None else weight
    base = {
        "simulate": _momentum,
        "price": price,
        "weight": weight,
        "nav": calculate_nav(weight.copy(), price, cost_bps=10.0)[1]["value"],
        "algorithm": "momentum",
        "lookback_months": 12,
        "start": price.index[0],
        "end": price.index[-1],
        "cost_bps": 10.0,
        "return_basis": US_RETURN_BASIS,
        "benchmark": "SPY",
        "benchmark_start": weight.index[0],
    }
    return {r["key"]: r for r in bc.checks(**{**base, **kw})}


def test_checks_of_a_clean_momentum_run():
    rows = _rows()
    keys = ["future", "universe", "period", "benchmark", "gaps", "cost", "dividends", "sample"]
    assert list(rows) == keys
    assert rows["benchmark"]["status"] == "ok"
    assert rows["future"]["status"] == "ok"
    assert rows["universe"]["status"] == "caution"
    # 신호에 12개월을 써서 첫 매수가 요청보다 늦다
    assert rows["period"]["status"] == "caution" and "12개월" in rows["period"]["text"]
    assert rows["gaps"]["status"] == rows["cost"]["status"] == rows["dividends"]["status"] == "ok"
    assert rows["sample"]["status"] == "ok"


def test_fixed_weights_do_not_look_at_prices():
    price = _walk()
    dates = _momentum(price).index
    weight = pd.DataFrame(1 / 8, index=dates, columns=price.columns)
    rows = _rows(price=price, weight=weight, algorithm="eq", simulate=None, start=dates[0])
    assert rows["future"]["status"] == "na"
    assert rows["period"]["status"] == "ok"


def test_the_late_listed_asset_is_named():
    price = _walk()
    price.iloc[:600, 3] = np.nan
    weight = Backtest("t").rebalance(price=price, method="eq")
    rows = _rows(price=price, weight=weight, algorithm="eq", simulate=None)
    assert rows["period"]["status"] == "caution" and "A3" in rows["period"]["text"]


def test_a_benchmark_that_begins_later_is_flagged():
    rows = _rows(benchmark_start=pd.Timestamp("2019-03-04"))
    assert rows["benchmark"]["status"] == "caution" and "2019년 3월 4일" in rows["benchmark"]["text"]


def test_missing_prices_zero_cost_dividends_and_short_record_are_flagged():
    price = _walk(years=3)
    price.iloc[400, 0] = np.nan
    price.iloc[401, 1] = np.nan
    weight = Backtest("t").rebalance(price=price, method="eq")
    rows = _rows(
        price=price, weight=weight, algorithm="eq", simulate=None, cost_bps=0.0, benchmark="KOSPI"
    )
    assert rows["gaps"]["status"] == "caution" and "2일" in rows["gaps"]["text"]
    assert rows["cost"]["status"] == "caution"
    assert rows["dividends"]["status"] == "caution" and "유리" in rows["dividends"]["text"]
    assert rows["sample"]["status"] == "caution"


# ---------- API ----------


@pytest.fixture
def api(tmp_path, monkeypatch, usdkrw_long):
    """시세와 저장소만 바꾼 백테스트 API. SPY 는 후보 시세의 첫 열과 같은 값이다."""
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    from app.routers import backtest as router

    price = _walk().rename(columns={"A0": "SPY"})
    monkeypatch.setattr(
        index_prices.prices,
        "us_adj_close_wide",
        lambda tickers, start_date=None, end_date=None: price.loc[start_date:end_date, tickers],
    )
    saved = {}
    monkeypatch.setattr(router, "_persist_result", lambda token, **kw: saved.update(kw))

    def run(iso="US", cols=None, basis=US_RETURN_BASIS, **kw):
        frame = price[cols or list(price.columns)].copy()
        frame.attrs["return_basis"] = basis
        base = {
            "strategy_name": "t",
            "price": frame,
            "tickers_iso": dict.fromkeys(frame.columns, iso),
            "algorithm": "momentum",
            "rebal_freq": "M",
            "cost_bps": 10.0,
            "benchmark": "SPY",
            "currency": "USD",
            "params": {"top_n": 2, "lookback_months": 12},
            "custom_weight": None,
            "start": price.index[0],
            "end": price.index[-1],
        }
        return router._run_and_respond(**{**base, **kw})

    run.saved, run.router = saved, router
    return run


@pytest.fixture
def usdkrw_long(monkeypatch):
    idx = pd.date_range("2014-12-01", "2024-01-31")
    s = pd.Series(np.linspace(1000, 1500, len(idx)), index=idx)
    monkeypatch.setattr(fx, "usdkrw", lambda: s)
    return s


@pytest.mark.parametrize("currency", ["USD", "KRW"])
def test_holding_the_benchmark_equals_the_benchmark(api, currency):
    """SPY 만 담고 SPY 와 견주면 어느 통화로 보든 두 선이 같아야 한다."""
    res = api(
        cols=["SPY"],
        algorithm="custom",
        custom_weight={"SPY": 1.0},
        cost_bps=0.0,
        currency=currency,
    )
    assert res["currency"] == currency
    assert res["nav"] == res["benchmark"]["nav"]
    assert res["excess"]["mean_pct"] == 0


def test_korean_assets_are_always_in_won(api):
    res = api(iso="KR", basis="split_adjusted_price_return")
    assert res["currency"] == "KRW"
    assert api.saved["config"]["currency"] == "KRW"


def test_response_carries_every_check_section(api):
    res = api()
    assert [r["key"] for r in res["checks"]][:2] == ["future", "universe"]
    assert res["checks"][0]["status"] == "ok"
    assert [c["cost_bps"] for c in res["cost_cases"]] == [0.0, 10.0, 30.0]
    assert res["random_pick"]["candidates"] == 8
    assert res["excess"]["months"] >= 60
    chosen = res["cost_cases"][1]
    assert chosen["cost_bps"] == res["cost_bps"]
    assert chosen["ann_ret"] == res["metrics"]["strategy"]["ann_ret"]
    assert chosen["ann_vol"] == res["metrics"]["strategy"]["ann_vol"]
    assert [{k: y[k] for k in ("label", "strategy", "benchmark", "partial")} for y in chosen["yearly"]["rows"]] == (
        res["analytics"]["yearly_returns"]
    )


def test_equal_weight_has_no_random_pick(api):
    res = api(algorithm="eq", params=None)
    assert res["random_pick"]["verdict"] is None and "정해 둔 비중" in res["random_pick"]["text"]
    assert res["checks"][0]["status"] == "na"


def test_the_random_band_and_the_headline_agree(api):
    res = api(cost_bps=0.0)
    assert res["random_pick"]["strategy_pct"] == pytest.approx(
        res["metrics"]["strategy"]["ann_ret"], abs=0.011
    )


def test_a_broken_check_does_not_take_the_result_down(api, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("깨짐")

    monkeypatch.setattr(bc, "random_pick", boom)
    res = api()
    assert res["random_pick"] is None
    assert res["checks"] and res["cost_cases"] and res["nav"]


def test_saved_benchmark_uses_the_recorded_currency(api, monkeypatch):
    import asyncio
    from types import SimpleNamespace

    router, seen = api.router, {}
    idx = pd.bdate_range("2024-01-02", periods=30)
    nav = pd.Series(np.linspace(1000, 1100, 30), index=idx)
    metrics = pd.DataFrame([dict.fromkeys(router.METRIC_COLS, 1.0)])
    monkeypatch.setattr(router, "_load_result", lambda token: (pd.DataFrame(), nav, metrics))
    monkeypatch.setattr(
        router, "_load_config", lambda token: {"benchmark": "SPY", "currency": "KRW"}
    )
    fake = {
        "exists_name": lambda name: False,
        "create": lambda **kw: 1,
        "save_rebalance": lambda **kw: None,
        "save_nav": lambda **kw: None,
        "save_metrics": lambda **kw: None,
        "save_benchmark_nav": lambda **kw: None,
        "save_benchmark_metrics": lambda **kw: None,
    }
    monkeypatch.setattr(router, "portfolio", SimpleNamespace(**fake))

    def bm(name, start, end, currency=None):
        seen["currency"] = currency
        return nav

    monkeypatch.setattr(router.index_prices, "benchmark_nav", bm)
    req = router.schemas.SaveStrategyRequest(
        result_token="t", strategy_name="x", algorithm="momentum", meta_id=[1]
    )
    asyncio.run(router.save_strategy(req))
    assert seen["currency"] == "KRW"


def test_a_late_benchmark_starts_from_the_strategy_value(api, monkeypatch):
    """비교 기준이 늦게 시작하면 그날의 전략 값에서 함께 출발하고, 반쪽 해는 견주지 않는다."""
    idx = pd.bdate_range("2019-07-01", "2022-12-30")
    late = pd.Series(np.linspace(50, 80, len(idx)), index=idx)
    monkeypatch.setattr(
        api.router.index_prices, "benchmark_nav", lambda name, start, end, currency=None: late
    )
    res = api()
    nav = {p["date"]: p["value"] for p in res["nav"]}
    first = res["benchmark"]["nav"][0]
    assert first["date"] == "2019-07-01" and first["value"] == nav["2019-07-01"]
    years = {y["label"]: y["benchmark"] for y in res["analytics"]["yearly_returns"]}
    assert years["2018"] is None and years["2019"] is None and years["2020"] is not None
    assert next(r for r in res["checks"] if r["key"] == "benchmark")["status"] == "caution"
