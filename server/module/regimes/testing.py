"""결정적 합성 자료와 모델 실행기 — 테스트와 스모크용(pytest 비의존)."""

from __future__ import annotations

from typing import Literal, Mapping

import numpy as np
import pandas as pd

from module.regimes import registry
from module.regimes.engine import (
    ComputeContext,
    ModelOutput,
    validate_indicators,
    validate_timeline,
    validate_variants,
)
from module.regimes.pit.calendar import (
    MonthlyLag,
    fred_daily_available,
    kr_close_available,
    us_close_available,
)
from module.regimes.pit.loaders import market_series, monthly_series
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


def synthetic_two_state_returns(
    n: int,
    seed: int = SEED,
    mu: tuple[float, float] = (0.0006, -0.0008),
    sigma: tuple[float, float] = (0.0078, 0.0174),
    stay: tuple[float, float] = (0.9979, 0.9880),
) -> tuple[np.ndarray, np.ndarray]:
    """2상태 Markov 전환 Gaussian 일간 로그 수익률과 참 상태(0 = 첫 상태, 1 = 둘째 상태). 첫 날은 상태 0이다.

    기본 모수는 Nystrup et al. (2020) 표 1의 강세(상태 0)·약세(상태 1) 값이다. 전환 난수를 모두 뽑은 뒤 잡음을
    뽑으므로 같은 시드면 상태열은 n과 무관하게 앞부분이 같다.
    """
    rng = np.random.default_rng(seed)
    switch = rng.random(n)
    noise = rng.standard_normal(n)
    states = np.zeros(n, dtype=np.int64)
    for t in range(1, n):
        previous = states[t - 1]
        states[t] = previous if switch[t] < stay[previous] else 1 - previous
    return np.asarray(mu)[states] + np.asarray(sigma)[states] * noise, states


def synthetic_regime_prices(
    start: str = "2000-01-03", periods: int = 1600, seed: int = SEED
) -> pd.Series:
    """영업일 종가(첫 종가 100) — synthetic_two_state_returns의 로그 수익률을 쌓는다. 국면이 갈리는 가격이라
    추정형(HMM) 모델의 테스트·누수 가드 입력으로 쓴다."""
    idx = pd.bdate_range(start, periods=periods)
    returns, _ = synthetic_two_state_returns(periods - 1, seed)
    levels = np.concatenate([[0.0], np.cumsum(returns)])
    return pd.Series(100.0 * np.exp(levels), index=idx, name="close")


def as_market_series(series_id: str, prices: pd.Series, region: Literal["KR", "US"]) -> PitSeries:
    if region not in ("KR", "US"):
        raise ValueError(f"region은 KR 또는 US: {region!r}")
    avail = kr_close_available if region == "KR" else us_close_available
    return market_series(series_id, prices, avail)


def synthetic_monthly(
    start: str, end: str, seed: int = SEED, level: float = 100.0, vol: float = 0.5
) -> pd.Series:
    """월초 index의 결정적 월간 수준 시계열(평균회귀 없는 랜덤워크)."""
    idx = pd.date_range(start, end, freq="MS")
    rng = np.random.default_rng(seed)
    return pd.Series(level + np.cumsum(vol * rng.standard_normal(len(idx))), index=idx)


def monthly_to_daily(levels: pd.Series) -> pd.Series:
    """월 Period index 로그 수준을 일간 종가로 바꾼다 — 달마다 그 달 영업일 전체에 exp(level) × 100을 채운다.

    월말 종가의 자연로그가 level + ln 100이 된다(월간 모델을 손으로 만든 로그 지수로 시험할 때 쓴다).
    """
    index = levels.index
    if not isinstance(index, pd.PeriodIndex) or index.freqstr != "M":
        raise ValueError("levels는 월 Period index(freq M)여야 한다")
    days = pd.bdate_range(index.min().start_time, index.max().end_time.normalize())
    values = levels.reindex(days.to_period("M")).to_numpy(dtype="float64")
    return pd.Series(100.0 * np.exp(values), index=days, name="close")


_CLOSE_AVAILABILITY = {"kr_close": kr_close_available, "us_close": us_close_available}
# 시장 자료(quality market)로 바꾸는 공표 규칙 — 거래소 종가와 FRED 일간
_MARKET_AVAILABILITY = {**_CLOSE_AVAILABILITY, "fred_daily": fred_daily_available}
_MONTHLY_LAG = "monthly_lag:"
# 수정 없는 시장 금리의 월간 공표(R38) — 공표 규칙은 monthly_lag와 같고 quality만 market
_MONTHLY_LAG_MARKET = "monthly_lag_market:"


