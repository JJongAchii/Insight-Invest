"""읽기 전용 /regimes API — 보드·카탈로그·모델·시계열·평가·지도 (설계 §8.7, API 계약, ADR-0042).

산출물은 임시 APP_DATA에 RegimeStore로 쓰고 라우터 함수를 직접 부른다(기존 API 시험과 같다). 모델은 실제로 등록된
명세를 쓰고 timeline·지표는 손으로 만든다 — 레이크·운영 S3·모델 계산 없음. 경로 등록과 쿼리 별칭(from)만
TestClient로 본다.
"""

import asyncio
import json
import os
import sys
from datetime import date

import numpy as np
import pandas as pd
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.main import app
from app.routers import regimes
from module.regimes import api_view, registry, synthesis
from module.regimes.catalog import load_unimplemented
from module.regimes.engine import ComputeContext
from module.regimes.evaluate import gate
from module.regimes.output import ModelOutput
from module.regimes.reference import load_cycles, recession_spans
from module.regimes.spec import Question, scale_json
from module.regimes.store import INDICATOR_COLUMNS, TIMELINE_COLUMNS, RegimeStore

_LEAKAGE_DIR = os.path.join(os.path.dirname(__file__), "regimes", "leakage")
if _LEAKAGE_DIR not in sys.path:
    sys.path.insert(0, _LEAKAGE_DIR)

from regime_guard_cases import GUARD_CASES  # noqa: E402

P = lambda s: pd.Period(s, "M")  # noqa: E731
NO_RECORD = {"kind": "no_record", "text_ko": "실시간 기록 없음"}
# 2024년 KRX 월말 세션(월간 모델의 판정은 그날 18:00)
KR_MONTH_END = {
    "2024-01": "2024-01-31",
    "2024-02": "2024-02-29",
    "2024-03": "2024-03-29",
    "2024-04": "2024-04-30",
    "2024-05": "2024-05-31",
}

# ---- API 계약(context.md "API 계약")의 키 -------------------------------------------------------------
UNAVAILABLE_KEYS = {"available", "reason", "detail"}
BOARD_KEYS = ["available", "region", "built_at", "engine_version", "summaries", "scales", "rows"]
SUMMARY_KEYS = {"n_models", "counts", "by_horizon", "latest_decision", "excluded"}
SCALE_KEYS = {"question", "levels", "risk_off", "middle", "risk_on"}
LEVEL_KEYS = {"code", "label_ko", "label_en", "symbol"}
ROW_KEYS = {
    "model_id",
    "name_ko",
    "question",
    "horizon",
    "cadence",
    "state",
    "score",
    "decision_date",
    "ref_period",
    "vintage_quality",
    "last_change",
    "badge",
    "fidelity",
    "evidence",
    "unit_status",
}
STATE_KEYS = {"code", "label_ko", "scale_value", "symbol"}
SCORE_KEYS = {"value", "unit", "decimals", "label_ko"}
CATALOG_KEYS = {"available", "implemented", "not_implemented", "secondary_only"}
CATALOG_REGION_KEYS = {"region", "unit_status", "state", "decision_date"}
DETAIL_KEYS = {
    "available",
    "spec",
    "region",
    "unit_status",
    "unit_message",
    "inputs_as_of",
    "current",
    "evaluation_summary",
}
SERIES_KEYS = {
    "available",
    "mode",
    "revised_same_as_realtime",
    "downsampled",
    "price",
    "lanes",
    "indicators",
    "thresholds",
    "official",
    "vintage_segments",
}
LANE_KEYS = {"start", "end", "state", "scale_value", "flags"}
SPAN_KEYS = {"start", "end", "announced_start", "announced_end"}
MAP_KEYS = {"available", "region", "question", "scale", "months", "models", "shading"}


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    _fresh()
    yield RegimeStore()
    _fresh()


def _fresh():
    """읽기 캐시를 비운다 — 같은 5분 버킷 안에서 산출물을 다시 쓴 뒤 새 파일을 읽게 한다."""
    regimes._json_for_bucket.cache_clear()
    regimes._frame_for_bucket.cache_clear()
    regimes._audits_for_bucket.cache_clear()


def _call(coro):
    return asyncio.run(coro)


def _spec(model_id):
    return registry.get_model(model_id).spec


def _row(mode, decision, ref, state, score=None, flags="", quality="market"):
    return {
        "decision_date": pd.Timestamp(decision),
        "ref_period": ref,
        "mode": mode,
        "state": state,
        "score": np.nan if score is None else float(score),
        "flags": flags,
        "vintage_quality": quality,
    }


def _kr_day(mode, day, state, score=None, flags=""):
    """KRX 일간 종가 판정 행 — 그날 18:00."""
    return _row(mode, f"{day} 18:00", day, state, score, flags)


def _kr_month(mode, month, state, score=None, flags=""):
    """KRX 월말 종가 판정 행 — 그달 마지막 세션 18:00."""
    return _row(mode, f"{KR_MONTH_END[month]} 18:00", month, state, score, flags)


def _timeline(rows):
    frame = pd.DataFrame(rows, columns=TIMELINE_COLUMNS)
    frame["decision_date"] = pd.to_datetime(frame["decision_date"])
    frame["score"] = frame["score"].astype("float64")
    return frame


def _indicators(rows):
    """행 = (date, mode, indicator, value)."""
    frame = pd.DataFrame(rows, columns=INDICATOR_COLUMNS)
    frame["date"] = pd.to_datetime(frame["date"])
    frame["value"] = frame["value"].astype("float64")
    return frame


def _record(model_id, region, status="ok", *, version="1", message=None, built_at=None, **extra):
    return {
        "model_id": model_id,
        "region": region,
        "model_version": version,
        "cadence": _spec(model_id).cadence.value,
        "status": status,
        "message": message,
        "inputs_as_of": extra.get("inputs_as_of", {}),
        "engine_version": "1",
        "built_at": built_at,
    }


def _write_run(store, *records):
    units = {f"{r['model_id']}/{r['region']}": r for r in records}
    store.write_run({"engine_version": "1", "mode": "incremental", "units": units})


def _write_unit(store, model_id, region, timeline, indicators=None):
    if indicators is None:
        indicators = _indicators([])
    store.write_unit(model_id, region, ModelOutput(timeline=timeline, indicators=indicators))


def _lane(start, end, state, scale_value=None, flags=()):
    return {
        "start": start,
        "end": end,
        "state": state,
        "scale_value": scale_value or state,
        "flags": list(flags),
    }


def _series(model_id, region="kr", **query):
    return _call(regimes.get_series(model_id, region, **query))


def _official(region, bear_markets=()):
    """종합의 사후 연표. bear_markets가 None이면 그 회차가 지역 지수를 읽지 못한 것이다(약세장 판정 못함, R57)."""
    events = None if bear_markets is None else list(bear_markets)
    return synthesis.official_spans(recession_spans(region), load_cycles(region), events)


def _prices(days, start=100.0):
    days = pd.DatetimeIndex(days)
    return pd.DataFrame({"date": days, "close": start + 0.123456 * np.arange(len(days))})


def _audit_file(monkeypatch, tmp_path, *records):
    """누수 감사 기록 파일(gate.load_audits의 기본 경로를 바꾼다). records = (모델 id, verdict, date), 버전 1."""
    path = tmp_path / "leak_audits.json"
    audits = [
        {
            "model_id": model_id,
            "model_version": "1",
            "verdict": verdict,
            "audited_commit": "abc1234",
            "date": day,
            "report": "docs/reviews/test.md",
        }
        for model_id, verdict, day in records
    ]
    path.write_text(json.dumps({"audits": audits}))
    monkeypatch.setattr(gate, "DEFAULT_PATH", path)
    _fresh()
    return path


# ---- 보드 ------------------------------------------------------------------------------------------


def test_board_missing_returns_available_false(store):
    body = _call(regimes.get_board("kr"))
    assert set(body) == UNAVAILABLE_KEYS
    assert body["available"] is False and body["reason"] == "missing"
    assert isinstance(body["detail"], str) and body["detail"]


