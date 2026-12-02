"""국면 엔진 — 단위(모델·지역)별 증분·버전 기반 재구축·체크포인트·시간 예산·실패 격리.

run.json 단위 기록의 규약:
- `model_version`·`engine_version`은 그 단위가 디스크에 가진 완결 산출물(timeline·indicators)의
  버전이다. 계산하지 못한 단위는 이전 값을 그대로 둔다. 그래서 화면이 보이는 산출물과 기록이
  어긋나지 않고, 버전을 올린 재구축이 실패·체크포인트로 끝나도 다음 증분이 다시 대기로 둔다.
- 완결 산출물이 아직 없는 단위는 `engine_version`이 None이다.
- `last_decision_date`·`last_ref_period`·`inputs_as_of`·`built_at`·`built_host`·`built_commit`도
  같은 산출물과 그것을 만든 회차를 설명한다.
- 대기 여부는 timeline 파일이 있는지만 보고 정한다. 이전 timeline은 계산하는 단위만 읽는다.
- 증분이 rebuild_pending으로 두는 단위는 직전 failed·input_missing 사유를 메시지에 남긴다(다음 재구축
  시도 전까지). checkpoint 기록은 재구축 대기열에 있으므로 증분이 진행 기록째 그대로 둔다.
- `elapsed_s`는 그 기록의 상태를 정한 회차가 그 단위에 쓴 시간(clock 기준 초)이다. 손대지 않고 옮긴
  기록은 이전 값을 그대로 둔다.

run.json 머리는 `started_at`·`finished_at`(계산한 회차), `skipped_at`(skip 회차 시각, 계산한 회차는 None),
`libraries`(결정성 기록용 라이브러리 버전, 설계 §8.3)를 가진다. skip은 마지막 계산 회차의 머리를 그대로 두고
mode·reason·skipped_at만 바꾼다.

params 파일은 `{"model_version", "engine_version", "params"}`로 감싸 쓰고, `prior.params`에는 현재
모델·엔진 버전이 쓴 것만 싣는다. 저장소는 옛 params 파일을 지우지 않으므로, 이 표시가 있어야
버전을 올린 재구축이 옛 모수를 이어받지 않고 체크포인트가 같은 버전에서만 이어진다.
prior.params에 이미 있는 재추정일은 다시 쓰지 않는다(새 재추정만 쓴다). 새 재추정을 쓸 때(완결·체크포인트
둘 다) params/_all.json 색인도 다시 쓴다 — 현재 버전 params 전체(이미 있던 것 + 새 것)를 봉투째 담아, 다음
회차가 재추정일 파일 수백 개 대신 색인 하나만 읽는다(야간 증분 4분 상한, 설계 §8.3).
"""

from __future__ import annotations

import dataclasses
import time
from dataclasses import dataclass
from datetime import date
from typing import Callable, Literal, Mapping, Protocol, Sequence

import pandas as pd

from module.regimes.output import ModelOutput
from module.regimes.pit.loaders import CappedLoader, InputLoader, InputMissing
from module.regimes.pit.series import PitSeries
from module.regimes.spec import Cadence, ModelSpec, VintageQuality
from module.regimes.store import INDICATOR_COLUMNS, TIMELINE_COLUMNS, RegimeStore

__all__ = [
    "ENGINE_VERSION",
    "BudgetExceeded",
    "ComputeContext",
    "ModelOutput",
    "RegimeModel",
    "RunOptions",
    "UnitResult",
    "run_engine",
    "validate_indicators",
    "validate_timeline",
    "validate_variants",
]

