"""시장 상태 모델 — Daniel & Moskowitz (2016) 약세 상태, Lunde & Timmermann (2004) 강세·약세 필터,
월간 수익 규칙 셋(Moskowitz·Ooi·Pedersen 2012 시계열 모멘텀, Goulding·Harvey·Mazzoleni 2023 모멘텀 4국면,
Cooper·Gutierrez·Hameed 2004 시장 상태)."""

from __future__ import annotations

import math
from typing import Mapping

import numpy as np
import pandas as pd

from module.regimes import registry
from module.regimes.engine import ComputeContext, ModelOutput
from module.regimes.models._monthly import month_end_closes, monthly_excess_returns
from module.regimes.pit.series import PitSeries, single_vintage_obs
from module.regimes.spec import (
    Cadence,
    Evidence,
    Fidelity,
    FidelityTarget,
    Horizon,
    InputSpec,
    Kind,
    ModelSpec,
    Question,
    ScoreDef,
    SourceRef,
    StateDef,
)
from module.regimes.store import INDICATOR_COLUMNS, TIMELINE_COLUMNS

LOOKBACK_MONTHS = 24
_INPUT = {"KR": "kospi_daily", "US": "spx_daily"}

SPEC = ModelSpec(
    id="dm_bear",
    version="1",
    question=Question.MARKET,
    regions=("KR", "US"),
    horizon=Horizon.MARKET,
    cadence=Cadence.MONTHLY,
    kind=Kind.RULE,
    name_ko="약세 상태 (과거 24개월 누적수익)",
    name_en="Bear state (past 24-month cumulative return)",
    institution="Daniel & Moskowitz (2016, JFE)",
    authors="Kent Daniel, Tobias J. Moskowitz",
    year=2016,
    sources=(
        SourceRef(
            "Momentum crashes",
            "https://doi.org/10.1016/j.jfineco.2015.12.002",
            Evidence.ORIGINAL,
        ),
    ),
    fidelity=Fidelity.F1,
    substitutions=(
        "미국: 원문 CRSP VW 총수익 대신 S&P 500 가격지수(^GSPC)",
        "한국: KOSPI 가격지수(배당 미포함)",
    ),
    states=(
        StateDef(
            "bear",
            "약세",
            "Bear",
            "bear",
            "판정월 말 기준 과거 24개월 누적수익이 0보다 작다",
        ),
        StateDef(
            "normal",
            "평시",
            "Normal",
            "bull",
            "판정월 말 기준 과거 24개월 누적수익이 0 이상이다",
        ),
    ),
    score=ScoreDef("과거 24개월 누적수익", "%", 2, (("기준", 0.0),)),
    inputs=(
        InputSpec(
            "kospi_daily", "KOSPI 일간 종가", "kr_close", "월말 종가, 24개월 전 월말 대비 수익"
        ),
        InputSpec(
            "spx_daily", "S&P 500 일간 종가", "us_close", "월말 종가, 24개월 전 월말 대비 수익"
        ),
    ),
    rule_ko="판정월 말 종가 기준으로 과거 24개월 누적수익이 0보다 작으면 약세, 아니면 평시",
    limitations_ko=(),
    fidelity_targets=(
        FidelityTarget(
            "cooper2004_down_months",
            "Cooper et al. (2004) 표 IV 24개월 규칙, 1929~1995: DOWN 131개월·UP 667개월",
            "Ken French 시장 수익으로 ±1개월(P0b 뒤); ^GSPC는 정성",
            "descriptive",
        ),
    ),
    revised_policy="same",
)


class DmBear:
    spec = SPEC

    def inputs(self, region: str) -> tuple[str, ...]:
        return (_INPUT[region],)

    def compute(self, data: Mapping[str, PitSeries], ctx: ComputeContext) -> ModelOutput:
        series = data[_INPUT[ctx.region]]
        m = month_end_closes(series, ctx.region).set_index("ref_month")
        base = m["close"].copy()
        base.index = base.index + LOOKBACK_MONTHS  # m월 행에 m-24월 종가를 맞춘다
        prev = base.reindex(m.index)
        cum = (m["close"] / prev - 1.0) * 100.0
        keep = cum.notna()
        m, cum = m[keep], cum[keep]
        timeline = pd.DataFrame(
            {
                "decision_date": pd.to_datetime(m["available_at"].to_numpy()),
                "ref_period": [str(p) for p in m.index],
                "mode": "realtime",
                "state": ["bear" if v < 0.0 else "normal" for v in cum],
                "score": cum.to_numpy(dtype="float64"),
                "flags": "",
                "vintage_quality": "market",
            }
        )[TIMELINE_COLUMNS]
        dates = pd.to_datetime(m["close_date"].to_numpy())
        indicators = pd.concat(
            [
                pd.DataFrame(
                    {
                        "date": dates,
                        "mode": "realtime",
                        "indicator": "cum_return_24m",
                        "value": cum.to_numpy(dtype="float64"),
                    }
                ),
                pd.DataFrame(
                    {"date": dates, "mode": "realtime", "indicator": "threshold", "value": 0.0}
                ),
            ],
            ignore_index=True,
        )[INDICATOR_COLUMNS]
        return ModelOutput(timeline=timeline, indicators=indicators)


DM_BEAR = registry.register(DmBear())


# ---- lt_filter: Lunde & Timmermann (2004) 강세·약세 필터 -------------------------------------------

# 변형 이름 → (λ₁ 강세 전환 상승 %, λ₂ 약세 전환 하락 %). 원문의 네 필터이고 첫 원소가 기본 변형이다
LT_FILTERS: dict[str, tuple[int, int]] = {
    "20-15": (20, 15),
    "20-10": (20, 10),
    "15-15": (15, 15),
    "15-10": (15, 10),
}
_LT_DEFAULT = next(iter(LT_FILTERS))
_LT_RISE, _LT_FALL = LT_FILTERS[_LT_DEFAULT]
_LT_INDICATORS = ("running_peak", "running_trough", "drawdown_pct", "rise_pct")
_LT_WP = (
    "https://web.archive.org/web/20030510125547/"
    "http://www.econ.ucsd.edu:80/~atimmerm/dur-14-2.pdf"
)

