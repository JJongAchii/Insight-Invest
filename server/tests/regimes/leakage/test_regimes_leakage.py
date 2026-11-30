"""누수 가드 — 등록된 모든 모델·지역에 절단·교란 불변식을 돌리고, 가드가 심은 누수를 잡는지 본다."""

import dataclasses
import re

import numpy as np
import pandas as pd
import pytest
import regime_guard as g
from regime_guard_cases import GUARD_CASES

from module.regimes import registry
from module.regimes.engine import ComputeContext, ModelOutput
from module.regimes.pit.calendar import MonthlyLag
from module.regimes.pit.series import PitSeries
from module.regimes.spec import Cadence, InputSpec
from module.regimes.store import INDICATOR_COLUMNS
from module.regimes.testing import as_market_series, synthetic_daily_prices

CASES = [(m.spec.id, r) for m in registry.all_models() for r in GUARD_CASES[m.spec.id].regions]


def _ctx(region):
    return ComputeContext(region=region, prior=None, deadline=None, clock=lambda: 0.0)


@pytest.mark.parametrize("model_id,region", CASES)
def test_truncation_invariant(model_id, region):
    model, case = registry.get_model(model_id), GUARD_CASES[model_id]
    data = case.build_inputs(region)
    full = model.compute(data, _ctx(region)).timeline
    g.assert_truncation_invariant(model, data, region, g.decision_cuts(full, case.warmup_rows))


@pytest.mark.parametrize("model_id,region", CASES)
def test_perturbation_invariant(model_id, region):
    model, case = registry.get_model(model_id), GUARD_CASES[model_id]
    data = case.build_inputs(region)
    full = model.compute(data, _ctx(region)).timeline
    g.assert_perturbation_invariant(model, data, region, g.decision_cuts(full, case.warmup_rows))


# ---- 가드가 실제로 잡는지 — 일부러 누수를 심은 가짜 모델 --------------------------------

GUARDS = (g.assert_truncation_invariant, g.assert_perturbation_invariant)
_LEAK_FROM = pd.Timestamp("2002-06-01")  # 늦게 나타나는 지표 누수의 시작 참조일


class _Rewritten:
    """dm_bear 결과를 rewrite로 고친 시험용 모델. 등록은 registry.isolated() 안에서만 한다.

    dm_bear를 레지스트리에서 꺼내므로 isolated() 밖에서 만든다(안에서는 레지스트리가 비어 있다).
    """

    def __init__(self, model_id, rewrite):
        self._base = registry.get_model("dm_bear")
        self.spec = dataclasses.replace(self._base.spec, id=model_id)
        self._rewrite = rewrite

    def inputs(self, region):
        return self._base.inputs(region)

    def compute(self, data, ctx):
        out = self._base.compute(data, ctx)
        return self._rewrite(out.timeline.copy(), out.indicators.copy())


class _UsDailyToy:
    """미국 일간 장난감 모델(인과적) — 판정 시각은 종가 공표(다음 KST 07:00), 지표 date는 종가일이다."""

    def __init__(self):
        base = registry.get_model("dm_bear")
        self.spec = dataclasses.replace(
            base.spec, id="toy_us_daily", regions=("US",), cadence=Cadence.DAILY
        )

    def inputs(self, region):
        return ("spx_daily",)

    def compute(self, data, ctx):
        obs = data["spx_daily"].obs
        close = obs["value"].to_numpy()
        ret = (close[1:] / close[:-1] - 1.0) * 100.0
        rows = obs.iloc[1:]
        timeline = pd.DataFrame(
            {
                "decision_date": rows["available_at"].to_numpy(),
                "ref_period": rows["ref_period"].dt.strftime("%Y-%m-%d").to_numpy(),
                "mode": "realtime",
                "state": ["bear" if r < 0 else "normal" for r in ret],
                "score": ret,
                "flags": "",
                "vintage_quality": "market",
            }
        )
        indicators = pd.DataFrame(
            {
                "date": rows["ref_period"].to_numpy(),
                "mode": "realtime",
                "indicator": "close",
                "value": close[1:],
            }
        )
        return ModelOutput(timeline=timeline, indicators=indicators)


