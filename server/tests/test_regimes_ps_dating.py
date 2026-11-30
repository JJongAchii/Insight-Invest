"""ps_dating — Pagan & Sossounov (2003) 강세·약세 연표(저자 GAUSS 코드 bbstkjae.prg 순서).

사후 이력은 전 표본 전환점으로 그리고, 실시간 이력은 매달 말 그달까지의 자료로 규칙을 다시 돌린 결과다.
"""

import numpy as np
import pandas as pd
import pytest

from module.regimes import registry
from module.regimes.models._monthly import month_end_closes
from module.regimes.models.chronology import ps_turning_points
from module.regimes.testing import (
    as_market_series,
    monthly_to_daily,
    run_model,
    synthetic_daily_prices,
)


def _levels(knots, start="2000-01"):
    m = np.arange(knots[-1][0] + 1)
    y = np.interp(m, [k for k, _ in knots], [v for _, v in knots])
    return pd.Series(y, index=pd.period_range(start, periods=len(m), freq="M"))


def test_ps_turning_points_simple_cycle():
    lv = _levels([(0, 0.0), (30, 0.60), (45, 0.15), (70, 0.65)])
    assert ps_turning_points(lv) == [
        ("peak", pd.Period("2002-07", "M")),
        ("trough", pd.Period("2003-10", "M")),
    ]


def test_ps_short_cycle_and_end_rules():
    lv = _levels([(0, 0.0), (20, 0.40), (26, 0.30), (30, 0.45), (50, 0.0), (70, 0.40)])
    assert ps_turning_points(lv) == [
        ("peak", pd.Period("2002-07", "M")),
        ("trough", pd.Period("2004-03", "M")),
    ]


def test_ps_dating_realtime_lags_by_window():
    out = run_model(
        "ps_dating",
        {"kospi_daily": monthly_to_daily(_levels([(0, 0.0), (30, 0.60), (45, 0.15), (70, 0.65)]))},
        "KR",
    )
    rt = out.timeline[out.timeline["mode"] == "realtime"].set_index("ref_period")["state"]
    assert rt.index[0] == "2003-03" and rt.iloc[0] == "bear"  # 정점 2002-07은 8개월 뒤에 보인다
    assert rt["2004-05"] == "bear" and rt["2004-06"] == "bull"  # 저점 2003-10 + 8개월


# ---- 저자 코드가 정한 경계 --------------------------------------------------------------------------

SIMPLE = [(0, 0.0), (30, 0.60), (45, 0.15), (70, 0.65)]


def _month(text):
    return pd.Period(text, "M")


def test_ps_peak_plateau_follows_the_authors_enf1p_loop():
    # 정점 0.40이 20~23번째 달(2001-09~2001-12) 네 달 이어져 네 달 모두 dates1 후보다. 저자 enf1p는 간격 < 16인
    # 이웃 정점이 동점이면 앞을 지우고, 지운 뒤에도 다음 쌍으로 넘어간다: [20, 21, 22, 23] → [21, 22, 23] →
    # [21, 23]. 이어 alter2가 이웃한 두 정점의 동점에서 앞(21)을 남긴다 — 정점은 2001-10이다(첫 달이 아니다)
    lv = _levels([(0, 0.0), (20, 0.40), (23, 0.40), (40, 0.0), (60, 0.50)])
    assert ps_turning_points(lv) == [("peak", _month("2001-10")), ("trough", _month("2003-05"))]


def test_ps_trough_plateau_keeps_the_last_month():
    # 저점 0.10이 20~23번째 달 네 달 이어진다. alter2는 이웃한 두 저점의 동점에서 뒤를 남긴다 — 저점은 2001-12
    lv = _levels([(0, 0.50), (20, 0.10), (23, 0.10), (40, 0.60), (60, 0.20)])
    assert ps_turning_points(lv) == [("trough", _month("2001-12")), ("peak", _month("2003-05"))]


def test_ps_short_phase_with_a_big_move_is_kept():
    # 정점 2002-07(0.60) → 저점 2002-09(0.30)는 2개월(< 4)이지만 |Δ ln P| = 0.30 > 0.20이라 남는다(enfve_2)
    lv = _levels([(0, 0.0), (30, 0.60), (32, 0.30), (52, 0.80), (70, 0.30), (90, 0.70)])
    assert ps_turning_points(lv) == [
        ("peak", _month("2002-07")),
        ("trough", _month("2002-09")),
        ("peak", _month("2004-05")),
        ("trough", _month("2005-11")),
    ]