LT_SPEC = ModelSpec(
    id="lt_filter",
    version="1",
    question=Question.MARKET,
    regions=("KR", "US"),
    horizon=Horizon.MARKET,
    cadence=Cadence.DAILY,
    kind=Kind.RULE,
    name_ko="강세·약세 필터 (Lunde–Timmermann)",
    name_en="Bull/bear filter (Lunde–Timmermann)",
    institution="Lunde & Timmermann (2004, JBES)",
    authors="Asger Lunde, Allan Timmermann",
    year=2004,
    sources=(
        SourceRef(
            "Duration Dependence in Stock Prices: An Analysis of Bull and Bear Markets",
            "https://doi.org/10.1198/073500104000000136",
            Evidence.SECONDARY,
        ),
        SourceRef(
            "Duration Dependence in Stock Prices — 2002-07-09 작업 논문판(인터넷 아카이브 사본)",
            _LT_WP,
            Evidence.ORIGINAL_COPY,
        ),
    ),
    fidelity=Fidelity.F1,
    substitutions=(
        "미국: 원문 배당 포함 일간 지수(Schwert 1885~1962 + CRSP S&P 500) 대신 S&P 500 가격지수(^GSPC)",
        "한국: KOSPI 가격지수(원문은 미국 자료만 쓴다)",
    ),
    states=(
        StateDef(
            "bull",
            "강세",
            "Bull",
            "bull",
            "약세 구간 최저가 대비 λ₁(기본 20%)보다 더 오른 날부터, 강세 구간 최고가 대비 "
            "λ₂(기본 15%)보다 더 떨어지기 전까지",
        ),
        StateDef(
            "bear",
            "약세",
            "Bear",
            "bear",
            "강세 구간 최고가 대비 λ₂(기본 15%)보다 더 떨어진 날부터, 약세 구간 최저가 대비 "
            "λ₁(기본 20%)보다 더 오르기 전까지",
        ),
    ),
    score=ScoreDef(
        "고점 대비 낙폭(강세)·저점 대비 상승폭(약세)",
        "%",
        2,
        (("약세 전환", -float(_LT_FALL)), ("강세 전환", float(_LT_RISE))),
    ),
    inputs=(
        InputSpec("kospi_daily", "KOSPI 일간 종가", "kr_close", "일간 종가 그대로"),
        InputSpec("spx_daily", "S&P 500 일간 종가", "us_close", "일간 종가 그대로"),
    ),
    rule_ko=(
        "강세 중에는 그 강세 구간의 최고가를 따라가다가 종가가 최고가 대비 λ₂보다 더 떨어지면"
        "(종가 < 최고가 × (1 − λ₂)) 그날 약세로 바꾼다. 약세 중에는 그 약세 구간의 최저가를 따라가다가 "
        "종가가 최저가 대비 λ₁보다 더 오르면(종가 > 최저가 × (1 + λ₁)) 그날 강세로 바꾼다. 종가가 임계와 "
        "꼭 같으면 바꾸지 않는다. 기본 (λ₁, λ₂)는 (20%, 15%)이고 원문 변형 (20, 10)·(15, 15)·(15, 10)도 "
        "함께 계산한다. 최소 지속기간은 없다. "
        "실시간 이력은 발동일에 바뀌고, 사후 이력은 새 국면을 직전 최고가(약세로 바뀔 때) 또는 "
        "최저가(강세로 바뀔 때) 다음 거래일부터로 소급한다."
    ),
    limitations_ko=(
        "시작 상태(설계 판단): 원문은 시작 상태를 정해 두고 출발한다. 여기서는 첫 관측 뒤 처음으로 종가가 "
        "첫 관측 이후 최저가 × (1 + λ₁)보다 높아지면 강세, 첫 관측 이후 최고가 × (1 − λ₂)보다 낮아지면 "
        "약세로 시작하고 그 전에는 판정하지 않는다. 사후 이력은 그 최저가(최고가) 다음 거래일부터다.",
        "^GSPC·KOSPI는 배당 미포함 가격지수(원문은 배당 포함)다. 원문 표본은 미국 1885~1997 일간 명목·실질 "
        "지수이고 ^GSPC는 1927년 말부터라, 원문 표 1과는 정성 비교만 한다.",
        "사후 이력의 마지막 구간은 잠정이다 — 다음 전환이 발동하면 마지막 극값 다음 날부터 소급해 바뀐다.",
        "규칙은 2002-07-09 작업 논문판(인터넷 아카이브 사본)의 식 (1)~(4)를 따랐다. 게재본(2004, JBES)의 "
        "본문·표와는 대조하지 않았다.",
    ),
    fidelity_targets=(
        FidelityTarget(
            "lt2002_table1",
            "Lunde & Timmermann (2002판) 표 1, 명목 1885~1997 일간: (20,15) 38구간·강세 평균 119.8주·"
            "약세 42.63주; (20,10) 66; (15,15) 48; (15,10) 86",
            "정성 비교(^GSPC는 1927년부터·배당 제외라 표본·입력이 다름)",
            "descriptive",
        ),
    ),
    variants=tuple(LT_FILTERS),
    revised_policy="separate",
)


def _pct(price: float, base: float) -> float:
    """base 대비 등락률 %. 지표(drawdown_pct·rise_pct)와 같은 식·같은 연산 순서다."""
    return 100.0 * (price - base) / base


