"""시장 상태 모델 — Daniel & Moskowitz (2016) 약세 상태."""

from __future__ import annotations

from typing import Mapping

import pandas as pd

from module.regimes import registry
from module.regimes.engine import ComputeContext, ModelOutput
from module.regimes.models._monthly import month_end_closes
from module.regimes.pit.series import PitSeries
from module.regimes.spec import (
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
)
from module.regimes.store import INDICATOR_COLUMNS, TIMELINE_COLUMNS

LOOKBACK_MONTHS = 24
_INPUT = {"KR": "kospi_daily", "US": "spx_daily"}

SPEC = ModelSpec(
    id="dm_bear",
    version="1",
    question=Question.MARKET,
    regions=("KR", "US"),
    horizon=Horizon.MARKET,
    cadence=Cadence.MONTHLY,
    kind=Kind.RULE,
    name_ko="약세 상태 (과거 24개월 누적수익)",
    name_en="Bear state (past 24-month cumulative return)",
    institution="Daniel & Moskowitz (2016, JFE)",
    authors="Kent Daniel, Tobias J. Moskowitz",
    year=2016,
    sources=(
        SourceRef(
            "Momentum crashes",
            "https://doi.org/10.1016/j.jfineco.2015.12.002",
            Evidence.ORIGINAL,
        ),
    ),
    fidelity=Fidelity.F1,
    substitutions=(
        "미국: 원문 CRSP VW 총수익 대신 S&P 500 가격지수(^GSPC)",
        "한국: KOSPI 가격지수(배당 미포함)",
    ),
    states=(
        StateDef(
            "bear",
            "약세",
            "Bear",
            "bear",
            "판정월 말 기준 과거 24개월 누적수익이 0보다 작다",
        ),
        StateDef(
            "normal",
            "평시",
            "Normal",
            "bull",
            "판정월 말 기준 과거 24개월 누적수익이 0 이상이다",
        ),
    ),
    score=ScoreDef("과거 24개월 누적수익", "%", 2, (("기준", 0.0),)),
    inputs=(
        InputSpec(
            "kospi_daily", "KOSPI 일간 종가", "kr_close", "월말 종가, 24개월 전 월말 대비 수익"
        ),
        InputSpec(
            "spx_daily", "S&P 500 일간 종가", "us_close", "월말 종가, 24개월 전 월말 대비 수익"
        ),
    ),
    rule_ko="판정월 말 종가 기준으로 과거 24개월 누적수익이 0보다 작으면 약세, 아니면 평시",
    limitations_ko=(),
    fidelity_targets=(
        FidelityTarget(
            "cooper2004_down_months",
            "Cooper et al. (2004) 표 IV 24개월 규칙, 1929~1995: DOWN 131개월·UP 667개월",
            "Ken French 시장 수익으로 ±1개월(P0b 뒤); ^GSPC는 정성",
            "descriptive",
        ),
    ),
    revised_policy="same",
)


class DmBear:
    spec = SPEC

    def inputs(self, region: str) -> tuple[str, ...]:
        return (_INPUT[region],)

    def compute(self, data: Mapping[str, PitSeries], ctx: ComputeContext) -> ModelOutput:
        series = data[_INPUT[ctx.region]]
        m = month_end_closes(series, ctx.region).set_index("ref_month")
        base = m["close"].copy()
        base.index = base.index + LOOKBACK_MONTHS  # m월 행에 m-24월 종가를 맞춘다
        prev = base.reindex(m.index)
        cum = (m["close"] / prev - 1.0) * 100.0
        keep = cum.notna()
        m, cum = m[keep], cum[keep]
        timeline = pd.DataFrame(
            {
                "decision_date": pd.to_datetime(m["available_at"].to_numpy()),
                "ref_period": [str(p) for p in m.index],
                "mode": "realtime",
                "state": ["bear" if v < 0.0 else "normal" for v in cum],
                "score": cum.to_numpy(dtype="float64"),
                "flags": "",
                "vintage_quality": "market",
            }
        )[TIMELINE_COLUMNS]
        dates = pd.to_datetime(m["close_date"].to_numpy())
        indicators = pd.concat(
            [
                pd.DataFrame(
                    {
                        "date": dates,
                        "mode": "realtime",
                        "indicator": "cum_return_24m",
                        "value": cum.to_numpy(dtype="float64"),
                    }
                ),
                pd.DataFrame(
                    {"date": dates, "mode": "realtime", "indicator": "threshold", "value": 0.0}
                ),
            ],
            ignore_index=True,
        )[INDICATOR_COLUMNS]
        return ModelOutput(timeline=timeline, indicators=indicators)


DM_BEAR = registry.register(DmBear())
