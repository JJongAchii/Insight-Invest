"""lt_filter — Lunde & Timmermann (2004) 강세·약세 필터.

실시간 이력은 발동일에 바뀌고, 사후 이력은 새 국면을 직전 극값 다음 날부터로 소급한다. 원문 변형 4개.
"""

import pandas as pd
import pytest

from module.regimes import registry
from module.regimes.models.market import lt_filter_path
from module.regimes.pit.series import PitSeries
from module.regimes.store import TIMELINE_COLUMNS
from module.regimes.testing import as_market_series, run_model, synthetic_daily_prices

PX = pd.Series(
    [100, 110, 121, 125, 110, 106, 100, 115, 121],
    dtype=float,
    index=pd.bdate_range("2001-01-01", periods=9),
)


def test_lt_filter_switches_on_trigger_and_backdates_revised():
    out = run_model("lt_filter", {"kospi_daily": PX}, "KR")  # 기본 20-15
    tl = out.timeline
    rt = tl[tl["mode"] == "realtime"]["state"].tolist()
    rv = tl[tl["mode"] == "revised"]["state"].tolist()
    assert rt == ["bull", "bull", "bull", "bear", "bear", "bear", "bull"]  # 01-03 ~ 01-11
    assert rv == ["bull", "bull", "bull", "bear", "bear", "bear", "bull", "bull"]  # 01-02 ~ 01-11
    assert tl[tl["mode"] == "realtime"]["ref_period"].iloc[0] == "2001-01-03"
    assert tl[tl["mode"] == "revised"]["ref_period"].iloc[0] == "2001-01-02"


def test_lt_filter_variant_15_10():
    states = run_model("lt_filter", {"kospi_daily": PX}, "KR").variants["15-10"]["state"].tolist()
    assert states == ["bull", "bull", "bear", "bear", "bear", "bear", "bull"]  # 01-03 ~ 01-11


def _realtime(out):
    tl = out.timeline
    return tl[tl["mode"] == "realtime"].reset_index(drop=True)


def _realtime_first(timeline):
    return timeline[timeline["mode"] == "realtime"].iloc[0]


def test_lt_filter_score_is_distance_from_the_current_spell_extreme():
    # 강세: 그 강세 구간 최고가 대비 낙폭 %, 약세: 그 약세 구간 최저가 대비 상승폭 %. 발동일에는 새 구간의
    # 극값이 그날 종가라 0이다
    rt = _realtime(run_model("lt_filter", {"kospi_daily": PX}, "KR"))
    assert rt["score"].round(10).tolist() == [0.0, 0.0, -12.0, 0.0, 0.0, 15.0, 0.0]


def test_lt_filter_indicators_show_the_crossing_on_the_trigger_day():
    ind = run_model("lt_filter", {"kospi_daily": PX}, "KR").indicators
    assert set(ind["mode"]) == {"realtime"}
    wide = ind.pivot(index="date", columns="indicator", values="value")
    assert list(wide.index) == list(PX.index[2:])  # 상태가 정해진 날부터
    # 반대쪽 극값은 직전 구간 값으로 둔다 — 발동일의 낙폭(−15.2)·상승폭(+21)이 임계를 넘는 것이 보인다
    assert wide["running_peak"].tolist() == [121, 125, 125, 125, 125, 125, 121]
    assert wide["running_trough"].tolist() == [100, 100, 100, 106, 100, 100, 100]
    assert wide["drawdown_pct"].round(10).tolist() == [0, 0, -12, -15.2, -20, -8, 0]
    assert wide["rise_pct"].round(10).tolist() == [21, 25, 10, 0, 0, 15, 21]
    assert set(wide["drawdown_threshold"]) == {-15.0} and set(wide["rise_threshold"]) == {20.0}


def test_lt_filter_decision_dates_follow_the_close_publication():
    kr = run_model("lt_filter", {"kospi_daily": PX}, "KR").timeline
    us = run_model("lt_filter", {"spx_daily": PX}, "US").timeline
    assert _realtime_first(kr)["decision_date"] == pd.Timestamp("2001-01-03 18:00")
    assert _realtime_first(us)["decision_date"] == pd.Timestamp("2001-01-04 07:00")
    revised = kr[kr["mode"] == "revised"]
    # 사후 행의 판정 시각은 그 거래일 종가의 공표 시각이다. 사후 행에는 점수를 두지 않는다
    assert revised["decision_date"].iloc[0] == pd.Timestamp("2001-01-02 18:00")
    assert revised["score"].isna().all()
    assert (kr["vintage_quality"] == "market").all() and (kr["flags"] == "").all()