def lt_filter_path(close: pd.Series, rise_pct: float, fall_pct: float) -> pd.DataFrame:
    """종가 하나(거래일 순)에 Lunde–Timmermann 필터를 돌린다. 행은 close의 거래일마다 하나다.

    열:
    - realtime: 그날 종가까지로 정한 상태("bull"·"bear"). 상태가 처음 정해지기 전에는 None.
    - revised: 사후 상태 — 새 국면을 직전 극값 다음 날부터로 소급한다. 첫 소급일 전에는 None이고, 표본 끝
      구간은 다음 전환이 나면 바뀐다.
    - running_peak·running_trough: 그날까지의 극값. 강세 중에는 그 강세 구간의 최고가를 따라가고 최저가는
      직전 약세 구간의 것(첫 구간이면 첫 관측 이후 최저가)으로 둔다. 약세는 반대다.
    - drawdown_pct·rise_pct: running_peak 대비 낙폭 %·running_trough 대비 상승폭 %. 상태가 정해지기 전은 NaN.

    규칙:
    - 강세 중 drawdown_pct < −λ₂(= 종가 < 최고가 × (1 − λ₂))면 그날 약세, 약세 중 rise_pct > λ₁이면 그날
      강세다(원문 식 (1)·(4)의 엄격 부등호 — 임계와 같은 종가에서는 바꾸지 않는다). 지표와 같은 % 단위로
      비교해 지표가 임계를 넘는 날과 상태가 바뀌는 날이 늘 같고, 임계와 같은 값도 정확히 같게 본다(115와
      100 × 1.15를 곱으로 비교하면 곱이 114.99999999999999라 바뀌어 버린다). 발동일의 반대쪽 지표는 직전
      구간 극값 기준이라 임계를 넘은 값이 그대로 보인다.
    - 새 구간의 극값은 발동일 종가에서 시작한다 — 강세 구간의 최고가는 그 강세 구간 안에서만 잰다.
    - 극값은 같은 값도 갱신한다(원문 식 (1)·(4)의 ≥·≤). 같은 극값이 여러 날이면 마지막 날이 극값일이다.
    - 시작(설계 판단): 첫 관측 뒤 처음으로 첫 관측 이후 최저가 대비 상승폭 > λ₁이면 강세, 최고가 대비
      낙폭 < −λ₂이면 약세로 시작한다. 둘은 같은 날 함께 일어날 수 없다(먼저 일어난 쪽이 이미 시작한다).
    """
    prices = close.to_numpy(dtype="float64")
    if not (np.isfinite(prices) & (prices > 0)).all():
        raise ValueError("lt_filter: 가격은 양수여야 한다(NaN·0·음수 불가)")
    if not (close.index.is_monotonic_increasing and close.index.is_unique):
        raise ValueError("lt_filter: 종가는 거래일 순이고 날짜가 겹치지 않아야 한다")
    n = len(prices)
    realtime = np.full(n, None, dtype=object)
    peaks = np.full(n, np.nan)
    troughs = np.full(n, np.nan)
    starts: list[tuple[int, str]] = []  # (사후 구간 시작 위치, 상태) — 위치는 늘어나기만 한다
    state: str | None = None
    peak = trough = float(prices[0]) if n else float("nan")
    peak_at = trough_at = 0
    for t in range(1, n):
        price = float(prices[t])
        switched = None
        if state is None:  # 시작 전: 첫 관측 이후 최저가·최고가로 두 방향을 함께 본다
            if _pct(price, trough) > rise_pct:
                switched = "bull"
            elif _pct(price, peak) < -fall_pct:
                switched = "bear"
            else:
                if price >= peak:
                    peak, peak_at = price, t
                if price <= trough:
                    trough, trough_at = price, t
        elif state == "bull":
            if price >= peak:
                peak, peak_at = price, t
            elif _pct(price, peak) < -fall_pct:
                switched = "bear"
        elif price <= trough:
            trough, trough_at = price, t
        elif _pct(price, trough) > rise_pct:
            switched = "bull"
        # 사후 구간은 직전 극값 다음 날부터다. 새 구간의 극값은 오늘 종가에서 시작한다
        if switched == "bull":
            starts.append((trough_at + 1, "bull"))
            peak, peak_at = price, t
        elif switched == "bear":
            starts.append((peak_at + 1, "bear"))
            trough, trough_at = price, t
        state = switched or state
        if state is not None:
            realtime[t] = state
            peaks[t], troughs[t] = peak, trough
    revised = np.full(n, None, dtype=object)
    ends = [start for start, _ in starts[1:]] + [n]
    for (start, spell), end in zip(starts, ends):
        revised[start:end] = spell
    return pd.DataFrame(
        {
            "realtime": realtime,
            "revised": revised,
            "running_peak": peaks,
            "running_trough": troughs,
            "drawdown_pct": 100.0 * (prices - peaks) / peaks,
            "rise_pct": 100.0 * (prices - troughs) / troughs,
        },
        index=close.index,
    )


def _lt_timeline(
    path: pd.DataFrame, available: pd.DatetimeIndex, modes: tuple[str, ...]
) -> pd.DataFrame:
    """lt_filter_path 결과를 timeline 행으로 바꾼다(modes 순). 판정 시각은 그 거래일 종가의 공표 시각이다.
    realtime 점수는 강세면 drawdown_pct, 약세면 rise_pct이고 revised 행에는 점수를 두지 않는다(NaN)."""
    parts: dict[str, list[np.ndarray]] = {
        c: [] for c in ("decision_date", "ref_period", "mode", "state", "score")
    }
    for mode in modes:
        states = path[mode].to_numpy(dtype=object)
        on = pd.notna(states)
        if mode == "realtime":
            bull = states == "bull"
            score = np.where(bull, path["drawdown_pct"].to_numpy(), path["rise_pct"].to_numpy())[on]
        else:
            score = np.full(int(on.sum()), np.nan)
        parts["decision_date"].append(available[on].to_numpy())
        parts["ref_period"].append(path.index[on].strftime("%Y-%m-%d").to_numpy(dtype=object))
        parts["mode"].append(np.full(int(on.sum()), mode, dtype=object))
        parts["state"].append(states[on])
        parts["score"].append(score)
    frame = pd.DataFrame({column: np.concatenate(values) for column, values in parts.items()})
    frame["flags"] = ""
    frame["vintage_quality"] = "market"
    return frame[TIMELINE_COLUMNS]


