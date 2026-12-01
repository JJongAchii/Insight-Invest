"""종합 — 보드(S1 질문별 요약·S2 행)·일간 상태·국면 지도(S3)·지수 종가·원장 스냅샷 (설계 §8.5~8.7, API 계약).

순수 조립 함수만 둔다 — 읽기·쓰기는 빌더(scripts/build_insights.py의 build_regime_lab)와 RegimeStore가 한다. 산출물은
API 계약 모양 그대로라 읽기 전용 API(Task 17)가 고치지 않고 돌려준다. 날짜는 ISO 문자열, 판정일은
"YYYY-MM-DDTHH:MM"(KST)이고 질문 순서는 Q1~Q6(Question 선언 순서)이다.

보드(build_board) — RegimeBoard:
- 행(S2): 지역의 등록 모델마다 저장된 timeline의 마지막 실시간 행을 단위 상태와 관계없이 보이고 unit_status를 단다
  (run.json 단위 기록의 status, 기록이 없으면 엔진처럼 rebuild_pending). 실시간 행이 없는 단위는 행이 없다. 질문 → 모델 id 순.
  - last_change: 마지막 상태가 시작된 판정일과 그 전 상태 — 실제 행으로 본다(빈 달·뒤집힘, R19). 바뀐 적이 없으면 None.
  - badge: 단위 산출물 버전(run.json 기록의 model_version)의 evaluation.json e3가 measured면
    badge_text 뒤에 " · 근거 {start}~{end} · 신호 {n_episodes}회"(ADR-0039 E0.5, R51 — 사건이 없어 badge_text가
    "실시간 기록 없음"이면 그대로), unmeasured면 "누수 감사 전 — 미측정", 그 밖(E3 대상 아님·e3 null·평가 파일
    없음·버전이 다른 평가)은 no_record "실시간 기록 없음".
  - 관문의 표시(ADR-0039 E0.6 "계산·표시", R59): measured e3도 명세 (id, 버전)의 가장 최근 감사(받은 audits)가
    pass가 아니면 "누수 감사 전 — 미측정"이다 — 평가를 pass 때 계산했어도 그 뒤 fail 기록이 들어오면 다음 평가
    회차를 기다리지 않는다. 원장은 이 보드의 스냅샷이고, API는 보일 때 같은 관문을 다시 본다.
  - evidence: 출처 가운데 가장 강한 증거 태그(R15). score: 명세 decimals로 반올림한 값, 명세에 점수가 없으면 None.
- 요약(S1): 그 지역에 모델이 있는 질문마다, unit_status가 ok이고 행이 있는 단위만 센다. 나머지는 excluded에 사유와 함께
  둔다 — 사유는 단위 상태 코드이고, ok인데 실시간 행이 없으면 "no_decision", 마지막 상태가 명세에 없으면 "unknown_state"다.
  counts는 척도 값 → 개수(0인 값은 싣지 않는다), by_horizon은 명세 성격 넷 모두 {n, risk_off}다.

일간 상태(build_states_daily) — date·model_id·state·scale_value·score, 실시간 행(기본 변형)만:
- 판정의 상태는 판정일 다음 날부터 그 단위의 다음 판정일까지(그날 포함) 이어진다 — 날짜 d의 상태 = d 0시에 알던 판정.
  앞으로만 채우고 판정 전 날짜에는 행이 없다. as_of(회차 시각)의 날짜까지 채운다.
- 갱신이 멈춘 단위(run.json 단위 상태가 ok가 아닌 단위 — 실패·입력 없음·예산 소진·재계산 대기·기록 없음)의 마지막
  행은 그 단위 산출물을 쓴 날(built_at의 KST 날짜 — API 마지막 레인과 같은 상한)까지만 잇는다. 마지막 상태를 회차
  날짜까지 새 값처럼 칠하지 않는다(설계 §8.3). 기록이나 built_at이 없으면 마지막 판정일에서 멈춘다. ok 단위는 회차
  날짜까지다 — 토요일 재구축은 대기 단위만 계산하고 ok 단위를 직전 증분의 built_at째 옮기는데, 그 산출물이 최신이다.
- 월간 모델의 상태는 다음 달 판정이 나와야 하는 시각까지만 버틴다(R50) — 시장 종가 입력이 있으면 다음 달 마지막 세션
  종가의 공표 시각, 공표 시차 입력만 쓰면 다음 달 값의 공표 시각이다. 그래서 행이 없는 달은 상태가 없다. 일간과 그 밖의
  주기는 다음 행까지 채운다.
- 상태가 명세에 없는 행(버전을 올리고 재구축하기 전의 timeline 등)은 날짜를 만들지 않는다.

국면 지도(build_map) — 질문 → RegimeMap:
- 칸 = 그 달의 월말 상태 = 지역 거래소의 그 달 마지막 세션 종가가 공표된 날 다음 날의 일간 상태(척도 값). KRX는 마지막
  세션 다음 날, 미국은 공표가 다음 날 07:00이라 이틀 뒤다. 그래서 월말 종가로 판정하는 월간 모델의 칸은 그 달(참조월)
  판정이고, 일간 모델의 칸은 그 달 마지막 세션의 판정이다. 월말 종가가 as_of까지 공표되지 않은 달(진행 중인 달)은 없다.
- months는 질문의 모델 가운데 첫 상태가 있는 달부터 마지막 완결 달까지다. models는 그 지역·질문의 등록 모델 전부(id 순)이고
  이력이 없으면 값이 모두 None이다. shading은 받은 official(사후 침체·약세장 Span과 bear_markets_available) 그대로다.
  bear_markets_available은 그 회차가 지역 지수로 약세장 연표를 정했을 때만 True다(R57) — 지수를 읽지 못한 회차의
  약세장 []는 "약세장 없음"이 아니라 "판정 못함"이고, 지수 종가 파일은 이전 회차의 것이 남을 수 있어 이 값이 근거다.
"""

