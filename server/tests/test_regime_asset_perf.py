"""regime_asset_perf 배치 — 귀속 시차(r-1 라벨)와 as_of 계약."""

import os
import sys

import numpy as np
import pandas as pd

_SCRIPTS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "scripts"))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

import build_insights as bi  # noqa: E402


def _m(*months):
    return pd.PeriodIndex(list(months), freq="M")


def _patch(monkeypatch, phases, rets):
    monkeypatch.setattr(bi.regime, "phase_history", lambda: pd.DataFrame({"phase": phases}))
    monkeypatch.setattr(bi, "_monthly_returns", lambda: rets)


# 라벨 2023-12·2024-01·2024-02 → 수익 2024-01·02·03에 귀속(r-1 라벨)
PHASES = pd.Series(
    ["Goldilocks", "Reflation", "Stagflation"], index=_m("2023-12", "2024-01", "2024-02")
)


def _sources(monkeypatch, us_last, kr_last, phases=PHASES):
    """실제 _monthly_returns가 읽는 원천 둘 — 미국 ETF 수정 종가(SPY)와 KOSPI 지수를 각자의 마지막 날까지(영업일)."""
    us_days = pd.bdate_range("2023-11-01", us_last)
    kr_days = pd.bdate_range("2023-11-01", kr_last)
    us = pd.DataFrame({"SPY": 100.0 + np.arange(len(us_days))}, index=us_days)
    kr = pd.DataFrame(
        {"index": "KOSPI", "date": kr_days, "close": 2500.0 + np.arange(len(kr_days))}
    )
    monkeypatch.setattr(bi.prices, "us_adj_close_wide", lambda tickers: us)
    monkeypatch.setattr(bi.qdata_api, "load_krx_index", lambda: kr)
    monkeypatch.setattr(bi.regime, "phase_history", lambda: pd.DataFrame({"phase": phases}))


def test_mid_month_build_excludes_the_month_in_progress(monkeypatch):
    # 3/15에 돌린 빌드 — 3월은 진행 중이라 월간 수익이 아니다. 3월 수익(2월 라벨)은 귀속하지 않고 as_of는 2월 말이다
    _sources(monkeypatch, us_last="2024-03-15", kr_last="2024-03-15")
    df = bi.build_regime_asset_perf()
    assert set(df["phase"]) == {"Goldilocks", "Reflation"}  # 3월 수익 ← 2월 라벨(Stagflation) 없음
    assert set(df["ticker"]) == {"SPY", "KOSPI"}
    assert set(df["n_months"]) == {1}
    assert set(df["as_of"]) == {"2024-02-29"}


def test_month_counts_once_its_last_session_closed(monkeypatch):
    # 달력 말일이 아니라 그 달 마지막 거래 세션이 기준이다 — 2024-03-29는 미국 성금요일 휴장(XNYS 마지막 세션 3/28),
    # KRX는 3/29가 마지막 세션이다
    _sources(monkeypatch, us_last="2024-03-28", kr_last="2024-03-29")
    df = bi.build_regime_asset_perf().set_index(["phase", "ticker"])
    assert df.loc[("Stagflation", "SPY"), "n_months"] == 1
    assert df.loc[("Stagflation", "KOSPI"), "n_months"] == 1
    assert set(df["as_of"]) == {"2024-03-31"}


def test_month_counts_only_when_complete_for_every_source(monkeypatch):
    # 미국은 3월이 끝났지만(3/28 마지막 세션) KOSPI는 3/29 세션 전이다 — 표의 as_of 하나가 모든 행에 맞게, 두 출처가
    # 모두 끝난 달까지만 둔다
    _sources(monkeypatch, us_last="2024-03-28", kr_last="2024-03-28")
    df = bi.build_regime_asset_perf()
    assert "Stagflation" not in set(df["phase"])
    assert set(df["as_of"]) == {"2024-02-29"}


def test_regime_asset_perf_attributes_next_month_return(monkeypatch):
    phases = pd.Series(["Goldilocks", "Stagflation"], index=_m("2024-01", "2024-02"))
    rets = pd.DataFrame({"SPY": [1.0, 2.0, 3.0]}, index=_m("2024-01", "2024-02", "2024-03"))
    _patch(monkeypatch, phases, rets)
    df = bi.build_regime_asset_perf().set_index("phase")
    assert df.loc["Goldilocks", "mean_monthly_ret"] == 2.0  # 2024-02 수익 ← 2024-01 라벨
    assert df.loc["Stagflation", "mean_monthly_ret"] == 3.0  # 2024-03 수익 ← 2024-02 라벨
    assert set(df["as_of"]) == {"2024-03-31"}


def test_return_month_without_previous_label_is_dropped(monkeypatch):
    # 2024-01 수익은 2023-12 라벨이 없어 버려진다 (같은 달 라벨로 대신 귀속하지 않는다).
    phases = pd.Series(["Goldilocks"], index=_m("2024-01"))
    rets = pd.DataFrame({"SPY": [100.0, 2.0]}, index=_m("2024-01", "2024-02"))
    _patch(monkeypatch, phases, rets)
    df = bi.build_regime_asset_perf()
    assert len(df) == 1
    row = df.iloc[0]
    assert row["mean_monthly_ret"] == 2.0 and row["n_months"] == 1
    assert row["as_of"] == "2024-02-29"


def test_screen_facing_columns_unchanged(monkeypatch):
    phases = pd.Series(["Goldilocks", "Stagflation"], index=_m("2024-01", "2024-02"))
    rets = pd.DataFrame({"SPY": [1.0, 2.0, 3.0]}, index=_m("2024-01", "2024-02", "2024-03"))
    _patch(monkeypatch, phases, rets)
    df = bi.build_regime_asset_perf()
    assert list(df.columns) == [
        "phase",
        "ticker",
        "mean_monthly_ret",
        "ann_ret",
        "hit_rate",
        "n_months",
        "as_of",
    ]
