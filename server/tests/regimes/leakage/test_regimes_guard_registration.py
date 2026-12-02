"""등록 관문 — 누수 가드 케이스가 없는 모델은 등록할 수 없다(설계 §10.2)."""

from regime_guard_cases import GUARD_CASES

from module.regimes import registry


def test_every_registered_model_has_a_guard_case():
    assert set(GUARD_CASES) == set(registry.model_ids())


def test_guard_cases_cover_every_spec_region():
    for model in registry.all_models():
        case = GUARD_CASES.get(model.spec.id)
        if case is None:
            continue  # 케이스가 없는 모델은 위 테스트가 막는다
        spec_regions = set(model.spec.regions)
        if case.skip_regions_reason is None:
            assert set(case.regions) == spec_regions, model.spec.id
        else:  # 사유가 있으면 명세 지역의 진부분집합이어야 한다(낡은 사유도 막는다)
            assert case.skip_regions_reason.strip(), model.spec.id
            assert set(case.regions) < spec_regions, model.spec.id