from __future__ import annotations

from datetime import date
from typing import Iterable, Mapping, Optional, Sequence

import numpy as np
import pandas as pd

from module.regimes.engine import ENGINE_VERSION
from module.regimes.evaluate.gate import AuditRecord, is_measured
from module.regimes.evaluate.signals import NO_RECORD, badge_text
from module.regimes.pit.calendar import (
    MonthlyLag,
    kr_close_available,
    month_last_sessions,
    us_close_available,
)
from module.regimes.pit.loaders import input_cap
from module.regimes.pit.series import PitSeries
from module.regimes.spec import (
    QUESTION_SCALES,
    Cadence,
    Evidence,
    Horizon,
    ModelSpec,
    Question,
    scale_json,
)
from module.regimes.store import LEDGER_SCHEMA, TIMELINE_COLUMNS

KST = "Asia/Seoul"
STATES_DAILY_COLUMNS = ["date", "model_id", "state", "scale_value", "score"]
UNMEASURED_TEXT = "누수 감사 전 — 미측정"
# 집계 제외 사유 가운데 단위 상태 코드가 아닌 것
NO_DECISION = "no_decision"  # ok인데 실시간 행이 없다
UNKNOWN_STATE = "unknown_state"  # 마지막 실시간 행의 상태가 지금 명세에 없다
# run.json에 기록이 없는 단위의 상태 — 엔진이 "기록 없음 — 재구축 대기"로 두는 것과 같다
UNRECORDED_STATUS = "rebuild_pending"
_DECISION_FORMAT = "%Y-%m-%dT%H:%M"
_QUESTIONS = tuple(Question)
_HORIZONS = tuple(horizon.value for horizon in Horizon)
_EVIDENCE_STRENGTH = tuple(Evidence)  # 원문 > 원문(사본) > 2차 > 미확인
_CLOSE_AVAILABLE = {"KR": kr_close_available, "US": us_close_available}
_CLOSE_INPUTS = frozenset({"kr_close", "us_close"})
_LAG_INPUTS = ("monthly_lag:", "monthly_lag_market:")
_DAY = np.timedelta64(1, "D")  # pd.Timedelta는 이 numpy에서 생성 때 DeprecationWarning을 낸다


# ---- 보드(S1·S2) ---------------------------------------------------------------------------------


