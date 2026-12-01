"""국면 모델 랩 읽기 전용 API — 보드·카탈로그·모델·시계열·평가·지도 (설계 §8.7, API 계약, ADR-0040).

배치(scripts/build_insights.py의 build_regime_lab)가 APP_DATA/regimes/v1에 쓴 산출물만 읽는다 — 레이크를 읽거나
모델을 계산하지 않는다(설계 §4.2·§8.7). 응답 모양은 module.regimes.api_view가 만든다. 산출물은 Insight-Invest
화면만 읽는다(ADR-0040).

- 모든 응답은 200이다. 산출물이 없거나 쓸 수 없으면 {"available": false, "reason", "detail"}이다.
- 알 수 없는 모델 id는 404, 지역 쿼리가 kr·us가 아니면 422다. mode·from·to·question 값이 틀려도 422다.
- 읽기 캐시: module/regime.py처럼 5분 버킷 lru_cache다. 키는 (APP_DATA 아래 산출물 경로 = 저장소 읽기 함수와 인자,
  int(time.time() // 300))이다. 그래서 새 회차 산출물은 늦어도 5분 뒤에 보인다. 캐시한 dict·DataFrame은 고치지
  않는다.
- 누수 감사 관문의 표시(ADR-0039 E0.6 "계산·표시", R59): 보드·모델 상세·평가는 보일 때마다 감사 기록
  (gate.load_audits, 코드에 든 audits/leak_audits.json — 같은 5분 버킷 캐시, 키는 파일 경로)으로 명세 (id, 버전)의
  가장 최근 감사가 pass인지 본다. 아니면 저장된 측정값을 미측정으로 보인다(api_view). 감사 기록을 읽지 못하면
  어느 모델도 지나지 못한다 — 닫힌 쪽으로 실패하고 응답은 200이다.
"""

import logging
import re
import time
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Optional

import pandas as pd
from fastapi import APIRouter, HTTPException, Query

from datastore import storage
from module.regimes import api_view, registry
from module.regimes.catalog import load_unimplemented
from module.regimes.evaluate import gate
from module.regimes.spec import ModelSpec, Question
from module.regimes.store import RegimeStore

router = APIRouter(prefix="/regimes", tags=["Regimes"])
logger = logging.getLogger(__name__)

CACHE_SECONDS = 300
_REGIONS = {"kr": "KR", "us": "US"}
_MODES = ("realtime", "revised")
_QUESTIONS = frozenset(question.value for question in Question)
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
# parquet 산출물(일간 이력은 수 MB) — 작은 JSON과 캐시를 나눠 메모리를 묶는다
_FRAME_READS = frozenset({"read_timeline", "read_indicators", "read_prices"})


# ---- 읽기 캐시 ---------------------------------------------------------------------------------------


@lru_cache(maxsize=64)
def _json_for_bucket(root: str, read: str, args: tuple, _bucket: int):
    return getattr(RegimeStore(), read)(*args)


@lru_cache(maxsize=16)
def _frame_for_bucket(root: str, read: str, args: tuple, _bucket: int):
    return getattr(RegimeStore(), read)(*args)


