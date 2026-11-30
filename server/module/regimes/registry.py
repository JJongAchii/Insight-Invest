"""모델 레지스트리와 명세 검증."""

import importlib
from typing import TYPE_CHECKING

from module.regimes.spec import QUESTION_SCALES, ModelSpec

if TYPE_CHECKING:
    from module.regimes.engine import RegimeModel

_REGIONS = {"KR", "US"}
_REGISTRY: dict[str, "RegimeModel"] = {}


def validate_spec(spec: ModelSpec) -> None:
    if not set(spec.regions) <= _REGIONS or not spec.regions:
        raise ValueError(f"{spec.id}: regions must be a non-empty subset of KR/US: {spec.regions}")
    codes = {lv.code for lv in QUESTION_SCALES[spec.question].levels}
    for state in spec.states:
        if state.scale_value not in codes:
            raise ValueError(
                f"{spec.id}: state {state.code} scale_value {state.scale_value!r} "
                f"not in {spec.question.value} scale {sorted(codes)}"
            )
    ids = [t.id for t in spec.fidelity_targets]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{spec.id}: duplicate fidelity_targets id: {ids}")
    if not spec.version:
        raise ValueError(f"{spec.id}: version must not be empty")


def register(model: "RegimeModel") -> "RegimeModel":
    spec = model.spec
    if spec.id in _REGISTRY:
        raise ValueError(f"duplicate model id: {spec.id}")
    validate_spec(spec)
    _REGISTRY[spec.id] = model
    return model


def all_models() -> list["RegimeModel"]:
    importlib.import_module("module.regimes.models")
    return sorted(_REGISTRY.values(), key=lambda m: m.spec.id)


def get_model(model_id: str) -> "RegimeModel":
    return _REGISTRY[model_id]


def model_ids() -> list[str]:
    return sorted(_REGISTRY)