def build_board(
    region: str,
    specs: Sequence[ModelSpec],
    run: Optional[dict],
    timelines: Mapping[str, pd.DataFrame],
    evaluations: Mapping[str, dict],
    *,
    built_at: Optional[str] = None,
    audits: Iterable[AuditRecord] = (),
) -> dict:
    """RegimeBoard. timelines·evaluations는 이 지역의 모델 id → 저장된 timeline·evaluation.json(없으면 키 없음).
    built_at은 회차 시각(KST ISO), None이면 지금이다. audits는 누수 감사 기록(gate.load_audits)이다 — 측정 배지는
    명세 (id, 버전)의 가장 최근 감사가 pass일 때만 낸다(비우면 측정 배지가 없다)."""
    audits = tuple(audits)  # 모델마다 다시 본다 — 한 번만 도는 반복자도 받게
    units = (run or {}).get("units") or {}
    rows: list[dict] = []
    summaries: dict[str, dict] = {}
    for question, members in _by_question(specs, region):
        summary = _empty_summary()
        for spec in members:
            record = units.get(f"{spec.id}/{region}") or {}
            status = record.get("status") or UNRECORDED_STATUS
            realtime = _realtime(timelines.get(spec.id))
            row = None
            if len(realtime):
                version = record.get("model_version", spec.version)
                measured = is_measured(spec.id, spec.version, audits)
                row = _board_row(
                    spec, realtime, status, evaluations.get(spec.id), version, measured
                )
            if row is not None:
                rows.append(row)
            if row is not None and status == "ok":
                _count(summary, spec, row)
            else:
                reason = _exclusion(status, has_rows=bool(len(realtime)))
                summary["excluded"].append({"model_id": spec.id, "reason": reason})
        scale = QUESTION_SCALES[question]
        summary["counts"] = {
            level.code: summary["counts"][level.code]
            for level in scale.levels
            if level.code in summary["counts"]
        }
        summaries[question.value] = summary
    return {
        "available": True,
        "region": region,
        "built_at": built_at or pd.Timestamp.now(tz=KST).isoformat(),
        "engine_version": (run or {}).get("engine_version") or ENGINE_VERSION,
        "summaries": summaries,
        "scales": {question: scale_json(Question(question)) for question in summaries},
        "rows": rows,
    }


def _by_question(specs: Sequence[ModelSpec], region: str) -> list[tuple[Question, list[ModelSpec]]]:
    """그 지역 모델을 질문(Q1~Q6) 순으로 묶는다. 묶음 안은 모델 id 순. 모델이 없는 질문은 빠진다."""
    members = sorted((spec for spec in specs if region in spec.regions), key=lambda s: s.id)
    grouped = [
        (question, [s for s in members if s.question == question]) for question in _QUESTIONS
    ]
    return [(question, group) for question, group in grouped if group]


def _empty_summary() -> dict:
    return {
        "n_models": 0,
        "counts": {},
        "by_horizon": {horizon: {"n": 0, "risk_off": 0} for horizon in _HORIZONS},
        "latest_decision": None,
        "excluded": [],
    }


def _count(summary: dict, spec: ModelSpec, row: dict) -> None:
    scale_value = row["state"]["scale_value"]
    summary["n_models"] += 1
    summary["counts"][scale_value] = summary["counts"].get(scale_value, 0) + 1
    bucket = summary["by_horizon"][spec.horizon.value]
    bucket["n"] += 1
    bucket["risk_off"] += int(scale_value == QUESTION_SCALES[spec.question].risk_off)
    # 판정일은 모두 같은 형식이라 글자 순이 시각 순이다
    summary["latest_decision"] = max(summary["latest_decision"] or "", row["decision_date"])


def _exclusion(status: str, has_rows: bool) -> str:
    """S1 집계에서 뺀 사유 — ok가 아니면 단위 상태 코드, ok면 실시간 행이 없거나(no_decision) 마지막 상태가 명세에
    없는 것(unknown_state)이다."""
    if status != "ok":
        return status
    return UNKNOWN_STATE if has_rows else NO_DECISION


