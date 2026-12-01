"""Insight 자체 모델 — 현행 화면의 규칙을 엔진 모델로 옮긴다.

- insight_phase: 성장×물가 4국면(module.regime.phase_frame)
- insight_gauge: 리스크오프 게이지(module.regime.risk_gauge)의 시점 이력 — 실시간은 확장창 백분위
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Sequence

import numpy as np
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
    ScoreDef,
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
            "Insight Invest 현행 성장×물가 국면 판정 (module/regime.py phase_frame · /regime/phase)",
            "server/module/regime.py#phase_frame",
            Evidence.ORIGINAL,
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
        "전에는 없어 사후 이력도 실시간과 같고, 개정이 큰 CLI에서는 실제 당시 판정과 다를 수 있다. 미국 정부 "
        "셧다운(2013년·2025년)으로 BLS 소비자물가 공표가 늦어진 달은 어떤 고정 공표 규칙보다도 늦게 나왔다 — 그 "
        "달의 행은 실제 공표 전의 값을 쓸 수 있다.",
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

    def compute(self, data: Mapping[str, PitSeries], ctx: ComputeContext) -> ModelOutput:
        cli, cpi = data[_CLI], data[_CPI]
        # 개정이 없는 입력(빈티지 P1b 전) — ref_period마다 한 행. 판정일은 두 공표 중 늦은 쪽이다
        avail = {
            key: single_vintage_obs(s).set_index("ref_period")["available_at"]
            for key, s in ((_CLI, cli), (_CPI, cpi))
        }
        frame = regime.phase_frame(cli.latest(), cpi.latest())
        months = frame.index.to_timestamp()
        decided = pd.concat([avail[_CLI].reindex(months), avail[_CPI].reindex(months)], axis=1).max(
            axis=1
        )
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


# ---- insight_gauge: 리스크오프 게이지(현행 risk_gauge)의 시점 이력 --------------------------------

_T10Y2Y = "t10y2y_daily"
_HYG = "hyg_daily"
_IEF = "ief_daily"
_VIX = "vix_daily"
_UNRATE = "unrate_monthly"
_GAUGE_INPUTS = (_T10Y2Y, _HYG, _IEF, _VIX, _UNRATE)

# 판정 시각 07:00 KST(자정에서의 거리). pd.Timedelta(hours=…)는 이 numpy에서 DeprecationWarning을 낸다
DECISION_TIME = np.timedelta64(7, "h")
HY_WINDOW = 126  # HYG−IEF 상대수익 창 — 두 종가가 다 있는 행의 위치로 센다(risk_gauge와 같다)
UNRATE_WINDOW = 12  # 실업률 최저를 찾는 최근 관측 수 — 위치로 센다(risk_gauge와 같다)
LOW_BELOW = 35.0  # 현행 화면(RiskGauge.tsx): 35 미만 낮음
HIGH_ABOVE = 65.0  # 65 초과 높음, 그 사이(경계 포함)는 중립
_WEIGHT = 0.25  # 네 구성요소 동일가중(risk_gauge와 같다)


@dataclass(frozen=True)
class GaugeComponent:
    indicator: str  # 실시간 구성요소 점수(0~100)의 지표 이름
    risk_when_low: bool  # True면 값이 낮을수록 위험 — 점수 = 100 − 백분위
    min_obs: int  # 행 시작에 필요한 공표 관측 수(설계 판단)


# risk_gauge와 같은 순서다 — 합산 순서까지 같아야 마지막 점수가 현행 화면과 비트까지 같다
GAUGE_COMPONENTS = (
    GaugeComponent("t10y2y_score", True, 252),
    GaugeComponent("hy_rel_score", True, 252),
    GaugeComponent("vix_score", False, 252),
    GaugeComponent("unrate_gap_score", False, 24),
)

GAUGE_SPEC = ModelSpec(
    id="insight_gauge",
    version="1",
    question=Question.STRESS,
    regions=("US",),
    horizon=Horizon.COINCIDENT,
    cadence=Cadence.DAILY,
    kind=Kind.RULE,
    name_ko="리스크오프 게이지 (Insight 현행)",
    name_en="Risk-off gauge (Insight current)",
    institution="Insight Invest",
    authors="Insight Invest",
    year=2026,
    sources=(
        SourceRef(
            "Insight Invest 현행 리스크오프 게이지 (module/regime.py risk_gauge · /regime/gauge)",
            "server/module/regime.py#risk_gauge",
            Evidence.ORIGINAL,
        ),
    ),
    fidelity=Fidelity.F5,
    substitutions=(),
    states=(
        StateDef("low", "낮음", "Low", "low", "게이지 점수가 35 미만"),
        StateDef(
            "neutral",
            "중립",
            "Neutral",
            "low",
            "게이지 점수가 35 이상 65 이하 — 질문 척도에서는 '낮음'으로 묶는다(설계 판단)",
        ),
        StateDef(
            "high",
            "높음",
            "High",
            "high",
            "게이지 점수가 65 초과 — '위기'가 아니라 '높음'으로 대응시킨다(설계 판단)",
        ),
    ),
    score=ScoreDef(
        "리스크오프 게이지(구성요소 백분위 점수의 동일가중 평균)",
        "점",
        1,
        (("낮음·중립 경계", LOW_BELOW), ("중립·높음 경계", HIGH_ABOVE)),
    ),
    inputs=(
        InputSpec(
            _T10Y2Y,
            "FRED T10Y2Y(미국 10년−2년 국채 금리차, 일간)",
            "fred_daily",
            "빈 날을 뺀 일간 값 — 점수 = 100 − 백분위",
        ),
        InputSpec(
            _HYG,
            "HYG 수정 종가(datastore us_prices, 일간)",
            "us_close",
            "IEF와 둘 다 있는 날만 이어 126거래일(위치) 수익률에서 같은 창의 IEF 수익률을 뺀다 — "
            "점수 = 100 − 백분위",
        ),
        InputSpec(
            _IEF,
            "IEF 수정 종가(datastore us_prices, 일간)",
            "us_close",
            "HYG 상대수익의 기준(같은 날·같은 126거래일 창)",
        ),
        InputSpec(
            _VIX,
            "FRED VIXCLS(CBOE VIX, 일간)",
            "fred_daily",
            "빈 날을 뺀 일간 값 — 점수 = 백분위",
        ),
        InputSpec(
            _UNRATE,
            "FRED UNRATE(미국 실업률, 월간)",
            "monthly_lag:12",
            "실업률 − 최근 12개 관측(위치) 최저 — 점수 = 백분위",
        ),
    ),
    rule_ko=(
        "현행 화면의 리스크오프 게이지(0~100, 높을수록 위험회피)를 판정 시각마다 다시 잰다. 구성요소 넷을 같은 "
        "비중(각 0.25)으로 평균한다. ① 10년−2년 국채 금리차: 점수 = 100 − 백분위(낮을수록 위험). ② HYG−IEF "
        "126거래일 상대수익(두 종가가 다 있는 날만 이어 126행 앞과 비교): 점수 = 100 − 백분위. ③ VIX: 점수 = "
        "백분위(높을수록 위험). ④ 실업률 − 최근 12개 관측 최저: 점수 = 백분위. 백분위는 그 구성요소의 관측 "
        "가운데 현재값보다 작은 값의 비율 × 100이다(현재값도 분모에 든다). 실시간 이력은 판정 시각까지 공표된 "
        "관측만으로 백분위를 잰다(확장창). 사후 이력은 같은 판정 시각의 같은 현재값을 전체 이력으로 잰다(현행 "
        "화면 방식). 판정은 07:00 KST에 하고, 값은 공표 시각과 같거나 그 뒤의 첫 07:00부터 쓰며, 구성요소 하나라도 "
        "새 값이 생긴 07:00마다 한 행을 낸다. 새 값이 없는 구성요소는 직전 값을 그대로 쓴다. 점수가 35 미만이면 낮음, "
        "35 이상 65 이하면 중립, 65 초과면 높음이다(반올림 전 점수). 질문 척도에는 낮음·중립을 '낮음', 높음을 "
        "'높음'으로 대응시키고 '위기'로는 대응시키지 않는다(설계 판단 — 경계가 상대 백분위이지 위기 정의가 "
        "아니다)."
    ),
    limitations_ko=(
        "질문 척도 대응(설계 판단): 35·65 경계는 구성요소 백분위 평균을 나눈 상대 구간이지 금융 위기의 정의가 "
        "아니다. 그래서 높음(65 초과)도 '위기'가 아니라 '높음'으로, 중립(35~65)은 '낮음'으로 대응시킨다. "
        "점수가 100에 가까워도 그 이력 안에서 드물게 나쁜 상태라는 뜻일 뿐이다.",
        "행 시작(설계 판단): 일간 구성요소 셋(금리차·HY 상대수익·VIX)이 각각 252개 이상, 실업률 갭이 24개월 "
        "이상 공표된 첫 판정 시각부터 판정한다. 그 전의 확장창 백분위는 표본이 짧아 흔들린다. 사후 이력도 같은 "
        "날부터다. HYG가 2007-04 상장이라 126거래일 창과 252개 관측이 쌓이는 미국 행은 빨라야 2008년 "
        "하반기부터다.",
        "판정 시각(설계 판단): 판정은 07:00 KST에만 한다. HYG·IEF 종가는 다음 날 07:00, FRED 일간"
        "(T10Y2Y·VIX)은 미국 날짜 + 2일 07:00, 실업률은 참조월 다음 달 12일 00:00(공표 시차 규칙 — BLS 고용 "
        "보고서는 10일 22:30 KST에도 나온다)에 나온 것으로 보고 공표 시각과 같거나 그 뒤의 첫 07:00부터 쓴다. 그래서 "
        "토·일(KST)에도 행이 있고, 월요일 행은 실업률이 새로 나온 날뿐이다.",
        "사후 이력은 현행 화면 방식(전체 이력 백분위)이라 판정 시각 뒤의 관측이 백분위에 섞인다 — 당시 판단의 "
        "기록이 아니다. 실시간 이력은 그 시각까지 공표된 자료로 현행 화면을 돌린 값과 같고, 마지막 판정에서는 두 "
        "이력이 같다.",
        "입력은 최신값이다. 실업률은 최신 개정값에 공표 시차 규칙을 씌운 자료(lag_rule)라 모든 행의 시점 품질이 "
        "lag_rule이다. 빈티지(당시 공표값) 자료는 P1b 전에는 없다. FRED T10Y2Y·VIX의 공표 시각(미국 날짜 + 2일 "
        "07:00)도 실제 공표 기록이 아니라 규칙이다. 미국 정부 셧다운(2013년·2025년)으로 BLS 고용 보고서(실업률) "
        "공표가 늦어진 달은 어떤 고정 공표 규칙보다도 늦게 나왔다 — 그 달의 행은 실제 공표 전의 값을 쓸 수 있다.",
        "Insight 자체 휴리스틱(F5)이다. 구성요소 선택·동일가중·35/65 경계는 학술 문헌이나 기관의 정의가 아니다. "
        "126거래일 창과 12개월 최저는 날짜가 아니라 관측 위치로 세므로 빠진 날·달이 있으면 창이 그만큼 길어진다"
        "(현행과 같다). 화면이 함께 보여 주는 HY OAS(BAMLH0A0HYM2)는 표시용이라 점수에 쓰지 않는다.",
    ),
    fidelity_targets=(
        FidelityTarget(
            "current_risk_gauge",
            "같은 입력에서 마지막 판정의 사후 점수가 현행 화면(module.regime.risk_gauge)의 점수와 같다. 실시간 "
            "행은 그 판정 시각까지 공표된 자료로 돌린 현행 화면의 점수와 같다",
            "상대오차 1e-9",
            "descriptive",
        ),
    ),
    revised_policy="separate",
)


def expanding_percentile(values: Sequence[float] | np.ndarray) -> np.ndarray:
    """확장창 백분위 — i번째 값보다 작은 값이 0…i번째 관측(자기 포함) 가운데 차지하는 비율 × 100.

    관측마다 그때까지의 표본에 risk_gauge의 _percentile을 쓴 값과 같다(같은 값은 세지 않는다).
    expanding rank(method="min") − 1이 앞선 관측 가운데 더 작은 값의 수이고, pandas가 skiplist로 세어
    O(n log n)이다.
    """
    x = pd.Series(np.asarray(values, dtype="float64"))
    smaller = x.expanding().rank(method="min").to_numpy() - 1.0
    return smaller / np.arange(1, len(x) + 1) * 100


def full_percentile(values: Sequence[float] | np.ndarray) -> np.ndarray:
    """전체 이력 백분위 — 값마다 모든 관측 가운데 그 값보다 작은 비율 × 100(risk_gauge의 _percentile)."""
    x = np.asarray(values, dtype="float64")
    smaller = np.searchsorted(np.sort(x), x, side="left")
    return smaller / max(len(x), 1) * 100


def hy_relative_return(hyg: pd.Series, ief: pd.Series) -> pd.Series:
    """HYG−IEF 126거래일 상대수익(risk_gauge와 같은 식). 두 종가가 다 있는 날만 이어(dropna) 126행 앞(위치)과
    비교한다 — 날짜가 아니라 공통 거래일 수로 센다."""
    px = pd.concat({"HYG": hyg, "IEF": ief}, axis=1).dropna()
    rel = (px["HYG"] / px["HYG"].shift(HY_WINDOW) - 1) - (
        px["IEF"] / px["IEF"].shift(HY_WINDOW) - 1
    )
    return rel.dropna()


def unemployment_gap(unrate: pd.Series) -> pd.Series:
    """실업률 − 최근 12개 관측(위치, 자기 포함) 최저(risk_gauge와 같은 식)."""
    gap = unrate - unrate.rolling(UNRATE_WINDOW, min_periods=UNRATE_WINDOW).min()
    return gap.dropna()


def gauge_decision_times(available: pd.DatetimeIndex | pd.Series) -> pd.DatetimeIndex:
    """공표 시각마다 그 값을 처음 쓰는 판정 시각 — 같거나 늦은 첫 07:00(KST naive)."""
    available = pd.DatetimeIndex(available)
    same_day = available.normalize() + DECISION_TIME
    return same_day.where(same_day >= available, same_day + np.timedelta64(1, "D"))


def gauge_states(scores: Sequence[float] | np.ndarray) -> np.ndarray:
    """현행 화면의 구간 — 35 미만 low, 65 초과 high, 그 사이(경계 포함) neutral. 반올림 전 점수로 가른다."""
    scores = np.asarray(scores, dtype="float64")
    states = np.select([scores < LOW_BELOW, scores > HIGH_ABOVE], ["low", "high"], "neutral")
    return states.astype(object)


def _published(series: PitSeries) -> pd.DataFrame:
    """단일 빈티지 관측(참조일 index, 열 available_at·value).

    위치 기준 창(126거래일·12개월)과 확장창 백분위는 판정 시각까지의 자료가 참조일 순서의 앞부분이어야 셀 수
    있다 — 공표 시각이 참조일 순서를 따르지 않으면 ValueError다(시장 종가·공표 시차 규칙은 늘 따른다).
    """
    obs = single_vintage_obs(series)
    if not obs["available_at"].is_monotonic_increasing:
        raise ValueError(
            f"{series.series_id}: 공표 시각이 참조일 순서를 따르지 않는다 — 판정 시각까지의 자료가 앞부분이 "
            "아니라 위치 기준 창과 확장창 백분위를 셀 수 없다"
        )
    return obs.set_index("ref_period")[["available_at", "value"]]


def gauge_components(data: Mapping[str, PitSeries]) -> list[pd.DataFrame]:
    """구성요소 넷(GAUGE_COMPONENTS 순)의 관측 — 참조일 index, 열 available_at(값을 계산할 수 있게 된 공표
    시각)·value.

    HYG−IEF 상대수익은 그날 두 종가 가운데 늦은 공표 시각에 생긴다(126행 앞 종가는 그보다 먼저 공표됐다).
    실업률 갭은 그 달 실업률의 공표 시각에 생긴다.
    """
    obs = {key: _published(data[key]) for key in _GAUGE_INPUTS}
    rel = hy_relative_return(obs[_HYG]["value"], obs[_IEF]["value"])
    rel_at = pd.concat([obs[_HYG]["available_at"], obs[_IEF]["available_at"]], axis=1).max(axis=1)
    gap = unemployment_gap(obs[_UNRATE]["value"])
    gap_at = obs[_UNRATE]["available_at"]
    return [
        obs[_T10Y2Y],
        pd.DataFrame({"available_at": rel_at.reindex(rel.index), "value": rel}),
        obs[_VIX],
        pd.DataFrame({"available_at": gap_at.reindex(gap.index), "value": gap}),
    ]


def gauge_history(components: Sequence[pd.DataFrame]) -> pd.DataFrame:
    """판정 시각마다 실시간 구성요소 점수 넷(GAUGE_COMPONENTS 지표 이름)과 게이지 점수(realtime·revised).

    - 판정 시각: 구성요소마다 새 값을 처음 쓰는 07:00(gauge_decision_times)의 합집합
    - 구성요소 값: 그 시각까지 공표된 마지막 관측(asof) — 새 값이 없는 구성요소는 직전 값을 그대로 쓴다
    - 백분위: 실시간은 그 시각까지 공표된 관측만(확장창), 사후는 전체 이력(현행 화면 방식)
    - 행 시작(설계 판단): 모든 구성요소가 min_obs개 이상 공표된 첫 판정 시각부터
    index는 판정 시각(decision_date)이다.
    """
    decided = [gauge_decision_times(c["available_at"]).to_numpy() for c in components]
    times = np.unique(np.concatenate(decided))
    # 판정 시각마다 구성요소별로 그때까지 쓸 수 있는 마지막 관측의 위치(없으면 −1)
    last = [np.searchsorted(d, times, side="right") - 1 for d in decided]
    ready = np.logical_and.reduce(
        [pos + 1 >= part.min_obs for pos, part in zip(last, GAUGE_COMPONENTS)]
    )
    times, last = times[ready], [pos[ready] for pos in last]
    scores: dict[str, np.ndarray] = {}
    weighted: dict[str, list[np.ndarray]] = {"realtime": [], "revised": []}
    for component, part, pos in zip(components, GAUGE_COMPONENTS, last):
        values = component["value"].to_numpy(dtype="float64")
        now = _component_score(expanding_percentile(values)[pos], part)
        scores[part.indicator] = now
        weighted["realtime"].append(now * _WEIGHT)
        weighted["revised"].append(_component_score(full_percentile(values)[pos], part) * _WEIGHT)
    history = pd.DataFrame(scores, index=pd.DatetimeIndex(times, name="decision_date"))
    for mode, parts in weighted.items():
        history[mode] = _row_sums(parts)
    return history


def _component_score(percentile: np.ndarray, part: GaugeComponent) -> np.ndarray:
    return 100 - percentile if part.risk_when_low else percentile


def _row_sums(parts: Sequence[np.ndarray]) -> np.ndarray:
    """행마다 구성요소 가중 점수를 risk_gauge처럼 내장 sum()으로 더한다(같은 순서). Python 3.12의 sum()은
    보정 합(Neumaier)이라 numpy로 왼쪽부터 더하면 마지막 자리가 현행 화면과 다를 수 있다."""
    rows = zip(*(part.tolist() for part in parts))
    return np.array([sum(row) for row in rows], dtype="float64")


def _gauge_timeline(history: pd.DataFrame) -> pd.DataFrame:
    """판정 시각마다 실시간·사후 한 행씩(실시간 먼저) — 사후 행도 같은 판정 시각·ref_period를 쓴다(R14).

    ref_period는 판정 시각의 KST 날짜다. 모든 행이 실업률(lag_rule)을 써 가장 약한 품질인 lag_rule이다(R21).
    두 레인을 한 표로 만든다 — 빈 표 둘을 pd.concat하면 이 pandas·numpy에서 DeprecationWarning이 난다.
    """
    modes = ("realtime", "revised")
    score = np.concatenate([history[mode].to_numpy(dtype="float64") for mode in modes])
    ref_period = history.index.strftime("%Y-%m-%d").to_numpy(dtype=object)
    return pd.DataFrame(
        {
            "decision_date": np.tile(history.index.to_numpy(), len(modes)),
            "ref_period": np.tile(ref_period, len(modes)),
            "mode": np.repeat(np.array(modes, dtype=object), len(history)),
            "state": gauge_states(score),
            "score": score,
            "flags": "",
            "vintage_quality": "lag_rule",
        }
    )[TIMELINE_COLUMNS]


class InsightGauge:
    spec = GAUGE_SPEC

    def inputs(self, region: str) -> tuple[str, ...]:
        return _GAUGE_INPUTS

    def compute(self, data: Mapping[str, PitSeries], ctx: ComputeContext) -> ModelOutput:
        history = gauge_history(gauge_components(data))
        # 지표: 실시간 구성요소 점수 넷(0~100), 판정 시각의 날짜에 붙인다
        names = [part.indicator for part in GAUGE_COMPONENTS]
        indicators = pd.DataFrame(
            {
                "date": np.tile(history.index.normalize().to_numpy(), len(names)),
                "mode": "realtime",
                "indicator": np.repeat(names, len(history)),
                "value": np.concatenate([history[name].to_numpy() for name in names]),
            }
        )[INDICATOR_COLUMNS]
        return ModelOutput(timeline=_gauge_timeline(history), indicators=indicators)


INSIGHT_GAUGE = registry.register(InsightGauge())