def run_model(
    model_id: str,
    inputs_by_key: Mapping[str, pd.Series | PitSeries],
    region: Literal["KR", "US"],
) -> ModelOutput:
    """등록된 모델을 한 번 계산해 산출물을 돌려준다(prior·deadline 없음) — 모델 테스트용.

    입력 키는 model.inputs(region)과 같아야 한다(엔진이 넘기는 입력과 같다). 값이 PitSeries면 그대로
    넘기고, pd.Series면 명세 InputSpec.availability로 PitSeries를 만든다.
    - kr_close·us_close: 그 거래소 종가의 공표 시각(market_series, quality market)
    - fred_daily: FRED 일간 — 미국 날짜 d + 2일 07:00 KST(market_series, quality market)
    - monthly_lag:<d>: 참조월 다음 달 d일 공표(monthly_series — 월초 ref_period, quality lag_rule)
    - monthly_lag_market:<d>: 위와 같은 공표 규칙, quality market(수정 없는 시장 금리 — R38)
    - 그 밖(vintage 등): Series 하나로는 만들 수 없어 ValueError — PitSeries로 넘긴다
    산출물은 엔진 계약(validate_timeline·validate_indicators·validate_variants)으로 검사한다.
    """
    model = registry.get_model(model_id)
    spec = model.spec
    if region not in spec.regions:
        raise ValueError(f"{model_id}: 명세 지역 {list(spec.regions)}에 없는 지역 {region!r}")
    keys = tuple(model.inputs(region))
    if set(inputs_by_key) != set(keys):
        raise ValueError(
            f"{model_id}/{region}: 입력 키 {sorted(inputs_by_key)} ≠ 모델 입력 {sorted(keys)}"
        )
    availability = {inp.id: inp.availability for inp in spec.inputs}
    unknown = [key for key in keys if key not in availability]
    if unknown:
        raise ValueError(f"{model_id}: 명세 inputs에 없는 입력 {unknown}")
    data = {key: _as_input(key, inputs_by_key[key], availability[key]) for key in keys}
    ctx = ComputeContext(region=region, prior=None, deadline=None, clock=lambda: 0.0)
    output = model.compute(data, ctx)
    if not isinstance(output, ModelOutput):
        raise TypeError(
            f"{model_id}: compute가 ModelOutput이 아닌 {type(output).__name__}을 돌려줬다"
        )
    if not output.complete:
        raise ValueError(f"{model_id}: compute가 complete=False를 돌려줬다")
    validate_timeline(output.timeline, spec)
    validate_indicators(output.indicators, spec)
    validate_variants(output.variants, spec)
    return output


def run_monthly(
    model_id: str,
    region: Literal["KR", "US"],
    px_start: str = "2000-01-03",
    rf_start: str = "2000-01-01",
    end: str = "2010-12-31",
    seed: int = SEED,
) -> ModelOutput:
    """월간 모델을 합성 지수와 합성 월 금리로 한 번 돌린다(run_model).

    입력은 명세 availability로 고른다 — 거래소 종가(kr_close·us_close) 입력에는 px_start부터의
    synthetic_daily_prices, monthly_lag 입력에는 rf_start부터의 월 금리(연 %, 4 근처의 랜덤워크)를 넘긴다.
    둘 다 end까지다.
    """
    model = registry.get_model(model_id)
    if region not in model.spec.regions:
        raise ValueError(f"{model_id}: 명세 지역 {list(model.spec.regions)}에 없는 지역 {region!r}")
    availability = {inp.id: inp.availability for inp in model.spec.inputs}
    inputs: dict[str, pd.Series] = {}
    for key in model.inputs(region):
        kind = availability.get(key, "")
        if kind in _CLOSE_AVAILABILITY:
            inputs[key] = synthetic_daily_prices(px_start, end, seed)
        elif kind.startswith((_MONTHLY_LAG, _MONTHLY_LAG_MARKET)):
            inputs[key] = synthetic_monthly(rf_start, end, seed, level=4.0, vol=0.1)
        else:
            raise ValueError(
                f"{model_id}: 입력 {key}(availability {kind!r})의 합성 자료를 만들 수 없다"
            )
    return run_model(model_id, inputs, region)


def _as_input(key: str, value: pd.Series | PitSeries, availability: str) -> PitSeries:
    if isinstance(value, PitSeries):
        return value
    if not isinstance(value, pd.Series):
        raise TypeError(f"{key}: pd.Series 또는 PitSeries여야 한다: {type(value).__name__}")
    if availability in _MARKET_AVAILABILITY:
        return market_series(key, value, _MARKET_AVAILABILITY[availability])
    if availability.startswith(_MONTHLY_LAG):
        return monthly_series(key, value, MonthlyLag(int(availability[len(_MONTHLY_LAG) :])))
    if availability.startswith(_MONTHLY_LAG_MARKET):
        return monthly_series(
            key, value, MonthlyLag(int(availability[len(_MONTHLY_LAG_MARKET) :])), "market"
        )
    raise ValueError(
        f"{key}: availability {availability!r} 입력은 Series 하나로 만들 수 없다 — PitSeries로 넘긴다"
    )
