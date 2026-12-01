import dataclasses

import pandas as pd
import pytest

from module.regimes import registry
from module.regimes.engine import ModelOutput
from module.regimes.pit.calendar import MonthlyLag, kr_close_available, us_close_available
from module.regimes.pit.series import PitSeries, single_vintage_obs
from module.regimes.spec import InputSpec
from module.regimes.store import INDICATOR_COLUMNS, TIMELINE_COLUMNS
from module.regimes.testing import as_market_series, run_model, synthetic_daily_prices


def _lagged_cpi():
    ref = pd.date_range("2024-01-01", periods=4, freq="MS")
    obs = pd.DataFrame(
        {
            "ref_period": ref,
            "available_at": MonthlyLag(day=20).available(ref),
            "value": [1.0, 2.0, 3.0, 4.0],
            "quality": "lag_rule",
        }
    )
    return PitSeries("cpi", obs)


def test_availability_rules():
    d = pd.DatetimeIndex(["2024-08-02"])
    assert kr_close_available(d)[0] == pd.Timestamp("2024-08-02 18:00")
    assert us_close_available(d)[0] == pd.Timestamp("2024-08-03 07:00")
    assert MonthlyLag(day=20).available(pd.DatetimeIndex(["2024-07-01"]))[0] == pd.Timestamp(
        "2024-08-20"
    )


_XC = pytest.mark.filterwarnings("ignore:.*generic. unit:DeprecationWarning:exchange_calendars")


@_XC
def test_last_session_of_month_uses_exchange_calendars():
    from module.regimes.pit.calendar import last_session_of_month

    assert last_session_of_month("KR", pd.Period("2025-12", "M")) == pd.Timestamp(
        "2025-12-30"
    )  # KRX 연말 휴장
    assert last_session_of_month("US", pd.Period("2026-11", "M")) == pd.Timestamp("2026-11-30")


def test_asof_never_returns_values_published_after_d():
    s = _lagged_cpi()
    assert list(s.asof(pd.Timestamp("2024-03-19 23:59")).values) == [
        1.0
    ]  # 1월분은 2월 20일, 2월분은 3월 20일
    assert list(s.asof(pd.Timestamp("2024-03-20")).values) == [1.0, 2.0]


def test_asof_picks_latest_vintage_per_ref_period():
    obs = pd.DataFrame(
        {
            "ref_period": pd.to_datetime(["2024-01-01", "2024-01-01"]),
            "available_at": pd.to_datetime(["2024-02-20", "2024-03-20"]),
            "value": [1.0, 1.5],
            "quality": "vintage",
        }
    )
    s = PitSeries("x", obs)
    assert s.asof(pd.Timestamp("2024-03-01")).iloc[0] == 1.0
    assert s.asof(pd.Timestamp("2024-03-21")).iloc[0] == 1.5
    assert s.latest().iloc[0] == 1.5


def test_perturb_after_keeps_prefix_and_positive_prices():
    s = as_market_series("p", synthetic_daily_prices(), "KR")
    cut = pd.Timestamp("2005-06-30 18:00")
    p = s.perturb_after(cut, factor=5.0, log=True)
    keep = s.obs["available_at"] <= cut
    pd.testing.assert_series_equal(s.obs.loc[keep, "value"], p.obs.loc[keep, "value"])
    assert (p.obs["value"] > 0).all() and not p.obs.loc[~keep, "value"].equals(
        s.obs.loc[~keep, "value"]
    )


def test_perturb_after_level_series_and_truncate():
    s = as_market_series("p", synthetic_daily_prices(), "US")
    cut = pd.Timestamp("2005-06-30")
    p = s.perturb_after(cut, factor=2.0, log=False)
    keep = s.obs["available_at"] <= cut
    assert p.obs.loc[keep, "value"].equals(s.obs.loc[keep, "value"])
    assert p.truncate(cut).obs.equals(s.truncate(cut).obs)
    assert p.asof(cut).equals(s.asof(cut))
    assert s.last_ref_period() == s.obs["ref_period"].max()


def test_duplicate_vintage_rejected():
    obs = pd.DataFrame(
        {
            "ref_period": pd.to_datetime(["2024-01-01"] * 2),
            "available_at": pd.to_datetime(["2024-02-20"] * 2),
            "value": [1.0, 2.0],
            "quality": "vintage",
        }
    )
    with pytest.raises(ValueError):
        PitSeries("x", obs)


