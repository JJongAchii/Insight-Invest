"""누수 가드 — 등록된 모든 모델·지역에 절단·교란 불변식을 돌리고, 가드가 심은 누수를 잡는지 본다."""

import dataclasses

import numpy as np
import pandas as pd
import pytest
import regime_guard as g
from regime_guard_cases import GUARD_CASES

from module.regimes import registry
from module.regimes.engine import ComputeContext, ModelOutput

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


def _full_sample_threshold(timeline, indicators):
    """약세 기준선을 0 대신 전체 표본 평균으로 잡는다 — 판정 뒤의 달까지 들어간 평균, 일부러 심은 누수."""
    out = _sign_only_threshold(timeline, indicators)
    baseline = float(out.timeline["score"].mean())
    out.indicators.loc[out.indicators["indicator"] == "threshold", "value"] = baseline
    return out


def _sign_only_threshold(timeline, indicators):
    """같은 누수를 state(부호 판정)에만 둔다 — 기준선 지표는 0 그대로라 판정 비교만이 잡을 수 있다."""
    baseline = float(timeline["score"].mean())
    timeline["state"] = ["bear" if v < baseline else "normal" for v in timeline["score"]]
    return ModelOutput(timeline=timeline, indicators=indicators)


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
    # 교란은 기준선을 위로만 밀어 첫 절단점(워밍업 안) 앞 판정이 모두 약세로 남는다 — 그 절단점 하나로는
    # 부호 판정의 누수가 안 보이고, 뒤의 절단점들이 잡는다. 절단점을 여러 개 쓰는 이유다.
    case = GUARD_CASES["dm_bear"]
    data = case.build_inputs("KR")
    model = _Rewritten("leaky_sign_only", _sign_only_threshold)
    cuts = g.decision_cuts(model.compute(data, _ctx("KR")).timeline, case.warmup_rows)
    for guard in (g.assert_truncation_invariant, g.assert_perturbation_invariant):
        with pytest.raises(AssertionError, match=r"leaky_sign_only/KR, .* state 전체="):
            guard(model, data, "KR", cuts)


def test_guard_treats_missing_scores_as_equal():
    case = GUARD_CASES["dm_bear"]
    data = case.build_inputs("KR")
    model = _Rewritten("no_score", _without_score)
    cuts = g.decision_cuts(model.compute(data, _ctx("KR")).timeline, case.warmup_rows)
    g.assert_truncation_invariant(model, data, "KR", cuts)
    g.assert_perturbation_invariant(model, data, "KR", cuts)


def test_decision_cuts_take_warmup_and_spread_positions():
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
    cuts = g.decision_cuts(timeline, warmup_rows=24)
    assert cuts == [decisions[p] for p in (12, 24, 25, 36, 54, 72, 106)]
    with pytest.raises(ValueError, match="워밍업"):
        g.decision_cuts(timeline.iloc[:12], warmup_rows=24)  # 판정 12개 — 12번째 위치가 없다
