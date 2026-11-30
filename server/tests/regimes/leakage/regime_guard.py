"""국면 모델 누수 가드 — 절단·교란 불변식(설계 §10.2의 1·2번).

두 가드는 같은 절단점들에서 같은 비교를 한다. 절단점 c는 전체 실행의 실시간 판정 시각이다
(`decision_cuts`). warmup_rows는 입력 관측 수가 아니라 실시간 판정 행 수를 센다.
- 중간 절단: 각 절단점 c 뒤에 전체 실행의 실시간 판정이 있으면 c와 그 다음 판정의 가운데 m(`mid_cut`)에서도
  같은 비교를 한다. 판정 시각에서만 자르면 자료가 늘 한 판정이 끝난 자리에서 끝나, 진행 중인 기간(끝나지 않은
  달 등)을 끝난 것으로 보고 판정하는 누수가 보이지 않는다. m의 비교 범위도 decision_date ≤ m인 행이다.
  다음 판정이 없거나 m 뒤에 입력 관측이 없으면(그때 m의 비교는 전체 실행과 같다) m을 건너뛴다.
- 절단: 모든 입력을 `truncate(c)`(available_at ≤ c만 남김)해 다시 계산한다.
- 교란: c 이하 관측은 그대로 두고 c 뒤 꼬리를 `perturb_after`로 바꿔 다시 계산한다. 꼬리는 뒤집고 부호를
  바꾸고 배율을 곱한다.
  - 가격 입력(명세 InputSpec.availability가 거래소 종가 `kr_close`·`us_close`)은 한 가지로 바꾼다.
    로그 수익률을 뒤집고 부호를 바꾸고 배율을 곱한다(log=True).
  - 그 밖의 금리·지수 수준 입력은 두 가지로 바꾼다. 수준 입력이 있으면 교란 실행을 두 번 돈다.
    "교란": 수준은 뒤집고 배율을 곱해 위로 민다(reflect=False). 가격은 log=True.
    "교란·반전": 수준만 마지막 유지값을 축으로 부호를 뒤집고 배율을 곱해 아래로 민다(reflect=True).
    가격 입력은 "교란"에서 이미 바꿨으므로 그대로 둔다. 위로만 미는 교란은 다음 변화를 늘 오름으로
    만들어 방향(부호)에 기대는 누수를 놓칠 수 있고, 반전이 그것을 잡는다.
- 판정 비교: timeline과 `variants`의 각 표에서 realtime 행 중 decision_date ≤ c인 행을 비교한다. 변형 표도
  timeline 계약(TIMELINE_COLUMNS)을 따른다. (decision_date, ref_period) 행 집합이 같아야 하고,
  state·flags·vintage_quality는 정확히, score는 rtol·atol 1e-12 안에서 같아야 한다(NaN끼리는 같다).
  variants는 이름 집합도 같아야 한다.
- 지표 비교: indicators의 realtime 행 중 date ≤ B(c)인 행. B(c)는 decision_date ≤ c인 realtime 판정
  행들의 ref_period(기간) 끝 가운데 가장 늦은 것이다. 지표 date는 공표 시각이 아니라 참조일(예: 월말
  종가일)이다. 그래서 그 지표가 속한 판정 행의 ref_period를 거쳐 범위를 정한다. date를 c와 바로 비교하면
  미국 일간 종가처럼 참조일보다 늦게 공표되는 값을 공표 전에 비교하게 된다. (date, indicator) 행 집합이
  같아야 하고, value는 score와 같은 허용오차로 비교한다.
- 실패하면 AssertionError에 모델·지역·절단점·첫 차이 행을 적는다. 가드의 전제가 깨지면 누수가 아니라
  사용 오류라 AssertionError가 아닌 예외(ValueError 등)를 낸다. 엔진 계약 위반, 비교할 판정이나 바꿀
  꼬리가 없는 절단점, 교란 방식을 정할 수 없는 입력이 여기에 든다. 입력을 자르거나 바꾸다 난 예외와
  compute 예외는 모델·지역·가드·절단점(입력이면 입력 키도) 메모를 달아 그대로 올린다.

가드 범위 메모:
- 순위·부호·argmax 판정은 절단과 교란 둘 다로 시험하고, 여러 절단점을 쓴다. 절단은 교란의 상위
  집합이 아니고, 이런 판정의 누수는 두 가드가 함께 놓칠 수 있는 공통 사각지대다. 절단점 하나는 아무것도
  증명하지 않는다. 누수의 원천이 보존된 앞부분에 있으면 꼬리를 아무리 지워도 드러나지 않는다.
- 절단점은 위치 1과 워밍업 안에서 시작한다. 워밍업에 원천이 있는 누수(예: 첫 창의 bfill)는 워밍업 뒤의
  절단점에서는 늘 보존된 앞부분에 있어 보이지 않는다.
- 실시간 행만 본다. 연표 규칙(`ps_dating` 등)이 사후에 소급해 다시 쓰는 revised 행은 정의상 판정일 뒤의
  자료를 쓰므로 가드 대상이 아니다. 그런 규칙의 실시간 행이 판정일까지의 자료로 다시 돌린 결과인지를
  가드가 시험한다.
- 초록 가드는 누수가 없다는 증명이 아니다. 합성 입력에서 드러나지 않는 분기나 상수로 박은 미래 값은
  리뷰에서 따로 본다.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterable, Mapping

import numpy as np
import pandas as pd

from module.regimes.engine import (
    ComputeContext,
    ModelOutput,
    RegimeModel,
    validate_indicators,
    validate_timeline,
)
from module.regimes.pit.series import PitSeries

TOL = 1e-12  # score·지표 value 비교의 rtol·atol
_PRICE_AVAILABILITY = frozenset({"kr_close", "us_close"})  # 거래소 종가 — 로그 수익률로 교란
_DECISION_KEYS = ["decision_date", "ref_period"]
_DECISION_EXACT = ["state", "flags", "vintage_quality"]
_INDICATOR_KEYS = ["date", "indicator"]

# (입력 키, 입력, 절단점) → 자르거나 바꾼 입력
Change = Callable[[str, PitSeries, pd.Timestamp], PitSeries]


def decision_cuts(timeline: pd.DataFrame, warmup_rows: int) -> list[pd.Timestamp]:
    """실시간 판정 시각 가운데 [1, w//2, w, w+1, n//3, n//2, 2n//3, n-2]번째(0부터)를 유일·정렬해 고른다.

    w = warmup_rows는 실시간 판정 행 수를 센다(입력 관측 수가 아니다). n은 실시간 판정 수다.
    w + 1 ≥ n이면 워밍업 경계(위치 w, w+1)에 절단점을 둘 수 없어 ValueError를 낸다. 그렇지 않으면
    n ≥ w + 2 ≥ 2라 모든 위치가 범위 안이다.
    """
    if isinstance(warmup_rows, bool) or not isinstance(warmup_rows, int) or warmup_rows < 0:
        raise ValueError(f"warmup_rows는 0 이상의 정수여야 한다: {warmup_rows!r}")
    realtime = timeline.loc[timeline["mode"] == "realtime", "decision_date"]
    decisions = pd.DatetimeIndex(pd.to_datetime(realtime)).unique().sort_values()
    n, w = len(decisions), warmup_rows
    if w + 1 >= n:
        raise ValueError(
            f"warmup_rows={w}는 실시간 판정 행 수를 센다 — 실시간 판정 {n}개로는 워밍업 경계"
            f"(위치 {w}·{w + 1})에 절단점을 둘 수 없다(warmup_rows + 1 < n이어야 한다). "
            "warmup_rows를 판정 행 기준으로 다시 잡거나 합성 입력을 늘린다"
        )
    positions = sorted({1, w // 2, w, w + 1, n // 3, n // 2, 2 * n // 3, n - 2})
    return [decisions[p] for p in positions]


def mid_cut(decisions: pd.DatetimeIndex, cut: pd.Timestamp) -> pd.Timestamp | None:
    """cut과 그 뒤 첫 실시간 판정 시각의 가운데. cut 뒤에 판정이 없으면 None(중간 절단을 건너뛴다)."""
    cut = pd.Timestamp(cut)
    later = decisions[decisions > cut]
    if len(later) == 0:
        return None
    mid = cut + (later.min() - cut) / 2
    return mid if mid > cut else None


def assert_truncation_invariant(
    model: RegimeModel,
    data: Mapping[str, PitSeries],
    region: str,
    cuts: Iterable[pd.Timestamp],
) -> None:
    """절단점 c마다 모든 입력을 truncate(c)해 다시 계산하고 c까지의 실시간 판정·지표를 전체 실행과 비교한다."""
    _assert_invariant(model, data, region, cuts, [("절단", lambda key, s, c: s.truncate(c))])


def assert_perturbation_invariant(
    model: RegimeModel,
    data: Mapping[str, PitSeries],
    region: str,
    cuts: Iterable[pd.Timestamp],
    factor: float = 5.0,
) -> None:
    """절단점 c마다 c 뒤 꼬리를 바꿔 다시 계산하고 같은 비교를 한다.

    가격 입력(명세 availability kr_close·us_close)은 log=True로 한 번 바꾼다. 수준 입력은
    reflect=False("교란")와 reflect=True("교란·반전")로 두 번 바꾼다. 반전 실행에서 가격 입력은 그대로다.
    """
    price = _price_inputs(model, data)

    def plain(key: str, series: PitSeries, cut: pd.Timestamp) -> PitSeries:
        return series.perturb_after(cut, factor=factor, log=price[key])

    def reflected(key: str, series: PitSeries, cut: pd.Timestamp) -> PitSeries:
        if price[key]:
            return series
        return series.perturb_after(cut, factor=factor, log=False, reflect=True)

    passes: list[tuple[str, Change]] = [("교란", plain)]
    if not all(price.values()):
        passes.append(("교란·반전", reflected))
    _assert_invariant(model, data, region, cuts, passes)


def _price_inputs(model: RegimeModel, data: Mapping[str, PitSeries]) -> dict[str, bool]:
    """입력 키 → 가격 입력인가(명세 availability가 거래소 종가)."""
    availability = {spec.id: spec.availability for spec in model.spec.inputs}
    unknown = sorted(set(data) - set(availability))
    if unknown:
        raise ValueError(
            f"{model.spec.id}: 명세 inputs에 없는 입력 {unknown} — 교란 방식(가격·수준)을 정할 수 없다"
        )
    return {key: availability[key] in _PRICE_AVAILABILITY for key in data}


@dataclass(frozen=True)
class _Realtime:
    """한 실행의 비교 대상 — realtime 판정 행(timeline·variants)과 realtime 지표 행."""

    decisions: pd.DataFrame
    variants: dict[str, pd.DataFrame]
    indicators: pd.DataFrame

    @classmethod
    def of(cls, out: ModelOutput) -> _Realtime:
        return cls(
            _realtime_decisions(out.timeline),
            {name: _realtime_decisions(frame) for name, frame in out.variants.items()},
            _realtime_indicators(out.indicators),
        )


def _assert_invariant(
    model: RegimeModel,
    data: Mapping[str, PitSeries],
    region: str,
    cuts: Iterable[pd.Timestamp],
    passes: list[tuple[str, Change]],
) -> None:
    unit = f"{model.spec.id}/{region}"
    cuts = [pd.Timestamp(c) for c in cuts]
    if not cuts:
        raise ValueError(f"{unit}: 절단점이 없다")
    full = _Realtime.of(_compute(model, data, region, f"{unit} 전체 실행"))
    ref_end = _period_ends(full.decisions["ref_period"], unit)
    decisions = pd.DatetimeIndex(full.decisions["decision_date"]).unique().sort_values()
    for cut in cuts:
        decided = (full.decisions["decision_date"] <= cut).to_numpy()
        if not decided.any():
            raise ValueError(
                f"{unit}: 절단 {cut}까지 전체 실행의 실시간 판정이 없다 — 비교할 행이 없다"
            )
        if not _has_tail(data, cut):
            raise ValueError(f"{unit}: 절단 {cut} 뒤에 입력 관측이 없다 — 바꿀 꼬리가 없다")
        points = [(cut, f"절단 {cut}")]
        mid = mid_cut(decisions, cut)
        if mid is not None and _has_tail(data, mid):
            points.append((mid, f"중간 절단 {mid} (판정 {cut}과 다음 판정의 가운데)"))
        for point, at in points:
            # 비교 범위는 decision_date ≤ point인 판정 행과 그 행들의 참조기간 끝까지의 지표다
            bound = ref_end[(full.decisions["decision_date"] <= point).to_numpy()].max()
            for label, change in passes:
                where = f"{unit} {label} {at}"
                altered = {key: _altered(change, key, s, point, where) for key, s in data.items()}
                other = _Realtime.of(_compute(model, altered, region, where))
                problem = _difference(full, other, point, bound, label)
                if problem:
                    raise AssertionError(f"누수 가드({label}) 실패 — {unit}, {at}: {problem}")


def _has_tail(data: Mapping[str, PitSeries], cut: pd.Timestamp) -> bool:
    """cut 뒤(available_at > cut)에 입력 관측이 하나라도 있나."""
    return any((s.obs["available_at"] > cut).any() for s in data.values())


def _altered(change: Change, key: str, series: PitSeries, cut: pd.Timestamp, where: str):
    try:
        return change(key, series, cut)
    except Exception as exc:
        exc.add_note(f"누수 가드: {where} — 입력 {key}을 자르거나 바꾸다 실패")
        raise


def _compute(model: RegimeModel, data: Mapping[str, PitSeries], region: str, what: str):
    """입력 사본으로 계산하고 출력을 엔진 계약으로 검사한다. 모델이 입력을 고쳐도 다음 실행에 번지지 않는다."""
    fresh = {key: PitSeries(s.series_id, s.obs.copy()) for key, s in data.items()}
    ctx = ComputeContext(region=region, prior=None, deadline=None, clock=lambda: 0.0)
    try:
        out = model.compute(fresh, ctx)
        if not isinstance(out, ModelOutput):
            raise TypeError(f"compute가 ModelOutput이 아닌 {type(out).__name__}을 돌려줬다")
        validate_timeline(out.timeline, model.spec)
        for name, frame in out.variants.items():
            try:
                validate_timeline(frame, model.spec)
            except ValueError as exc:
                exc.add_note(f"variants[{name!r}]도 timeline 계약을 따라야 한다")
                raise
        validate_indicators(out.indicators, model.spec)
    except Exception as exc:
        exc.add_note(f"누수 가드: {what}")
        raise
    return out


def _realtime_decisions(timeline: pd.DataFrame) -> pd.DataFrame:
    rows = timeline.loc[
        timeline["mode"] == "realtime", [*_DECISION_KEYS, *_DECISION_EXACT, "score"]
    ]
    text = {col: rows[col].astype(str) for col in ["ref_period", *_DECISION_EXACT]}
    return rows.assign(decision_date=pd.to_datetime(rows["decision_date"]), **text).reset_index(
        drop=True
    )


def _realtime_indicators(indicators: pd.DataFrame) -> pd.DataFrame:
    rows = indicators.loc[indicators["mode"] == "realtime", [*_INDICATOR_KEYS, "value"]]
    return rows.assign(
        date=pd.to_datetime(rows["date"]), indicator=rows["indicator"].astype(str)
    ).reset_index(drop=True)


def _period_ends(refs: pd.Series, unit: str) -> pd.Series:
    """ref_period 문자열(예: "2008-09", "2008-09-30")마다 그 기간의 끝 시각."""
    ends = {}
    for ref in refs.unique():
        try:
            ends[ref] = pd.Period(ref).end_time
        except (ValueError, TypeError) as exc:
            raise ValueError(
                f"{unit}: ref_period {ref!r}를 기간으로 읽을 수 없어 지표 비교 범위를 정할 수 없다"
            ) from exc
    return refs.map(ends)


def _difference(
    full: _Realtime, other: _Realtime, cut: pd.Timestamp, bound: pd.Timestamp, label: str
) -> str | None:
    """첫 차이를 설명하는 문장. 판정 → 변형 → 지표 순으로 본다. 차이가 없으면 None."""
    problem = _decision_difference(full.decisions, other.decisions, cut, label)
    if problem:
        return f"timeline realtime 행(decision_date ≤ 절단) {problem}"
    names, other_names = sorted(full.variants), sorted(other.variants)
    if names != other_names:
        return f"variants 이름이 다르다 — 전체 {names} · {label} {other_names}"
    for name in names:
        problem = _decision_difference(full.variants[name], other.variants[name], cut, label)
        if problem:
            return f"variants[{name!r}] realtime 행(decision_date ≤ 절단) {problem}"
    problem = _first_difference(
        full.indicators[full.indicators["date"] <= bound],
        other.indicators[other.indicators["date"] <= bound],
        _INDICATOR_KEYS,
        exact=[],
        approx=["value"],
        label=label,
    )
    if problem:
        return f"indicators realtime 행(date ≤ {bound}) {problem}"
    return None


def _decision_difference(
    expected: pd.DataFrame, actual: pd.DataFrame, cut: pd.Timestamp, label: str
) -> str | None:
    return _first_difference(
        expected[expected["decision_date"] <= cut],
        actual[actual["decision_date"] <= cut],
        _DECISION_KEYS,
        exact=_DECISION_EXACT,
        approx=["score"],
        label=label,
    )


def _first_difference(
    expected: pd.DataFrame,
    actual: pd.DataFrame,
    keys: list[str],
    exact: list[str],
    approx: list[str],
    label: str,
) -> str | None:
    """keys로 행을 맞춰 시간순 첫 차이를 설명한다. exact는 정확히, approx는 TOL 안(NaN끼리 같음)."""
    for name, frame in (("전체", expected), (label, actual)):
        if frame.duplicated(keys).any():
            raise ValueError(f"{name} 실행에 {keys}가 같은 행이 여럿이다 — 행을 맞출 수 없다")
    both = expected.merge(actual, on=keys, how="outer", suffixes=("_full", "_alt"), indicator=True)
    both = both.sort_values(keys, kind="mergesort").reset_index(drop=True)
    unmatched = (both["_merge"] != "both").to_numpy()
    columns = {
        col: (both[f"{col}_full"].astype(str) != both[f"{col}_alt"].astype(str)).to_numpy()
        for col in exact
    }
    for col in approx:
        full = both[f"{col}_full"].to_numpy(dtype="float64")
        alt = both[f"{col}_alt"].to_numpy(dtype="float64")
        columns[col] = ~np.isclose(full, alt, rtol=TOL, atol=TOL, equal_nan=True)
    differs = unmatched | np.logical_or.reduce(list(columns.values()))
    if not differs.any():
        return None
    i = int(np.flatnonzero(differs)[0])
    row = both.loc[i]
    where = ", ".join(f"{key}={_show(row[key])}" for key in keys)
    if row["_merge"] == "left_only":
        what = f"전체 실행에만 있다({label} 실행에 없다)"
    elif row["_merge"] == "right_only":
        what = f"{label} 실행에만 있다"
    else:
        what = "; ".join(
            f"{col} 전체={_show(row[f'{col}_full'])} {label}={_show(row[f'{col}_alt'])}"
            for col, mask in columns.items()
            if mask[i]
        )
    counts = f"차이 {int(differs.sum())}행, 전체 {len(expected)}행·{label} {len(actual)}행"
    return f"첫 차이 {where}: {what} ({counts})"


def _show(value) -> str:
    if isinstance(value, pd.Timestamp):
        return str(value)
    if isinstance(value, (float, np.floating)):
        return repr(float(value))
    return repr(value)
