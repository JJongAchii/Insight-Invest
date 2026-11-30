import pandas as pd
import pytest

from module.regimes.pit.calendar import MonthlyLag, kr_close_available, us_close_available
from module.regimes.pit.series import PitSeries
from module.regimes.testing import as_market_series, synthetic_daily_prices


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


def test_last_session_unsupported_year_returns_none():
    from module.regimes.pit.calendar import last_session_of_month

    assert last_session_of_month("KR", pd.Period("2300-01", "M")) is None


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
    assert s.obs["available_at"].iloc[0] == px.index[0] + pd.Timedelta(days=1, hours=7)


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
