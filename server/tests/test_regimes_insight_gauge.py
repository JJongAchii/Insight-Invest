"""insight_gauge — 현행 리스크오프 게이지(module.regime.risk_gauge)의 시점 이력.

실시간 이력은 판정 시각까지 공표된 관측만으로 잰 백분위(확장창)라, 그때까지 공표된 자료로 현행 화면을 돌린 값과
같아야 한다. 사후 이력은 현행 화면 방식(전체 이력 백분위)이라 마지막 판정이 지금 화면의 점수와 같아야 한다.
"""

import numpy as np
import pandas as pd
import pytest

from module import regime
from module.regimes import registry
from module.regimes.models import insight
from module.regimes.pit.calendar import MonthlyLag, fred_daily_available, us_close_available
from module.regimes.pit.series import PitSeries
from module.regimes.spec import Cadence, Evidence, Fidelity, Kind, Question
from module.regimes.testing import (
    as_market_series,
    run_model,
    synthetic_daily_prices,
    synthetic_monthly,
)

# 현행 화면 구성요소 순서(금리차·HY·VIX·실업률)
INDICATORS = ("t10y2y_score", "hy_rel_score", "vix_score", "unrate_gap_score")
DAYS = pd.bdate_range("2005-01-03", "2012-12-31")
SEVEN = np.timedelta64(7, "h")  # pd.Timedelta(hours=…)는 이 numpy에서 DeprecationWarning을 낸다


def _walk(seed: int, start: float, step: float) -> pd.Series:
    rng = np.random.default_rng(seed)
    return pd.Series(start + np.cumsum(step * rng.standard_normal(len(DAYS))), index=DAYS)


def _holidays(series: pd.Series, every: int) -> pd.Series:
    """FRED 일간처럼 쉬는 날을 빈 값(NaN)으로 둔다 — 현행 화면은 dropna로 버린다."""
    out = series.copy()
    out.iloc[::every] = np.nan
    return out


# FRED 금리차·VIX는 소수 둘째 자리, 실업률은 소수 첫째 자리라 같은 값(동률)이 많다
T10Y2Y = _holidays(_walk(81, 1.0, 0.03).round(2), every=23)
VIX = _holidays(_walk(82, 20.0, 0.5).clip(lower=9.0).round(2), every=29)
# HYG는 실제처럼 IEF보다 늦게(2007-04) 시작한다. IEF는 HYG만 있는 날이 생기게 이틀을 뺀다
HYG = synthetic_daily_prices("2007-04-11", "2012-12-31", seed=83)
IEF = synthetic_daily_prices(
    "2005-01-03", "2012-12-31", seed=84, drift=0.0001, vol=0.004, crash=None
).drop(DAYS[[1000, 1500]])
UNRATE = synthetic_monthly("2003-01-01", "2012-11-01", seed=85, level=5.0, vol=0.15).round(1)
INPUTS = {
    "t10y2y_daily": T10Y2Y,
    "hyg_daily": HYG,
    "ief_daily": IEF,
    "vix_daily": VIX,
    "unrate_monthly": UNRATE,
}
# HYG−IEF 상대수익이 있는 날 — 두 종가가 다 있는 날 가운데 127번째부터
JOINT = pd.concat([HYG, IEF], axis=1).dropna().index[126:]


@pytest.fixture(scope="module")
def gauge():
    return run_model("insight_gauge", INPUTS, "US")


def _lane(out, mode: str) -> pd.DataFrame:
    return out.timeline[out.timeline["mode"] == mode].reset_index(drop=True)


def _component_scores(out) -> pd.DataFrame:
    wide = out.indicators.pivot(index="date", columns="indicator", values="value")
    return wide[list(INDICATORS)]


def _patch_current_screen(monkeypatch, inputs):
    """현행 risk_gauge가 읽는 원천을 합성 입력으로 바꾼다. HY OAS는 없다(화면은 상대수익으로 대신 표시한다)."""
    fred = {
        "T10Y2Y": inputs["t10y2y_daily"],
        "VIXCLS": inputs["vix_daily"],
        "UNRATE": inputs["unrate_monthly"],
    }
    wide = pd.DataFrame({"HYG": inputs["hyg_daily"], "IEF": inputs["ief_daily"]})
    monkeypatch.setattr(regime, "_fred", lambda key: fred[key])
    monkeypatch.setattr(regime, "_hyg_ief", lambda: wide)