ENGINE_VERSION = "1"
KST = "Asia/Seoul"
SCORE_TOL = 1e-12
_MODES = ("incremental", "rebuild", "skip")
_PENDING = ("rebuild_pending", "checkpoint")
_TIMELINE_MODES = {"same": {"realtime"}, "separate": {"realtime", "revised"}}
_QUALITIES = {q.value for q in VintageQuality}
_CAUSE = " (직전: "  # rebuild_pending 메시지에 덧붙이는 직전 실패 사유의 머리
# cadence → (보일 형식, 정규식, strptime 형식). 주간·분기 ref_period는 아직 형식을 보지 않는다
_REF_PERIOD_FORMATS = {
    Cadence.DAILY: ("YYYY-MM-DD", r"\d{4}-\d{2}-\d{2}", "%Y-%m-%d"),
    Cadence.MONTHLY: ("YYYY-MM", r"\d{4}-\d{2}", "%Y-%m"),
}
# run.json `libraries`에 적는 배포판
_LIBRARIES = ("pandas", "numpy", "exchange_calendars", "qdata")


@dataclass(frozen=True)
class ComputeContext:
    """prior는 증분이면 직전 timeline과 현재 버전 params, 재구축이면 이어받을 현재 버전 params만 싣는다.
    재구축에서 이어받을 params가 없으면 None이다. prior의 indicators·variants는 비어 있다.
    deadline은 clock() 기준 시각이고 None이면 제한이 없다."""

    region: str
    prior: ModelOutput | None
    deadline: float | None
    clock: Callable[[], float]


class RegimeModel(Protocol):
    """국면 모델. compute는 언제나 완결된 전체 산출물을 돌려준다 — 저장소가 파일을 통째로 바꾼다.
    추정형 모델은 ctx.deadline에 닿으면 BudgetExceeded(partial)를 낸다. 엔진은 prior.params에 없는
    재추정일의 params만 쓴다 — 이미 있는 재추정일의 값은 바꾸지 않는다. 명세에 variants가 있으면 회차마다
    모든 비기본 변형을 variants에 담는다(행이 아직 없는 변형은 timeline 모양의 빈 표, validate_variants)."""

    spec: ModelSpec

    def inputs(self, region: str) -> tuple[str, ...]:
        """이 지역에서 로더로 읽을 입력 키."""
        ...

    def compute(self, data: Mapping[str, PitSeries], ctx: ComputeContext) -> ModelOutput: ...


class BudgetExceeded(Exception):
    """추정형 모델이 deadline에 닿으면 낸다. partial.params는 처리한 재추정일까지다(엔진은 params만 쓴다).
    message에는 모델이 아는 진행률(예: "37/660 재추정")을 적는다."""

    def __init__(self, partial: ModelOutput, message: str = "") -> None:
        super().__init__(message)
        self.partial = partial


def validate_timeline(df: pd.DataFrame, spec: ModelSpec) -> None:
    """timeline 계약을 검사한다. 어긋나면 ValueError."""
    if list(df.columns) != TIMELINE_COLUMNS:
        raise ValueError(f"{spec.id}: timeline 열 {list(df.columns)} ≠ {TIMELINE_COLUMNS}")
    unknown = set(df["state"]) - {s.code for s in spec.states}
    if unknown:
        raise ValueError(f"{spec.id}: 명세에 없는 state {sorted(map(str, unknown))}")
    _check_modes(df, spec, "timeline")
    if df["ref_period"].isna().any():
        raise ValueError(f"{spec.id}: ref_period에 빈 값이 있다")
    _check_ref_period(df["ref_period"], spec)
    quality = set(df["vintage_quality"]) - _QUALITIES
    if quality:
        raise ValueError(
            f"{spec.id}: vintage_quality는 {sorted(_QUALITIES)} 중 하나여야 한다: "
            f"{sorted(map(str, quality))}"
        )
    if df.empty:
        return
    decision = df["decision_date"]
    if not pd.api.types.is_datetime64_dtype(decision) or decision.isna().any():
        raise ValueError(f"{spec.id}: decision_date는 NaT 없는 KST naive 시각이어야 한다")
    mode = df["mode"].to_numpy(dtype=object)
    when = decision.to_numpy()
    ascending = (mode[:-1] < mode[1:]) | ((mode[:-1] == mode[1:]) & (when[:-1] < when[1:]))
    if not ascending.all():
        raise ValueError(f"{spec.id}: (mode, decision_date)가 오름차순이 아니거나 중복된다")


