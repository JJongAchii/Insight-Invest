"""월간 시장 규칙 — tsmom(Moskowitz·Ooi·Pedersen 2012)·ghm_cycle(Goulding·Harvey·Mazzoleni 2023)·
cgh_state(Cooper·Gutierrez·Hameed 2004).

초과수익 = 월 가격수익 − 무위험 수익(전월 평균 금리 ÷ 1200). 창은 달력 달 m−k+1 … m이고, 창 안에 빠진 달이
있으면 그 달은 판정하지 않는다(0이나 앞 값으로 채우지 않는다).
"""

import numpy as np
import pandas as pd
import pytest

from module.regimes import registry
from module.regimes.models.market import ghm_states
from module.regimes.store import TIMELINE_COLUMNS
from module.regimes.testing import run_model, run_monthly

RATE_RULES = ("tsmom", "ghm_cycle")
MONTHLY_RULES = ("tsmom", "ghm_cycle", "cgh_state")
KEYS = {"KR": ("kospi_daily", "cd91_monthly"), "US": ("spx_daily", "tb3ms_monthly")}


def _closes(values, start="2001-01"):
    """달마다 마지막 영업일 종가 하나 — 월말 종가 표가 그대로 쓴다."""
    index = pd.date_range(f"{start}-01", periods=len(values), freq="BME")
    return pd.Series(values, dtype=float, index=index)


def _rates(values, start="2001-01"):
    """참조월(월초 index)마다 연 % 금리."""
    return pd.Series(
        values, dtype=float, index=pd.date_range(f"{start}-01", periods=len(values), freq="MS")
    )


def _months(first, last):
    return [str(p) for p in pd.period_range(first, last, freq="M")]


def _with_rate(region, closes, rates):
    index_key, rate_key = KEYS[region]
    return {index_key: closes, rate_key: rates}


# ---- ghm_cycle: SLOW(12개월 평균 초과수익) × FAST(당월 초과수익) -------------------------------------


def test_ghm_cycle_four_states_hand():
    # 12개월 평균 초과수익 부호 × 당월 부호 — 손으로 만든 월 초과수익 열
    ex = [0.01] * 12 + [-0.02] + [-0.05] * 12 + [0.03]
    states = ghm_states(pd.Series(ex, index=pd.period_range("2001-01", periods=len(ex), freq="M")))
    assert states[pd.Period("2001-12", "M")] == "bull_phase"
    # 12개월 평균 (0.11-0.02)/12 > 0, 당월 < 0
    assert states[pd.Period("2002-01", "M")] == "correction"
    assert states[pd.Period("2003-01", "M")] == "bear_phase"
    assert states[pd.Period("2003-02", "M")] == "rebound"


def test_ghm_states_need_twelve_months_and_skip_windows_with_a_missing_month():
    ex = pd.Series(0.01, index=pd.period_range("2001-01", periods=30, freq="M"))
    states = ghm_states(ex.drop(pd.Period("2002-03", "M")))
    # 첫 판정은 12개월이 찬 2001-12. 2002-03을 품은 창(끝 달 2002-03 … 2003-02)은 판정하지 않는다 — 앞의 값
    # 12개로 창을 늘이지 않는다
    assert [str(p) for p in states.index] == _months("2001-12", "2002-02") + _months(
        "2003-03", "2003-06"
    )
    assert set(states) == {"bull_phase"}


@pytest.mark.parametrize(
    "ex, state",
    [
        ([0.0] * 12, "bull_phase"),  # 평균 0·당월 0 — 둘 다 0 이상
        ([0.25, -0.25] * 6, "correction"),  # 평균이 정확히 0이면 SLOW 매수, 당월 음
        ([-0.25] * 11 + [0.0], "rebound"),  # 평균 음, 당월이 정확히 0이면 FAST 매수
    ],
)
def test_ghm_cycle_zero_counts_as_nonnegative(ex, state):
    # 원문 식 (1)·(2): 12개월 평균이 0 이상이면 SLOW, 당월이 0 이상이면 FAST가 매수 — 0은 매수 쪽이다
    index = pd.period_range("2001-01", periods=12, freq="M")
    assert ghm_states(pd.Series(ex, index=index)).tolist() == [state]


