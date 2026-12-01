"""읽기 전용 /regimes API의 응답 조립 (설계 §8.7, API 계약) — 산출물을 계약 모양으로 바꾸는 순수 함수.

app/routers/regimes.py가 RegimeStore로 산출물을 읽어(5분 캐시) 넘긴다. 여기서는 읽거나 쓰지 않고, 모델을 계산하지
않고, 레이크를 읽지 않는다(설계 §4.2·§8.7). 산출물에 이미 있는 값을 고르고, 창으로 자르고, 줄이고, 반올림하고,
이름을 붙일 뿐이다. 받은 dict·DataFrame(캐시된 산출물)은 고치지 않는다.

사용할 수 없음 = {"available": False, "reason", "detail"}. reason은 missing·rebuild_pending·failed·
input_missing·unknown_region이다(unit_block).
- 단위 산출물(시계열·평가)은 run.json이 없으면 missing이다.
- 단위가 재계산 대기·체크포인트이거나, 기록된 산출물 버전이 명세 버전과 다르면 rebuild_pending이다.
- 산출물 파일이 없으면 단위 상태(failed·input_missing)가 사유이고, ok인데 없으면 missing이다.
- 갱신에 실패했어도 지금 버전 산출물이 있으면 직전 이력을 보인다. 보드처럼 상태는 상세의 unit_status가 알린다.
- run.json에 기록이 없는 단위는 rebuild_pending이다(엔진의 "기록 없음 — 재구축 대기", 보드와 같다).

보드는 파일 그대로 돌려준다. summaries[q].counts만 질문 척도의 모든 값을 척도 순서로 싣는다(0 포함). 산출물은 0인
값을 싣지 않는다.

누수 감사 관문의 표시(ADR-0039 E0.6 "계산·표시", R59): 라우터가 보일 때마다 감사 기록으로 모델이 관문을 지나는지
(명세 (id, 버전)의 가장 최근 감사가 pass인지) 보고 넘긴다. 지나지 못하면 저장된 산출물에 측정값이 있어도 —
평가를 pass 때 계산했고 그 뒤 fail 기록이 들어와 다음 토요일 평가가 아직 돌지 않았어도 — 보이지 않는다.
- 보드 행·모델 상세의 측정 배지(kind measured)는 "누수 감사 전 — 미측정" 배지가 된다. 보드 파일은 종합 때 만든
  것이라 그 뒤의 기록을 모른다.
- 평가는 guard와, 머리·lag_rule 블록의 e2·e3 가운데 수치가 있는 값(미측정·대상 아님·null이 아닌 것)이
  {"status": "unmeasured", "reason": "leak_audit_pending"}가 되고, kind="performance" E6 목표의 결과(대상 아님
  no_target 제외)는 재현 함수의 관문 결과와 같은 모양(status unmeasured, computed null, note leak_audit_pending)이
  된다. E1·기술 목표·표본 등 수익형이 아닌 값은 그대로다.

시계열(series_view):
- 레인: 행을 판정 순으로 보고 상태와 보일 flags 토큰이 같고 이어진 행을 한 레인으로 묶는다(구간 압축, 줄이지
  않는다). 보일 토큰은 timeline flags를 쉼표로 나눈 토큰("" → [], R13) 가운데 key=value 기록 토큰(refit=YYYY-MM-DD
  등)을 뺀 것이다(R56). 기록 토큰은 레인을 끊지도 Lane.flags에 실리지도 않는다 — jpm_hmm 레인은 월마다 바뀌는 재추정
  날짜가 아니라 상태를 따른다. peak·trough·unconfirmed 등은 그대로 레인을 나눈다. 월간은 참조월이 이웃한 행만
  이어진 것으로 보고, 빈 달은 레인을 끊는다(R19). 다른 주기는 다음 행으로 늘 이어진다.
- 레인 위치는 판정일(KST 날짜)이다(§6.3, R14). 사후 행의 판정일은 자기 참조기간의 공표 시각이라 소급하는 모델은
  사후 레인이 일찍 시작한다.
  - 시작은 첫 행의 판정일이다.
  - 이어진 다음 행이 있으면 끝은 그 판정일이다. 그래서 레인이 빈틈 없이 잇닿는다.
  - 없으면 그 행의 상태가 버티는 기한이 끝이다. 월간은 다음 달 판정 기한(R50, synthesis.next_month_due — 일간
    상태·지도와 같은 기한)이고, 마지막 행은 단위 산출물을 쓴 시각(run.json built_at의 KST 날짜,
    synthesis.built_day — 일간 상태와 같은 상한)에서 멈춘다.
  - 끝은 시작보다 앞서지 않는다.
- 두 레인은 늘 담는다. revised_policy="same"이면 사후 레인 = 실시간 레인이고 revised_same_as_realtime은 모드와
  관계없이 True다(모델의 성질). mode는 지표·점수·vintage_segments가 따를 이력을 정한다. revised면 지표마다 사후
  행이 있으면 그것을, 없으면 실시간 행을 쓴다(ps_dating의 turning_point는 사후 모드에서만 보인다).
- 지표의 이름·단위·순서는 모델별 표 LAYOUTS가 정한다. 임계 상수 계열(threshold 등)은 패널이 아니라 thresholds로
  보인다.
- thresholds는 명세 ScoreDef 임계를 표가 정한 지표 id에 붙인다. 추측하지 않는다 — 표에 없는 임계는 싣지 않고,
  시험이 표를 명세·모델 산출물에 맞춘다. 지표가 아니라 점수(timeline score)에 긋는 임계(insight_gauge 35·65)면
  점수를 지표 "score"(명세 이름·단위·자릿수)로 함께 싣는다.
- 창(from·to, 날짜 포함): 점은 창 안의 날짜만 싣는다. 레인·시점 품질 구간은 창과 겹치는 것을 자르지 않고 싣는다.
  공식 연표는 전체를 싣는다(발표일 선이 창 안에 올 수 있다) — 화면이 창으로 자른다.
- 다운샘플: 돌려줄 가격·지표 점이 5년(달력)을 넘게 걸치면 둘 다 주(W-FRI)마다 그 주 마지막 관측(그 날짜·값)으로
  줄이고 downsampled="weekly"다. 꼭 5년이면 일간이다.
- 반올림: 가격·지표 4자리, 점수는 명세 decimals다. 유한하지 않은 값은 점을 싣지 않는다.
- 가격(R8)은 prices/{region}.parquet이다. 없으면 계산하지 않고 points []와 available False다.
- 공식 연표는 지도 음영이다(지역의 질문 지도마다 같은 사후 연표 전체가 있다). bear_markets_available도 지도 음영에
  종합이 써 둔 값이다(R57) — 그 회차가 지역 지수로 약세장 연표를 정했을 때만 True다. 지수를 읽지 못한 회차는
  약세장을 판정하지 못해 []이므로 이 값으로 "약세장 없음"과 "판정 못함"을 가른다(지수 종가 파일은 이전 회차의
  것이 남을 수 있어 근거로 쓰지 않는다). 값이 없는 옛 지도는 False로 본다. 지도가 없으면 침체는 코드에 든 기준
  연표(reference)로 채우고 약세장은 비우며 False다.

평가는 evaluation.json 그대로다({"available": True} 뒤에 파일의 키 순서). e2(와 lag_rule.e2) 칸의 수익률(mean·
median·std·diff_vs_all·ci90, %)만 2자리로 반올림한다. 상승 확률·표본 수·다른 평가는 그대로다.

지도는 파일의 그 질문 항목 그대로다. shading.bear_markets_available은 종합이 쓴 값이고, 값이 없는 옛 지도면
False를 싣는다.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Mapping, NamedTuple, Optional, Sequence

import numpy as np
import pandas as pd

from module.regimes.evaluate.reproduce import GATE_NOTE
from module.regimes.evaluate.runner import UNMEASURED
from module.regimes.evaluate.signals import NO_RECORD
from module.regimes.reference import load_cycles, recession_spans
from module.regimes.spec import Cadence, ModelSpec, Question, scale_json
from module.regimes.synthesis import (
    UNMEASURED_TEXT,
    UNRECORDED_STATUS,
    built_day,
    next_month_due,
    official_spans,
)

# prices/{region}.parquet에 든 지역 평가 지수(R8)
REGION_INDEX = {"KR": "KOSPI", "US": "S&P 500"}
SCORE = "score"  # 점수(timeline score)를 지표처럼 보일 때의 id
PRICE_DECIMALS = 4
INDICATOR_DECIMALS = 4
RETURN_DECIMALS = 2
DOWNSAMPLE_AFTER = pd.DateOffset(years=5)
# e2 칸에서 수익률(%)인 값 — 2자리로 반올림한다
RETURN_FIELDS = frozenset({"mean", "median", "std", "diff_vs_all", "ci90"})
NO_RECORD_BADGE = {"kind": "no_record", "text_ko": NO_RECORD}
UNMEASURED_BADGE = {"kind": "unmeasured", "text_ko": UNMEASURED_TEXT}
# e2·e3 값 가운데 수치가 없는 상태 — 관문이 닫혀도 그대로 둔다
_NO_FIGURES = frozenset({"unmeasured", "not_applicable"})
UNRECORDED_MESSAGE = "계산 기록 없음 — 재구축 대기"
_DATE_FORMAT = "%Y-%m-%d"
_QUESTION_ORDER = {question: i for i, question in enumerate(Question)}
# 단위 상태 → 산출물을 보일 수 없을 때의 사유. 재계산 대기·중이면 파일이 있어도 보이지 않는다
_STATUS_REASON = {
    "rebuild_pending": "rebuild_pending",
    "checkpoint": "rebuild_pending",
    "failed": "failed",
    "input_missing": "input_missing",
}
_STATUS_KO = {
    "rebuild_pending": "재계산 대기",
    "checkpoint": "재계산 중",
    "failed": "갱신 실패",
    "input_missing": "입력 자료 없음",
}


# ---- 지표 표 ----------------------------------------------------------------------------------------


class IndicatorDef(NamedTuple):
    name_ko: str
    unit: str


@dataclass(frozen=True)
class SeriesLayout:
    """모델 하나의 지표 표.

    - indicators: 지표 id → 이름·단위(보일 순서).
    - thresholds: 명세 ScoreDef 임계 이름 → 선을 그을 지표 id(SCORE면 점수).
    - constants: 임계 상수 계열. 패널로 보이지 않고 thresholds로 보인다.
    """

    indicators: Mapping[str, IndicatorDef]
    thresholds: Mapping[str, str] = field(default_factory=dict)
    constants: frozenset[str] = frozenset()


LAYOUTS: dict[str, SeriesLayout] = {
    "dm_bear": SeriesLayout(
        {"cum_return_24m": IndicatorDef("과거 24개월 누적수익", "%")},
        thresholds={"기준": "cum_return_24m"},
        constants=frozenset({"threshold"}),
    ),
    "lt_filter": SeriesLayout(
        {
            "running_peak": IndicatorDef("구간 최고가", "pt"),
            "running_trough": IndicatorDef("구간 최저가", "pt"),
            "drawdown_pct": IndicatorDef("최고가 대비 낙폭", "%"),
            "rise_pct": IndicatorDef("최저가 대비 상승폭", "%"),
        },
        thresholds={"약세 전환": "drawdown_pct", "강세 전환": "rise_pct"},
        constants=frozenset({"drawdown_threshold", "rise_threshold"}),
    ),
    "ps_dating": SeriesLayout(
        {
            "log_level": IndicatorDef("월말 종가의 자연로그", ""),
            "turning_point": IndicatorDef("사후 전환점 (월말 종가의 자연로그)", ""),
        }
    ),
    "dd_proietti": SeriesLayout(
        {
            "s_plus": IndicatorDef("τ-최고가 뒤 경과 거래일 (S⁺)", "거래일"),
            "s_minus": IndicatorDef("τ-최저가 뒤 경과 거래일 (S⁻)", "거래일"),
        }
    ),
    "tsmom": SeriesLayout(
        {"cum_excess_12m": IndicatorDef("과거 12개월 누적 초과수익", "%")},
        thresholds={"기준": "cum_excess_12m"},
        constants=frozenset({"threshold"}),
    ),
    "ghm_cycle": SeriesLayout(
        {
            "slow_mean_excess_12m": IndicatorDef("12개월 평균 월 초과수익 (SLOW)", "%"),
            "fast_excess_1m": IndicatorDef("당월 초과수익 (FAST)", "%"),
        }
    ),
    "cgh_state": SeriesLayout(
        {"cum_return_36m": IndicatorDef("과거 36개월 누적수익", "%")},
        thresholds={"기준": "cum_return_36m"},
        constants=frozenset({"threshold"}),
    ),
    "jpm_hmm": SeriesLayout(
        {"p_up": IndicatorDef("상승 상태 확률 P(Up) (실시간 filtered, 0~1)", "")},
        thresholds={"기준": "p_up"},
    ),
    "insight_phase": SeriesLayout(
        {
            "cli_delta": IndicatorDef("OECD CLI 3개월 변화", ""),
            "cpi_yoy_delta": IndicatorDef("CPI 전년 동월 대비 변화율의 3개월 변화", "%p"),
        }
    ),
    "insight_gauge": SeriesLayout(
        {
            "t10y2y_score": IndicatorDef("10년−2년 금리차 점수", "점"),
            "hy_rel_score": IndicatorDef("HYG−IEF 상대수익 점수", "점"),
            "vix_score": IndicatorDef("VIX 점수", "점"),
            "unrate_gap_score": IndicatorDef("실업률 갭 점수", "점"),
        },
        thresholds={"낮음·중립 경계": SCORE, "중립·높음 경계": SCORE},
    ),
}
_NO_LAYOUT = SeriesLayout({})


# ---- 단위 상태·사용할 수 없음 --------------------------------------------------------------------------


def unavailable(reason: str, detail: str) -> dict:
    return {"available": False, "reason": reason, "detail": detail}


def unit_record(run: Optional[dict], model_id: str, region: str) -> tuple[str, Optional[dict]]:
    """(단위 상태, run.json 단위 기록). 기록이 없으면 상태는 rebuild_pending이다."""
    record = ((run or {}).get("units") or {}).get(f"{model_id}/{region}")
    return (record or {}).get("status") or UNRECORDED_STATUS, record


def region_unavailable(spec: ModelSpec, region: str) -> dict:
    regions = ", ".join(spec.regions)
    return unavailable(
        "unknown_region", f"{spec.id}는 {region} 지역을 다루지 않는다(명세 지역: {regions})"
    )


def unit_block(
    spec: ModelSpec, region: str, run: Optional[dict], *, has_artifact: bool, artifact_ko: str
) -> Optional[dict]:
    """단위 산출물(시계열·평가)을 보일 수 없으면 available:false 본문, 보일 수 있으면 None."""
    if run is None:
        return unavailable("missing", "국면 산출물이 아직 없다 — 첫 재구축 회차가 만든다")
    status, record = unit_record(run, spec.id, region)
    message = record.get("message") if record is not None else UNRECORDED_MESSAGE
    reason = _STATUS_REASON.get(status)
    if reason == "rebuild_pending":
        return unavailable(reason, _status_detail(status, message))
    stored = (record or {}).get("model_version", spec.version)
    if stored != spec.version:
        return unavailable(
            "rebuild_pending",
            f"저장된 산출물은 모델 버전 {stored}의 것이다(지금 {spec.version}) — 재구축 대기",
        )
    if not has_artifact:
        if reason is not None:
            return unavailable(reason, _status_detail(status, message))
        return unavailable("missing", f"{artifact_ko} 산출물이 아직 없다 — 다음 국면 회차가 만든다")
    return None


def unknown_states(spec: ModelSpec, timeline: pd.DataFrame) -> list[str]:
    """timeline의 상태 가운데 지금 명세에 없는 것(버전을 올린 뒤 재구축 전의 옛 이력 등)."""
    codes = {state.code for state in spec.states}
    return sorted(set(timeline["state"].astype(str)) - codes)


def _status_detail(status: str, message: Optional[str]) -> str:
    head = _STATUS_KO.get(status, status)
    return f"{head} — {message}" if message else head


# ---- 보드·카탈로그·상세 ---------------------------------------------------------------------------------


def board_view(board: dict, measured: frozenset[str] = frozenset()) -> dict:
    """보드 파일 그대로. summaries[q].counts는 척도의 모든 값을 척도 순서로(0 포함) — 척도 밖 값도 잃지 않는다.
    measured는 지금 감사 관문을 지나는 모델 id다 — 그 밖 모델 행의 측정 배지는 미측정 배지로 바꾼다."""
    scales = board.get("scales") or {}
    summaries = {}
    for question, summary in (board.get("summaries") or {}).items():
        scale = scales.get(question) or scale_json(Question(question))
        counts = summary.get("counts") or {}
        filled = {level["code"]: int(counts.get(level["code"], 0)) for level in scale["levels"]}
        filled.update({code: n for code, n in counts.items() if code not in filled})
        summaries[question] = {**summary, "counts": filled}
    rows = [_gated_badge(row, row.get("model_id") in measured) for row in board.get("rows") or []]
    return {**board, "summaries": summaries, "rows": rows}


def catalog_view(
    specs: Sequence[ModelSpec],
    run: Optional[dict],
    boards: Mapping[str, Optional[dict]],
    unimplemented: Mapping[str, list],
) -> dict:
    """RegimeCatalog — 구현 모델은 질문(Q1~Q6) → 모델 id 순이고, 지역마다 단위 상태(run.json)와 보드의 현재 판정."""
    implemented = []
    for spec in sorted(specs, key=lambda s: (_QUESTION_ORDER[s.question], s.id)):
        regions = []
        for region in spec.regions:
            status, _ = unit_record(run, spec.id, region)
            row = _board_row(boards.get(region), spec.id)
            regions.append(
                {
                    "region": region,
                    "unit_status": status,
                    "state": row["state"] if row else None,
                    "decision_date": row["decision_date"] if row else None,
                }
            )
        implemented.append({"spec": spec.to_json(), "regions": regions})
    return {
        "available": True,
        "implemented": implemented,
        "not_implemented": unimplemented["not_implemented"],
        "secondary_only": unimplemented["secondary_only"],
    }


def model_detail(
    spec: ModelSpec,
    region: str,
    run: Optional[dict],
    board: Optional[dict],
    evaluation: Optional[dict],
    *,
    measured: bool = False,
) -> dict:
    """RegimeModelDetail — 명세와 단위 상태는 늘 보인다. current는 보드 행(없으면 None), 평가 요약은 단위 산출물과
    버전이 같은 evaluation.json의 e1과 보드 행의 배지다(행이 없으면 "실시간 기록 없음"). measured는 지금 감사 관문을
    지나는지다 — 아니면 측정 배지를 미측정 배지로 바꾼다(e1은 수익형이 아니라 그대로)."""
    status, record = unit_record(run, spec.id, region)
    current = _gated_badge(_board_row(board, spec.id), measured)
    version = (record or {}).get("model_version", spec.version)
    same_version = isinstance(evaluation, dict) and evaluation.get("model_version") == version
    return {
        "available": True,
        "spec": spec.to_json(),
        "region": region,
        "unit_status": status,
        "unit_message": record.get("message") if record is not None else UNRECORDED_MESSAGE,
        "inputs_as_of": dict((record or {}).get("inputs_as_of") or {}),
        "current": current,
        "evaluation_summary": {
            "e1": evaluation.get("e1") if same_version else None,
            "e3_badge": current["badge"] if current else dict(NO_RECORD_BADGE),
        },
    }


def _board_row(board: Optional[dict], model_id: str) -> Optional[dict]:
    rows = (board or {}).get("rows") or []
    return next((row for row in rows if row.get("model_id") == model_id), None)


def _gated_badge(row: Optional[dict], measured: bool) -> Optional[dict]:
    """measured가 아니면 측정 배지를 미측정 배지로 바꾼 새 행. 받은 행(캐시된 산출물)은 고치지 않는다."""
    if row is None or measured or (row.get("badge") or {}).get("kind") != "measured":
        return row
    return {**row, "badge": dict(UNMEASURED_BADGE)}


# ---- 시계열 -----------------------------------------------------------------------------------------


class _History(NamedTuple):
    """한 이력(실시간 또는 사후)의 행(판정 순)과 행마다 [시작, 끝] 날짜, 다음 행으로 이어지는지(길이 n − 1)."""

    rows: pd.DataFrame
    starts: np.ndarray
    ends: np.ndarray
    linked: np.ndarray


def series_view(
    spec: ModelSpec,
    region: str,
    record: Optional[dict],
    timeline: pd.DataFrame,
    indicators: Optional[pd.DataFrame],
    prices: Optional[pd.DataFrame],
    maps: Optional[dict],
    *,
    mode: str,
    start: Optional[pd.Timestamp] = None,
    end: Optional[pd.Timestamp] = None,
) -> dict:
    """RegimeSeries. start·end는 창(날짜, 포함)이고 None이면 열린 끝이다. record는 run.json 단위 기록이다(built_at)."""
    same = spec.revised_policy == "same"
    cap = built_day(record)
    window = (start, end)
    realtime = _history(spec, region, timeline, "realtime", cap)
    revised = realtime if same else _history(spec, region, timeline, "revised", cap)
    selected = revised if mode == "revised" else realtime
    layout = LAYOUTS.get(spec.id, _NO_LAYOUT)

    panels: list[tuple[str, IndicatorDef, pd.Series, int]] = []
    if spec.score is not None and SCORE in layout.thresholds.values():
        meta = IndicatorDef(spec.score.name_ko, spec.score.unit)
        panels.append((SCORE, meta, _score_series(selected), spec.score.decimals))
    for name, meta, series in _indicator_series(layout, indicators, mode == "revised"):
        panels.append((name, meta, series, INDICATOR_DECIMALS))
    price = _clean(_price_series(prices), window)
    panels = [(name, meta, _clean(series, window), digits) for name, meta, series, digits in panels]
    weekly = _over_downsample_span([price, *(series for _, _, series, _ in panels)])
    if weekly:
        price = _weekly(price)
        panels = [(name, meta, _weekly(series), digits) for name, meta, series, digits in panels]
    return {
        "available": True,
        "mode": mode,
        "revised_same_as_realtime": same,
        "downsampled": "weekly" if weekly else "daily",
        "price": {
            "name_ko": REGION_INDEX[region],
            "points": _points(price, PRICE_DECIMALS),
            "available": prices is not None,
        },
        "lanes": {
            "realtime": _lanes(spec, realtime, window),
            "revised": _lanes(spec, revised, window),
        },
        "indicators": [
            {"id": name, "name_ko": meta.name_ko, "unit": meta.unit, "points": _points(s, digits)}
            for name, meta, s, digits in panels
        ],
        "thresholds": _thresholds(spec, layout),
        "official": _official(region, maps),
        "vintage_segments": _segments(selected, window),
    }


def _history(
    spec: ModelSpec, region: str, timeline: pd.DataFrame, mode: str, cap: Optional[pd.Timestamp]
) -> _History:
    rows = timeline[timeline["mode"] == mode]
    rows = rows.assign(decision_date=pd.to_datetime(rows["decision_date"]))
    rows = rows.sort_values("decision_date", kind="mergesort").reset_index(drop=True)
    n = len(rows)
    starts = pd.DatetimeIndex(rows["decision_date"]).normalize().to_numpy()
    if n == 0:
        return _History(rows, starts, starts.copy(), np.zeros(0, dtype=bool))
    linked = _linked(spec.cadence, rows["ref_period"])
    ends = np.empty(n, dtype="datetime64[ns]")
    # 다음 행이 있으면 그 판정일까지(레인이 잇닿는다), 마지막 행은 단위 산출물을 쓴 날까지(모르면 자기 판정일)
    ends[:-1] = starts[1:]
    ends[-1] = starts[-1] if cap is None else cap.to_datetime64()
    if spec.cadence == Cadence.MONTHLY:
        # 다음 달 판정이 없는(빈 달 앞·마지막) 행은 다음 달 판정 기한에서 멈춘다(R50). 기한을 모르면 그대로 둔다
        open_rows = np.flatnonzero(np.append(~linked, True))
        due = next_month_due(spec, region, rows["ref_period"].iloc[open_rows])
        due = due.normalize().to_numpy()
        known = ~np.isnat(due)
        ends[open_rows[known]] = np.minimum(ends[open_rows[known]], due[known])
    return _History(rows, starts, np.maximum(ends, starts), linked)


def _linked(cadence: Cadence, refs: pd.Series) -> np.ndarray:
    """행 i와 i+1이 이어지는가. 월간은 참조월이 이웃할 때만(빈 달이 끊는다, R19), 다른 주기는 늘 이어진다."""
    if cadence != Cadence.MONTHLY:
        return np.ones(max(len(refs) - 1, 0), dtype=bool)
    months = pd.PeriodIndex([str(ref)[:7] for ref in refs], freq="M").asi8
    return np.diff(months) <= 1


def _runs(breaks: np.ndarray) -> list[tuple[int, int]]:
    """끊김(길이 n − 1)으로 나눈 연속 구간의 (첫 행, 마지막 행)."""
    cuts = np.flatnonzero(breaks) + 1
    firsts = np.concatenate(([0], cuts))
    lasts = np.concatenate((cuts - 1, [len(breaks)]))
    return list(zip(firsts.tolist(), lasts.tolist()))


def _lanes(spec: ModelSpec, history: _History, window: tuple) -> list[dict]:
    rows = history.rows
    if rows.empty:
        return []
    states = rows["state"].astype(str).to_numpy()
    flags = _shown_flags(rows["flags"])
    breaks = (states[1:] != states[:-1]) | (flags[1:] != flags[:-1]) | ~history.linked
    scale = {state.code: state.scale_value for state in spec.states}
    return [
        {
            "start": _day(history.starts[first]),
            "end": _day(history.ends[last]),
            "state": str(states[first]),
            "scale_value": scale[states[first]],
            "flags": [token for token in flags[first].split(",") if token],
        }
        for first, last in _runs(breaks)
        if _overlaps(history.starts[first], history.ends[last], window)
    ]


def _shown_flags(flags: pd.Series) -> np.ndarray:
    """행마다 보일 flags — 쉼표로 나눈 토큰(R13)에서 key=value 기록 토큰(refit=YYYY-MM-DD 등)을 빼고 다시 쉼표로
    이은 문자열(R56). 레인을 끊는 비교와 Lane.flags가 함께 쓴다. 값 종류가 적어 서로 다른 문자열마다 한 번만 나눈다."""
    raw = flags.fillna("").astype(str)
    shown = {
        value: ",".join(token for token in value.split(",") if token and "=" not in token)
        for value in raw.unique()
    }
    return raw.map(shown).to_numpy(dtype=object)


def _segments(history: _History, window: tuple) -> list[dict]:
    """같은 시점 품질이 이어진 구간(판정 순, 빈 달은 끊지 않는다 — 평가의 quality_segments와 같다)."""
    rows = history.rows
    if rows.empty:
        return []
    quality = rows["vintage_quality"].astype(str).to_numpy()
    return [
        {
            "start": _day(history.starts[first]),
            "end": _day(history.ends[last]),
            "quality": str(quality[first]),
        }
        for first, last in _runs(quality[1:] != quality[:-1])
        if _overlaps(history.starts[first], history.ends[last], window)
    ]


def _overlaps(first, last, window: tuple) -> bool:
    lo, hi = window
    return (lo is None or last >= lo.to_datetime64()) and (
        hi is None or first <= hi.to_datetime64()
    )


def _score_series(history: _History) -> pd.Series:
    """점수(timeline score)를 판정일(KST 날짜)에 놓은 계열."""
    values = pd.to_numeric(history.rows["score"], errors="coerce").to_numpy(dtype="float64")
    return pd.Series(values, index=pd.DatetimeIndex(history.starts))


def _indicator_series(
    layout: SeriesLayout, indicators: Optional[pd.DataFrame], use_revised: bool
) -> list[tuple[str, IndicatorDef, pd.Series]]:
    """보일 지표 — 표 순서, 표에 없는 id는 그 뒤에 이름순(이름은 id). 사후 모드는 지표마다 사후 행이 있으면 그것을,
    없으면 실시간 행을 쓴다. 임계 상수 계열은 뺀다."""
    if indicators is None or indicators.empty:
        return []
    shown = indicators[~indicators["indicator"].isin(layout.constants)]
    groups: dict[str, dict[str, pd.DataFrame]] = {}
    for (name, mode), group in shown.groupby(["indicator", "mode"], sort=False):
        groups.setdefault(str(name), {})[str(mode)] = group
    order = [name for name in layout.indicators if name in groups]
    order += sorted(set(groups) - set(layout.indicators))
    out = []
    for name in order:
        by_mode = groups[name]
        group = by_mode.get("revised") if use_revised else None
        group = by_mode.get("realtime") if group is None else group
        if group is None:  # 사후 행뿐인 지표는 실시간 모드에서 보이지 않는다
            continue
        values = pd.to_numeric(group["value"], errors="coerce").to_numpy(dtype="float64")
        series = pd.Series(values, index=pd.DatetimeIndex(group["date"]))
        out.append((name, layout.indicators.get(name) or IndicatorDef(name, ""), series))
    return out


def _price_series(prices: Optional[pd.DataFrame]) -> pd.Series:
    if prices is None or prices.empty:
        return pd.Series([], index=pd.DatetimeIndex([]), dtype="float64")
    values = pd.to_numeric(prices["close"], errors="coerce").to_numpy(dtype="float64")
    return pd.Series(values, index=pd.DatetimeIndex(prices["date"]))


def _clean(series: pd.Series, window: tuple) -> pd.Series:
    """날짜(자정) 순, 같은 날은 마지막 값, 유한한 값, 창 안의 날짜만."""
    series = pd.Series(series.to_numpy(dtype="float64"), index=series.index.normalize())
    series = series[np.isfinite(series.to_numpy())].sort_index(kind="mergesort")
    series = series[~series.index.duplicated(keep="last")]
    lo, hi = window
    if lo is not None:
        series = series[series.index >= lo]
    if hi is not None:
        series = series[series.index <= hi]
    return series


def _over_downsample_span(series_list: Sequence[pd.Series]) -> bool:
    """돌려줄 점 전체가 5년(달력)을 넘게 걸치는가."""
    present = [series for series in series_list if len(series)]
    if not present:
        return False
    first = min(series.index[0] for series in present)
    last = max(series.index[-1] for series in present)
    return first + DOWNSAMPLE_AFTER < last


def _weekly(series: pd.Series) -> pd.Series:
    """주(W-FRI, 토~금)마다 마지막 관측 — 그 관측의 날짜와 값을 그대로 둔다(금요일 표식으로 옮기지 않는다)."""
    if series.empty:
        return series
    weeks = series.index.to_period("W-FRI")
    last = np.append(np.asarray(weeks[1:] != weeks[:-1]), True)
    return series[last]


def _points(series: pd.Series, digits: int) -> list[list]:
    days = series.index.strftime(_DATE_FORMAT).tolist()
    return [[day, round(value, digits)] for day, value in zip(days, series.tolist())]


def _thresholds(spec: ModelSpec, layout: SeriesLayout) -> list[dict]:
    if spec.score is None:
        return []
    return [
        {"indicator": layout.thresholds[label], "label_ko": label, "value": float(value)}
        for label, value in spec.score.thresholds
        if label in layout.thresholds
    ]


def _official(region: str, maps: Optional[dict]) -> dict:
    """지도 음영(사후 연표와 bear_markets_available, R57). 지도가 없으면 기준 연표의 침체만 — 약세장은 판정 못함."""
    shading = next(
        (
            entry["shading"]
            for entry in (maps or {}).values()
            if isinstance(entry, dict) and entry.get("shading") is not None
        ),
        None,
    )
    if shading is None:
        return official_spans(recession_spans(region), load_cycles(region), None)
    return {
        "recessions": list(shading.get("recessions") or []),
        "bear_markets": list(shading.get("bear_markets") or []),
        "bear_markets_available": bool(shading.get("bear_markets_available", False)),
    }


def _day(value) -> str:
    return pd.Timestamp(value).strftime(_DATE_FORMAT)


# ---- 평가·지도 ---------------------------------------------------------------------------------------


def evaluation_view(spec: ModelSpec, evaluation: dict, *, measured: bool = False) -> dict:
    """RegimeEvaluation — evaluation.json 그대로, e2 칸의 수익률만 2자리. 명세 버전과 다른 평가는 보이지 않는다.
    measured는 지금 감사 관문을 지나는지다 — 아니면 수익형 수치를 미측정으로 바꾼다(_gated_evaluation)."""
    stored = evaluation.get("model_version")
    if stored != spec.version:
        return unavailable(
            "rebuild_pending",
            f"평가는 모델 버전 {stored}의 결과다(지금 {spec.version}) — 재구축 뒤 토요일 회차가 다시 "
            "평가한다",
        )
    body = {"available": True, **evaluation}
    if not measured:
        body = _gated_evaluation(spec, body)
    if "e2" in body:
        body["e2"] = _round_e2(body["e2"])
    lag_rule = body.get("lag_rule")
    if isinstance(lag_rule, dict) and "e2" in lag_rule:
        body["lag_rule"] = {**lag_rule, "e2": _round_e2(lag_rule["e2"])}
    return body


def _gated_evaluation(spec: ModelSpec, body: dict) -> dict:
    """관문을 지나지 못한 평가의 표시 — guard, 머리·lag_rule 블록의 e2·e3, 수익형 E6 결과를 미측정으로 바꾼 새 dict."""
    gated = dict(body)
    if "guard" in gated:
        gated["guard"] = dict(UNMEASURED)
    for key in ("e2", "e3"):
        if key in gated:
            gated[key] = _gated_block(gated[key])
    lag_rule = gated.get("lag_rule")
    if isinstance(lag_rule, dict):
        gated["lag_rule"] = {
            key: _gated_block(value) if key in ("e2", "e3") else value
            for key, value in lag_rule.items()
        }
    if isinstance(gated.get("e6"), list):
        performance = {t.id for t in spec.fidelity_targets if t.kind == "performance"}
        gated["e6"] = [_gated_target(result, performance) for result in gated["e6"]]
    return gated


def _gated_block(value):
    """수치가 있는 e2·e3 값(dict, 상태가 미측정·대상 아님이 아닌 것)은 미측정, 그 밖(null 등)은 그대로."""
    if isinstance(value, dict) and value.get("status") not in _NO_FIGURES:
        return dict(UNMEASURED)
    return value


def _gated_target(result, performance: set[str]):
    """수익형 E6 목표의 결과 — 재현 함수의 관문 결과와 같은 모양(원문값·허용 오차는 그대로). 대상 아님은 그대로."""
    if (
        not isinstance(result, dict)
        or result.get("target_id") not in performance
        or result.get("status") == "no_target"
    ):
        return result
    return {**result, "status": "unmeasured", "computed": None, "note": GATE_NOTE}


def _round_e2(e2):
    """measured e2의 상태·all 칸(기간 키 → 칸)마다 수익률을 반올림한다. 그 밖(unmeasured·None·문자열 값)은 그대로."""
    if not isinstance(e2, dict) or e2.get("status") != "measured":
        return e2
    return {
        key: (
            {horizon: _round_cell(cell) for horizon, cell in value.items()}
            if isinstance(value, dict)
            else value
        )
        for key, value in e2.items()
    }


def _round_cell(cell):
    if not isinstance(cell, dict):
        return cell
    return {key: _round_return(v) if key in RETURN_FIELDS else v for key, v in cell.items()}


def _round_return(value):
    if isinstance(value, list):
        return [_round_return(item) for item in value]
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return value
    return round(float(value), RETURN_DECIMALS)


def map_view(entry: dict) -> dict:
    """RegimeMap — 지도 파일의 그 질문 항목 그대로. bear_markets_available은 종합이 쓴 값(R57), 없으면 False."""
    shading = entry.get("shading") or {}
    available = bool(shading.get("bear_markets_available", False))
    return {**entry, "shading": {**shading, "bear_markets_available": available}}
