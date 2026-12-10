"""투자자 수급 브리프 — module/flows_brief, build_flows_brief, GET /insight/flows/brief (합성 데이터).

스펙: docs/superpowers/specs/2026-12-10-insight-flows-eight-devices-design.md §4·§5·§8.
"""

import json
import os
import re
import sys

import numpy as np
import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers import insight
from datastore import storage
from module import flows_brief as fb

_SCRIPTS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "scripts"))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

import build_insights as bi  # noqa: E402

CONTRACT_KEYS = {
    "as_of",
    "regime",
    "sums",
    "sectors",
    "streaks",
    "data_state",
    "cumulative_1y",
    "stocks",
    "sentences",
}


def _net_from_signs(signs, start="2026-01-05"):
    """i번째 값의 크기를 2**i로 두면 i≥4에서 5일 합의 부호가 그날 값의 부호와 같다(앞 4일 합보다 크다)."""
    values = [sign * 2.0**i for i, sign in enumerate(signs)]
    return pd.Series(values, index=pd.bdate_range(start, periods=len(signs)))


def _formal(line: str) -> bool:
    """'~습니다'체로 끝나는가 — 템플릿대로 금액 괄호가 마침표 앞에 붙어도 된다('이끕니다(−6,800억).')."""
    return re.sub(r"\([^()]*\)\.$", ".", line).endswith("니다.")


def _periods(rows):
    """[(direction, sessions), ...] → 국면 구간표. 마지막 행이 진행 중인 국면이다."""
    starts = pd.bdate_range("2006-01-02", periods=len(rows))
    return pd.DataFrame(
        {
            "direction": [direction for direction, _ in rows],
            "start": starts,
            "sessions": [sessions for _, sessions in rows],
            "completed": [i < len(rows) - 1 for i in range(len(rows))],
        }
    )


# ---------------------------------------------------------------- 국면


def test_regime_switches_after_three_days_starts_on_the_first_and_reports_pending_flip():
    # 0~3: 5일 창이 덜 참 · 4~9 매수 · 10~11 매도 2일(국면 유지) · 12~13 매수 · 14~21 매도 · 22~23 매수 2일
    signs = [1] * 10 + [-1] * 2 + [1] * 2 + [-1] * 8 + [1] * 2
    net = _net_from_signs(signs)

    periods = fb.regime_periods(net)
    assert periods["direction"].tolist() == [1, -1]
    assert periods["start"].tolist() == [net.index[4], net.index[14]]
    assert periods["sessions"].tolist() == [10, 10]
    assert periods["completed"].tolist() == [True, False]

    block = fb.regime_block(net)
    assert block["direction"] == "sell"
    assert block["start"] == net.index[14].strftime("%Y-%m-%d")
    assert block["sessions"] == 10
    assert block["pending_flip"] == {"direction": "buy", "days": 2, "needed": 3}

    # 반대 부호가 하루뿐이면 대기 1일, 사흘째가 되면 국면이 바뀌고 대기는 사라진다
    assert fb.regime_block(_net_from_signs(signs[:-1]))["pending_flip"]["days"] == 1
    flipped = fb.regime_block(_net_from_signs(signs + [1]))
    assert flipped["direction"] == "buy"
    assert flipped["start"] == net.index[22].strftime("%Y-%m-%d")
    assert flipped["sessions"] == 3
    assert flipped["pending_flip"] is None


def test_regime_sentence_and_amount_format():
    signs = [1] * 10 + [-1] * 2 + [1] * 2 + [-1] * 8 + [1] * 2
    net = _net_from_signs(signs)
    regime = fb.regime_block(net)
    sectors = {
        "lead": [{"sector": "전기·전자", "d5": -6.8e11}],
        "counter": {"sector": "금융", "d5": 1.2e11},
    }
    streaks = {"buy_3plus": 12, "sell_3plus": 31, "universe": 2412}

    lines = fb.sentences("frgn", "KOSPI", net.index[-1], regime, -1, sectors, streaks, 1e10)

    start = net.index[14]
    assert lines == [
        f"외국인은 코스피에서 {start.month}월 {start.day}일부터 10거래일째 순매도 국면입니다. "
        "다만 최근 2거래일 5일 합이 순매수로 돌아, 하루 더 이어지면 순매수 국면으로 바뀝니다.",
        "이번 5거래일 순매도는 전기·전자가 이끕니다(−6,800억). "
        "반대로 순매수가 가장 큰 업종은 금융입니다(+1,200억).",
        "3거래일 이상 연속 순매도한 종목이 31개, 연속 순매수는 12개입니다(시총 100억 이상 2,412종목 중).",
    ]
    assert all(_formal(line) for line in lines)


