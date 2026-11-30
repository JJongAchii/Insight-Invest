"""강세·약세 연표 — Pagan & Sossounov (2003, JAE) 월간 전환점 규칙(저자 GAUSS 코드 bbstkjae.prg).

규칙 함수(_dates1 … _enfve_2)는 저자 코드의 같은 이름 절차를 0부터 센 달 위치로 옮긴 것이다. 원문 코드와
계획의 요약이 어긋나는 곳은 원문 코드를 따른다(계획 "원문 우선").
"""

from __future__ import annotations

from bisect import bisect_right
from typing import Callable, Literal, Mapping

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view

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
    SourceRef,
    StateDef,
)
from module.regimes.store import INDICATOR_COLUMNS, TIMELINE_COLUMNS

Turn = Literal["peak", "trough"]

# 저자 코드의 상수 — 원문 값 그대로다
PS_WINDOW = 8  # dates1: 좌우 8개월 창
PS_MIN_CYCLE = 16  # enf1p: 정점–정점·저점–저점 최소 간격(개월)
PS_END_MONTHS = 4  # enfvbp: 양 끝 4개월 안의 전환점을 지운다
PS_MIN_PHASE = 4  # enfve_2: 국면 최소 길이(개월)
PS_BIG_MOVE = 0.20  # enfve_2: |Δ ln P|가 이보다 크면 짧은 국면도 남긴다

_PEAK: Turn = "peak"
_TROUGH: Turn = "trough"
_PHASE_AFTER = {_PEAK: "bear", _TROUGH: "bull"}  # 전환점 다음 달부터의 국면
_PHASE_BEFORE = {_PEAK: "bull", _TROUGH: "bear"}  # 첫 전환점까지(그 달 포함)의 국면
_REALTIME_FLAG = "window_lag_8m"
_UNCONFIRMED = "unconfirmed"

Positions = list[int]


def ps_turning_points(log_level: pd.Series) -> list[tuple[Turn, pd.Period]]:
    """월 로그 지수의 Pagan–Sossounov 전환점을 시간순으로 돌려준다(전 표본 — 사후 연표).

    입력은 월 Period index(freq M)가 빠짐없이 오름차순으로 이어지는 자연로그 지수다. 규칙은 저자 findates
    순서 그대로다(_findates). 정점과 저점이 함께 남으면 번갈아 나온다. 한 종류만 남으면 원문 alter2·enfve_2가
    교대시키지 않으므로 같은 종류가 이어질 수 있다.
    """
    x = _log_values(log_level)
    return [(kind, log_level.index[pos]) for pos, kind in _findates(x, *_dates1(x))]


def _log_values(log_level: pd.Series) -> np.ndarray:
    index = log_level.index
    if not isinstance(index, pd.PeriodIndex) or index.freqstr != "M":
        raise ValueError("ps_turning_points: 입력은 월 Period index(freq M)의 로그 지수여야 한다")
    month = index.year.to_numpy() * 12 + index.month.to_numpy()
    if (np.diff(month) != 1).any():
        raise ValueError(
            "ps_turning_points: 달이 오름차순으로 빠짐없이 이어져야 한다(빠진 달·중복·역순 불가)"
        )
    x = log_level.to_numpy(dtype="float64")
    if not np.isfinite(x).all():
        raise ValueError("ps_turning_points: 로그 지수에 NaN·무한대가 있다")
    return x


# ---- 저자 코드의 절차 --------------------------------------------------------------------------------


def _findates(x: np.ndarray, peaks: Positions, troughs: Positions) -> list[tuple[int, Turn]]:
    """findates — dates1 후보에 enf1p → enfvbp → enfvcp → enf1p → enfve_2를 차례로 적용한다."""
    if not peaks and not troughs:
        return []
    for step in (_enf1p, _enfvbp, _enfvcp, _enf1p, _enfve_2):
        peaks, troughs = step(peaks, troughs, x)
    return _merge(peaks, troughs)


