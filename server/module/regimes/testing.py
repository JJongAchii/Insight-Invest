"""결정적 합성 자료 — 테스트와 스모크용(pytest 비의존)."""

from __future__ import annotations

from typing import Literal

import numpy as np
import pandas as pd

from module.regimes.pit.calendar import kr_close_available, us_close_available
from module.regimes.pit.series import PitSeries

SEED = 20261130


def synthetic_daily_prices(
    start: str = "2000-01-03",
    end: str = "2010-12-31",
    seed: int = SEED,
    drift: float = 0.0003,
    vol: float = 0.012,
    crash: tuple[str, str, float] | None = ("2008-09-01", "2009-03-09", -0.004),
) -> pd.Series:
    """영업일 기하 랜덤워크. crash 구간에는 일간 drift를 더한다."""
    idx = pd.bdate_range(start, end)
    rng = np.random.default_rng(seed)
    mu = np.full(len(idx), drift)
    if crash is not None:
        lo, hi, extra = crash
        mu[(idx >= pd.Timestamp(lo)) & (idx <= pd.Timestamp(hi))] += extra
    rets = mu + vol * rng.standard_normal(len(idx))
    return pd.Series(100.0 * np.exp(np.cumsum(rets)), index=idx, name="close")


def as_market_series(series_id: str, prices: pd.Series, region: Literal["KR", "US"]) -> PitSeries:
    avail = kr_close_available if region == "KR" else us_close_available
    dates = pd.DatetimeIndex(prices.index)
    obs = pd.DataFrame(
        {
            "ref_period": dates,
            "available_at": avail(dates),
            "value": prices.to_numpy(dtype="float64"),
            "quality": "market",
        }
    )
    return PitSeries(series_id, obs)


def synthetic_monthly(
    start: str, end: str, seed: int = SEED, level: float = 100.0, vol: float = 0.5
) -> pd.Series:
    """월초 index의 결정적 월간 수준 시계열(평균회귀 없는 랜덤워크)."""
    idx = pd.date_range(start, end, freq="MS")
    rng = np.random.default_rng(seed)
    return pd.Series(level + np.cumsum(vol * rng.standard_normal(len(idx))), index=idx)
