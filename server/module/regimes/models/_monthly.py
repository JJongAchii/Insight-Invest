"""월말 종가 표 — 월간 시장 모델이 공유한다."""

from __future__ import annotations

import pandas as pd

from module.regimes.pit.calendar import last_session_of_month
from module.regimes.pit.series import PitSeries

COLUMNS = ["ref_month", "close", "close_date", "available_at"]


def month_end_closes(series: PitSeries, region: str) -> pd.DataFrame:
    """월마다 마지막 관측(월말 종가)을 돌려준다. 진행 중인 달은 뺀다.

    완료된 달: 다음 달 관측이 있거나, 마지막 관측일이 그 달의 마지막 거래 세션 이상이다.
    달력이 그 해를 못 덮으면(None) 다음 달 관측이 있을 때만 완료로 본다.

    시장 종가는 ref_period마다 빈티지가 하나여야 한다. 둘 이상이면 ValueError다 — 마지막 빈티지를
    고르면 판정 시각(첫 빈티지의 available_at) 뒤에 나온 값을 그 판정에 쓰게 된다.
    """
    obs = series.obs.sort_values(["ref_period", "available_at"])
    repeated = obs["ref_period"].duplicated()
    if repeated.any():
        first = pd.Timestamp(obs.loc[repeated, "ref_period"].iloc[0]).date()
        raise ValueError(
            f"{series.series_id}: 시장 종가는 ref_period마다 빈티지 하나여야 한다 — "
            f"빈티지가 둘 이상인 ref_period {int(repeated.sum())}개(첫 {first})"
        )
    if obs.empty:
        return pd.DataFrame(columns=COLUMNS)
    month = obs["ref_period"].dt.to_period("M")
    last = obs.groupby(month, sort=True).tail(1)
    out = pd.DataFrame(
        {
            "ref_month": last["ref_period"].dt.to_period("M").to_numpy(),
            "close": last["value"].to_numpy(),
            "close_date": last["ref_period"].to_numpy(),
            "available_at": last["available_at"].to_numpy(),
        }
    ).reset_index(drop=True)
    final_month = out["ref_month"].iloc[-1]
    # 마지막 달만 미완일 수 있다 — 앞선 달은 다음 달 관측이 이미 있다.
    session = last_session_of_month(region, final_month)
    if session is None or pd.Timestamp(out["close_date"].iloc[-1]) < session:
        out = out.iloc[:-1].reset_index(drop=True)
    return out


EXCESS_COLUMNS = ["ref_month", "ret", "rf", "excess", "decision_date"]


def monthly_excess_returns(price: PitSeries, rf: PitSeries, region: str) -> pd.DataFrame:
    """월 수익·무위험 수익·초과수익. 월 m의 rf는 전월(m-1) 평균 금리 ÷ 1200이다.

    decision_date = m월 월말 종가의 available_at. 그 시각에 이미 공표된 전월 금리만 쓰고
    (같은 ref_period에 빈티지가 여럿이면 그 시각까지 나온 마지막), 없으면 행을 만들지 않는다.
    """
    closes = month_end_closes(price, region)
    if len(closes) < 2:
        return pd.DataFrame(columns=EXCESS_COLUMNS)
    rates = rf.obs.assign(rf_month=rf.obs["ref_period"].dt.to_period("M")).sort_values(
        ["rf_month", "available_at"]
    )
    by_month = {m: g for m, g in rates.groupby("rf_month", sort=False)}
    rows = []
    for prev, cur in zip(closes.index[:-1], closes.index[1:]):
        p, c = closes.loc[prev], closes.loc[cur]
        if c["ref_month"] != p["ref_month"] + 1:
            continue
        g = by_month.get(p["ref_month"])
        if g is None:
            continue
        known = g[g["available_at"] <= c["available_at"]]
        if known.empty:
            continue
        ret = float(c["close"] / p["close"] - 1.0)
        rf_m = float(known["value"].iloc[-1]) / 1200.0
        rows.append((c["ref_month"], ret, rf_m, ret - rf_m, c["available_at"]))
    return pd.DataFrame(rows, columns=EXCESS_COLUMNS)
