"""E6 재현 검증 — 명세 fidelity_targets마다 원문 수치를 같은 규칙으로 다시 계산해 원문값 옆에 둔다
(ADR-0039 E6, R43).

결과 TargetResult = {target_id, status, computed, expected, tolerance_ko, note}이고 JSON으로 바로 쓴다
(numpy 형·NaN 없음). expected는 원문 수치(설계 §10.1 그대로)이고, 그 키는 모두 computed에도 있다 — 화면이
키마다 나란히 둔다.

상태:
- pass·mismatch: 허용 오차가 있는 목표 — proietti2024_sp500(세 값 모두 ±0.5%p, compare_numeric),
  current_regime_phase(월별 국면 정확 일치), current_risk_gauge(점수 상대오차 1e-9).
- qualitative: 원문 표본·입력이 달라 계산값을 원문값 옆에 두기만 하는 목표.
- no_target: 명세에 목표가 없는 모델(reproduce_targets), 또는 목표의 원문이 다루지 않는 지역의 단위(미국 원문
  목표의 KR 단위).
- unmeasured: kind="performance" 목표의 누수 감사 전(note "leak_audit_pending" — ADR-0039 E0.6, 자료를 읽기 전에
  본다), 또는 입력이 원문 표본을 덮지 못할 때(note "표본 미보유: YYYY-MM~YYYY-MM 필요" — R43). 입력이 원문 표본을
  덮지만 모델의 첫 판정이 창 워밍업으로 늦으면 겹치는 구간으로 계산하고 그 구간을 computed에 적는다.

사후 연표 목표(lt2002_table1·ps_edwards2003·proietti2024_sp500)는 원문 표본 구간의 입력만으로 규칙을 다시 돌린다 —
전 표본 사후 이력을 자르면 표본 앞쪽 이력과 끝(마지막 구간의 소급)이 원문 표본과 달라진다. 나머지 목표는 단위
산출물(실시간 행·지표·변형)을 읽는다.

수익형 목표(jpm2017_risk·ghm2023_sharpe)는 원문의 백테스트 시점을 그대로 따른다 — 기간 말 종가의 신호로 그 종가에
들어가 다음 기간을 보유하는 원문 방식(같은 종가 진입, 실행 불가)이라 원문 수치와 같은 조건으로 견준다. 실행 가능한
시점(판정 뒤 첫 공표 종가)의 성과는 E4(P2) 몫이다(R45).
"""

from __future__ import annotations

import functools
import itertools
import math
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Literal, Mapping, Optional, Sequence, TypedDict

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view

from module import regime
from module.regimes.evaluate.gate import AuditRecord, is_measured
from module.regimes.models._monthly import month_end_closes
from module.regimes.models.chronology import DD_VARIANTS, proietti_turning_points, ps_turning_points
from module.regimes.models.market import LT_FILTERS, lt_filter_path
from module.regimes.pit.series import PitSeries, single_vintage_obs
from module.regimes.spec import FidelityTarget, ModelSpec

Status = Literal["pass", "mismatch", "qualitative", "no_target", "unmeasured"]
GATE_NOTE = "leak_audit_pending"
_ULPS = 4  # compare_numeric의 반올림 여유(가장 큰 값의 ulp 수)


class TargetResult(TypedDict):
    target_id: Optional[str]
    status: Status
    computed: Any
    expected: Any
    tolerance_ko: Optional[str]
    note: Optional[str]


@dataclass(frozen=True, eq=False)
class ReproContext:
    """한 모델 단위(모델 × 지역)의 재현 검증 입력.

    - spec: 모델 명세(id·version·fidelity_targets)
    - region: "KR" | "US"
    - timeline: 그 단위의 timeline(실시간·사후 행, store.TIMELINE_COLUMNS)
    - inputs: 모델 inputs(region) 키 → 엔진이 넘긴 것과 같은 PitSeries
    - indicators: 그 단위의 indicators(store.INDICATOR_COLUMNS) — ghm2023_sharpe가 fast_excess_1m을 읽는다
    - variants: 비기본 변형 이름 → 실시간 행 — cgh2004_down_months가 변형 "12"를 읽는다
    - chronology: 그 지역의 기준 연표(reference.load_cycles 형식) — 공식 연표와 대조하는 목표용이고 P1a 목표는
      읽지 않는다
    - audits: 누수 감사 기록(gate.load_audits) — kind="performance" 목표의 관문
    """

    spec: ModelSpec
    region: str
    timeline: pd.DataFrame
    inputs: Mapping[str, PitSeries]
    indicators: Optional[pd.DataFrame] = None
    variants: Mapping[str, pd.DataFrame] = field(default_factory=dict)
    chronology: Optional[pd.DataFrame] = None
    audits: Sequence[AuditRecord] = ()


Reproducer = Callable[[ReproContext], TargetResult]
REPRODUCERS: dict[str, Reproducer] = {}


def compare_numeric(computed: float, expected: float, tol: float) -> Literal["pass", "mismatch"]:
    """|computed − expected| ≤ tol이면 "pass", 아니면 "mismatch"다. 경계(|차| = tol)는 pass다.

    이진 부동소수점에서는 1.1 − 0.6 = 0.5000000000000001처럼 십진 표기로 꼭 tol인 차가 tol보다 크게 나오므로, 세 값
    가운데 가장 큰 크기의 4 ulp(값 30 근처면 약 3e-14)를 반올림 여유로 둔다 — tol + 1e-9 같은 실제 초과는 그대로
    mismatch다. 수가 아니면 TypeError, NaN·무한대·음의 tol은 ValueError다.
    """
    c = _finite("computed", computed)
    e = _finite("expected", expected)
    t = _finite("tol", tol)
    if t < 0:
        raise ValueError(f"compare_numeric: tol은 0 이상이어야 한다: {tol!r}")
    slack = _ULPS * math.ulp(max(abs(c), abs(e), t))
    return "pass" if abs(c - e) <= t + slack else "mismatch"


def _finite(name: str, value: Any) -> float:
    if isinstance(value, (bool, np.bool_)) or not isinstance(
        value, (int, float, np.integer, np.floating)
    ):
        raise TypeError(f"compare_numeric: {name}는 수여야 한다: {value!r}")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"compare_numeric: {name}가 유한하지 않다: {value!r}")
    return number


def reproduce_targets(ctx: ReproContext) -> list[TargetResult]:
    """명세 순서대로 목표마다 REPRODUCERS로 계산한 결과. 명세에 목표가 없으면 no_target 하나다."""
    targets = ctx.spec.fidelity_targets
    if not targets:
        return [_result(None, "no_target", note="명세에 재현 목표가 없다")]
    missing = [target.id for target in targets if target.id not in REPRODUCERS]
    if missing:
        raise KeyError(f"{ctx.spec.id}: 재현 함수가 없는 목표 {missing}")
    return [REPRODUCERS[target.id](ctx) for target in targets]


