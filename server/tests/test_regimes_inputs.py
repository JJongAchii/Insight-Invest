import numpy as np
import pandas as pd
import pytest

from module.regimes.models._monthly import monthly_excess_returns
from module.regimes.pit.calendar import MonthlyLag, fred_daily_available
from module.regimes.pit.loaders import InputMissing, QdataLoader
from module.regimes.pit.series import PitSeries
from module.regimes.testing import as_market_series


def _rf(values, start="2001-01-01"):
    ref = pd.date_range(start, periods=len(values), freq="MS")
    return PitSeries(
        "cd91_monthly",
        pd.DataFrame(
            {
                "ref_period": ref,
                "available_at": MonthlyLag(15).available(ref),
                "value": values,
                "quality": "lag_rule",
            }
        ),
    )


def test_monthly_excess_uses_previous_month_rate():
    px = as_market_series(
        "kospi_daily",
        pd.Series(
            [100.0, 102.0, 99.96],
            index=pd.to_datetime(["2001-01-31", "2001-02-28", "2001-03-30"]),
        ),
        "KR",
    )
    rf = _rf([6.0, 12.0, 24.0])
    out = monthly_excess_returns(px, rf, "KR").set_index("ref_month")
    assert round(out.loc[pd.Period("2001-02", "M"), "rf"], 6) == 0.005
    assert round(out.loc[pd.Period("2001-03", "M"), "excess"], 6) == round(
        99.96 / 102 - 1 - 0.01, 6
    )
    assert pd.Period("2001-01", "M") not in out.index
    assert list(monthly_excess_returns(px, rf, "KR").columns) == [
        "ref_month",
        "ret",
        "rf",
        "excess",
        "decision_date",
    ]


def test_monthly_excess_skips_months_without_previous_rate_and_unpublished_rate():
    px = as_market_series(
        "kospi_daily",
        pd.Series(
            [100.0, 102.0, 99.96],
            index=pd.to_datetime(["2001-01-31", "2001-02-28", "2001-03-30"]),
        ),
        "KR",
    )
    out = monthly_excess_returns(px, _rf([6.0], start="2001-02-01"), "KR")
    # 2월 금리는 3월 15일에 공표 — 2월 월말 종가(2/28 18:00) 시점에는 1월 금리가 없어 행 없음,
    # 3월 행은 2월 금리(3/15 공표 <= 3/30 종가)를 쓴다.
    assert list(out["ref_month"]) == [pd.Period("2001-03", "M")]
    assert out["rf"].iloc[0] == pytest.approx(0.005)
    assert out["decision_date"].iloc[0] == pd.Timestamp("2001-03-30 18:00")


def test_fred_daily_available_adds_two_days_and_seven_hours():
    d = pd.DatetimeIndex(["2024-01-02"])
    assert fred_daily_available(d)[0] == pd.Timestamp("2024-01-04 07:00")


def _fred_wide(col, start="2020-01-01", n=4, freq="MS"):
    return pd.DataFrame(
        {col: np.arange(1.0, n + 1)}, index=pd.date_range(start, periods=n, freq=freq)
    )


@pytest.mark.parametrize(
    "key,fred_id,day",
    [
        ("cpi_us_monthly", "CPIAUCSL", 20),
        ("unrate_monthly", "UNRATE", 12),
    ],
)
def test_fred_monthly_keys(monkeypatch, key, fred_id, day):
    from qdata import api as qdata_api

    monkeypatch.setattr(qdata_api, "load_fred", lambda ids, **k: _fred_wide(ids[0]))
    s = QdataLoader().load(key)
    assert (s.obs["quality"] == "lag_rule").all()
    assert s.obs["ref_period"].iloc[0] == pd.Timestamp("2020-01-01")
    assert s.obs["available_at"].iloc[0] == pd.Timestamp(f"2020-02-{day:02d}")


def test_unrate_rule_does_not_precede_a_release_on_the_10th(monkeypatch):
    # R58 — BLS 고용 보고서는 10일에도 나온다(2024-12 실업률: 2025-01-10 08:30 ET = 22:30 KST). 공표 시차 규칙
    # (다음 달 12일 00:00)은 그보다 앞서지 않는다 — 10일 00:00이면 공표 전의 값을 판정에 썼다
    from qdata import api as qdata_api

    monkeypatch.setattr(
        qdata_api, "load_fred", lambda ids, **k: _fred_wide(ids[0], start="2024-12-01", n=1)
    )
    [available] = QdataLoader().load("unrate_monthly").obs["available_at"]
    assert available == pd.Timestamp("2025-01-12 00:00") > pd.Timestamp("2025-01-10 22:30")


def test_tb3ms_monthly_is_market_quality_with_the_same_lag(monkeypatch):
    # R38: 무위험 금리는 수정 없는 시장 금리 — quality market, 공표 시각은 그대로(다음 달 5일)
    from qdata import api as qdata_api

    monkeypatch.setattr(qdata_api, "load_fred", lambda ids, **k: _fred_wide(ids[0]))
    s = QdataLoader().load("tb3ms_monthly")
    assert (s.obs["quality"] == "market").all()
    assert s.obs["ref_period"].iloc[0] == pd.Timestamp("2020-01-01")
    assert s.obs["available_at"].iloc[0] == pd.Timestamp("2020-02-05")