def _dates1(x: np.ndarray) -> tuple[Positions, Positions]:
    """dates1 — x_t가 x[t−8…t+8]의 최대(최소)와 같으면 정점(저점) 후보다. 원문 i = 9…T−8(1부터)은 0부터 센
    t = 8…T−9다. 평탄한 꼭대기는 그 달들이 모두 후보다. 창 비교는 sliding_window_view로 한 번에 한다."""
    span = 2 * PS_WINDOW + 1
    if len(x) < span:
        return [], []
    windows = sliding_window_view(x, span)
    centre = x[PS_WINDOW : len(x) - PS_WINDOW]
    peaks = np.flatnonzero(centre == windows.max(axis=1)) + PS_WINDOW
    troughs = np.flatnonzero(centre == windows.min(axis=1)) + PS_WINDOW
    return peaks.tolist(), troughs.tolist()


def _enf1p(peaks: Positions, troughs: Positions, x: np.ndarray) -> tuple[Positions, Positions]:
    """enf1p — 정점–정점 간격 < 16이면 낮은 정점을 지우고 교대시킨 뒤, 저점–저점 간격 < 16이면 높은 저점을
    지우고 다시 교대시킨다. 원문 순서대로 정점 검사는 교대시키기 전의 정점 목록에 바로 한다."""
    peaks = _enforce_cycle(peaks, lambda earlier, later: x[earlier] > x[later])
    peaks, troughs = _alter2(peaks, troughs, x)
    troughs = _enforce_cycle(troughs, lambda earlier, later: x[earlier] < x[later])
    return _alter2(peaks, troughs, x)


def _enforce_cycle(dates: Positions, earlier_wins: Callable[[int, int], bool]) -> Positions:
    """enf1p의 한 종류 검사(원문 루프 그대로). 이웃한 둘의 간격이 16개월 미만이면 앞쪽이 엄격히 더 극단일 때
    뒤를, 아니면(동점 포함) 앞을 지운다. 지운 뒤에도 i를 올리므로 지운 자리 바로 다음 쌍은 이 회차에 보지
    않는다 — 그래서 평탄한 꼭대기(교대 전 정점 후보가 여러 달)는 이어지는 alter2의 동점 규칙까지 거쳐 둘째
    달이 정점으로 남는다."""
    dates = list(dates)
    i = 1
    while i < len(dates):
        if dates[i] - dates[i - 1] < PS_MIN_CYCLE:
            del dates[i if earlier_wins(dates[i - 1], dates[i]) else i - 1]
        i += 1
    return dates


def _alter2(peaks: Positions, troughs: Positions, x: np.ndarray) -> tuple[Positions, Positions]:
    """alter2 — 정점과 저점이 번갈아 나오게 한다. 이웃한 두 정점은 높은 쪽(동점이면 앞), 이웃한 두 저점은 낮은
    쪽(동점이면 뒤)만 남기고 같은 자리부터 다시 본다. 원문처럼 한 종류가 비어 있으면 손대지 않는다(scalmiss)."""
    if not peaks or not troughs:
        return peaks, troughs
    turns = _merge(peaks, troughs)
    j = 0
    while j < len(turns) - 1:
        (a, kind), (b, following) = turns[j], turns[j + 1]
        if kind != following:
            j += 1
        elif kind == _PEAK:
            del turns[j + 1 if x[a] >= x[b] else j]
        else:
            del turns[j if x[a] >= x[b] else j + 1]
    return _split(turns)


def _enfvbp(peaks: Positions, troughs: Positions, x: np.ndarray) -> tuple[Positions, Positions]:
    """enfvbp — 첫 정점(저점)이 첫 4개월 안이거나 마지막 정점(저점)이 마지막 4개월 안이면 지우고 교대시킨다.
    dates1이 양 끝 8개월에서는 후보를 찾지 않으므로 그 후보에는 지울 것이 없다(끝단 실효 제외 8개월)."""
    n = len(x)

    def trim(dates: Positions) -> Positions:
        drop = set()
        if dates and dates[0] < PS_END_MONTHS:  # 원문(1부터) 날짜 ≤ 4
            drop.add(0)
        if dates and dates[-1] >= n - PS_END_MONTHS:  # 원문 날짜 > T − 4
            drop.add(len(dates) - 1)
        return [d for k, d in enumerate(dates) if k not in drop]

    return _alter2(trim(peaks), trim(troughs), x)