def _check_ref_period(refs: pd.Series, spec: ModelSpec) -> None:
    """ref_period 문자열 형식 — 일간 YYYY-MM-DD, 월간 YYYY-MM이고 실제로 있는 날·달이어야 한다.
    주간·분기는 아직 보지 않는다. 어긋나면 ValueError."""
    rule = _REF_PERIOD_FORMATS.get(spec.cadence)
    if rule is None or refs.empty:
        return
    shown, pattern, fmt = rule
    # 문자열이 아닌 값(Timestamp 등)은 빈 문자열로 바꿔 형식에서 떨어뜨린다
    text = refs.astype(object)
    text = text.where(text.map(lambda v: isinstance(v, str)), "")
    shaped = text.str.fullmatch(pattern)
    # 제자리 쓰기 없이 만든다 — copy-on-write(pandas 3 기본)에서는 to_numpy() 결과가 읽기 전용이다
    parsed = pd.to_datetime(text.where(shaped), format=fmt, errors="coerce")
    ok = (shaped & parsed.notna()).to_numpy(dtype=bool)
    if not ok.all():
        bad = refs[~ok]
        raise ValueError(
            f"{spec.id}: {spec.cadence.value} 모델의 ref_period는 {shown} 문자열이어야 한다 — "
            f"어긋난 행 {len(bad)}개(첫 {bad.iloc[0]!r})"
        )


def validate_indicators(df: pd.DataFrame, spec: ModelSpec) -> None:
    """indicators 계약을 검사한다(열·mode). 어긋나면 ValueError."""
    if list(df.columns) != INDICATOR_COLUMNS:
        raise ValueError(f"{spec.id}: indicators 열 {list(df.columns)} ≠ {INDICATOR_COLUMNS}")
    _check_modes(df, spec, "indicators")


def validate_variants(variants: Mapping[str, pd.DataFrame], spec: ModelSpec) -> None:
    """비기본 변형 표의 계약을 검사한다. 어긋나면 ValueError.

    - 이름 집합은 spec.variants[1:]과 같아야 한다. 첫 원소(기본 변형)는 timeline에 담으므로 넣지 않는다.
      행이 아직 없는 변형도 timeline 모양의 빈 표로 낸다 — 회차마다 이름이 같아야 누수 가드의 비교와
      저장소의 변형 파일이 어긋나지 않는다.
    - 표마다 timeline 계약(validate_timeline)을 따르고 realtime 행만 담는다.
    """
    expected = spec.variants[1:]
    missing = [name for name in expected if name not in variants]
    extra = sorted(set(variants) - set(expected))
    if missing or extra:
        raise ValueError(
            f"{spec.id}: variants 이름이 명세의 비기본 변형(명세 {list(expected)})과 다르다 — "
            f"빠진 변형 {missing} · 남는 변형 {extra}"
        )
    for name in expected:
        frame = variants[name]
        try:
            validate_timeline(frame, spec)
        except ValueError as exc:
            raise ValueError(
                f"{spec.id}: variants[{name!r}]도 timeline 계약을 따라야 한다 — {exc}"
            ) from exc
        modes = sorted(map(str, set(frame["mode"]) - {"realtime"}))
        if modes:
            raise ValueError(f"{spec.id}: variants[{name!r}]에는 realtime 행만 담는다: {modes}")


def _check_modes(df: pd.DataFrame, spec: ModelSpec, frame: str) -> None:
    if spec.revised_policy not in _TIMELINE_MODES:
        raise ValueError(f"{spec.id}: 알 수 없는 revised_policy {spec.revised_policy!r}")
    bad = set(df["mode"]) - _TIMELINE_MODES[spec.revised_policy]
    if bad:
        raise ValueError(
            f"{spec.id}: {frame}에 revised_policy={spec.revised_policy}에서 쓸 수 없는 mode "
            f"{sorted(map(str, bad))}"
        )


