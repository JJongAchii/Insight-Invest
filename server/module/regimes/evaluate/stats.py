"""E1 국면 통계: 시간 비중, 평균 지속기간, 연간 전환 횟수, 전이행렬, RCM (ADR-0039 E1).

실시간 행만 받는다(E0.1). 월간은 인접한 달(m → m+1) 쌍만 전환·지속기간으로 세고, 빠진 달은
지속을 끊고 전환을 만들지 않는다(R19). 일간은 연속한 행을 그대로 이은 한 판정일 단위다.
"""

from typing import Optional, Sequence

import pandas as pd


def _month_index(ref_period: str) -> int:
    year, month = ref_period.split("-")[:2]
    return int(year) * 12 + int(month) - 1


def _empty() -> dict:
    return {
        "time_share": None,
        "mean_duration": None,
        "duration_unit": None,
        "transitions_per_year": None,
        "transition_matrix": None,
        "rcm": None,
        "n": 0,
        "start": None,
        "end": None,
        "note": None,
    }


def _rcm(prob: Optional[pd.Series]) -> Optional[float]:
    if prob is None:
        return None
    p = pd.to_numeric(prob, errors="coerce").dropna()
    if p.empty:
        return None
    return float(400.0 * (p * (1.0 - p)).mean())


def state_stats(
    realtime: pd.DataFrame,
    cadence: str,
    prob: Optional[pd.Series] = None,
    states: Optional[Sequence[str]] = None,
) -> dict:
    if cadence not in ("daily", "monthly"):
        raise ValueError(f"cadence must be daily or monthly, got {cadence!r}")
    unit = "days" if cadence == "daily" else "months"
    out = _empty()
    out["duration_unit"] = unit
    if realtime is None or len(realtime) == 0:
        return out
    out["rcm"] = _rcm(prob)

    df = realtime.sort_values("ref_period", kind="stable")
    df = df.drop_duplicates("ref_period", keep="last")
    periods = [str(p) for p in df["ref_period"]]
    obs = [str(s) for s in df["state"]]
    n = len(obs)

    if cadence == "monthly":
        idx = [_month_index(p) for p in periods]
        adjacent = [idx[i + 1] - idx[i] == 1 for i in range(n - 1)]
        years = (idx[-1] - idx[0] + 1) / 12.0
    else:
        adjacent = [True] * (n - 1)
        span_days = (pd.Timestamp(periods[-1]) - pd.Timestamp(periods[0])).days + 1
        years = span_days / 365.25

    observed = set(obs)
    order = list(dict.fromkeys([*(str(s) for s in (states or ())), *obs]))
    counts = {s: obs.count(s) for s in order}

    spells = {s: [] for s in order}
    run = 1
    changes = 0
    pair_counts = {s: {t: 0 for t in order} for s in order}
    for i in range(n - 1):
        if adjacent[i]:
            pair_counts[obs[i]][obs[i + 1]] += 1
            if obs[i] != obs[i + 1]:
                changes += 1
        if adjacent[i] and obs[i] == obs[i + 1]:
            run += 1
        else:
            spells[obs[i]].append(run)
            run = 1
    spells[obs[-1]].append(run)

    matrix = {}
    for s in order:
        total = sum(pair_counts[s].values())
        matrix[s] = {
            t: (pair_counts[s][t] / total if total and t in observed else None) for t in order
        }

    out.update(
        time_share={s: 100.0 * counts[s] / n for s in order},
        mean_duration={s: (sum(spells[s]) / len(spells[s]) if spells[s] else None) for s in order},
        transitions_per_year=float(changes / years) if years > 0 else None,
        transition_matrix=matrix,
        n=int(n),
        start=periods[0],
        end=periods[-1],
        note="single_state" if len(observed) < 2 else None,
    )
    return out