def test_lt_filter_can_start_bear_and_dates_back_from_the_latest_peak_day():
    # 첫 관측 이후 최고가 × 0.85 이하가 먼저 오면 약세로 시작한다(88 ≤ 104 × 0.85 = 88.4).
    # 최고가 104가 두 번 나오면 마지막 날(01-03)이 극값일이다 — 사후 약세는 그 다음 날(01-04)부터
    px = pd.Series(
        [100, 104, 104, 95, 88, 90], dtype=float, index=pd.bdate_range("2001-01-01", periods=6)
    )
    tl = run_model("lt_filter", {"kospi_daily": px}, "KR").timeline
    rt, rv = tl[tl["mode"] == "realtime"], tl[tl["mode"] == "revised"]
    assert dict(zip(rt["ref_period"], rt["state"])) == {"2001-01-05": "bear", "2001-01-08": "bear"}
    assert rv["ref_period"].tolist() == ["2001-01-04", "2001-01-05", "2001-01-08"]
    assert set(rv["state"]) == {"bear"}


def test_lt_filter_bull_peak_is_tracked_from_its_own_start():
    # (15, 15): 100 → 86 → 99에서 강세(86 × 1.15 = 98.9). 강세 구간의 최고가는 99이지 저점 앞의 100이
    # 아니다 — 84.5는 99 대비 −14.6%라 강세로 남고 84.1(−15.05%)에서 약세로 바뀐다
    px = pd.Series(
        [100, 86, 99, 84.5, 84.1], dtype=float, index=pd.bdate_range("2001-01-01", periods=5)
    )
    frame = run_model("lt_filter", {"kospi_daily": px}, "KR").variants["15-15"]
    assert frame["state"].tolist() == ["bull", "bull", "bear"]
    assert frame["ref_period"].tolist() == ["2001-01-03", "2001-01-04", "2001-01-05"]


def test_lt_filter_close_exactly_at_the_threshold_does_not_switch():
    # 원문 식의 엄격 부등호: 임계와 꼭 같은 종가 — 시작 전 120 = 100 × 1.2, 강세 중 106.25 = 125 × 0.85,
    # 약세 중 120 = 100 × 1.2 — 에서는 바꾸지 않고, 임계를 넘은 다음 종가에서 바꾼다
    px = pd.Series(
        [100, 120, 125, 106.25, 106.2, 100, 120, 120.5],
        dtype=float,
        index=pd.bdate_range("2001-01-01", periods=8),
    )
    out = run_model("lt_filter", {"kospi_daily": px}, "KR")
    rt = _realtime(out)
    assert rt["ref_period"].iloc[0] == "2001-01-03"  # 01-02의 120으로는 시작 상태를 정하지 않는다
    assert rt["state"].tolist() == ["bull", "bull", "bear", "bear", "bear", "bull"]  # 01-03 ~ 01-10
    wide = out.indicators.pivot(index="date", columns="indicator", values="value")
    assert wide.loc["2001-01-04", "drawdown_pct"] == -15.0  # 임계와 같아 강세로 남는다
    assert wide.loc["2001-01-09", "rise_pct"] == 20.0  # 임계와 같아 약세로 남는다


def test_lt_filter_path_gives_both_lanes_for_any_filter():
    # 변형 표에는 실시간 행만 담는다 — 변형의 사후 이력(재현 검증 등)은 lt_filter_path로 얻는다.
    # 01-10의 115(= 100 × 1.15)에서는 바뀌지 않고 01-11에 강세가 되며, 사후는 01-10부터로 소급한다
    path = lt_filter_path(PX, rise_pct=15, fall_pct=10)
    up, down = "bull", "bear"
    assert path["realtime"].tolist() == [None, None, up, up, down, down, down, down, up]
    assert path["revised"].tolist() == [None, up, up, up, down, down, down, up, up]


