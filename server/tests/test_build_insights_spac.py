"""시장폭·수급 신호 빌더의 스팩 제외 — 레이크 대신 합성 로더로 돌린다."""

import os
import sys

import numpy as np
import pandas as pd
import pytest

_SCRIPTS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "scripts"))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

import build_insights as bi  # noqa: E402


def _month_starts(days: pd.DatetimeIndex) -> list:
    return pd.Series(days).groupby(days.to_period("M")).min().tolist()


def _sector_loader(sector: pd.DataFrame):
    def load(start=None, end=None, market=None):
        out = sector if start is None else sector[sector["date"] >= pd.Timestamp(start)]
        return out.reset_index(drop=True)

    return load


def test_breadth_drops_spacs_from_counts_by_the_name_of_each_date(monkeypatch):
    days = pd.bdate_range("2016-01-04", "2017-02-28")
    close = 1000.0 + np.arange(len(days))  # 매일 조금씩 올라 매일 52주 신고가
    chg_pct = np.r_[np.nan, np.diff(close) / close[:-1] * 100]
    value = {"000010": 3e9, "440790": 2e8, "450050": 1e8}
    px = pd.concat(
        [
            pd.DataFrame(
                {
                    "date": days,
                    "ticker": t,
                    "market": "KOSDAQ",
                    "close": close,
                    "chg_pct": chg_pct,
                    "value": v,
                }
            )
            for t, v in value.items()
        ],
        ignore_index=True,
    )

    def name(d, t):  # 440790은 계속 스팩, 450050은 2017년 2월 스냅샷부터 합병 회사 이름
        if t == "000010":
            return "보통주A"
        if t == "440790":
            return "하나29호스팩"
        return "알에프바이오" if d >= pd.Timestamp("2017-02-01") else "엔에이치스팩30호"

    sector = pd.DataFrame(
        [(d, t, "KOSDAQ", "기타", name(d, t)) for d in _month_starts(days) for t in value],
        columns=["date", "ticker", "market", "sector", "name"],
    )

    def load_prices(start=None, end=None, tickers=None, market=None, columns=None):
        out = px if start is None else px[px["date"] >= pd.Timestamp(start)]
        return out[["date", "ticker", *columns]].reset_index(drop=True)

    monkeypatch.setattr(bi.qdata_api, "load_krx_prices", load_prices)
    monkeypatch.setattr(bi.qdata_api, "load_krx_sector", _sector_loader(sector))

    out = bi.build_breadth_daily().set_index("date")

    jan = out.loc["2017-01-10"]  # 둘 다 스팩이던 날 — 보통주 하나만 센다
    assert jan["new_high_52w"] == 1
    assert jan["advances"] == 1
    assert jan["pct_above_ma20"] == pytest.approx(100.0)
    assert jan["total_value"] == pytest.approx(3e9 + 2e8 + 1e8)  # 거래대금은 스팩까지 전부

    feb = out.loc["2017-02-10"]  # 450050은 합병 뒤라 다시 센다
    assert feb["new_high_52w"] == 2
    assert feb["advances"] == 2
    assert feb["total_value"] == pytest.approx(3e9 + 2e8 + 1e8)


def test_flows_signals_drops_stocks_named_spac_today(monkeypatch):
    days = pd.bdate_range(end="2026-12-09", periods=270)
    tickers = ["000010", "440790", "450050"]
    # 440790(스팩)은 매일 외인 순매도 — 그대로 두면 연속일수 순위 1위다. 450050은 예전
    # 스팩이었지만 오늘 이름은 합병 회사라 남아야 한다.
    flows = pd.DataFrame(
        [
            (d, t, "KOSDAQ", inv, -1e7 if t == "440790" else (1e7 if i % 3 else -1e7))
            for i, d in enumerate(days)
            for t in tickers
            for inv in ("frgn", "inst", "indiv")
        ],
        columns=["date", "ticker", "market", "investor", "net_value"],
    )
    prices = pd.DataFrame(
        [
            (d, t, "KOSDAQ", 2000.0, 0.0, 5e10, 2000.0 + i)
            for i, d in enumerate(days)
            for t in tickers
        ],
        columns=["date", "ticker", "market", "close", "chg_pct", "mktcap", "adj_close"],
    )
    sector = pd.DataFrame(
        [
            (days[0], "000010", "KOSDAQ", "기타", "보통주A"),
            (days[0], "440790", "KOSDAQ", "기타", "하나29호스팩"),
            (days[0], "450050", "KOSDAQ", "기타", "엔에이치스팩30호"),
            (days[-1], "000010", "KOSDAQ", "기타", "보통주A"),
            (days[-1], "440790", "KOSDAQ", "기타", "하나29호스팩"),
            (days[-1], "450050", "KOSDAQ", "기타", "알에프바이오"),
        ],
        columns=["date", "ticker", "market", "sector", "name"],
    )

    def load_prices(start=None, end=None, tickers=None, market=None, columns=None):
        return prices[["date", "ticker", *columns]].copy()

    monkeypatch.setattr(bi, "_cache", {})
    monkeypatch.setattr(bi.qdata_api, "load_krx_flows", lambda *a, **k: flows.copy())
    monkeypatch.setattr(bi.qdata_api, "load_krx_prices", load_prices)
    monkeypatch.setattr(bi.qdata_api, "load_krx_sector", _sector_loader(sector))

    out = bi.build_flows_signals()

    assert "440790" not in set(out["ticker"])
    assert set(out["ticker"]) == {"000010", "450050"}
    assert len(out) == 4  # 남은 두 종목 × frgn/inst
    assert "440790" not in set(bi._cache["flows_signals"]["ticker"])  # spotlight 재사용분도