# ---- 공통 ------------------------------------------------------------------------------------------


def _result(
    target: Optional[FidelityTarget],
    status: Status,
    computed: Any = None,
    expected: Any = None,
    note: Optional[str] = None,
) -> TargetResult:
    return {
        "target_id": None if target is None else target.id,
        "status": status,
        "computed": _plain(computed),
        "expected": _plain(expected),
        "tolerance_ko": None if target is None else target.tolerance_ko,
        "note": note,
    }


def _plain(value: Any) -> Any:
    """결과를 JSON 기본형으로 — numpy 수는 파이썬 수, NaN·무한대는 None, 튜플은 리스트, 키는 문자열이다. 그 밖의
    형(Period·Timestamp 등)은 TypeError — 재현 함수가 문자열로 바꿔 넣는다."""
    if isinstance(value, Mapping):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        number = float(value)
        return number if math.isfinite(number) else None
    if value is None or isinstance(value, str):
        return value
    raise TypeError(f"재현 결과에 JSON으로 쓸 수 없는 값: {type(value).__name__}")


def _target(spec: ModelSpec, target_id: str) -> FidelityTarget:
    for target in spec.fidelity_targets:
        if target.id == target_id:
            return target
    raise ValueError(f"{spec.id}: 명세에 재현 목표 {target_id!r}가 없다")


def _reproducer(target_id: str, expected: Mapping[str, Any]):
    """target_id의 재현 함수를 REPRODUCERS에 올린다. expected는 원문이 다루는 지역 → 원문 수치다(호출 때 읽는다).

    올린 함수는 계산 전에 두 가지를 본다. ① 단위 지역이 expected에 없으면 no_target(원문이 그 지역을 다루지
    않는다). ② 명세의 목표가 kind="performance"면 누수 감사 관문 — (모델 id, 버전)의 최근 감사가 pass가 아니면
    자료를 읽지 않고 unmeasured(leak_audit_pending)다. 계산 함수는 (ctx, 목표, 그 지역 원문 수치)를 받는다.
    """

    def register(compute: Callable[[ReproContext, FidelityTarget, Any], TargetResult]):
        @functools.wraps(compute)
        def run(ctx: ReproContext) -> TargetResult:
            target = _target(ctx.spec, target_id)
            if ctx.region not in expected:
                regions = "·".join(expected)
                return _result(
                    target,
                    "no_target",
                    note=f"원문은 {regions} 자료만 다룬다 — {ctx.region} 단위에는 대조할 원문 수치가 없다",
                )
            original = expected[ctx.region]
            if target.kind == "performance" and not is_measured(
                ctx.spec.id, ctx.spec.version, ctx.audits
            ):
                return _result(target, "unmeasured", expected=original, note=GATE_NOTE)
            return compute(ctx, target, original)

        REPRODUCERS[target_id] = run
        return run

    return register


def _span_note(first: pd.Period, last: pd.Period) -> str:
    """R43 — 입력이 원문 표본을 덮지 못할 때의 문구(필요한 구간)."""
    return f"표본 미보유: {first}~{last} 필요"


def _months_missing(
    series: Optional[PitSeries], first: pd.Period, last: pd.Period
) -> Optional[str]:
    """입력이 first~last 달을 덮지 못하면(입력 없음, 첫 관측 달 > first, 마지막 관측 달 < last) R43 문구, 덮으면
    None."""
    if series is None or series.obs.empty:
        return _span_note(first, last)
    refs = series.obs["ref_period"]
    if refs.min().to_period("M") > first or refs.max().to_period("M") < last:
        return _span_note(first, last)
    return None


def _days_missing(
    series: Optional[PitSeries], first: pd.Timestamp, last: pd.Timestamp
) -> Optional[str]:
    """일 단위 — 첫 관측이 first보다 늦거나 마지막 관측이 last보다 이르면 R43 문구(달로 적는다), 덮으면 None."""
    note = _span_note(first.to_period("M"), last.to_period("M"))
    if series is None or series.obs.empty:
        return note
    refs = series.obs["ref_period"]
    return note if refs.min() > first or refs.max() < last else None


def _daily_closes(series: PitSeries, first: pd.Timestamp, last: pd.Timestamp) -> pd.Series:
    """first~last 날짜의 일간 종가(거래일 DatetimeIndex). 종가가 양수·유한이 아니면 ValueError(로그를 쓴다)."""
    obs = single_vintage_obs(series)
    obs = obs[(obs["ref_period"] >= first) & (obs["ref_period"] <= last)]
    close = pd.Series(
        obs["value"].to_numpy(dtype="float64"), index=pd.DatetimeIndex(obs["ref_period"])
    )
    if not (np.isfinite(close.to_numpy()) & (close.to_numpy() > 0)).all():
        raise ValueError(f"{series.series_id}: 종가는 양수여야 한다(0·음수·무한대 불가)")
    return close


def _realtime(frame: pd.DataFrame) -> pd.DataFrame:
    """실시간 행만, 판정 순."""
    rows = frame[frame["mode"] == "realtime"]
    return rows.sort_values("decision_date", kind="mergesort").reset_index(drop=True)


def _monthly_states(frame: pd.DataFrame) -> pd.Series:
    """월간 실시간 행의 상태 — 참조월 Period index, 달 순. 같은 달이 둘이면 ValueError."""
    rows = _realtime(frame)
    states = pd.Series(
        rows["state"].astype(str).to_numpy(dtype=object),
        index=pd.PeriodIndex(rows["ref_period"].astype(str), freq="M"),
    )
    if not states.index.is_unique:
        raise ValueError("월간 실시간 행의 ref_period가 겹친다")
    return states.sort_index()


def _mean(values: Sequence[float]) -> Optional[float]:
    return float(sum(values) / len(values)) if values else None


def _percent(mask: np.ndarray) -> Optional[float]:
    """참 비율 % — 빈 표본이면 None."""
    return float(100.0 * np.count_nonzero(mask) / mask.size) if mask.size else None


def _month(month: str) -> pd.Period:
    return pd.Period(month, freq="M")


# ---- lt2002_table1: Lunde & Timmermann (2002판) 표 1 -----------------------------------------------

