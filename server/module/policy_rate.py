"""미국 정책금리 — 연준 목표 범위(DFEDTARU·DFEDTARL), 일간 실효금리(DFF), 실효금리 월평균(FEDFUNDS).

연준이 회의에서 정하는 것은 목표 범위다. FRED는 새 범위를 효력이 생긴 날(결정 다음 날)부터 일간 관측으로 싣는다.
FEDFUNDS는 한 달 동안의 실효금리 평균이라 다음 달 첫 영업일에 나온다 — 결정이 이 값에는 한두 달 늦게 보인다.

시리즈는 하나씩 읽는다. load_fred는 요청한 시리즈 가운데 하나라도 레이크에 없으면 KeyError를 내므로, 함께 읽으면 아직
수집되지 않은 목표 범위 때문에 FEDFUNDS까지 잃는다. 원천이 없거나 읽지 못하면 그 부분만 null·[]로 두고 missing에
시리즈 id를 적는다(화면은 늘 200). 원천 로드는 5분 단위 캐시이고, 계산(policy_rate_from)은 원천을 읽지 않는 순수 함수다.
캐시된 시리즈는 in-place로 고치지 않는다.
"""

import logging
import time
from functools import lru_cache

import pandas as pd
from qdata import api as qdata_api

logger = logging.getLogger(__name__)

UPPER = "DFEDTARU"  # 목표 범위 상단(일간, 2008-12-16~)
LOWER = "DFEDTARL"  # 목표 범위 하단(일간, 2008-12-16~)
DAILY = "DFF"  # 실효금리(일간)
MONTHLY = "FEDFUNDS"  # 실효금리 월평균 — 관측일은 평균을 낸 달의 1일
SERIES = (UPPER, LOWER, DAILY, MONTHLY)

HISTORY_YEARS = 5
# 주간 이력에서 실효금리를 그 날짜로 끌어올 수 있는 가장 오래된 관측. 원천에 빈 구간이 있어도 옛 값을 잇지 않는다.
_DAILY_TOLERANCE = pd.Timedelta(7, unit="D")


# ── 캐시된 로드 ──────────────────────────────────────────────────────────────


@lru_cache(maxsize=8)
def _fred_for_bucket(series: str, _bucket: int) -> pd.Series | None:
    """시리즈 하나. 레이크에 없으면 None이고 그 5분 동안은 다시 읽지 않는다. 다른 오류는 캐시하지 않고 그대로 올린다."""
    try:
        return qdata_api.load_fred([series])[series]
    except (KeyError, FileNotFoundError):
        return None