def _enfvcp(peaks: Positions, troughs: Positions, x: np.ndarray) -> tuple[Positions, Positions]:
    """enfvcp — 첫 전환점이 첫 관측보다 낮은 정점이거나 높은 저점이면 지우고 처음부터 다시 본다. 마지막
    전환점도 마지막 관측으로 같게 본다(엄격 비교). 같은 달에 정점·저점이 함께 있으면 정점으로 본다(원문
    minc·maxc 비교)."""
    peaks, troughs = list(peaks), list(troughs)
    first, last = x[0], x[-1]
    while peaks or troughs:
        if peaks and (not troughs or peaks[0] <= troughs[0]):
            if first > x[peaks[0]]:
                del peaks[0]
                continue
        elif first < x[troughs[0]]:
            del troughs[0]
            continue
        if peaks and (not troughs or peaks[-1] >= troughs[-1]):
            if last > x[peaks[-1]]:
                del peaks[-1]
                continue
        elif last < x[troughs[-1]]:
            del troughs[-1]
            continue
        break
    return _alter2(peaks, troughs, x)


def _enfve_2(peaks: Positions, troughs: Positions, x: np.ndarray) -> tuple[Positions, Positions]:
    """enfve_2 — 이웃한 두 전환점 사이가 4개월 미만이고 |Δ ln P| ≤ 0.20이면 뒤의 전환점을 지우고 교대시킨 뒤 같은
    자리부터 다시 본다(|Δ ln P| > 0.20이면 남긴다). 원문처럼 한 종류가 비면 교대 없이 곧바로 돌려준다."""
    if not peaks or not troughs:
        return peaks, troughs
    j = 0
    while True:
        turns = _merge(peaks, troughs)
        if j + 1 >= len(turns):
            return peaks, troughs
        (a, _), (b, _) = turns[j], turns[j + 1]
        if b - a < PS_MIN_PHASE and abs(x[b] - x[a]) <= PS_BIG_MOVE:
            del turns[j + 1]
            peaks, troughs = _split(turns)
            if not peaks or not troughs:
                return peaks, troughs
            peaks, troughs = _alter2(peaks, troughs, x)
        else:
            j += 1


def _merge(peaks: Positions, troughs: Positions) -> list[tuple[int, Turn]]:
    """정점·저점을 날짜순 한 줄로 둔다(원문 sortc((bcp|bct),1)). 같은 달이면 정점이 앞이다 — 원문 정렬의
    동순위 순서는 정해져 있지 않아 정점을 먼저 쌓은 안정 정렬로 둔다(설계 판단, 17개월 창이 평탄할 때만 생긴다)."""
    turns = [(p, _PEAK) for p in peaks] + [(t, _TROUGH) for t in troughs]
    return sorted(turns, key=lambda turn: turn[0])


def _split(turns: list[tuple[int, Turn]]) -> tuple[Positions, Positions]:
    return [p for p, kind in turns if kind == _PEAK], [p for p, kind in turns if kind == _TROUGH]


# ---- ps_dating 모델 ----------------------------------------------------------------------------------

_INPUT = {"KR": "kospi_daily", "US": "spx_daily"}
_JAE_ARCHIVE = "http://qed.econ.queensu.ca/jae/datasets/pagan001/"
_TITLE = "A Simple Framework for Analysing Bull and Bear Markets"