def test_ps_short_phase_with_a_small_move_is_removed():
    # 같은 꼴에서 2개월 하락이 0.15(≤ 0.20)면 enfve_2가 짧은 국면의 뒤 전환점(저점 2002-09)을 지우고, 이어
    # alter2가 이웃하게 된 두 정점 가운데 높은 2004-05만 남긴다
    lv = _levels([(0, 0.0), (30, 0.60), (32, 0.45), (52, 0.80), (70, 0.30), (90, 0.70)])
    assert ps_turning_points(lv) == [("peak", _month("2004-05")), ("trough", _month("2005-11"))]


def test_ps_single_kind_is_left_unalternated_like_the_authors_code():
    # 위와 같되 끝의 저점이 없다. enfve_2가 저점 2002-09를 지우면 저점이 하나도 남지 않는다 — 저자 코드는 그때
    # 교대(alter2) 없이 곧바로 돌려주므로(scalmiss 검사) 두 정점이 그대로 남는다
    lv = _levels([(0, 0.0), (30, 0.60), (32, 0.45), (52, 0.80), (70, 0.50)])
    assert ps_turning_points(lv) == [("peak", _month("2002-07")), ("peak", _month("2004-05"))]


def test_ps_turning_points_need_a_full_window():
    # 좌우 8개월 창을 채우려면 17개월이 있어야 한다. 오르기만 하면 몇 달이 있어도 전환점이 없다
    assert ps_turning_points(_levels([(0, 0.0), (15, 0.30)])) == []
    assert ps_turning_points(_levels([(0, 0.0), (8, 0.20), (16, 0.0)])) == [
        ("peak", _month("2000-09"))
    ]
    assert ps_turning_points(_levels([(0, 0.0), (60, 0.90)])) == []
    assert ps_turning_points(pd.Series([], dtype=float, index=pd.PeriodIndex([], freq="M"))) == []


def test_ps_turning_points_rejects_input_that_is_not_a_monthly_log_index():
    lv = _levels(SIMPLE)
    with pytest.raises(ValueError, match="월 Period index"):
        ps_turning_points(pd.Series(lv.to_numpy(), index=lv.index.to_timestamp()))
    with pytest.raises(ValueError, match="빠짐없이"):
        ps_turning_points(lv.drop(lv.index[40]))
    with pytest.raises(ValueError, match="빠짐없이"):
        ps_turning_points(lv.iloc[::-1])
    with pytest.raises(ValueError, match="NaN"):
        ps_turning_points(lv.where(lv.index != lv.index[10]))


# ---- 모델(사후·실시간 이력, 지표) -------------------------------------------------------------------


def _lanes(out):
    tl = out.timeline
    return (
        tl[tl["mode"] == "realtime"].set_index("ref_period"),
        tl[tl["mode"] == "revised"].set_index("ref_period"),
    )


def test_ps_dating_revised_lane_dates_every_month_from_the_full_sample():
    out = run_model("ps_dating", {"kospi_daily": monthly_to_daily(_levels(SIMPLE))}, "KR")
    _, rv = _lanes(out)
    months = [str(p) for p in pd.period_range("2000-01", "2005-11", freq="M")]
    assert rv.index.tolist() == months  # 첫 달부터 — 실시간 이력(2003-03~)보다 일찍 시작한다
    # 정점 달까지 강세(첫 전환점 이전 = 그 반대 국면), 정점 다음 달 ~ 저점 약세, 저점 다음 달부터 강세
    expected = ["bull" if m <= "2002-07" else "bear" if m <= "2003-10" else "bull" for m in months]
    assert rv["state"].tolist() == expected
    flags = rv["flags"]
    assert flags["2002-07"] == "peak" and flags["2003-10"] == "trough"
    assert flags.index[-8] == "2005-04" and set(flags.iloc[-8:]) == {"unconfirmed"}
    assert set(flags.drop(["2002-07", "2003-10"]).iloc[:-8]) == {""}
    # 사후 행의 판정 시각은 그 달 월말 종가의 공표 시각이다(시간축 위치). 점수는 없다
    assert rv.loc["2002-07", "decision_date"] == pd.Timestamp("2002-07-31 18:00")
    assert rv["score"].isna().all() and set(rv["vintage_quality"]) == {"market"}


def test_ps_dating_realtime_rows_carry_the_window_lag_and_no_score():
    rt, _ = _lanes(run_model("ps_dating", {"spx_daily": monthly_to_daily(_levels(SIMPLE))}, "US"))
    assert rt.index[0] == "2003-03" and rt.index[-1] == "2005-11"
    assert set(rt["flags"]) == {"window_lag_8m"} and rt["score"].isna().all()
    assert set(rt["vintage_quality"]) == {"market"}
    # 미국 월말 종가(2003-03-31 월)는 KST 다음 날 07:00에 쓸 수 있다
    assert rt.loc["2003-03", "decision_date"] == pd.Timestamp("2003-04-01 07:00")


