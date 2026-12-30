"""수급 신호의 과거 성적 (설계 2026-12-30-flow-signal-record-design.md). 자료는 모두 지어낸 값이다."""

import json
import os
import sys

import numpy as np
import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers import insight, overview
from datastore import storage
from module import flow_signal_record as fr

_SCRIPTS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "scripts"))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

import build_insights as bi  # noqa: E402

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


# ---------------------------------------------------------------- 문장


def row(side, horizon, verdict, mean=0.0, signal="strength", investor="frgn"):
    net = round(mean - 0.43, 2) if side == "buy" else None
    return dict(
        signal=signal,
        side=side,
        investor=investor,
        horizon=horizon,
        verdict=verdict,
        mean=mean,
        net=net,
    )


def test_outcomes_say_which_way_the_price_went():
    assert [fr.outcome(*x) for x in (("buy", "edge"), ("sell", "reverse"))] == ["more", "more"]
    assert [fr.outcome(*x) for x in (("buy", "reverse"), ("sell", "edge"))] == ["less", "less"]
    assert fr.outcome("buy", "unclear") == "unclear" and fr.outcome("sell", "short") == "short"


def test_the_sentence_names_the_horizons_and_the_last_number():
    rows = [
        row("sell", 5, "edge", -0.36),
        row("sell", 20, "unclear", -0.2),
        row("sell", 60, "edge", -1.73),
    ]
    assert (
        fr.side_text("sell", rows)
        == "판 종목은 5·60일 뒤 평균보다 덜 올랐습니다(60일 뒤 −1.73%p). 20일은 가르기 어렵습니다."
    )
    rows = [row("sell", h, "reverse", 0.89) for h in fr.HORIZONS]
    assert (
        fr.side_text("sell", rows)
        == "판 종목은 5·20·60일 뒤 오히려 평균보다 더 올랐습니다(60일 뒤 +0.89%p)."
    )
    rows = [row("buy", h, "edge", 1.5) for h in fr.HORIZONS]
    assert (
        fr.side_text("buy", rows)
        == "산 종목은 5·20·60일 뒤 비용을 빼고도 평균보다 더 올랐습니다(60일 뒤 비용 빼고 +1.07%p)."
    )
    rows = [row("buy", h, "unclear") for h in fr.HORIZONS]
    assert (
        fr.side_text("buy", rows) == "산 종목은 5·20·60일 뒤 모두 평균과 차이를 가르기 어렵습니다."
    )
    rows = [row("buy", h, "short") for h in fr.HORIZONS]
    assert fr.side_text("buy", rows) == "산 종목은 표본이 적어 판단하지 않습니다."


def test_a_note_warns_when_both_sides_fell_behind():
    both = [row("buy", 60, "reverse", -0.8), row("sell", 60, "edge", -1.73)]
    assert "방향보다" in fr.both_sides_note(both)
    assert fr.both_sides_note([row("buy", 60, "unclear"), row("sell", 60, "edge", -1.7)]) is None
    assert fr.both_sides_note([row("buy", 5, "reverse", -1), row("sell", 60, "edge", -1.7)]) is None


def test_the_headline_counts_every_kind_of_cell():
    buys = [row("buy", h, "unclear") for h in fr.HORIZONS]
    sells = [row("sell", 5, "edge", -1), row("sell", 20, "edge", -1), row("sell", 60, "reverse", 1)]
    assert fr.headline(buys + sells) == (
        "산 종목은 3칸 가운데 비용을 빼고도 평균보다 더 오른 칸이 없습니다. "
        "판 종목은 3칸 가운데 2칸에서 평균보다 덜 올랐고, 1칸에서는 오히려 더 올랐습니다."
    )
    buys[0]["verdict"], buys[1]["verdict"] = "edge", "reverse"
    assert fr.headline(buys + sells[:2]) == (
        "산 종목은 3칸 가운데 1칸에서 비용을 빼고도 평균보다 더 올랐고, 1칸에서는 덜 올랐습니다. "
        "판 종목은 2칸 가운데 2칸에서 평균보다 덜 올랐습니다."
    )
    none = [row("sell", h, "unclear") for h in fr.HORIZONS]
    assert fr.headline(buys[2:] + none).endswith(
        "판 종목은 3칸 가운데 평균보다 덜 오른 칸이 없습니다."
    )


def test_an_interval_that_rounds_to_zero_is_still_outside_zero():
    days = pd.DatetimeIndex(np.repeat(pd.date_range("2016-02-01", periods=40, freq="QS"), 5))
    cell = fr._cell("buy", np.full(200, -0.004), days, 0.0)
    assert (cell["high"], cell["outside"]) == (0.0, True)


def test_conditions_and_notes_are_written_from_the_constants(monkeypatch):
    monkeypatch.setattr(fr, "STREAK_DAYS", 12)
    monkeypatch.setattr(fr, "COST", {"tax": 0.3, "fee": 0.03, "slippage": 0.2})
    monkeypatch.setattr(fr, "ROUND_TRIP", 0.53)
    rep = fr.build_report(**flat_inputs())
    assert rep["labels"]["conditions"]["streak"] == "12거래일 이상 이어서 사거나 판 종목"
    assert "30억 원과 시가총액의 0.2% 중 큰 금액" in rep["labels"]["conditions"]["amount"]
    notes = " ".join(rep["method"]["notes"])
    assert "왕복 0.53%" in notes and "세금 0.30%" in notes
    assert (
        f"모두 {rep['cells']['total']}칸" in notes
        and f"{rep['cells']['outside']}칸의 구간" in notes
    )
    assert rep["data_state"]["status"] == "confirmed"


# ---------------------------------------------------------------- 오늘 목록의 금액 신호