def test_board_ok_shape_matches_contract(store):
    specs = [_spec("dm_bear"), _spec("lt_filter"), _spec("tsmom")]
    timelines = {
        "dm_bear": _timeline(
            [
                _kr_month("realtime", "2024-01", "bear", -2.0),
                _kr_month("realtime", "2024-02", "normal", 3.456),
            ]
        ),
        "lt_filter": _timeline([_kr_day("realtime", "2024-02-28", "bull", -1.5)]),
    }
    run = {
        "engine_version": "1",
        "units": {
            "dm_bear/KR": _record("dm_bear", "KR"),
            "lt_filter/KR": _record("lt_filter", "KR"),
            "tsmom/KR": _record("tsmom", "KR", "input_missing", message="입력 없음"),
        },
    }
    board = synthesis.build_board(
        "KR", specs, run, timelines, {}, built_at="2024-03-01T21:00:00+09:00"
    )
    assert board["summaries"]["market"]["counts"] == {"bull": 2}  # 산출물은 0인 값을 싣지 않는다
    store.write_board("KR", board)

    body = _call(regimes.get_board("kr"))

    assert list(body) == BOARD_KEYS
    assert (body["available"], body["region"]) == (True, "KR")
    assert body["built_at"] == "2024-03-01T21:00:00+09:00" and body["engine_version"] == "1"
    assert list(body["summaries"]) == list(body["scales"]) == ["market"]
    summary = body["summaries"]["market"]
    assert set(summary) == SUMMARY_KEYS
    # counts는 질문 척도의 모든 값을 척도 순서로 싣는다(0 포함) — UI가 counts[level]을 바로 읽는다
    assert summary["counts"] == {"bull": 2, "uncertain": 0, "bear": 0}
    assert list(summary["by_horizon"]) == ["leading", "coincident", "confirming", "market"]
    assert summary["excluded"] == [{"model_id": "tsmom", "reason": "input_missing"}]
    scale = body["scales"]["market"]
    assert set(scale) == SCALE_KEYS and scale == scale_json(Question.MARKET)
    assert all(set(level) == LEVEL_KEYS for level in scale["levels"])
    assert [row["model_id"] for row in body["rows"]] == ["dm_bear", "lt_filter"]
    for row in body["rows"]:
        assert set(row) == ROW_KEYS
        assert set(row["state"]) == STATE_KEYS
        assert set(row["score"]) == SCORE_KEYS
        assert set(row["badge"]) == {"kind", "text_ko"}
    dm = body["rows"][0]
    assert dm["last_change"] == {"decision_date": "2024-02-29T18:00", "from_state": "bear"}
    assert dm["score"]["value"] == 3.46 and dm["decision_date"] == "2024-02-29T18:00"
    # 캐시된 산출물(메모리의 dict)은 고치지 않는다 — 다시 불러도 같고, 캐시의 counts는 0을 싣지 않은 그대로다
    assert _call(regimes.get_board("kr")) == body
    assert regimes._read("read_board", "KR")["summaries"]["market"]["counts"] == {"bull": 2}


# ---- 모델·지역 검증 ------------------------------------------------------------------------------------


def test_model_unknown_id_404(store):
    for call in (
        regimes.get_model("nope", "kr"),
        regimes.get_series("nope", "kr"),
        regimes.get_evaluation("nope", "kr"),
    ):
        with pytest.raises(HTTPException) as err:
            _call(call)
        assert err.value.status_code == 404


def test_region_must_be_kr_or_us(store):
    calls = [
        regimes.get_board("jp"),
        regimes.get_board("KR"),  # 계약: 쿼리는 소문자 kr·us만 받는다
        regimes.get_board(""),
        regimes.get_model("dm_bear", "eu"),
        regimes.get_series("dm_bear", "jp"),
        regimes.get_evaluation("dm_bear", "xx"),
        regimes.get_map("jp", "market"),
    ]
    for call in calls:
        with pytest.raises(HTTPException) as err:
            _call(call)
        assert err.value.status_code == 422
    # 쿼리 값이 틀리면(모드·날짜·질문) 역시 422
    for call in (
        regimes.get_series("dm_bear", "kr", mode="live"),
        regimes.get_series("dm_bear", "kr", from_="20240101"),
        regimes.get_series("dm_bear", "kr", from_="2024-03-01", to="2024-02-01"),
        regimes.get_map("kr", "weather"),
    ):
        with pytest.raises(HTTPException) as err:
            _call(call)
        assert err.value.status_code == 422
    # 명세가 다루지 않는 지역은 200 + unknown_region(insight_phase는 미국 모델)
    for call in (
        regimes.get_model("insight_phase", "kr"),
        regimes.get_series("insight_phase", "kr"),
        regimes.get_evaluation("insight_phase", "kr"),
    ):
        body = _call(call)
        assert set(body) == UNAVAILABLE_KEYS
        assert (body["available"], body["reason"]) == (False, "unknown_region")


# ---- 시계열: 레인 -------------------------------------------------------------------------------------


def _lt_filter_kr(store, built_at="2020-01-08T21:00:00+09:00"):
    # lt_filter 사후 이력은 새 국면을 직전 극값 다음 날부터로 소급한다 — 사후 레인이 실시간보다 하루 일찍 시작한다
    timeline = _timeline(
        [
            _kr_day("realtime", "2020-01-03", "bull", -1.0),
            _kr_day("realtime", "2020-01-06", "bull", -5.0),
            _kr_day("realtime", "2020-01-07", "bear", 2.0),
            _kr_day("realtime", "2020-01-08", "bear", 3.0),
            _kr_day("revised", "2020-01-02", "bull"),
            _kr_day("revised", "2020-01-03", "bull"),
            _kr_day("revised", "2020-01-06", "bear"),
            _kr_day("revised", "2020-01-07", "bear"),
            _kr_day("revised", "2020-01-08", "bear"),
        ]
    )
    _write_unit(store, "lt_filter", "KR", timeline)
    _write_run(store, _record("lt_filter", "KR", built_at=built_at))


def test_series_lanes_keep_own_start(store):
    _lt_filter_kr(store)

    body = _series("lt_filter", mode="revised")

    assert set(body) == SERIES_KEYS
    assert (body["available"], body["mode"], body["revised_same_as_realtime"]) == (
        True,
        "revised",
        False,
    )
    realtime, revised = body["lanes"]["realtime"], body["lanes"]["revised"]
    # 레인은 판정일(KST 날짜)에 놓이고, 한 레인의 끝은 다음 레인의 시작이다. 마지막 레인은 단위 산출물 시각까지
    assert realtime == [
        _lane("2020-01-03", "2020-01-07", "bull"),
        _lane("2020-01-07", "2020-01-08", "bear"),
    ]
    assert revised == [
        _lane("2020-01-02", "2020-01-06", "bull"),
        _lane("2020-01-06", "2020-01-08", "bear"),
    ]
    first_rt, first_rv = (date.fromisoformat(lanes[0]["start"]) for lanes in (realtime, revised))
    assert (first_rt - first_rv).days == 1
    assert all(set(lane) == LANE_KEYS for lane in realtime + revised)
    # 두 레인은 모드와 관계없이 늘 담긴다
    assert _series("lt_filter", mode="realtime")["lanes"] == body["lanes"]


def test_series_revised_same_policy(store):
    timeline = _timeline(
        [
            _kr_month("realtime", "2024-01", "normal", 5.0),
            _kr_month("realtime", "2024-02", "normal", 3.0),
            _kr_month("realtime", "2024-03", "bear", -1.0),
        ]
    )
    _write_unit(store, "dm_bear", "KR", timeline)
    # 단위 산출물 시각은 KST 날짜로 읽는다 — UTC 2024-04-09 15:30 = KST 2024-04-10 00:30
    _write_run(store, _record("dm_bear", "KR", built_at="2024-04-09T15:30:00+00:00"))

    body = _series("dm_bear", mode="revised")

    assert body["available"] is True
    assert (body["mode"], body["revised_same_as_realtime"]) == ("revised", True)
    expected = [
        _lane("2024-01-31", "2024-03-29", "normal", "bull"),
        # 마지막 월간 행: 다음 달 판정 기한(4/30 종가)과 단위 산출물 시각(4/10) 가운데 이른 쪽까지
        _lane("2024-03-29", "2024-04-10", "bear", "bear"),
    ]
    assert body["lanes"] == {"realtime": expected, "revised": expected}
    assert body["vintage_segments"] == [
        {"start": "2024-01-31", "end": "2024-04-10", "quality": "market"}
    ]
    realtime = _series("dm_bear", mode="realtime")
    assert realtime["revised_same_as_realtime"] is True  # 모델의 성질 — 모드와 무관하다
    assert realtime["lanes"] == body["lanes"]