def _published_by(inputs, when: pd.Timestamp) -> dict[str, pd.Series]:
    """when(KST)까지 공표된 관측만 남긴다 — 공표 시각 규칙은 로더와 같다."""
    rules = {
        "t10y2y_daily": fred_daily_available,
        "vix_daily": fred_daily_available,
        "hyg_daily": us_close_available,
        "ief_daily": us_close_available,
        "unrate_monthly": MonthlyLag(12).available,
    }
    return {key: series[rules[key](series.index) <= when] for key, series in inputs.items()}


def _first_ready() -> pd.Timestamp:
    """구성요소 관측이 일간은 252개, 실업률 갭은 24개 공표된 첫 07:00 — 넷 가운데 가장 늦은 것."""
    return max(
        fred_daily_available(T10Y2Y.dropna().index)[251],
        fred_daily_available(VIX.dropna().index)[251],
        us_close_available(JOINT)[251],
        MonthlyLag(12).available(UNRATE.index[11:])[23] + SEVEN,
    )


def test_gauge_realtime_percentile_is_expanding():
    # 자기 자신 포함 그때까지의 관측 가운데 현재값보다 작은 비율: 3 → 0/1, 1 → 0/2, 2 → 1/3, 4 → 3/4
    assert insight.expanding_percentile([3.0, 1.0, 2.0, 4.0]) == pytest.approx(
        [0.0, 0.0, 100 / 3, 75.0]
    )
    # 동률이 많은 값 — 관측마다 그때까지의 표본에 현행 _percentile(작은 값만 센다)을 쓴 것과 비트까지 같다
    values = np.random.default_rng(7).integers(0, 5, 300).astype("float64")
    expected = [regime._percentile(pd.Series(values[: i + 1]), v) for i, v in enumerate(values)]
    np.testing.assert_array_equal(insight.expanding_percentile(values), expected)
    full = [regime._percentile(pd.Series(values), v) for v in values]
    np.testing.assert_array_equal(insight.full_percentile(values), full)


def test_gauge_revised_matches_current_risk_gauge_last_value(gauge, monkeypatch):
    _patch_current_screen(monkeypatch, INPUTS)
    current = regime.risk_gauge()
    assert _lane(gauge, "revised")["score"].iloc[-1] == pytest.approx(current["score"], rel=1e-9)
    # 마지막 판정에서는 모든 관측이 공표돼 있어 실시간(확장창)도 전체 이력과 같다
    assert _lane(gauge, "realtime")["score"].iloc[-1] == pytest.approx(current["score"], rel=1e-9)
    last = _component_scores(gauge).iloc[-1]
    assert list(last) == pytest.approx([c["score"] for c in current["components"]], rel=1e-9)