@_XC
def test_last_session_unsupported_year_returns_none():
    from module.regimes.pit.calendar import last_session_of_month

    assert last_session_of_month("KR", pd.Period("2300-01", "M")) is None


@_XC
def test_month_last_sessions_builds_one_calendar_for_the_span(monkeypatch):
    import exchange_calendars

    from module.regimes.pit.calendar import last_session_of_month, month_last_sessions

    sessions = month_last_sessions("KR", 1995, 2000)
    assert len(sessions) == 72
    # 1998년까지는 토요일에도 거래했다
    assert sessions[pd.Period("1995-09", "M")] == pd.Timestamp("1995-09-30")
    assert sessions[pd.Period("2000-12", "M")] == pd.Timestamp("2000-12-26")  # 연말 휴장
    for month in pd.period_range("2000-01", "2000-12", freq="M"):
        assert sessions[month] == last_session_of_month("KR", month)  # 해마다 만든 달력과 같다
    assert month_last_sessions("US", 1975, 1975)[pd.Period("1975-01", "M")] == pd.Timestamp(
        "1975-01-31"
    )
    with pytest.raises(TypeError):
        sessions[pd.Period("1995-01", "M")] = pd.Timestamp("1995-01-01")  # 캐시는 읽기 전용
    with pytest.raises(ValueError):
        month_last_sessions("KR", 2049, 2060)  # XKRX 휴장일은 2050년까지만 있다

    def no_new_calendar(*args, **kwargs):
        raise AssertionError("이미 만든 달력의 범위 안이다")

    # 이미 덮은 범위의 요청은 달력을 다시 만들지 않고, 요청한 해만 돌려준다
    monkeypatch.setattr(exchange_calendars, "get_calendar", no_new_calendar)
    inner = month_last_sessions("KR", 1996, 1997)
    assert sorted({month.year for month in inner}) == [1996, 1997] and len(inner) == 24


def test_qdata_loader_converts_missing_to_input_missing(monkeypatch):
    from qdata import api as qdata_api

    from module.regimes.pit.loaders import InputMissing, QdataLoader

    def boom(*a, **k):
        raise KeyError("^GSPC")

    monkeypatch.setattr(qdata_api, "load_prices", boom)
    with pytest.raises(InputMissing):
        QdataLoader().load("spx_daily")


def test_qdata_loader_builds_spx_and_caches(monkeypatch):
    from qdata import api as qdata_api

    from module.regimes.pit.loaders import QdataLoader

    px = synthetic_daily_prices("2020-01-01", "2020-03-31")
    wide = pd.DataFrame({("adj_close", "^GSPC"): px})
    wide.columns = pd.MultiIndex.from_tuples(wide.columns)
    calls = []
    monkeypatch.setattr(qdata_api, "load_prices", lambda *a, **k: calls.append(1) or wide)
    loader = QdataLoader()
    s = loader.load("spx_daily")
    assert loader.load("spx_daily") is s and len(calls) == 1
    assert (s.obs["quality"] == "market").all()
    assert s.obs["available_at"].iloc[0] == px.index[0] + pd.offsets.Hour(31)


def test_qdata_loader_kospi_cuts_before_launch(monkeypatch):
    from qdata import api as qdata_api

    from module.regimes.pit.loaders import QdataLoader

    dates = pd.bdate_range("2020-01-01", "2020-01-31")
    prices = pd.DataFrame({"date": dates, "index_code": "1001", "close": range(1, len(dates) + 1)})
    master = pd.DataFrame(
        {
            "index_code": ["1001", "1002"],
            "launch_date": pd.to_datetime(["2020-01-15", "2000-01-01"]),
        }
    )
    monkeypatch.setattr(qdata_api, "load_krx_index_prices", lambda **k: prices)
    monkeypatch.setattr(qdata_api, "load_krx_index_master", lambda **k: master)
    s = QdataLoader().load("kospi_daily")
    assert s.obs["ref_period"].min() == pd.Timestamp("2020-01-15")
    assert s.obs["available_at"].iloc[0] == pd.Timestamp("2020-01-15 18:00")


# ---- 강화 라운드 ----------------------------------------------------------
import numpy as np  # noqa: E402