def _fred(series: str) -> pd.Series | None:
    return _fred_for_bucket(series, int(time.time() // 300))


def _read(series: str) -> pd.Series | None:
    """레이크의 시리즈. 없거나 읽지 못하면 None — 읽기 실패는 로그만 남긴다(다음 요청이 다시 읽는다)."""
    try:
        return _fred(series)
    except Exception:  # 연결 오류 등: 이 원천만 비우고 응답은 200으로 낸다
        logger.warning("policy-rate: FRED %s 읽기 실패", series, exc_info=True)
        return None


# ── 계산 ─────────────────────────────────────────────────────────────────────


def _day(ts: pd.Timestamp) -> str:
    return ts.strftime("%Y-%m-%d")


def _float(value) -> float | None:
    return None if pd.isna(value) else float(value)


def _clean(values: pd.Series | None) -> pd.Series | None:
    """빈 값을 버리고 날짜(ns)순으로, 같은 날은 마지막 관측만 둔 새 시리즈. 남는 관측이 없으면 None."""
    if values is None:
        return None
    clean = values.dropna()
    clean = clean.set_axis(pd.DatetimeIndex(pd.to_datetime(clean.index)).as_unit("ns")).sort_index()
    clean = clean[~clean.index.duplicated(keep="last")]
    return clean if len(clean) else None


def _target_frame(upper: pd.Series | None, lower: pd.Series | None) -> pd.DataFrame | None:
    """상단·하단이 함께 있는 날만 남긴 [lower, upper]. 둘 중 하나라도 없으면 None."""
    if upper is None or lower is None:
        return None
    frame = pd.concat({"lower": lower, "upper": upper}, axis=1).dropna()
    return frame if len(frame) else None


def _last_change(frame: pd.DataFrame) -> dict | None:
    """상단이 마지막으로 바뀐 날(새 범위가 효력을 가진 첫 관측일)과 폭(%p), 직전 범위. 바뀐 적이 없으면 None."""
    steps = frame["upper"].diff()
    changed = steps[steps.abs() > 1e-9]  # 첫 관측(NaN)은 바뀜이 아니다
    if changed.empty:
        return None
    position = frame.index.get_loc(changed.index[-1])
    before = frame.iloc[position - 1]
    return {
        "date": _day(changed.index[-1]),
        "delta": float(changed.iloc[-1]),
        "lower_before": float(before["lower"]),
        "upper_before": float(before["upper"]),
    }


def _target(frame: pd.DataFrame | None) -> dict | None:
    if frame is None:
        return None
    latest = frame.iloc[-1]
    return {
        "lower": float(latest["lower"]),
        "upper": float(latest["upper"]),
        "as_of": _day(frame.index[-1]),
        "last_change": _last_change(frame),
    }


def _effective(daily: pd.Series | None) -> dict | None:
    if daily is None:
        return None
    return {"value": float(daily.iloc[-1]), "date": _day(daily.index[-1])}


def _monthly(monthly: pd.Series | None) -> dict | None:
    if monthly is None:
        return None
    return {"value": float(monthly.iloc[-1]), "month": monthly.index[-1].strftime("%Y-%m")}


def _history(frame: pd.DataFrame | None, daily: pd.Series | None) -> list[dict]:
    """마지막 관측일에서 5년 전까지의 금요일마다 그날 기준 목표 범위와 실효금리, 그리고 마지막 관측일(금요일이 아니어도).

    값은 그날이나 그 전의 마지막 관측이다. 실효금리는 7일 넘게 지난 관측이나 DFF의 마지막 관측일 뒤로는 끌어오지 않는다
    (None) — 인상 뒤의 범위 옆에 인상 전 실효금리가 이어 그려지지 않게.
    """
    if frame is None:
        return []
    end = frame.index[-1]
    dates = pd.date_range(end - pd.DateOffset(years=HISTORY_YEARS), end, freq="W-FRI")
    if len(dates) == 0 or dates[-1] != end:
        dates = dates.append(pd.DatetimeIndex([end]))
    target = frame.reindex(frame.index.union(dates)).ffill().reindex(dates).dropna()
    if daily is None:
        effective = pd.Series(float("nan"), index=target.index)
    else:
        points = pd.DataFrame({"date": target.index})
        observed = pd.DataFrame({"date": daily.index, "effective": daily.to_numpy()})
        matched = pd.merge_asof(points, observed, on="date", tolerance=_DAILY_TOLERANCE)
        effective = matched["effective"].set_axis(target.index).mask(target.index > daily.index[-1])
    return [
        {
            "date": _day(date),
            "lower": float(row["lower"]),
            "upper": float(row["upper"]),
            "effective": _float(effective.loc[date]),
        }
        for date, row in target.iterrows()
    ]


def policy_rate_from(
    upper: pd.Series | None,
    lower: pd.Series | None,
    daily: pd.Series | None,
    monthly: pd.Series | None,
) -> dict:
    """원천 네 개(없으면 None)로 화면 응답을 만든다 — 원천을 읽지 않는 순수 계산.

    target: 목표 범위 {lower, upper, as_of, last_change}. last_change는 상단이 마지막으로 바뀐 날과 폭(delta, %p)과
    직전 범위이고, 바뀐 적이 없으면 None. 상단·하단 가운데 하나라도 없으면 target은 None.
    effective: DFF 마지막 관측 {value, date}. monthly: FEDFUNDS 마지막 관측 {value, month "YYYY-MM"(평균을 낸 달)}.
    history: 주간(금요일) 이력 {date, lower, upper, effective} — target이 없으면 [].
    missing: 값이 없는 시리즈 id(SERIES 순서) — 레이크에 없거나, 비었거나, 읽지 못한 것.
    """
    upper, lower, daily, monthly = (_clean(values) for values in (upper, lower, daily, monthly))
    missing = [
        series for series, values in zip(SERIES, (upper, lower, daily, monthly)) if values is None
    ]
    frame = _target_frame(upper, lower)
    return {
        "target": _target(frame),
        "effective": _effective(daily),
        "monthly": _monthly(monthly),
        "history": _history(frame, daily),
        "missing": missing,
    }


def unavailable() -> dict:
    """원천이 모두 없는 것과 같은 응답 — 계산이 실패했을 때 policy_rate가 500 대신 낸다."""
    return {
        "target": None,
        "effective": None,
        "monthly": None,
        "history": [],
        "missing": list(SERIES),
    }


def policy_rate() -> dict:
    """화면 API 응답. 원천을 하나씩 읽어 policy_rate_from에 넘긴다.

    읽기 실패는 _read가 그 원천만 비운다. 계산 자체가 실패하면(예상하지 못한 자료 모양) 로그를 남기고 원천이 모두 없는
    것과 같은 응답을 낸다 — 이 화면은 500을 내지 않고, 화면은 /regime/data의 FEDFUNDS로 물러난다.
    """
    sources = [_read(series) for series in SERIES]
    try:
        return policy_rate_from(*sources)
    except Exception:
        logger.exception("policy-rate: 응답 계산 실패")
        return unavailable()