def test_monthly_gap_ends_lane_before_gap(store):
    # 빈 달(2024-03)이 있으면 레인이 끊긴다 — 앞 레인은 빈 달의 판정 기한(3월 마지막 세션 3/29 18:00)에 끝나고
    # 뒤 레인은 4월 판정일에 시작한다. 같은 상태여도 하나로 잇지 않는다(R19·R50)
    timeline = _timeline(
        [
            _kr_month("realtime", "2024-01", "normal", 5.0),
            _kr_month("realtime", "2024-02", "normal", 3.0),
            _kr_month("realtime", "2024-04", "normal", 1.0),
        ]
    )
    _write_unit(store, "dm_bear", "KR", timeline)
    _write_run(store, _record("dm_bear", "KR", built_at="2024-05-10T21:00:00+09:00"))

    lanes = _series("dm_bear")["lanes"]["realtime"]

    assert lanes == [
        _lane("2024-01-31", "2024-03-29", "normal", "bull"),
        _lane("2024-04-30", "2024-05-10", "normal", "bull"),
    ]
    # 일간 상태(R50)와 같은 기한이다 — 2월 판정은 3/29까지 버티고 3/30~4/30은 상태가 없다
    states = synthesis.build_states_daily(
        "KR", [_spec("dm_bear")], {"dm_bear": timeline}, as_of=pd.Timestamp("2024-05-10 21:00")
    )
    held = set(states["date"])
    assert pd.Timestamp("2024-03-29") in held and pd.Timestamp("2024-03-30") not in held
    assert pd.Timestamp("2024-04-30") not in held and pd.Timestamp("2024-05-01") in held


def test_stale_unit_last_lane_and_daily_states_stop_on_the_same_day(store):
    # 갱신이 멈춘 단위(산출물은 1/10에 쓰고 그 뒤 실패): 마지막 레인과 일간 상태가 같은 날(run.json built_at의 KST
    # 날짜)에서 멈춘다 — 두 화면이 낡은 상태를 서로 다르게 이어 칠하지 않는다(설계 §8.3)
    timeline = _timeline(
        [
            _kr_day("realtime", "2020-01-03", "bull", -1.0),
            _kr_day("realtime", "2020-01-08", "bear", 2.0),
        ]
    )
    _write_unit(store, "lt_filter", "KR", timeline)
    record = _record(
        "lt_filter", "KR", "failed", message="갱신 실패", built_at="2020-01-10T21:00:00+09:00"
    )
    _write_run(store, record)

    lanes = _series("lt_filter")["lanes"]["realtime"]
    states = synthesis.build_states_daily(
        "KR",
        [_spec("lt_filter")],
        {"lt_filter": timeline},
        as_of=pd.Timestamp("2020-03-02 21:00"),
        run={"engine_version": "1", "units": {"lt_filter/KR": record}},
    )

    assert lanes[-1] == _lane("2020-01-08", "2020-01-10", "bear")
    assert states["date"].max() == pd.Timestamp(lanes[-1]["end"])


def test_lane_flags_split_on_comma_and_break_lanes(store):
    # flags는 쉼표로 이은 토큰 목록이다(R13) — 레인은 상태와 flags가 같은 행끼리 잇는다
    timeline = _timeline(
        [
            _kr_month("realtime", "2024-04", "bull", flags="window_lag_8m"),
            _kr_month("realtime", "2024-05", "bull", flags="window_lag_8m"),
            _kr_month("revised", "2024-01", "bull"),
            _kr_month("revised", "2024-02", "bull", flags="peak"),
            _kr_month("revised", "2024-03", "bear"),
            _kr_month("revised", "2024-04", "bear", flags="unconfirmed"),
            _kr_month("revised", "2024-05", "bear", flags="trough,unconfirmed"),
        ]
    )
    _write_unit(store, "ps_dating", "KR", timeline)
    _write_run(store, _record("ps_dating", "KR", built_at="2024-06-05T21:00:00+09:00"))

    lanes = _series("ps_dating")["lanes"]

    assert lanes["realtime"] == [_lane("2024-04-30", "2024-06-05", "bull", flags=["window_lag_8m"])]
    assert lanes["revised"] == [
        _lane("2024-01-31", "2024-02-29", "bull"),
        _lane("2024-02-29", "2024-03-29", "bull", flags=["peak"]),
        _lane("2024-03-29", "2024-04-30", "bear"),
        _lane("2024-04-30", "2024-05-31", "bear", flags=["unconfirmed"]),
        _lane("2024-05-31", "2024-06-05", "bear", flags=["trough", "unconfirmed"]),
    ]


def test_refit_tokens_neither_break_lanes_nor_show(store):
    # key=value 기록 토큰(jpm_hmm의 refit=YYYY-MM-DD)은 레인을 끊지도 Lane.flags에 실리지도 않는다(R56).
    # 레인은 달마다 바뀌는 재추정 날짜가 아니라 상태를 따른다(1~3월 일간, 3/15에 down으로 바뀐다)
    days = pd.bdate_range("2024-01-02", "2024-03-29")
    refit = np.where(
        days < "2024-02-01",
        "refit=2024-01-02",
        np.where(days < "2024-03-01", "refit=2024-02-01", "refit=2024-03-01"),
    )
    flip = pd.Timestamp("2024-03-15")
    rows = [
        _kr_day("realtime", day.strftime("%Y-%m-%d"), "up" if day < flip else "down", flags=token)
        for day, token in zip(days, refit)
    ]
    _write_unit(store, "jpm_hmm", "KR", _timeline(rows))
    kr = _record("jpm_hmm", "KR", built_at="2024-03-29T21:00:00+09:00")
    _write_run(store, kr)

    assert _series("jpm_hmm")["lanes"]["realtime"] == [
        _lane("2024-01-02", "2024-03-15", "up", "bull"),
        _lane("2024-03-15", "2024-03-29", "down", "bear"),
    ]

    # 토큰마다 뺀다 — 기록 토큰 옆의 다른 토큰은 남아 레인을 나눈다(합성 행, 토큰 순서와 무관)
    tail = [
        _kr_day("realtime", day, "up", flags=token)
        for day, token in (
            ("2024-01-02", "refit=2024-01-02"),
            ("2024-01-03", "refit=2024-01-02"),
            ("2024-01-04", "refit=2024-01-02,unconfirmed"),
            ("2024-01-05", "unconfirmed,refit=2024-01-02"),
        )
    ]
    _write_unit(store, "jpm_hmm", "US", _timeline(tail))
    _write_run(store, kr, _record("jpm_hmm", "US", built_at="2024-01-05T21:00:00+09:00"))
    _fresh()
    assert _series("jpm_hmm", region="us")["lanes"]["realtime"] == [
        _lane("2024-01-02", "2024-01-04", "up", "bull"),
        _lane("2024-01-04", "2024-01-05", "up", "bull", flags=["unconfirmed"]),
    ]


def test_vintage_segments_follow_quality_runs(store):
    # 시점 품질이 바뀌는 곳에서 구간을 나눈다(UI는 lag_rule 구간을 빗금으로 칠한다). 레인과 같은 시작·끝을 쓴다
    rows = [
        _kr_month("realtime", "2024-01", "up", 1.0),
        _kr_month("realtime", "2024-02", "up", 2.0),
        _kr_month("realtime", "2024-03", "down", -1.0),
        _kr_month("realtime", "2024-04", "down", -2.0),
    ]
    for row in rows[:2]:
        row["vintage_quality"] = "lag_rule"
    _write_unit(store, "tsmom", "KR", _timeline(rows))
    _write_run(store, _record("tsmom", "KR", built_at="2024-05-02T21:00:00+09:00"))

    body = _series("tsmom")

    assert body["vintage_segments"] == [
        {"start": "2024-01-31", "end": "2024-03-29", "quality": "lag_rule"},
        {"start": "2024-03-29", "end": "2024-05-02", "quality": "market"},
    ]
    assert body["lanes"]["realtime"] == [
        _lane("2024-01-31", "2024-03-29", "up", "bull"),
        _lane("2024-03-29", "2024-05-02", "down", "bear"),
    ]
    # 창과 겹치는 구간만(자르지 않는다)
    assert _series("tsmom", from_="2024-04-01")["vintage_segments"] == [
        {"start": "2024-03-29", "end": "2024-05-02", "quality": "market"}
    ]