def _series(values, avail_start="2024-01-01", quality="market", ref_freq="D"):
    ref = pd.date_range(avail_start, periods=len(values), freq=ref_freq)
    obs = pd.DataFrame(
        {"ref_period": ref, "available_at": ref, "value": values, "quality": quality}
    )
    return PitSeries("t", obs)


def _check_prefix(s, p, cut):
    keep = s.obs["available_at"] <= cut
    assert (
        s.obs.loc[keep, "value"].to_numpy().tobytes()
        == p.obs.loc[keep, "value"].to_numpy().tobytes()
    )
    assert not np.array_equal(s.obs.loc[~keep, "value"], p.obs.loc[~keep, "value"])


def test_perturb_zero_level_tail_changes_with_pinned_value():
    s = _series([1.0, 0.0, 0.0])
    cut = pd.Timestamp("2024-01-01")
    p = s.perturb_after(cut, factor=5.0, log=False)
    assert list(p.obs["value"]) == [1.0, 1.0, 1.0]  # 0*5 + max(1, 0)
    _check_prefix(s, p, cut)


def test_perturb_level_pinned_formula():
    s = _series([9.0, 2.0, 4.0])
    cut = pd.Timestamp("2024-01-01")
    p = s.perturb_after(cut, factor=2.0, log=False)
    assert list(p.obs["value"]) == [9.0, 12.0, 8.0]  # [4,2]*2 + max(1,4)
    _check_prefix(s, p, cut)


def test_perturb_single_tail_row_log_changes():
    s = _series([100.0, 101.0])
    cut = pd.Timestamp("2024-01-01")
    p = s.perturb_after(cut, factor=5.0, log=True)
    expected = 100.0 * np.exp(-5.0 * np.log(1.01) + 0.05)
    assert p.obs["value"].iloc[1] == pytest.approx(expected)
    _check_prefix(s, p, cut)


def test_perturb_flat_log_tail_changes():
    s = _series([100.0, 100.0, 100.0, 100.0])
    cut = pd.Timestamp("2024-01-02")
    p = s.perturb_after(cut, factor=5.0, log=True)
    assert list(p.obs["value"].iloc[2:]) == pytest.approx(
        [100.0 * np.exp(0.05), 100.0 * np.exp(0.10)]
    )
    _check_prefix(s, p, cut)


def test_perturb_log_pinned_formula():
    s = _series([100.0, 110.0, 121.0])
    cut = pd.Timestamp("2024-01-01")
    p = s.perturb_after(cut, factor=2.0, log=True)
    r = -2.0 * np.log(1.1) + 0.05
    assert list(p.obs["value"].iloc[1:]) == pytest.approx([100 * np.exp(r), 100 * np.exp(2 * r)])
    _check_prefix(s, p, cut)


def test_perturb_log_without_head_and_noop_tail():
    s = _series([100.0, 110.0])
    p = s.perturb_after(pd.Timestamp("2023-01-01"), log=True)
    # 머리가 없으면 첫 행 수익률을 0으로 두고 뒤집는다: 새 수익률 [-f*ln1.1+0.05, 0.05]
    assert list(p.obs["value"]) == pytest.approx(
        [100.0 * np.exp(-5 * np.log(1.1) + 0.05), 100.0 * np.exp(-5 * np.log(1.1) + 0.10)]
    )
    q = s.perturb_after(pd.Timestamp("2030-01-01"))
    assert q.obs["value"].equals(s.obs["value"])


def test_perturb_log_rejects_non_monotone_availability():
    obs = pd.DataFrame(
        {
            "ref_period": pd.to_datetime(["2024-01-01", "2024-01-01", "2024-02-01"]),
            "available_at": pd.to_datetime(["2024-03-01", "2024-02-01", "2024-01-15"]),
            "value": [1.0, 2.0, 3.0],
            "quality": "vintage",
        }
    )
    with pytest.raises(ValueError, match="비감소"):
        PitSeries("v", obs).perturb_after(pd.Timestamp("2024-01-10"), log=True)
    PitSeries("v", obs).perturb_after(pd.Timestamp("2024-01-10"), log=False)