def test_ghm_cycle_rows_and_indicators():
    # 금리 0이면 초과수익 = 가격수익. 12개월 +2%씩 오른 뒤 2002-02에 −3%: 2002-01 강세, 2002-02 조정
    closes = _closes(list(100.0 * 1.02 ** np.arange(13)) + [100.0 * 1.02**12 * 0.97])
    out = run_model("ghm_cycle", _with_rate("KR", closes, _rates([0.0] * 13)), "KR")
    tl = out.timeline
    assert tl["ref_period"].tolist() == ["2002-01", "2002-02"]
    assert tl["state"].tolist() == ["bull_phase", "correction"]
    assert tl["score"].isna().all()  # 두 부호가 함께 정해 점수가 없다
    assert (tl["vintage_quality"] == "market").all() and (tl["flags"] == "").all()
    wide = out.indicators.pivot(index="date", columns="indicator", values="value")
    assert list(wide.index) == [pd.Timestamp("2002-01-31"), pd.Timestamp("2002-02-28")]
    assert wide["slow_mean_excess_12m"].tolist() == pytest.approx([2.0, (11 * 2.0 - 3.0) / 12])
    assert wide["fast_excess_1m"].tolist() == pytest.approx([2.0, -3.0])
    assert set(out.indicators["mode"]) == {"realtime"}


# ---- tsmom: 과거 12개월 누적 초과수익의 부호 ---------------------------------------------------------


def test_tsmom_waits_for_risk_free_history():
    out = run_monthly("tsmom", region="KR", px_start="1990-01-03", rf_start="1991-03-01")
    # 첫 초과수익 1991-04, 12개월 누적은 1992-03부터
    assert out.timeline["ref_period"].iloc[0] == "1992-03"


@pytest.mark.parametrize("region", ["KR", "US"])
def test_tsmom_sign_zero_is_down(region):
    # 종가가 그대로이고 금리가 0이면 12개월 누적 초과수익이 정확히 0 → 하락 추세(원문 sign(0) = 0은 포지션
    # 없음 — 두 상태만 두므로 0은 하락, 설계 판단). 다음 달 1% 오르면 0보다 커 상승 추세다
    inputs = _with_rate(region, _closes([100.0] * 13 + [101.0]), _rates([0.0] * 13))
    tl = run_model("tsmom", inputs, region).timeline
    assert tl["ref_period"].tolist() == ["2002-01", "2002-02"]
    assert tl["state"].tolist() == ["down", "up"]
    assert tl["score"].iloc[0] == 0.0 and tl["score"].iloc[1] == pytest.approx(1.0)


def test_tsmom_compounds_monthly_excess_over_the_previous_month_rate():
    # 지수는 매달 0.5% 올라 12개월 가격수익이 +6.2%지만 금리가 연 12%(월 1%) → 월 초과수익 −0.5%, 12개월 누적
    # 0.995¹² − 1 = −5.84%(단순 합 −6%가 아니다)로 하락 추세. 2002-01 금리(연 120%)는 2002-02 초과수익에만
    # 쓰이므로 이 창에 없다 — 당월 금리를 쓰면 누적이 크게 달라진다
    closes = _closes(100.0 * 1.005 ** np.arange(13))
    out = run_model("tsmom", _with_rate("KR", closes, _rates([12.0] * 12 + [120.0])), "KR")
    tl = out.timeline
    assert tl["ref_period"].tolist() == ["2002-01"] and tl["state"].tolist() == ["down"]
    assert tl["score"].iloc[0] == pytest.approx((0.995**12 - 1) * 100, abs=1e-9)
    wide = out.indicators.pivot(index="date", columns="indicator", values="value")
    assert wide.loc[pd.Timestamp("2002-01-31"), "cum_excess_12m"] == tl["score"].iloc[0]
    assert set(wide["threshold"]) == {0.0}


@pytest.mark.parametrize("model_id", ["tsmom", "ghm_cycle"])
@pytest.mark.parametrize("region", ["KR", "US"])
def test_rate_rule_rows_are_market_quality(model_id, region):
    # R38: 지수(market) + 무위험 금리(market) → 행 품질 market(R21 약한 쪽) — 배지 대상 구간이다
    tl = run_monthly(model_id, region)
    assert len(tl.timeline) > 0
    assert set(tl.timeline["vintage_quality"]) == {"market"}


