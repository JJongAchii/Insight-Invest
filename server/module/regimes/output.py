"""모델 산출물 컨테이너 — 엔진이 만들고 저장소가 쓴다."""

from dataclasses import dataclass, field

import pandas as pd


@dataclass
class ModelOutput:
    timeline: pd.DataFrame
    indicators: pd.DataFrame
    params: dict[str, dict] = field(default_factory=dict)
    variants: dict[str, pd.DataFrame] = field(default_factory=dict)
    complete: bool = True