PS_SPEC = ModelSpec(
    id="ps_dating",
    version="1",
    question=Question.MARKET,
    regions=("KR", "US"),
    horizon=Horizon.MARKET,
    cadence=Cadence.MONTHLY,
    kind=Kind.RULE,
    name_ko="강세·약세 연표 (Pagan–Sossounov)",
    name_en="Bull/bear chronology (Pagan–Sossounov)",
    institution="Pagan & Sossounov (2003, JAE)",
    authors="Adrian R. Pagan, Kirill A. Sossounov",
    year=2003,
    sources=(
        SourceRef(
            f"{_TITLE} — 저자 GAUSS 코드(bbstkjae.prg)·자료(lusstk.dat), JAE 자료 보관소",
            _JAE_ARCHIVE,
            Evidence.ORIGINAL,
        ),
        SourceRef(
            f"{_TITLE} (Journal of Applied Econometrics 18(1), 23–46) — 논문 본문",
            "https://doi.org/10.1002/jae.664",
            Evidence.SECONDARY,
        ),
    ),
    fidelity=Fidelity.F1,
    substitutions=(
        "미국: 원문 미국 월간 주가 로그(1835~1997, Schwert 1990 + S&P 지수) 대신 S&P 500 가격지수(^GSPC) "
        "월말 종가",
        "한국: KOSPI 가격지수(배당 미포함) 월말 종가(원문은 미국 자료만 쓴다)",
    ),
    states=(
        StateDef(
            "bull",
            "강세",
            "Bull",
            "bull",
            "저점 다음 달부터 다음 정점까지(정점 달 포함). 첫 전환점이 정점이면 그 정점까지도 강세",
        ),
        StateDef(
            "bear",
            "약세",
            "Bear",
            "bear",
            "정점 다음 달부터 다음 저점까지(저점 달 포함). 첫 전환점이 저점이면 그 저점까지도 약세",
        ),
    ),
    score=None,
    inputs=(
        InputSpec(
            "kospi_daily", "KOSPI 일간 종가", "kr_close", "월말 종가의 자연로그(월 로그 지수)"
        ),
        InputSpec(
            "spx_daily", "S&P 500 일간 종가", "us_close", "월말 종가의 자연로그(월 로그 지수)"
        ),
    ),
    rule_ko=(
        "월말 종가의 자연로그로 저자 코드(bbstkjae.prg) 순서대로 전환점을 고른다. ① 좌우 8개월 안의 "
        "최대(최소)와 같은 달을 정점(저점) 후보로 둔다 — 양 끝 8개월은 창을 채우지 못해 후보가 없다. "
        "② 정점–정점(저점–저점) 간격이 16개월 미만이면 낮은 정점(높은 저점)을 지우고, 정점과 저점이 번갈아 "
        "나오게 한다(이웃한 두 정점은 높은 쪽·동점이면 앞, 두 저점은 낮은 쪽·동점이면 뒤를 남긴다). ③ 첫·마지막 "
        "4개월 안의 전환점을 지운다. ④ 첫(마지막) 전환점이 첫(마지막) 관측보다 낮은 정점이거나 높은 저점이면 "
        "지운다. ⑤ ②를 다시 한다. ⑥ 4개월 미만 국면은 뒤의 전환점을 지워 없애되, 그 국면의 |Δ ln P| > 0.20이면 "
        "남긴다. 정점 다음 달부터 저점까지가 약세, 저점 다음 달부터 다음 정점까지가 강세다. 사후 이력은 전 "
        "표본으로 정한 전환점으로 모든 달을 칠하고, 실시간 이력은 매달 말 그달까지의 자료로 ①~⑥을 다시 돌려 "
        "마지막 전환점 뒤의 국면을 그달의 상태로 둔다."
    ),
    limitations_ko=(
        "점수 없음(설계 판단): 원문 규칙은 전환점과 국면만 정하고 연속 점수를 두지 않는다. 판정 행의 점수는 "
        "비워 둔다.",
        "실시간 이력(설계 판단): 매달 말 그달까지의 자료로 규칙을 다시 돌려 마지막 전환점 뒤의 국면을 그달 "
        "상태로 둔다. 전환점은 좌우 8개월 창이 차야 보이므로 정점·저점이 적어도 8개월 늦게 반영된다(flags "
        "window_lag_8m). 다시 돌린 결과에 전환점이 하나도 없는 달은 판정하지 않는다. 앞선 달의 판정에 쓰인 "
        "전환점이 뒤의 자료로 지워지거나 옮겨질 수 있다(각 달의 판정은 그달까지의 자료만 쓴다).",
        "사후 이력의 끝(설계 판단): 마지막 8개월은 다음 자료가 들어오면 전환점이 새로 생길 수 있어 flags "
        "unconfirmed로 표시하고, 마지막 전환점 뒤는 그 국면이 이어지는 것으로 칠한다. 사후 행의 판정 시각은 그 "
        "달 월말 종가의 공표 시각(시간축 위치)이지 사후 판정이 알려진 때가 아니다.",
        "원문이 정하지 않은 경우(설계 판단): 17개월 창이 평탄해 한 달이 정점·저점 후보를 함께 가지면 원문 "
        "정렬의 동순위 순서가 정해져 있지 않아 정점을 앞에 둔다. 정점이나 저점이 하나도 없을 때 원문 "
        "enfvbp·enfvcp는 결측값을 비교해 동작이 정해져 있지 않다 — 없는 종류는 없는 것으로 보고 있는 "
        "전환점만 검사한다(실시간 이력의 첫 달들처럼 정점 하나만 보일 때 생긴다). 한 종류만 남아 같은 종류가 "
        "이어지면(원문은 그때 교대시키지 않는다) 국면은 바로 앞 전환점을 따른다 — 정점 뒤는 약세, 저점 뒤는 "
        "강세다.",
        "KOSPI·^GSPC는 배당 미포함 가격지수의 월말 종가다. 원문 자료(lusstk.dat, 미국 월간 주가 로그 "
        "1835~1997)의 월 값이 월말인지 월평균인지는 확인하지 않았다.",
        "규칙은 저자 GAUSS 코드(bbstkjae.prg)를 따랐다. 논문 본문·표(부록 B)는 읽지 못해(출판사 403) 원문 "
        "표의 국면 통계와는 대조하지 않았다.",
    ),
    fidelity_targets=(
        FidelityTarget(
            "ps_edwards2003",
            "Edwards et al. (2003, USD S&P/IFC 1975:12~2001:01): KR 강세 18.4·약세 18.1개월, "
            "US(1975~2000) 31.9·8.7개월; 레이크 범위 안 한국 전환점 P 1991:07, T 1992:07, P 1994:10, "
            "T 1998:09, P 1999:12 (T 1990:08은 첫 8개월 탐색 제외로 재현 불가)",
            "정성 일치(원화 KOSPI 대 USD IFC 지수; USD 대조에는 2000년 이전 원/달러 필요)",
            "descriptive",
        ),
    ),
    revised_policy="separate",
)