def test_perturb_level_reflect_pinned_formula():
    s = _series([1.0, 2.0, 4.0])
    cut = pd.Timestamp("2024-01-01")
    p = s.perturb_after(cut, factor=2.0, log=False, reflect=True)
    # 축 a = 1(마지막 유지값): a − ([4,2] − a)·2 − max(1,4) — 오르던 꼬리가 내려간다
    assert list(p.obs["value"]) == [1.0, -9.0, -5.0]
    _check_prefix(s, p, cut)
    # 유지값이 없으면 꼬리 첫 값(1)이 축이다: 1 − ([4,2,1] − 1)·2 − 4
    q = s.perturb_after(pd.Timestamp("2023-01-01"), factor=2.0, log=False, reflect=True)
    assert list(q.obs["value"]) == [-9.0, -5.0, -3.0]
    # 기본값은 Task 3 계약 그대로 log=True, reflect=False다
    assert (
        s.perturb_after(cut, factor=2.0)
        .obs["value"]
        .equals(s.perturb_after(cut, factor=2.0, log=True).obs["value"])
    )


def test_perturb_reflect_anchor_is_last_kept_row_for_vintages():
    # 1월분 개정판(4/20)이 꼬리이고 2월분(3/20)은 유지된다 — 행 순서로 유지 행과 꼬리 행이 섞인다
    obs = pd.DataFrame(
        {
            "ref_period": pd.to_datetime(["2024-01-01", "2024-01-01", "2024-02-01"]),
            "available_at": pd.to_datetime(["2024-02-20", "2024-04-20", "2024-03-20"]),
            "value": [1.0, 1.5, 2.0],
            "quality": "vintage",
        }
    )
    p = PitSeries("v", obs).perturb_after(
        pd.Timestamp("2024-03-31"), factor=5.0, log=False, reflect=True
    )
    # 축은 마지막 유지 행 값 2.0: 2 − (1.5 − 2)·5 − max(1, 1.5) = 3
    assert list(p.obs["value"]) == [1.0, 3.0, 2.0]


def test_perturb_reflect_rejects_log_and_unchanged_tail():
    s = _series([7.0, 6.0])
    cut = pd.Timestamp("2024-01-01")
    for kwargs in ({"log": True, "reflect": True}, {"reflect": True}):  # 기본 log=True도 같다
        with pytest.raises(ValueError, match="reflect"):
            s.perturb_after(cut, **kwargs)
    with pytest.raises(ValueError, match="바꾸지 못했다"):
        s.perturb_after(cut, factor=5.0, log=False, reflect=True)  # 7 − (6 − 7)·5 − max(1, 6) = 6


def test_truncate_and_asof_tie_at_d_is_kept():
    s = _series([1.0, 2.0, 3.0])
    d = pd.Timestamp("2024-01-02")
    assert list(s.asof(d).values) == [1.0, 2.0]
    assert list(s.truncate(d).obs["value"]) == [1.0, 2.0]


@pytest.mark.parametrize("day", [0, -1, 29, 31])
def test_monthly_lag_rejects_bad_day(day):
    with pytest.raises(ValueError):
        MonthlyLag(day=day)


def _obs(**over):
    base = {
        "ref_period": pd.to_datetime(["2024-01-01"]),
        "available_at": pd.to_datetime(["2024-01-01"]),
        "value": [1.0],
        "quality": "market",
    }
    base.update(over)
    return pd.DataFrame(base)


@pytest.mark.parametrize(
    "over",
    [
        {"available_at": pd.to_datetime(["2024-01-01"]).tz_localize("Asia/Seoul")},
        {"ref_period": pd.to_datetime(["2024-01-01"]).tz_localize("UTC")},
        {"available_at": pd.to_datetime([None])},
        {"ref_period": pd.to_datetime([None])},
        {"quality": "bogus"},
        {"value": [float("nan")]},
    ],
)
def test_pit_series_rejects_bad_contract(over):
    with pytest.raises(ValueError):
        PitSeries("x", _obs(**over))


def test_pit_series_eq_is_identity():
    a, b = _series([1.0]), _series([1.0])
    assert a != b and a == a