def test_the_list_and_the_record_share_the_amount_rule():
    five = pd.Series([3e9, 2.99e9, -1e10, 9.9e9, np.nan])
    cap = pd.Series([1e11, 1e11, 5e12, 5e12, 1e12])
    side = fr.amount_side(five, cap)
    assert [None if pd.isna(x) else x for x in side] == ["buy", None, "sell", None, None]


# ---------------------------------------------------------------- 빌더와 API


@pytest.fixture
def lake(monkeypatch):
    days = pd.bdate_range("2015-12-01", periods=300)
    long = pd.MultiIndex.from_product([days, TICKERS], names=["date", "ticker"]).to_frame(
        index=False
    )
    prices = long.assign(open=200.0, adj_factor=0.5, adj_close=100.0, mktcap=CAP, volume=10.0, market="KOSPI", close=200.0, chg_pct=0.0)  # fmt: skip
    flows = pd.concat([long.assign(investor=i, net_value=1e9) for i in ("frgn", "inst", "indiv")])
    quiet = (flows.ticker == "000020") & (flows.investor == "inst")
    flows = flows[~quiet]  # 거래가 없던 투자자는 행이 없다
    seen = []

    def load(frame):
        def loader(start=None, end=None, tickers=None, market=None, columns=None):
            seen.append(start)
            out = frame if start is None else frame[frame.date >= pd.Timestamp(start)]
            return out[["date", "ticker", *columns]].copy() if columns else out.copy()

        return loader

    monkeypatch.setattr(bi.qdata_api, "load_krx_prices", load(prices))
    monkeypatch.setattr(bi.qdata_api, "load_krx_flows", load(flows))
    names = long[long.date == days[0]].assign(name="보통주", market="KOSPI", sector="기타")
    monkeypatch.setattr(bi.qdata_api, "load_krx_sector", lambda **_: names)
    monkeypatch.setattr(bi, "_cache", {})
    return seen


@pytest.fixture
def today(lake, monkeypatch):
    """목록 빌더가 쓰는 마지막 거래일 스냅샷 — 실제로는 오늘 앞 2주를 읽는다."""
    snap = pd.DataFrame(dict(market="KOSPI", close=200.0, chg_pct=0.0, mktcap=CAP), index=TICKERS)
    monkeypatch.setattr(bi, "_cache", {"snap": snap})


def test_builder_writes_one_row_and_reads_from_before_the_start(lake, capsys):
    df = bi.build_flow_signal_record()
    assert list(df.columns) == ["as_of", "calculation_version", "report_json"] and len(df) == 1
    assert df["calculation_version"].iloc[0] == "kr_flow_signal_record_v1"
    assert min(lake) == fr.LOAD_FROM and pd.Timestamp(fr.LOAD_FROM) < fr.START
    report = json.loads(df["report_json"].iloc[0])
    assert (report["as_of"], report["start"]) == (df["as_of"].iloc[0], "2016-01-01")
    assert "[flow_signal_record]" in capsys.readouterr().out


def test_builder_api_and_data_trust_are_wired(lake, monkeypatch, tmp_path):
    assert ("insight/flow_signal_record.parquet", bi.build_flow_signal_record, {}) in bi.BUILDERS
    assert "flow_signal_record" not in bi._EXPLICIT_ONLY
    assert overview.APP_DATASETS["flow_signal_record"]["label"] == "KR 수급 신호 과거 성적"
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    app = FastAPI()
    app.include_router(insight.router)
    client = TestClient(app)
    assert client.get("/insight/signals/record").json() == {"as_of": None}
    df = bi.build_flow_signal_record()
    storage.write_parquet(df, "insight", "flow_signal_record.parquet")
    assert client.get("/insight/signals/record").json() == json.loads(df["report_json"].iloc[0])


def test_the_amount_list_shows_only_stocks_over_the_line_largest_first(
    today, monkeypatch, tmp_path
):
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    app = FastAPI()
    app.include_router(insight.router)
    client = TestClient(app)
    df = bi.build_flows_signals()
    assert df["net_5d"].max() == pytest.approx(5e9)
    assert set(df.loc[df.investor == "frgn", "amount"]) == {"buy"}
    df.loc[(df.investor == "frgn") & (df.ticker == "000030"), ["net_5d", "amount"]] = [-9e9, "sell"]
    df.loc[(df.investor == "frgn") & (df.ticker == "000010"), ["net_5d", "amount"]] = [1e9, None]
    storage.write_parquet(df, "insight", "flows_signals.parquet")
    got = client.get(
        "/insight/flows/signals", params={"type": "amount", "investor": "frgn"}
    ).json()["rows"]
    assert [(r["ticker"], r["amount"]) for r in got] == [("000030", "sell"), ("000020", "buy")]
    old = df.drop(columns=["net_5d", "amount"])  # 새 빌더가 돌기 전의 파일
    storage.write_parquet(old, "insight", "flows_signals.parquet")
    assert client.get("/insight/flows/signals", params={"type": "amount"}).json()["rows"] == []


def test_the_amount_flag_stays_empty_when_a_day_of_flows_is_missing(today, monkeypatch):
    load = bi.qdata_api.load_krx_flows
    gone = load()["date"].drop_duplicates().iloc[-3]

    def without_a_day(**kwargs):
        flows = load(**kwargs)
        return flows[flows["date"] != gone]

    monkeypatch.setattr(bi.qdata_api, "load_krx_flows", without_a_day)
    df = bi.build_flows_signals()
    assert len(df) == 5  # 기관이 한 번도 거래하지 않은 000020은 기관 목록에 없다
    assert df["amount"].isna().all() and df["net_5d"].isna().all()