class _NextChangeSign:
    """수준 입력의 다음 변화 부호로 판정하는 가짜 모델 — m월 판정이 m+1월 값을 본다(방향에 기대는 누수)."""

    def __init__(self):
        base = registry.get_model("dm_bear")
        level = InputSpec("level_monthly", "합성 수준", "monthly_lag:5", "수준")
        self.spec = dataclasses.replace(
            base.spec, id="leaky_next_change", regions=("US",), inputs=(level,)
        )

    def inputs(self, region):
        return ("level_monthly",)

    def compute(self, data, ctx):
        obs = data["level_monthly"].obs
        x = obs["value"].to_numpy()
        rows = obs.iloc[:-1]  # 마지막 달은 다음 값이 없다
        timeline = pd.DataFrame(
            {
                "decision_date": rows["available_at"].to_numpy(),
                "ref_period": rows["ref_period"].dt.strftime("%Y-%m").to_numpy(),
                "mode": "realtime",
                "state": ["bear" if step < 0 else "normal" for step in np.diff(x)],
                "score": x[:-1],
                "flags": "",
                "vintage_quality": "lag_rule",
            }
        )
        empty = pd.DataFrame({c: [] for c in INDICATOR_COLUMNS})
        return ModelOutput(timeline=timeline, indicators=empty)


class _UnfinishedMonth:
    """진행 중인 달도 끝난 달로 보는 가짜 월간 모델(일부러 심은 누수) — 월말 완료 확인이 없어, 자료가 달 중간에
    끝나면 그 달 마지막 관측으로 그 달을 판정한다. 판정 시각 절단은 자료를 늘 한 달이 끝난 자리에서 자르므로 이
    누수를 못 본다."""

    def __init__(self):
        base = registry.get_model("dm_bear")
        self.spec = dataclasses.replace(base.spec, id="leaky_unfinished_month")
        self._base = base

    def inputs(self, region):
        return self._base.inputs(region)

    def compute(self, data, ctx):
        obs = data[self._base.inputs(ctx.region)[0]].obs
        last = obs.groupby(obs["ref_period"].dt.to_period("M"), sort=True).tail(1)  # 완료 확인 없음
        timeline = pd.DataFrame(
            {
                "decision_date": last["available_at"].to_numpy(),
                "ref_period": last["ref_period"].dt.strftime("%Y-%m").to_numpy(),
                "mode": "realtime",
                "state": "normal",
                "score": last["value"].to_numpy(),
                "flags": "",
                "vintage_quality": "market",
            }
        )
        empty = pd.DataFrame({c: [] for c in INDICATOR_COLUMNS})
        return ModelOutput(timeline=timeline, indicators=empty)


def _rising_level():
    """오르기만 하는 월간 수준(참조월 다음 달 5일 공표)."""
    ref = pd.date_range("2000-01-01", periods=120, freq="MS")
    obs = pd.DataFrame(
        {
            "ref_period": ref,
            "available_at": MonthlyLag(day=5).available(ref),
            "value": 100.0 + 0.25 * np.arange(len(ref)),
            "quality": "lag_rule",
        }
    )
    return PitSeries("level_monthly", obs)


def _kr():
    return GUARD_CASES["dm_bear"].build_inputs("KR")


def _cuts(model, data, region, warmup_rows=GUARD_CASES["dm_bear"].warmup_rows):
    return g.decision_cuts(model.compute(data, _ctx(region)).timeline, warmup_rows)


def _sign_only_threshold(timeline, indicators):
    """약세 기준선을 0 대신 전체 표본 평균으로 — state(부호 판정)에만 둔 누수, 기준선 지표는 0 그대로."""
    baseline = float(timeline["score"].mean())
    timeline["state"] = ["bear" if v < baseline else "normal" for v in timeline["score"]]
    return ModelOutput(timeline=timeline, indicators=indicators)


