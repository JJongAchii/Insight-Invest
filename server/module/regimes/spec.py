"""모델 명세와 질문 척도. 화면·API·평가가 모두 읽는 단일 원천."""

from dataclasses import dataclass
from enum import Enum
from typing import Literal


class Question(str, Enum):
    CYCLE = "cycle"
    STRESS = "stress"
    GROWTH_INFLATION = "growth_inflation"
    MARKET = "market"
    STOCK_BOND = "stock_bond"
    RISK_APPETITE = "risk_appetite"


class Horizon(str, Enum):
    LEADING = "leading"
    COINCIDENT = "coincident"
    CONFIRMING = "confirming"
    MARKET = "market"


class Cadence(str, Enum):
    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"
    QUARTERLY = "quarterly"


class Kind(str, Enum):
    RULE = "rule"
    PUBLISHED = "published"
    ESTIMATED = "estimated"


class Fidelity(str, Enum):
    F1 = "F1"
    F2 = "F2"
    F3 = "F3"
    F4 = "F4"
    F5 = "F5"


class Evidence(str, Enum):
    ORIGINAL = "원문"
    ORIGINAL_COPY = "원문(사본)"
    SECONDARY = "2차"
    UNVERIFIED = "미확인"


class Mode(str, Enum):
    REALTIME = "realtime"
    REVISED = "revised"
    LIVE = "live"


class VintageQuality(str, Enum):
    VINTAGE = "vintage"
    LAG_RULE = "lag_rule"
    MARKET = "market"


@dataclass(frozen=True)
class ScaleLevel:
    code: str
    label_ko: str
    label_en: str
    symbol: str


@dataclass(frozen=True)
class QuestionScale:
    question: Question
    levels: tuple[ScaleLevel, ...]
    risk_off: str | None
    middle: str | None
    risk_on: str | None


QUESTION_SCALES: dict[Question, QuestionScale] = {
    Question.CYCLE: QuestionScale(
        Question.CYCLE,
        (
            ScaleLevel("normal", "정상", "Normal", "○"),
            ScaleLevel("watch", "경계", "Watch", "◐"),
            ScaleLevel("signal", "신호", "Signal", "●"),
        ),
        risk_off="signal",
        middle="watch",
        risk_on="normal",
    ),
    Question.STRESS: QuestionScale(
        Question.STRESS,
        (
            ScaleLevel("low", "낮음", "Low", "○"),
            ScaleLevel("high", "높음", "High", "◐"),
            ScaleLevel("crisis", "위기", "Crisis", "●"),
        ),
        risk_off="crisis",
        middle="high",
        risk_on="low",
    ),
    Question.GROWTH_INFLATION: QuestionScale(
        Question.GROWTH_INFLATION,
        (
            ScaleLevel("goldilocks", "골디락스", "Goldilocks", "G"),
            ScaleLevel("reflation", "리플레이션", "Reflation", "R"),
            ScaleLevel("stagflation", "스태그플레이션", "Stagflation", "S"),
            ScaleLevel("deflation", "디플레이션", "Deflation", "D"),
        ),
        risk_off=None,
        middle=None,
        risk_on=None,
    ),
    Question.MARKET: QuestionScale(
        Question.MARKET,
        (
            ScaleLevel("bull", "강세", "Bull", "▲"),
            ScaleLevel("uncertain", "불확실", "Uncertain", "◆"),
            ScaleLevel("bear", "약세", "Bear", "▼"),
        ),
        risk_off="bear",
        middle="uncertain",
        risk_on="bull",
    ),
    Question.STOCK_BOND: QuestionScale(
        Question.STOCK_BOND,
        (
            ScaleLevel("negative", "음의 상관", "Negative", "−"),
            ScaleLevel("positive", "양의 상관", "Positive", "+"),
        ),
        risk_off=None,
        middle=None,
        risk_on=None,
    ),
    Question.RISK_APPETITE: QuestionScale(
        Question.RISK_APPETITE,
        (
            ScaleLevel("fear", "공포", "Fear", "▽"),
            ScaleLevel("neutral", "중립", "Neutral", "○"),
            ScaleLevel("euphoria", "과열", "Euphoria", "△"),
        ),
        risk_off=None,
        middle=None,
        risk_on=None,
    ),
}


def scale_json(question: Question) -> dict:
    scale = QUESTION_SCALES[question]
    return {
        "question": question.value,
        "levels": [
            {
                "code": lv.code,
                "label_ko": lv.label_ko,
                "label_en": lv.label_en,
                "symbol": lv.symbol,
            }
            for lv in scale.levels
        ],
        "risk_off": scale.risk_off,
        "middle": scale.middle,
        "risk_on": scale.risk_on,
    }


@dataclass(frozen=True)
class SourceRef:
    title: str
    url: str
    evidence: Evidence


@dataclass(frozen=True)
class StateDef:
    code: str
    label_ko: str
    label_en: str
    scale_value: str
    description_ko: str


@dataclass(frozen=True)
class ScoreDef:
    name_ko: str
    unit: str
    decimals: int
    thresholds: tuple[tuple[str, float], ...]


@dataclass(frozen=True)
class InputSpec:
    id: str
    source: str
    # "kr_close" | "us_close" | "fred_daily" | "monthly_lag:<day>" | "monthly_lag_market:<day>" | "vintage"
    availability: str
    transform_ko: str


@dataclass(frozen=True)
class FidelityTarget:
    id: str
    description_ko: str
    tolerance_ko: str
    kind: Literal["descriptive", "performance"]


def _jsonable(value):
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (tuple, list)):
        return [_jsonable(v) for v in value]
    if hasattr(value, "__dataclass_fields__"):
        return {name: _jsonable(getattr(value, name)) for name in value.__dataclass_fields__}
    return value


@dataclass(frozen=True)
class ModelSpec:
    id: str
    version: str  # 규칙·모수가 바뀌면 올린다 → 해당 모델만 재구축
    question: Question
    regions: tuple[str, ...]
    horizon: Horizon
    cadence: Cadence
    kind: Kind
    name_ko: str
    name_en: str
    institution: str
    authors: str
    year: int
    sources: tuple[SourceRef, ...]
    fidelity: Fidelity
    substitutions: tuple[str, ...]
    states: tuple[StateDef, ...]
    score: ScoreDef | None
    inputs: tuple[InputSpec, ...]
    rule_ko: str
    limitations_ko: tuple[str, ...]
    fidelity_targets: tuple[FidelityTarget, ...]
    variants: tuple[str, ...] = ()  # 첫 원소가 기본 변형
    # same: 사후 이력이 실시간과 같아 모델은 realtime만 내고 API가 같은 행을 쓴다
    revised_policy: Literal["same", "separate"] = "same"

    def to_json(self) -> dict:
        out = {name: _jsonable(getattr(self, name)) for name in self.__dataclass_fields__}
        out["scale"] = scale_json(self.question)
        return out