def _lt_indicators(path: pd.DataFrame, rise_pct: float, fall_pct: float) -> pd.DataFrame:
    """실시간 지표 — 상태가 정해진 날마다 극값 둘·등락률 둘과 임계 둘(drawdown −λ₂, rise +λ₁)."""
    on = pd.notna(path["realtime"].to_numpy(dtype=object))
    days = int(on.sum())
    blocks = [(name, path[name].to_numpy()[on]) for name in _LT_INDICATORS]
    blocks += [
        ("drawdown_threshold", np.full(days, -float(fall_pct))),
        ("rise_threshold", np.full(days, float(rise_pct))),
    ]
    return pd.DataFrame(
        {
            "date": np.concatenate([path.index[on].to_numpy()] * len(blocks)),
            "mode": "realtime",
            "indicator": np.repeat([name for name, _ in blocks], days),
            "value": np.concatenate([values for _, values in blocks]),
        }
    )[INDICATOR_COLUMNS]


class LtFilter:
    spec = LT_SPEC

    def inputs(self, region: str) -> tuple[str, ...]:
        return (_INPUT[region],)

    def compute(self, data: Mapping[str, PitSeries], ctx: ComputeContext) -> ModelOutput:
        obs = single_vintage_obs(data[_INPUT[ctx.region]])
        close = pd.Series(obs["value"].to_numpy(), index=pd.DatetimeIndex(obs["ref_period"]))
        available = pd.DatetimeIndex(obs["available_at"])
        paths = {name: lt_filter_path(close, *LT_FILTERS[name]) for name in LT_FILTERS}
        default = paths[_LT_DEFAULT]
        # 기본 변형은 timeline(실시간·사후), 비기본 변형은 실시간 행만 variants에 담는다 — 행이 없어도 낸다
        variants = {
            name: _lt_timeline(path, available, ("realtime",))
            for name, path in paths.items()
            if name != _LT_DEFAULT
        }
        return ModelOutput(
            timeline=_lt_timeline(default, available, ("realtime", "revised")),
            indicators=_lt_indicators(default, _LT_RISE, _LT_FALL),
            variants=variants,
        )


LT_FILTER = registry.register(LtFilter())


# ---- 월간 수익 규칙: tsmom·ghm_cycle·cgh_state ---------------------------------------------------
#
# 세 규칙 모두 달력 달 창(m−k+1 … m)의 월 수익으로 끝 달 m을 판정한다(_trailing_windows). 판정 시각은
# m월 월말 종가의 공표 시각이고 실시간 행만 낸다(revised_policy="same"). 초과수익은 월 가격수익 − 전월(m−1)
# 평균 금리 ÷ 1200이다(monthly_excess_returns).

_RATE = {"KR": "cd91_monthly", "US": "tb3ms_monthly"}
_MONTH_END_INPUTS = (
    InputSpec("kospi_daily", "KOSPI 일간 종가", "kr_close", "월말 종가 → 월 가격수익"),
    InputSpec("spx_daily", "S&P 500 일간 종가", "us_close", "월말 종가 → 월 가격수익"),
)
_RATE_INPUTS = (
    InputSpec(
        "cd91_monthly",
        "ECOS CD 91일 금리 월평균(cd_91d_m, 연 %)",
        "monthly_lag_market:15",
        "전월(m−1) 평균 금리 ÷ 1200 = m월 무위험 수익",
    ),
    InputSpec(
        "tb3ms_monthly",
        "FRED TB3MS 3개월 T-bill 금리 월평균(연 %)",
        "monthly_lag_market:5",
        "전월(m−1) 평균 금리 ÷ 1200 = m월 무위험 수익",
    ),
)
_ZERO_THRESHOLD = (("기준", 0.0),)
# 초과수익 규칙(tsmom·ghm_cycle)이 함께 쓰는 한계
_RF_LIMITATION = (
    "무위험 수익은 전월(m−1) 평균 금리 ÷ 1200이다(판정 때 m월 평균은 아직 공표 전이다). 금리 이력이 지수보다 "
    "늦게 시작해 미국은 TB3MS(1934-01부터)로 1935-01부터, 한국은 CD 91일(1991-03부터)로 1992-03부터 판정한다. "
    "판정 시각까지 전월 금리가 공표되지 않은 달은 초과수익이 없고, 그 달을 품은 12개월 창은 판정하지 않는다"
    "(설계 판단 — 0으로 채우거나 앞의 달로 창을 늘이지 않는다)."
)
_MARKET_RATE_LIMITATION = (
    "금리는 수정 없는 시장 금리라 공표 시차 규칙(미국 다음 달 5일, 한국 다음 달 15일)만 적용한다. 그래서 지수와 "
    "금리 모두 market이고 판정 행의 시점 품질도 market이다."
)


def _trailing_windows(monthly: pd.Series, months: int) -> tuple[pd.PeriodIndex, np.ndarray]:
    """월 값(월 Period index)의 달력 창 m−months+1 … m — 창의 달이 모두 있는 끝 달 m과 창 행렬을 돌려준다.

    행렬의 행은 끝 달 m, 열은 오래된 달부터다. 빠진 달(행이 없거나 NaN)이 창에 들면 그 m은 뺀다 — 0이나 앞
    값으로 채우지 않고, 앞의 달로 창을 늘이지도 않는다. 집계는 창마다 그 창의 값만으로 한다(이동 합처럼 앞선
    이력의 반올림 잔차가 섞이지 않아, 같은 창이면 표본이 어디서 시작하든 같은 값이다).
    """
    index = monthly.index
    if not isinstance(index, pd.PeriodIndex) or index.freqstr != "M":
        raise ValueError("월 값은 월 Period index(freq M)여야 한다")
    if not (index.is_monotonic_increasing and index.is_unique):
        raise ValueError("월 값의 달은 오름차순이고 겹치지 않아야 한다")
    if len(index) < months:
        return pd.PeriodIndex([], freq="M"), np.empty((0, months))
    calendar = pd.period_range(index[0], index[-1], freq="M")
    values = monthly.reindex(calendar).to_numpy(dtype="float64")
    windows = np.lib.stride_tricks.sliding_window_view(values, months)
    complete = ~np.isnan(windows).any(axis=1)
    return calendar[months - 1 :][complete], windows[complete]