def test_amounts_round_half_up_like_the_client():
    """화면(components/info/format.ts)과 같은 글자 — 절댓값 half-up. round()라면 1.15조가 '1.1조'다."""
    assert fb.format_amount(1.15e12) == "+1.2조"
    assert fb.format_amount(-1.15e12) == "−1.2조"
    assert fb.format_amount(2.5e8) == "+3억"
    assert fb.format_amount(-2.5e8) == "−3억"
    assert fb.format_amount(-2.6968e12) == "−2.7조"
    assert fb.format_amount(9.9996e11) == "+1.0조"  # 9,999.96억 → 1만억 → '조'
    assert fb.format_amount(123_456_789_012) == "+1,235억"
    assert fb.format_amount(-4.9e7) == "0억"  # 반올림해 0억이면 부호가 없다
    assert fb.format_amount(0) == "0억"
    assert "−" in fb.format_amount(-1.15e12) and "-" not in fb.format_amount(-1.15e12)


# ---------------------------------------------------------------- 지속 분포·조건부 확률


def test_duration_history_pools_completed_regimes_and_survival_uses_same_direction():
    buys = [3] * 5 + [8] * 5 + [10] * 5 + [11] * 5 + [20] * 5
    sells = [30] * 25
    rows = [pair for b, s in zip(buys, sells) for pair in ((1, b), (-1, s))] + [(1, 8)]
    periods = _periods(rows)

    assert fb.duration_history(periods) == {
        "n": 50,
        "median": 25.0,  # 정렬 25·26번째 = 20, 30
        "p75": 30.0,
        "p90": 30.0,
        "max": 30,
        "pctile": 20.0,  # 지속 ≤ 8인 끝난 국면 10개 / 50
    }
    # 같은 방향(매수)으로 8일 이상 간 끝난 국면 20개 중 11일 이상 간 것 10개. 두 방향을 섞으면 35/45가 된다.
    assert fb.survival(periods) == {"extra": 3, "p": 0.5, "n": 20}


def test_survival_withholds_p_below_twenty_regimes():
    rows = [(1, 9)] * 19 + [(-1, 4)] * 5 + [(1, 8)]
    assert fb.survival(_periods(rows)) == {"extra": 3, "p": None, "n": 19}
    assert fb.survival(_periods([])) == {"extra": 3, "p": None, "n": 0}
    assert fb.duration_history(_periods([(1, 5)]))["n"] == 0


# ---------------------------------------------------------------- 정규화 합계


