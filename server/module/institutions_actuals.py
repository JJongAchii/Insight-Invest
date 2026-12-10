"""Each institutional forecast against our own data (spec 2026-12-10 §2).

The latest observation of a forecast's variable comes from the quant-data lake through qdata.api,
cached in five-minute buckets as module.regime caches FRED. One check per forecast is computed at
request time: while the period runs, where the latest value sits against the forecast range and how
far it is from the nearer end; once the period is over, the value at its end and where it landed.
A source that cannot be read degrades to kind "none" and state "no_data", so the screens say the
value is not in our data and the API still answers.
"""

import calendar
import logging
import re
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
from qdata import api as qdata_api

from module.institutions_views import VARIABLES

logger = logging.getLogger(__name__)

KST = ZoneInfo("Asia/Seoul")
BUCKET_SECONDS = 300
# Enough history for the two-year chart, year-over-year rates and periods that ended a while ago.
HISTORY_YEARS = 4
CHART_YEARS = 2
# A last observation more than this many days before the period's end is not its actual value.
STALE_DAYS = 5
UNITS = {variable.id: variable.units[0] for variable in VARIABLES}
PERIOD = re.compile(r"^(20\d{2})(?:-(Q[1-4]|H[12]))?$")
PART_END_MONTH = {"Q1": 3, "Q2": 6, "Q3": 9, "Q4": 12, "H1": 6, "H2": 12}
MAX_WORKERS = 4


def _start() -> str:
    return f"{date.today().year - HISTORY_YEARS}-01-01"


def _sp500() -> pd.Series:
    frame = qdata_api.load_prices(["^GSPC"], start=_start(), fields=("adj_close",))
    return frame["adj_close"]["^GSPC"]


def _kospi() -> pd.Series:
    frame = qdata_api.load_krx_index_prices(start=_start(), codes=["1001"])
    return pd.Series(frame["close"].to_numpy(), index=pd.to_datetime(frame["date"]))


def _fred(series: str) -> pd.Series:
    return qdata_api.load_fred([series], start=_start())[series]


def _usdkrw() -> pd.Series:
    # The source module.regime._ecos() reads for the won, without the other ECOS series.
    return qdata_api.load_ecos(["usdkrw"], start=_start())["usdkrw"]


def _year_over_year(series: pd.Series, freq: str, lag: int) -> pd.Series:
    """Percent change from the same month or quarter a year before. Periods are matched by date,
    not by position, so a missing observation leaves a gap instead of comparing the wrong ones."""
    values = series.dropna()
    current = pd.Series(values.to_numpy(), index=pd.PeriodIndex(values.index, freq=freq))
    current = current[~current.index.duplicated(keep="last")]
    prior = pd.Series(current.to_numpy(), index=current.index + lag)
    change = ((current / prior.reindex(current.index) - 1) * 100).dropna()
    return pd.Series(change.to_numpy(), index=change.index.to_timestamp())


@dataclass(frozen=True)
class Source:
    # "level": the forecast names the value itself. "macro": a growth or inflation rate whose
    # basis (Q4 over Q4, year average) our monthly or quarterly rate does not match: shown, not
    # judged.
    kind: str
    label: str
    load: Callable[[], pd.Series]


SOURCES: dict[str, Source] = {
    "sp500_level": Source("level", "S&P 500 지수(^GSPC)", _sp500),
    "kospi": Source("level", "KRX 코스피 지수", _kospi),
    "us_10y": Source("level", "FRED DGS10", lambda: _fred("DGS10")),
    "eurusd": Source("level", "FRED DEXUSEU", lambda: _fred("DEXUSEU")),
    "usdjpy": Source("level", "FRED DEXJPUS", lambda: _fred("DEXJPUS")),
    "usdkrw": Source("level", "한국은행 ECOS 원/달러", _usdkrw),
    # The upper end of the target range. Until quant-data collects DFEDTARU the read fails and the
    # forecast shows as not in our data.
    "fed_funds_upper": Source("level", "FRED DFEDTARU", lambda: _fred("DFEDTARU")),
    "us_cpi": Source("macro", "FRED CPIAUCSL", lambda: _year_over_year(_fred("CPIAUCSL"), "M", 12)),
    "us_real_gdp": Source("macro", "FRED GDPC1", lambda: _year_over_year(_fred("GDPC1"), "Q", 4)),
}