def _board_row(
    spec: ModelSpec,
    realtime: pd.DataFrame,
    status: str,
    evaluation: Optional[dict],
    version: str,
    measured: bool,
) -> dict | None:
    """마지막 실시간 행의 보드 행. 그 상태가 명세에 없으면 None. measured는 감사 관문을 지금 지나는지다(배지)."""
    last = realtime.iloc[-1]
    state = next((s for s in spec.states if s.code == str(last["state"])), None)
    if state is None:
        return None
    symbol = {level.code: level.symbol for level in QUESTION_SCALES[spec.question].levels}
    return {
        "model_id": spec.id,
        "name_ko": spec.name_ko,
        "question": spec.question.value,
        "horizon": spec.horizon.value,
        "cadence": spec.cadence.value,
        "state": {
            "code": state.code,
            "label_ko": state.label_ko,
            "scale_value": state.scale_value,
            "symbol": symbol[state.scale_value],
        },
        "score": _score(spec, last["score"]),
        "decision_date": _decision(last["decision_date"]),
        "ref_period": str(last["ref_period"]),
        "vintage_quality": str(last["vintage_quality"]),
        "last_change": _last_change(realtime),
        "badge": _badge(evaluation, version, measured),
        "fidelity": spec.fidelity.value,
        "evidence": _evidence(spec),
        "unit_status": status,
    }


def _score(spec: ModelSpec, value) -> dict | None:
    if spec.score is None:
        return None
    shown = None if value is None or pd.isna(value) else round(float(value), spec.score.decimals)
    return {
        "value": shown,
        "unit": spec.score.unit,
        "decimals": spec.score.decimals,
        "label_ko": spec.score.name_ko,
    }


def _last_change(realtime: pd.DataFrame) -> dict | None:
    """마지막 상태가 시작된 행의 판정일과 그 앞 행의 상태 — 실제 행만 본다(R19)."""
    states = realtime["state"].astype(str).to_numpy()
    other = np.flatnonzero(states != states[-1])
    if not len(other):
        return None
    before = int(other[-1])
    return {
        "decision_date": _decision(realtime["decision_date"].iloc[before + 1]),
        "from_state": str(states[before]),
    }


def _badge(evaluation: Optional[dict], version: str, measured: bool) -> dict:
    """E3 요약 배지. 단위 산출물과 버전이 다른 평가는 근거가 아니다(평가 파일은 timeline보다 늦을 수 있다). 측정값도
    감사 관문을 지금 지나지 못하면(measured가 아니면 — 계산 뒤에 fail 기록이 들어온 경우 등) 미측정이다(E0.6, R59)."""
    current = isinstance(evaluation, dict) and evaluation.get("model_version") == version
    e3 = evaluation.get("e3") if current else None
    status = e3.get("status") if isinstance(e3, dict) else None
    if status == "measured" and not measured:
        status = "unmeasured"
    if status == "measured":
        text = badge_text(e3)
        if text != NO_RECORD:  # 사건이 없으면 "실시간 기록 없음" 그대로 — 근거를 붙이지 않는다
            # 근거 구간의 기간과 신호 에피소드 수(ADR-0039 E0.5, R51)
            text += f" · 근거 {e3['start']}~{e3['end']} · 신호 {e3['n_episodes']}회"
        return {"kind": "measured", "text_ko": text}
    if status == "unmeasured":
        return {"kind": "unmeasured", "text_ko": UNMEASURED_TEXT}
    return {"kind": "no_record", "text_ko": NO_RECORD}


def _evidence(spec: ModelSpec) -> str:
    tags = {source.evidence for source in spec.sources}
    return next((tag.value for tag in _EVIDENCE_STRENGTH if tag in tags), Evidence.UNVERIFIED.value)


def _decision(value) -> str:
    return pd.Timestamp(value).strftime(_DECISION_FORMAT)


def _realtime(timeline: Optional[pd.DataFrame]) -> pd.DataFrame:
    """실시간 행만, 판정 순."""
    if timeline is None or timeline.empty:
        return pd.DataFrame({column: [] for column in TIMELINE_COLUMNS})
    rows = timeline[timeline["mode"] == "realtime"]
    rows = rows.assign(decision_date=pd.to_datetime(rows["decision_date"]))
    return rows.sort_values("decision_date", kind="mergesort").reset_index(drop=True)


# ---- 일간 상태 -----------------------------------------------------------------------------------