def test_single_vintage_obs_keeps_order_and_rejects_repeated_vintages():
    s = as_market_series("p", synthetic_daily_prices("2020-01-01", "2020-01-10"), "KR")
    obs = single_vintage_obs(s)
    assert obs.equals(s.obs) and obs["ref_period"].is_monotonic_increasing
    # 같은 종가일의 늦은 빈티지(정정) — 마지막 것을 고르면 판정 뒤에 나온 값을 쓰게 된다
    late = s.obs.iloc[[2]].assign(available_at=s.obs["available_at"].iloc[2] + pd.offsets.Day(3))
    revised = PitSeries("p", pd.concat([s.obs, late], ignore_index=True))
    with pytest.raises(ValueError) as caught:
        single_vintage_obs(revised)
    assert str(caught.value) == (
        "p: 시장 종가는 ref_period마다 빈티지 하나여야 한다 — 빈티지가 둘 이상인 ref_period 1개"
        "(첫 2020-01-03)"
    )


def test_as_market_series_validates_region_and_drops_nan():
    with pytest.raises(ValueError):
        as_market_series("p", synthetic_daily_prices("2020-01-01", "2020-01-10"), "JP")
    px = synthetic_daily_prices("2020-01-01", "2020-01-10")
    px.iloc[2] = float("nan")
    assert len(as_market_series("p", px, "US").obs) == len(px) - 1


# ---- testing.run_model — 모델 테스트용 실행기 ----------------------------------------------------


def _empty_frame(columns):
    return pd.DataFrame({c: [] for c in columns})


class _Echo:
    """입력 x 하나(명세 availability를 고른다)를 받아 compute에 들어온 입력·맥락을 기억하는 가짜 모델.

    dm_bear 명세를 고쳐 쓰므로 registry.isolated() 밖에서 만든다."""

    def __init__(self, availability):
        base = registry.get_model("dm_bear").spec
        self.spec = dataclasses.replace(
            base, id="echo", regions=("US",), inputs=(InputSpec("x", "합성", availability, "값"),)
        )
        self.seen = None

    def inputs(self, region):
        return ("x",)

    def compute(self, data, ctx):
        self.seen = (dict(data), ctx)
        return ModelOutput(_empty_frame(TIMELINE_COLUMNS), _empty_frame(INDICATOR_COLUMNS))


def _run_echo(model, inputs, region="US"):
    with registry.isolated():
        registry.register(model)
        return run_model("echo", inputs, region)


@pytest.mark.parametrize(
    "availability, day, ref, available, quality",
    [
        ("kr_close", "2024-08-02", "2024-08-02", "2024-08-02 18:00", "market"),
        ("us_close", "2024-08-02", "2024-08-02", "2024-08-03 07:00", "market"),
        # FRED 일간: 미국 날짜 d + 2일 07:00 KST
        ("fred_daily", "2024-08-02", "2024-08-02", "2024-08-04 07:00", "market"),
        # 월간: 참조월 월초 ref_period, 다음 달 day일 00:00 공표
        ("monthly_lag:15", "2024-07-31", "2024-07-01", "2024-08-15", "lag_rule"),
        # 시장 금리 월간(R38): 같은 공표 규칙, quality market
        ("monthly_lag_market:15", "2024-07-31", "2024-07-01", "2024-08-15", "market"),
    ],
)
def test_run_model_converts_series_by_the_input_availability(
    availability, day, ref, available, quality
):
    model = _Echo(availability)
    _run_echo(model, {"x": pd.Series([5.0], index=pd.DatetimeIndex([day]))})
    data, ctx = model.seen
    assert data["x"].series_id == "x"
    assert data["x"].obs[["ref_period", "available_at", "value", "quality"]].values.tolist() == [
        [pd.Timestamp(ref), pd.Timestamp(available), 5.0, quality]
    ]
    assert (ctx.region, ctx.prior, ctx.deadline) == ("US", None, None)


def test_run_model_passes_a_ready_pit_series_through():
    model = _Echo("vintage")
    ready = PitSeries(
        "x",
        pd.DataFrame(
            {
                "ref_period": pd.to_datetime(["2024-07-01", "2024-07-01"]),
                "available_at": pd.to_datetime(["2024-08-02", "2024-09-06"]),  # 두 빈티지
                "value": [1.0, 1.5],
                "quality": "vintage",
            }
        ),
    )
    _run_echo(model, {"x": ready})
    assert model.seen[0]["x"] is ready


