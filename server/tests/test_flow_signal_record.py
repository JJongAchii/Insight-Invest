"""수급 신호의 과거 성적 (설계 2026-12-30-flow-signal-record-design.md). 자료는 모두 지어낸 값이다."""

import json

import numpy as np
import pandas as pd
import pytest

from module import flow_signal_record as fr

DAYS = pd.bdate_range("2016-01-04", periods=400)
TICKERS = ["000010", "000020", "000030"]
CAP = 1e12  # 1조: 금액 문턱은 max(30억, 20억) = 30억


def panel(value, days=DAYS, tickers=TICKERS):
    return pd.DataFrame(value, index=days, columns=tickers, dtype="float64")


def flat_inputs(days=DAYS, tickers=TICKERS):
    return {
        "close": panel(100.0, days, tickers),
        "open_": panel(100.0, days, tickers),
        "mktcap": panel(CAP, days, tickers),
        "volume": panel(1000.0, days, tickers),
        "spac": pd.DataFrame(False, index=days, columns=tickers),
        "flows": {"frgn": panel(0.0, days, tickers), "inst": panel(0.0, days, tickers)},
    }


def conds(data, investor="frgn"):
    liquid = fr.universe(data["mktcap"], data["volume"], data["spac"])
    return fr.conditions(data["close"], data["mktcap"], data["flows"][investor], liquid)


# ---------------------------------------------------------------- 조건


def test_streak_needs_ten_days_in_a_row_on_either_side():
    data = flat_inputs()
    flow = data["flows"]["frgn"]
    flow.iloc[100:112, 0] = 1.0
    flow.iloc[100:112, 1] = -1.0
    got = conds(data)
    assert list(np.flatnonzero(got[("streak", "buy")].iloc[:, 0])) == [109, 110, 111]
    assert list(np.flatnonzero(got[("streak", "sell")].iloc[:, 1])) == [109, 110, 111]


def test_a_missing_day_breaks_the_streak():
    data = flat_inputs()
    flow = data["flows"]["frgn"]
    flow.iloc[100:112, 0] = 1.0
    flow.iloc[105, 0] = np.nan
    assert not conds(data)[("streak", "buy")].iloc[:, 0].any()


def test_no_row_means_no_trade_but_a_day_without_any_flow_is_unknown():
    data = flat_inputs()
    flow = data["flows"]["frgn"]
    flow.iloc[100, :2] = CAP * 0.012
    flow.iloc[101:110, 0] = np.nan  # 이 종목만 행이 없다 → 0원
    got = conds(data)[("strength", "buy")]
    assert list(np.flatnonzero(got.iloc[:, 0])) == list(range(100, 120))
    flow.iloc[110, :] = np.nan  # 그날 수급이 통째로 없다 → 창에 들어가는 동안 판단하지 않는다
    got = conds(data)[("strength", "buy")]
    assert list(np.flatnonzero(got.iloc[:, 0])) == list(range(100, 110))


def test_strength_is_the_twenty_day_sum_over_market_cap():
    data = flat_inputs()
    data["flows"]["frgn"].iloc[100, 0] = CAP * 0.01  # 정확히 1%
    data["flows"]["frgn"].iloc[100, 1] = -CAP * 0.0099
    got = conds(data)
    assert list(np.flatnonzero(got[("strength", "buy")].iloc[:, 0])) == list(range(100, 120))
    assert not got[("strength", "sell")].any(axis=None)


def test_divergence_uses_the_same_rule_as_the_list_on_screen():
    data = flat_inputs()
    data["close"].iloc[100:, 0] = 99.0  # -1%: 예전 성적은 -5%를 넘어야 셌다
    data["close"].iloc[100:, 1] = 101.0
    data["flows"]["frgn"].iloc[100, 0] = CAP * 0.004
    data["flows"]["frgn"].iloc[100, 1] = -CAP * 0.004
    got = conds(data)
    assert got[("divergence", "buy")].iloc[100, 0] and got[("divergence", "sell")].iloc[100, 1]
    assert not got[("divergence", "buy")].iloc[:, 1].any()