@dataclass(frozen=True)
class RunOptions:
    mode: Literal["incremental", "rebuild", "skip"]
    budget_s: float = 240.0
    reason: str | None = None
    # 회차 시각 — 입력 상한(available_at ≤ now인 관측만 쓴다, R36)과 원장 날짜(KST)를 정한다. naive면 KST로
    # 보고, None이면 지금이다
    now: pd.Timestamp | None = None
    host: str | None = None
    commit: str | None = None
    write_ledger: bool = True  # False면 엔진이 원장을 쓰지 않는다(P1a는 빌더가 보드 스냅샷을 쓴다)

    def __post_init__(self) -> None:
        if self.mode not in _MODES:
            raise ValueError(f"mode는 {_MODES} 중 하나여야 한다: {self.mode!r}")
        if not self.budget_s >= 0:
            raise ValueError(f"budget_s는 0 이상이어야 한다: {self.budget_s!r}")


@dataclass
class UnitResult:
    model_id: str
    region: str
    model_version: str  # 디스크 완결 산출물의 버전(산출물이 없으면 현재 명세 버전)
    cadence: str  # spec.cadence.value — 빌더가 Data Trust as_of를 고를 때 쓴다
    status: str  # ok | rebuild_pending | checkpoint | failed | skipped_budget | input_missing
    message: str | None
    last_decision_date: str | None  # 마지막 realtime 행 decision_date의 ISO 문자열
    last_ref_period: str | None
    history_changed_rows: int
    inputs_as_of: dict[str, str]  # 입력 키 → 마지막 관측일
    elapsed_s: float | None = None  # 이 상태를 정한 회차가 단위에 쓴 시간(초). 옛 기록이면 None


_RESULT_FIELDS = tuple(f.name for f in dataclasses.fields(UnitResult))


def run_engine(
    models: Sequence[RegimeModel],
    loader: InputLoader,
    store: RegimeStore,
    options: RunOptions,
    clock: Callable[[], float] = time.monotonic,
) -> list[UnitResult]:
    """단위를 모델 id → 지역 순으로 처리하고 단위 파일 → registry.json → run.json → 원장 순으로 쓴다.

    - 증분: 기록이 없거나 버전이 다르거나 timeline이 없는 단위는 계산하지 않고 rebuild_pending.
    - 재구축: 증분이 대기로 둘 단위와 rebuild_pending·checkpoint 단위만 계산하고 나머지는 이전
      기록을 옮긴다. 대기 단위가 없으면 아무것도 쓰지 않고 []를 돌려준다. 원장은 쓰지 않는다.
    - skip: 계산하지 않고 run.json의 mode·reason·skipped_at만 바꾼 뒤 []를 돌려준다.
    - 예산: 단위를 시작하기 전에 clock() ≥ deadline이면 시작하지 않는다(증분 skipped_budget,
      재구축은 대기 상태 유지).
    - 입력 시점 상한(R36): 모든 입력을 available_at ≤ options.now까지 잘라(CappedLoader) 계산한다 — 회차 시각
      뒤에 공표되는 값을 쓰지 않는다. 자른 뒤 관측이 없으면 input_missing. 계산한 timeline·variants에서 판정일이
      now 뒤인 행은 버린다(R53) — 판정 시각을 공표 뒤 첫 07:00처럼 올려 잡는 모델도 회차 뒤 판정을 쓰지 않는다.
    """
    ordered = sorted(models, key=lambda m: m.spec.id)
    ids = [m.spec.id for m in ordered]
    if len(set(ids)) != len(ids):
        raise ValueError(f"모델 id가 중복된다: {ids}")
    prev_run = store.read_run()  # 없는 파일만 None — 저장소 장애는 실행을 멈춘다
    if options.mode == "skip":
        store.write_run(_skip_run(prev_run, options))
        return []

    started_at = _now()
    deadline = clock() + options.budget_s
    prev_units = (prev_run or {}).get("units", {})
    inputs = _Inputs(loader, options.now)
    records: dict[str, dict] = {}
    ledger_rows: list[dict] = []
    acted = False
    for model in ordered:
        for region in sorted(set(model.spec.regions)):
            key = f"{model.spec.id}/{region}"
            began = clock()
            record, row, touched = _run_unit(
                model, region, prev_units.get(key), options, store, inputs, deadline, clock
            )
            if touched:  # 옮기기만 한 기록은 그 상태를 정한 회차의 시간을 그대로 둔다
                record = {**record, "elapsed_s": round(clock() - began, 3)}
            records[key] = record
            acted = acted or touched
            if row is not None:
                ledger_rows.append(row)
    if options.mode == "rebuild" and not acted:
        return []

    store.write_registry([m.spec for m in ordered])
    store.write_run(_run_json(options, started_at, _now(), records))
    if options.mode == "incremental" and options.write_ledger and ledger_rows:
        day = _kst_day(options.now)
        store.write_ledger(
            day,
            {
                "date": day.isoformat(),
                "recorded_at": _now(),
                "engine_version": ENGINE_VERSION,
                "host": options.host,
                "commit": options.commit,
                "rows": ledger_rows,
            },
        )
    return [
        UnitResult(**{name: rec.get(name) for name in _RESULT_FIELDS}) for rec in records.values()
    ]


