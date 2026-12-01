"""Insight 자체 모델 — 현행 성장×물가 4국면(module.regime.phase_frame)을 엔진 모델로 옮긴 insight_phase."""

from __future__ import annotations

from typing import Mapping

import pandas as pd

from module import regime
from module.regimes import registry
from module.regimes.engine import ComputeContext, ModelOutput
from module.regimes.pit.series import PitSeries, single_vintage_obs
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
    SourceRef,
    StateDef,
)
from module.regimes.store import INDICATOR_COLUMNS, TIMELINE_COLUMNS

_CLI = "cli_usa_monthly"
_CPI = "cpi_us_monthly"

PHASE_SPEC = ModelSpec(
    id="insight_phase",
    version="1",
    question=Question.GROWTH_INFLATION,
    regions=("US",),
    horizon=Horizon.COINCIDENT,
    cadence=Cadence.MONTHLY,
    kind=Kind.RULE,
    name_ko="성장×물가 4국면 (Insight 현행)",
    name_en="Growth × inflation four phases (Insight current)",
    institution="Insight Invest",
    authors="Insight Invest",
    year=2026,
    sources=(
        SourceRef(
            "OECD Composite Leading Indicators (미국 CLI) — 입력 자료 출처",
            "https://www.oecd.org/en/data/indicators/composite-leading-indicator-cli.html",
            Evidence.UNVERIFIED,
        ),
        SourceRef(
            "FRED CPIAUCSL — Consumer Price Index for All Urban Consumers (입력 자료 출처)",
            "https://fred.stlouisfed.org/series/CPIAUCSL",
            Evidence.UNVERIFIED,
        ),
    ),
    fidelity=Fidelity.F5,
    substitutions=(),
    states=(
        StateDef(
            "goldilocks",
            "골디락스",
            "Goldilocks",
            "goldilocks",
            "CLI 3개월 변화가 양이고 CPI YoY 3개월 변화가 0 이하",
        ),
        StateDef(
            "reflation",
            "리플레이션",
            "Reflation",
            "reflation",
            "CLI 3개월 변화가 양이고 CPI YoY 3개월 변화도 양",
        ),
        StateDef(
            "stagflation",
            "스태그플레이션",
            "Stagflation",
            "stagflation",
            "CLI 3개월 변화가 0 이하이고 CPI YoY 3개월 변화가 양",
        ),
        StateDef(
            "deflation",
            "디플레이션",
            "Deflation",
            "deflation",
            "CLI 3개월 변화가 0 이하이고 CPI YoY 3개월 변화도 0 이하",
        ),
    ),
    score=None,
    inputs=(
        InputSpec(
            _CLI,
            "OECD CLI(미국, 진폭조정)",
            "monthly_lag:20",
            "참조월 값과 3개월 전 값의 차이",
        ),
        InputSpec(
            _CPI,
            "FRED CPIAUCSL(미국 소비자물가지수)",
            "monthly_lag:20",
            "전년 동월 대비 % 변화의 3개월 차이",
        ),
    ),
    rule_ko=(
        "참조월의 OECD 미국 CLI가 3개월 전보다 높으면 성장 상승, 소비자물가(CPIAUCSL)의 전년 동월 대비 "
        "변화율이 3개월 전 그 변화율보다 높으면 물가 상승으로 본다. 성장 상승·물가 하락은 골디락스, "
        "성장 상승·물가 상승은 리플레이션, 성장 하락·물가 상승은 스태그플레이션, 성장 하락·물가 하락은 "
        "디플레이션이다(같거나 낮으면 하락). 변화·YoY는 월 위치 기준이고 두 입력이 모두 있는 달만 판정한다."
    ),
    limitations_ko=(
        "최신 개정값에 공표 시차 규칙(참조월 다음 달 20일)을 씌운 자료다. 빈티지(당시 공표값) 자료는 P1b "
        "전에는 없어 사후 이력도 실시간과 같고, 개정이 큰 CLI에서는 실제 당시 판정과 다를 수 있다.",
        "국면은 Insight 자체 휴리스틱(F5)이다. 두 지표의 3개월 변화 부호만 쓰므로 변화가 작은 달에는 "
        "부호가 자주 뒤집히고, 학술 문헌의 4국면 정의가 아니다.",
    ),
    fidelity_targets=(
        FidelityTarget(
            "current_regime_phase",
            "같은 입력에서 현행 화면(module.regime.phase_history)과 월별 국면이 모두 같다",
            "정확히 일치(참조월 기준, 화면은 +1개월 시프트)",
            "descriptive",
        ),
    ),
    revised_policy="same",
)


class InsightPhase:
    spec = PHASE_SPEC

    def inputs(self, region: str) -> tuple[str, ...]:
        return (_CLI, _CPI)

    def compute(
        self, data: Mapping[str, PitSeries], ctx: ComputeContext
    ) -> ModelOutput:
        cli, cpi = data[_CLI], data[_CPI]
        # 개정이 없는 입력(빈티지 P1b 전) — ref_period마다 한 행. 판정일은 두 공표 중 늦은 쪽이다
        avail = {
            key: single_vintage_obs(s).set_index("ref_period")["available_at"]
            for key, s in ((_CLI, cli), (_CPI, cpi))
        }
        frame = regime.phase_frame(cli.latest(), cpi.latest())
        months = frame.index.to_timestamp()
        decided = pd.concat(
            [avail[_CLI].reindex(months), avail[_CPI].reindex(months)], axis=1
        ).max(axis=1)
        timeline = pd.DataFrame(
            {
                "decision_date": decided.to_numpy(),
                "ref_period": [str(p) for p in frame.index],
                "mode": "realtime",
                "state": frame["phase"].str.lower().to_numpy(),
                "score": float("nan"),
                "flags": "",
                "vintage_quality": "lag_rule",
            }
        )[TIMELINE_COLUMNS]
        indicators = pd.concat(
            [
                pd.DataFrame(
                    {
                        "date": months,
                        "mode": "realtime",
                        "indicator": name,
                        "value": frame[name].to_numpy(dtype="float64"),
                    }
                )
                for name in ("cli_delta", "cpi_yoy_delta")
            ],
            ignore_index=True,
        )[INDICATOR_COLUMNS]
        return ModelOutput(timeline=timeline, indicators=indicators)


INSIGHT_PHASE = registry.register(InsightPhase())