LT_EXPECTED: dict[str, Any] = {
    "US": {
        "sample": "Schwert(1885~1962)·CRSP S&P 500(1962~1997) 명목 일간 지수(배당 포함), "
        "1885-02-17~1997-12-31",
        "filters": {
            "20-15": {"spells": 38, "mean_bull_weeks": 119.8, "mean_bear_weeks": 42.63},
            "20-10": {"spells": 66},
            "15-15": {"spells": 48},
            "15-10": {"spells": 86},
        },
    }
}
_LT_DAYS = (pd.Timestamp("1928-01-01"), pd.Timestamp("1997-12-31"))
_LT_NOTE = (
    "원문 표 1(명목 일간 1885-02-17~1997-12-31, 배당 포함)의 #dur.(spells)는 강세 구간 수다 — 강세·약세가 번갈아 "
    "약세 구간 수는 이와 같거나 하나 다르다. ^GSPC는 1927년 말부터·배당 제외라 1928~1997 창의 일간 종가만으로 네 "
    "필터를 다시 돌려 사후 구간(새 국면은 직전 극값 다음 날부터)을 센다. 첫 구간은 시작 규칙(설계 판단)이 처음 "
    "발동한 극값 다음 날부터, 마지막 구간은 1997-12-31에서 잘린 채로 센다 — 원문도 1990~1997 강세를 구간으로 센다. "
    "주 = 거래일 ÷ 5. 표본·입력이 달라 나란히 보이기만 한다."
)


@_reproducer("lt2002_table1", LT_EXPECTED)
def _lt2002_table1(ctx: ReproContext, target: FidelityTarget, expected: Any) -> TargetResult:
    """^GSPC 1928~1997 일간 종가로 네 필터(20-15·20-10·15-15·15-10)의 구간 수·평균 지속(주) — qualitative."""
    series = ctx.inputs.get("spx_daily")
    first, last = _LT_DAYS
    gap = _months_missing(series, first.to_period("M"), last.to_period("M"))
    if gap is not None:
        return _result(target, "unmeasured", expected=expected, note=gap)
    close = _daily_closes(series, first, last)
    computed = {
        "sample": f"^GSPC 일간 종가 {close.index[0]:%Y-%m-%d}~{close.index[-1]:%Y-%m-%d}"
        f"({len(close):,}거래일), 배당 제외",
        "filters": {
            name: _lt_spells(lt_filter_path(close, rise, fall)["revised"])
            for name, (rise, fall) in LT_FILTERS.items()
        },
    }
    return _result(target, "qualitative", computed, expected, _LT_NOTE)


def _lt_spells(states: pd.Series) -> dict:
    """사후 국면 열(None = 첫 소급일 전)의 구간 — 같은 국면이 이어진 최대 구간. spells = 강세 구간 수(원문 #dur.),
    평균 지속은 거래일 수 ÷ 5(주)."""
    runs = [
        (state, sum(1 for _ in group))
        for state, group in itertools.groupby(s for s in states if s is not None)
    ]
    bull = [length for state, length in runs if state == "bull"]
    bear = [length for state, length in runs if state == "bear"]
    weeks = lambda days: None if days is None else days / 5.0  # noqa: E731
    return {
        "spells": len(bull),
        "bear_spells": len(bear),
        "mean_bull_weeks": weeks(_mean(bull)),
        "mean_bear_weeks": weeks(_mean(bear)),
    }


# ---- ps_edwards2003: Edwards et al. (2003) 국면 지속·한국 전환점 ---------------------------------------

_PS_POINTS = (
    ("peak", "1991-07"),
    ("trough", "1992-07"),
    ("peak", "1994-10"),
    ("trough", "1998-09"),
    ("peak", "1999-12"),
)
PS_EXPECTED: dict[str, Any] = {
    "KR": {
        "sample": "USD S&P/IFC 한국 지수 월간 1975-12~2001-01",
        "mean_bull_months": 18.4,
        "mean_bear_months": 18.1,
        "turning_points": [{"kind": kind, "month": month} for kind, month in _PS_POINTS],
    },
    "US": {
        "sample": "Pagan–Sossounov(2003) 원문의 미국 전환점으로 Edwards et al.이 계산한 국면, 1975~2000",
        "mean_bull_months": 31.9,
        "mean_bear_months": 8.7,
    },
}
_EDWARDS = (_month("1975-12"), _month("2001-01"))  # 원문 표본
# 입력이 덮어야 하는 달 — 미국은 원문 표본 전체, 한국은 원문 목록이 정한 레이크 범위(KOSPI 1990-01부터)
_PS_REQUIRED = {"KR": (_month("1990-01"), _EDWARDS[1]), "US": _EDWARDS}
_PS_INPUT = {"KR": ("kospi_daily", "KOSPI(원화)"), "US": ("spx_daily", "^GSPC")}
_PS_NOTE = (
    "원문 Edwards et al.(2003)의 한국 수치는 USD S&P/IFC 한국 지수(1975-12~2001-01)에 Pagan–Sossounov 규칙을 쓴 "
    "것이고, 미국 수치(1975~2000)는 Pagan–Sossounov(2003) 원문의 미국 전환점으로 계산한 것이다. 여기서는 지역 "
    "지수 월말 종가(원화 KOSPI·^GSPC, 배당 제외)로 한국 원문 표본 끝 2001-01까지(미국도 같은 창) 규칙을 다시 "
    "돌린다 — 한국은 레이크가 1990-01부터라 겹치는 구간만이다. 평균 지속은 두 전환점 사이 완결 국면의 개월 수"
    "(저점→정점 강세, 정점→저점 약세) 평균이고 처음·끝의 미완 국면은 뺀다. 원문 전환점마다 같은 종류의 가장 가까운 "
    "계산 전환점(거리가 같으면 앞의 것)과 개월 차(계산 − 원문)를 적는다 — 평탄한 꼭대기에서 남는 달은 앞선 삭제 "
    "순서에 따라 달라지므로 같은 달을 가정하지 않는다."
)