def _realtime_states(x: np.ndarray, peaks: Positions, troughs: Positions) -> list[str | None]:
    """달 k마다 x[0…k]만으로 규칙을 다시 돌린 상태 — 마지막 전환점 뒤의 국면이다(전환점이 없으면 None).

    dates1은 x[t−8…t+8] 창 안의 값만 보므로 x[0…k]의 후보는 전 표본 후보 가운데 t ≤ k − 8인 것과 같다 —
    창 비교는 한 번만 하고, 나머지 절차(enf1p…enfve_2)는 달마다 x[0…k]로 다시 돌린다.
    """
    states: list[str | None] = []
    for k in range(len(x)):
        seen = k - PS_WINDOW
        turns = _findates(
            x[: k + 1], peaks[: bisect_right(peaks, seen)], troughs[: bisect_right(troughs, seen)]
        )
        states.append(_PHASE_AFTER[turns[-1][1]] if turns else None)
    return states


def _revised_states(n: int, turns: list[tuple[int, Turn]]) -> np.ndarray:
    """달마다 사후 국면. 그 달 앞(그 달 제외)의 마지막 전환점이 정점이면 약세, 저점이면 강세다 — 정점 달은
    아직 강세, 저점 달은 아직 약세다. 첫 전환점까지는 그 반대 국면이다(정점 이전 = 강세)."""
    positions = np.array([pos for pos, _ in turns])
    after = np.array([_PHASE_AFTER[kind] for _, kind in turns], dtype=object)
    previous = np.searchsorted(positions, np.arange(n), side="left") - 1
    first = np.full(n, _PHASE_BEFORE[turns[0][1]], dtype=object)
    return np.where(previous >= 0, after[np.maximum(previous, 0)], first)


def _revised_flags(n: int, turns: list[tuple[int, Turn]]) -> np.ndarray:
    """전환점 달은 peak·trough, 마지막 8개월은 unconfirmed다. 둘 다면 전환점을 앞에 두고 쉼표로 잇는다."""
    tokens: list[list[str]] = [[] for _ in range(n)]
    for pos, kind in turns:
        tokens[pos].append(kind)
    for month in range(max(0, n - PS_WINDOW), n):
        tokens[month].append(_UNCONFIRMED)
    return np.array([",".join(t) for t in tokens], dtype=object)