def test_series_window_keeps_whole_lanes_and_clips_points(store):
    _lt_filter_kr(store)
    store.write_prices("KR", _prices(pd.bdate_range("2020-01-02", "2020-01-08")))

    body = _series("lt_filter", from_="2020-01-07", to="2020-01-07")

    # 창과 겹치는 레인만, 레인은 자르지 않는다(UI가 창으로 자른다). 점은 창 안의 날짜만
    assert body["lanes"]["realtime"] == [
        _lane("2020-01-03", "2020-01-07", "bull"),
        _lane("2020-01-07", "2020-01-08", "bear"),
    ]
    assert body["lanes"]["revised"] == [_lane("2020-01-06", "2020-01-08", "bear")]
    assert body["price"]["points"] == [["2020-01-07", 100.3704]]  # 넷째 영업일 100 + 3 × 0.123456


# ---- 시계열: 다운샘플·지표·임계 -----------------------------------------------------------------------------


def test_series_downsamples_over_five_years(store):
    days = pd.bdate_range("2014-01-06", "2020-12-31")  # 7년 일간
    switch = pd.Timestamp("2017-06-30")
    rows = [
        _kr_day("realtime", day.strftime("%Y-%m-%d"), "bull" if day < switch else "bear")
        for day in days
    ]
    drawdown = -np.linspace(0.0, 30.0, len(days)) - 0.000049
    indicators = _indicators(
        [(day, "realtime", "drawdown_pct", value) for day, value in zip(days, drawdown)]
        + [(day, "realtime", "drawdown_threshold", -15.0) for day in days]
    )
    _write_unit(store, "lt_filter", "KR", _timeline(rows), indicators)
    _write_run(store, _record("lt_filter", "KR", built_at="2020-12-31T21:00:00+09:00"))
    prices = _prices(days)
    store.write_prices("KR", prices)

    body = _series("lt_filter")

    assert body["downsampled"] == "weekly"
    # 주(W-FRI)마다 그 주 마지막 관측의 날짜와 값 하나 — 7년이면 365개
    closes = pd.Series(prices["close"].to_numpy(), index=days)
    weekly = closes.groupby(days.to_period("W-FRI")).tail(1)
    assert len(weekly) <= 365
    assert body["price"]["points"] == [
        [day.strftime("%Y-%m-%d"), round(value, 4)] for day, value in weekly.items()
    ]
    assert body["price"]["name_ko"] == "KOSPI" and body["price"]["available"] is True
    [drawdown_panel] = body["indicators"]  # 임계 상수 계열은 패널이 아니라 thresholds로 보인다
    assert drawdown_panel["id"] == "drawdown_pct"
    assert [point[0] for point in drawdown_panel["points"]] == [
        point[0] for point in body["price"]["points"]
    ]
    last = drawdown_panel["points"][-1]
    assert last == ["2020-12-31", round(float(drawdown[-1]), 4)]  # 지표는 4자리
    # 레인은 구간 압축이라 줄이지 않는다
    assert body["lanes"]["realtime"] == [
        _lane("2014-01-06", "2017-06-30", "bull"),
        _lane("2017-06-30", "2020-12-31", "bear"),
    ]

    # 돌려주는 점이 꼭 5년이면 일간, 하루라도 넘으면 주간이다
    exact = _series("lt_filter", from_="2015-12-31")
    assert exact["downsampled"] == "daily"
    window = days[days >= pd.Timestamp("2015-12-31")]
    assert [point[0] for point in exact["price"]["points"]] == list(window.strftime("%Y-%m-%d"))
    assert _series("lt_filter", from_="2015-12-30")["downsampled"] == "weekly"


def test_series_thresholds_follow_the_layout_table(store):
    # dm_bear: ScoreDef 임계 "기준" 0 → 누적수익 패널. 상수 계열 threshold는 패널로 보이지 않는다
    dm = _timeline([_kr_month("realtime", "2024-01", "normal", 5.0)])
    dm_indicators = _indicators(
        [
            ("2024-01-31", "realtime", "cum_return_24m", 5.0),
            ("2024-01-31", "realtime", "threshold", 0.0),
        ]
    )
    _write_unit(store, "dm_bear", "KR", dm, dm_indicators)
    # lt_filter: 약세 전환 −15 → 낙폭, 강세 전환 +20 → 상승폭
    lt = _timeline([_kr_day("realtime", "2024-01-02", "bull", -1.0)])
    lt_indicators = _indicators(
        [
            ("2024-01-02", "realtime", name, value)
            for name, value in (
                ("running_peak", 110.0),
                ("running_trough", 90.0),
                ("drawdown_pct", -1.0),
                ("rise_pct", 22.0),
                ("drawdown_threshold", -15.0),
                ("rise_threshold", 20.0),
            )
        ]
    )
    _write_unit(store, "lt_filter", "KR", lt, lt_indicators)
    # insight_gauge: 35·65 경계는 게이지 점수(timeline score)에 긋는다 — 점수를 지표 "score"로 싣는다
    gauge = _timeline(
        [
            _row("realtime", "2024-01-02 07:00", "2024-01-02", "low", 30.04, quality="lag_rule"),
            _row(
                "realtime", "2024-01-03 07:00", "2024-01-03", "neutral", 50.07, quality="lag_rule"
            ),
            _row("realtime", "2024-01-04 07:00", "2024-01-04", "high", 70.0, quality="lag_rule"),
            _row("revised", "2024-01-02 07:00", "2024-01-02", "low", 20.0, quality="lag_rule"),
            _row("revised", "2024-01-03 07:00", "2024-01-03", "neutral", 40.0, quality="lag_rule"),
            _row("revised", "2024-01-04 07:00", "2024-01-04", "high", 66.66, quality="lag_rule"),
        ]
    )
    components = ("t10y2y_score", "hy_rel_score", "vix_score", "unrate_gap_score")
    gauge_indicators = _indicators(
        [
            (day, "realtime", name, 50.0)
            for name in components
            for day in ("2024-01-02", "2024-01-03", "2024-01-04")
        ]
    )
    _write_unit(store, "insight_gauge", "US", gauge, gauge_indicators)
    built = "2024-02-01T21:00:00+09:00"
    _write_run(
        store,
        _record("dm_bear", "KR", built_at=built),
        _record("lt_filter", "KR", built_at=built),
        _record("insight_gauge", "US", built_at=built),
    )

    dm_body = _series("dm_bear")
    assert dm_body["thresholds"] == [
        {"indicator": "cum_return_24m", "label_ko": "기준", "value": 0.0}
    ]
    assert [(i["id"], i["name_ko"], i["unit"]) for i in dm_body["indicators"]] == [
        ("cum_return_24m", "과거 24개월 누적수익", "%")
    ]

    lt_body = _series("lt_filter")
    assert lt_body["thresholds"] == [
        {"indicator": "drawdown_pct", "label_ko": "약세 전환", "value": -15.0},
        {"indicator": "rise_pct", "label_ko": "강세 전환", "value": 20.0},
    ]
    assert [i["id"] for i in lt_body["indicators"]] == [
        "running_peak",
        "running_trough",
        "drawdown_pct",
        "rise_pct",
    ]

    gauge_body = _series("insight_gauge", region="us")
    assert gauge_body["thresholds"] == [
        {"indicator": "score", "label_ko": "낮음·중립 경계", "value": 35.0},
        {"indicator": "score", "label_ko": "중립·높음 경계", "value": 65.0},
    ]
    score = gauge_body["indicators"][0]
    gauge_spec = _spec("insight_gauge")
    assert (score["id"], score["name_ko"], score["unit"]) == (
        "score",
        gauge_spec.score.name_ko,
        "점",
    )
    # 점수는 명세 decimals(1자리)로, 판정일(KST 날짜)에 놓는다
    assert score["points"] == [["2024-01-02", 30.0], ["2024-01-03", 50.1], ["2024-01-04", 70.0]]
    assert [i["id"] for i in gauge_body["indicators"][1:]] == list(components)
    revised = _series("insight_gauge", region="us", mode="revised")
    assert revised["indicators"][0]["points"] == [
        ["2024-01-02", 20.0],
        ["2024-01-03", 40.0],
        ["2024-01-04", 66.7],
    ]
    # 시점 품질 구간 — 이 게이지는 모든 행이 lag_rule이다(UI가 빗금으로 칠한다)
    assert gauge_body["vintage_segments"] == [
        {"start": "2024-01-02", "end": "2024-02-01", "quality": "lag_rule"}
    ]