def test_lt_filter_emits_every_variant_even_before_the_first_decision():
    flat = pd.Series(100.0, index=pd.bdate_range("2001-01-01", periods=5))
    out = run_model("lt_filter", {"kospi_daily": flat}, "KR")
    assert out.timeline.empty and out.indicators.empty
    assert sorted(out.variants) == ["15-10", "15-15", "20-10"]  # 기본 20-15는 timeline에 있다
    for frame in out.variants.values():
        assert frame.empty and list(frame.columns) == TIMELINE_COLUMNS


@pytest.mark.parametrize("region, key", [("KR", "kospi_daily"), ("US", "spx_daily")])
def test_lt_filter_long_history_keeps_both_lanes_in_step(region, key):
    out = run_model("lt_filter", {key: synthetic_daily_prices()}, region)
    tl = out.timeline
    rt, rv = tl[tl["mode"] == "realtime"], tl[tl["mode"] == "revised"]
    assert set(rt["state"]) == {"bull", "bear"}  # 합성 2008 급락
    assert rv["ref_period"].iloc[0] < rt["ref_period"].iloc[0]
    assert rv["ref_period"].iloc[-1] == rt["ref_period"].iloc[-1]

    def spells(states):
        return [s for i, s in enumerate(states) if i == 0 or states[i - 1] != s]

    # 사후 이력은 실시간 전환을 앞당겨 적을 뿐이다 — 구간의 순서와 개수가 같다
    assert spells(rt["state"].tolist()) == spells(rv["state"].tolist())
    for frame in out.variants.values():
        assert set(frame["mode"]) == {"realtime"} and set(frame["state"]) == {"bull", "bear"}


def test_lt_filter_rejects_revised_closes_and_non_positive_prices():
    s = as_market_series("kospi_daily", PX, "KR")
    # 같은 종가일의 늦은 빈티지(정정) — 마지막 것을 고르면 판정 뒤에 나온 값을 쓰게 된다
    late = s.obs.iloc[[3]].assign(available_at=s.obs["available_at"].iloc[3] + pd.offsets.Day(2))
    revised = PitSeries("kospi_daily", pd.concat([s.obs, late], ignore_index=True))
    with pytest.raises(ValueError, match="빈티지 하나"):
        run_model("lt_filter", {"kospi_daily": revised}, "KR")
    with pytest.raises(ValueError, match="양수"):
        run_model("lt_filter", {"kospi_daily": PX.where(PX.index != PX.index[4], 0.0)}, "KR")


def test_lt_filter_spec():
    spec = registry.get_model("lt_filter").spec
    assert spec.variants == ("20-15", "20-10", "15-15", "15-10")
    assert spec.revised_policy == "separate"
    assert (spec.cadence.value, spec.kind.value, spec.question.value) == ("daily", "rule", "market")
    assert spec.regions == ("KR", "US")
    assert {s.code: s.scale_value for s in spec.states} == {"bull": "bull", "bear": "bear"}
    assert [(i.id, i.availability) for i in spec.inputs] == [
        ("kospi_daily", "kr_close"),
        ("spx_daily", "us_close"),
    ]
    assert [(t.id, t.kind) for t in spec.fidelity_targets] == [("lt2002_table1", "descriptive")]
    evidence = {s.url: s.evidence.value for s in spec.sources}
    # 조사 노트 카드의 태그 그대로: 게재본(초록만 확인) 2차, 작업 논문 아카이브 사본 원문(사본)
    assert evidence["https://doi.org/10.1198/073500104000000136"] == "2차"
    assert "원문(사본)" in evidence.values()  # 2002-07 작업 논문판 아카이브 사본
    assert "종가 < 최고가 × (1 − λ₂)" in spec.rule_ko  # 원문 식의 엄격 부등호
    assert "종가 > 최저가 × (1 + λ₁)" in spec.rule_ko
    limitations = " ".join(spec.limitations_ko)
    assert "설계 판단" in limitations
    assert "^GSPC·KOSPI는 배당 미포함 가격지수(원문은 배당 포함)" in limitations
    assert spec.score is not None
    assert sorted(value for _, value in spec.score.thresholds) == [-15.0, 20.0]  # 기본 20-15