def build_states_daily(
    region: str,
    specs: Sequence[ModelSpec],
    timelines: Mapping[str, pd.DataFrame],
    *,
    as_of: Optional[pd.Timestamp] = None,
    run: Optional[dict] = None,
) -> pd.DataFrame:
    """그 지역 모델의 날짜별 상태(model_id → date 순). as_of(회차 시각, naive면 KST)의 날짜까지 채운다 — None이면
    가장 늦은 판정의 다음 날까지다.

    run(run.json)을 주면 단위 상태가 ok가 아닌 단위의 마지막 행은 그 단위 산출물을 쓴 날(built_day)까지만 잇고,
    기록이나 built_at이 없으면 마지막 판정일에서 멈춘다(_tail_end). run이 None이면 이 상한을 두지 않는다 — 빌더는 늘
    run.json을 넘긴다."""
    units = []
    for spec in sorted((s for s in specs if region in s.regions), key=lambda s: s.id):
        realtime = _realtime(timelines.get(spec.id))
        if len(realtime):
            units.append((spec, realtime))
    if not units:
        return _empty_states()
    if as_of is None:
        end = max(realtime["decision_date"].max() for _, realtime in units).normalize() + _DAY
    else:
        end = input_cap(as_of).normalize()
    records = None if run is None else (run.get("units") or {})
    frames = [
        _unit_days(spec, region, realtime, end, _tail_end(records, spec, region, realtime))
        for spec, realtime in units
    ]
    frames = [frame for frame in frames if len(frame)]  # 날짜가 하나도 없는 단위(명세 밖 상태 등)
    if not frames:
        return _empty_states()
    out = pd.concat(frames, ignore_index=True)
    return out.sort_values(["model_id", "date"], kind="mergesort").reset_index(drop=True)


def _empty_states() -> pd.DataFrame:
    dtypes = ("datetime64[ns]", object, object, object, "float64")
    return pd.DataFrame(
        {column: pd.Series([], dtype=dtype) for column, dtype in zip(STATES_DAILY_COLUMNS, dtypes)}
    )


def built_day(record: Optional[Mapping]) -> Optional[pd.Timestamp]:
    """run.json 단위 기록의 built_at(그 단위 산출물을 쓴 시각)의 KST 날짜(자정). naive면 KST로 본다. 기록이 없거나
    비었거나 읽을 수 없으면 None. 일간 상태와 API 마지막 레인(api_view)이 같은 상한으로 쓴다."""
    value = (record or {}).get("built_at")
    if not value:
        return None
    try:
        stamp = pd.Timestamp(value)
    except (TypeError, ValueError):
        return None
    if stamp.tzinfo is not None:
        stamp = stamp.tz_convert(KST).tz_localize(None)
    return stamp.normalize()


def _tail_end(
    records: Optional[Mapping], spec: ModelSpec, region: str, realtime: pd.DataFrame
) -> Optional[pd.Timestamp]:
    """마지막 행 상태의 끝 상한. records(run.json 단위 기록들)가 None이거나 단위 상태가 ok면 None(상한 없음) — ok는
    마지막 시도가 산출물을 새로 쓴 단위다(토요일 재구축이 손대지 않고 옮긴 ok 단위도 직전 증분 산출물이 최신이다).
    ok가 아니면(실패·입력 없음·예산 소진·재계산 대기·기록 없음) 그 단위 산출물을 쓴 날(built_day), built_at이 없으면
    마지막 판정일이다(그 행은 날짜를 만들지 않는다)."""
    if records is None:
        return None
    record = records.get(f"{spec.id}/{region}")
    if (record or {}).get("status") == "ok":
        return None
    day = built_day(record)
    return day if day is not None else pd.Timestamp(realtime["decision_date"].iloc[-1]).normalize()


def _unit_days(
    spec: ModelSpec,
    region: str,
    realtime: pd.DataFrame,
    end: pd.Timestamp,
    tail_end: Optional[pd.Timestamp] = None,
):
    """한 단위의 날짜별 상태. 행 i는 [판정일 + 1일, min(다음 판정일, 월간이면 다음 달 판정 기한, end)]를 덮고, 마지막
    행의 끝은 tail_end(단위 산출물을 쓴 날 등, None이면 상한 없음)도 넘지 않는다."""
    decided = pd.DatetimeIndex(realtime["decision_date"]).normalize()
    starts = (decided + _DAY).to_numpy()
    tail = end if tail_end is None else min(end, tail_end)
    ends = np.append(decided[1:].to_numpy(), tail.to_datetime64())
    ends = np.minimum(ends, end.to_datetime64())
    if spec.cadence == Cadence.MONTHLY:
        due = next_month_due(spec, region, realtime["ref_period"]).normalize().to_numpy()
        ends = np.minimum(
            ends, np.where(np.isnat(due), ends, due)
        )  # 기한을 모르면(NaT) 자르지 않는다
    scale = {state.code: state.scale_value for state in spec.states}
    states = realtime["state"].astype(str).to_numpy()
    in_spec = np.array([state in scale for state in states], dtype=bool)
    lengths = (ends - starts) // _DAY + 1
    lengths = np.where(in_spec, np.maximum(lengths, 0), 0).astype(np.int64)
    rows = np.repeat(np.arange(len(realtime)), lengths)
    offsets = np.arange(int(lengths.sum())) - np.repeat(np.cumsum(lengths) - lengths, lengths)
    scores = pd.to_numeric(realtime["score"], errors="coerce").to_numpy(dtype="float64")
    return pd.DataFrame(
        {
            "date": starts[rows] + offsets * _DAY,
            "model_id": spec.id,
            "state": states[rows],
            "scale_value": pd.Series(states[rows], dtype=object).map(scale).to_numpy(),
            "score": scores[rows],
        }
    )


