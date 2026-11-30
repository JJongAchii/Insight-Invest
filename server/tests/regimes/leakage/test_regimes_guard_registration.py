"""등록 관문 — 누수 가드 케이스가 없는 모델은 등록할 수 없다(설계 §10.2)."""

from regime_guard_cases import GUARD_CASES

from module.regimes import registry


def test_every_registered_model_has_a_guard_case():
    assert set(GUARD_CASES) == set(registry.model_ids())