def test_layouts_cover_every_registered_model():
    # 임계 → 지표 대응은 모델마다 명시한 표로만 정한다(추측하지 않는다). 표가 등록 모델·명세와 어긋나면 실패한다
    for model in registry.all_models():
        spec = model.spec
        layout = api_view.LAYOUTS[spec.id]
        labels = [label for label, _ in spec.score.thresholds] if spec.score else []
        assert list(layout.thresholds) == labels, spec.id
        for target in layout.thresholds.values():
            assert target == api_view.SCORE or target in layout.indicators, (spec.id, target)
        # 표의 지표·상수 계열은 그 모델이 실제로 내는 지표 이름과 같다(가드 케이스 합성 입력으로 한 번 계산)
        case = GUARD_CASES[spec.id]
        region = case.regions[0]
        ctx = ComputeContext(region=region, prior=None, deadline=None, clock=lambda: 0.0)
        emitted = set(model.compute(case.build_inputs(region), ctx).indicators["indicator"])
        assert emitted == set(layout.indicators) | set(layout.constants), spec.id
        assert not set(layout.indicators) & set(layout.constants), spec.id
        assert all(name and unit is not None for name, unit in layout.indicators.values())


def test_series_indicators_follow_mode(store):
    # ps_dating: 실시간 지표 log_level, 사후 지표 turning_point — 사후 지표는 사후 모드에서만 보인다
    timeline = _timeline(
        [
            _kr_month("realtime", "2024-01", "bull", flags="window_lag_8m"),
            _kr_month("revised", "2024-01", "bull", flags="peak"),
        ]
    )
    indicators = _indicators(
        [
            ("2024-01-31", "realtime", "log_level", 7.123456789),
            ("2024-02-29", "realtime", "log_level", 7.2),
            ("2024-01-31", "revised", "turning_point", 7.123456789),
        ]
    )
    _write_unit(store, "ps_dating", "KR", timeline, indicators)
    _write_run(store, _record("ps_dating", "KR", built_at="2024-03-05T21:00:00+09:00"))

    realtime = _series("ps_dating")["indicators"]
    revised = _series("ps_dating", mode="revised")["indicators"]

    assert [(i["id"], i["points"]) for i in realtime] == [
        ("log_level", [["2024-01-31", 7.1235], ["2024-02-29", 7.2]])
    ]
    assert [i["id"] for i in revised] == ["log_level", "turning_point"]
    assert revised[1]["points"] == [["2024-01-31", 7.1235]]
    assert _series("ps_dating")["thresholds"] == []  # 점수 없는 모델


# ---- 시계열: 가격·공식 연표·사용할 수 없는 단위 --------------------------------------------------------------


def test_bear_markets_flag_comes_from_the_map_not_the_prices_file(store):
    # bear_markets_available은 종합이 지도 음영에 쓴 값이다(R57) — 지수 종가 파일이 있는지로 짐작하지 않는다.
    # 시계열의 official과 지도가 같은 값을 보인다
    timeline = _timeline([_kr_month("realtime", "2024-01", "normal", 5.0)])
    _write_unit(store, "dm_bear", "KR", timeline)
    _write_run(store, _record("dm_bear", "KR", built_at="2024-02-05T21:00:00+09:00"))
    specs = [_spec("dm_bear")]
    states = synthesis.build_states_daily(
        "KR", specs, {"dm_bear": timeline}, as_of=pd.Timestamp("2024-02-05")
    )

    def synthesise(official):
        store.write_map("KR", synthesis.build_map("KR", states, specs, official))
        _fresh()

    def bear_flags():
        official = _series("dm_bear")["official"]
        shading = _call(regimes.get_map("kr", "market"))["shading"]
        return (
            (official["bear_markets"], official["bear_markets_available"]),
            (shading["bear_markets"], shading["bear_markets_available"]),
        )

    # 지도가 아직 없으면: 침체는 코드에 든 기준 연표, 약세장은 판정 못함
    assert _series("dm_bear")["official"] == _official("KR", None)

    # 지역 지수를 읽지 못한 회차: 약세장 판정 못함 — 지수 종가 파일도 없다(R8: 빈 점과 그 사실)
    synthesise(_official("KR", None))
    body = _series("dm_bear")
    assert body["price"] == {"name_ko": "KOSPI", "points": [], "available": False}
    assert body["official"]["recessions"] == _official("KR")["recessions"]
    assert all(set(span) == SPAN_KEYS for span in body["official"]["recessions"])
    assert bear_flags() == (([], False), ([], False))

    # 지수를 읽은 회차: 약세장이 없어도([]) 판정했다(True) — 종가 파일이 아직 없어도 지도의 값을 따른다
    synthesise(_official("KR"))
    assert bear_flags() == (([], True), ([], True))
    store.write_prices("KR", _prices(["2024-01-30", "2024-01-31"]))
    _fresh()
    assert _series("dm_bear")["price"] == {
        "name_ko": "KOSPI",
        "points": [["2024-01-30", 100.0], ["2024-01-31", 100.1235]],
        "available": True,
    }
    assert bear_flags() == (([], True), ([], True))

    # 좋은 회차 뒤 지수를 못 읽은 회차(InputMissing): 빌더는 종가 파일을 다시 쓰지 않아 이전 파일이 남지만, 지도는
    # 약세장을 판정하지 못했다고 쓴다 — 남은 종가 파일로 "판정함"이 되지 않는다
    synthesise(_official("KR", None))
    assert store.read_prices("KR") is not None
    assert bear_flags() == (([], False), ([], False))
    assert _series("dm_bear")["price"]["available"] is True  # 가격 선은 남은 종가 파일 그대로(R8)

    # 약세장이 있으면 지도 음영 그대로 쓴다(사후 연표 전체, 창으로 자르지 않는다)
    bears = _official("KR", [(P("2008-05"), P("2009-05")), (P("2021-07"), None)])
    synthesise(bears)
    official = _series("dm_bear", from_="2024-01-01")["official"]
    assert (official["bear_markets"], official["bear_markets_available"]) == (
        bears["bear_markets"],
        True,
    )
    assert official["bear_markets"][1] == {
        "start": "2021-07",
        "end": None,
        "announced_start": None,
        "announced_end": None,
    }

    # 값이 없는 옛 지도(R57 전 산출물)는 판정 못함으로 본다 — 두 응답 모두 키를 싣는다
    old = synthesis.build_map("KR", states, specs, bears)
    for entry in old.values():
        del entry["shading"]["bear_markets_available"]
    store.write_map("KR", old)
    _fresh()
    assert bear_flags() == ((bears["bear_markets"], False), (bears["bear_markets"], False))


def test_series_rebuild_pending_returns_available_false_with_reason(store):
    _write_unit(store, "lt_filter", "KR", _timeline([_kr_day("realtime", "2020-01-03", "bull")]))
    message = "모델 버전 0 → 1 — 재구축 대기"
    _write_run(store, _record("lt_filter", "KR", "rebuild_pending", version="0", message=message))

    body = _series("lt_filter")

    assert set(body) == UNAVAILABLE_KEYS
    assert (body["available"], body["reason"]) == (False, "rebuild_pending")
    assert message in body["detail"]
    evaluation = _call(regimes.get_evaluation("lt_filter", "kr"))
    assert (evaluation["available"], evaluation["reason"]) == (False, "rebuild_pending")
    # 상세는 명세와 단위 상태를 늘 보인다(현재 판정이 없을 뿐)
    detail = _call(regimes.get_model("lt_filter", "kr"))
    assert detail["available"] is True
    assert (detail["unit_status"], detail["unit_message"]) == ("rebuild_pending", message)