def _run_unit(model, region, prev, options, store, inputs, deadline, clock):
    """(run.json 기록, 원장 행 또는 None, 이 단위에서 한 일이 있나). 이전 기록만 옮기면 False."""
    spec = model.spec
    status = (prev or {}).get("status")
    try:
        reason = _pending_reason(prev, spec, lambda: store.has_timeline(spec.id, region))
    except Exception as exc:
        if options.mode == "rebuild":
            # 대기인지 판단하지 못하면 손대지 않는다 — 다음 회차가 다시 본다
            return prev, None, False
        return _record(spec, region, prev, "failed", _describe(exc)), None, True
    if options.mode == "incremental" and reason is not None:
        if status == "checkpoint":
            return prev, None, True  # 재구축 대기열에 있는 체크포인트 — 진행 기록을 지우지 않는다
        return _pending_record(spec, region, prev, reason), None, True
    if options.mode == "rebuild" and reason is None and status not in _PENDING:
        return prev, None, False
    if clock() >= deadline:
        if options.mode == "incremental":
            message = f"시간 예산 {options.budget_s:g}초 소진 — 시작하지 않음"
            return _record(spec, region, prev, "skipped_budget", message), None, True
        if status in _PENDING:
            return prev, None, True
        return _pending_record(spec, region, prev, reason), None, True
    record, row = _compute_unit(model, region, prev, options, store, inputs, deadline, clock)
    return record, row, True


def _pending_reason(prev: dict | None, spec: ModelSpec, has_timeline: Callable[[], bool]):
    """증분이 계산하지 않고 rebuild_pending으로 둘 사유. 계산해도 되면 None.
    timeline 존재 확인은 기록과 버전이 맞을 때만 한다."""
    if prev is None:
        return "기록 없음"
    if prev.get("model_version") != spec.version:
        return f"모델 버전 {prev.get('model_version')} → {spec.version}"
    if prev.get("engine_version") is None:
        return "완결 산출물 없음"
    if prev.get("engine_version") != ENGINE_VERSION:
        return f"엔진 버전 {prev.get('engine_version')} → {ENGINE_VERSION}"
    if not has_timeline():
        return "timeline 없음"
    return None


def _pending_record(spec: ModelSpec, region: str, prev: dict | None, reason: str) -> dict:
    """rebuild_pending 기록. 직전 failed·input_missing 사유는 다음 재구축 시도 전까지 메시지에 남긴다."""
    message = f"{reason} — 재구축 대기"
    status = (prev or {}).get("status")
    previous = (prev or {}).get("message") or ""
    if status in ("input_missing", "failed"):
        message += f"{_CAUSE}{status} — {previous})"
    elif status == "rebuild_pending" and _CAUSE in previous:
        message += previous[previous.index(_CAUSE) :]
    return _record(spec, region, prev, "rebuild_pending", message)


