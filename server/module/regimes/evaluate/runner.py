"""평가 실행기 — 단위(모델 × 지역)마다 ADR-0039 E1·E2·E3·E6을 계산해 evaluation.json(EvaluationJson)으로 쓴다.

토요일 재구축 회차에서 엔진 뒤·종합 앞에 돈다(Task 15). run.json에서 상태가 ok인 단위만, 그 기본 변형(timeline)만
평가한다(R48 — 변형별 평가는 P2). 입력은 받은 로더가 주는 그대로 쓰고 자르지 않는다(시점 상한은 로더 몫, R36).

EvaluationJson(키 순서 그대로):
- protocol "ADR-0039", protocol_version 1, model_id, region, model_version(명세 버전 = run.json 산출물 버전),
  variant(평가한 기본 변형, 명세에 변형이 없으면 None), computed_at(KST ISO 시각).
- guard: {"status": "measured" | "unmeasured", "reason": None | "leak_audit_pending"} — (id, 버전)의 가장 최근 감사가
  pass일 때만 measured다(E0.6, gate.is_measured).
- sample: 실시간 행 전체의 start·end(ref_period)·n_decisions와 quality_segments — 판정 순으로 같은 시점 품질이 이어진
  최대 구간마다 {quality, start, end(ref_period), n_decisions}. 달력 빈틈은 구간을 끊지 않는다.
- counts: 이번 회차 평가 대상(run.json ok 단위) 전체의 모델 수·지역 수·변형 레인 수(기본 + 비기본, 명세에 변형이
  없으면 단위당 1) — E0.4, R48. 모든 단위 파일에 같은 값이다.
- e1·e2·e3: 배지 근거인 vintage·market 실시간 행으로 계산한다(E0.5, R47).
- lag_rule: lag_rule 실시간 행이 있으면 그 행으로 따로 계산한 {"e1", "e2", "e3"}("사후값 기반" 표), 없으면 None.
- e6: reproduce_targets 결과 목록(목표가 없으면 no_target 하나). 수익형 목표는 재현 함수가 관문을 적용한다.

e1은 수익형이 아니라 관문 밖이다 — 늘 state_stats 결과다(행이 없으면 n = 0, 값은 None). e2·e3 값은 다음 중 하나다.
- {"status": "not_applicable"} — e3만. 사건 정의가 있는 Q4(시장)만 계산한다(Q1은 P1b, Q2는 ADR 개정 뒤). 감사와 무관한
  성질이라 관문보다 먼저 본다.
- {"status": "unmeasured", "reason": "leak_audit_pending"} — 관문.
- None — 그 품질의 실시간 행이 없다.
- {"status": "measured", ...} — 계산 결과.
  - e2 = forward_returns 결과 + status·asset(평가 자산 = 같은 지역 지수, E0.2). 기간 키는 문자열("21"·"63"·"126"·
    "252")이라 JSON 왕복 전후 모양이 같다. 명세 상태를 명세 순서로 모두 싣고, 행이 없는 상태는 진입 0개 칸이다(E1
    R40처럼 모양을 고정한다). 가격은 지역 지수 전체를 넘긴다 — 품질 구간으로 자르면 구간 첫 판정의 진입과 마지막
    h세션의 청산이 빠진다.
  - e3 = score_signals 결과 + start·end(평가한 행의 첫·마지막 판정 달), pre_months, risk_off, n_episodes(신호 에피소드
    수), events_outside_sample(평가 표본과 겹치지 않아 뺀 사건 수).

E3 사건은 포착 창 [정점 − pre_months, 저점(열린 사건은 마지막 판정 달)]이 평가한 행의 [첫 달, 마지막 달]과 겹치는
것만 센다(설계 판단 — E0.3 "평가 시작일은 입력과 자산이 모두 있는 첫날"을 사건에 적용한다). 모델이 판정을 시작하기
전에 끝난 약세장을 놓침으로 세지 않고, 판정이 끝난 뒤의 약세장도 세지 않는다. 표본 첫 달 전에 열린 창은 표본 안의
달만으로 판단한다.

예산·실패: 단위를 시작하기 전에 clock() ≥ deadline이면 시작하지 않는다(skipped_budget). 단위 평가가 예외를 내면 추적을
로그에 남기고 failed로 돌려준 뒤 다음 단위로 간다. 결과를 모두 계산한 뒤에만 쓰므로 두 경우 모두 이전
evaluation.json이 그대로 남는다.
"""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING, Callable, Optional, Sequence

import pandas as pd

