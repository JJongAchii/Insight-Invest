import pandas as pd

from module.regimes import registry
from module.regimes.engine import ComputeContext, validate_indicators, validate_timeline
from module.regimes.testing import as_market_series, synthetic_daily_prices


def _run(region="KR", prices=None):
    model = registry.get_model("dm_bear")
    s = as_market_series(
        "kospi_daily" if region == "KR" else "spx_daily",
        prices if prices is not None else synthetic_daily_prices(),
        region,
    )
    ctx = ComputeContext(region=region, prior=None, deadline=None, clock=lambda: 0.0)
    return model.compute({s.series_id: s}, ctx)


def test_dm_bear_rule_on_hand_series():
    idx = pd.bdate_range("2000-01-03", "2003-03-31")
    px = pd.Series(100.0, index=idx)
    px.loc["2002-01-01":] = 90.0  # 2002-01 이후 24개월 전보다 낮다
    tl = _run(prices=px).timeline.set_index("ref_period")
    assert "2001-12" not in tl.index  # 24개월 전(1999-12) 종가가 없어 첫 판정은 2002-01
    assert tl.loc["2002-01", "state"] == "bear" and round(tl.loc["2002-01", "score"], 2) == -10.0


def test_dm_bear_us_decision_is_next_kst_day():
    tl = _run(region="US").timeline
    last_dec = tl[tl["ref_period"] == "2008-10"]["decision_date"].iloc[0]
    assert last_dec == pd.Timestamp(
        "2008-11-01 07:00"
    )  # 2008-10-31(금) 미국 종가 → KST 11-01 07:00


def test_dm_bear_skips_incomplete_month():
    px = synthetic_daily_prices(end="2010-11-26")
    assert _run(prices=px).timeline["ref_period"].iloc[-1] == "2010-10"


def test_dm_bear_output_passes_engine_validation():
    model = registry.get_model("dm_bear")
    out = _run()
    validate_timeline(out.timeline, model.spec)
    validate_indicators(out.indicators, model.spec)
    assert set(out.indicators["indicator"]) == {"cum_return_24m", "threshold"}
    assert (out.timeline["vintage_quality"] == "market").all()
