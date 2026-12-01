"""regime_asset_perf 배치 — 귀속 시차(r-1 라벨)와 as_of 계약."""

import os
import sys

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