Lane = tuple[str, np.ndarray, np.ndarray, np.ndarray]  # (mode, 달 위치, 상태, flags)


def _timeline(lanes: list[Lane], available: np.ndarray, refs: np.ndarray) -> pd.DataFrame:
    """lanes의 (mode, 달 위치, 상태, flags)를 realtime → revised 순으로 쌓는다. 판정 시각은 그 달 월말 종가의
    공표 시각이다 — 사후 행에서는 판정이 알려진 때가 아니라 시간축 위치다. 점수는 없다(NaN)."""
    parts: dict[str, list[np.ndarray]] = {column: [] for column in TIMELINE_COLUMNS}
    for mode, at, states, flags in lanes:
        parts["decision_date"].append(available[at])
        parts["ref_period"].append(refs[at])
        parts["mode"].append(np.full(len(at), mode, dtype=object))
        parts["state"].append(states)
        parts["score"].append(np.full(len(at), np.nan))
        parts["flags"].append(flags)
        parts["vintage_quality"].append(np.full(len(at), "market", dtype=object))
    return pd.DataFrame({column: np.concatenate(values) for column, values in parts.items()})


def _indicators(
    x: np.ndarray, close_dates: np.ndarray, turns: list[tuple[int, Turn]]
) -> pd.DataFrame:
    """실시간 log_level(끝난 달마다)과 사후 turning_point(전 표본 전환점 달). date는 월말 종가일, value는 로그
    지수다. 전환점의 종류는 그 달 사후 timeline 행의 flags에 있다(지표 표에는 flags 열이 없다)."""
    blocks = [
        ("realtime", "log_level", np.arange(len(x))),
        ("revised", "turning_point", np.array([pos for pos, _ in turns], dtype=int)),
    ]
    return pd.DataFrame(
        {
            "date": np.concatenate([close_dates[at] for _, _, at in blocks]),
            "mode": np.concatenate(
                [np.full(len(at), mode, dtype=object) for mode, _, at in blocks]
            ),
            "indicator": np.concatenate(
                [np.full(len(at), name, dtype=object) for _, name, at in blocks]
            ),
            "value": np.concatenate([x[at] for _, _, at in blocks]),
        }
    )[INDICATOR_COLUMNS]


class PsDating:
    spec = PS_SPEC

    def inputs(self, region: str) -> tuple[str, ...]:
        return (_INPUT[region],)

    def compute(self, data: Mapping[str, PitSeries], ctx: ComputeContext) -> ModelOutput:
        closes = month_end_closes(data[_INPUT[ctx.region]], ctx.region)
        price = closes["close"].to_numpy(dtype="float64")
        if not (np.isfinite(price) & (price > 0)).all():
            raise ValueError("ps_dating: 월말 종가는 양수여야 한다(자연로그를 쓴다)")
        months = pd.PeriodIndex(closes["ref_month"], freq="M")
        x = _log_values(pd.Series(np.log(price), index=months))
        peaks, troughs = _dates1(x)
        turns = _findates(x, peaks, troughs)
        realtime = np.array(_realtime_states(x, peaks, troughs), dtype=object)
        decided = np.flatnonzero(pd.notna(realtime))
        lanes = [
            (
                "realtime",
                decided,
                realtime[decided],
                np.full(len(decided), _REALTIME_FLAG, dtype=object),
            )
        ]
        if turns:  # 사후 이력은 전 표본에 전환점이 있을 때만 — 첫 달부터 모든 달
            every = np.arange(len(x))
            lanes.append(
                ("revised", every, _revised_states(len(x), turns), _revised_flags(len(x), turns))
            )
        refs = np.array([str(month) for month in months], dtype=object)
        available = pd.to_datetime(closes["available_at"]).to_numpy()
        close_dates = pd.to_datetime(closes["close_date"]).to_numpy()
        return ModelOutput(
            timeline=_timeline(lanes, available, refs),
            indicators=_indicators(x, close_dates, turns),
        )


PS_DATING = registry.register(PsDating())