@pytest.mark.parametrize("cap, need", [(1e12, 3e9), (5e12, 1e10)])
def test_amount_takes_the_larger_of_three_billion_won_and_a_share_of_market_cap(cap, need):
    data = flat_inputs()
    data["mktcap"].iloc[:, :] = cap
    data["flows"]["frgn"].iloc[96:101, 0] = need / 5
    data["flows"]["frgn"].iloc[96:101, 1] = -need / 5 * 0.999
    got = conds(data)
    assert got[("amount", "buy")].iloc[100, 0] and not got[("amount", "buy")].iloc[99, 0]
    assert not got[("amount", "sell")].any(axis=None)


def test_small_spac_and_untraded_stocks_are_left_out():
    data = flat_inputs()
    data["flows"]["frgn"].iloc[100:115, :] = 1.0
    data["mktcap"].iloc[:, 0] = 9.9e9
    data["spac"].iloc[:, 1] = True
    data["volume"].iloc[:, 2] = 0.0
    assert not conds(data)[("streak", "buy")].any(axis=None)


# ---------------------------------------------------------------- 누수


@pytest.mark.parametrize("cut", [60, 130, 211, 350])
def test_no_condition_reads_anything_after_its_own_day(cut):
    rng = np.random.default_rng(7)
    data = flat_inputs()
    shape = data["close"].shape
    data["close"] = panel(100 * np.exp(np.cumsum(rng.normal(0, 0.02, shape), axis=0)))
    for name in ("frgn", "inst"):
        data["flows"][name] = panel(rng.normal(2e8, 4e9, shape))
    full = conds(data)
    cut_down = {k: v.iloc[:cut] if isinstance(v, pd.DataFrame) else v for k, v in data.items()}
    cut_down["flows"] = {k: v.iloc[:cut] for k, v in data["flows"].items()}
    short = conds(cut_down)
    for key in full:
        pd.testing.assert_frame_equal(full[key].iloc[:cut], short[key])
    changed = {k: (v.copy() if isinstance(v, pd.DataFrame) else v) for k, v in data.items()}
    changed["flows"] = {k: v.copy() for k, v in data["flows"].items()}
    changed["close"].iloc[cut:] *= 3
    changed["mktcap"].iloc[cut:] *= 0.5
    changed["flows"]["frgn"].iloc[cut:] = -9e10
    after = conds(changed)
    for key in full:
        pd.testing.assert_frame_equal(full[key].iloc[:cut], after[key].iloc[:cut])
    assert sum(int(full[key].iloc[:cut].to_numpy().sum()) for key in full) > 0


def test_a_signal_is_bought_at_the_next_open_and_sold_h_opens_later():
    data = flat_inputs()
    opens = data["open_"]
    opens.iloc[:, :] = np.arange(len(DAYS))[:, None] + 1000.0
    got = fr.forward_returns(opens, 5)
    assert got.iloc[10, 0] == pytest.approx((opens.iloc[16, 0] / opens.iloc[11, 0] - 1) * 100)
    assert got.iloc[-6:].isna().all(axis=None) and got.iloc[-7].notna().all()


# ---------------------------------------------------------------- 사건


def test_only_the_first_day_counts_and_the_same_stock_waits_twenty_days():
    cond = pd.DataFrame(False, index=DAYS, columns=TICKERS)
    cond.iloc[100:103, 0] = True  # 한 사건
    cond.iloc[110, 0] = True  # 20거래일 안
    cond.iloc[120, 0] = True  # 딱 20거래일 뒤
    cond.iloc[110, 1] = True  # 다른 종목
    assert sorted(map(tuple, fr.first_days(cond))) == [(100, 0), (110, 1), (120, 0)]


# ---------------------------------------------------------------- 통계와 판정


def test_the_interval_resamples_whole_quarters():
    quarters = np.repeat(np.arange(30), 50)
    level = np.random.default_rng(1).normal(0, 1, 30)  # 분기마다 통째로 움직인다
    values = level[quarters]
    low, high = fr.interval(values, quarters)
    assert (low, high) == fr.interval(values, quarters)  # 시드 고정
    assert high - low > 5 * (
        3.92 * values.std() / np.sqrt(len(values))
    )  # 1,500건이 아니라 30덩어리


SAME, MIXED = (0.5, 0.6, 0.7), (0.5, -0.6, 0.7)
MINUS = tuple(-v for v in SAME)