@_reproducer("ps_edwards2003", PS_EXPECTED)
def _ps_edwards2003(ctx: ReproContext, target: FidelityTarget, expected: Any) -> TargetResult:
    """원문 표본(겹치는 구간)의 월말 로그 종가로 다시 돌린 PS 연표 — 완결 국면 평균 지속, 한국은 원문 전환점마다 가장
    가까운 계산 전환점과 개월 차. qualitative."""
    key, name = _PS_INPUT[ctx.region]
    series = ctx.inputs.get(key)
    gap = _months_missing(series, *_PS_REQUIRED[ctx.region])
    if gap is not None:
        return _result(target, "unmeasured", expected=expected, note=gap)
    closes = month_end_closes(series, ctx.region)
    months = pd.PeriodIndex(closes["ref_month"], freq="M")
    first, last = max(_EDWARDS[0], months[0]), _EDWARDS[1]
    keep = np.asarray((months >= first) & (months <= last))
    price = closes["close"].to_numpy(dtype="float64")[keep]
    if not (np.isfinite(price) & (price > 0)).all():
        raise ValueError(f"{series.series_id}: 월말 종가는 양수여야 한다(자연로그를 쓴다)")
    turns = ps_turning_points(pd.Series(np.log(price), index=months[keep]))
    bull, bear = _phase_months(turns)
    computed: dict[str, Any] = {
        "sample": f"{name} 월말 종가 {first}~{last}, 배당 제외",
        "window": f"{first}~{last}",
        "mean_bull_months": _mean(bull),
        "mean_bear_months": _mean(bear),
        "n_bull": len(bull),
        "n_bear": len(bear),
        "turns": [{"kind": kind, "month": str(month)} for kind, month in turns],
    }
    if "turning_points" in expected:
        computed["turning_points"] = [
            _nearest_turn(turns, point["kind"], _month(point["month"]))
            for point in expected["turning_points"]
        ]
    return _result(target, "qualitative", computed, expected, _PS_NOTE)


def _phase_months(turns: list[tuple[str, pd.Period]]) -> tuple[list[int], list[int]]:
    """완결 국면의 개월 수 — 저점→다음 정점은 강세, 정점→다음 저점은 약세(국면은 전환점 다음 달부터 다음 전환점
    달까지다). 처음·끝의 미완 국면은 전환점 하나뿐이라 없다. 같은 종류가 이웃하면(R17) 국면이 아니다."""
    bull: list[int] = []
    bear: list[int] = []
    for (kind, start), (following, end) in zip(turns, turns[1:]):
        if kind == "trough" and following == "peak":
            bull.append((end - start).n)
        elif kind == "peak" and following == "trough":
            bear.append((end - start).n)
    return bull, bear


def _nearest_turn(turns: list[tuple[str, pd.Period]], kind: str, month: pd.Period) -> dict:
    """같은 종류의 계산 전환점 가운데 month에 가장 가까운 것(같으면 앞의 것)과 개월 차(계산 − 원문). 없으면 None."""
    same = [found for found_kind, found in turns if found_kind == kind]
    if not same:
        return {"kind": kind, "month": str(month), "nearest": None, "diff_months": None}
    nearest = min(same, key=lambda found: (abs((found - month).n), found))
    return {
        "kind": kind,
        "month": str(month),
        "nearest": str(nearest),
        "diff_months": (nearest - month).n,
    }


# ---- proietti2024_sp500: Proietti (CEIS WP 576) S&P 500 약세 비중·조건부 확률 ----------------------------

PROIETTI_EXPECTED: dict[str, Any] = {
    "US": {
        "sample": "S&P 500 일간 종가(Yahoo Finance) 2000-01-03~2023-08-30, τ = 65·k = 22",
        "bear_share_pct": 31.66,
        "p_drawup_given_bear_pct": 90.34,
        "p_drawdown_given_bull_pct": 80.91,
    }
}
# WP 본문·표 1·표 3의 표본(그림 1만 2023-08-31) — t = τ부터 세면 31.66%가 그대로 나온다(R46)
_PROIETTI_DAYS = (pd.Timestamp("2000-01-03"), pd.Timestamp("2023-08-30"))
_PROIETTI_TAU, _PROIETTI_K = DD_VARIANTS["65-22"]  # 원문 τ = 65·k = 22(dd_proietti 기본 변형)
_PROIETTI_TOL = 0.5  # %p
_PROIETTI_KEYS = ("bear_share_pct", "p_drawup_given_bear_pct", "p_drawdown_given_bull_pct")
_PROIETTI_NOTE = (
    "WP 표본 2000-01-03~2023-08-30(WP 본문·표 1·표 3의 날짜, 그림 1만 08-31)의 ^GSPC 일간 종가만으로 τ = 65·k = 22 "
    "연표를 다시 돌린다(전 표본 사후 이력을 자르지 않는다). 국면은 모델 사후 이력과 같게 정점 다음 날부터 저점까지 약세, "
    "저점 다음 날부터 정점까지 강세이고 첫 전환점 앞은 반대 국면이다. 낙폭 D_t = max{P_t…P_{t−τ}} − P_t, 상승폭 "
    "U_t = P_t − min{P_t…P_{t−τ}}(WP 정의 1·2, P는 로그 종가)이고, 분모는 둘이 정의되는 t = τ…n의 모든 날이다 — WP는 "
    "분모를 적지 않았으나 이 표본의 NYSE 거래일 5,953 − τ = 5,888일로 약세 1,864일(WP §4 '4 cases out of 1864')을 "
    "나누면 31.66%가 그대로 나온다(설계 판단). 세 값이 모두 ±0.5%p 안이면 pass다."
)


@_reproducer("proietti2024_sp500", PROIETTI_EXPECTED)
def _proietti2024_sp500(ctx: ReproContext, target: FidelityTarget, expected: Any) -> TargetResult:
    """WP 표본만의 τ65·k22 연표 — 약세 비중, P(U_t > 0 | 약세), P(D_t > 0 | 강세). 셋 다 ±0.5%p면 pass."""
    series = ctx.inputs.get("spx_daily")
    first, last = _PROIETTI_DAYS
    gap = _days_missing(series, first, last)
    if gap is not None:
        return _result(target, "unmeasured", expected=expected, note=gap)
    close = _daily_closes(series, first, last)
    x = np.log(close.to_numpy())
    tau, k = _PROIETTI_TAU, _PROIETTI_K
    turns = proietti_turning_points(pd.Series(x, index=close.index), tau, k)
    days = max(len(x) - tau, 0)  # D_t·U_t가 정의되는 t = τ…n
    computed: dict[str, Any] = {
        "sample": f"^GSPC 일간 종가 {close.index[0]:%Y-%m-%d}~{close.index[-1]:%Y-%m-%d}, "
        f"τ = {tau}·k = {k}",
        "days": days,
        "turning_points": len(turns),
        "bear_days": None,
        **{key: None for key in _PROIETTI_KEYS},
    }
    if turns and days:
        where = close.index.get_indexer([day for _, day, _ in turns])
        bear = _bear_after_turns(len(x), where, [kind for kind, _, _ in turns])[tau:]
        window = sliding_window_view(x, tau + 1)  # 행 i = x[i … i + τ] = t = i + τ의 창
        drawdown = x[tau:] < window.max(axis=1)  # D_t > 0
        drawup = x[tau:] > window.min(axis=1)  # U_t > 0
        computed.update(
            bear_days=int(bear.sum()),
            bear_share_pct=_percent(bear),
            p_drawup_given_bear_pct=_percent(drawup[bear]),
            p_drawdown_given_bull_pct=_percent(drawdown[~bear]),
        )
    passed = all(
        computed[key] is not None
        and compare_numeric(computed[key], expected[key], _PROIETTI_TOL) == "pass"
        for key in _PROIETTI_KEYS
    )
    return _result(target, "pass" if passed else "mismatch", computed, expected, _PROIETTI_NOTE)