def test_series_reason_follows_unit_status_and_version(store):
    old = _timeline([_kr_day("realtime", "2020-01-03", "bull")])
    current = _timeline([_row("realtime", "2020-01-31 18:00", "2020-01", "normal", 1.0)])
    _write_unit(
        store, "lt_filter", "KR", old
    )  # 옛 버전 산출물 — 기록은 아직 ok(배포 직후, 다음 회차 전)
    _write_unit(store, "dm_bear", "KR", current)  # 갱신에 실패했지만 지금 버전 산출물
    _write_run(
        store,
        _record("lt_filter", "KR", version="0"),
        _record("dm_bear", "KR", "failed", message="ValueError: 깨진 입력"),
        _record("dm_bear", "US", "input_missing", message="InputMissing: '^GSPC'"),
        _record("tsmom", "KR", "checkpoint", message="체크포인트: 누적 모수 3개 저장"),
    )

    stale = _series("lt_filter")
    assert (stale["available"], stale["reason"]) == (False, "rebuild_pending")
    assert "0" in stale["detail"] and "1" in stale["detail"]
    # 지금 버전 산출물이면 갱신에 실패한 단위라도 직전 이력을 보인다(보드처럼 — 상태는 상세의 unit_status)
    assert _series("dm_bear")["available"] is True
    missing = _series("dm_bear", region="us")
    assert (missing["reason"], "InputMissing" in missing["detail"]) == ("input_missing", True)
    assert _series("tsmom")["reason"] == "rebuild_pending"  # 재계산 중(체크포인트)
    assert _series("cgh_state")["reason"] == "rebuild_pending"  # run.json에 기록이 없는 단위
    _fresh()
    store.write_run({"engine_version": "1", "units": {}})
    assert _series("cgh_state")["reason"] == "rebuild_pending"
    # 지금 명세에 없는 상태가 저장된 이력(상태 이름을 바꾼 뒤 재구축 전)은 보이지 않는다 — 보드가 행을 빼는 것과 같다
    _write_unit(store, "dm_bear", "KR", current.assign(state="sideways"))
    _write_run(store, _record("dm_bear", "KR"))
    _fresh()
    renamed = _series("dm_bear")
    assert (renamed["reason"], "sideways" in renamed["detail"]) == ("rebuild_pending", True)


def test_series_without_run_json_is_missing(store):
    body = _series("lt_filter")
    assert (body["available"], body["reason"]) == (False, "missing")


# ---- 카탈로그·상세·평가·지도 ----------------------------------------------------------------------------


def test_catalog_includes_unimplemented_groups(store):
    timeline = _timeline([_kr_month("realtime", "2024-01", "bear", -3.0)])
    run = {
        "engine_version": "1",
        "units": {
            "dm_bear/KR": _record("dm_bear", "KR"),
            "lt_filter/US": _record("lt_filter", "US", "input_missing", message="없음"),
        },
    }
    _write_run(store, *run["units"].values())
    board = synthesis.build_board(
        "KR", [_spec("dm_bear")], run, {"dm_bear": timeline}, {}, built_at="2024-02-01T21:00"
    )
    store.write_board("KR", board)

    body = _call(regimes.get_catalog())

    assert set(body) == CATALOG_KEYS and body["available"] is True
    catalog = load_unimplemented()
    assert body["not_implemented"] == catalog["not_implemented"]
    assert body["secondary_only"] == catalog["secondary_only"]
    assert {row["group"] for row in body["not_implemented"]} == {
        "규칙 미공개",
        "모형 없음",
        "입력 전용·유료",
    }
    assert (len(body["not_implemented"]), len(body["secondary_only"])) == (41, 5)
    specs = {model.spec.id: model.spec for model in registry.all_models()}
    ids = [entry["spec"]["id"] for entry in body["implemented"]]
    assert sorted(ids) == sorted(specs)
    order = [q.value for q in Question]
    assert ids == sorted(ids, key=lambda i: (order.index(specs[i].question.value), i))
    entries = {entry["spec"]["id"]: entry for entry in body["implemented"]}
    for model_id, entry in entries.items():
        assert entry["spec"] == specs[model_id].to_json()
        assert [r["region"] for r in entry["regions"]] == list(specs[model_id].regions)
        assert all(set(r) == CATALOG_REGION_KEYS for r in entry["regions"])
    dm_kr, dm_us = entries["dm_bear"]["regions"]
    assert dm_kr == {
        "region": "KR",
        "unit_status": "ok",
        "state": board["rows"][0]["state"],
        "decision_date": "2024-01-31T18:00",
    }
    assert dm_us == {
        "region": "US",
        "unit_status": "rebuild_pending",  # 기록 없음
        "state": None,
        "decision_date": None,
    }
    assert entries["lt_filter"]["regions"][1]["unit_status"] == "input_missing"


def test_model_detail_reads_spec_status_board_and_evaluation(store):
    timeline = _timeline(
        [
            _kr_month("realtime", "2024-01", "normal", 5.0),
            _kr_month("realtime", "2024-02", "bear", -1.0),
        ]
    )
    record = _record(
        "dm_bear", "KR", inputs_as_of={"kospi_daily": "2024-02-29"}, built_at="2024-03-01T21:00"
    )
    run = {"engine_version": "1", "units": {"dm_bear/KR": record}}
    _write_run(store, record)
    evaluation = _evaluation("dm_bear", "KR")
    store.write_evaluation("dm_bear", "KR", evaluation)
    board = synthesis.build_board(
        "KR", [_spec("dm_bear")], run, {"dm_bear": timeline}, {"dm_bear": evaluation}
    )
    store.write_board("KR", board)

    body = _call(regimes.get_model("dm_bear", "kr"))

    assert set(body) == DETAIL_KEYS
    assert body["spec"] == _spec("dm_bear").to_json()
    assert (body["available"], body["region"], body["unit_status"]) == (True, "KR", "ok")
    assert body["unit_message"] is None
    assert body["inputs_as_of"] == {"kospi_daily": "2024-02-29"}
    assert body["current"] == board["rows"][0]
    assert body["current"]["badge"]["kind"] == "unmeasured"
    assert body["evaluation_summary"] == {
        "e1": evaluation["e1"],
        "e3_badge": board["rows"][0]["badge"],
    }

    # 기록·보드·평가가 없는 지역(미국): 명세는 보이고 현재 판정·평가 요약은 없다
    us = _call(regimes.get_model("dm_bear", "us"))
    assert (us["available"], us["unit_status"], us["current"]) == (True, "rebuild_pending", None)
    assert isinstance(us["unit_message"], str) and us["unit_message"]
    assert us["inputs_as_of"] == {}
    assert us["evaluation_summary"] == {"e1": None, "e3_badge": NO_RECORD}
    # 단위 산출물과 버전이 다른 평가(평가가 timeline보다 늦을 수 있다)는 요약에 쓰지 않는다
    store.write_evaluation("dm_bear", "KR", _evaluation("dm_bear", "KR", version="0"))
    _fresh()
    assert _call(regimes.get_model("dm_bear", "kr"))["evaluation_summary"]["e1"] is None