def test_tsmom_rows_decide_at_the_month_end_close_publication():
    closes, rates = _closes([100.0] * 13 + [101.0]), _rates([0.0] * 13)
    kr = run_model("tsmom", _with_rate("KR", closes, rates), "KR").timeline
    us = run_model("tsmom", _with_rate("US", closes, rates), "US").timeline
    # KRX 종가 18:00 KST, 미국 종가는 다음 날 07:00 KST(2002-01-31 목 → 02-01 07:00)
    assert kr["decision_date"].tolist() == [
        pd.Timestamp("2002-01-31 18:00"),
        pd.Timestamp("2002-02-28 18:00"),
    ]
    assert us["decision_date"].tolist() == [
        pd.Timestamp("2002-02-01 07:00"),
        pd.Timestamp("2002-03-01 07:00"),
    ]
    for tl in (kr, us):
        assert list(tl.columns) == TIMELINE_COLUMNS
        assert (tl["mode"] == "realtime").all() and (tl["flags"] == "").all()
        assert (tl["vintage_quality"] == "market").all()  # 지수 market + 금리 market(R38) → market


@pytest.mark.parametrize("model_id", RATE_RULES)
def test_rate_rules_skip_windows_with_a_month_without_excess_return(model_id):
    # 2001-06 금리가 없으면 2001-07 초과수익 행이 없다. 그 달을 품은 창(끝 달 2001-07 … 2002-06)은 판정하지
    # 않고, 0으로 채우거나 앞의 행 12개로 창을 늘이지 않는다
    rates = _rates([5.0] * 25).drop(pd.Timestamp("2001-06-01"))
    closes = _closes(100.0 * 1.01 ** np.arange(25))
    tl = run_model(model_id, _with_rate("KR", closes, rates), "KR").timeline
    assert tl["ref_period"].tolist() == _months("2002-07", "2003-01")


@pytest.mark.parametrize(
    "model_id, region, px_start, rf_start, first",
    [
        ("tsmom", "KR", "1990-01-03", "1991-03-01", "1992-03"),
        ("ghm_cycle", "KR", "1990-01-03", "1991-03-01", "1992-03"),
        # 미국: ^GSPC는 1927-12-30부터지만 TB3MS가 1934-01부터라 첫 초과수익 1934-02, 첫 판정 1935-01
        ("tsmom", "US", "1927-12-30", "1934-01-01", "1935-01"),
        ("ghm_cycle", "US", "1927-12-30", "1934-01-01", "1935-01"),
        # cgh_state는 금리를 쓰지 않는다 — 첫 월말 종가 36개월 뒤
        ("cgh_state", "KR", "1990-01-03", "1991-03-01", "1993-01"),
        ("cgh_state", "US", "1927-12-30", "1934-01-01", "1930-12"),
    ],
)
def test_first_decisions_follow_each_input_history(model_id, region, px_start, rf_start, first):
    out = run_monthly(model_id, region=region, px_start=px_start, rf_start=rf_start)
    refs = out.timeline["ref_period"]
    assert refs.iloc[0] == first
    assert refs.tolist() == _months(first, "2010-12")  # 그 뒤로는 빈 달 없이 매달 판정한다


# ---- cgh_state: 과거 36개월 지수 수익 ≥ 0 -------------------------------------------------------------


@pytest.mark.parametrize("region", ["KR", "US"])
def test_cgh_state_uses_36_month_price_return_ge_zero(region):
    # 37개 월말 종가가 모두 100이면 2004-01의 36개월 수익은 정확히 0 → UP(원문: 0 이상이면 UP). 2004-02에 99로
    # 내리면 −1% → DOWN. 입력은 지수 하나 — 무위험 수익을 빼지 않는다
    out = run_model("cgh_state", {KEYS[region][0]: _closes([100.0] * 37 + [99.0])}, region)
    tl = out.timeline
    # 36개월 수익에는 월말 종가 37개가 필요하다 — 첫 판정은 2004-01
    assert tl["ref_period"].tolist() == ["2004-01", "2004-02"]
    assert tl["state"].tolist() == ["up", "down"]
    assert tl["score"].iloc[0] == 0.0 and tl["score"].iloc[1] == pytest.approx(-1.0)
    assert (tl["vintage_quality"] == "market").all() and (tl["flags"] == "").all()
    wide = out.indicators.pivot(index="date", columns="indicator", values="value")
    assert wide["cum_return_36m"].tolist() == tl["score"].tolist()
    assert set(wide["threshold"]) == {0.0}


