"""입력 로더 — qdata.api로만 읽는다(lazy import)."""

from __future__ import annotations

import logging
from typing import Protocol

import pandas as pd

from module.regimes.pit.calendar import kr_close_available, us_close_available
from module.regimes.pit.series import PitSeries

logger = logging.getLogger(__name__)


class InputMissing(Exception):
    """레이크에 입력이 없거나 비어 있다."""


class InputLoader(Protocol):
    def load(self, key: str) -> PitSeries: ...


def market_series(series_id: str, close: pd.Series, available) -> PitSeries:
    close = close.dropna()
    dates = pd.DatetimeIndex(close.index)
    obs = pd.DataFrame(
        {
            "ref_period": dates,
            "available_at": available(dates),
            "value": close.to_numpy(dtype="float64"),
            "quality": "market",
        }
    )
    return PitSeries(series_id, obs)


def _qdata(fn, *args, **kwargs):
    """qdata.api 호출만 KeyError·FileNotFoundError를 InputMissing으로 바꾼다."""
    try:
        return fn(*args, **kwargs)
    except (KeyError, FileNotFoundError) as exc:
        raise InputMissing(f"{getattr(fn, '__name__', fn)}: {exc}") from exc


class QdataLoader:
    KEYS = ("kospi_daily", "spx_daily")

    def __init__(self) -> None:
        self._cache: dict[str, PitSeries] = {}

    def load(self, key: str) -> PitSeries:
        if key not in self.KEYS:
            raise ValueError(f"지원하지 않는 입력 키: {key}")
        if key not in self._cache:
            self._cache[key] = getattr(self, f"_load_{key}")()
        return self._cache[key]

    def _load_kospi_daily(self) -> PitSeries:
        from qdata import api as qdata_api

        px = _qdata(qdata_api.load_krx_index_prices, codes=["1001"])
        master = _qdata(qdata_api.load_krx_index_master)
        if px.empty:
            raise InputMissing("kospi_daily: 1001 시세 없음")
        close = px.set_index(pd.to_datetime(px["date"]))["close"].sort_index().dropna()
        row = master[master["index_code"] == "1001"]
        launch = pd.to_datetime(row["launch_date"], errors="coerce").dropna()
        if launch.empty:
            logger.warning("kospi_daily: 마스터에 1001 launch_date 없음 — 자르지 않음")
        else:
            close = close[close.index >= launch.min()]
        if close.empty:
            raise InputMissing("kospi_daily: launch_date 이후 시세 없음")
        return market_series("kospi_daily", close, kr_close_available)

    def _load_spx_daily(self) -> PitSeries:
        from qdata import api as qdata_api

        wide = _qdata(qdata_api.load_prices, ["^GSPC"], fields=("adj_close",))
        close = wide["adj_close"]["^GSPC"].dropna()
        if close.empty:
            raise InputMissing("spx_daily: ^GSPC 시세 없음")
        return market_series("spx_daily", close, us_close_available)