def _bear_after_turns(n: int, positions: np.ndarray, kinds: list[str]) -> np.ndarray:
    """위치마다 약세인가 — 그 위치 앞(그 위치 제외)의 마지막 전환점이 정점이면 약세, 저점이면 강세다. 첫 전환점까지는
    반대 국면이다(첫 전환점이 저점이면 그 전은 약세). 모델 사후 이력(chronology._revised_states)과 같은 규칙이다."""
    peak = np.array([kind == "peak" for kind in kinds])
    previous = np.searchsorted(np.asarray(positions), np.arange(n), side="left") - 1
    return np.where(previous >= 0, peak[np.maximum(previous, 0)], not peak[0])


# ---- jpm2017_risk: J.P. Morgan (2017) HMM 월간 시점 전략 ---------------------------------------------

JPM_EXPECTED: dict[str, Any] = {
    "US": {
        "sample": "S&P 500 일간, 1975-01 추정부터(표본 끝 미기재)",
        "long_only": {"volatility_pct": 16.8, "max_drawdown_pct": 56.8},
        "timing": {"volatility_pct": 11, "max_drawdown_pct": 38.4},
    }
}
# 판정월(재추정일의 달) — 원문 첫 추정 1975-01, 끝은 보고서 발간(2017-05-18) 전 마지막 완결 월(설계 판단)
_JPM_MONTHS = (_month("1975-01"), _month("2017-04"))
_REFIT = re.compile(r"(?:^|,)refit=(\d{4}-\d{2}-\d{2})(?:,|$)")
_TRADING_DAYS = 252
_JPM_NOTE = (
    "원문 그림 74(pp.91–92): 매달 마지막 거래일에 다시 추정한 HMM으로 시장 상태를 정해 Up이면 S&P 500을 사고 Down이면 "
    "투자하지 않는다(수익 0). 여기서는 재추정이 처음 쓰인 실시간 행(flags refit=, 그달 마지막 거래일)의 상태로 그날 "
    "종가에 들어가 다음 판정일 종가까지 한 달 보유한다 — 원문 방식(같은 종가 진입, 실행 불가)이고, 실행 가능한 시점의 "
    "성과는 E4 몫이다. 판정은 1975-01~2017-04 월말이고 마지막 판정은 앞 보유를 끝내는 데만 쓴다 — 원문 표본 끝은 "
    "미기재라 보고서 발간(2017-05-18) 전 마지막 완결 월까지 둔다(설계 판단). 매수 보유는 같은 날들의 지수 수익이다. "
    "변동성·최대낙폭은 일간 단순 수익률로 잰다 — 원문 매수 보유 최대낙폭 56.8%가 S&P 500의 2007-10-09~2009-03-09 "
    "일간 종가 낙폭과 같다(추론). 배당 제외 가격지수, 비용·현금 수익 없음."
)


@_reproducer("jpm2017_risk", JPM_EXPECTED)
def _jpm2017_risk(ctx: ReproContext, target: FidelityTarget, expected: Any) -> TargetResult:
    """월말 판정일(refit 행) 종가부터 다음 판정일 종가까지 한 달 보유한 시점 전략과 매수 보유의 일간 변동성·최대낙폭
    — 원문 방식(같은 종가 진입, 실행 불가, R45), 관문 뒤 qualitative."""
    gap = _span_note(*_JPM_MONTHS)
    series = ctx.inputs.get("spx_daily")
    decisions = _refit_decisions(ctx.timeline)
    first, last = _JPM_MONTHS
    decisions = decisions[(decisions["month"] >= first) & (decisions["month"] <= last)]
    if (
        series is None
        or series.obs.empty
        or decisions.empty
        or decisions["month"].iloc[0] != first
        or decisions["month"].iloc[-1] != last
    ):
        return _result(target, "unmeasured", expected=expected, note=gap)
    obs = single_vintage_obs(series)
    close = obs["value"].to_numpy(dtype="float64")
    if not (np.isfinite(close) & (close > 0)).all():
        raise ValueError(f"{series.series_id}: 종가는 양수여야 한다")
    days = pd.DatetimeIndex(obs["ref_period"])
    # 원문 방식(R45): 판정일(그달 마지막 거래일) 종가에 들어가 다음 판정일 종가까지 보유한다
    entries = days.get_indexer(decisions["day"])
    if (entries < 0).any():
        missing = [f"{day:%Y-%m-%d}" for day in decisions["day"][entries < 0]]
        raise ValueError(
            f"jpm2017_risk: 판정일 {missing}의 종가가 입력에 없다 — 입력과 timeline이 다르다"
        )
    returns = close[1:] / close[:-1] - 1.0  # returns[j] = 종가 j → j + 1
    up = (decisions["state"] == "up").to_numpy()
    held = [returns[lo:hi] for lo, hi in zip(entries[:-1], entries[1:])]
    long_only = np.concatenate(held)
    timing = np.concatenate(
        [part if is_up else np.zeros_like(part) for part, is_up in zip(held, up)]
    )
    window = f"{days[entries[0]]:%Y-%m-%d}~{days[entries[-1]]:%Y-%m-%d}"
    computed = {
        "sample": f"^GSPC 일간 종가 {window}, 월말 판정 {first}~{last}, 배당 제외",
        "window": window,
        "months": len(held),
        "up_months": int(up[:-1].sum()),
        "long_only": _risk(long_only),
        "timing": _risk(timing),
    }
    return _result(target, "qualitative", computed, expected, _JPM_NOTE)


def _refit_decisions(timeline: pd.DataFrame) -> pd.DataFrame:
    """재추정마다 그 모수가 처음 쓰인 실시간 행(원문의 월말 판정) — 열 month(재추정일의 달)·day(그 행의 거래일 =
    ref_period, 보통 재추정일 자체)·state. refit= 표시가 없는 실시간 행이 있으면 ValueError."""
    rows = _realtime(timeline)
    labels = rows["flags"].astype(str).str.extract(_REFIT, expand=False)
    if labels.isna().any():
        raise ValueError("jpm2017_risk: 실시간 행에 refit=YYYY-MM-DD 표시가 없다")
    first = ~labels.duplicated()
    return pd.DataFrame(
        {
            "month": pd.PeriodIndex(labels[first].str[:7].tolist(), freq="M"),
            "day": pd.to_datetime(rows.loc[first, "ref_period"].astype(str).tolist()),
            "state": rows.loc[first, "state"].astype(str).to_numpy(dtype=object),
        }
    )