from module.regimes.evaluate.forward import forward_returns
from module.regimes.evaluate.gate import AuditRecord, is_measured
from module.regimes.evaluate.reproduce import GATE_NOTE, ReproContext, reproduce_targets
from module.regimes.evaluate.signals import q4_events, score_signals, signal_episodes
from module.regimes.evaluate.stats import state_stats
from module.regimes.pit.loaders import InputLoader
from module.regimes.pit.series import PitSeries
from module.regimes.reference import load_cycles
from module.regimes.spec import QUESTION_SCALES, ModelSpec, Question, VintageQuality
from module.regimes.store import RegimeStore

if TYPE_CHECKING:
    from module.regimes.engine import RegimeModel

logger = logging.getLogger(__name__)

PROTOCOL = "ADR-0039"
PROTOCOL_VERSION = 1
KST = "Asia/Seoul"
# E2·E3 평가 자산 — 같은 지역 지수(가격지수, E0.2)
ASSETS = {"KR": "kospi_daily", "US": "spx_daily"}
# 배지 근거 시점 품질(E0.5). lag_rule 행은 "사후값 기반"으로 따로 센다
BADGE_QUALITIES = (VintageQuality.VINTAGE.value, VintageQuality.MARKET.value)
LAG_RULE = VintageQuality.LAG_RULE.value
# E1 RCM을 내는 2상태 확률 모형 — 실시간 score가 filtered 확률이다(E1)
RCM_MODELS = frozenset({"jpm_hmm"})
# Q4 포착 창 = [정점 − 3개월, 저점](E3)
Q4_PRE_MONTHS = 3
UNMEASURED = {"status": "unmeasured", "reason": GATE_NOTE}
NOT_APPLICABLE = {"status": "not_applicable"}
_QUALITIES = frozenset(quality.value for quality in VintageQuality)
_BUDGET_NOTE = "시간 예산 소진 — 시작하지 않음(이전 evaluation.json 유지)"
# forward_returns 결과에서 상태 코드가 아닌 키와 실행기가 e2에 더하는 키
_E2_META = ("all", "entry_rule", "price_kind", "note")
_E2_ADDED = ("status", "asset")
# 진입이 없는 상태의 칸 — forward_returns가 진입 0개 칸에 내는 값과 같다
_EMPTY_CELL = {
    "mean": None,
    "median": None,
    "hit_rate": None,
    "std": None,
    "diff_vs_all": None,
    "ci90": None,
    "n_obs": 0,
    "n_episodes": 0,
    "insufficient": True,
}

Target = tuple["RegimeModel", str, dict]


def evaluate_all(
    models: Sequence[RegimeModel],
    loader: InputLoader,
    store: RegimeStore,
    audits: Sequence[AuditRecord],
    deadline: float,
    clock: Callable[[], float] = time.monotonic,
    *,
    now: Optional[pd.Timestamp] = None,
) -> list[dict]:
    """run.json의 ok 단위를 모델 id → 지역 순으로 평가해 evaluation.json을 쓰고 단위마다 결과 행을 돌려준다.

    결과 행 = {model_id, region, status, guard, message, elapsed_s}. status는 ok(파일을 썼다)·failed(예외, 이전 파일
    유지)·skipped_budget(시작 전에 deadline, 이전 파일 유지)이고, guard는 ok일 때 measured|unmeasured다. run.json이
    없거나 ok 단위가 없으면 []다. deadline은 clock() 기준 시각이다. now는 computed_at 시각(naive면 KST로 본다)이고
    None이면 단위마다 지금이다.
    """
    audits = tuple(audits)  # 단위마다 다시 읽는다 — 한 번만 도는 반복자도 받게
    targets = _targets(models, store.read_run())
    counts = _counts(targets)
    inputs = _Inputs(loader)
    results: list[dict] = []
    for model, region, record in targets:
        began = clock()
        if began >= deadline:
            results.append(_row(model, region, "skipped_budget", message=_BUDGET_NOTE))
            continue
        try:
            evaluation = _evaluate_unit(model, region, record, store, inputs, audits, counts, now)
            store.write_evaluation(model.spec.id, region, evaluation)
        except Exception as exc:
            logger.exception(
                "국면 평가 실패 %s/%s — 이전 evaluation.json 유지", model.spec.id, region
            )
            message = f"{type(exc).__name__}: {exc}"
            results.append(_row(model, region, "failed", None, message, clock() - began))
            continue
        guard = evaluation["guard"]["status"]
        results.append(_row(model, region, "ok", guard, None, clock() - began))
    skipped = sum(row["status"] == "skipped_budget" for row in results)
    if skipped:
        logger.warning("국면 평가 시간 예산 소진 — %d개 단위를 시작하지 않음", skipped)
    return results