def test_ps_dating_indicators_are_the_log_level_and_the_revised_turning_points():
    lv = _levels(SIMPLE)
    ind = run_model("ps_dating", {"kospi_daily": monthly_to_daily(lv)}, "KR").indicators
    level = ind[ind["indicator"] == "log_level"]
    assert set(level["mode"]) == {"realtime"} and len(level) == len(lv)  # 끝난 달마다 하나
    assert level["date"].iloc[0] == pd.Timestamp("2000-01-31")  # 월말 종가일
    np.testing.assert_allclose(level["value"], np.log(100.0) + lv.to_numpy(), rtol=0, atol=1e-12)
    turns = ind[ind["indicator"] == "turning_point"]
    assert set(turns["mode"]) == {"revised"}
    assert turns["date"].tolist() == [pd.Timestamp("2002-07-31"), pd.Timestamp("2003-10-31")]
    np.testing.assert_allclose(turns["value"], np.log(100.0) + np.array([0.60, 0.15]), atol=1e-12)


def test_ps_dating_without_a_turning_point_has_no_rows():
    out = run_model(
        "ps_dating", {"kospi_daily": monthly_to_daily(_levels([(0, 0.0), (40, 0.80)]))}, "KR"
    )
    assert out.timeline.empty  # 실시간·사후 모두 — 전환점이 하나도 없다
    assert set(out.indicators["indicator"]) == {"log_level"} and len(out.indicators) == 41


@pytest.mark.parametrize("region, key", [("KR", "kospi_daily"), ("US", "spx_daily")])
def test_ps_dating_realtime_is_the_rule_rerun_on_data_through_each_month(region, key):
    prices = synthetic_daily_prices()
    tl = run_model("ps_dating", {key: prices}, region).timeline
    closes = month_end_closes(as_market_series(key, prices, region), region)
    level = pd.Series(
        np.log(closes["close"].to_numpy(dtype="float64")),
        index=pd.PeriodIndex(closes["ref_month"], freq="M"),
    )
    expected = {}
    for k in range(len(level)):
        turns = ps_turning_points(level.iloc[: k + 1])  # 그달 말까지의 자료만
        if turns:
            expected[str(level.index[k])] = "bear" if turns[-1][0] == "peak" else "bull"
    rt = tl[tl["mode"] == "realtime"]
    assert dict(zip(rt["ref_period"], rt["state"])) == expected
    assert set(expected.values()) == {"bull", "bear"}
    # 사후 이력은 전 표본 전환점 그대로다
    rv = tl[tl["mode"] == "revised"]
    marked = rv[rv["flags"].str.contains("peak|trough")]
    full = ps_turning_points(level)
    assert [(f.split(",")[0], ref) for f, ref in zip(marked["flags"], marked["ref_period"])] == [
        (kind, str(month)) for kind, month in full
    ]


def test_ps_dating_rejects_non_positive_closes():
    px = monthly_to_daily(_levels(SIMPLE))
    with pytest.raises(ValueError, match="양수"):
        run_model("ps_dating", {"kospi_daily": px.where(px.index != "2001-03-30", 0.0)}, "KR")


def test_ps_dating_spec():
    spec = registry.get_model("ps_dating").spec
    assert (spec.cadence.value, spec.kind.value, spec.question.value) == (
        "monthly",
        "rule",
        "market",
    )
    assert spec.revised_policy == "separate" and spec.variants == ()
    assert spec.regions == ("KR", "US") and spec.score is None  # 점수 없음
    assert {s.code: s.scale_value for s in spec.states} == {"bull": "bull", "bear": "bear"}
    assert [(i.id, i.availability) for i in spec.inputs] == [
        ("kospi_daily", "kr_close"),
        ("spx_daily", "us_close"),
    ]
    assert [(t.id, t.kind) for t in spec.fidelity_targets] == [("ps_edwards2003", "descriptive")]
    evidence = {s.url: s.evidence.value for s in spec.sources}
    # 조사 노트 카드의 태그 그대로: 저자 코드·자료는 원문, 논문 본문(읽지 못함)은 2차
    assert evidence == {
        "http://qed.econ.queensu.ca/jae/datasets/pagan001/": "원문",
        "https://doi.org/10.1002/jae.664": "2차",
    }
    limitations = " ".join(spec.limitations_ko)
    assert "설계 판단" in limitations
    assert "점수" in limitations and "8개월" in limitations and "unconfirmed" in limitations
    assert "배당 미포함" in limitations
