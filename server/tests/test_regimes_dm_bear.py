import pandas as pd
import pytest

from module.regimes import registry
from module.regimes.engine import ComputeContext, validate_indicators, validate_timeline
from module.regimes.models import _monthly
from module.regimes.pit.series import PitSeries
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


# ---- 월말 종가 표(models/_monthly.month_end_closes)의 경계 ----------------------------------------


def _month_ends(prices, region="KR"):
    key = "kospi_daily" if region == "KR" else "spx_daily"
    return _monthly.month_end_closes(as_market_series(key, prices, region), region)


def _flat(start, end):
    return pd.Series(100.0, index=pd.bdate_range(start, end))


def test_month_end_closes_includes_month_ending_on_its_last_session():
    # 2010-11-30(화)은 KRX·NYSE 모두 11월 마지막 세션 — 다음 달 관측이 없어도 끝난 달이다
    for region in ("KR", "US"):
        out = _month_ends(_flat("2010-09-01", "2010-11-30"), region)
        assert str(out["ref_month"].iloc[-1]) == "2010-11", region
        assert out["close_date"].iloc[-1] == pd.Timestamp("2010-11-30")


def test_month_end_closes_includes_krx_year_end_on_dec_30():
    # KRX는 12-31이 휴장(연말 휴장일)이라 2019-12-30(월)이 12월 마지막 세션이다
    out = _month_ends(_flat("2019-10-01", "2019-12-30"), "KR")
    assert str(out["ref_month"].iloc[-1]) == "2019-12"
    # NYSE의 12월 마지막 세션은 12-31이라 12-30에 끝난 자료로는 12월을 판정하지 않는다
    assert str(_month_ends(_flat("2019-10-01", "2019-12-30"), "US")["ref_month"].iloc[-1]) == (
        "2019-11"
    )


def test_month_end_closes_drops_last_month_when_calendar_is_unknown(monkeypatch):
    monkeypatch.setattr(_monthly, "last_session_of_month", lambda region, month: None)
    out = _month_ends(_flat("2010-09-01", "2010-11-30"), "KR")
    # 달력이 그 해를 못 덮으면 다음 달 관측이 있는 달만 끝난 달로 본다
    assert [str(m) for m in out["ref_month"]] == ["2010-09", "2010-10"]


def test_month_end_closes_rejects_multiple_vintages_per_close():
    s = as_market_series("kospi_daily", _flat("2010-09-01", "2010-11-30"), "KR")
    # 같은 종가일의 늦은 빈티지(정정) — 마지막 것을 고르면 판정 뒤에 나온 값을 쓰게 된다
    late = s.obs.iloc[[5]].assign(available_at=s.obs["available_at"].iloc[5] + pd.offsets.Day(3))
    revised = PitSeries("kospi_daily", pd.concat([s.obs, late], ignore_index=True))
    with pytest.raises(ValueError, match="빈티지 하나"):
        _monthly.month_end_closes(revised, "KR")
