"""E3 신호 성적: Q4(시장) 모델을 Pagan–Sossounov 사후 약세장 연표에 견준다 (ADR-0041 E3, R37).

사건 = 같은 지역 지수의 월말 로그 종가에 ps_turning_points를 적용한 약세장(정점월 → 저점월). 같은 종류의
전환점이 이어지면(R17) 정점 묶음의 첫 정점, 저점 묶음의 첫 저점만 쓴다. 저점이 아직 없는 사건은
(정점, None)이고 그 창은 평가 표본의 마지막 달까지다(sample_end).

- 신호 에피소드 = 실시간 행 중 한 달에 risk-off 행이 하나라도 있는 달의 최대 연속 구간. 행이 없거나 risk-off
  행이 없는 달은 구간을 끊는다(R19). 일간 모델은 월로 모은다.
- 포착 = 에피소드가 [정점 − pre_months, 저점]에서 시작한 사건. 첫 시작월 − 정점월이 지연(개월, 음수 = 선행).
  같은 창에서 시작한 이후 에피소드는 "추가 신호"(extra_signals)로, 포착도 오경보도 아니다. 어느 창에서도
  시작하지 않은 에피소드는 오경보다 — 창 앞에서 시작해 창 안으로 이어진 에피소드도 그렇다. 창이 겹쳐 한
  에피소드가 둘에서 시작하면 앞선 사건에만 센다.
- 결과는 JSON으로 바로 쓴다(월은 "YYYY-MM" 문자열, 정의되지 않은 평균·중앙값은 None).
"""

from typing import Callable, Optional

import numpy as np
import pandas as pd

from module.regimes.models._monthly import month_end_closes
from module.regimes.models.chronology import ps_turning_points
from module.regimes.pit.series import PitSeries

NO_RECORD = "실시간 기록 없음"

Episode = tuple[pd.Period, pd.Period]
Event = tuple[pd.Period, Optional[pd.Period]]


def signal_episodes(
    realtime: pd.DataFrame, risk_off: str, scale_of: Callable[[str], str]
) -> list[Episode]:
    """risk-off 월의 연속 구간을 월 (시작, 끝)으로 돌려준다. ref_period 앞 7자(YYYY-MM)가 월이다."""
    if realtime.empty:
        return []
    months: set[pd.Period] = set()
    for ref, state in zip(realtime["ref_period"], realtime["state"]):
        if state is None or (isinstance(state, float) and np.isnan(state)):
            continue
        if scale_of(str(state)) == risk_off:
            months.add(pd.Period(str(ref)[:7], "M"))
    episodes: list[Episode] = []
    for month in sorted(months):
        if episodes and episodes[-1][1] + 1 == month:
            episodes[-1] = (episodes[-1][0], month)
        else:
            episodes.append((month, month))
    return episodes


def q4_events(region_price: PitSeries, region: str) -> list[Event]:
    """사후 약세장 (정점월, 저점월 | None) 목록. region은 월말 종가 판정(month_end_closes)에 쓰는 지역이다."""
    closes = month_end_closes(region_price, region)
    if len(closes) == 0:
        return []
    log_level = pd.Series(
        np.log(closes["close"].to_numpy(dtype="float64")),
        index=pd.PeriodIndex(closes["ref_month"], freq="M"),
    )
    events: list[Event] = []
    peak: Optional[pd.Period] = None
    for kind, month in ps_turning_points(log_level):
        if kind == "peak":
            if peak is None:  # 정점 묶음의 첫 정점만
                peak = month
        elif peak is not None:  # 저점 묶음의 첫 저점이 사건을 닫는다. 앞선 저점은 무시
            events.append((peak, month))
            peak = None
    if peak is not None:
        events.append((peak, None))
    return events


def score_signals(
    episodes: list[Episode],
    events: list[Event],
    pre_months: int,
    sample_end: Optional[pd.Period] = None,
) -> dict:
    """포착·놓침·오경보·지연. 저점이 None인 사건이 있으면 sample_end(평가 표본 마지막 달)가 필요하다."""
    windows = []
    for peak, trough in events:
        if trough is None:
            if sample_end is None:
                raise ValueError("저점이 없는 사건은 sample_end(평가 표본 마지막 달)가 필요하다")
            trough = sample_end
        windows.append((peak - pre_months, trough))

    starts: list[list[pd.Period]] = [[] for _ in events]
    false_alarms = 0
    for start, _ in episodes:
        for i, (lo, hi) in enumerate(windows):
            if lo <= start <= hi:  # 겹치면 앞선 사건에만
                starts[i].append(start)
                break
        else:
            false_alarms += 1

    per_event = []
    delays: list[int] = []
    extra = 0
    for (peak, trough), hit in zip(events, starts):
        first = min(hit) if hit else None
        delay = (first - peak).n if first is not None else None
        if delay is not None:
            delays.append(delay)
        extra += max(len(hit) - 1, 0)
        per_event.append(
            {
                "peak": str(peak),
                "trough": None if trough is None else str(trough),
                "caught": first is not None,
                "first_signal": None if first is None else str(first),
                "delay": delay,
            }
        )
    caught = len(delays)
    return {
        "n_events": len(events),
        "caught": caught,
        "missed": len(events) - caught,
        "false_alarms": false_alarms,
        "extra_signals": extra,
        "delays": delays,
        "mean_delay": float(np.mean(delays)) if delays else None,
        "median_delay": float(np.median(delays)) if delays else None,
        "per_event": per_event,
    }


def badge_text(result: dict) -> str:
    if result["n_events"] == 0:
        return NO_RECORD
    mean = result["mean_delay"]
    delay = "평균 지연 없음" if mean is None else f"평균 지연 {mean:.1f}개월"
    return f"약세장 {result['caught']}/{result['n_events']} 포착 · 오경보 {result['false_alarms']} · {delay}"
