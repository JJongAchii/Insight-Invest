import sys

import pytest

from module.regimes import registry
from module.regimes.spec import (
    QUESTION_SCALES,
    Cadence,
    Evidence,
    Fidelity,
    FidelityTarget,
    Horizon,
    InputSpec,
    Kind,
    ModelSpec,
    Question,
    ScoreDef,
    SourceRef,
    StateDef,
    scale_json,
)


@pytest.fixture
def make_spec():
    def _make(**overrides):
        fields = dict(
            id="t_model",
            version="1",
            question=Question.MARKET,
            regions=("US",),
            horizon=Horizon.MARKET,
            cadence=Cadence.MONTHLY,
            kind=Kind.RULE,
            name_ko="시험 모델",
            name_en="Test model",
            institution="Test Inst",
            authors="A. Author",
            year=2000,
            sources=(SourceRef("paper", "https://example.org", Evidence.ORIGINAL),),
            fidelity=Fidelity.F1,
            substitutions=(),
            states=(
                StateDef("bear", "약세", "Bear", "bear", "하락장"),
                StateDef("bull", "강세", "Bull", "bull", "상승장"),
            ),
            score=ScoreDef("낙폭", "%", 1, (("bear", -20.0),)),
            inputs=(InputSpec("spx", "^GSPC", "us_close", "종가"),),
            rule_ko="고점 대비 20% 하락이면 약세",
            limitations_ko=("한계",),
            fidelity_targets=(FidelityTarget("t1", "설명", "허용오차", "descriptive"),),
        )
        fields.update(overrides)
        return ModelSpec(**fields)

    return _make


def test_market_scale_levels_and_polarity():
    scale = QUESTION_SCALES[Question.MARKET]
    assert [(lv.code, lv.label_ko, lv.symbol) for lv in scale.levels] == [
        ("bull", "강세", "▲"),
        ("uncertain", "불확실", "◆"),
        ("bear", "약세", "▼"),
    ]
    assert (scale.risk_off, scale.middle, scale.risk_on) == ("bear", "uncertain", "bull")


def test_growth_inflation_has_no_polarity():
    scale = QUESTION_SCALES[Question.GROWTH_INFLATION]
    assert scale.risk_off is None and len(scale.levels) == 4


def test_every_question_has_a_scale():
    assert set(QUESTION_SCALES) == set(Question)


def test_validate_spec_rejects_state_outside_question_scale(make_spec):
    bad = make_spec(states=(StateDef("x", "엑스", "x", "signal", "Q4에 없는 값"),))
    with pytest.raises(ValueError, match="scale_value"):
        registry.validate_spec(bad)


def test_validate_spec_rejects_bad_region_duplicate_target_empty_version(make_spec):
    with pytest.raises(ValueError, match="regions"):
        registry.validate_spec(make_spec(regions=("JP",)))
    dup = (
        FidelityTarget("t1", "a", "b", "descriptive"),
        FidelityTarget("t1", "c", "d", "performance"),
    )
    with pytest.raises(ValueError, match="fidelity_targets"):
        registry.validate_spec(make_spec(fidelity_targets=dup))
    with pytest.raises(ValueError, match="version"):
        registry.validate_spec(make_spec(version=""))
    registry.validate_spec(make_spec())


def test_to_json_round_trips_enums(make_spec):
    js = make_spec().to_json()
    assert js["question"] == "market" and isinstance(js["regions"], list)
    assert js["scale"] == scale_json(Question.MARKET)
    assert js["scale"]["risk_off"] == "bear"
    assert js["scale"]["levels"][0] == {
        "code": "bull",
        "label_ko": "강세",
        "label_en": "Bull",
        "symbol": "▲",
    }
    assert js["sources"][0]["evidence"] == "원문"
    assert js["fidelity"] == "F1"


def test_register_rejects_duplicates_and_get_model(make_spec):
    with registry.isolated():
        model = type("M", (), {"spec": make_spec()})()
        assert registry.register(model) is model
        with pytest.raises(ValueError, match="t_model"):
            registry.register(model)
        assert registry.get_model("t_model") is model
        assert registry.model_ids() == ["t_model"]
        with pytest.raises(KeyError):
            registry.get_model("nope")


def test_register_validates(make_spec):
    with registry.isolated():
        bad = type("M", (), {"spec": make_spec(version="")})()
        with pytest.raises(ValueError):
            registry.register(bad)
        assert registry.model_ids() == []


def test_isolated_restores_registry(make_spec):
    before = registry.model_ids()
    with registry.isolated():
        registry.register(type("M", (), {"spec": make_spec(id="zz_tmp")})())
    assert registry.model_ids() == before


def test_all_models_imports_models_package_sorted():
    models = registry.all_models()
    assert "module.regimes.models" in sys.modules
    ids = [m.spec.id for m in models]
    assert isinstance(models, list) and ids == sorted(ids)