def test_cgh_state_tie_after_a_moving_path_is_exactly_zero_and_up():
    # 오르내린 뒤 같은 종가로 돌아오면(2001-01·2003-01·2004-01 모두 17.66) 36개월·12개월 수익은 정확히 0 → UP.
    # 월 수익을 곱해 쌓으면 반올림 잔차(±1e−16)가 남아 DOWN이 될 수 있다 — 두 끝 종가의 비로 잰다
    path = np.round(17.66 * np.exp(0.05 * np.sin(1.1 * np.arange(37))), 2)
    path[[0, 24, 36]] = 17.66
    assert len(set(path)) > 10  # 평탄하지 않은 경로
    out = run_model("cgh_state", {"kospi_daily": _closes(path)}, "KR")
    for frame in (out.timeline, out.variants["12"]):
        row = frame.set_index("ref_period").loc["2004-01"]
        assert row["state"] == "up" and row["score"] == 0.0


def test_cgh_state_variant_12_uses_the_one_year_window():
    # 2001-01 100 → 2001-02부터 150 → 2003-02부터 105. 2004-01은 36개월 +5%라 UP, 12개월(2003-01의 150
    # 대비) −30%라 변형 12에서는 DOWN이다
    out = run_model(
        "cgh_state", {"kospi_daily": _closes([100.0] + [150.0] * 24 + [105.0] * 12)}, "KR"
    )
    assert out.timeline["ref_period"].tolist() == ["2004-01"]
    assert out.timeline["state"].tolist() == ["up"]
    assert out.timeline["score"].iloc[0] == pytest.approx(5.0)
    one_year = out.variants["12"]
    assert list(one_year.columns) == TIMELINE_COLUMNS and set(one_year["mode"]) == {"realtime"}
    assert one_year["ref_period"].tolist() == _months("2002-01", "2004-01")
    # 2003-01은 12개월 수익이 정확히 0(150 → 150)이라 UP, 2003-02부터 −30%라 DOWN
    assert one_year["state"].tolist() == ["up"] * 13 + ["down"] * 12
    assert one_year["score"].iloc[-1] == pytest.approx(-30.0)
    # 지표는 기본 변형(36개월)만 낸다
    assert set(out.indicators["indicator"]) == {"cum_return_36m", "threshold"}


def test_cgh_state_skips_windows_with_a_month_without_close():
    # 2001-06 월말 종가가 없으면(자료 구멍) 2001-06·2001-07 월 수익이 없다. 그 달을 품은 창은 판정하지 않는다 —
    # 변형 12의 첫 판정은 2001-08 … 2002-07 창이다
    closes = _closes([100.0 + i for i in range(24)]).drop(pd.Timestamp("2001-06-29"))
    out = run_model("cgh_state", {"kospi_daily": closes}, "KR")
    assert out.timeline.empty  # 36개월 창은 아직 없다
    assert out.variants["12"]["ref_period"].tolist() == _months("2002-07", "2002-12")


def test_cgh_state_emits_the_variant_even_before_its_first_decision():
    out = run_model("cgh_state", {"spx_daily": _closes([100.0] * 12)}, "US")
    assert out.timeline.empty and out.indicators.empty
    assert sorted(out.variants) == ["12"]  # 기본 36은 timeline에 있다
    assert out.variants["12"].empty and list(out.variants["12"].columns) == TIMELINE_COLUMNS


# ---- 세 규칙 공통 -------------------------------------------------------------------------------------


@pytest.mark.parametrize("model_id", MONTHLY_RULES)
def test_monthly_rules_reject_non_positive_month_end_closes(model_id):
    closes = _closes([100.0] * 12 + [0.0] + [100.0] * 24)
    inputs = {"kospi_daily": closes}
    if model_id in RATE_RULES:
        inputs = _with_rate("KR", closes, _rates([1.0] * 37))
    with pytest.raises(ValueError, match="양수"):
        run_model(model_id, inputs, "KR")