def _risk(returns: np.ndarray) -> dict:
    """일간 단순 수익률의 연율 변동성(표본 표준편차 × √252, %)과 최대낙폭(누적 자산의 이전 고점 대비 최대 하락, %)."""
    if len(returns) < 2:
        return {"volatility_pct": None, "max_drawdown_pct": None}
    wealth = np.concatenate(([1.0], np.cumprod(1.0 + returns)))
    drawdown = 1.0 - wealth / np.maximum.accumulate(wealth)
    return {
        "volatility_pct": float(np.std(returns, ddof=1) * math.sqrt(_TRADING_DAYS) * 100.0),
        "max_drawdown_pct": float(drawdown.max() * 100.0),
    }


# ---- cooper2004_down_months·cgh2004_down_months: Cooper, Gutierrez & Hameed (2004) DOWN 개월 -------

# 원문 표본 798개월 = 1929-01~1995-06(표 I N 674 + 124, 표 IV 667 + 131 — 6개월 보유가 1995-12에 끝난다)
_CRSP_MONTHS = (_month("1929-01"), _month("1995-06"))
_CRSP_WINDOW = f"{_CRSP_MONTHS[0]}~{_CRSP_MONTHS[1]}"
COOPER_EXPECTED: dict[str, Any] = {
    "US": {
        "sample": "CRSP VW 지수(배당 포함) 24개월 규칙, 원문 표 IV",
        "window": _CRSP_WINDOW,
        "months": 798,
        "down": 131,
        "up": 667,
    }
}
CGH_EXPECTED: dict[str, Any] = {
    "US": {
        "sample": "CRSP VW 지수(배당 포함), 원문 §II.B·표 I·표 IV",
        "36": {"window": _CRSP_WINDOW, "months": 798, "down": 124},
        "12": {"window": _CRSP_WINDOW, "months": 798, "down": 219, "down_pct": 27},
    }
}
_SHIFT_NOTE = (
    "원문은 t월 초에 직전 k개월(t−k … t−1월) 시장 수익으로 그달 상태를 정한다 — 여기의 m월 행(m월 말까지 k개월)은 "
    "원문 m+1월 상태라 한 달 밀어 센다. 원문 798개월은 1929-01~1995-06이다(표 I N 674 + 124, 표 IV 667 + 131). "
    "^GSPC 첫 월말이 1927-12라 첫 행이 늦으면 겹치는 구간만 센다. 배당 제외 가격지수라 DOWN이 원문보다 잦을 수 있다."
)


@_reproducer("cooper2004_down_months", COOPER_EXPECTED)
def _cooper2004_down_months(
    ctx: ReproContext, target: FidelityTarget, expected: Any
) -> TargetResult:
    """dm_bear 24개월 규칙의 원문 DOWN·UP 개월(한 달 밀어 원문 창에서) — qualitative."""
    gap = _months_missing(ctx.inputs.get("spx_daily"), *_CRSP_MONTHS)
    if gap is not None:
        return _result(target, "unmeasured", expected=expected, note=gap)
    counts = _paper_month_counts(ctx.timeline, "bear")
    if counts is None:  # 입력은 덮지만 창 안에 판정 행이 없다
        return _result(target, "unmeasured", expected=expected, note=_span_note(*_CRSP_MONTHS))
    computed = {
        "sample": "^GSPC 월말 종가(배당 제외) 24개월 누적수익, 모델 m월 행 = 원문 m+1월",
        **counts,
    }
    return _result(target, "qualitative", computed, expected, _SHIFT_NOTE)


@_reproducer("cgh2004_down_months", CGH_EXPECTED)
def _cgh2004_down_months(ctx: ReproContext, target: FidelityTarget, expected: Any) -> TargetResult:
    """cgh_state 36개월(timeline)·12개월(변형 "12") 규칙의 원문 DOWN 개월 — qualitative."""
    gap = _months_missing(ctx.inputs.get("spx_daily"), *_CRSP_MONTHS)
    if gap is not None:
        return _result(target, "unmeasured", expected=expected, note=gap)
    if "12" not in ctx.variants:
        raise ValueError(
            "cgh2004_down_months: 변형 '12'의 실시간 행(ctx.variants['12'])이 필요하다"
        )
    lanes = {
        "36": _paper_month_counts(ctx.timeline, "down"),
        "12": _paper_month_counts(ctx.variants["12"], "down"),
    }
    if any(counts is None for counts in lanes.values()):
        return _result(target, "unmeasured", expected=expected, note=_span_note(*_CRSP_MONTHS))
    computed = {"sample": "^GSPC 월말 종가(배당 제외) 누적수익, 모델 m월 행 = 원문 m+1월", **lanes}
    return _result(target, "qualitative", computed, expected, _SHIFT_NOTE)


def _paper_month_counts(lane: pd.DataFrame, down: str) -> Optional[dict]:
    """모델 m월 실시간 행을 원문 m+1월 상태로 밀어 원문 창(1929-01~1995-06)의 DOWN·UP 개월을 센다. 행이 없는 달은
    세지 않는다(R19). 창 안에 행이 없으면 None."""
    states = _monthly_states(lane)
    paper = states.index + 1
    first, last = _CRSP_MONTHS
    keep = np.asarray((paper >= first) & (paper <= last))
    months = paper[keep]
    if len(months) == 0:
        return None
    down_months = int(np.count_nonzero(states.to_numpy()[keep] == down))
    return {
        "window": f"{months[0]}~{months[-1]}",
        "months": len(months),
        "down": down_months,
        "up": len(months) - down_months,
        "down_pct": 100.0 * down_months / len(months),
    }


# ---- ghm2023_shares·ghm2023_sharpe: Goulding, Harvey & Mazzoleni (2023) --------------------------