def test_normalized_sums_rank_the_ratio_not_the_won_amount():
    # 마지막 103세션은 거래대금(분모)이 세 배다. 비율 패턴은 같아서 비율 기준 백분위는 그대로지만,
    # 원화 금액으로 재면 최근 값이 커 보인다.
    n = 303  # 마지막 창 = 매수 3일 + 매도 2일 → 비율 +0.002
    t = np.arange(n)
    dates = pd.bdate_range("2025-01-02", periods=n)
    denom = pd.Series(np.where(t < 200, 1e12, 3e12), index=dates)
    unit = np.where((t // 5) % 2 == 0, 0.01, -0.01)
    net = pd.Series(unit * denom.to_numpy(), index=dates)

    sums = fb.window_sums(net, denom)

    ratio = net.rolling(5).sum() / denom.rolling(5).sum()
    today = ratio.iloc[-1]
    assert today == pytest.approx(0.002)
    assert sums["d5"]["value"] == round(net.iloc[-5:].sum())
    assert sums["d5"]["ratio"] == pytest.approx(0.002)
    expected = round(100 * (ratio.dropna() <= today).mean(), 1)
    assert sums["d5"]["pctile"] == expected
    raw = net.rolling(5).sum().dropna()
    assert round(100 * (raw <= raw.iloc[-1]).mean(), 1) > expected + 5
    typical = ratio.iloc[-251:-1].abs().median()
    assert sums["d5"]["vs_typical"] == round(abs(today) / typical, 2)
    assert set(sums) == {"d5", "d20"}


def test_windows_run_over_recorded_flow_sessions_without_zero_fill():
    price_days = pd.bdate_range("2025-06-02", "2026-12-10")
    as_of = pd.Timestamp("2026-12-09")  # 마지막 가격일(12-10)은 수급 기준일 뒤다 — 기대 거래일에서 빠진다
    inside = ["2026-10-13", "2026-10-14", "2026-11-19"]
    holes = pd.DatetimeIndex([*inside, "2025-12-01"])  # 마지막 것은 1년 창 앞이다
    sessions = price_days[price_days <= as_of].difference(holes)

    state = fb.sessions_1y(price_days, sessions, as_of)
    window = price_days[(price_days >= "2025-12-09") & (price_days <= as_of)]
    assert state == {"expected": len(window), "collected": len(window) - 3, "missing": inside}

    # 누적 차트는 같은 창이다 — 점 수가 collected와 같고, 시작일(값 0)은 1년 전 그날이다
    columns = pd.MultiIndex.from_product([fb.MARKETS, fb.INVESTORS], names=["market", "investor"])
    daily = pd.DataFrame(1e9, index=sessions, columns=columns)
    points = fb.cumulative_1y(daily, "frgn", as_of)
    assert len(points) == state["collected"]
    assert points[0]["date"] == "2025-12-09" and points[0]["KOSPI"] == 0

    # 1년 전 그날 수급이 없으면 그 전 마지막 세션부터 센다 — 차트와 수집 상태가 함께 움직인다
    shifted = sessions.difference(pd.DatetimeIndex(["2025-12-09"]))
    state = fb.sessions_1y(price_days, shifted, as_of)
    assert state["missing"] == ["2025-12-09", *inside]
    assert len(fb.cumulative_1y(daily.reindex(shifted), "frgn", as_of)) == state["collected"]

    # 5일 창은 관측 세션 5개다 — 빠진 날을 0으로 넣은 가격일 5개가 아니다
    net = pd.Series(np.arange(1, len(sessions) + 1) * 1e9, index=sessions)
    denom = pd.Series(1e12, index=sessions)
    assert fb.window_sums(net, denom)["d5"]["value"] == round(net.iloc[-5:].sum())
    assert fb.regime_block(net)["sessions"] == len(sessions) - 4


# ---------------------------------------------------------------- 업종·연속


def test_sector_sums_stay_inside_one_market():
    flows5 = pd.DataFrame(
        [
            ("A", "KOSPI", -100.0),
            ("B", "KOSPI", -50.0),
            ("C", "KOSPI", 30.0),
            ("D", "KOSPI", 10.0),
            ("H", "KOSPI", 999.0),  # 최신 분류 뒤 상장 — 업종이 없어 빠진다
            ("E", "KOSDAQ", 500.0),  # 같은 업종 이름이지만 다른 시장
            ("F", "KOSDAQ", -5.0),
            ("A", "KOSPI", -10.0),  # 같은 종목의 다른 날
        ],
        columns=["ticker", "market", "net_value"],
    )
    classification = pd.DataFrame(
        [
            ("A", "KOSPI", "전기·전자"),
            ("B", "KOSPI", "전기·전자"),
            ("C", "KOSPI", "금융"),
            ("D", "KOSPI", "화학"),
            ("G", "KOSPI", "화학"),
            ("E", "KOSDAQ", "전기·전자"),
            ("F", "KOSDAQ", "금융"),
        ],
        columns=["ticker", "market", "sector"],
    )

    kospi = fb.sector_sums(flows5, classification, "KOSPI")
    assert kospi.to_dict() == {"금융": 30.0, "전기·전자": -160.0, "화학": 10.0}
    assert fb.sector_sums(flows5, classification, "KOSDAQ").to_dict() == {
        "금융": -5.0,
        "전기·전자": 500.0,
    }
    assert fb.sector_leaders(kospi, -1) == {
        "lead": [{"sector": "전기·전자", "d5": -160}],
        "counter": {"sector": "금융", "d5": 30},
    }
    assert fb.sector_leaders(kospi, 1) == {
        "lead": [{"sector": "금융", "d5": 30}, {"sector": "화학", "d5": 10}],
        "counter": {"sector": "전기·전자", "d5": -160},
    }


def test_streak_counts_skip_spacs_small_caps_and_other_markets():
    days = pd.bdate_range("2026-12-01", periods=6)
    nan = np.nan
    wide = pd.DataFrame(
        {
            "000010": [-1, -1, -1, 2, 3, 4],  # +3
            "000020": [1, 1, -1, -2, -3, -4],  # −4
            "000030": [1, 1, 1, 1, 1, 1],  # 스팩
            "000040": [1, 1, 1, 1, 1, 1],  # 시총 100억 미만
            "000050": [1, 1, 1, nan, 1, 1],  # 거래정지 하루가 연속을 끊는다 → +2
            "000060": [1, 1, 1, 1, 1, 1],  # 코스닥
            "000080": [1, 1, 1, 1, 1, 0],  # 마지막 날 0 → 0
        },
        index=days,
        dtype="float64",
    )
    streak = pd.Series(fb.latest_streak(wide), index=wide.columns)
    assert streak.to_dict() == {
        "000010": 3,
        "000020": -4,
        "000030": 6,
        "000040": 6,
        "000050": 2,
        "000060": 6,
        "000080": 0,
    }
    snapshot = pd.DataFrame(
        {
            "market": ["KOSPI"] * 5 + ["KOSDAQ", "KOSPI", "KOSPI"],
            "mktcap": [5e10, 5e10, 5e10, 5e9, 5e10, 5e10, 5e10, 5e10],
        },
        index=["000010", "000020", "000030", "000040", "000050", "000060", "000070", "000080"],
    )
    names = {"000030": "하나금융스팩1호", "000010": "가", "000020": "나"}

    counts = fb.streak_counts(streak, snapshot, names, "KOSPI", 1e10)
    # 모집단: 000010·000020·000050·000070(수급 행 없음 → 0일)·000080
    assert counts == {"buy_3plus": 1, "sell_3plus": 1, "universe": 5}


# ---------------------------------------------------------------- 종목 표


def test_stock_universe_drops_preferred_and_spac_then_takes_top_n():
    snapshot = pd.DataFrame(
        {
            "market": ["KOSPI"] * 7 + ["KOSDAQ", "KOSDAQ"],
            "mktcap": [900.0, 950.0, 800.0, 990.0, 300.0, 200.0, 100.0, 50.0, 40.0],
        },
        index=[
            "005930",
            "005935",
            "00104K",
            "123450",
            "000100",
            "000200",
            "000300",
            "0009K0",
            "900115",
        ],
    )
    names = {"005930": "삼성전자", "005935": "삼성전자우", "123450": "미래에셋비전스팩1호"}

    universes = fb.stock_universes(snapshot, names, size=2)

    assert universes["KOSPI"].index.tolist() == ["005930", "000100"]
    assert universes["KOSPI"]["name"].tolist() == ["삼성전자", "000100"]
    assert universes["KOSDAQ"].index.tolist() == ["0009K0"]  # 새 영숫자 코드도 끝자리 0이면 보통주
    assert fb.stock_universes(snapshot, names)["KOSPI"].index.tolist() == [
        "005930",
        "000100",
        "000200",
        "000300",
    ]


def test_untraded_days_fill_zero_only_while_the_stock_has_a_price():
    """수급이 기록된 날 행이 없으면 거래하지 않은 것(0)이고, 시총이 없는 날(상장 전)은 비워 둔다."""
    idx = pd.to_datetime(["2026-12-01", "2026-12-02", "2026-12-03"])
    panel = pd.DataFrame({"A": [np.nan, 5.0, np.nan], "B": [np.nan, np.nan, 1.0]}, index=idx)
    cap = pd.DataFrame({"A": [100.0, 100.0, 100.0], "B": [np.nan, np.nan, 50.0]}, index=idx)
    out = fb.fill_untraded(panel, cap)
    assert out["A"].tolist() == [0.0, 5.0, 0.0]
    assert out["B"].isna().tolist() == [True, True, False]
    assert out.loc["2026-12-03", "B"] == 1.0


def test_stock_rows_rank_against_own_history_and_leave_gaps_empty():
    n = 400
    days = pd.bdate_range("2025-01-02", periods=n)
    rng = np.random.default_rng(7)
    full = rng.normal(0, 1e9, n)
    young = np.where(np.arange(n) >= n - 200, rng.normal(0, 1e9, n), np.nan)  # 상장 200세션
    spac_era = np.where(np.arange(n) < 100, 5e10, rng.normal(0, 1e9, n))  # 앞 100세션은 스팩
    halted = rng.normal(0, 1e9, n)
    halted[-3] = np.nan  # 최근 20세션 안의 거래정지 하루
    net = pd.DataFrame(
        {"000010": full, "000020": young, "000030": spac_era, "000040": halted}, index=days
    )
    mktcap = pd.DataFrame(1e12, index=days, columns=net.columns)
    spac = pd.DataFrame(False, index=days, columns=net.columns)
    spac.loc[days[:100], "000030"] = True
    streak = pd.Series({"000010": 2.0, "000030": -1.0})

    rows = {
        row["ticker"]: row for row in fb.stock_rows(net, mktcap, spac, streak, {"000010": "가"})
    }

    intensity = net.rolling(20).sum() / mktcap
    own = intensity["000010"].dropna()
    assert rows["000010"]["pctile20"] == round(100 * (own <= own.iloc[-1]).mean(), 1)
    assert rows["000010"]["name"] == "가" and rows["000030"]["name"] == "000030"
    assert rows["000010"]["streak"] == 2 and rows["000020"]["streak"] == 0
    assert rows["000020"]["pctile20"] is None  # 다 찬 20세션 창이 181개뿐
    after = intensity["000030"].iloc[100:].dropna()  # 스팩이던 날은 이력에서 뺀다
    assert rows["000030"]["pctile20"] == round(100 * (after <= after.iloc[-1]).mean(), 1)
    assert rows["000040"]["pctile20"] is None  # 오늘의 20세션 창이 덜 참
    assert rows["000040"]["spark"][-3] is None and len(rows["000040"]["spark"]) == 20
    assert rows["000040"]["d5"] == round(np.nansum(halted[-5:]))
    d5 = [row["d5"] for row in fb.stock_rows(net, mktcap, spac, streak, {})]
    assert d5 == sorted(d5)


# ---------------------------------------------------------------- 빌더


def _lake(n=300):
    """6종목(코스피 4·코스닥 2) × 3주체 × n세션 합성 레이크. 하루는 수급이 비어 있다."""
    price_days = pd.bdate_range("2025-09-01", periods=n)
    hole = price_days[-12]
    days = price_days.drop(hole)
    rng = np.random.default_rng(3)
    stocks = {
        "005930": ("KOSPI", "삼성전자", "전기·전자", 4e14),
        "005935": ("KOSPI", "삼성전자우", "전기·전자", 5e13),  # 우선주
        "105560": ("KOSPI", "KB금융", "금융", 3e13),
        "123450": ("KOSPI", "하나금융스팩1호", "금융", 1e10),  # 스팩
        "247540": ("KOSDAQ", "에코프로비엠", "화학", 2e13),
        "0009K0": ("KOSDAQ", "에임드바이오", "제약", 5e12),
    }
    flows = []
    for ticker, (market, _, _, _) in stocks.items():
        for investor in fb.INVESTORS:
            net = rng.normal(0, 1e10, len(days))
            buy = rng.uniform(1e11, 2e11, len(days))
            flows.append(
                pd.DataFrame(
                    {
                        "date": days,
                        "ticker": ticker,
                        "market": market,
                        "investor": investor,
                        "buy_value": buy,
                        "sell_value": buy - net,
                        "net_value": net,
                        "net_volume": 0,
                    }
                )
            )
    flows = pd.concat(flows, ignore_index=True)
    snapshot = pd.DataFrame(
        {
            "market": [v[0] for v in stocks.values()],
            "close": 1.0,
            "chg_pct": 0.0,
            "mktcap": [v[3] for v in stocks.values()],
        },
        index=pd.Index(list(stocks), name="ticker"),
    )
    prices = pd.DataFrame(
        [
            {"date": day, "ticker": ticker, "close": 1, "mktcap": cap}
            for day in price_days
            for ticker, (_, _, _, cap) in stocks.items()
        ]
    )
    sectors = pd.DataFrame(
        [
            {"date": day, "ticker": t, "market": m, "sector": s, "name": name}
            for day in price_days[::20]
            for t, (m, name, s, _) in stocks.items()
        ]
    )
    names = {ticker: v[1] for ticker, v in stocks.items()}
    return flows, snapshot, prices, sectors, names, hole


def _built(monkeypatch):
    """합성 레이크로 로더를 바꿔 끼우고 build_flows_brief를 돌린다."""
    flows, snapshot, prices, sectors, names, hole = _lake()

    def load_krx_prices(start=None, end=None, tickers=None, market=None, columns=None):
        out = prices
        if start is not None:
            out = out[out["date"] >= pd.Timestamp(start)]
        if end is not None:
            out = out[out["date"] <= pd.Timestamp(end)]
        if tickers is not None:
            out = out[out["ticker"].isin(tickers)]
        return out[["date", "ticker", *(columns or ["close", "mktcap"])]].reset_index(drop=True)

    monkeypatch.setattr(bi, "_cache", {})
    monkeypatch.setattr(bi, "_flows", lambda: flows)
    monkeypatch.setattr(bi, "_latest_price_snapshot", lambda: snapshot)
    monkeypatch.setattr(bi, "_name_map", lambda: names)
    monkeypatch.setattr(bi.qdata_api, "load_krx_prices", load_krx_prices)
    monkeypatch.setattr(bi.qdata_api, "load_krx_sector", lambda **_: sectors.copy())
    return bi.build_flows_brief(), flows, hole


def test_builder_writes_six_briefs_with_the_contract_keys(monkeypatch):
    df, flows, hole = _built(monkeypatch)

    assert list(df.columns) == ["investor", "market", "as_of", "brief_json", "calculation_version"]
    assert sorted(zip(df["investor"], df["market"])) == sorted(
        (i, m) for i in fb.INVESTORS for m in fb.MARKETS
    )
    assert set(df["calculation_version"]) == {"kr_flows_brief_v1"}
    assert set(df["as_of"]) == {flows["date"].max().strftime("%Y-%m-%d")}
    for row in df.itertuples():
        brief = json.loads(row.brief_json)
        assert set(brief) == CONTRACT_KEYS
        assert brief["data_state"]["sessions_1y"]["missing"] == [hole.strftime("%Y-%m-%d")]
        assert brief["sentences"] and all(_formal(line) for line in brief["sentences"])
        assert brief["cumulative_1y"][0]["KOSPI"] == 0 == brief["cumulative_1y"][0]["KOSDAQ"]
        tickers = [stock["ticker"] for stock in brief["stocks"]["rows"]]
        expected = {"005930", "105560"} if row.market == "KOSPI" else {"247540", "0009K0"}
        assert set(tickers) == expected  # 우선주·스팩 제외
        # 연속 모집단은 우선주를 넣고 스팩만 뺀다
        assert brief["streaks"]["universe"] == (3 if row.market == "KOSPI" else 2)


# ---------------------------------------------------------------- API


def _api(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    app = FastAPI()
    app.include_router(insight.router)
    return TestClient(app)


def test_api_validates_params_and_answers_empty_without_file(monkeypatch, tmp_path):
    client = _api(monkeypatch, tmp_path)
    assert client.get("/insight/flows/brief").json() == {"as_of": None}
    assert client.get("/insight/flows/brief?investor=corp").status_code == 422
    assert client.get("/insight/flows/brief?market=KONEX").status_code == 422
    assert client.get("/insight/flows/brief?investor=indiv&market=KOSDAQ").status_code == 200


def test_api_projects_one_row(monkeypatch, tmp_path):
    client = _api(monkeypatch, tmp_path)
    rows = [
        {
            "investor": investor,
            "market": market,
            "as_of": "2026-12-09",
            "brief_json": json.dumps(
                {"as_of": "2026-12-09", "sentences": [f"{investor}·{market}"]}
            ),
            "calculation_version": fb.CALCULATION_VERSION,
        }
        for investor in fb.INVESTORS
        for market in fb.MARKETS
    ]
    storage.write_parquet(pd.DataFrame(rows), "insight", "flows_brief.parquet", row_group_size=1)

    body = client.get("/insight/flows/brief?investor=inst&market=KOSDAQ").json()
    assert body == {
        "as_of": "2026-12-09",
        "investor": "inst",
        "market": "KOSDAQ",
        "sentences": ["inst·KOSDAQ"],
    }


def test_api_serves_a_built_brief(monkeypatch, tmp_path):
    df, _, _ = _built(monkeypatch)
    client = _api(monkeypatch, tmp_path)
    storage.write_parquet(df, "insight", "flows_brief.parquet", row_group_size=1)

    body = client.get("/insight/flows/brief?investor=indiv&market=KOSDAQ").json()
    assert set(body) == CONTRACT_KEYS | {"investor", "market"}
    assert (body["investor"], body["market"]) == ("indiv", "KOSDAQ")
    row = df[(df["investor"] == "indiv") & (df["market"] == "KOSDAQ")].iloc[0]
    assert {k: v for k, v in body.items() if k not in ("investor", "market")} == json.loads(
        row["brief_json"]
    )