def _compound(windows: np.ndarray) -> np.ndarray:
    """창마다 누적수익 ∏(1 + r) − 1 — 오래된 달부터 차례로 곱한다."""
    return np.array([math.prod(1.0 + row) for row in windows], dtype="float64") - 1.0


def _mean(windows: np.ndarray) -> np.ndarray:
    """창마다 산술 평균. 합은 math.fsum으로 정확히 반올림한다 — 판정은 평균의 부호라, 양·음 수익이 맞서 합이
    0인 창은 정확히 0이다."""
    return np.array([math.fsum(row) for row in windows], dtype="float64") / windows.shape[1]


def _month_end(series: PitSeries, region: str) -> pd.DataFrame:
    """월말 종가 표(month_end_closes)를 ref_month Period index로 돌려준다.

    월말 종가가 양수·유한이 아니면 ValueError다 — 수익률이 inf·NaN이 되어 판정이 조용히 틀어진다.
    """
    closes = month_end_closes(series, region)
    close = closes["close"].to_numpy(dtype="float64")
    if not (np.isfinite(close) & (close > 0)).all():
        raise ValueError(f"{series.series_id}: 월말 종가는 양수여야 한다(0·음수·무한대 불가)")
    return closes.set_index(pd.PeriodIndex(closes["ref_month"], freq="M"))


def _price_returns(closes: pd.DataFrame) -> pd.Series:
    """이웃한 두 달의 월말 종가로 낸 월 가격수익(ref_month index). 앞 달 종가가 없는 달은 뺀다."""
    close = closes["close"].astype("float64")
    previous = close.copy()
    previous.index = previous.index + 1  # m월 행에 m−1월 종가를 맞춘다
    return (close / previous.reindex(close.index) - 1.0).dropna()


def _excess_returns(price: PitSeries, rate: PitSeries, region: str) -> pd.Series:
    """월 초과수익(ref_month index) — monthly_excess_returns(전월 금리)의 excess 열."""
    table = monthly_excess_returns(price, rate, region)
    return pd.Series(
        table["excess"].to_numpy(dtype="float64"),
        index=pd.PeriodIndex(table["ref_month"], freq="M"),
    )


def _rule_timeline(
    closes: pd.DataFrame,
    ends: pd.PeriodIndex,
    states: np.ndarray | pd.Series,
    score: np.ndarray,
    quality: str,
) -> pd.DataFrame:
    """끝 달 ends의 실시간 판정 행. 판정 시각은 그달 월말 종가의 공표 시각, flags는 없다."""
    return pd.DataFrame(
        {
            "decision_date": pd.to_datetime(closes["available_at"].reindex(ends).to_numpy()),
            "ref_period": np.array([str(month) for month in ends], dtype=object),
            "mode": "realtime",
            "state": np.asarray(states, dtype=object),
            "score": np.asarray(score, dtype="float64"),
            "flags": "",
            "vintage_quality": quality,
        }
    )[TIMELINE_COLUMNS]


def _rule_indicators(
    closes: pd.DataFrame, ends: pd.PeriodIndex, blocks: dict[str, np.ndarray]
) -> pd.DataFrame:
    """실시간 지표 — 끝 달 월말 종가일(date)마다 이름별 값."""
    dates = pd.to_datetime(closes["close_date"].reindex(ends).to_numpy()).to_numpy()
    return pd.DataFrame(
        {
            "date": np.tile(dates, len(blocks)),
            "mode": "realtime",
            "indicator": np.repeat(list(blocks), len(dates)),
            "value": np.concatenate([np.asarray(v, dtype="float64") for v in blocks.values()]),
        }
    )[INDICATOR_COLUMNS]


# ---- tsmom: Moskowitz, Ooi & Pedersen (2012) 시계열 모멘텀 -----------------------------------------

TSMOM_MONTHS = 12