_GHM_MONTHS = (_month("1969-01"), _month("2018-12"))
_GHM_WINDOW = f"{_GHM_MONTHS[0]}~{_GHM_MONTHS[1]}"
GHM_SHARES_EXPECTED: dict[str, Any] = {
    "US": {
        "sample": "Ken French Mkt-RF(가치가중, 배당 포함 − 1개월 T-bill) 월간, 원문 그림 4·표 7",
        "window": _GHM_WINDOW,
        "months": 600,
        "bull_pct": 48.3,
        "bear_pct": 16.7,
        "correction_rebound_pct": 35.0,
        "bull_to_bull_pct": 63.0,
        "bear_to_bear_pct": 55.0,
    }
}
GHM_SHARPE_EXPECTED: dict[str, Any] = {
    "US": {
        "sample": "Ken French Mkt-RF 월간, 비용 전, 원문 표 2",
        "window": _GHM_WINDOW,
        "months": 600,
        "market_sharpe": 0.38,
        "med_sharpe": 0.51,
    }
}
# MED = ½·SLOW + ½·FAST(원문 §2.3 식 (13)) — 두 부호가 같으면 ±1, 다르면 0
_MED_WEIGHT = {"bull_phase": 1.0, "correction": 0.0, "rebound": 0.0, "bear_phase": -1.0}
_GHM_SAMPLE = "^GSPC − TB3MS(전월 평균 ÷ 1200) 월 초과수익, 배당 제외"
_GHM_SHARES_NOTE = (
    "원문 그림 4·표 7(1969-01~2018-12, Ken French Mkt-RF): t월을 12개월 평균·당월 초과수익의 부호로 나눈 국면의 "
    "달 비중과, t월 국면이 t+1월에도 같은 비율이다. 여기서는 실시간 행(^GSPC − TB3MS, 배당 제외)으로 같은 창의 달을 "
    "센다. 다음 달 비율은 이웃한 두 달이 모두 창 안에 있는 쌍만 센다(빠진 달은 쌍을 끊는다). 배당 제외라 강세가 줄고 "
    "약세가 늘 수 있다."
)
_GHM_SHARPE_NOTE = (
    "원문 §2.3 식 (13)·표 2: MED = ½·SLOW + ½·FAST — t월 국면이 강세면 +1, 약세면 −1, 조정·반등이면 0을 t+1월 초과"
    "수익에 곱한다(r_{t+1} = w_t·r_{t+1}, 비용 전). 여기서는 실시간 국면과 지표 fast_excess_1m(^GSPC − TB3MS 월 "
    "초과수익)으로 같은 식을 쓴다 — t월 말 종가에 들어가 t+1월 말 종가까지 보유하는 원문 방식(같은 종가 진입, 실행 "
    "불가)이고, 실행 가능한 시점의 성과는 E4 몫이다. 창은 수익 달 기준 1969-01~2018-12이고 시장 Sharpe는 같은 달들의 "
    "초과수익이다. Sharpe = 월 평균 ÷ 월 표준편차(ddof = 1) × √12."
)


@_reproducer("ghm2023_shares", GHM_SHARES_EXPECTED)
def _ghm2023_shares(ctx: ReproContext, target: FidelityTarget, expected: Any) -> TargetResult:
    """실시간 국면의 달 비중(강세·약세·조정+반등)과 다음 달 강세→강세·약세→약세 비율 — qualitative."""
    gap = _months_missing(ctx.inputs.get("spx_daily"), *_GHM_MONTHS)
    if gap is not None:
        return _result(target, "unmeasured", expected=expected, note=gap)
    states = _monthly_states(ctx.timeline)
    first, last = _GHM_MONTHS
    inside = states[(states.index >= first) & (states.index <= last)]
    if inside.empty:  # 입력은 덮지만 창 안에 판정 행이 없다
        return _result(target, "unmeasured", expected=expected, note=_span_note(*_GHM_MONTHS))
    values = inside.to_numpy()
    following = inside.reindex(inside.index + 1).to_numpy()  # 다음 달 국면(창 밖·빠진 달은 NaN)
    paired = pd.notna(following)
    now, then = values[paired], following[paired]
    computed = {
        "sample": f"{_GHM_SAMPLE} — 실시간 행",
        "window": f"{inside.index[0]}~{inside.index[-1]}",
        "months": len(inside),
        "bull_pct": _percent(values == "bull_phase"),
        "bear_pct": _percent(values == "bear_phase"),
        "correction_rebound_pct": _percent(np.isin(values, ["correction", "rebound"])),
        "bull_to_bull_pct": _percent(then[now == "bull_phase"] == "bull_phase"),
        "bear_to_bear_pct": _percent(then[now == "bear_phase"] == "bear_phase"),
    }
    return _result(target, "qualitative", computed, expected, _GHM_SHARES_NOTE)


@_reproducer("ghm2023_sharpe", GHM_SHARPE_EXPECTED)
def _ghm2023_sharpe(ctx: ReproContext, target: FidelityTarget, expected: Any) -> TargetResult:
    """MED 전략(t월 국면 → t+1월 초과수익)과 시장의 연율 Sharpe — 관문 뒤 qualitative. 입력이 원문 표본을 덮는데
    지표 fast_excess_1m의 실시간 행이 없으면 배선 결함이라 ValueError다(cgh2004_down_months의 변형처럼 — 표본
    미보유로 읽히지 않게, R59)."""
    gap = _months_missing(ctx.inputs.get("spx_daily"), *_GHM_MONTHS)
    if gap is not None:
        return _result(target, "unmeasured", expected=expected, note=gap)
    if ctx.indicators is None:
        raise ValueError("ghm2023_sharpe: 지표 fast_excess_1m(ctx.indicators)이 필요하다")
    states = _monthly_states(ctx.timeline)
    unknown = sorted(set(states) - set(_MED_WEIGHT))
    if unknown:
        raise ValueError(f"ghm2023_sharpe: MED 비중이 없는 국면 {unknown}")
    fast = _monthly_indicator(ctx.indicators, "fast_excess_1m")
    if fast.empty:
        raise ValueError("ghm2023_sharpe: 지표 fast_excess_1m의 실시간 행(ctx.indicators)이 없다")
    first, last = _GHM_MONTHS
    returns = fast[(fast.index >= first) & (fast.index <= last)]
    weights = states.reindex(returns.index - 1).map(_MED_WEIGHT)  # t월 국면 → t+1월 수익
    held = weights.notna().to_numpy()
    market = returns.to_numpy()[held]
    if len(market) < 2:
        return _result(target, "unmeasured", expected=expected, note=_span_note(*_GHM_MONTHS))
    med = weights.to_numpy(dtype="float64")[held] * market
    months = returns.index[held]
    computed = {
        "sample": f"{_GHM_SAMPLE} — 실시간 국면 × 지표 fast_excess_1m",
        "window": f"{months[0]}~{months[-1]}",
        "months": len(market),
        "market_sharpe": _sharpe(market),
        "med_sharpe": _sharpe(med),
    }
    return _result(target, "qualitative", computed, expected, _GHM_SHARPE_NOTE)