def _full_sample_threshold(timeline, indicators):
    """약세 기준선을 0 대신 전체 표본 평균으로 잡는다 — 판정 뒤의 달까지 들어간 평균, 일부러 심은 누수."""
    out = _sign_only_threshold(timeline, indicators)
    baseline = float(out.timeline["score"].mean())
    out.indicators.loc[out.indicators["indicator"] == "threshold", "value"] = baseline
    return out


def _score_only_leak(timeline, indicators):
    """state는 dm_bear 그대로 두고 score만 전체 표본 평균에서 잰 거리로 바꾼다."""
    timeline["score"] = timeline["score"] - float(timeline["score"].mean())
    return ModelOutput(timeline=timeline, indicators=indicators)


def _late_indicator_leak(timeline, indicators):
    """기준선 지표만, 그것도 _LEAK_FROM 뒤 행에서만 전체 표본 평균으로 바꾼다."""
    late = (indicators["indicator"] == "threshold") & (indicators["date"] >= _LEAK_FROM)
    indicators.loc[late, "value"] = float(timeline["score"].mean())
    return ModelOutput(timeline=timeline, indicators=indicators)


def _variant_leak(timeline, indicators):
    """기본 판정은 dm_bear 그대로 두고, 변형 "alt"만 전체 표본 평균 기준선을 쓴다."""
    alt = _sign_only_threshold(timeline.copy(), indicators).timeline
    return ModelOutput(timeline=timeline, indicators=indicators, variants={"alt": alt})


def _variant_when_long(timeline, indicators):
    """표본이 길 때만 변형을 낸다 — 변형 이름 집합이 판정 뒤의 자료(표본 길이)에 기댄다."""
    variants = {"alt": timeline.copy()} if len(timeline) > 60 else {}
    return ModelOutput(timeline=timeline, indicators=indicators, variants=variants)


def _without_score(timeline, indicators):
    """점수가 없는 모델(P1a ps_dating 등)처럼 score를 모두 NaN으로 둔다."""
    timeline["score"] = np.nan
    return ModelOutput(timeline=timeline, indicators=indicators)


@pytest.mark.parametrize("region", ["KR", "US"])
def test_guard_catches_full_sample_threshold(region):
    case = GUARD_CASES["dm_bear"]
    data = case.build_inputs(region)
    leaky = _Rewritten("leaky_full_sample_threshold", _full_sample_threshold)
    with registry.isolated():
        registry.register(leaky)
        cuts = g.decision_cuts(leaky.compute(data, _ctx(region)).timeline, case.warmup_rows)
        named = f"leaky_full_sample_threshold/{region}, 절단 {cuts[0]}: "
        with pytest.raises(AssertionError) as truncated:
            g.assert_truncation_invariant(leaky, data, region, cuts)
        with pytest.raises(AssertionError) as perturbed:
            g.assert_perturbation_invariant(leaky, data, region, cuts)
    for caught in (truncated, perturbed):
        message = str(caught.value)
        assert named in message and "첫 차이" in message  # 모델·지역·절단점·첫 차이 행
    assert "leaky_full_sample_threshold" not in registry.model_ids()


def test_guard_catches_sign_only_leak_across_cuts():
    # 교란은 기준선을 위로만 밀어 앞쪽 절단점의 판정이 모두 약세로 남는다 — 그 절단점들로는 부호 판정의
    # 누수가 안 보이고, 뒤의 절단점들이 잡는다. 절단점을 여러 개 쓰는 이유다.
    model, data = _Rewritten("leaky_sign_only", _sign_only_threshold), _kr()
    cuts = _cuts(model, data, "KR")
    for guard in GUARDS:
        with pytest.raises(AssertionError, match=r"leaky_sign_only/KR, .* state 전체="):
            guard(model, data, "KR", cuts)


