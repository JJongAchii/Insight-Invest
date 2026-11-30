"""공표시각 규칙과 거래소 달력."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Literal

import pandas as pd

_CALENDAR_NAMES = {"KR": "XKRX", "US": "XNYS"}


def kr_close_available(dates: pd.DatetimeIndex) -> pd.DatetimeIndex:
    return pd.DatetimeIndex(dates) + pd.offsets.Hour(18)


def us_close_available(dates: pd.DatetimeIndex) -> pd.DatetimeIndex:
    return pd.DatetimeIndex(dates) + pd.offsets.Hour(31)


def fred_daily_available(dates: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """FRED 일간(미국 날짜 d) — d + 2일 07:00 KST."""
    return pd.DatetimeIndex(dates) + pd.offsets.Day(2) + pd.offsets.Hour(7)


@dataclass(frozen=True)
class MonthlyLag:
    day: int

    def __post_init__(self) -> None:
        if not 1 <= self.day <= 28:
            raise ValueError(f"MonthlyLag.day는 1~28이어야 한다: {self.day}")

    def available(self, ref_months: pd.DatetimeIndex) -> pd.DatetimeIndex:
        """참조월 다음 달 day일 00:00."""
        starts = pd.DatetimeIndex(ref_months).to_period("M").to_timestamp()
        return starts + pd.DateOffset(months=1) + pd.offsets.Day(self.day - 1)


@lru_cache(maxsize=None)
def _calendar(region: str, year: int):
    import exchange_calendars as xcals

    return xcals.get_calendar(_CALENDAR_NAMES[region], start=f"{year}-01-01", end=f"{year}-12-31")


def last_session_of_month(region: Literal["KR", "US"], month: pd.Period) -> pd.Timestamp | None:
    """월의 마지막 거래일. 달력이 그 해를 지원하지 않으면 None."""
    try:
        cal = _calendar(region, month.year)
        sessions = cal.sessions[
            (cal.sessions >= month.start_time) & (cal.sessions <= month.end_time.normalize())
        ]
    except ValueError:
        return None
    if len(sessions) == 0:
        return None
    return pd.Timestamp(sessions[-1]).tz_localize(None)