TSMOM_SPEC = ModelSpec(
    id="tsmom",
    version="1",
    question=Question.MARKET,
    regions=("KR", "US"),
    horizon=Horizon.MARKET,
    cadence=Cadence.MONTHLY,
    kind=Kind.RULE,
    name_ko="시계열 모멘텀 (과거 12개월 초과수익)",
    name_en="Time-series momentum (past 12-month excess return)",
    institution="Moskowitz, Ooi & Pedersen (2012, JFE)",
    authors="Tobias J. Moskowitz, Yao Hua Ooi, Lasse Heje Pedersen",
    year=2012,
    sources=(
        SourceRef(
            "Time series momentum (Journal of Financial Economics 104(2), 228–250) — 저자(Pedersen) "
            "페이지 게재본",
            "https://pages.stern.nyu.edu/~lpederse/papers/TimeSeriesMomentum.pdf",
            Evidence.ORIGINAL,  # R24: 저자가 올린 게재본은 원문(원문(사본)은 WP·아카이브·추출본)
        ),
    ),
    fidelity=Fidelity.F1,
    substitutions=(
        "원문은 선물 58종(주가지수 선물 9종 포함)의 일간 초과수익을 복리로 쌓은 누적 지수다. 여기서는 지역 "
        "가격지수의 월 가격수익에서 월 무위험 수익을 뺀 월 초과수익을 쌓는다",
        "미국: S&P 500 가격지수(^GSPC) − TB3MS(전월 평균 ÷ 1200)",
        "한국: KOSPI 가격지수(배당 미포함) − CD 91일(ECOS cd_91d_m, 전월 평균 ÷ 1200)",
    ),
    states=(
        StateDef(
            "up", "상승 추세", "Up trend", "bull", "판정월까지 12개월 누적 초과수익이 0보다 크다"
        ),
        StateDef(
            "down",
            "하락 추세",
            "Down trend",
            "bear",
            "판정월까지 12개월 누적 초과수익이 0 이하다(꼭 0이면 하락 — 설계 판단)",
        ),
    ),
    score=ScoreDef("과거 12개월 누적 초과수익", "%", 2, _ZERO_THRESHOLD),
    inputs=_MONTH_END_INPUTS + _RATE_INPUTS,
    rule_ko=(
        "매월 말, 그달까지 12개월(m−11 … m)의 월 초과수익(월말 종가 기준 월 가격수익 − 무위험 수익)을 복리로 "
        "쌓은 누적 초과수익 ∏(1 + 초과수익) − 1이 0보다 크면 상승 추세, 아니면 하락 추세다. 무위험 수익은 "
        "전월(m−1) 평균 금리 ÷ 1200이다. 원문 확인(저자 페이지 게재본): §4는 12개월 되돌아보기·1개월 보유"
        "(k = 12, h = 1) 전략을 TSMOM으로 정하고, 식 (5)에서 상품마다 t월 말 포지션의 방향을 과거 12개월 "
        "초과수익 r(t−12, t)의 부호 sign(r)로 정한다 — 양이면 매수, 음이면 매도다(§3.2: 과거 k개월 초과수익이 "
        "양인지 음인지). 과거 수익은 일간 초과수익을 복리로 쌓은 누적 지수에서 잰다(§2.1). 식 (5)의 40%/σ는 "
        "포지션 크기만 정하고 방향은 부호가 정하므로 여기서는 부호만 쓴다."
    ),
    limitations_ko=(
        "누적 초과수익이 꼭 0이면 하락 추세다(설계 판단): 원문 식 (5)의 sign(0) = 0은 포지션이 없다는 뜻이다. "
        "상태를 상승·하락 둘만 두므로 0은 상승이 아닌 쪽에 둔다.",
        "^GSPC·KOSPI는 배당 미포함 가격지수다. 원문 §2.1은 주가지수 선물의 수익이 현물 지수의 T-bill 초과수익과 "
        "거의 같다고 적는다 — 선물 가격에는 배당이 반영돼 배당 포함 수익에 가깝다(추론). 여기서는 초과수익이 "
        "배당수익률만큼(연 2%면 12개월 누적이 약 2%p) 낮게 잡혀 하락 추세가 원문 자료보다 잦을 수 있다.",
        _RF_LIMITATION,
        _MARKET_RATE_LIMITATION,
    ),
    fidelity_targets=(),
    revised_policy="same",
)


class Tsmom:
    spec = TSMOM_SPEC

    def inputs(self, region: str) -> tuple[str, ...]:
        return (_INPUT[region], _RATE[region])

    def compute(self, data: Mapping[str, PitSeries], ctx: ComputeContext) -> ModelOutput:
        price = data[_INPUT[ctx.region]]
        closes = _month_end(price, ctx.region)
        excess = _excess_returns(price, data[_RATE[ctx.region]], ctx.region)
        ends, windows = _trailing_windows(excess, TSMOM_MONTHS)
        cum = _compound(windows)
        score = 100.0 * cum
        return ModelOutput(
            timeline=_rule_timeline(
                closes, ends, np.where(cum > 0.0, "up", "down"), score, "market"
            ),
            indicators=_rule_indicators(
                closes, ends, {"cum_excess_12m": score, "threshold": np.zeros(len(ends))}
            ),
        )


TSMOM = registry.register(Tsmom())


# ---- ghm_cycle: Goulding, Harvey & Mazzoleni (2023) 모멘텀 4국면 -----------------------------------

GHM_MONTHS = 12
_GHM_TOLERANCE = (
    "Ken French 자료로 소수 첫째 자리 일치(자료 개정 차이는 사유 기록); P1a의 ^GSPC 기준은 정성"
)