def _compute_unit(model, region, prev, options, store, inputs, deadline, clock):
    spec = model.spec
    params: dict[str, dict] = {}
    try:
        data = {key: inputs.get(key) for key in model.inputs(region)}
        old = store.read_timeline(spec.id, region)  # 이전 timeline은 계산하는 단위만 읽는다
        params = _current_params(store, spec, region)
        if options.mode == "incremental":
            previous = old.copy() if old is not None else _empty(TIMELINE_COLUMNS)
            prior = ModelOutput(previous, _empty(INDICATOR_COLUMNS), params=params)
        elif params:
            prior = ModelOutput(
                _empty(TIMELINE_COLUMNS), _empty(INDICATOR_COLUMNS), params=params, complete=False
            )
        else:
            prior = None
        output = model.compute(data, ComputeContext(region, prior, deadline, clock))
        if not isinstance(output, ModelOutput):
            raise TypeError(f"compute가 ModelOutput이 아닌 {type(output).__name__}을 돌려줬다")
        if not output.complete:
            raise ValueError("compute가 complete=False를 돌려줬다 — 중단은 BudgetExceeded로 알린다")
        validate_timeline(output.timeline, spec)
        validate_indicators(output.indicators, spec)
        validate_variants(output.variants, spec)
        output = _decided_by(output, inputs.cap)
        record, row = _ok_record(spec, region, output.timeline, old, inputs, data, options)
        fresh = _stamped(output, spec.version, known=params)
        store.write_unit(
            spec.id, region, fresh, params_index=_params_index(fresh, spec.version, known=params)
        )
    except BudgetExceeded as exc:
        return _checkpoint(store, spec, region, prev, exc, known=params), None
    except InputMissing as exc:
        return _record(spec, region, prev, "input_missing", str(exc) or "InputMissing"), None
    except Exception as exc:
        return _record(spec, region, prev, "failed", _describe(exc)), None
    record["built_at"] = _now()
    return record, row


def _decided_by(output: ModelOutput, cap: pd.Timestamp) -> ModelOutput:
    """판정일이 회차 시각 cap 뒤인 timeline(실시간·사후)·variants 행을 뺀다(R53).

    입력을 cap까지 잘라도(R36) 판정 시각을 공표 뒤 첫 07:00처럼 올려 잡는 모델(insight_gauge)은 cap 뒤 판정일의 행을
    낼 수 있다 — 00:00~07:00 KST에 돈 회차가 그날 07:00 판정을 쓰지 않게 한다. 지표(indicators)는 판정 행이 아니라
    그대로 둔다. 남는 행의 순서는 바꾸지 않으므로 timeline 계약은 그대로다."""

    def until(frame: pd.DataFrame) -> pd.DataFrame:
        if frame.empty:
            return frame
        keep = (frame["decision_date"] <= cap).to_numpy()
        return frame if keep.all() else frame[keep].reset_index(drop=True)

    return dataclasses.replace(
        output,
        timeline=until(output.timeline),
        variants={name: until(frame) for name, frame in output.variants.items()},
    )


def _checkpoint(store, spec, region, prev, exc: BudgetExceeded, known: Mapping) -> dict:
    """partial의 새 params만 쓰고 checkpoint로 둔다. 쓰기에 실패하면 failed."""
    try:
        partial = exc.partial
        fresh = _stamped(partial, spec.version, known=known)
        store.write_unit(
            spec.id,
            region,
            dataclasses.replace(fresh, complete=False),
            params_index=_params_index(fresh, spec.version, known=known),
        )
    except Exception as err:
        return _record(spec, region, prev, "failed", _describe(err))
    detail = f" ({exc})" if str(exc) else ""
    message = f"체크포인트: 누적 모수 {len(partial.params)}개 저장{detail}"
    return _record(spec, region, prev, "checkpoint", message)