def test_guard_reports_score_only_leak():
    model, data = _Rewritten("leaky_score", _score_only_leak), _kr()
    cuts = _cuts(model, data, "KR")
    for guard in GUARDS:
        with pytest.raises(AssertionError, match=r"leaky_score/KR, .* score 전체="):
            guard(model, data, "KR", cuts)


def test_guard_bounds_indicators_by_latest_decided_period():
    # 새는 지표 행은 첫 절단점 뒤에만 있다 — 지표 범위가 c까지 판정된 마지막 참조기간이어야 잡힌다
    model, data = _Rewritten("leaky_late_indicator", _late_indicator_leak), _kr()
    cuts = _cuts(model, data, "KR")
    assert cuts[0] < _LEAK_FROM < cuts[1]
    caught_at = rf"절단 {re.escape(str(cuts[1]))}: indicators .* indicator='threshold'"
    for guard in GUARDS:
        with pytest.raises(AssertionError, match=caught_at):
            guard(model, data, "KR", cuts)


def test_guard_passes_us_daily_indicators_dated_by_close():
    # 지표 date(종가일)를 절단 시각과 바로 비교하면 다음 거래일 종가가 공표 전에 비교 범위에 들어 깨진다
    model = _UsDailyToy()
    prices = synthetic_daily_prices(end="2001-12-31")
    data = {"spx_daily": as_market_series("spx_daily", prices, "US")}
    cuts = _cuts(model, data, "US", warmup_rows=20)
    for guard in GUARDS:
        guard(model, data, "US", cuts)


def test_guard_catches_variant_only_leak():
    data = _kr()
    leaky = _Rewritten("leaky_variant", _variant_leak)
    with registry.isolated():
        registry.register(leaky)
        cuts = _cuts(leaky, data, "KR")
        for guard in GUARDS:
            with pytest.raises(AssertionError, match=r"leaky_variant/KR, .* variants\['alt'\]"):
                guard(leaky, data, "KR", cuts)
    assert "leaky_variant" not in registry.model_ids()


def test_guard_requires_same_variant_names():
    model, data = _Rewritten("leaky_variant_names", _variant_when_long), _kr()
    with pytest.raises(AssertionError, match="variants 이름이 다르다"):
        g.assert_truncation_invariant(model, data, "KR", _cuts(model, data, "KR"))


@pytest.mark.parametrize(
    "column,marked", [("flags", "above_mean"), ("vintage_quality", "lag_rule")]
)
def test_guard_compares_flags_and_vintage_quality(column, marked):
    def rewrite(timeline, indicators):
        above = timeline["score"] > timeline["score"].mean()  # 누수: 전체 표본 평균
        timeline.loc[above, column] = marked
        return ModelOutput(timeline=timeline, indicators=indicators)

    model, data = _Rewritten(f"leaky_{column}", rewrite), _kr()
    cuts = _cuts(model, data, "KR")
    for guard in GUARDS:
        with pytest.raises(AssertionError, match=rf"leaky_{column}/KR, .* {column} 전체="):
            guard(model, data, "KR", cuts)


def test_guard_reflects_level_inputs_to_catch_direction_leaks():
    model, data = _NextChangeSign(), {"level_monthly": _rising_level()}
    cuts = _cuts(model, data, "US", warmup_rows=12)
    with pytest.raises(AssertionError, match=r"leaky_next_change/US, .* 전체 실행에만 있다"):
        g.assert_truncation_invariant(model, data, "US", cuts)
    # 수준이 오르기만 해 위로 미는 교란은 다음 변화의 부호를 못 바꾼다 — 부호를 뒤집는 반전 교란이 잡는다
    with pytest.raises(AssertionError, match=r"누수 가드\(교란·반전\) 실패 — leaky_next_change/US"):
        g.assert_perturbation_invariant(model, data, "US", cuts)