def test_gauge_realtime_row_is_current_screen_on_data_published_by_then(gauge, monkeypatch):
    realtime = _lane(gauge, "realtime")
    decided = pd.DatetimeIndex(realtime["decision_date"])
    # 월요일(KST)에는 일간 구성요소의 공표가 없다 — 실업률 갭만 새로 나온 날이다. 토요일은 HYG·IEF(금)와
    # FRED(목)가 같은 07:00에 함께 들어온다
    monday = int(np.flatnonzero(decided.dayofweek == 0)[0])
    saturday = int(np.flatnonzero(decided.dayofweek == 5)[0])
    n = len(realtime)
    for i in sorted({0, 1, saturday, max(monday - 1, 0), monday, n // 3, n // 2, n - 1}):
        when = decided[i]
        _patch_current_screen(monkeypatch, _published_by(INPUTS, when))
        # 백분위·가중·합산(내장 sum)까지 현행 화면과 같은 연산이라 비트까지 같다
        assert realtime.loc[i, "score"] == regime.risk_gauge()["score"], when


def test_gauge_revised_ranks_past_values_against_the_full_history(gauge, monkeypatch):
    revised = _lane(gauge, "revised")
    i = len(revised) // 3
    # 그 판정의 구성요소 값(그때까지 공표된 최신 값)
    _patch_current_screen(monkeypatch, _published_by(INPUTS, revised.loc[i, "decision_date"]))
    curve, rel, vix, gap = (c["signal_value"] for c in regime.risk_gauge()["components"])
    # 그 값을 전체 이력(판정 뒤 관측 포함)에서 잰다 — 현행 화면 방식
    px = pd.DataFrame({"HYG": HYG, "IEF": IEF}).dropna()
    rels = (
        (px["HYG"] / px["HYG"].shift(126) - 1) - (px["IEF"] / px["IEF"].shift(126) - 1)
    ).dropna()
    gaps = (UNRATE - UNRATE.rolling(12, min_periods=12).min()).dropna()
    scores = (
        100 - regime._percentile(T10Y2Y.dropna(), curve),
        100 - regime._percentile(rels, rel),
        regime._percentile(VIX.dropna(), vix),
        regime._percentile(gaps, gap),
    )
    assert revised.loc[i, "score"] == pytest.approx(sum(s * 0.25 for s in scores), rel=1e-9)
    # 미래가 섞인 사후 이력은 실시간과 다르다
    assert not np.allclose(_lane(gauge, "realtime")["score"], revised["score"])


def test_gauge_never_maps_to_crisis():
    spec = registry.get_model("insight_gauge").spec
    scale = {s.code: s.scale_value for s in spec.states}
    assert scale == {"low": "low", "neutral": "low", "high": "high"}
    # 끝 30거래일에 네 구성요소가 모두 역대 가장 위험한 쪽으로 간다 — 점수가 100 가까이 가도 '위기'가 아니다
    curve, vix, hyg, unrate = T10Y2Y.copy(), VIX.copy(), HYG.copy(), UNRATE.copy()
    curve.iloc[-30:] = np.linspace(-3.0, -3.3, 30)
    vix.iloc[-30:] = np.linspace(80.0, 95.0, 30)
    hyg.iloc[-30:] = hyg.iloc[-31] * np.linspace(0.95, 0.5, 30)
    unrate.iloc[-1] = unrate.iloc[-13:-1].max() + 5.0
    stressed = {
        **INPUTS,
        "t10y2y_daily": curve,
        "vix_daily": vix,
        "hyg_daily": hyg,
        "unrate_monthly": unrate,
    }
    out = run_model("insight_gauge", stressed, "US")
    last = _lane(out, "realtime").iloc[-1]
    assert last["score"] > 95 and last["state"] == "high"
    assert set(out.timeline["state"].map(scale)) == {"low", "high"}


def test_gauge_states_follow_the_current_screen_bands():
    # 현행 화면(RiskGauge.tsx): 35 미만 낮음, 35 이상 65 이하 중립, 65 초과 높음 — 반올림 전 점수로 가른다
    scores = np.array([0.0, 34.99, 35.0, 50.0, 65.0, 65.01, 100.0])
    assert list(insight.gauge_states(scores)) == [
        "low",
        "low",
        "neutral",
        "neutral",
        "neutral",
        "high",
        "high",
    ]


def test_first_0700_at_or_after_publication():
    published = pd.DatetimeIndex(
        ["2024-08-04 07:00", "2024-08-10 00:00", "2024-08-03 07:00:01", "2024-08-03 23:59"]
    )
    assert list(insight.gauge_decision_times(published)) == list(
        pd.DatetimeIndex(
            ["2024-08-04 07:00", "2024-08-10 07:00", "2024-08-04 07:00", "2024-08-04 07:00"]
        )
    )


def test_gauge_decides_at_0700_after_each_new_component_value(gauge):
    realtime = _lane(gauge, "realtime")
    decided = pd.DatetimeIndex(realtime["decision_date"])
    # 구성요소마다 새 값을 처음 쓰는 07:00: FRED 일간은 미국 날짜 + 2일 07:00, HYG−IEF는 두 종가가 다 있는
    # 날 + 1일 07:00, 실업률 갭은 참조월 다음 달 12일 00:00 공표 → 그날 07:00
    expected = (
        fred_daily_available(T10Y2Y.dropna().index)
        .union(fred_daily_available(VIX.dropna().index))
        .union(us_close_available(JOINT))
        .union(MonthlyLag(12).available(UNRATE.index[11:]) + SEVEN)
    )
    assert decided.equals(expected[expected >= _first_ready()])
    assert ((decided - decided.normalize()) == SEVEN).all()
    # ref_period는 판정 시각의 KST 날짜다
    assert (realtime["ref_period"] == decided.strftime("%Y-%m-%d")).all()


def test_gauge_components_keep_their_latest_value_between_releases(gauge):
    scores = _component_scores(gauge)
    changed = scores.diff().iloc[1:].ne(0)
    days = changed.index
    # 실업률 갭 점수는 실업률 공표일(다음 달 12일)에만 바뀔 수 있다
    releases = MonthlyLag(12).available(UNRATE.index)
    assert days[changed["unrate_gap_score"].to_numpy()].isin(releases).all()
    assert changed["unrate_gap_score"].any()
    # 월요일(KST)에는 일간 구성요소 점수가 그대로다(asof)
    mondays = changed[days.dayofweek == 0]
    assert len(mondays) and not mondays[["t10y2y_score", "hy_rel_score", "vix_score"]].any().any()


def test_gauge_rows_start_once_every_component_has_enough_history(gauge):
    ready = _first_ready()
    for mode in ("realtime", "revised"):
        assert _lane(gauge, mode)["decision_date"].iloc[0] == ready
    # 그 직전까지의 자료로는 행이 없다 — 0이나 기본 상태로 채우지 않는다
    early = run_model("insight_gauge", _published_by(INPUTS, ready - pd.offsets.Second(1)), "US")
    assert early.timeline.empty and early.indicators.empty


def test_gauge_row_contract(gauge):
    realtime, revised = _lane(gauge, "realtime"), _lane(gauge, "revised")
    assert len(realtime) > 1000
    # 사후 행은 실시간 행과 판정일·ref_period를 같이 쓴다(R14)
    assert realtime["decision_date"].equals(revised["decision_date"])
    assert realtime["ref_period"].equals(revised["ref_period"])
    t = gauge.timeline
    assert set(t["vintage_quality"]) == {"lag_rule"}  # 모든 행이 실업률(lag_rule)을 쓴다(R21)
    assert set(t["flags"]) == {""}
    assert (t["state"].to_numpy() == insight.gauge_states(t["score"].to_numpy())).all()
    # 지표는 실시간 구성요소 점수 넷(0~100)이고 판정일 날짜에 붙는다
    assert set(gauge.indicators["mode"]) == {"realtime"}
    scores = _component_scores(gauge)
    assert scores.index.equals(pd.DatetimeIndex(realtime["decision_date"]).normalize())
    assert ((scores >= 0) & (scores <= 100)).all().all()
    # 점수 = 구성요소 점수의 동일가중 평균
    assert realtime["score"].to_numpy() == pytest.approx(scores.mean(axis=1).to_numpy(), rel=1e-12)


def test_gauge_rejects_inputs_published_out_of_order():
    # 위치 기준 창(126거래일·12개월)을 판정일마다 앞부분으로 자르려면 공표 시각이 참조일 순서를 따라야 한다
    obs = as_market_series("hyg_daily", HYG, "US").obs.copy()
    obs.loc[5, "available_at"] = obs.loc[6, "available_at"] + pd.offsets.Day(1)
    with pytest.raises(ValueError, match="hyg_daily"):
        run_model("insight_gauge", {**INPUTS, "hyg_daily": PitSeries("hyg_daily", obs)}, "US")


def test_insight_gauge_spec():
    model = registry.get_model("insight_gauge")
    spec = model.spec
    assert (spec.question, spec.regions, spec.cadence, spec.kind, spec.fidelity) == (
        Question.STRESS,
        ("US",),
        Cadence.DAILY,
        Kind.RULE,
        Fidelity.F5,
    )
    assert spec.revised_policy == "separate"
    # F5 자체 규칙: 출처는 현행 게이지 자체(입력 자료 출처는 InputSpec에 둔다, R32)
    assert [(r.url, r.evidence) for r in spec.sources] == [
        ("server/module/regime.py#risk_gauge", Evidence.ORIGINAL)
    ]
    availability = {
        "t10y2y_daily": "fred_daily",
        "hyg_daily": "us_close",
        "ief_daily": "us_close",
        "vix_daily": "fred_daily",
        "unrate_monthly": "monthly_lag:12",  # R58 — BLS 고용 보고서가 10일 22:30 KST에도 나온다
    }
    assert {i.id: i.availability for i in spec.inputs} == availability
    assert set(model.inputs("US")) == set(availability)
    assert spec.score.decimals == 1
    assert [value for _, value in spec.score.thresholds] == [35.0, 65.0]
    # Q2 대응(높음 ≠ 위기)은 설계 판단으로 규칙과 한계에 적는다
    assert "위기" in spec.rule_ko and "설계 판단" in spec.rule_ko
    assert any("위기" in text and "설계 판단" in text for text in spec.limitations_ko)
    # 값은 공표 시각과 같거나 그 뒤의 첫 07:00부터 쓴다(gauge_decision_times — 07:00 정각 공표는 그 07:00)
    limitations = " ".join(spec.limitations_ko)
    for text in (spec.rule_ko, limitations):
        assert "공표 시각과 같거나 그 뒤의 첫 07:00" in text and "뒤 첫 07:00" not in text
    assert "다음 달 12일 00:00" in limitations and "10일 00:00" not in limitations
    # R58 — 정부 셧다운 지연은 어떤 고정 공표 규칙도 넘는다
    assert "셧다운" in limitations and "2013" in limitations and "2025" in limitations