def _evaluation(model_id, region, version="1"):
    """Task 14 EvaluationJson 모양(키 순서 그대로) — e2 칸에는 반올림 전 수익률(%)을 둔다."""
    cell = {
        "mean": 1.234567,
        "median": -0.5,
        "hit_rate": 57.142857142857146,
        "std": 4.98765,
        "diff_vs_all": 0.123456,
        "ci90": [-2.345678, 3.456789],
        "n_obs": 7,
        "n_episodes": 3,
        "insufficient": False,
    }
    return {
        "protocol": "ADR-0041",
        "protocol_version": 1,
        "model_id": model_id,
        "region": region,
        "model_version": version,
        "variant": None,
        "computed_at": "2024-03-02T10:00:00+09:00",
        "guard": {"status": "unmeasured", "reason": "leak_audit_pending"},
        "sample": {"start": "2024-01", "end": "2024-02", "n_decisions": 2, "quality_segments": []},
        "counts": {"models": 1, "regions": 1, "variants": 1},
        "e1": {
            "time_share": {"normal": 50.0, "bear": 50.0},
            "mean_duration": {"normal": 1.0, "bear": 1.0},
            "duration_unit": "months",
            "transitions_per_year": 6.0,
            "transition_matrix": {
                "normal": {"normal": 0.0, "bear": 1.0},
                "bear": {"normal": None, "bear": None},
            },
            "rcm": None,
            "n": 2,
            "start": "2024-01",
            "end": "2024-02",
            "note": None,
        },
        "e2": {
            "status": "measured",
            "asset": "kospi_daily",
            "normal": {"21": dict(cell), "63": dict(cell)},
            "bear": {"21": dict(cell, ci90=None, std=None), "63": dict(cell)},
            "all": {"21": dict(cell, diff_vs_all=None), "63": dict(cell)},
            "entry_rule": "next_session_close",
            "price_kind": "price_index",
            "note": None,
        },
        "e3": {"status": "unmeasured", "reason": "leak_audit_pending"},
        "lag_rule": {
            "e1": {"n": 0},
            "e2": {"status": "measured", "x": {"21": dict(cell)}},
            "e3": None,
        },
        "e6": [
            {
                "target_id": None,
                "status": "no_target",
                "computed": None,
                "expected": None,
                "tolerance_ko": None,
                "note": None,
            }
        ],
    }


def test_evaluation_served_as_is_with_returns_rounded(store, monkeypatch, tmp_path):
    evaluation = _evaluation("dm_bear", "KR")
    store.write_evaluation("dm_bear", "KR", evaluation)
    _write_run(store, _record("dm_bear", "KR"))
    _audit_file(
        monkeypatch, tmp_path, ("dm_bear", "pass", "2026-12-01")
    )  # 측정값은 감사 pass 뒤에만 보인다

    body = _call(regimes.get_evaluation("dm_bear", "kr"))

    assert list(body) == ["available", *evaluation]
    assert body["available"] is True
    for key in evaluation:
        if key not in ("e2", "lag_rule"):
            assert body[key] == evaluation[key], key
    rounded = body["e2"]["normal"]["21"]
    # 수익률(%)만 2자리 — 확률·표본 수는 그대로다. 기간 키는 문자열 그대로
    assert rounded == {
        "mean": 1.23,
        "median": -0.5,
        "hit_rate": 57.142857142857146,
        "std": 4.99,
        "diff_vs_all": 0.12,
        "ci90": [-2.35, 3.46],
        "n_obs": 7,
        "n_episodes": 3,
        "insufficient": False,
    }
    assert list(body["e2"]["bear"]) == ["21", "63"]
    assert (body["e2"]["bear"]["21"]["ci90"], body["e2"]["bear"]["21"]["std"]) == (None, None)
    assert body["e2"]["all"]["21"]["diff_vs_all"] is None
    assert body["e2"]["entry_rule"] == "next_session_close"
    assert body["lag_rule"]["e2"]["x"]["21"]["mean"] == 1.23
    assert body["lag_rule"]["e1"] == evaluation["lag_rule"]["e1"]
    # 캐시된 산출물(메모리의 dict)은 고치지 않는다
    cached = regimes._read("read_evaluation", "dm_bear", "KR")
    assert cached["e2"]["normal"]["21"]["mean"] == 1.234567
    assert cached["lag_rule"]["e2"]["x"]["21"]["mean"] == 1.234567
    assert _call(regimes.get_evaluation("dm_bear", "kr")) == body

    # 관문 전 e2(unmeasured)·null은 그대로다(insight_* — 배지 근거 없음)
    for e2 in ({"status": "unmeasured", "reason": "leak_audit_pending"}, None):
        store.write_evaluation(
            "insight_gauge", "US", dict(_evaluation("insight_gauge", "US"), e2=e2)
        )
        _write_run(store, _record("dm_bear", "KR"), _record("insight_gauge", "US"))
        _fresh()
        assert _call(regimes.get_evaluation("insight_gauge", "us"))["e2"] == e2


def test_evaluation_missing_or_other_version(store):
    _write_run(
        store, _record("dm_bear", "KR"), _record("dm_bear", "US", "input_missing", message="없음")
    )
    missing = _call(regimes.get_evaluation("dm_bear", "kr"))
    assert (missing["available"], missing["reason"]) == (False, "missing")
    assert _call(regimes.get_evaluation("dm_bear", "us"))["reason"] == "input_missing"
    store.write_evaluation("dm_bear", "KR", _evaluation("dm_bear", "KR", version="0"))
    _fresh()
    stale = _call(regimes.get_evaluation("dm_bear", "kr"))
    assert (stale["available"], stale["reason"]) == (False, "rebuild_pending")


# ---- 누수 감사 관문의 표시(ADR-0041 E0.6 "계산·표시", R59) ---------------------------------------------

UNMEASURED_E = {"status": "unmeasured", "reason": "leak_audit_pending"}
UNMEASURED_BADGE = {"kind": "unmeasured", "text_ko": "누수 감사 전 — 미측정"}
MEASURED_E3 = {
    "status": "measured",
    "n_events": 2,
    "caught": 1,
    "missed": 1,
    "false_alarms": 0,
    "mean_delay": 1.0,
    "start": "2000-01",
    "end": "2024-02",
    "n_episodes": 3,
}


def _measured_evaluation(model_id, region):
    """감사 pass 뒤에 계산한 evaluation.json — 관문·E2·E3·lag_rule·E6(기술·수익형)이 모두 측정값이다."""
    base = _evaluation(model_id, region)
    return {
        **base,
        "guard": {"status": "measured", "reason": None},
        "e3": dict(MEASURED_E3),
        "lag_rule": {"e1": {"n": 3}, "e2": base["e2"], "e3": dict(MEASURED_E3)},
        "e6": [
            {
                "target_id": "ghm2023_shares",
                "status": "qualitative",
                "computed": {"bull_pct": 50.1},
                "expected": {"bull_pct": 48.3},
                "tolerance_ko": "정성 일치",
                "note": "기술 목표",
            },
            {
                "target_id": "ghm2023_sharpe",
                "status": "qualitative",
                "computed": {"market_sharpe": 0.4, "med_sharpe": 0.6},
                "expected": {"market_sharpe": 0.38, "med_sharpe": 0.51},
                "tolerance_ko": "정성 일치",
                "note": "원문 방식(같은 종가 진입, 실행 불가)",
            },
        ],
    }


def test_evaluation_hides_measured_values_after_a_later_fail_audit(store, monkeypatch, tmp_path):
    # 계산 때 pass였어도 같은 (id, 버전)의 가장 최근 감사가 fail이면, 다음 토요일 평가가 돌기 전에도 저장된 측정값을
    # 보이지 않는다 — 관문·E2·E3(머리와 lag_rule 블록)·수익형 E6. E1과 기술 목표는 수익형이 아니라 그대로다
    evaluation = _measured_evaluation("ghm_cycle", "US")
    store.write_evaluation("ghm_cycle", "US", evaluation)
    _write_run(store, _record("ghm_cycle", "US"))
    _audit_file(monkeypatch, tmp_path, ("ghm_cycle", "pass", "2026-12-01"))
    passed = _call(regimes.get_evaluation("ghm_cycle", "us"))
    assert passed["guard"] == evaluation["guard"] and passed["e3"] == evaluation["e3"]
    assert passed["e6"] == evaluation["e6"]

    _audit_file(
        monkeypatch,
        tmp_path,
        ("ghm_cycle", "pass", "2026-12-01"),
        ("ghm_cycle", "fail", "2026-12-03"),
    )
    body = _call(regimes.get_evaluation("ghm_cycle", "us"))

    assert list(body) == ["available", *evaluation]
    assert body["guard"] == UNMEASURED_E
    assert body["e2"] == body["e3"] == UNMEASURED_E
    assert body["lag_rule"] == {"e1": {"n": 3}, "e2": UNMEASURED_E, "e3": UNMEASURED_E}
    assert body["e1"] == evaluation["e1"] and body["sample"] == evaluation["sample"]
    shares, sharpe = body["e6"]
    assert shares == evaluation["e6"][0]
    assert sharpe == {
        **evaluation["e6"][1],
        "status": "unmeasured",
        "computed": None,
        "note": "leak_audit_pending",
    }
    # 캐시된 산출물(메모리의 dict)은 고치지 않는다
    assert regimes._read("read_evaluation", "ghm_cycle", "US")["e3"]["status"] == "measured"


