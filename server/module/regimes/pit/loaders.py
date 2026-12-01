"""입력 로더 — qdata.api로만 읽는다(lazy import)."""

from __future__ import annotations

import logging
from typing import Protocol

import pandas as pd

from module.regimes.pit.calendar import (
    MonthlyLag,
    fred_daily_available,
    kr_close_available,
    us_close_available,
)
from module.regimes.pit.series import PitSeries

logger = logging.getLogger(__name__)

KST = "Asia/Seoul"


class InputMissing(Exception):
    """레이크에 입력이 없거나 비어 있다."""


class InputLoader(Protocol):
    def load(self, key: str) -> PitSeries: ...


def input_cap(now: pd.Timestamp | None = None) -> pd.Timestamp:
    """회차 시각 now의 입력 상한(KST naive, R36). tz가 있으면 KST로 바꿔 tz를 떼고, naive면 KST로 본다.
    None이면 지금이다."""
    stamp = pd.Timestamp.now(tz=KST) if now is None else pd.Timestamp(now)
    return stamp if stamp.tzinfo is None else stamp.tz_convert(KST).tz_localize(None)


class CappedLoader:
    """다른 로더가 주는 시계열을 available_at ≤ cap인 관측만 남겨 돌려준다(PitSeries.truncate, R36).

    레이크에는 공표 시차 규칙상 아직 공표되지 않은 값이 있을 수 있다(fred_daily d+2일 07:00, MonthlyLag 등은
    보수적이다). 한 회차의 엔진·평가·종합이 같은 시점 보기를 쓰게 빌더가 하나를 만들어 넘기고, 엔진도 받은 로더를
    이것으로 감싼다. 자른 뒤 관측이 없으면 InputMissing이다. 받은 시계열은 바꾸지 않는다(truncate는 새 객체).
    """

    def __init__(self, loader: InputLoader, now: pd.Timestamp | None) -> None:
        self._loader = loader
        self.cap = input_cap(now)

    def load(self, key: str) -> PitSeries:
        series = self._loader.load(key)
        if series.obs.empty:
            raise InputMissing(f"{key}: 관측이 없다")
        capped = series.truncate(self.cap)
        if capped.obs.empty:
            raise InputMissing(f"{key}: {self.cap:%Y-%m-%d %H:%M}까지 공표된 관측이 없다")
        return capped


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


def monthly_series(
    series_id: str, values: pd.Series, lag: MonthlyLag, quality: str = "lag_rule"
) -> PitSeries:
    """월간 값(인덱스=참조월)을 월초 ref_period·공표 시차 규칙 공표시각의 PitSeries로 만든다.

    quality는 기본 lag_rule(빈티지 없는 개정 통계 — 최신 수정본)이다. 수정 없는 시장 금리(TB3MS·CD 91일,
    R38)는 "market"으로 만든다.
    """
    values = values.dropna()
    months = pd.DatetimeIndex(values.index).to_period("M").to_timestamp()
    obs = pd.DataFrame(
        {
            "ref_period": months,
            "available_at": lag.available(months),
            "value": values.to_numpy(dtype="float64"),
            "quality": quality,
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
    KEYS = (
        "kospi_daily",
        "spx_daily",
        "tb3ms_monthly",
        "cd91_monthly",
        "cli_usa_monthly",
        "cpi_us_monthly",
        "unrate_monthly",
        "t10y2y_daily",
        "vix_daily",
        "hyg_daily",
        "ief_daily",
    )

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

    def _fred_column(self, key: str, fred_id: str) -> pd.Series:
        from qdata import api as qdata_api

        wide = _qdata(qdata_api.load_fred, [fred_id])
        col = wide[fred_id].dropna()
        if col.empty:
            raise InputMissing(f"{key}: FRED {fred_id} 값 없음")
        return col

    def _fred_monthly(
        self, key: str, fred_id: str, day: int, quality: str = "lag_rule"
    ) -> PitSeries:
        return monthly_series(key, self._fred_column(key, fred_id), MonthlyLag(day), quality)

    def _fred_daily(self, key: str, fred_id: str) -> PitSeries:
        return market_series(key, self._fred_column(key, fred_id), fred_daily_available)

    def _load_tb3ms_monthly(self) -> PitSeries:
        return self._fred_monthly("tb3ms_monthly", "TB3MS", 5, "market")

    def _load_cpi_us_monthly(self) -> PitSeries:
        return self._fred_monthly("cpi_us_monthly", "CPIAUCSL", 20)

    def _load_unrate_monthly(self) -> PitSeries:
        # 다음 달 12일 00:00(R58) — BLS 고용 보고서는 10일 08:30 ET(같은 날 22:30 KST)에도 나와 10일 00:00은 이르다
        return self._fred_monthly("unrate_monthly", "UNRATE", 12)

    def _load_t10y2y_daily(self) -> PitSeries:
        return self._fred_daily("t10y2y_daily", "T10Y2Y")

    def _load_vix_daily(self) -> PitSeries:
        return self._fred_daily("vix_daily", "VIXCLS")

    def _load_cd91_monthly(self) -> PitSeries:
        from qdata import api as qdata_api

        wide = _qdata(qdata_api.load_ecos, "cd_91d_m")
        col = wide["cd_91d_m"].dropna()
        if col.empty:
            raise InputMissing("cd91_monthly: ECOS cd_91d_m 값 없음")
        return monthly_series("cd91_monthly", col, MonthlyLag(15), "market")

    def _load_cli_usa_monthly(self) -> PitSeries:
        from qdata import api as qdata_api

        cli = _qdata(qdata_api.load_oecd_cli, "USA").dropna()
        if cli.empty:
            raise InputMissing("cli_usa_monthly: OECD CLI USA 값 없음")
        return monthly_series("cli_usa_monthly", cli, MonthlyLag(20))

    def _us_etf(self, key: str, ticker: str) -> PitSeries:
        from datastore import prices as datastore_prices

        wide = _qdata(datastore_prices.us_adj_close_wide, ["HYG", "IEF"])
        if ticker not in wide.columns:
            raise InputMissing(f"{key}: us_prices에 {ticker} 없음")
        close = wide[ticker].dropna()
        if close.empty:
            raise InputMissing(f"{key}: {ticker} 시세 없음")
        return market_series(key, close, us_close_available)

    def _load_hyg_daily(self) -> PitSeries:
        return self._us_etf("hyg_daily", "HYG")

    def _load_ief_daily(self) -> PitSeries:
        return self._us_etf("ief_daily", "IEF")