def test_guard_cuts_between_decisions_to_catch_an_unfinished_month():
    # 판정 시각 절단에서는 자료가 늘 그 달 마지막 관측에서 끝나 전체 실행과 같다 — 첫 판정 절단은 통과하고,
    # 그 뒤 첫 중간 절단(자료가 달 중간에 끝난다)에서 진행 중인 달의 판정이 드러난다
    model, data = _UnfinishedMonth(), _kr()
    full = model.compute(data, _ctx("KR")).timeline
    cuts = g.decision_cuts(full, GUARD_CASES["dm_bear"].warmup_rows)
    decisions = pd.DatetimeIndex(full["decision_date"])
    mid = g.mid_cut(decisions, cuts[0])
    assert cuts[0] < mid < decisions[decisions > cuts[0]].min()
    caught_at = rf"leaky_unfinished_month/KR, 중간 절단 {re.escape(str(mid))} .* 절단 실행에만 있다"
    with pytest.raises(AssertionError, match=caught_at):
        g.assert_truncation_invariant(model, data, "KR", cuts)
    # 실제 dm_bear는 같은 자료의 판정·중간 절단점을 모두 통과한다(진행 중인 달을 판정하지 않는다)
    dm_bear = registry.get_model("dm_bear")
    for guard in GUARDS:
        guard(dm_bear, data, "KR", _cuts(dm_bear, data, "KR"))


def test_mid_cut_is_halfway_to_the_next_decision():
    decisions = pd.DatetimeIndex(["2002-01-31 18:00", "2002-02-28 18:00", "2002-03-29 18:00"])
    assert g.mid_cut(decisions, decisions[0]) == pd.Timestamp("2002-02-14 18:00")
    assert g.mid_cut(decisions, pd.Timestamp("2002-03-01")) == pd.Timestamp("2002-03-15 09:00")
    assert g.mid_cut(decisions, decisions[-1]) is None  # 다음 판정이 없으면 중간 절단을 건너뛴다


def test_guard_names_the_input_when_altering_it_fails():
    # 음수 값이 섞인 입력을 가격으로 선언 — log 교란이 거부한다. 어느 모델·지역·절단점·입력인지 메모로 남긴다
    model = registry.get_model("dm_bear")
    prices = synthetic_daily_prices()
    prices.iloc[-1] = -1.0
    data = {"kospi_daily": as_market_series("kospi_daily", prices, "KR")}
    cuts = _cuts(model, data, "KR")
    with pytest.raises(ValueError, match="양수") as caught:
        g.assert_perturbation_invariant(model, data, "KR", cuts)
    notes = getattr(caught.value, "__notes__", [])
    assert any(f"dm_bear/KR 교란 절단 {cuts[0]}" in n and "kospi_daily" in n for n in notes)


def test_guard_treats_missing_scores_as_equal():
    model, data = _Rewritten("no_score", _without_score), _kr()
    cuts = _cuts(model, data, "KR")
    for guard in GUARDS:
        guard(model, data, "KR", cuts)


def test_decision_cuts_count_realtime_rows_and_start_early():
    decisions = pd.date_range("2002-01-31", periods=108, freq="ME") + pd.offsets.Hour(18)
    timeline = pd.concat(
        [
            pd.DataFrame({"decision_date": decisions, "mode": "realtime"}),
            # 사후 행은 절단점 위치에 들어가지 않는다
            pd.DataFrame(
                {"decision_date": decisions[:30] - pd.offsets.Day(900), "mode": "revised"}
            ),
        ],
        ignore_index=True,
    )
    assert g.decision_cuts(timeline, warmup_rows=24) == [
        decisions[p] for p in (1, 12, 24, 25, 36, 54, 72, 106)
    ]
    # 가장 짧은 표(n = warmup_rows + 2)에서도 위치 1과 워밍업 경계(24·25)가 들어간다
    assert g.decision_cuts(timeline.iloc[:26], warmup_rows=24) == [
        decisions[p] for p in (1, 8, 12, 13, 17, 24, 25)
    ]
    with pytest.raises(ValueError, match="실시간 판정 행 수를 센다"):
        g.decision_cuts(timeline.iloc[:25], warmup_rows=24)  # warmup_rows + 1 ≥ n
