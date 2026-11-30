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
    """
    obs = series.obs.sort_values(["ref_period", "available_at"]).drop_duplicates(
        "ref_period", keep="last"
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
