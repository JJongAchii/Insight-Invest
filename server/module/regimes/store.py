"""국면 산출물 저장소 — APP_DATA/regimes/v1 아래 단위 파일. 원장은 덮어쓰지 않는다."""

from datetime import date
from pathlib import Path
from typing import Sequence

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


def _unit(model_id: str, region: str) -> tuple[str, ...]:
    return (*ROOT, "models", model_id, region)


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

    def write_unit(self, model_id: str, region: str, output: ModelOutput) -> None:
        """단위 파일을 쓴다. complete=False(체크포인트)면 params만 쓴다.

        timeline은 맨 마지막에 쓴다. 엔진의 대기 판정과 화면이 timeline을 그 단위의 완결 표시로 보므로,
        중간에 끊겨도 새 timeline 옆에 낡은 indicators·variants가 남지 않는다(끊기면 이전 timeline이 남고
        run.json 기록도 그것을 설명한다).
        """
        unit = _unit(model_id, region)
        for refit_date, params in output.params.items():
            storage.write_json(params, *unit, "params", f"{refit_date}.json")
        if not output.complete:
            return
        storage.write_parquet(output.indicators, *unit, "indicators.parquet")
        for name, df in output.variants.items():
            storage.write_parquet(df, *unit, "variants", f"{name}.parquet")
        storage.write_parquet(output.timeline, *unit, "timeline.parquet")

    def read_params(self, model_id: str, region: str) -> dict[str, dict]:
        unit = _unit(model_id, region)
        return {
            name: storage.read_json(*unit, "params", f"{name}.json")
            for name in _list_json_names(*unit, "params")
        }

    def write_ledger(self, day: date, snapshot: dict) -> bool:
        # exists 확인 뒤 쓰기라서 단일 기록자(야간 작업)를 전제한다.
        name = f"{day.isoformat()}.json"
        parts = (*ROOT, "ledger", f"{day.year:04d}", name)
        if storage.exists(*parts):
            return False
        storage.write_json(snapshot, *parts)
        return True
