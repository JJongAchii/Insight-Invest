"""강세·약세 연표 — 두 전환점 규칙과 그 공통 사후 이력.

- ps_dating: Pagan & Sossounov (2003, JAE) 월간 규칙(저자 GAUSS 코드 bbstkjae.prg). 규칙 함수(_dates1 …
  _enfve_2)는 저자 코드의 같은 이름 절차를 0부터 센 달 위치로 옮긴 것이다.
- dd_proietti: Proietti (CEIS WP 576, 2024 · IJF 2026) 일간 낙폭 사슬 규칙(작업 논문판 정의 1·2와 §4 두 단계).

원문(코드·작업 논문)과 계획의 요약이 어긋나는 곳은 원문을 따른다(계획 "원문 우선").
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


# ---- 연표 공통(ps_dating·dd_proietti) — 사후 국면·flags와 timeline ---------------------------------


def _revised_states(n: int, turns: list[tuple[int, Turn]]) -> np.ndarray:
    """위치(달·거래일)마다 사후 국면. 그 위치 앞(그 위치 제외)의 마지막 전환점이 정점이면 약세, 저점이면 강세다
    — 새 국면은 전환점 다음 위치부터라 정점 위치는 아직 강세, 저점 위치는 아직 약세다. 첫 전환점까지는 그 반대
    국면이다(정점 이전 = 강세)."""
    positions = np.array([pos for pos, _ in turns])
    after = np.array([_PHASE_AFTER[kind] for _, kind in turns], dtype=object)
    previous = np.searchsorted(positions, np.arange(n), side="left") - 1
    first = np.full(n, _PHASE_BEFORE[turns[0][1]], dtype=object)
    return np.where(previous >= 0, after[np.maximum(previous, 0)], first)


def _revised_flags(n: int, turns: list[tuple[int, Turn]], tail: int) -> np.ndarray:
    """전환점 위치는 peak·trough, 마지막 tail개 위치(다음 자료로 전환점이 새로 생길 수 있는 끝 — ps_dating 8개월,
    dd_proietti k거래일)는 unconfirmed다. 둘 다면 전환점을 앞에 두고 쉼표로 잇는다(공백 없음)."""
    tokens: list[list[str]] = [[] for _ in range(n)]
    for pos, kind in turns:
        tokens[pos].append(kind)
    for position in range(max(0, n - tail), n):
        tokens[position].append(_UNCONFIRMED)
    return np.array([",".join(t) for t in tokens], dtype=object)


Lane = tuple[str, np.ndarray, np.ndarray, np.ndarray]  # (mode, 위치, 상태, flags)


def _timeline(lanes: list[Lane], available: np.ndarray, refs: np.ndarray) -> pd.DataFrame:
    """lanes의 (mode, 위치, 상태, flags)를 realtime → revised 순으로 쌓는다. 위치는 모델의 종가 표(ps_dating 월말
    종가, dd_proietti 일간 종가)의 행이고, refs는 모델이 cadence 형식으로 만든 그 행의 ref_period(월간
    "YYYY-MM", 일간 "YYYY-MM-DD"), available은 그 종가의 공표 시각이다. 판정 시각은 그 종가의 공표 시각이다
    — 사후 행에서는 판정이 알려진 때가 아니라 시간축 위치다. 점수는 없다(NaN)."""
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


# ---- ps_dating 지표·모델 --------------------------------------------------------------------------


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
            flags = _revised_flags(len(x), turns, PS_WINDOW)
            lanes.append(("revised", every, _revised_states(len(x), turns), flags))
        refs = np.array([str(month) for month in months], dtype=object)
        available = pd.to_datetime(closes["available_at"]).to_numpy()
        close_dates = pd.to_datetime(closes["close_date"]).to_numpy()
        return ModelOutput(
            timeline=_timeline(lanes, available, refs),
            indicators=_indicators(x, close_dates, turns),
        )


PS_DATING = registry.register(PsDating())


# ---- dd_proietti: Proietti 낙폭 사슬 연표 -------------------------------------------------------------

# 변형 이름 → (τ 지평, k 고립) 거래일. 첫 원소가 기본 변형(원문 τ = 65·k = 22)이고, 나머지는 원문이 드는 지평
# τ = 5·10·15·22에 k = round(τ/3)을 붙인 것이다(원문은 "k ≈ τ/3"만 적고 변형별 k를 정하지 않았다 — 설계 판단)
DD_VARIANTS: dict[str, tuple[int, int]] = {
    "65-22": (65, 22),
    "5-2": (5, 2),
    "10-3": (10, 3),
    "15-5": (15, 5),
    "22-7": (22, 7),
}
_DD_DEFAULT = next(iter(DD_VARIANTS))
_RP576 = "https://ceistorvergata.it/RePEc/rpaper/RP576.pdf"


def proietti_turning_points(
    log_price: pd.Series, tau: int, k: int
) -> list[tuple[Turn, pd.Timestamp, pd.Timestamp]]:
    """일간 로그 가격의 Proietti 전환점을 시간순으로 돌려준다(전 표본 — 사후 연표).

    원소는 (종류, 전환일, 확정일 = 전환일 + k거래일)이다. 입력은 거래일 DatetimeIndex가 오름차순으로 겹치지 않는
    자연로그 가격이고, τ·k는 1 ≤ k ≤ τ인 정수다(원문 가정 2·§4). 1단계 후보(_dd_candidates)를 2단계 교대
    (_alternate)에 넣은 결과라 정점과 저점이 번갈아 나온다. 전환일 t는 τ + k ≤ t ≤ 마지막 − k에서만 나오므로
    τ + 2k + 1거래일보다 짧은 자료에는 전환점이 없다.
    """
    _check_horizon(tau, k)
    x = _daily_log_values(log_price)
    s_plus, s_minus = _lead_times(x, tau)
    turns = _alternate(x, *_dd_candidates(s_plus, s_minus, tau, k))
    days = log_price.index
    return [(kind, days[pos], days[pos + k]) for pos, kind in turns]


def _check_horizon(tau: int, k: int) -> None:
    for name, value in (("τ", tau), ("k", k)):
        if isinstance(value, bool) or not isinstance(value, (int, np.integer)):
            raise ValueError(f"proietti_turning_points: {name}는 정수여야 한다: {value!r}")
    if not 1 <= k <= tau:
        raise ValueError(
            f"proietti_turning_points: 1 ≤ k ≤ τ인 정수여야 한다(원문 가정 2·§4) — τ={tau}, k={k}"
        )


def _daily_log_values(log_price: pd.Series) -> np.ndarray:
    index = log_price.index
    if not isinstance(index, pd.DatetimeIndex):
        raise ValueError(
            "proietti_turning_points: 입력은 거래일 DatetimeIndex의 로그 가격이어야 한다"
        )
    if not (index.is_monotonic_increasing and index.is_unique):
        raise ValueError("proietti_turning_points: 거래일은 오름차순이고 겹치지 않아야 한다")
    x = log_price.to_numpy(dtype="float64")
    if not np.isfinite(x).all():
        raise ValueError("proietti_turning_points: 로그 가격에 NaN·무한대가 있다")
    return x


def _lead_times(x: np.ndarray, tau: int) -> tuple[np.ndarray, np.ndarray]:
    """S⁺_t·S⁻_t(원문 정의 1·2) — τ-최고가 M⁺_t = max{x_t, …, x_{t−τ}}(τ-최저가 M⁻_t)가 몇 거래일 전인가(0…τ).

    창이 차는 t ≥ τ에서만 정의되고 앞의 τ개 위치는 −1이다. 원문은 연속 분포를 가정해 동점을 다루지 않는다 — 창
    안에 같은 최고가(최저가)가 여러 날이면 가장 최근 날로 센다(설계 판단). 그래서 S⁺_{t+j} = j(j = 1…k)는 원문
    설명대로 x_t > x_{t+j}(엄격)와 같고, 평탄한 꼭대기(바닥)는 마지막 날이 후보다. 창 비교는 sliding_window_view로
    한 번에 한다 — 열 i가 x_{t−i}인 창에서 argmax·argmin은 같은 값 가운데 첫 열(가장 최근 날)을 고른다.
    """
    s_plus = np.full(len(x), -1, dtype=np.int64)
    s_minus = np.full(len(x), -1, dtype=np.int64)
    if len(x) > tau:
        recent_first = sliding_window_view(x, tau + 1)[:, ::-1]
        s_plus[tau:] = recent_first.argmax(axis=1)
        s_minus[tau:] = recent_first.argmin(axis=1)
    return s_plus, s_minus


def _dd_candidates(
    s_plus: np.ndarray, s_minus: np.ndarray, tau: int, k: int
) -> tuple[Positions, Positions]:
    """원문 §4 1단계 — 정점 후보 t는 S⁻_{t−j} > 0, S⁺_t = 0, S⁺_{t+j} = j(j = 1…k)이고, 저점 후보는 S⁺·S⁻를
    바꾼 대칭이다. 앞뒤 k일의 사슬이 정의되는 τ + k ≤ t ≤ 마지막 − k에서만 본다. 한 거래일이 정점·저점 후보를
    함께 가질 수는 없다(다음 날이 더 낮으면서 더 높을 수 없다)."""
    t = np.arange(tau + k, len(s_plus) - k)
    peak = s_plus[t] == 0
    trough = s_minus[t] == 0
    for j in range(1, k + 1):
        peak &= (s_minus[t - j] > 0) & (s_plus[t + j] == j)
        trough &= (s_plus[t - j] > 0) & (s_minus[t + j] == j)
    return t[peak].tolist(), t[trough].tolist()


def _alternate(x: np.ndarray, peaks: Positions, troughs: Positions) -> list[tuple[int, Turn]]:
    """원문 §4 2단계 — 같은 종류가 이어진 후보를 차례로 비교해 정점은 로그 가격이 더 높은 것, 저점은 더 낮은 것만
    남긴다. 원문은 동점을 정하지 않는다 — 같은 값이면 뒤의 후보를 남긴다(설계 판단). 사슬도 같은 극값의 가장
    최근 날에서 S⁺(S⁻)를 0으로 되돌리므로(_lead_times) 같은 극값은 두 단계 모두 가장 최근 날로 본다."""
    turns: list[tuple[int, Turn]] = []
    for pos, kind in _merge(peaks, troughs):
        if not turns or turns[-1][1] != kind:
            turns.append((pos, kind))
        elif (x[pos] >= x[turns[-1][0]]) if kind == _PEAK else (x[pos] <= x[turns[-1][0]]):
            turns[-1] = (pos, kind)
    return turns


def _confirmed_states(n: int, peaks: Positions, troughs: Positions, k: int) -> np.ndarray:
    """판정 위치 d마다 d까지의 자료로 규칙을 다시 돌린 상태 — d까지 확정된(t + k ≤ d) 후보를 교대시킨 마지막
    전환점 뒤의 국면이다. 확정된 후보가 없으면 None.

    1단계 판정은 x[t−k−τ … t+k]만 보므로 d까지의 자료로 찾는 후보는 전 표본 후보 가운데 t + k ≤ d인 것과 같다.
    교대는 같은 종류가 이어진 묶음에서 하나만 남기므로, 교대시킨 마지막 전환점의 종류는 마지막으로 확정된
    후보의 종류다 — 뒤에 확정된 더 높은 정점(더 낮은 저점)이 전환일을 옮겨도 국면은 그대로다.
    """
    states = np.full(n, None, dtype=object)
    candidates = _merge(peaks, troughs)
    if not candidates:
        return states
    confirmed = np.array([pos + k for pos, _ in candidates])
    after = np.array([_PHASE_AFTER[kind] for _, kind in candidates], dtype=object)
    last = np.searchsorted(confirmed, np.arange(n), side="right") - 1
    seen = last >= 0
    states[seen] = after[last[seen]]
    return states


def _dd_variant(
    x: np.ndarray, tau: int, k: int, revised: bool
) -> tuple[list[Lane], np.ndarray, np.ndarray]:
    """한 변형(τ, k)의 lanes와 사슬 S⁺·S⁻. 실시간 행은 첫 후보가 확정된 날부터 매일이고 flags·점수가 없다.
    revised면 전 표본에 전환점이 있을 때 사후 행을 사슬이 정의되는 τ번째 거래일 뒤부터 끝까지 더한다."""
    s_plus, s_minus = _lead_times(x, tau)
    peaks, troughs = _dd_candidates(s_plus, s_minus, tau, k)
    realtime = _confirmed_states(len(x), peaks, troughs, k)
    decided = np.flatnonzero(pd.notna(realtime))
    blank = np.full(len(decided), "", dtype=object)
    lanes: list[Lane] = [("realtime", decided, realtime[decided], blank)]
    turns = _alternate(x, peaks, troughs) if revised else []
    if turns:
        states = _revised_states(len(x), turns)[tau:]
        flags = _revised_flags(len(x), turns, k)[tau:]  # 마지막 k거래일은 아직 후보를 볼 수 없다
        lanes.append(("revised", np.arange(tau, len(x)), states, flags))
    return lanes, s_plus, s_minus


def _dd_indicators(
    days: pd.DatetimeIndex, s_plus: np.ndarray, s_minus: np.ndarray, tau: int
) -> pd.DataFrame:
    """기본 변형의 실시간 지표 — 사슬이 정의되는 τ번째 거래일 뒤부터 매일 s_plus(τ-최고가 뒤 경과 거래일)와
    s_minus(τ-최저가 뒤 경과 거래일). 그날까지의 종가만 쓰고(창 {P_t … P_{t−τ}}) date는 종가일이다."""
    on = np.arange(tau, len(days))
    dates = days[on].to_numpy()
    blocks = [("s_plus", s_plus[on]), ("s_minus", s_minus[on])]
    return pd.DataFrame(
        {
            "date": np.concatenate([dates] * len(blocks)),
            "mode": "realtime",
            "indicator": np.repeat([name for name, _ in blocks], len(on)),
            "value": np.concatenate([values for _, values in blocks]).astype("float64"),
        }
    )[INDICATOR_COLUMNS]


DD_SPEC = ModelSpec(
    id="dd_proietti",
    version="1",
    question=Question.MARKET,
    regions=("KR", "US"),
    horizon=Horizon.MARKET,
    cadence=Cadence.DAILY,
    kind=Kind.RULE,
    name_ko="낙폭 기반 강세·약세 연표 (Proietti)",
    name_en="Drawdown-based bull/bear chronology (Proietti)",
    institution="Proietti (2026, IJF)",
    authors="Tommaso Proietti",
    year=2026,
    sources=(
        SourceRef(
            "Ups and (Draw)Downs — CEIS Tor Vergata Research Paper No. 576 (2024-05), 작업 논문판",
            _RP576,
            Evidence.ORIGINAL_COPY,
        ),
        SourceRef(
            "Ups and (draw) downs (International Journal of Forecasting 42(2), 457–473) — 게재본, "
            "서지 기록만 확인",
            "https://doi.org/10.1016/j.ijforecast.2025.07.008",
            Evidence.SECONDARY,
        ),
    ),
    fidelity=Fidelity.F1,
    substitutions=(
        "미국: 원문과 같은 S&P 500 가격지수(^GSPC) 일간 종가 — 원문 표본 2000-01-03~2023-08-30보다 긴 "
        "1927년 말부터 전체",
        "한국: KOSPI 가격지수(배당 미포함) 일간 종가(원문은 미국 S&P 500 지수와 구성 종목만 쓴다)",
    ),
    states=(
        StateDef(
            "bull",
            "강세",
            "Bull",
            "bull",
            "저점 다음 거래일부터 다음 정점까지(정점일 포함). 첫 전환점이 정점이면 그 정점까지도 강세. "
            "실시간 이력은 저점 후보가 확정된 날(후보일 + k거래일)부터 강세",
        ),
        StateDef(
            "bear",
            "약세",
            "Bear",
            "bear",
            "정점 다음 거래일부터 다음 저점까지(저점일 포함). 첫 전환점이 저점이면 그 저점까지도 약세. "
            "실시간 이력은 정점 후보가 확정된 날(후보일 + k거래일)부터 약세",
        ),
    ),
    score=None,
    inputs=(
        InputSpec("kospi_daily", "KOSPI 일간 종가", "kr_close", "일간 종가의 자연로그(로그 가격)"),
        InputSpec("spx_daily", "S&P 500 일간 종가", "us_close", "일간 종가의 자연로그(로그 가격)"),
    ),
    rule_ko=(
        "일간 종가의 자연로그 P_t로 원문 작업 논문판의 정의를 따른다. τ-최고가 M⁺_t = max{P_t, …, P_{t−τ}}와 "
        "τ-최저가 M⁻_t = min{P_t, …, P_{t−τ}}를 두고, S⁺_t(S⁻_t)는 그 최고가(최저가)가 몇 거래일 전인가(0…τ)다 "
        "— τ번째 거래일 뒤부터 정의된다. ① 정점 후보: 직전 k거래일 동안 S⁻ > 0(τ-최저가에서 올라오는 중), 당일 "
        "S⁺ = 0(τ-최고가), 다음 k거래일 동안 S⁺_{t+j} = j(다음 k개 종가보다 높다). 저점 후보는 대칭이다(직전 "
        "k거래일 S⁺ > 0, 당일 S⁻ = 0, 다음 k거래일 S⁻_{t+j} = j). ② 교대: 저점 없이 이어진 정점 후보는 로그 "
        "가격이 가장 높은 것, 정점 없이 이어진 저점 후보는 가장 낮은 것만 남긴다. 정점 다음 거래일부터 저점까지가 "
        "약세, 저점 다음 거래일부터 다음 정점까지가 강세다. 기본 (τ, k)는 원문의 (65, 22)이고, 원문이 드는 지평 "
        "τ = 5·10·15·22에 k = round(τ/3)을 붙인 (5, 2)·(10, 3)·(15, 5)·(22, 7)도 함께 계산한다. 사후 이력은 "
        "전 표본으로 정한 전환점으로 칠한다. 실시간 이력은 매일 그날까지의 자료로 ①·②를 다시 돌린 결과다 — 후보는 "
        "확정일(후보일 + k거래일)부터 보이고, 그날까지 확정된 마지막 전환점 뒤의 국면이 그날 상태다."
    ),
    limitations_ko=(
        "점수 없음(설계 판단): 원문 규칙은 전환점과 국면만 정하고 연속 점수를 두지 않는다. 판정 행의 점수는 비워 "
        "두고, 경과일 사슬 S⁺·S⁻를 기본 변형의 실시간 지표(s_plus·s_minus)로 낸다.",
        "변형의 k(설계 판단): 원문은 τ = 65·k = 22로 연표를 만들고 지평으로 τ = 5·10·15·22·65를 들며 "
        "k ≈ τ/3을 권할 뿐, τ = 5·10·15·22의 k는 적지 않았다. 변형의 k는 round(τ/3)(2·3·5·7)이다.",
        "실시간 이력(설계 판단): 원문은 전 표본 연표만 만든다. 후보는 다음 k거래일을 봐야 정해지므로 "
        "확정일(후보일 + k거래일)부터 보이고, 판정일의 상태는 그날까지의 자료로 규칙을 다시 돌린 결과, 곧 그날까지 "
        "확정된 후보만 교대시킨 마지막 전환점 뒤의 국면이다. 실시간 국면은 반대 종류의 후보가 확정되는 날 바뀌어 그 "
        "후보일보다 k거래일 늦다. 확정된 후보가 하나도 없는 날은 판정하지 않는다. 뒤에 확정된 더 높은 정점(더 낮은 "
        "저점)이 교대로 앞선 전환일을 옮겨도 국면은 바뀌지 않는다 — 그래서 사후 이력의 전환일이 실시간 국면이 바뀐 "
        "날보다 늦을 수도 있다.",
        "사후 이력(설계 판단): 사슬이 정의되는 τ번째 거래일 뒤부터 끝까지 전 표본 전환점으로 칠하고, 첫 "
        "전환점까지는 그 반대 국면이다(정점 이전 = 강세). 마지막 k거래일은 다음 자료로 전환점이 새로 생길 수 있어 "
        "flags unconfirmed로 표시하고 마지막 전환점 뒤의 국면이 이어지는 것으로 칠한다 — 그보다 앞이라도 다음 "
        "자료의 더 높은 정점(더 낮은 저점)이 교대로 마지막 전환일을 옮길 수 있다. 전 표본에 전환점이 없으면 사후 "
        "행을 내지 않는다. 사후 행의 판정 시각은 그날 종가의 공표 시각(시간축 위치)이지 사후 판정이 알려진 때가 "
        "아니다.",
        "동점(설계 판단): 원문은 연속 분포를 가정해 같은 가격을 다루지 않는다. 같은 극값은 가장 최근 날로 본다 — 창 "
        "안에 같은 최고가(최저가)가 여러 날이면 S⁺(S⁻)는 가장 최근 날로 세고(원문 초록의 '가장 최근 정점·저점 뒤 "
        "경과 시간'), 교대에서 로그 가격이 같은 두 정점(저점)은 뒤의 것을 남긴다. 그래서 다음 k거래일 "
        "S⁺_{t+j} = j는 원문 설명대로 '다음 k개 종가보다 엄격히 높다'와 같고, 평탄한 꼭대기(바닥)는 마지막 날이 "
        "전환일이다.",
        "^GSPC·KOSPI는 배당 미포함 가격지수다. 원문도 S&P 500 지수 종가(Yahoo Finance)를 쓰지만 표본이 "
        "2000-01-03~2023-08-30이라 원문의 약세 비중 31.66%는 그 구간에서만 비교한다. 원문은 한국 자료를 다루지 "
        "않는다.",
        "규칙은 CEIS 작업 논문판(RP 576, 2024-05)의 정의 1·2와 §4 두 단계를 따랐다. 게재본(IJF 42(2), 2026)은 "
        "서지 기록만 확인해 본문·수치와 대조하지 않았다.",
    ),
    fidelity_targets=(
        FidelityTarget(
            "proietti2024_sp500",
            "S&P 500 2000-01-03~2023-08-30/31, τ = 65·k = 22: 약세 비중 31.66%, P(상승폭 > 0 | 약세) "
            "90.34%, P(낙폭 > 0 | 강세) 80.91%",
            "±0.5%p (WP판 수치 — 게재본과 다르면 게재본 우선)",
            "descriptive",
        ),
    ),
    variants=tuple(DD_VARIANTS),
    revised_policy="separate",
)


class DdProietti:
    spec = DD_SPEC

    def inputs(self, region: str) -> tuple[str, ...]:
        return (_INPUT[region],)

    def compute(self, data: Mapping[str, PitSeries], ctx: ComputeContext) -> ModelOutput:
        obs = single_vintage_obs(data[_INPUT[ctx.region]])
        price = obs["value"].to_numpy(dtype="float64")
        if not (np.isfinite(price) & (price > 0)).all():
            raise ValueError("dd_proietti: 종가는 양수여야 한다(자연로그를 쓴다)")
        x = np.log(price)
        days = pd.DatetimeIndex(obs["ref_period"])
        refs = days.strftime("%Y-%m-%d").to_numpy(dtype=object)
        available = obs["available_at"].to_numpy()
        runs = {
            name: _dd_variant(x, tau, k, revised=name == _DD_DEFAULT)
            for name, (tau, k) in DD_VARIANTS.items()
        }
        lanes, s_plus, s_minus = runs.pop(_DD_DEFAULT)
        # 기본 변형은 timeline(실시간·사후), 비기본 변형은 실시간 행만 variants에 담는다 — 행이 없어도 낸다
        return ModelOutput(
            timeline=_timeline(lanes, available, refs),
            indicators=_dd_indicators(days, s_plus, s_minus, DD_VARIANTS[_DD_DEFAULT][0]),
            variants={name: _timeline(run[0], available, refs) for name, run in runs.items()},
        )


DD_PROIETTI = registry.register(DdProietti())