@pytest.mark.parametrize("key,fred_id", [("t10y2y_daily", "T10Y2Y"), ("vix_daily", "VIXCLS")])
def test_fred_daily_keys(monkeypatch, key, fred_id):
    from qdata import api as qdata_api

    got = []
    monkeypatch.setattr(
        qdata_api,
        "load_fred",
        lambda ids, **k: got.append(ids) or _fred_wide(ids[0], "2020-01-02", 3, "B"),
    )
    s = QdataLoader().load(key)
    assert got == [[fred_id]]
    assert (s.obs["quality"] == "market").all()
    assert s.obs["available_at"].iloc[0] == pd.Timestamp("2020-01-04 07:00")


def test_cd91_and_cli_keys(monkeypatch):
    from qdata import api as qdata_api

    monkeypatch.setattr(qdata_api, "load_ecos", lambda name, **k: _fred_wide(name))
    monkeypatch.setattr(
        qdata_api,
        "load_oecd_cli",
        lambda c, **k: pd.Series(
            [99.0, 100.0], index=pd.date_range("2020-01-01", periods=2, freq="MS")
        ),
    )
    cd = QdataLoader().load("cd91_monthly")
    assert cd.obs["available_at"].iloc[0] == pd.Timestamp("2020-02-15")
    assert (cd.obs["quality"] == "market").all()  # R38
    cli = QdataLoader().load("cli_usa_monthly")
    assert cli.obs["available_at"].iloc[0] == pd.Timestamp("2020-02-20")
    assert (cli.obs["quality"] == "lag_rule").all()


def test_hyg_ief_from_us_prices(monkeypatch):
    from datastore import prices as datastore_prices

    idx = pd.bdate_range("2020-01-01", periods=3)
    calls = []
    monkeypatch.setattr(
        datastore_prices,
        "us_adj_close_wide",
        lambda t, *a, **k: calls.append(t)
        or pd.DataFrame({"HYG": [1.0, 2, 3], "IEF": [4.0, 5, 6]}, index=idx),
    )
    loader = QdataLoader()
    hyg, ief = loader.load("hyg_daily"), loader.load("ief_daily")
    assert calls == [["HYG", "IEF"], ["HYG", "IEF"]]
    assert hyg.obs["value"].tolist() == [1.0, 2.0, 3.0]
    assert ief.obs["value"].tolist() == [4.0, 5.0, 6.0]
    assert hyg.obs["available_at"].iloc[0] == idx[0] + pd.offsets.Hour(31)
    assert (ief.obs["quality"] == "market").all()


def test_hyg_missing_column_and_empty_frame_are_input_missing(monkeypatch):
    from datastore import prices as datastore_prices

    monkeypatch.setattr(datastore_prices, "us_adj_close_wide", lambda t, *a, **k: pd.DataFrame())
    with pytest.raises(InputMissing):
        QdataLoader().load("hyg_daily")


QDATA_KEYS = [
    ("tb3ms_monthly", "load_fred"),
    ("cd91_monthly", "load_ecos"),
    ("cli_usa_monthly", "load_oecd_cli"),
    ("cpi_us_monthly", "load_fred"),
    ("unrate_monthly", "load_fred"),
    ("t10y2y_daily", "load_fred"),
    ("vix_daily", "load_fred"),
]


@pytest.mark.parametrize("exc", [KeyError, FileNotFoundError])
@pytest.mark.parametrize("key,fn", QDATA_KEYS)
def test_new_keys_map_qdata_errors_to_input_missing(monkeypatch, key, fn, exc):
    from qdata import api as qdata_api

    def boom(*a, **k):
        raise exc("x")

    monkeypatch.setattr(qdata_api, fn, boom)
    with pytest.raises(InputMissing):
        QdataLoader().load(key)


@pytest.mark.parametrize("key", ["hyg_daily", "ief_daily"])
@pytest.mark.parametrize("exc", [KeyError, FileNotFoundError])
def test_etf_keys_map_datastore_errors_to_input_missing(monkeypatch, key, exc):
    from datastore import prices as datastore_prices

    def boom(*a, **k):
        raise exc("x")

    monkeypatch.setattr(datastore_prices, "us_adj_close_wide", boom)
    with pytest.raises(InputMissing):
        QdataLoader().load(key)


def test_empty_after_dropna_is_input_missing(monkeypatch):
    from qdata import api as qdata_api

    monkeypatch.setattr(
        qdata_api,
        "load_fred",
        lambda ids, **k: pd.DataFrame({ids[0]: [np.nan]}, index=pd.to_datetime(["2020-01-01"])),
    )
    with pytest.raises(InputMissing):
        QdataLoader().load("tb3ms_monthly")


def test_unknown_key_still_value_error():
    with pytest.raises(ValueError):
        QdataLoader().load("nope")
