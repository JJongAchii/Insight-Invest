"""미국 정책금리(/regime/policy-rate) — 목표 범위가 레이크에 없을 때와 있을 때, 인상·인하, 바뀜 없음, DFF만 없음, 5분 캐시.

가짜 로더는 qdata load_fred처럼 요청한 시리즈 가운데 하나라도 없으면 KeyError를 낸다. 값과 날짜는 모두 가상이다.
"""

import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers import regime as regime_router
from module import policy_rate

END = "2030-11-20"  # 수요일 — 목표 범위의 마지막 관측일
HIKE_DAY = "2030-11-14"  # 목요일 — 새 범위가 효력을 가진 첫날(결정 다음 날)
DFF_END = "2030-11-18"  # 월요일 — 실효금리는 목표 범위보다 늦게 나온다


def _steps(changes: dict[str, float], end: str = END) -> pd.Series:
    """효력일 → 값의 계단을 일간(주말 포함) 시리즈로 — FRED DFEDTARU·DFEDTARL처럼."""
    start = pd.Timestamp(min(changes))
    values = pd.Series(list(changes.values()), index=pd.to_datetime(list(changes)), dtype="float64")
    return values.reindex(pd.date_range(start, end, freq="D")).ffill().rename_axis("date")


def _range(upper_changes: dict[str, float], end: str = END) -> dict[str, pd.Series]:
    """상단 계단과 그보다 0.25%p 낮은 하단."""
    upper = _steps(upper_changes, end)
    return {"DFEDTARU": upper, "DFEDTARL": upper - 0.25}


def _dff(lower: pd.Series, end: str = DFF_END) -> pd.Series:
    """실효금리 — 하단보다 0.08%p 높게, 목표 범위보다 이틀 늦게 끝난다."""
    return (lower.loc[:end] + 0.08).round(2)


FEDFUNDS = pd.Series(
    [2.57, 2.58, 2.58],
    index=pd.to_datetime(["2030-08-01", "2030-09-01", "2030-10-01"]),
    dtype="float64",
)

HIKE = _range({"2024-01-01": 2.5, "2027-06-17": 2.75, HIKE_DAY: 3.0})
CUT = _range({"2024-01-01": 3.25, "2027-06-17": 3.0, HIKE_DAY: 2.75})


def _lake(
    target: dict[str, pd.Series] | None = HIKE, dff: bool = True, fedfunds: bool = True
) -> dict:
    series = dict(target or {})
    if target is not None and dff:
        series["DFF"] = _dff(target["DFEDTARL"])
    if fedfunds:
        series["FEDFUNDS"] = FEDFUNDS
    return series


class FakeLake:
    """qdata load_fred 대역 — 없는 시리즈는 KeyError, fail에 든 시리즈는 연결 오류(OSError)."""

    def __init__(self, series: dict[str, pd.Series], fail: set[str] | None = None):
        self.series = series
        self.fail = set(fail or ())
        self.calls: list[str] = []

    def __call__(self, names: list[str], start=None, end=None) -> pd.DataFrame:
        self.calls.extend(names)
        for name in names:
            if name in self.fail:
                raise OSError(f"mirror unavailable: {name}")
        missing = set(names) - set(self.series)
        if missing:
            raise KeyError(f"레이크에 없는 FRED 시리즈: {sorted(missing)}")
        return pd.concat({name: self.series[name] for name in names}, axis=1)


@pytest.fixture(autouse=True)
def clear_cache():
    policy_rate._fred_for_bucket.cache_clear()
    yield
    policy_rate._fred_for_bucket.cache_clear()


def _use(monkeypatch, lake: FakeLake) -> FakeLake:
    monkeypatch.setattr(policy_rate.qdata_api, "load_fred", lake)
    return lake


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(regime_router.router)
    return TestClient(app)


# ── 두 상태: 목표 범위가 레이크에 없을 때(quant-data PR #85 이전)와 있을 때 ─────────────────


def test_before_the_target_series_exist_the_api_answers_the_monthly_average(monkeypatch):
    _use(monkeypatch, FakeLake(_lake(target=None)))
    response = _client().get("/regime/policy-rate")
    assert response.status_code == 200
    assert response.json() == {
        "target": None,
        "effective": None,
        "monthly": {"value": 2.58, "month": "2030-10"},  # 관측일 2030-10-01 = 10월 평균
        "history": [],
        "missing": ["DFEDTARU", "DFEDTARL", "DFF"],
    }