def _row(model, region, status, guard=None, message=None, elapsed=None) -> dict:
    return {
        "model_id": model.spec.id,
        "region": region,
        "status": status,
        "guard": guard,
        "message": message,
        "elapsed_s": None if elapsed is None else round(elapsed, 3),
    }


def _targets(models: Sequence[RegimeModel], run: Optional[dict]) -> list[Target]:
    """run.json 단위 기록의 status가 ok인 (모델, 지역, 기록) — 모델 id → 지역 순."""
    ordered = sorted(models, key=lambda model: model.spec.id)
    ids = [model.spec.id for model in ordered]
    if len(set(ids)) != len(ids):
        raise ValueError(f"모델 id가 중복된다: {ids}")
    units = (run or {}).get("units") or {}
    targets: list[Target] = []
    for model in ordered:
        for region in sorted(set(model.spec.regions)):
            record = units.get(f"{model.spec.id}/{region}")
            if record is not None and record.get("status") == "ok":
                targets.append((model, region, record))
    return targets


def _counts(targets: list[Target]) -> dict:
    """E0.4·R48 — 평가 대상 전체의 모델·지역·변형 레인 수."""
    return {
        "models": len({model.spec.id for model, _, _ in targets}),
        "regions": len({region for _, region, _ in targets}),
        "variants": sum(max(len(model.spec.variants), 1) for model, _, _ in targets),
    }


def _evaluate_unit(model, region, record, store, inputs, audits, counts, now) -> dict:
    spec: ModelSpec = model.spec
    unit = f"{spec.id}/{region}"
    if record.get("model_version") != spec.version:
        raise ValueError(
            f"{unit}: run.json 산출물 버전 {record.get('model_version')!r}이 명세 버전 "
            f"{spec.version!r}과 다르다 — 엔진이 다시 계산한 뒤 평가한다"
        )
    timeline = store.read_timeline(spec.id, region)
    if timeline is None:
        raise ValueError(f"{unit}: run.json은 ok인데 timeline이 없다")
    realtime = _realtime(timeline, unit)
    basis = realtime[realtime["vintage_quality"].isin(BADGE_QUALITIES)].reset_index(drop=True)
    lagged = realtime[realtime["vintage_quality"] == LAG_RULE].reset_index(drop=True)
    measured = is_measured(spec.id, spec.version, audits)
    context = ReproContext(
        spec=spec,
        region=region,
        timeline=timeline,
        inputs={key: inputs.get(key) for key in model.inputs(region)},
        indicators=store.read_indicators(spec.id, region),
        variants=_variants(store, spec, region),
        chronology=load_cycles(region),
        audits=audits,
    )
    return {
        "protocol": PROTOCOL,
        "protocol_version": PROTOCOL_VERSION,
        "model_id": spec.id,
        "region": region,
        "model_version": spec.version,
        "variant": spec.variants[0] if spec.variants else None,
        "computed_at": _kst_iso(now),
        "guard": {"status": "measured", "reason": None} if measured else dict(UNMEASURED),
        "sample": _sample(realtime),
        "counts": dict(counts),
        **_lane(spec, region, basis, measured, inputs),
        "lag_rule": _lane(spec, region, lagged, measured, inputs) if len(lagged) else None,
        "e6": reproduce_targets(context),
    }


def _realtime(timeline: pd.DataFrame, unit: str) -> pd.DataFrame:
    """실시간 행만, 판정 순. 시점 품질이 셋 밖이면 ValueError — 어느 묶음에도 들지 않아 조용히 빠지지 않게."""
    rows = timeline[timeline["mode"] == "realtime"]
    unknown = sorted(set(rows["vintage_quality"].astype(str)) - _QUALITIES)
    if unknown:
        raise ValueError(f"{unit}: 알 수 없는 vintage_quality {unknown}")
    return rows.sort_values("decision_date", kind="mergesort").reset_index(drop=True)


def _sample(realtime: pd.DataFrame) -> dict:
    refs = realtime["ref_period"].astype(str).tolist()
    segments: list[dict] = []
    for ref, quality in zip(refs, realtime["vintage_quality"].astype(str)):
        if segments and segments[-1]["quality"] == quality:
            segments[-1]["end"] = ref
            segments[-1]["n_decisions"] += 1
        else:
            segments.append({"quality": quality, "start": ref, "end": ref, "n_decisions": 1})
    return {
        "start": refs[0] if refs else None,
        "end": refs[-1] if refs else None,
        "n_decisions": len(refs),
        "quality_segments": segments,
    }