def test_run_model_rejects_inputs_it_cannot_place():
    one = pd.Series([1.0], index=pd.DatetimeIndex(["2024-08-02"]))
    with pytest.raises(ValueError, match="PitSeries"):  # 빈티지 입력은 Series 하나로 만들 수 없다
        _run_echo(_Echo("vintage"), {"x": one})
    with pytest.raises(ValueError, match="입력 키"):
        _run_echo(_Echo("us_close"), {"x": one, "y": one})
    with pytest.raises(ValueError, match="입력 키"):
        _run_echo(_Echo("us_close"), {})
    with pytest.raises(ValueError, match="지역"):
        _run_echo(_Echo("us_close"), {"x": one}, region="KR")


def test_run_model_checks_the_engine_contract():
    class _StrayVariant(_Echo):
        """변형이 없는 명세인데 변형을 낸다 — 엔진이 받지 않는 산출물."""

        def compute(self, data, ctx):
            out = super().compute(data, ctx)
            return ModelOutput(out.timeline, out.indicators, variants={"alt": out.timeline})

    with pytest.raises(ValueError, match="variants"):
        _run_echo(_StrayVariant("us_close"), {"x": pd.Series([1.0], index=[pd.Timestamp("2024")])})


def _fake_kospi(monkeypatch, master):
    from qdata import api as qdata_api

    dates = pd.bdate_range("2020-01-01", "2020-01-31")
    prices = pd.DataFrame({"date": dates, "index_code": "1001", "close": range(1, len(dates) + 1)})
    monkeypatch.setattr(qdata_api, "load_krx_index_prices", lambda **k: prices)
    monkeypatch.setattr(qdata_api, "load_krx_index_master", lambda **k: master)


def test_kospi_missing_master_row_warns_and_does_not_cut(monkeypatch, caplog):
    from module.regimes.pit.loaders import QdataLoader

    _fake_kospi(
        monkeypatch,
        pd.DataFrame({"index_code": ["1002"], "launch_date": pd.to_datetime(["2000-01-01"])}),
    )
    with caplog.at_level("WARNING"):
        s = QdataLoader().load("kospi_daily")
    assert s.obs["ref_period"].min() == pd.Timestamp("2020-01-01")
    assert "launch_date" in caplog.text


def test_kospi_multiple_master_snapshots_uses_earliest_launch(monkeypatch):
    from module.regimes.pit.loaders import QdataLoader

    master = pd.DataFrame(
        {
            "asof": pd.to_datetime(["2020-01-01", "2020-02-01"]),
            "index_code": ["1001", "1001"],
            "launch_date": pd.to_datetime(["2020-01-10", "2020-01-20"]),
        }
    )
    _fake_kospi(monkeypatch, master)
    assert QdataLoader().load("kospi_daily").obs["ref_period"].min() == pd.Timestamp("2020-01-10")


def test_kospi_empty_after_cut_is_input_missing_and_not_cached(monkeypatch):
    from module.regimes.pit.loaders import InputMissing, QdataLoader

    _fake_kospi(
        monkeypatch,
        pd.DataFrame({"index_code": ["1001"], "launch_date": pd.to_datetime(["2030-01-01"])}),
    )
    loader = QdataLoader()
    for _ in range(2):
        with pytest.raises(InputMissing):
            loader.load("kospi_daily")
    assert "kospi_daily" not in loader._cache


def test_loader_file_not_found_unknown_key_and_own_keyerror(monkeypatch):
    from qdata import api as qdata_api

    from module.regimes.pit.loaders import InputMissing, QdataLoader

    def nofile(*a, **k):
        raise FileNotFoundError("lake")

    monkeypatch.setattr(qdata_api, "load_prices", nofile)
    with pytest.raises(InputMissing):
        QdataLoader().load("spx_daily")
    with pytest.raises(ValueError):
        QdataLoader().load("nope")
    # 우리 후처리의 KeyError(열 이름 변경 등)는 그대로 드러난다
    bad = pd.DataFrame({"date": pd.bdate_range("2020-01-01", periods=2), "index_code": "1001"})
    monkeypatch.setattr(qdata_api, "load_krx_index_prices", lambda **k: bad)
    monkeypatch.setattr(
        qdata_api, "load_krx_index_master", lambda **k: pd.DataFrame({"index_code": ["1001"]})
    )
    with pytest.raises(KeyError):
        QdataLoader().load("kospi_daily")