def test_after_the_target_series_exist_the_api_answers_the_range(monkeypatch):
    _use(monkeypatch, FakeLake(_lake()))
    response = _client().get("/regime/policy-rate")
    assert response.status_code == 200
    body = response.json()
    assert body["target"] == {
        "lower": 2.75,
        "upper": 3.0,
        "as_of": END,
        "last_change": {"date": HIKE_DAY, "delta": 0.25, "lower_before": 2.5, "upper_before": 2.75},
    }
    assert body["effective"] == {"value": 2.83, "date": DFF_END}
    assert body["monthly"] == {"value": 2.58, "month": "2030-10"}
    assert body["missing"] == []
    assert body["history"][-1] == {"date": END, "lower": 2.75, "upper": 3.0, "effective": None}


def test_only_one_limit_present_is_no_target(monkeypatch):
    series = _lake()
    del series["DFEDTARL"]
    _use(monkeypatch, FakeLake(series))
    body = policy_rate.policy_rate()
    assert body["target"] is None and body["history"] == []
    assert body["missing"] == ["DFEDTARL"]
    assert body["effective"] == {"value": 2.83, "date": DFF_END}


# ── 마지막 바뀜: 인상·인하·바뀜 없음 ──────────────────────────────────────────


def test_hike_reports_the_latest_change_not_the_first():
    body = policy_rate.policy_rate_from(HIKE["DFEDTARU"], HIKE["DFEDTARL"], None, None)
    change = body["target"]["last_change"]
    assert change == {"date": HIKE_DAY, "delta": 0.25, "lower_before": 2.5, "upper_before": 2.75}


def test_cut_has_a_negative_delta_and_the_range_before():
    body = policy_rate.policy_rate_from(CUT["DFEDTARU"], CUT["DFEDTARL"], None, FEDFUNDS)
    assert (body["target"]["lower"], body["target"]["upper"]) == (2.5, 2.75)
    assert body["target"]["last_change"] == {
        "date": HIKE_DAY,
        "delta": -0.25,
        "lower_before": 2.75,
        "upper_before": 3.0,
    }


def test_a_range_that_never_changed_has_no_last_change():
    flat = _range({"2024-01-01": 2.75})
    body = policy_rate.policy_rate_from(flat["DFEDTARU"], flat["DFEDTARL"], None, None)
    assert body["target"]["last_change"] is None
    assert body["target"]["as_of"] == END
    assert {(p["lower"], p["upper"]) for p in body["history"]} == {(2.5, 2.75)}


def test_no_change_in_the_five_year_window_still_names_the_older_change():
    old = _range({"2020-01-01": 1.0, "2021-03-04": 1.25})
    body = policy_rate.policy_rate_from(old["DFEDTARU"], old["DFEDTARL"], None, None)
    assert body["target"]["last_change"] == {
        "date": "2021-03-04",
        "delta": 0.25,
        "lower_before": 0.75,
        "upper_before": 1.0,
    }
    history = body["history"]
    assert history[0]["date"] > "2025-11-20"  # 창은 마지막 관측일에서 5년 — 바뀐 날은 창 밖이다
    assert {(p["lower"], p["upper"]) for p in history} == {(1.0, 1.25)}


# ── 주간 이력 ────────────────────────────────────────────────────────────────


def test_history_is_five_years_of_fridays_and_the_last_observation():
    body = policy_rate.policy_rate_from(
        HIKE["DFEDTARU"], HIKE["DFEDTARL"], _dff(HIKE["DFEDTARL"]), FEDFUNDS
    )
    dates = pd.to_datetime([p["date"] for p in body["history"]])
    assert dates[0] == pd.Timestamp("2025-11-21")  # 2025-11-20(목) 뒤 첫 금요일
    assert (dates[:-1].dayofweek == 4).all()
    assert (dates[1:-1] - dates[:-2] == pd.Timedelta(7, unit="D")).all()
    assert dates[-1] == pd.Timestamp(END) and dates[-2] == pd.Timestamp("2030-11-15")
    assert len(dates) == 262
    by_date = {p["date"]: p for p in body["history"]}
    # 금요일 값은 그날 기준이다: 목요일 인상은 다음 날(금요일) 점부터 보인다
    assert by_date["2030-11-08"] == {
        "date": "2030-11-08",
        "lower": 2.5,
        "upper": 2.75,
        "effective": 2.58,
    }
    assert by_date["2030-11-15"] == {
        "date": "2030-11-15",
        "lower": 2.75,
        "upper": 3.0,
        "effective": 2.83,
    }
    # DFF의 마지막 관측(11-18) 뒤로는 실효금리를 끌어오지 않는다 — 인상 뒤 범위 옆에 옛 값이 이어지지 않게
    assert by_date[END]["effective"] is None