def _lane(spec: ModelSpec, region: str, rows: pd.DataFrame, measured: bool, inputs) -> dict:
    """한 품질 묶음(배지 근거 또는 lag_rule)의 실시간 행으로 낸 {"e1", "e2", "e3"}."""
    return {
        "e1": _e1(spec, rows),
        "e2": _e2(spec, region, rows, measured, inputs),
        "e3": _e3(spec, region, rows, measured, inputs),
    }


def _e1(spec: ModelSpec, rows: pd.DataFrame) -> dict:
    prob = rows["score"] if spec.id in RCM_MODELS else None
    states = [state.code for state in spec.states]
    return state_stats(rows, spec.cadence.value, prob=prob, states=states)


def _e2(spec: ModelSpec, region: str, rows: pd.DataFrame, measured: bool, inputs) -> dict | None:
    if not measured:
        return dict(UNMEASURED)
    if rows.empty:
        return None
    codes = [state.code for state in spec.states]
    clash = sorted(set(codes) & set(_E2_ADDED))
    if clash:
        raise ValueError(f"{spec.id}: 상태 코드 {clash}가 e2 키 {list(_E2_ADDED)}와 겹친다")
    asset = ASSETS[region]
    result = forward_returns(rows, inputs.get(asset), cadence=spec.cadence.value)
    horizons = list(result["all"])
    extra = [key for key in result if key not in codes and key not in _E2_META]
    body: dict = {"status": "measured", "asset": asset}
    for state in [*codes, *extra]:
        cells = result.get(state, {})
        body[state] = {str(h): cells.get(h, dict(_EMPTY_CELL)) for h in horizons}
    body["all"] = {str(h): cell for h, cell in result["all"].items()}
    body.update({key: result[key] for key in _E2_META[1:]})
    return body


def _e3(spec: ModelSpec, region: str, rows: pd.DataFrame, measured: bool, inputs) -> dict | None:
    if spec.question != Question.MARKET:
        return dict(NOT_APPLICABLE)
    if not measured:
        return dict(UNMEASURED)
    if rows.empty:
        return None
    months = pd.PeriodIndex([str(ref)[:7] for ref in rows["ref_period"]], freq="M")
    first, last = months.min(), months.max()
    events = q4_events(inputs.get(ASSETS[region]), region)
    inside = [event for event in events if _overlaps(event, first, last)]
    risk_off = QUESTION_SCALES[Question.MARKET].risk_off
    scale = {state.code: state.scale_value for state in spec.states}
    episodes = signal_episodes(rows, risk_off, scale.__getitem__)
    result = score_signals(episodes, inside, Q4_PRE_MONTHS, sample_end=last)
    return {
        "status": "measured",
        **result,
        "start": str(first),
        "end": str(last),
        "pre_months": Q4_PRE_MONTHS,
        "risk_off": risk_off,
        "n_episodes": len(episodes),
        "events_outside_sample": len(events) - len(inside),
    }


def _overlaps(event: tuple, first: pd.Period, last: pd.Period) -> bool:
    """포착 창 [정점 − Q4_PRE_MONTHS, 저점](열린 사건은 last까지)이 평가 표본 [first, last]와 겹치는가."""
    peak, trough = event
    return peak - Q4_PRE_MONTHS <= last and (last if trough is None else trough) >= first


def _variants(store: RegimeStore, spec: ModelSpec, region: str) -> dict[str, pd.DataFrame]:
    """비기본 변형 이름 → 저장된 실시간 행. 재현 목표가 읽는다(cgh2004_down_months의 "12") — 없는 변형은 넣지 않고,
    그 변형이 필요한 재현 함수가 ValueError를 낸다."""
    frames = {}
    for name in spec.variants[1:]:
        frame = store.read_variant(spec.id, region, name)
        if frame is not None:
            frames[name] = frame
    return frames


def _kst_iso(now: Optional[pd.Timestamp]) -> str:
    stamp = pd.Timestamp.now(tz=KST) if now is None else pd.Timestamp(now)
    stamp = stamp.tz_localize(KST) if stamp.tzinfo is None else stamp.tz_convert(KST)
    return stamp.isoformat()


class _Inputs:
    """한 회차에서 입력 키마다 로더를 한 번만 부른다(실패도 기억해 다시 낸다). 받은 시계열을 자르지 않는다."""

    def __init__(self, loader: InputLoader) -> None:
        self._loader = loader
        self._loaded: dict[str, PitSeries | Exception] = {}

    def get(self, key: str) -> PitSeries:
        if key not in self._loaded:
            try:
                self._loaded[key] = self._loader.load(key)
            except Exception as exc:
                self._loaded[key] = exc
        value = self._loaded[key]
        if isinstance(value, Exception):
            raise value
        return value