def next_month_due(spec: ModelSpec, region: str, refs: pd.Series) -> pd.DatetimeIndex:
    """월간 행(참조월 m)마다 m+1월 판정이 나와야 하는 시각(R50). 정할 수 없는 입력만 쓰면 NaT(다음 행까지 채운다).
    일간 상태와 API 레인(api_view)이 같은 기한을 쓴다.

    - 시장 종가 입력이 있는 모델(월말 종가로 판정): m+1월 마지막 세션 종가의 공표 시각(지역 거래소).
    - 공표 시차 입력만 쓰는 모델(insight_phase 등): m+1월 값의 공표 시각(MonthlyLag, 입력 가운데 가장 늦은 날).
    """
    following = pd.PeriodIndex([str(ref)[:7] for ref in refs], freq="M") + 1
    kinds = {inp.availability for inp in spec.inputs}
    if kinds & _CLOSE_INPUTS:
        return _CLOSE_AVAILABLE[region](_month_end_sessions(region, following))
    days = [int(kind.split(":", 1)[1]) for kind in kinds if kind.startswith(_LAG_INPUTS)]
    if days:
        return MonthlyLag(max(days)).available(following.to_timestamp())
    return pd.DatetimeIndex([pd.NaT] * len(following))


def _month_end_sessions(region: str, months: pd.PeriodIndex) -> pd.DatetimeIndex:
    """달마다 지역 거래소의 마지막 세션(자정). 달력이 지원하지 않는 해는 그 달 마지막 평일로 갈음한다."""
    if not len(months):
        return pd.DatetimeIndex([])
    try:
        table = month_last_sessions(region, int(months.year.min()), int(months.year.max()))
    except ValueError:
        table = {}
    last_weekday = pd.offsets.BDay()
    return pd.DatetimeIndex(
        [
            table.get(month) or last_weekday.rollback(month.to_timestamp(how="end").normalize())
            for month in months
        ]
    )


# ---- 국면 지도(S3) ---------------------------------------------------------------------------------


def build_map(
    region: str,
    states_daily: pd.DataFrame,
    specs: Sequence[ModelSpec],
    official: Optional[Mapping],
    *,
    as_of: Optional[pd.Timestamp] = None,
) -> dict[str, dict]:
    """질문 값 → RegimeMap. as_of(회차 시각)까지 월말 종가가 공표된 달만 싣는다 — None이면 states_daily의 마지막 날까지.
    official은 official_spans의 {"recessions", "bear_markets", "bear_markets_available"}다.
    bear_markets_available이 없으면 False(판정 못함)로 둔다."""
    if as_of is not None:
        end = input_cap(as_of).normalize()
    elif len(states_daily):
        end = pd.Timestamp(states_daily["date"].max())
    else:
        end = None
    months, samples = _month_samples(region, states_daily, end)
    values: dict[str, list] = {}
    for model_id, group in states_daily.groupby("model_id", sort=False):
        series = pd.Series(group["scale_value"].to_numpy(), index=pd.DatetimeIndex(group["date"]))
        values[model_id] = [_cell(value) for value in series.reindex(samples)]
    recessions = list((official or {}).get("recessions", []))
    bear_markets = list((official or {}).get("bear_markets", []))
    bear_markets_available = bool((official or {}).get("bear_markets_available", False))
    maps: dict[str, dict] = {}
    for question, members in _by_question(specs, region):
        lanes = [(spec, values.get(spec.id, [None] * len(months))) for spec in members]
        filled = [i for i in range(len(months)) if any(lane[i] is not None for _, lane in lanes)]
        first = filled[0] if filled else len(months)
        maps[question.value] = {
            "available": True,
            "region": region,
            "question": question.value,
            "scale": scale_json(question),
            "months": months[first:],
            "models": [
                {"model_id": spec.id, "name_ko": spec.name_ko, "values": lane[first:]}
                for spec, lane in lanes
            ],
            "shading": {
                "recessions": list(recessions),
                "bear_markets": list(bear_markets),
                "bear_markets_available": bear_markets_available,
            },
        }
    return maps