def test_monthly_rule_specs():
    specs = {model_id: registry.get_model(model_id).spec for model_id in MONTHLY_RULES}
    for spec in specs.values():
        assert (spec.cadence.value, spec.kind.value, spec.question.value) == (
            "monthly",
            "rule",
            "market",
        )
        assert spec.revised_policy == "same" and spec.regions == ("KR", "US")
        assert "설계 판단" in " ".join(spec.limitations_ko)
        assert "배당 미포함" in " ".join(spec.limitations_ko)
    # 질문 척도 대응(계획에 고정 — 결과를 보고 바꾸지 않는다)
    scale = {
        model_id: {s.code: s.scale_value for s in spec.states} for model_id, spec in specs.items()
    }
    assert scale["tsmom"] == scale["cgh_state"] == {"up": "bull", "down": "bear"}
    assert scale["ghm_cycle"] == {
        "bull_phase": "bull",
        "correction": "uncertain",
        "bear_phase": "bear",
        "rebound": "uncertain",
    }
    # 입력: 지역 지수 + 무위험 금리(KR CD 91일 15일 공표, US TB3MS 5일 공표)
    index_inputs = [("kospi_daily", "kr_close"), ("spx_daily", "us_close")]
    rate_inputs = [
        ("cd91_monthly", "monthly_lag_market:15"),
        ("tb3ms_monthly", "monthly_lag_market:5"),
    ]
    for model_id in RATE_RULES:
        assert [
            (i.id, i.availability) for i in specs[model_id].inputs
        ] == index_inputs + rate_inputs
        model = registry.get_model(model_id)
        assert (model.inputs("KR"), model.inputs("US")) == (KEYS["KR"], KEYS["US"])
    assert [(i.id, i.availability) for i in specs["cgh_state"].inputs] == index_inputs
    cgh = registry.get_model("cgh_state")
    assert (cgh.inputs("KR"), cgh.inputs("US")) == (("kospi_daily",), ("spx_daily",))
    # 변형·점수
    assert specs["cgh_state"].variants == ("36", "12")
    assert specs["tsmom"].variants == specs["ghm_cycle"].variants == ()
    assert specs["ghm_cycle"].score is None
    for model_id in ("tsmom", "cgh_state"):
        assert specs[model_id].score.unit == "%"
        assert specs[model_id].score.thresholds == (("기준", 0.0),)
    # 재현 목표(설계 §10.1)
    targets = {m: [(t.id, t.kind) for t in spec.fidelity_targets] for m, spec in specs.items()}
    assert targets == {
        "tsmom": [],
        "ghm_cycle": [("ghm2023_shares", "descriptive"), ("ghm2023_sharpe", "performance")],
        "cgh_state": [("cgh2004_down_months", "descriptive")],
    }
    ghm_text = " ".join(t.description_ko for t in specs["ghm_cycle"].fidelity_targets)
    for number in ("48.3%", "16.7%", "35.0%", "63.0%", "55.0%", "0.38", "0.51"):
        assert number in ghm_text
    cgh_text = specs["cgh_state"].fidelity_targets[0].description_ko
    assert "124" in cgh_text and "798" in cgh_text and "219" in cgh_text
    # 증거 등급(조사 노트 태그·계획)
    evidence = {m: {s.url: s.evidence.value for s in spec.sources} for m, spec in specs.items()}
    # R24: 저자가 올린 게재본은 원문이다(원문(사본)은 WP·아카이브·추출본)
    assert evidence["tsmom"] == {
        "https://pages.stern.nyu.edu/~lpederse/papers/TimeSeriesMomentum.pdf": "원문"
    }
    assert evidence["ghm_cycle"] == {
        "https://people.duke.edu/~charvey/Research/Published_Papers/"
        "P158_Momentum_turning_points.pdf": "원문"
    }
    assert evidence["cgh_state"] == {
        "https://doi.org/10.1111/j.1540-6261.2004.00665.x": "2차",
        "https://web.archive.org/web/20100108060720/"
        "http://home.business.utah.edu:80/finmc/JOFI_12.pdf": "원문(사본)",
    }
    # 원문 확인 결과를 규칙 설명에 적는다
    assert "§4" in specs["tsmom"].rule_ko and "sign" in specs["tsmom"].rule_ko
    assert "식 (1)" in specs["ghm_cycle"].rule_ko and "산술 평균" in specs["ghm_cycle"].rule_ko
    assert "t−36" in specs["cgh_state"].rule_ko and "m+1" in specs["cgh_state"].rule_ko