GHM_SPEC = ModelSpec(
    id="ghm_cycle",
    version="1",
    question=Question.MARKET,
    regions=("KR", "US"),
    horizon=Horizon.MARKET,
    cadence=Cadence.MONTHLY,
    kind=Kind.RULE,
    name_ko="모멘텀 전환점 4국면 (12개월·1개월 초과수익 부호)",
    name_en="Momentum turning points (four market cycles)",
    institution="Goulding, Harvey & Mazzoleni (2023, JFE)",
    authors="Christian L. Goulding, Campbell R. Harvey, Michele G. Mazzoleni",
    year=2023,
    sources=(
        SourceRef(
            "Momentum turning points (Journal of Financial Economics 149(3), 378–406) — 저자(Harvey) "
            "페이지 게재본",
            "https://people.duke.edu/~charvey/Research/Published_Papers/"
            "P158_Momentum_turning_points.pdf",
            Evidence.ORIGINAL,
        ),
    ),
    fidelity=Fidelity.F1,
    substitutions=(
        "미국: 원문 Mkt-RF(Ken French 가치가중 시장 수익, 배당 포함 − 1개월 T-bill) 대신 S&P 500 "
        "가격지수(^GSPC) − TB3MS(전월 평균 ÷ 1200)",
        "한국: KOSPI 가격지수(배당 미포함) − CD 91일(ECOS cd_91d_m, 전월 평균 ÷ 1200) — 원문 국제 표본 "
        "20개국에 한국은 없다",
    ),
    states=(
        StateDef(
            "bull_phase", "강세", "Bull", "bull", "12개월 평균 초과수익 ≥ 0, 당월 초과수익 ≥ 0"
        ),
        StateDef(
            "correction",
            "조정",
            "Correction",
            "uncertain",
            "12개월 평균 초과수익 ≥ 0, 당월 초과수익 < 0",
        ),
        StateDef(
            "bear_phase", "약세", "Bear", "bear", "12개월 평균 초과수익 < 0, 당월 초과수익 < 0"
        ),
        StateDef(
            "rebound",
            "반등",
            "Rebound",
            "uncertain",
            "12개월 평균 초과수익 < 0, 당월 초과수익 ≥ 0",
        ),
    ),
    score=None,
    inputs=_MONTH_END_INPUTS + _RATE_INPUTS,
    rule_ko=(
        "매월 말 두 부호로 네 국면을 정한다. SLOW: 그달까지 12개월(m−11 … m) 월 초과수익의 산술 평균이 0 "
        "이상인가. FAST: 그달(m) 월 초과수익이 0 이상인가. 둘 다 0 이상이면 강세(Bull), SLOW만 0 이상이면 "
        "조정(Correction), 둘 다 음이면 약세(Bear), FAST만 0 이상이면 반등(Rebound)이다. 월 초과수익은 월말 "
        "종가 기준 월 가격수익 − 무위험 수익(전월 평균 금리 ÷ 1200)이다. 원문 §2.1 식 (1)·(2)(날짜 t의 과거 "
        "12개월 초과수익 r(t−12, t) = 산술 평균 월 초과수익, 직전 1개월 수익 r(t−1, t) — 0 이상이면 매수)와 "
        "그림 4(날짜 t에 끝나는 달을 두 부호로 Bull·Correction·Bear·Rebound로 나눈다)를 따른다."
    ),
    limitations_ko=(
        "점수 없음(설계 판단): 국면은 두 부호가 함께 정해 연속 점수 하나로 나타내지 않는다. 지표로 12개월 평균 "
        "초과수익(slow_mean_excess_12m)과 당월 초과수익(fast_excess_1m)을 % 단위로 낸다.",
        "^GSPC·KOSPI는 배당 미포함 가격지수다. 원문 Mkt-RF(배당 포함)보다 월 초과수익이 배당수익률만큼(연 2%면 "
        "월 약 0.17%p) 낮게 잡혀, 12개월 평균이나 당월 수익이 0 근처인 달은 원문 자료와 국면이 갈릴 수 있다 — "
        "강세가 줄고 약세가 느는 쪽이다.",
        _RF_LIMITATION,
        _MARKET_RATE_LIMITATION,
    ),
    fidelity_targets=(
        FidelityTarget(
            "ghm2023_shares",
            "1969-01~2018-12 Mkt-RF: Bull 48.3%, Bear 16.7%, Correction+Rebound 35.0%; 다음 달 "
            "Bull→Bull 63.0%, Bear→Bear 55.0% (원문 그림 4·표 7)",
            _GHM_TOLERANCE,
            "descriptive",
        ),
        FidelityTarget(
            "ghm2023_sharpe",
            "1969-01~2018-12 Mkt-RF: 시장 Sharpe 0.38, MED 0.51 (비용 전, 원문 표 2)",
            _GHM_TOLERANCE,
            "performance",
        ),
    ),
    revised_policy="same",
)


def _ghm_signals(excess: pd.Series) -> pd.DataFrame:
    """끝 달(12개월 창이 찬 달)마다 SLOW(12개월 평균 초과수익)·FAST(당월 초과수익)와 국면."""
    ends, windows = _trailing_windows(excess, GHM_MONTHS)
    slow, fast = _mean(windows), windows[:, -1]
    slow_long, fast_long = slow >= 0.0, fast >= 0.0  # 원문 식 (1)·(2): 0 이상이면 매수
    state = np.select(
        [slow_long & fast_long, slow_long, fast_long],
        ["bull_phase", "correction", "rebound"],
        "bear_phase",
    )
    return pd.DataFrame({"slow": slow, "fast": fast, "state": state}, index=ends)


def ghm_states(excess: pd.Series) -> pd.Series:
    """월 초과수익(월 Period index, 소수)으로 정한 GHM 국면 — 12개월 창이 찬 달만, 끝 달 index.

    둘 다 0 이상이면 bull_phase, 12개월 평균만 0 이상이면 correction, 둘 다 음이면 bear_phase, 당월만 0
    이상이면 rebound다. 창 안에 빠진 달이 있는 끝 달은 없다(_trailing_windows).
    """
    return _ghm_signals(excess)["state"]


class GhmCycle:
    spec = GHM_SPEC

    def inputs(self, region: str) -> tuple[str, ...]:
        return (_INPUT[region], _RATE[region])

    def compute(self, data: Mapping[str, PitSeries], ctx: ComputeContext) -> ModelOutput:
        price = data[_INPUT[ctx.region]]
        closes = _month_end(price, ctx.region)
        signals = _ghm_signals(_excess_returns(price, data[_RATE[ctx.region]], ctx.region))
        ends = signals.index
        no_score = np.full(len(ends), np.nan)
        return ModelOutput(
            timeline=_rule_timeline(closes, ends, signals["state"], no_score, "market"),
            indicators=_rule_indicators(
                closes,
                ends,
                {
                    "slow_mean_excess_12m": 100.0 * signals["slow"].to_numpy(),
                    "fast_excess_1m": 100.0 * signals["fast"].to_numpy(),
                },
            ),
        )


GHM_CYCLE = registry.register(GhmCycle())


# ---- cgh_state: Cooper, Gutierrez & Hameed (2004) 시장 상태 ---------------------------------------

# 변형 이름 → 창(개월). 첫 원소가 기본(원문 36개월)이고 12개월은 원문 §II.B의 다른 정의다
CGH_WINDOWS: dict[str, int] = {"36": 36, "12": 12}
_CGH_DEFAULT = next(iter(CGH_WINDOWS))
_CGH_TITLE = "Market States and Momentum"