def _month_samples(
    region: str, states_daily: pd.DataFrame, end: Optional[pd.Timestamp]
) -> tuple[list[str], pd.DatetimeIndex]:
    """월말 종가가 end(날짜)까지 공표된 달("YYYY-MM")과 그 달의 월말 상태를 읽을 날짜(공표 다음 날)."""
    if end is None or states_daily.empty:
        return [], pd.DatetimeIndex([])
    first = pd.Timestamp(states_daily["date"].min()).to_period("M") - 1
    months = pd.period_range(first, end.to_period("M"), freq="M")
    samples = _CLOSE_AVAILABLE[region](_month_end_sessions(region, months)).normalize() + _DAY
    complete = np.asarray(samples <= end)
    return [str(month) for month in months[complete]], samples[complete]


def _cell(value) -> str | None:
    return None if value is None or (isinstance(value, float) and np.isnan(value)) else str(value)


def official_spans(
    recessions: Sequence[tuple],
    cycles: pd.DataFrame,
    bear_markets: Optional[Sequence[tuple]],
) -> dict:
    """사후 연표를 Span(start·end "YYYY-MM", 발표일 "YYYY-MM-DD" | None)으로 바꾼다.

    recessions는 reference.recession_spans(region), cycles는 reference.load_cycles(region)(발표일을
    찾는다), bear_markets는 signals.q4_events의 (정점월, 저점월 | None)이다. 약세장은 사후 판정이라
    발표일이 없다. 열린 구간의 end는 None이다.

    bear_markets가 None이면 그 회차가 지역 지수를 읽지 못해 약세장 연표를 정하지 못한 것이다 — bear_markets는 []이고
    bear_markets_available은 False다. 목록이면(빈 목록 포함) 정한 것이라 True다(R57).
    """
    announced = {
        (str(event), str(month)): None if pd.isna(when) else pd.Timestamp(when).date().isoformat()
        for event, month, when in zip(cycles["event"], cycles["month"], cycles["announced"])
    }

    def span(start, end, announced_start, announced_end) -> dict:
        return {
            "start": str(start),
            "end": None if end is None else str(end),
            "announced_start": announced_start,
            "announced_end": announced_end,
        }

    return {
        "recessions": [
            span(
                peak,
                trough,
                announced.get(("peak", str(peak))),
                None if trough is None else announced.get(("trough", str(trough))),
            )
            for peak, trough in recessions
        ],
        "bear_markets": [span(peak, trough, None, None) for peak, trough in bear_markets or ()],
        "bear_markets_available": bear_markets is not None,
    }


# ---- 지수 종가(R8)·원장 ----------------------------------------------------------------------------


def build_prices(series: PitSeries) -> pd.DataFrame:
    """지역 평가 지수의 일간 종가 date·close — 받은(회차 시각으로 자른) 시계열의 ref_period마다 마지막 값."""
    closes = series.latest()
    return pd.DataFrame(
        {
            "date": pd.DatetimeIndex(closes.index).to_numpy(),
            "close": closes.to_numpy(dtype="float64"),
        }
    )


def ledger_snapshot(
    boards: Mapping[str, dict],
    *,
    day: date,
    recorded_at: str,
    host: Optional[str],
    commit: Optional[str],
) -> dict:
    """그날 원장 = 그날 보드 스냅샷(schema board-v1, R9). boards는 지역 → RegimeBoard."""
    return {
        "schema": LEDGER_SCHEMA,
        "date": day.isoformat(),
        "recorded_at": recorded_at,
        "engine_version": ENGINE_VERSION,
        "host": host,
        "commit": commit,
        "boards": {region: boards[region] for region in sorted(boards)},
    }
