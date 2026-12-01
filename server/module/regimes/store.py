"""국면 산출물 저장소 — APP_DATA/regimes/v1 아래 단위 파일과 지역별 종합 산출물. 원장은 덮어쓰지 않는다.

지역별 종합 산출물(경로의 지역은 소문자):
- board/{kr|us}.json — RegimeBoard(S1·S2, API 계약 모양 그대로)
- map/{kr|us}.json — 질문 → RegimeMap(S3)
- states_daily/{kr|us}.parquet — date·model_id·state·scale_value·score(S3·S4)
- prices/{kr|us}.parquet — date·close, 지역 평가 지수 일간 종가(API series.price, R8)
"""

import json
from datetime import date
from pathlib import Path
from typing import Mapping, Sequence

import pandas as pd

from datastore import storage
from module.regimes.output import ModelOutput
from module.regimes.spec import ModelSpec

ROOT = ("regimes", "v1")
TIMELINE_COLUMNS = [
    "decision_date",
    "ref_period",
    "mode",
    "state",
    "score",
    "flags",
    "vintage_quality",
]
INDICATOR_COLUMNS = ["date", "mode", "indicator", "value"]
# params/_all.json — 단위의 현재 버전 params 전체(재추정일 → 본문) 색인. 재추정일 파일 이름이 아니다
PARAMS_INDEX = "_all"
# 원장 스냅샷 형식(R9) — P1a는 그날 보드 스냅샷이다. schema가 없는 파일은 P0 엔진 행 스냅샷이다
LEDGER_SCHEMA = "board-v1"
LEGACY_LEDGER_SCHEMA = "engine-rows-v0"


def _unit(model_id: str, region: str) -> tuple[str, ...]:
    return (*ROOT, "models", model_id, region)


def _regional(kind: str, region: str, suffix: str) -> tuple[str, ...]:
    """지역별 종합 산출물 경로 — regimes/v1/{kind}/{kr|us}{suffix}."""
    return (*ROOT, kind, f"{region.lower()}{suffix}")


def _write_strict_json(body: dict, *parts: str) -> None:
    """표준 JSON만 쓴다 — NaN·무한대는 ValueError, JSON 형이 아닌 값(numpy 정수 등)은 TypeError로 쓰기 전에
    멈춘다(storage.write_json은 NaN을 JSON이 아닌 토큰으로 쓴다)."""
    json.dumps(body, allow_nan=False)
    storage.write_json(body, *parts)


def _read_json_or_none(*parts: str) -> dict | None:
    try:
        return storage.read_json(*parts)
    except FileNotFoundError:
        return None


def _read_parquet_or_none(*parts: str) -> pd.DataFrame | None:
    try:
        return storage.read_parquet(*parts)
    except FileNotFoundError:
        return None


def _list_json_names(*parts: str) -> list[str]:
    """디렉터리 안 *.json 파일의 확장자 뗀 이름. 디렉터리가 없으면 빈 목록."""
    target = storage.path(*parts)
    if target.startswith("s3://"):
        import s3fs

        fs = s3fs.S3FileSystem()
        if not fs.exists(target):
            return []
        names = [Path(p).name for p in fs.ls(target, detail=False)]
    else:
        d = Path(target)
        names = [p.name for p in d.iterdir()] if d.is_dir() else []
    return sorted(n[:-5] for n in names if n.endswith(".json"))


