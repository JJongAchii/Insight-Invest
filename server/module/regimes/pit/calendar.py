"""공표시각 규칙과 거래소 달력."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from types import MappingProxyType
from typing import Literal, Mapping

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


# 지역 → (첫 해, 끝 해, 달 → 마지막 거래일) — 지금까지 요청한 해를 모두 덮는 달력 하나에서 뽑은 표
_MONTH_END_TABLES: dict[str, tuple[int, int, dict[pd.Period, pd.Timestamp]]] = {}


def month_last_sessions(
    region: Literal["KR", "US"], first_year: int, last_year: int
) -> Mapping[pd.Period, pd.Timestamp]:
    """first_year~last_year 달마다 마지막 거래일(월 Period → 자정 Timestamp, 읽기 전용).

    지역마다 지금까지 요청한 해를 모두 덮는 달력을 하나만 만들어 두고, 범위가 넓어질 때만 다시 만든다 — 여러 해의
    월말이 필요할 때 해마다 달력을 만드는 last_session_of_month보다 훨씬 싸다(XKRX 1990~2026: 13초 대 1초).
    거래일이 없는 달은 빠진다. 달력이 그 범위를 지원하지 않으면 ValueError다(exchange_calendars XKRX는
    1956~2050년).
    """
    known = _MONTH_END_TABLES.get(region)
    if known is None or not (known[0] <= first_year and last_year <= known[1]):
        lo = first_year if known is None else min(first_year, known[0])
        hi = last_year if known is None else max(last_year, known[1])
        known = (lo, hi, _month_ends(region, lo, hi))
        _MONTH_END_TABLES[region] = known
    table = known[2]
    return MappingProxyType(
        {month: day for month, day in table.items() if first_year <= month.year <= last_year}
    )


def _month_ends(region: str, first_year: int, last_year: int) -> dict[pd.Period, pd.Timestamp]:
    import exchange_calendars as xcals

    cal = xcals.get_calendar(
        _CALENDAR_NAMES[region], start=f"{first_year}-01-01", end=f"{last_year}-12-31"
    )
    sessions = pd.DatetimeIndex(cal.sessions)
    if sessions.tz is not None:
        sessions = sessions.tz_localize(None)
    last = pd.Series(sessions, index=sessions.to_period("M")).groupby(level=0).max()
    return {month: pd.Timestamp(day) for month, day in last.items()}