def _read(read: str, *args):
    """RegimeStore.{read}(*args) — 없는 파일은 None. 5분 버킷마다 한 번 읽는다(키에 APP_DATA 루트를 넣는다)."""
    cached = _frame_for_bucket if read in _FRAME_READS else _json_for_bucket
    return cached(storage.app_data_root(), read, args, int(time.time() // CACHE_SECONDS))


@lru_cache(maxsize=4)
def _audits_for_bucket(path: str, _bucket: int) -> tuple:
    return tuple(gate.load_audits(Path(path)))


def _measured(specs) -> frozenset[str]:
    """지금 누수 감사 관문을 지나는 모델 id — 명세 (id, 버전)의 가장 최근 감사가 pass인 모델(E0.6 표시, R59).
    감사 기록은 5분 버킷마다 한 번 읽는다. 읽지 못하면 빈 집합 — 어느 측정값도 보이지 않는다(닫힌 쪽)."""
    try:
        audits = _audits_for_bucket(str(gate.DEFAULT_PATH), int(time.time() // CACHE_SECONDS))
    except Exception:
        logger.exception("누수 감사 기록을 읽지 못했다 — 수익형 수치를 모두 미측정으로 보인다")
        return frozenset()
    return frozenset(spec.id for spec in specs if gate.is_measured(spec.id, spec.version, audits))


@lru_cache(maxsize=1)
def _unimplemented() -> dict:
    """설계 §7.8·§7.9 카탈로그(코드에 든 자료라 바뀌지 않는다)."""
    return load_unimplemented()


# ---- 쿼리 검증 ---------------------------------------------------------------------------------------


def _region(value: str) -> str:
    region = _REGIONS.get(value)
    if region is None:
        raise HTTPException(status_code=422, detail=f"region은 kr 또는 us여야 한다: {value!r}")
    return region


def _spec(model_id: str) -> ModelSpec:
    if model_id not in registry.model_ids():
        raise HTTPException(status_code=404, detail=f"알 수 없는 국면 모델: {model_id}")
    return registry.get_model(model_id).spec


def _mode(value: str) -> str:
    if value not in _MODES:
        raise HTTPException(
            status_code=422, detail=f"mode는 realtime 또는 revised여야 한다: {value!r}"
        )
    return value


def _question(value: str) -> str:
    if value not in _QUESTIONS:
        raise HTTPException(status_code=422, detail=f"알 수 없는 질문: {value!r}")
    return value


def _day(value: Optional[str], name: str) -> Optional[pd.Timestamp]:
    if value is None:
        return None
    try:
        if not _ISO_DATE.fullmatch(value):
            raise ValueError(value)
        return pd.Timestamp(date.fromisoformat(value))
    except ValueError:
        raise HTTPException(
            status_code=422, detail=f"{name}는 YYYY-MM-DD여야 한다: {value!r}"
        ) from None


def _window(start: Optional[str], end: Optional[str]) -> tuple:
    lo, hi = _day(start, "from"), _day(end, "to")
    if lo is not None and hi is not None and lo > hi:
        raise HTTPException(status_code=422, detail=f"from({start})이 to({end})보다 늦다")
    return lo, hi


# ---- 엔드포인트 ---------------------------------------------------------------------------------------


@router.get("/board")
async def get_board(region: str):
    """RegimeBoard(S1 질문별 요약·S2 행) — board/{region}.json."""
    code = _region(region)
    board = _read("read_board", code)
    if board is None:
        return api_view.unavailable(
            "missing", "국면 보드를 아직 만들지 않았다 — 다음 국면 회차가 만든다"
        )
    specs = [model.spec for model in registry.all_models()]
    return api_view.board_view(board, _measured(specs))


@router.get("/catalog")
async def get_catalog():
    """RegimeCatalog — 구현 모델(명세·지역별 상태)과 구현하지 않는 모델(§7.8)·2차 자료 규칙(§7.9)."""
    run = _read("read_run")
    boards = {region: _read("read_board", region) for region in _REGIONS.values()}
    specs = [model.spec for model in registry.all_models()]
    return api_view.catalog_view(specs, run, boards, _unimplemented())


@router.get("/models/{model_id}")
async def get_model(model_id: str, region: str):
    """RegimeModelDetail — 명세·단위 상태·입력 관측일·현재 판정(보드 행)·평가 요약."""
    code = _region(region)
    spec = _spec(model_id)
    if code not in spec.regions:
        return api_view.region_unavailable(spec, code)
    return api_view.model_detail(
        spec,
        code,
        _read("read_run"),
        _read("read_board", code),
        _read("read_evaluation", model_id, code),
        measured=spec.id in _measured([spec]),
    )


@router.get("/models/{model_id}/series")
async def get_series(
    model_id: str,
    region: str,
    mode: str = "realtime",
    from_: Annotated[Optional[str], Query(alias="from")] = None,
    to: Optional[str] = None,
):
    """RegimeSeries — 지수 가격·실시간/사후 레인·지표·임계·공식 연표. 5년 넘게 걸치면 가격·지표는 주간이다."""
    code = _region(region)
    mode = _mode(mode)
    start, end = _window(from_, to)
    spec = _spec(model_id)
    if code not in spec.regions:
        return api_view.region_unavailable(spec, code)
    run = _read("read_run")
    timeline = _read("read_timeline", model_id, code)
    block = api_view.unit_block(
        spec, code, run, has_artifact=timeline is not None, artifact_ko="시계열"
    )
    if block is not None:
        return block
    unknown = api_view.unknown_states(spec, timeline)
    if unknown:
        return api_view.unavailable(
            "rebuild_pending", f"저장된 이력의 상태 {unknown}가 지금 명세에 없다 — 재구축 대기"
        )
    _, record = api_view.unit_record(run, model_id, code)
    return api_view.series_view(
        spec,
        code,
        record,
        timeline,
        _read("read_indicators", model_id, code),
        _read("read_prices", code),
        _read("read_map", code),
        mode=mode,
        start=start,
        end=end,
    )


@router.get("/models/{model_id}/evaluation")
async def get_evaluation(model_id: str, region: str):
    """RegimeEvaluation — evaluation.json 그대로(E2 수익률만 2자리). 토요일 재구축 회차가 쓴다."""
    code = _region(region)
    spec = _spec(model_id)
    if code not in spec.regions:
        return api_view.region_unavailable(spec, code)
    evaluation = _read("read_evaluation", model_id, code)
    block = api_view.unit_block(
        spec, code, _read("read_run"), has_artifact=evaluation is not None, artifact_ko="평가"
    )
    if block is not None:
        return block
    return api_view.evaluation_view(spec, evaluation, measured=spec.id in _measured([spec]))


@router.get("/map")
async def get_map(region: str, question: str):
    """RegimeMap(S3 월말 국면 지도) — map/{region}.json의 그 질문 항목."""
    code = _region(region)
    question = _question(question)
    maps = _read("read_map", code)
    if maps is None:
        return api_view.unavailable(
            "missing", "국면 지도를 아직 만들지 않았다 — 다음 국면 회차가 만든다"
        )
    entry = maps.get(question)
    if entry is None:
        return api_view.unavailable(
            "missing", f"{code} 국면 지도에 이 질문({question})의 모델이 없다"
        )
    return api_view.map_view(entry)