@pytest.mark.parametrize(
    "side, mean, low, high, periods, verdict",
    [
        ("buy", 1.0, 0.5, 1.5, (0.9, 1.0, 1.1), "edge"),
        ("buy", 1.0, 0.42, 1.5, (0.9, 1.0, 1.1), "unclear"),  # 비용 0.43을 빼면 0을 넘지 못한다
        ("buy", 1.0, 0.5, 1.5, (0.9, 0.4, 1.1), "unclear"),  # 비용을 빼면 한 구간이 음수
        ("buy", -1.0, -1.5, -0.1, MINUS, "reverse"),
        ("buy", -0.2, -0.4, 0.1, MINUS, "unclear"),  # 비용 때문에 진 것을 '반대'라 하지 않는다
        ("sell", -1.0, -1.5, -0.1, MINUS, "edge"),
        ("sell", -1.0, -1.5, -0.1, MIXED, "unclear"),
        ("sell", 1.0, 0.1, 1.5, SAME, "reverse"),
        ("sell", 1.0, 0.1, 1.5, (0.5, None, 0.7), "unclear"),
    ],
)
def test_the_verdict_follows_the_rule_written_beforehand(side, mean, low, high, periods, verdict):
    assert fr.verdict(side, 500, 40, low, high, periods) == verdict


@pytest.mark.parametrize("n, quarters", [(99, 40), (500, 19)])
def test_a_small_sample_gets_no_verdict(n, quarters):
    assert fr.verdict("buy", n, quarters, 5.0, 6.0, SAME) == "short"


# ---------------------------------------------------------------- 보고서


def test_the_report_counts_every_cell_and_the_events_that_could_not_be_closed():
    days, tickers = pd.bdate_range("2016-01-04", periods=300), [f"{i:06d}" for i in range(10, 60)]
    data = flat_inputs(days, tickers)
    rng = np.random.default_rng(3)
    steps = np.exp(np.cumsum(rng.normal(0, 0.01, (300, 50)), axis=0))
    data["close"], data["open_"] = (
        panel(100 * steps, days, tickers),
        panel(100 * steps, days, tickers),
    )
    data["flows"]["frgn"].iloc[100:112, 0] = 1.0
    data["open_"].iloc[113:, 0] = np.nan  # 진입(110일째) 뒤 상장폐지 — 5일 뒤 시가가 없다
    rep = fr.build_report(**data)
    assert rep["as_of"] == days[-1].date().isoformat()
    assert len(rep["rows"]) == 48 == rep["cells"]["total"]
    keys = {(r["signal"], r["side"], r["investor"], r["horizon"]) for r in rep["rows"]}
    assert len(keys) == 48
    cell = next(
        r
        for r in rep["rows"]
        if (r["signal"], r["side"], r["investor"], r["horizon"]) == ("streak", "buy", "frgn", 5)
    )
    assert (cell["events"], cell["closed"], cell["no_exit"]) == (1, 0, 1)
    assert (cell["mean"], cell["net"], cell["verdict"]) == (None, None, "short")
    assert rep["cost"]["round_trip"] == pytest.approx(0.43)
    assert "NaN" not in fr.report_json(rep) and json.loads(fr.report_json(rep))


def test_signals_before_the_start_only_fill_the_windows():
    days = pd.bdate_range("2015-10-01", periods=200)
    data = flat_inputs(days)
    first = int(np.flatnonzero(days >= fr.START)[0])
    data["flows"]["frgn"].iloc[first - 12 : first, 0] = 1.0  # 조건은 시작 전에 처음 참이 됐다
    data["flows"]["frgn"].iloc[first - 5 : first + 6, 1] = 1.0  # 시작 뒤 5거래일째에 처음 참
    rep = fr.build_report(**data)
    cell = next(
        r
        for r in rep["rows"]
        if (r["signal"], r["side"], r["investor"], r["horizon"]) == ("streak", "buy", "frgn", 5)
    )
    assert cell["events"] == 1
    assert rep["start"] == days[first].date().isoformat()


def test_excess_is_measured_against_the_same_days_equal_weight_mean():
    data = flat_inputs()
    data["flows"]["frgn"].iloc[100:110, 0] = (
        1.0  # 109일째 신호, 110일째 시가 매수, 115일째 시가 매도
    )
    data["open_"].iloc[115:, 0] = 130.0
    rep = fr.build_report(**data)
    cell = next(
        r
        for r in rep["rows"]
        if (r["signal"], r["side"], r["investor"], r["horizon"]) == ("streak", "buy", "frgn", 5)
    )
    assert cell["mean"] == pytest.approx(20.0)  # 30% − 세 종목 평균 10%
    assert cell["net"] == pytest.approx(20.0 - 0.43)