def test_board_and_model_detail_badges_follow_the_latest_audit(store, monkeypatch, tmp_path):
    # 보드 파일은 종합 때 감사 기록(pass)으로 만든 것이다 — 그 뒤 fail 기록이 들어오면 API가 보일 때 다시 보고 측정
    # 배지를 미측정으로 바꾼다(보드·모델 상세 모두). 배지 밖의 행 값은 그대로다
    timeline = _timeline(
        [
            _kr_month("realtime", "2024-01", "normal", 5.0),
            _kr_month("realtime", "2024-02", "bear", -1.0),
        ]
    )
    record = _record("dm_bear", "KR", built_at="2024-03-01T21:00")
    _write_run(store, record)
    evaluation = {**_evaluation("dm_bear", "KR"), "e3": dict(MEASURED_E3)}
    store.write_evaluation("dm_bear", "KR", evaluation)
    board = synthesis.build_board(
        "KR",
        [_spec("dm_bear")],
        {"engine_version": "1", "units": {"dm_bear/KR": record}},
        {"dm_bear": timeline},
        {"dm_bear": evaluation},
        built_at="2024-03-01T21:00:00+09:00",
        audits=[gate.AuditRecord("dm_bear", "1", "pass", "abc1234", "2026-12-01", "r")],
    )
    row = board["rows"][0]
    assert row["badge"]["kind"] == "measured"
    store.write_board("KR", board)
    _audit_file(monkeypatch, tmp_path, ("dm_bear", "pass", "2026-12-01"))
    assert _call(regimes.get_board("kr"))["rows"] == [row]
    detail = _call(regimes.get_model("dm_bear", "kr"))
    assert detail["current"] == row and detail["evaluation_summary"]["e3_badge"] == row["badge"]

    _audit_file(
        monkeypatch, tmp_path, ("dm_bear", "pass", "2026-12-01"), ("dm_bear", "fail", "2026-12-03")
    )

    assert _call(regimes.get_board("kr"))["rows"] == [{**row, "badge": UNMEASURED_BADGE}]
    detail = _call(regimes.get_model("dm_bear", "kr"))
    assert detail["current"] == {**row, "badge": UNMEASURED_BADGE}
    assert detail["evaluation_summary"] == {"e1": evaluation["e1"], "e3_badge": UNMEASURED_BADGE}
    # 캐시된 보드(메모리의 dict)는 고치지 않는다
    assert regimes._read("read_board", "KR")["rows"][0]["badge"]["kind"] == "measured"


def test_unreadable_audits_show_no_measured_value(store, monkeypatch, tmp_path):
    # 감사 기록을 읽지 못하면 닫힌 쪽 — 응답은 200이고 어느 측정값도 보이지 않는다
    evaluation = _measured_evaluation("ghm_cycle", "US")
    store.write_evaluation("ghm_cycle", "US", evaluation)
    _write_run(store, _record("ghm_cycle", "US"))
    path = _audit_file(monkeypatch, tmp_path, ("ghm_cycle", "pass", "2026-12-01"))
    path.write_text("{not json")
    _fresh()

    body = _call(regimes.get_evaluation("ghm_cycle", "us"))

    assert body["available"] is True
    assert body["guard"] == body["e2"] == body["e3"] == UNMEASURED_E
    assert body["e6"][1]["status"] == "unmeasured"


def test_map_filters_question(store):
    specs = [_spec("dm_bear"), _spec("insight_gauge"), _spec("insight_phase")]
    timelines = {
        "dm_bear": _timeline([_row("realtime", "2024-02-01 07:00", "2024-01", "normal", 5.0)]),
        "insight_gauge": _timeline(
            [_row("realtime", "2024-01-30 07:00", "2024-01-30", "high", 70.0, quality="lag_rule")]
        ),
    }
    states = synthesis.build_states_daily("US", specs, timelines, as_of=pd.Timestamp("2024-03-10"))
    maps = synthesis.build_map(
        "US", states, specs, _official("US"), as_of=pd.Timestamp("2024-03-10")
    )
    assert set(maps) == {"stress", "growth_inflation", "market"}
    store.write_map("US", maps)  # 지수 종가 파일은 없다 — 지도는 그것을 읽지 않는다(R57)

    body = _call(regimes.get_map("us", "stress"))

    assert set(body) == MAP_KEYS
    assert (body["available"], body["region"], body["question"]) == (True, "US", "stress")
    assert body["scale"] == scale_json(Question.STRESS)
    assert [model["model_id"] for model in body["models"]] == ["insight_gauge"]
    assert body["months"] == maps["stress"]["months"]
    assert body["models"] == maps["stress"]["models"]
    assert body["shading"] == maps["stress"]["shading"]  # 종합이 쓴 bear_markets_available 그대로
    assert body["shading"]["bear_markets_available"] is True
    market = _call(regimes.get_map("us", "market"))
    assert [model["model_id"] for model in market["models"]] == ["dm_bear"]
    # 그 지역에 모델이 없는 질문 → 200 + missing
    cycle = _call(regimes.get_map("us", "cycle"))
    assert (set(cycle), cycle["reason"]) == (UNAVAILABLE_KEYS, "missing")
    # 지도 파일이 없는 지역
    assert _call(regimes.get_map("kr", "market"))["reason"] == "missing"


# ---- 캐시·경로 등록 ------------------------------------------------------------------------------------


def test_reads_are_cached_per_five_minute_bucket(store, monkeypatch, tmp_path):
    clock = [600.0]
    monkeypatch.setattr(regimes.time, "time", lambda: clock[0])
    board = {
        "available": True,
        "region": "KR",
        "built_at": "a",
        "engine_version": "1",
        "summaries": {},
        "scales": {},
        "rows": [],
    }
    store.write_board("KR", board)
    assert _call(regimes.get_board("kr"))["built_at"] == "a"
    store.write_board("KR", dict(board, built_at="b"))
    clock[0] = 899.0  # 같은 5분 버킷 — 다시 읽지 않는다
    assert _call(regimes.get_board("kr"))["built_at"] == "a"
    clock[0] = 900.0  # 다음 버킷
    assert _call(regimes.get_board("kr"))["built_at"] == "b"
    # 키에 APP_DATA 루트가 든다 — 다른 루트의 산출물을 같은 버킷 안에서도 섞지 않는다
    other = tmp_path / "other"
    monkeypatch.setenv("APP_DATA", str(other))
    assert _call(regimes.get_board("kr"))["reason"] == "missing"
    RegimeStore().write_board("KR", dict(board, built_at="c"))
    assert _call(regimes.get_board("kr"))["reason"] == "missing"  # 같은 버킷 — 캐시된 없음
    clock[0] = 1200.0
    assert _call(regimes.get_board("kr"))["built_at"] == "c"


def test_router_is_registered_with_query_aliases(store, monkeypatch):
    monkeypatch.delenv("API_TOKEN", raising=False)
    _lt_filter_kr(store)
    client = TestClient(app)

    assert client.get("/regimes/board?region=kr").json()["reason"] == "missing"
    assert client.get("/regimes/board?region=jp").status_code == 422
    assert client.get("/regimes/board").status_code == 422
    assert client.get("/regimes/models/nope?region=kr").status_code == 404
    assert client.get("/regimes/catalog").json()["available"] is True
    response = client.get(
        "/regimes/models/lt_filter/series?region=kr&mode=revised&from=2020-01-07&to=2020-01-07"
    )
    assert response.status_code == 200
    assert response.json()["lanes"]["revised"] == [_lane("2020-01-06", "2020-01-08", "bear")]
    assert client.get("/regimes/map?region=kr&question=market").json()["reason"] == "missing"