def _ok_record(spec, region, timeline, old, inputs, data, options) -> tuple[dict, dict | None]:
    realtime = timeline[timeline["mode"] == "realtime"]
    last = realtime.iloc[-1] if len(realtime) else None
    record = {
        "model_id": spec.id,
        "region": region,
        "model_version": spec.version,
        "cadence": spec.cadence.value,
        "status": "ok",
        "message": None,
        "last_decision_date": None if last is None else _iso(last["decision_date"]),
        "last_ref_period": None if last is None else str(last["ref_period"]),
        "history_changed_rows": _history_changed_rows(timeline, old),
        "inputs_as_of": {key: inputs.as_of(key) for key in data},
        "engine_version": ENGINE_VERSION,
        "built_at": None,  # 쓰기에 성공한 뒤 채운다
        "built_host": options.host,
        "built_commit": options.commit,
    }
    return record, None if last is None else _ledger_row(spec, region, last)


def _record(spec: ModelSpec, region: str, prev: dict | None, status: str, message: str) -> dict:
    """계산하지 못한 단위의 기록. 디스크 산출물을 설명하는 값은 이전 기록에서 옮긴다."""
    prev = prev or {}
    return {
        "model_id": spec.id,
        "region": region,
        "model_version": prev.get("model_version", spec.version),
        "cadence": spec.cadence.value,
        "status": status,
        "message": message,
        "last_decision_date": prev.get("last_decision_date"),
        "last_ref_period": prev.get("last_ref_period"),
        "history_changed_rows": 0,
        "inputs_as_of": prev.get("inputs_as_of", {}),
        "engine_version": prev.get("engine_version"),
        "built_at": prev.get("built_at"),
        "built_host": prev.get("built_host"),
        "built_commit": prev.get("built_commit"),
    }


def _history_changed_rows(new: pd.DataFrame, old: pd.DataFrame | None) -> int:
    """같은 decision_date의 realtime 행 중 state가 다르거나 score 차가 SCORE_TOL보다 큰 행 수."""
    columns = ["decision_date", "state", "score"]
    if old is None or not set(columns) <= set(old.columns) or "mode" not in old.columns:
        return 0
    both = _realtime(new, columns).merge(
        _realtime(old, columns), on="decision_date", suffixes=("_new", "_old")
    )
    new_score = both["score_new"].astype("float64")
    old_score = both["score_old"].astype("float64")
    score_changed = (new_score - old_score).abs().gt(SCORE_TOL) | (
        new_score.isna() != old_score.isna()
    )
    state_changed = both["state_new"].astype(str) != both["state_old"].astype(str)
    return int((state_changed | score_changed).sum())