def test_history_does_not_bridge_a_gap_in_the_effective_rate():
    dff = _dff(HIKE["DFEDTARL"])
    gap = dff.drop(dff.loc["2030-06-01":"2030-06-30"].index)
    body = policy_rate.policy_rate_from(HIKE["DFEDTARU"], HIKE["DFEDTARL"], gap, None)
    by_date = {p["date"]: p for p in body["history"]}
    assert by_date["2030-05-31"]["effective"] == 2.58
    assert by_date["2030-06-14"]["effective"] is None  # 마지막 관측(05-31)에서 7일 넘게 지났다
    assert by_date["2030-07-05"]["effective"] == 2.58


def test_dff_missing_alone_keeps_the_range_and_empties_the_effective_rate(monkeypatch):
    _use(monkeypatch, FakeLake(_lake(dff=False)))
    body = _client().get("/regime/policy-rate").json()
    assert body["missing"] == ["DFF"]
    assert body["effective"] is None
    assert body["target"]["upper"] == 3.0
    assert body["monthly"]["month"] == "2030-10"
    assert len(body["history"]) == 262
    assert all(point["effective"] is None for point in body["history"])


def test_empty_series_count_as_missing():
    empty = pd.Series(dtype="float64", index=pd.DatetimeIndex([], name="date"))
    body = policy_rate.policy_rate_from(HIKE["DFEDTARU"], HIKE["DFEDTARL"], empty, empty.copy())
    assert body["missing"] == ["DFF", "FEDFUNDS"]
    assert body["effective"] is None and body["monthly"] is None


# ── 실패는 200으로 ───────────────────────────────────────────────────────────


def test_failed_reads_degrade_to_missing_with_http_200(monkeypatch):
    _use(monkeypatch, FakeLake(_lake(), fail=set(policy_rate.SERIES)))
    response = _client().get("/regime/policy-rate")
    assert response.status_code == 200
    assert response.json() == policy_rate.unavailable()


def test_a_computation_failure_is_logged_and_answered_empty(monkeypatch, caplog):
    _use(monkeypatch, FakeLake(_lake()))

    def broken(*args):
        raise ValueError("unexpected shape")

    monkeypatch.setattr(policy_rate, "policy_rate_from", broken)
    response = _client().get("/regime/policy-rate")
    assert response.status_code == 200
    assert response.json() == policy_rate.unavailable()
    assert "응답 계산 실패" in caplog.text


# ── 5분 캐시 ─────────────────────────────────────────────────────────────────


def test_cache_holds_present_and_absent_series_for_five_minutes(monkeypatch):
    clock = [600.0]
    monkeypatch.setattr(policy_rate.time, "time", lambda: clock[0])
    lake = _use(monkeypatch, FakeLake(_lake(target=None)))
    first = policy_rate.policy_rate()
    assert sorted(lake.calls) == sorted(policy_rate.SERIES)
    clock[0] = 899.0
    assert policy_rate.policy_rate() == first
    assert len(lake.calls) == 4  # 없는 시리즈도 이 5분 동안은 다시 읽지 않는다
    # 다음 5분: 밤사이 수집된 목표 범위가 보인다
    lake.series.update(HIKE)
    lake.series["DFF"] = _dff(HIKE["DFEDTARL"])
    clock[0] = 900.0
    later = policy_rate.policy_rate()
    assert len(lake.calls) == 8
    assert later["missing"] == [] and later["target"]["upper"] == 3.0


def test_a_failed_read_is_not_cached(monkeypatch):
    clock = [600.0]
    monkeypatch.setattr(policy_rate.time, "time", lambda: clock[0])
    lake = _use(monkeypatch, FakeLake(_lake(), fail={"DFF"}))
    assert policy_rate.policy_rate()["missing"] == ["DFF"]
    lake.fail.clear()
    again = policy_rate.policy_rate()  # 같은 5분 안이어도 실패한 시리즈는 다시 읽는다
    assert again["missing"] == [] and again["effective"] == {"value": 2.83, "date": DFF_END}
    assert lake.calls.count("DFF") == 2
    assert lake.calls.count("DFEDTARU") == 1