def _clean(raw: pd.Series) -> pd.Series:
    """Float values on midnight dates, oldest first, one a day. The source frame is not touched."""
    values = pd.Series(
        pd.to_numeric(raw, errors="coerce").to_numpy(dtype=float),
        index=pd.to_datetime(raw.index).normalize(),
    )
    values = values.dropna().sort_index()
    return values[~values.index.duplicated(keep="last")]


@lru_cache(maxsize=32)
def _series_for_bucket(variable: str, _bucket: int) -> pd.Series | None:
    """One read per variable and five-minute bucket. A failure is kept for the bucket too, so a
    missing series is not read again on every request; the next bucket tries again."""
    source = SOURCES[variable]
    try:
        values = _clean(source.load())
    # Any read failure (a series the lake lacks, a mirror that does not answer, a changed schema)
    # leaves the forecast without our value; the institutions screens must still open (§2.3).
    except Exception as exc:
        logger.warning(
            "institutions actuals: %s unavailable (%s: %s)", variable, type(exc).__name__, exc
        )
        return None
    return values if len(values) else None


def series(variable: str) -> pd.Series | None:
    """Observations of a level variable, or a macro variable's year-over-year rate, oldest first.
    Never modify the returned Series in place: it is the cached object."""
    if variable not in SOURCES:
        return None
    return _series_for_bucket(variable, int(time.time() // BUCKET_SECONDS))


@dataclass(frozen=True)
class Actual:
    variable: str | None
    kind: str  # "level", "macro" or "none"
    source: str | None
    unit: str | None
    observed: pd.Series | None

    @classmethod
    def missing(cls, variable: str | None) -> "Actual":
        """No value of ours: no source, a source that cannot be read, or nothing to compare."""
        return cls(variable, "none", None, UNITS.get(variable) if variable else None, None)


def load(variable: str | None) -> Actual:
    source = SOURCES.get(variable) if variable else None
    observed = series(variable) if source else None
    if source is None or observed is None:
        return Actual.missing(variable)
    return Actual(variable, source.kind, source.label, UNITS.get(variable), observed)


def kst_today() -> date:
    return datetime.now(KST).date()


def period_end(period: str | None) -> date | None:
    """The last day of a forecast period: 2026 → 12-31, 2027-Q2 and 2027-H1 → 06-30."""
    match = PERIOD.fullmatch(str(period or ""))
    if not match:
        return None
    year = int(match[1])
    month = PART_END_MONTH.get(match[2], 12)
    return date(year, month, calendar.monthrange(year, month)[1])


def weekdays_between(start: date, end: date) -> int:
    """Weekdays after `start` up to and including `end`. Holidays count: an approximation the
    screens call 평일, not 거래일."""
    if end <= start:
        return 0
    return int(np.busday_count(start + timedelta(days=1), end + timedelta(days=1)))


def _point(values: pd.Series) -> dict:
    return {"value": round(float(values.iloc[-1]), 4), "date": values.index[-1].date().isoformat()}


def _position(value: float, low: float, high: float) -> str:
    return "below" if value < low else "above" if value > high else "within"


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 4)


def check(forecast: dict, actual: Actual, *, today: date) -> dict:
    """Where one forecast stands against our data (§2.2).

    open: the period runs; distance is the change from the latest value to the nearer end of
    the range ("하단까지 +7.5%"). ended: the value at the period's end; distance is how far it
    landed from the nearer end ("범위 아래(−5.0%)"). Rates (unit pct) measure in points.
    awaiting: the period is over but its end value is not in our data yet. basis_differs: an
    average or a rolling window is not compared with one day's value. observed_only: a growth or
    inflation rate, shown beside the forecast but not judged. no_data: not in our data."""
    end = period_end(forecast.get("period"))
    result = {
        "state": "no_data",
        "position": None,
        "distance": None,
        "distance_unit": None,
        "period_end": end.isoformat() if end else None,
        "weekdays_left": None,
        "actual": None,
    }
    observed = actual.observed
    if actual.kind == "none" or observed is None or forecast.get("unit") != actual.unit:
        return result
    latest = _point(observed)
    if actual.kind == "macro":
        return {**result, "state": "observed_only", "actual": latest}
    if forecast.get("basis") != "year_end" or end is None:
        return {**result, "state": "basis_differs", "actual": latest}

    value_high = forecast.get("value_high")
    low, high = sorted(
        (float(forecast["value"]), float(forecast["value"] if value_high is None else value_high))
    )
    rate = actual.unit == "pct"
    level = {**result, "distance_unit": "pp" if rate else "pct"}
    if today <= end:
        value = latest["value"]
        position = _position(value, low, high)
        target = low if position == "below" else high
        distance = None
        if position != "within":
            distance = target - value if rate else (target / value - 1) * 100 if value else None
        return {
            **level,
            "state": "open",
            "position": position,
            "distance": _round(distance),
            "weekdays_left": weekdays_between(today, end),
            "actual": latest,
        }

    through_end = observed.loc[: pd.Timestamp(end)]
    if through_end.empty:
        return {**result, "state": "awaiting"}
    last_day = through_end.index[-1].date()
    # The end value is settled once it is observed on the end date itself, or once a later
    # observation shows the lake has moved past it without a hole longer than STALE_DAYS.
    settled = last_day == end or observed.index[-1].date() > end
    if not settled or (end - last_day).days > STALE_DAYS:
        return {**result, "state": "awaiting"}
    final = _point(through_end)
    value = final["value"]
    position = _position(value, low, high)
    edge = low if position == "below" else high
    error = None
    if position != "within":
        error = value - edge if rate else (value / edge - 1) * 100 if edge else None
    return {
        **level,
        "state": "ended",
        "position": position,
        "distance": _round(error),
        "actual": final,
    }


def _weekly(observed: pd.Series) -> list[dict]:
    """The last two years, one point per week: each week's last observation, so the final point is
    the latest value on its own date rather than on a Friday still to come."""
    window = observed.loc[observed.index[-1] - pd.DateOffset(years=CHART_YEARS) :]
    weekly = window.groupby(window.index.to_period("W-FRI")).tail(1)
    return [
        {"date": day.date().isoformat(), "value": round(float(value), 4)}
        for day, value in weekly.items()
    ]


def payload(actual: Actual) -> dict:
    """The forecast screen's top-level `actual`: the latest value and, for a level variable, the
    weekly line of the last two years."""
    observed = actual.observed
    return {
        "variable": actual.variable,
        "kind": actual.kind,
        "source": actual.source,
        "unit": actual.unit,
        "latest": _point(observed) if observed is not None else None,
        "series": _weekly(observed) if observed is not None and actual.kind == "level" else [],
    }


def attach(forecasts: list[dict], *, today: date | None = None) -> list[dict]:
    """The forecasts with a `check` each. Every variable is read once, the reads side by side."""
    if not forecasts:
        return []
    today = today or kst_today()
    variables = sorted({forecast.get("variable") or "" for forecast in forecasts})
    with ThreadPoolExecutor(max_workers=min(MAX_WORKERS, len(variables))) as pool:
        loaded = dict(zip(variables, pool.map(load, variables)))
    return [
        {**forecast, "check": check(forecast, loaded[forecast.get("variable") or ""], today=today)}
        for forecast in forecasts
    ]