class RegimeStore:
    def read_run(self) -> dict | None:
        try:
            return storage.read_json(*ROOT, "run.json")
        except FileNotFoundError:
            return None

    def write_run(self, run: dict) -> None:
        storage.write_json(run, *ROOT, "run.json")

    def write_registry(self, specs: Sequence[ModelSpec]) -> None:
        body = {"version": 1, "models": [s.to_json() for s in specs]}
        storage.write_json(body, *ROOT, "registry.json")

    def has_timeline(self, model_id: str, region: str) -> bool:
        """완결 산출물(timeline.parquet)이 있는지만 본다 — 파일을 읽지 않는다."""
        return storage.exists(*_unit(model_id, region), "timeline.parquet")

    def read_timeline(self, model_id: str, region: str) -> pd.DataFrame | None:
        try:
            return storage.read_parquet(*_unit(model_id, region), "timeline.parquet")
        except FileNotFoundError:
            return None

    def read_indicators(self, model_id: str, region: str) -> pd.DataFrame | None:
        try:
            return storage.read_parquet(*_unit(model_id, region), "indicators.parquet")
        except FileNotFoundError:
            return None

    def read_variant(self, model_id: str, region: str, name: str) -> pd.DataFrame | None:
        """비기본 변형 name의 실시간 행(variants/{name}.parquet). 없으면 None."""
        try:
            return storage.read_parquet(*_unit(model_id, region), "variants", f"{name}.parquet")
        except FileNotFoundError:
            return None

    def write_evaluation(self, model_id: str, region: str, evaluation: dict) -> None:
        """models/{id}/{region}/evaluation.json(평가 실행기의 EvaluationJson)을 통째로 쓴다. 표준 JSON만 쓴다."""
        _write_strict_json(evaluation, *_unit(model_id, region), "evaluation.json")

    def read_evaluation(self, model_id: str, region: str) -> dict | None:
        try:
            return storage.read_json(*_unit(model_id, region), "evaluation.json")
        except FileNotFoundError:
            return None

    def write_unit(
        self,
        model_id: str,
        region: str,
        output: ModelOutput,
        params_index: Mapping[str, dict] | None = None,
    ) -> None:
        """단위 파일을 쓴다. complete=False(체크포인트)면 params만 쓴다.

        params_index가 비어 있지 않으면 재추정일 파일들 뒤에 params/_all.json(엔진이 모은 현재 버전 params
        전체)을 쓴다 — 야간 증분이 재추정일 파일 수백 개를 하나씩 읽지 않게 하는 색인이다. 재추정일 파일은
        그대로 쓴다.

        timeline은 맨 마지막에 쓴다. 엔진의 대기 판정과 화면이 timeline을 그 단위의 완결 표시로 보므로,
        중간에 끊겨도 새 timeline 옆에 낡은 indicators·variants가 남지 않는다(끊기면 이전 timeline이 남고
        run.json 기록도 그것을 설명한다).
        """
        unit = _unit(model_id, region)
        for refit_date, params in output.params.items():
            storage.write_json(params, *unit, "params", f"{refit_date}.json")
        if params_index:
            storage.write_json(dict(params_index), *unit, "params", f"{PARAMS_INDEX}.json")
        if not output.complete:
            return
        storage.write_parquet(output.indicators, *unit, "indicators.parquet")
        for name, df in output.variants.items():
            storage.write_parquet(df, *unit, "variants", f"{name}.parquet")
        storage.write_parquet(output.timeline, *unit, "timeline.parquet")

    def read_params(self, model_id: str, region: str) -> dict[str, dict]:
        """재추정일 → 저장된 본문. params/_all.json 색인이 있으면 그것만 읽고(한 번), 없으면 재추정일 파일을
        하나씩 읽는다 — 그 목록에서 색인 파일은 재추정일로 세지 않는다."""
        unit = _unit(model_id, region)
        try:
            return storage.read_json(*unit, "params", f"{PARAMS_INDEX}.json")
        except FileNotFoundError:
            pass
        return {
            name: storage.read_json(*unit, "params", f"{name}.json")
            for name in _list_json_names(*unit, "params")
            if name != PARAMS_INDEX
        }

    # ---- 지역별 종합 산출물(Task 15) — 회차마다 통째로 바꾼다. 없으면 read_*가 None ----

    def write_board(self, region: str, board: dict) -> None:
        """board/{kr|us}.json — RegimeBoard. 표준 JSON만 쓴다."""
        _write_strict_json(board, *_regional("board", region, ".json"))

    def read_board(self, region: str) -> dict | None:
        return _read_json_or_none(*_regional("board", region, ".json"))

    def write_map(self, region: str, maps: dict) -> None:
        """map/{kr|us}.json — 질문 → RegimeMap. 표준 JSON만 쓴다."""
        _write_strict_json(maps, *_regional("map", region, ".json"))

    def read_map(self, region: str) -> dict | None:
        return _read_json_or_none(*_regional("map", region, ".json"))

    def write_states_daily(self, region: str, states: pd.DataFrame) -> None:
        """states_daily/{kr|us}.parquet — date·model_id·state·scale_value·score."""
        storage.write_parquet(states, *_regional("states_daily", region, ".parquet"))

    def read_states_daily(self, region: str) -> pd.DataFrame | None:
        return _read_parquet_or_none(*_regional("states_daily", region, ".parquet"))

    def write_prices(self, region: str, prices: pd.DataFrame) -> None:
        """prices/{kr|us}.parquet — 지역 평가 지수 일간 종가 date·close(R8)."""
        storage.write_parquet(prices, *_regional("prices", region, ".parquet"))

    def read_prices(self, region: str) -> pd.DataFrame | None:
        return _read_parquet_or_none(*_regional("prices", region, ".parquet"))

    # ---- 원장 ----

    def write_ledger(self, day: date, snapshot: dict) -> bool:
        # exists 확인 뒤 쓰기라서 단일 기록자(야간 작업)를 전제한다.
        parts = _ledger(day)
        if storage.exists(*parts):
            return False
        storage.write_json(snapshot, *parts)
        return True

    def read_ledger(self, day: date) -> dict | None:
        """그날 원장 스냅샷. schema가 없는 파일(P0 엔진 행 스냅샷)은 schema LEGACY_LEDGER_SCHEMA로 읽는다(R9).
        없으면 None."""
        body = _read_json_or_none(*_ledger(day))
        if body is None or "schema" in body:
            return body
        return {"schema": LEGACY_LEDGER_SCHEMA, **body}


def _ledger(day: date) -> tuple[str, ...]:
    return (*ROOT, "ledger", f"{day.year:04d}", f"{day.isoformat()}.json")