def _realtime(timeline: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    rows = timeline.loc[timeline["mode"] == "realtime", columns]
    return rows.assign(decision_date=pd.to_datetime(rows["decision_date"]))


def _ledger_row(spec: ModelSpec, region: str, last: pd.Series) -> dict:
    score = last["score"]
    return {
        "model_id": spec.id,
        "region": region,
        "model_version": spec.version,
        "decision_date": _iso(last["decision_date"]),
        "ref_period": str(last["ref_period"]),
        "state": str(last["state"]),
        "score": None if pd.isna(score) else float(score),
        "vintage_quality": str(last["vintage_quality"]),
    }


def _current_params(store: RegimeStore, spec: ModelSpec, region: str) -> dict[str, dict]:
    """현재 모델·엔진 버전이 쓴 params만 돌려준다 — 옛 버전 파일은 이어받지 않는다."""
    current = {}
    for refit, body in store.read_params(spec.id, region).items():
        if (
            isinstance(body, dict)
            and body.get("model_version") == spec.version
            and body.get("engine_version") == ENGINE_VERSION
            and isinstance(body.get("params"), dict)
        ):
            current[refit] = body["params"]
    return current


def _envelope(body: dict, model_version: str) -> dict:
    return {"model_version": model_version, "engine_version": ENGINE_VERSION, "params": body}


def _stamped(output: ModelOutput, model_version: str, known: Mapping) -> ModelOutput:
    """known(prior.params)에 없는 재추정일의 params만 남겨 버전 표시를 붙인다 — 그대로인 것은 다시 쓰지 않는다."""
    params = {
        refit: _envelope(body, model_version)
        for refit, body in output.params.items()
        if refit not in known
    }
    return dataclasses.replace(output, params=params)


def _params_index(fresh: ModelOutput, model_version: str, known: Mapping) -> dict[str, dict]:
    """params/_all.json 본문 — 이미 있던 현재 버전 params(known)와 새 재추정(fresh.params, 봉투째)을 재추정일
    순으로 모은다. 새 재추정이 없으면 빈 dict다(색인 내용이 그대로라 다시 쓰지 않는다)."""
    if not fresh.params:
        return {}
    index = {refit: _envelope(body, model_version) for refit, body in known.items()}
    index.update(fresh.params)
    return dict(sorted(index.items()))


class _Inputs:
    """한 실행에서 키마다 한 번만 로드한다(실패도 기억한다). 단위마다 obs 사본을 준다.

    입력은 회차 시각 now까지 공표된 관측만 읽는다(CappedLoader, R36). cap은 그 상한(KST naive)이고 계산한 행의
    판정일 상한으로도 쓴다(R53)."""

    def __init__(self, loader: InputLoader, now: pd.Timestamp | None) -> None:
        capped = CappedLoader(loader, now)
        self._loader = capped
        self.cap = capped.cap
        self._series: dict[str, PitSeries] = {}
        self._errors: dict[str, Exception] = {}

    def get(self, key: str) -> PitSeries:
        if key not in self._series and key not in self._errors:
            try:
                series = self._loader.load(key)
                if series.obs.empty:
                    raise InputMissing(f"{key}: 관측이 없다")
                self._series[key] = series
            except Exception as exc:
                self._errors[key] = exc
        if key in self._errors:
            raise self._errors[key]
        series = self._series[key]
        return PitSeries(series.series_id, series.obs.copy())

    def as_of(self, key: str) -> str:
        return self._series[key].last_ref_period().date().isoformat()


def _skip_run(prev_run: dict | None, options: RunOptions) -> dict:
    """skip: 이전 run.json의 mode·reason·skipped_at만 바꾼다(단위 기록과 started_at·finished_at 등 마지막
    계산 회차의 머리는 보존). 이전 기록이 없으면 빈 기록."""
    run = dict(prev_run) if prev_run else _run_json(options, None, None, {})
    run["mode"] = "skip"
    run["reason"] = options.reason
    run["skipped_at"] = _now()
    return run


def _run_json(options: RunOptions, started_at, finished_at, units: dict) -> dict:
    return {
        "engine_version": ENGINE_VERSION,
        "mode": options.mode,
        "started_at": started_at,
        "finished_at": finished_at,
        "skipped_at": None,
        "host": options.host,
        "commit": options.commit,
        "libraries": _library_versions(),
        "reason": options.reason,
        "units": units,
    }


def _library_versions() -> dict[str, str | None]:
    """결정성 기록(설계 §8.3) — 배포판 버전. 알 수 없으면 None(기록용이라 실행을 막지 않는다)."""
    from importlib import metadata

    versions: dict[str, str | None] = {}
    for name in _LIBRARIES:
        try:
            versions[name] = metadata.version(name)
        except Exception:
            # PackageNotFoundError·깨진 메타데이터 — 버전 기록 때문에 회차를 멈추지 않는다
            versions[name] = None
    return versions


def _empty(columns: list[str]) -> pd.DataFrame:
    return pd.DataFrame({c: [] for c in columns})


def _describe(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {exc}"


def _iso(value) -> str:
    return pd.Timestamp(value).isoformat()


def _now() -> str:
    return pd.Timestamp.now(tz=KST).isoformat()


def _kst_day(now: pd.Timestamp | None) -> date:
    ts = pd.Timestamp.now(tz=KST) if now is None else pd.Timestamp(now)
    ts = ts.tz_localize(KST) if ts.tzinfo is None else ts.tz_convert(KST)
    return ts.date()