CGH_SPEC = ModelSpec(
    id="cgh_state",
    version="1",
    question=Question.MARKET,
    regions=("KR", "US"),
    horizon=Horizon.MARKET,
    cadence=Cadence.MONTHLY,
    kind=Kind.RULE,
    name_ko="시장 상태 UP/DOWN (과거 36개월 수익)",
    name_en="Market state UP/DOWN (past 36-month return)",
    institution="Cooper, Gutierrez & Hameed (2004, JF)",
    authors="Michael J. Cooper, Roberto C. Gutierrez Jr., Allaudeen Hameed",
    year=2004,
    sources=(
        SourceRef(
            f"{_CGH_TITLE} (Journal of Finance 59(3), 1345–1365)",
            "https://doi.org/10.1111/j.1540-6261.2004.00665.x",
            Evidence.SECONDARY,
        ),
        SourceRef(
            f"{_CGH_TITLE} — 저자(Cooper) 페이지 게재본, 인터넷 아카이브 사본",
            "https://web.archive.org/web/20100108060720/"
            "http://home.business.utah.edu:80/finmc/JOFI_12.pdf",
            Evidence.ORIGINAL_COPY,
        ),
    ),
    fidelity=Fidelity.F1,
    substitutions=(
        "미국: 원문 CRSP 가치가중 지수(배당 포함) 대신 S&P 500 가격지수(^GSPC)",
        "한국: KOSPI 가격지수(배당 미포함 — 원문은 미국 자료만 쓴다)",
    ),
    states=(
        StateDef("up", "상승 시장", "UP", "bull", "판정월까지 36개월 지수 누적수익이 0 이상이다"),
        StateDef(
            "down", "하락 시장", "DOWN", "bear", "판정월까지 36개월 지수 누적수익이 0보다 작다"
        ),
    ),
    score=ScoreDef("과거 36개월 누적수익", "%", 2, _ZERO_THRESHOLD),
    inputs=_MONTH_END_INPUTS,
    rule_ko=(
        "매월 말, 그달까지 36개월(m−35 … m)의 지수 누적수익 = m월 월말 종가 ÷ m−36월 월말 종가 − 1(월 가격수익 "
        "36개를 복리로 쌓은 값과 같고 두 종가가 같으면 정확히 0이다. 무위험 수익은 빼지 않는다)이 0 이상이면 UP, "
        "음이면 DOWN이다. 원문(§I.A·표 I)은 t월 초에 t−36 … t−1월 CRSP "
        "가치가중 지수(배당 포함) 수익이 0 이상이면 UP으로 그달의 시장 상태를 정한다 — 여기의 m월 행은 원문 "
        "표기로 m+1월의 상태다. 변형 12는 원문 §II.B·표 IV의 12개월 정의(t−12 … t−1)다. 원문의 24개월 정의는 "
        "dm_bear와 같은 창이라 따로 두지 않는다."
    ),
    limitations_ko=(
        "^GSPC·KOSPI는 배당 미포함 가격지수다(원문은 CRSP 가치가중 배당 포함). 36개월 누적수익이 배당수익률 "
        "3년치만큼(연 2%면 약 6%p) 낮게 잡혀 DOWN이 원문 자료보다 잦을 수 있다.",
        "첫 판정은 첫 월말 종가의 36개월 뒤다 — ^GSPC(1927-12-30부터)는 1930-12, KOSPI(1990-01부터)는 "
        "1993-01부터다. 원문 표본은 1929-01부터(CRSP 1926년부터)라 원문 수치와는 정성 비교만 한다.",
        "창 안에 월말 종가가 빠진 달(자료 구멍)이 있으면 그 창은 판정하지 않는다(설계 판단 — 0으로 채우거나 "
        "앞의 달로 창을 늘이지 않는다).",
    ),
    fidelity_targets=(
        FidelityTarget(
            "cgh2004_down_months",
            "1929~1995 CRSP VW: 36개월 규칙 DOWN 124개월(전체 798), 12개월 규칙 DOWN 219개월(27%) "
            "(원문 §II.B·표 I·표 IV)",
            "Ken French로 ±2개월(P0b 뒤); P1a의 ^GSPC는 정성",
            "descriptive",
        ),
    ),
    variants=tuple(CGH_WINDOWS),
    revised_policy="same",
)


class CghState:
    spec = CGH_SPEC

    def inputs(self, region: str) -> tuple[str, ...]:
        return (_INPUT[region],)

    def compute(self, data: Mapping[str, PitSeries], ctx: ComputeContext) -> ModelOutput:
        closes = _month_end(data[_INPUT[ctx.region]], ctx.region)
        returns = _price_returns(closes)
        close = closes["close"].astype("float64")
        lanes: dict[str, tuple[pd.DataFrame, pd.PeriodIndex, np.ndarray]] = {}
        for name, months in CGH_WINDOWS.items():
            # 창의 월 수익이 모두 있는 끝 달만 판정한다(빠진 달이 있으면 판정 없음). 누적수익은 두 끝 월말 종가의
            # 비로 잰다 — 월 수익을 곱해 쌓으면 같은 종가로 돌아온 동률이 반올림 잔차로 음이 되어 DOWN이 된다
            ends, _ = _trailing_windows(returns, months)
            cum = close.reindex(ends).to_numpy() / close.reindex(ends - months).to_numpy() - 1.0
            states = np.where(cum >= 0.0, "up", "down")  # 원문: 0 이상이면 UP
            score = 100.0 * cum
            lanes[name] = (_rule_timeline(closes, ends, states, score, "market"), ends, score)
        timeline, ends, score = lanes[_CGH_DEFAULT]
        # 비기본 변형은 실시간 행만 variants에 담는다 — 행이 없어도 낸다. 지표는 기본 변형만이다
        return ModelOutput(
            timeline=timeline,
            indicators=_rule_indicators(
                closes, ends, {"cum_return_36m": score, "threshold": np.zeros(len(ends))}
            ),
            variants={name: lane[0] for name, lane in lanes.items() if name != _CGH_DEFAULT},
        )


CGH_STATE = registry.register(CghState())
