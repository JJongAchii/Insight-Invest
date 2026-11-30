"""시장 상태 모델 — Daniel & Moskowitz (2016) 약세 상태, Lunde & Timmermann (2004) 강세·약세 필터."""

from __future__ import annotations

from typing import Mapping

import numpy as np
import pandas as pd

from module.regimes import registry
from module.regimes.engine import ComputeContext, ModelOutput
from module.regimes.models._monthly import month_end_closes
from module.regimes.pit.series import PitSeries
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
            Evidence.ORIGINAL,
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
            "약세 구간 최저가 대비 λ₁(기본 20%) 이상 오른 날부터, 강세 구간 최고가 대비 "
            "λ₂(기본 15%) 이상 떨어지기 전까지",
        ),
        StateDef(
            "bear",
            "약세",
            "Bear",
            "bear",
            "강세 구간 최고가 대비 λ₂(기본 15%) 이상 떨어진 날부터, 약세 구간 최저가 대비 "
            "λ₁(기본 20%) 이상 오르기 전까지",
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
        "강세 중에는 그 강세 구간의 최고가를 따라가다가 종가가 최고가보다 λ₂ 이상 떨어지면"
        "(종가 ≤ 최고가 × (1 − λ₂)) 그날 약세로 바꾼다. 약세 중에는 그 약세 구간의 최저가를 따라가다가 "
        "종가가 최저가보다 λ₁ 이상 오르면(종가 ≥ 최저가 × (1 + λ₁)) 그날 강세로 바꾼다. 기본 (λ₁, λ₂)는 "
        "(20%, 15%)이고 원문 변형 (20, 10)·(15, 15)·(15, 10)도 함께 계산한다. 최소 지속기간은 없다. "
        "실시간 이력은 발동일에 바뀌고, 사후 이력은 새 국면을 직전 최고가(약세로 바뀔 때) 또는 "
        "최저가(강세로 바뀔 때) 다음 거래일부터로 소급한다."
    ),
    limitations_ko=(
        "시작 상태(설계 판단): 원문은 시작 상태를 정해 두고 출발한다. 여기서는 첫 관측 뒤 처음으로 종가가 "
        "첫 관측 이후 최저가 × (1 + λ₁) 이상이 되면 강세, 첫 관측 이후 최고가 × (1 − λ₂) 이하가 되면 "
        "약세로 시작하고 그 전에는 판정하지 않는다. 사후 이력은 그 최저가(최고가) 다음 거래일부터다.",
        "경계값: 원문 식은 등호 없는 부등식(최고가 × (1 − λ₂)보다 낮을 때·최저가 × (1 + λ₁)보다 높을 때)"
        "이다. 이 구현은 계획대로 임계와 같은 종가도 전환으로 본다(≤·≥) — 종가가 임계와 정확히 같은 날만 "
        "다르다.",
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
    - 강세 중 drawdown_pct ≤ −λ₂(= 종가 ≤ 최고가 × (1 − λ₂))면 그날 약세, 약세 중 rise_pct ≥ λ₁이면 그날
      강세다(계획의 경계값 포함 비교). 지표와 같은 % 단위로 비교해 지표가 임계를 넘는 날과 상태가 바뀌는
      날이 늘 같다. 발동일의 반대쪽 지표는 직전 구간 극값 기준이라 임계를 넘은 값이 그대로 보인다.
    - 새 구간의 극값은 발동일 종가에서 시작한다 — 강세 구간의 최고가는 그 강세 구간 안에서만 잰다.
    - 극값은 같은 값도 갱신한다(원문 식 (1)·(4)의 ≥·≤). 같은 극값이 여러 날이면 마지막 날이 극값일이다.
    - 시작(설계 판단): 첫 관측 뒤 처음으로 첫 관측 이후 최저가 대비 상승폭 ≥ λ₁이면 강세, 최고가 대비
      낙폭 ≤ −λ₂이면 약세로 시작한다. 둘은 같은 날 함께 일어날 수 없다(먼저 일어난 쪽이 이미 시작한다).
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
            if _pct(price, trough) >= rise_pct:
                switched = "bull"
            elif _pct(price, peak) <= -fall_pct:
                switched = "bear"
            else:
                if price >= peak:
                    peak, peak_at = price, t
                if price <= trough:
                    trough, trough_at = price, t
        elif state == "bull":
            if price >= peak:
                peak, peak_at = price, t
            elif _pct(price, peak) <= -fall_pct:
                switched = "bear"
        elif price <= trough:
            trough, trough_at = price, t
        elif _pct(price, trough) >= rise_pct:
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


def _single_vintage_closes(series: PitSeries) -> pd.DataFrame:
    """일간 종가 관측(ref_period 순). 같은 종가일에 빈티지가 둘 이상이면 ValueError — 늦은 빈티지를 쓰면
    판정 시각 뒤에 나온 값을 그 판정에 쓰게 된다."""
    obs = series.obs  # PitSeries가 (ref_period, available_at) 순으로 정렬해 둔다
    repeated = obs["ref_period"].duplicated()
    if repeated.any():
        first = pd.Timestamp(obs.loc[repeated, "ref_period"].iloc[0]).date()
        raise ValueError(
            f"{series.series_id}: 시장 종가는 ref_period마다 빈티지 하나여야 한다 — "
            f"빈티지가 둘 이상인 ref_period {int(repeated.sum())}개(첫 {first})"
        )
    return obs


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
        obs = _single_vintage_closes(data[_INPUT[ctx.region]])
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