def _monthly_indicator(indicators: pd.DataFrame, name: str) -> pd.Series:
    """실시간 지표 name의 월 값(date의 달 Period index, 달 순). 같은 달이 둘이면 ValueError."""
    rows = indicators[(indicators["indicator"] == name) & (indicators["mode"] == "realtime")]
    series = pd.Series(
        rows["value"].to_numpy(dtype="float64"),
        index=pd.DatetimeIndex(rows["date"]).to_period("M"),
    )
    if not series.index.is_unique:
        raise ValueError(f"지표 {name}의 달이 겹친다")
    return series.sort_index()


def _sharpe(monthly: np.ndarray) -> Optional[float]:
    """연율 Sharpe = 월 평균 ÷ 월 표준편차(ddof = 1) × √12. 표준편차가 0이면 None."""
    std = float(np.std(monthly, ddof=1))
    return float(np.mean(monthly)) / std * math.sqrt(12.0) if std > 0 else None


# ---- current_regime_phase: 현행 화면 phase_frame과 월별 국면 일치 --------------------------------------

_PHASE_INPUTS = ("cli_usa_monthly", "cpi_us_monthly")
_PHASE_NOTE = (
    "같은 입력(cli_usa_monthly·cpi_us_monthly의 최신값)으로 현행 화면의 phase_frame(참조월 기준 — phase_history는 "
    "여기에 +1개월 시프트를 더한다)을 돌려 달마다 실시간 국면과 견준다. 한쪽에만 있는 달도 불일치다."
)


@_reproducer("current_regime_phase", {"US": None})
def _current_regime_phase(ctx: ReproContext, target: FidelityTarget, _: Any) -> TargetResult:
    """같은 입력의 regime.phase_frame 국면(소문자)과 실시간 행의 국면이 모든 달에서 같으면 pass."""
    missing = [key for key in _PHASE_INPUTS if key not in ctx.inputs]
    if missing:
        raise ValueError(f"current_regime_phase: 입력 {missing}이 필요하다")
    frame = regime.phase_frame(*(ctx.inputs[key].latest() for key in _PHASE_INPUTS))
    screen = {str(month): str(phase).lower() for month, phase in zip(frame.index, frame["phase"])}
    lane = _realtime(ctx.timeline)
    model = dict(zip(lane["ref_period"].astype(str), lane["state"].astype(str)))
    if not screen and not model:
        return _result(target, "unmeasured", note="비교할 달이 없다(입력 부족)")
    differ = [
        month for month in sorted(set(screen) | set(model)) if model.get(month) != screen.get(month)
    ]
    first = (
        {"month": differ[0], "model": model.get(differ[0]), "screen": screen.get(differ[0])}
        if differ
        else None
    )
    computed = {"months": len(model), "mismatches": len(differ), "first_mismatch": first}
    expected = {"months": len(screen), "mismatches": 0}
    return _result(target, "mismatch" if differ else "pass", computed, expected, _PHASE_NOTE)


# ---- current_risk_gauge: 현행 화면 risk_gauge와 점수 일치 ---------------------------------------------

_GAUGE_INPUTS = ("t10y2y_daily", "hyg_daily", "ief_daily", "vix_daily", "unrate_monthly")
_GAUGE_CHECKPOINTS = 12  # 실시간 행 가운데 현행 화면과 견주는 판정 시각 수(처음·끝 포함, 고르게)
_GAUGE_REL_TOL = 1e-9
_GAUGE_NOTE = (
    "같은 입력으로 현행 화면 게이지(regime.risk_gauge()의 순수 계산 risk_gauge_from)를 돌린 점수와 견준다. 마지막 "
    "사후 점수는 전체 입력으로, 실시간 행은 처음·끝을 포함해 고르게 떨어진 최대 12개 판정 시각에서 그 시각까지 공표된 "
    "입력으로 돌린 화면 점수와 견준다(행마다 화면을 다시 돌리면 O(n²)이라 표본으로 본다 — 설계 판단). 상대오차 1e-9 "
    "안이면 같다."
)


@_reproducer("current_risk_gauge", {"US": None})
def _current_risk_gauge(ctx: ReproContext, target: FidelityTarget, _: Any) -> TargetResult:
    """마지막 사후 점수와 표본 실시간 행의 점수가 같은 입력의 현행 risk_gauge 점수와 상대오차 1e-9 안이면 pass."""
    missing = [key for key in _GAUGE_INPUTS if key not in ctx.inputs]
    if missing:
        raise ValueError(f"current_risk_gauge: 입력 {missing}이 필요하다")
    revised = ctx.timeline[ctx.timeline["mode"] == "revised"].sort_values(
        "decision_date", kind="mergesort"
    )
    realtime = _realtime(ctx.timeline)
    if revised.empty or realtime.empty:
        return _result(target, "unmeasured", note="판정 행이 없다")
    last = float(revised["score"].iloc[-1])
    screen = _screen_score({key: ctx.inputs[key].latest() for key in _GAUGE_INPUTS})
    count = min(_GAUGE_CHECKPOINTS, len(realtime))
    checked = np.unique(np.linspace(0, len(realtime) - 1, count).round().astype(int))
    mismatches = 0
    for position in checked:
        when = pd.Timestamp(realtime["decision_date"].iloc[position])
        value = _screen_score({key: ctx.inputs[key].asof(when) for key in _GAUGE_INPUTS})
        score = float(realtime["score"].iloc[position])
        if not math.isclose(score, value, rel_tol=_GAUGE_REL_TOL, abs_tol=0.0):
            mismatches += 1
    same = math.isclose(last, screen, rel_tol=_GAUGE_REL_TOL, abs_tol=0.0)
    computed = {
        "last_score": last,
        "realtime_checked": len(checked),
        "realtime_mismatches": mismatches,
    }
    expected = {"last_score": screen, "realtime_mismatches": 0}
    status: Status = "pass" if same and mismatches == 0 else "mismatch"
    return _result(target, status, computed, expected, _GAUGE_NOTE)


def _screen_score(values: Mapping[str, pd.Series]) -> float:
    """현행 화면 게이지를 이 값들로 계산한 점수 — 화면의 순수 계산 regime.risk_gauge_from을 부른다(원천을 읽지
    않는다, R44). HYG·IEF는 화면 원천처럼 날짜로 맞춘 두 열이다. HY OAS(BAMLH0A0HYM2)는 표시용이라 넘기지 않는다 —
    점수와 무관하다."""
    wide = pd.DataFrame({"HYG": values["hyg_daily"], "IEF": values["ief_daily"]})
    gauge = regime.risk_gauge_from(
        values["t10y2y_daily"], wide, values["vix_daily"], values["unrate_monthly"]
    )
    return float(gauge["score"])
