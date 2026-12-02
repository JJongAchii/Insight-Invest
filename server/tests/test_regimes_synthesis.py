"""종합 — 보드(S1·S2)·일간 상태·국면 지도(S3)·지수 종가·원장(보드 스냅샷) (설계 §8.5~8.7, API 계약).

순수 조립 함수는 손으로 만든 timeline으로, 빌더 배선(R7·R8·R9)은 dm_bear만 등록한 레지스트리와 합성 로더로 본다.
합성 자료와 임시 APP_DATA만 쓴다(레이크·운영 S3 없음).
"""

import json
import os
import sys
import time
from datetime import date

import numpy as np
import pandas as pd
import pytest

_SCRIPTS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "scripts"))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

import build_insights as bi  # noqa: E402

from module.regimes import registry, synthesis  # noqa: E402
from module.regimes.engine import RunOptions  # noqa: E402
from module.regimes.evaluate import gate  # noqa: E402
from module.regimes.evaluate.signals import badge_text  # noqa: E402
from module.regimes.pit import loaders  # noqa: E402
from module.regimes.pit.loaders import InputMissing  # noqa: E402
from module.regimes.reference import load_cycles, recession_spans  # noqa: E402
from module.regimes.spec import (  # noqa: E402
    Cadence,
    Evidence,
    Fidelity,
    Horizon,
    InputSpec,
    Kind,
    ModelSpec,
    Question,
    ScoreDef,
    SourceRef,
    StateDef,
    scale_json,
)
from module.regimes.store import TIMELINE_COLUMNS, RegimeStore  # noqa: E402
from module.regimes.synthesis import (  # noqa: E402
    build_board,
    build_map,
    build_prices,
    build_states_daily,
    official_spans,
)
from module.regimes.testing import as_market_series, synthetic_daily_prices  # noqa: E402

P = lambda s: pd.Period(s, "M")  # noqa: E731
D = pd.Timestamp
NOW = pd.Timestamp("2026-12-01 21:30")  # KST naive
NOW_KST = pd.Timestamp("2026-12-01 21:30", tz="Asia/Seoul")
BUILT_AT = "2026-12-01T21:30:00+09:00"
KEYS = {"KR": "kospi_daily", "US": "spx_daily"}
NO_RECORD = {"kind": "no_record", "text_ko": "실시간 기록 없음"}

# API 계약(context.md "API 계약")의 필드 — Task 17은 파일을 그대로 돌려준다
BOARD_KEYS = ["available", "region", "built_at", "engine_version", "summaries", "scales", "rows"]
SUMMARY_KEYS = {"n_models", "counts", "by_horizon", "latest_decision", "excluded"}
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
MAP_KEYS = ["available", "region", "question", "scale", "months", "models", "shading"]
SPAN_KEYS = {"start", "end", "announced_start", "announced_end"}

MARKET_STATES = (
    StateDef("bull", "강세", "Bull", "bull", "값 > 0"),
    StateDef("bear", "약세", "Bear", "bear", "값 ≤ 0"),
)
STRESS_STATES = (
    StateDef("calm", "안정", "Calm", "low", "낮음"),
    StateDef("tense", "긴장", "Tense", "high", "높음"),
)
PHASE_STATES = (
    StateDef("goldilocks", "골디락스", "Goldilocks", "goldilocks", "성장↑ 물가↓"),
    StateDef("reflation", "리플레이션", "Reflation", "reflation", "성장↑ 물가↑"),
)
LAG_INPUTS = (
    InputSpec("cli_usa_monthly", "CLI", "monthly_lag:20", "값"),
    InputSpec("cpi_us_monthly", "CPI", "monthly_lag:20", "값"),
)


def _spec(
    model_id,
    question=Question.MARKET,
    horizon=Horizon.MARKET,
    cadence=Cadence.DAILY,
    states=MARKET_STATES,
    regions=("KR", "US"),
    score=None,
    inputs=None,
    sources=None,
):
    return ModelSpec(
        id=model_id,
        version="1",
        question=question,
        regions=regions,
        horizon=horizon,
        cadence=cadence,
        kind=Kind.RULE,
        name_ko=f"모델 {model_id}",
        name_en=f"Model {model_id}",
        institution="Test",
        authors="T. Est",
        year=2026,
        sources=sources or (SourceRef("test", "https://example.org", Evidence.ORIGINAL),),
        fidelity=Fidelity.F1,
        substitutions=(),
        states=states,
        score=score,
        inputs=inputs
        or tuple(InputSpec(KEYS[r], KEYS[r], f"{r.lower()}_close", "값") for r in regions),
        rule_ko="가짜 규칙",
        limitations_ko=(),
        fidelity_targets=(),
    )


def _timeline(realtime, revised=()):
    """행 = (판정 시각, ref_period, state[, score[, vintage_quality]]) — realtime 뒤에 revised."""
    records = []
    for mode, rows in (("realtime", realtime), ("revised", revised)):
        for decision, ref, state, *rest in rows:
            records.append(
                {
                    "decision_date": pd.Timestamp(decision),
                    "ref_period": ref,
                    "mode": mode,
                    "state": state,
                    "score": float(rest[0]) if rest and rest[0] is not None else np.nan,
                    "flags": "",
                    "vintage_quality": rest[1] if len(rest) > 1 else "market",
                }
            )
    frame = pd.DataFrame(records, columns=TIMELINE_COLUMNS)
    frame["decision_date"] = pd.to_datetime(frame["decision_date"])
    frame["score"] = frame["score"].astype("float64")
    return frame


def _kr_day(day, state, score=None, quality="market"):
    """KRX 종가 판정 행 — 그날 18:00."""
    return (f"{day} 18:00", day, state, score, quality)


def _kr_month(month, state, score=None):
    """KRX 월말 종가 판정 행 — 그달 마지막 세션 18:00(2024년 달력)."""
    last = {
        "2024-01": "01-31",
        "2024-02": "02-29",
        "2024-03": "03-29",
        "2024-04": "04-30",
        "2024-05": "05-31",
    }[month]
    return (f"2024-{last} 18:00", month, state, score)


def _run_json(units, region="KR"):
    """units: {모델 id: 상태} → run.json(단위 기록은 엔진이 쓰는 키 일부)."""
    return {
        "engine_version": "1",
        "units": {
            f"{model_id}/{region}": {
                "model_id": model_id,
                "region": region,
                "model_version": "1",
                "status": status,
                "message": None if status == "ok" else f"{status} 사유",
            }
            for model_id, status in units.items()
        },
    }


def _rows(board):
    return {row["model_id"]: row for row in board["rows"]}


def _audit(model_id, verdict, day, version="1"):
    """누수 감사 기록(gate.AuditRecord) 하나."""
    return gate.AuditRecord(model_id, version, verdict, "abc1234", day, "docs/reviews/test.md")


def _days(start, end):
    return list(pd.date_range(start, end, freq="D"))


# ---- S1·S2 보드 ------------------------------------------------------------------------------------


def test_board_summary_counts_market_question():
    specs = [_spec("a"), _spec("b"), _spec("c")]
    timelines = {
        "a": _timeline([_kr_day("2024-01-02", "bull")]),
        "b": _timeline([_kr_day("2024-01-02", "bull"), _kr_day("2024-01-03", "bear")]),
        "c": _timeline([_kr_day("2024-01-03", "bear")]),
    }
    run = _run_json({"a": "ok", "b": "ok", "c": "ok"})
    board = build_board("KR", specs, run, timelines, {}, built_at=BUILT_AT)

    summary = board["summaries"]["market"]
    assert summary["counts"] == {"bull": 1, "bear": 2}
    assert summary["by_horizon"]["market"] == {"n": 3, "risk_off": 2}
    # 성격 키는 명세 값 넷이 늘 있다(UI가 "선행 a/A · 동행 b/B"를 바로 읽는다)
    assert list(summary["by_horizon"]) == ["leading", "coincident", "confirming", "market"]
    assert summary["by_horizon"]["leading"] == {"n": 0, "risk_off": 0}
    assert (summary["n_models"], summary["excluded"]) == (3, [])
    assert summary["latest_decision"] == "2024-01-03T18:00"
    assert list(board["summaries"]) == list(board["scales"]) == ["market"]
    assert board["scales"]["market"] == scale_json(Question.MARKET)
    assert [row["model_id"] for row in board["rows"]] == ["a", "b", "c"]


def test_board_excludes_stale_units_from_summary():
    # 단위가 낡았으면(failed·input_missing·rebuild_pending) 행은 직전 판정을 보이고 S1 집계에서는 빠진다
    specs = [_spec(model_id) for model_id in ("a", "b", "c", "d", "e", "f")]
    timelines = {
        "a": _timeline([_kr_day("2024-01-02", "bull")]),
        "b": _timeline([_kr_day("2024-01-02", "bull"), _kr_day("2024-01-04", "bear", -3.0)]),
        "d": _timeline([_kr_day("2024-01-03", "bear")]),
        # 실시간 행이 없는 ok 단위 — 보일 판정이 없다
        "e": _timeline([], revised=[_kr_day("2024-01-03", "bull")]),
    }
    # f는 run.json 기록이 없다(엔진이 "기록 없음 — 재구축 대기"로 두는 단위)
    statuses = {"a": "ok", "b": "failed", "c": "input_missing", "d": "rebuild_pending", "e": "ok"}
    board = build_board("KR", specs, _run_json(statuses), timelines, {}, built_at=BUILT_AT)

    rows = _rows(board)
    assert list(rows) == ["a", "b", "d"]  # timeline에 실시간 행이 있는 단위만 행이 있다
    failed = rows["b"]
    assert failed["unit_status"] == "failed"
    assert (failed["state"]["code"], failed["decision_date"]) == ("bear", "2024-01-04T18:00")
    assert rows["d"]["unit_status"] == "rebuild_pending" and rows["a"]["unit_status"] == "ok"

    summary = board["summaries"]["market"]
    assert (summary["n_models"], summary["counts"]) == (1, {"bull": 1})
    assert summary["by_horizon"]["market"] == {"n": 1, "risk_off": 0}
    assert summary["latest_decision"] == "2024-01-02T18:00"  # 집계에 든 모델만
    assert summary["excluded"] == [
        {"model_id": "b", "reason": "failed"},
        {"model_id": "c", "reason": "input_missing"},
        {"model_id": "d", "reason": "rebuild_pending"},
        {"model_id": "e", "reason": "no_decision"},
        {"model_id": "f", "reason": "rebuild_pending"},
    ]


def test_board_shape_matches_api_contract():
    specs = [
        _spec(
            "lt",
            score=ScoreDef("고점 대비 낙폭", "%", 2, (("약세 전환", -15.0),)),
            # 모델 증거 등급은 출처 가운데 가장 강한 태그다(R15)
            sources=(
                SourceRef("doi", "https://doi.org/x", Evidence.SECONDARY),
                SourceRef("wp", "https://example.org/wp", Evidence.ORIGINAL_COPY),
            ),
        ),
        _spec("nos", horizon=Horizon.CONFIRMING),
        _spec("gauge", question=Question.STRESS, horizon=Horizon.COINCIDENT, states=STRESS_STATES),
    ]
    timelines = {
        "lt": _timeline([_kr_day("2024-01-03", "bear", -12.345678)]),
        "nos": _timeline([_kr_day("2024-01-03", "bull")]),
        "gauge": _timeline([_kr_day("2024-01-03", "tense", np.nan, "lag_rule")]),
    }
    run = _run_json({"lt": "ok", "nos": "ok", "gauge": "ok"})
    board = build_board("KR", specs, run, timelines, {}, built_at=BUILT_AT)

    assert list(board) == BOARD_KEYS
    assert (board["available"], board["region"], board["built_at"], board["engine_version"]) == (
        True,
        "KR",
        BUILT_AT,
        "1",
    )
    # 질문은 Q1~Q6 순서, 행은 질문 → 모델 id 순
    assert list(board["summaries"]) == ["stress", "market"] == list(board["scales"])
    assert [row["model_id"] for row in board["rows"]] == ["gauge", "lt", "nos"]
    for summary in board["summaries"].values():
        assert set(summary) == SUMMARY_KEYS
    for row in board["rows"]:
        assert set(row) == ROW_KEYS
    lt = _rows(board)["lt"]
    assert lt["state"] == {"code": "bear", "label_ko": "약세", "scale_value": "bear", "symbol": "▼"}
    assert lt["score"] == {
        "value": -12.35,
        "unit": "%",
        "decimals": 2,
        "label_ko": "고점 대비 낙폭",
    }
    assert (lt["decision_date"], lt["ref_period"], lt["vintage_quality"]) == (
        "2024-01-03T18:00",
        "2024-01-03",
        "market",
    )
    assert (lt["question"], lt["horizon"], lt["cadence"]) == ("market", "market", "daily")
    assert (lt["name_ko"], lt["fidelity"], lt["evidence"]) == ("모델 lt", "F1", "원문(사본)")
    assert (lt["last_change"], lt["badge"], lt["unit_status"]) == (None, NO_RECORD, "ok")
    assert _rows(board)["nos"]["score"] is None  # 명세에 점수가 없으면 null
    gauge = _rows(board)["gauge"]
    assert gauge["state"]["symbol"] == "◐" and gauge["vintage_quality"] == "lag_rule"
    stress = board["summaries"]["stress"]
    assert stress["counts"] == {"high": 1}
    assert stress["by_horizon"]["coincident"] == {"n": 1, "risk_off": 0}  # risk_off는 "crisis"
    assert board["summaries"]["market"]["by_horizon"]["confirming"] == {"n": 1, "risk_off": 0}
    assert json.loads(json.dumps(board, allow_nan=False)) == board  # 표준 JSON 그대로


def test_board_last_change_uses_actual_rows():
    specs = [
        _spec("flip"),
        _spec("gap", cadence=Cadence.MONTHLY),
        _spec("same"),
    ]
    timelines = {
        # 최근 상태 bear가 시작된 판정과 그 전 상태
        "flip": _timeline(
            [
                _kr_day("2024-01-02", "bull"),
                _kr_day("2024-01-03", "bull"),
                _kr_day("2024-01-04", "bear"),
                _kr_day("2024-01-08", "bear"),
            ],
            revised=[_kr_day("2024-01-08", "bull")],  # 사후 행은 보지 않는다
        ),
        # 빈 달(2024-03)이 있어도 실제 행으로 본다(R19) — bear는 2024-02 판정부터다
        "gap": _timeline(
            [
                _kr_month("2024-01", "bull"),
                _kr_month("2024-02", "bear"),
                _kr_month("2024-04", "bear"),
            ]
        ),
        "same": _timeline([_kr_day("2024-01-02", "bull"), _kr_day("2024-01-03", "bull")]),
    }
    run = _run_json({"flip": "ok", "gap": "ok", "same": "ok"})
    rows = _rows(build_board("KR", specs, run, timelines, {}, built_at=BUILT_AT))
    assert rows["flip"]["last_change"] == {
        "decision_date": "2024-01-04T18:00",
        "from_state": "bull",
    }
    assert rows["flip"]["state"]["code"] == "bear"
    assert rows["gap"]["last_change"] == {"decision_date": "2024-02-29T18:00", "from_state": "bull"}
    assert rows["same"]["last_change"] is None


def test_board_badge_follows_e3_status():
    measured = {  # 평가 실행기 e3 모양 — score_signals 결과 + 근거 구간(start·end)·신호 에피소드 수
        "status": "measured",
        "n_events": 7,
        "caught": 7,
        "missed": 0,
        "false_alarms": 2,
        "mean_delay": 3.4,
        "start": "1990-01",
        "end": "2026-11",
        "n_episodes": 9,
    }
    quiet = {**measured, "n_events": 0, "caught": 0, "false_alarms": 0, "mean_delay": None}
    # insight_phase·insight_gauge 모양 — 머리 e2는 감사 전 unmeasured, e3는 not_applicable
    lag_only = {
        "model_version": "1",
        "e2": {"status": "unmeasured", "reason": "leak_audit_pending"},
        "e3": {"status": "not_applicable"},
        "lag_rule": {"e2": {"status": "unmeasured", "reason": "leak_audit_pending"}},
    }
    evaluations = {
        "m": {"model_version": "1", "e3": measured},
        "q": {"model_version": "1", "e3": quiet},
        "u": {"model_version": "1", "e3": {"status": "unmeasured", "reason": "leak_audit_pending"}},
        "n": {"model_version": "1", "e3": {"status": "not_applicable"}},
        "z": {"model_version": "1", "e3": None},
        "old": {"model_version": "0", "e3": measured},  # 단위 산출물 버전의 평가가 아니다
        "g": lag_only,
    }
    ids = ["m", "q", "u", "n", "z", "old", "g", "x"]  # x는 evaluation.json이 아직 없다
    specs = [_spec(model_id) for model_id in ids]
    timelines = {model_id: _timeline([_kr_day("2024-01-02", "bull")]) for model_id in ids}
    run = _run_json({model_id: "ok" for model_id in ids})
    # 모두 감사를 통과한 (id, 버전) — 배지는 e3 상태를 따른다(관문은 아래 시험)
    audits = [_audit(model_id, "pass", "2026-12-01") for model_id in ids]
    rows = _rows(
        build_board("KR", specs, run, timelines, evaluations, built_at=BUILT_AT, audits=audits)
    )

    # 배지에 근거 구간의 기간과 에피소드 수를 함께 적는다(ADR-0041 E0.5, R51) — signals.badge_text 뒤에 붙인다
    assert rows["m"]["badge"] == {
        "kind": "measured",
        "text_ko": f"{badge_text(measured)} · 근거 1990-01~2026-11 · 신호 9회",
    }
    assert rows["m"]["badge"]["text_ko"] == (
        "약세장 7/7 포착 · 오경보 2 · 평균 지연 3.4개월 · 근거 1990-01~2026-11 · 신호 9회"
    )
    # 사건이 없으면 badge_text의 "실시간 기록 없음" 그대로 — 근거를 붙이지 않는다
    assert rows["q"]["badge"] == {"kind": "measured", "text_ko": "실시간 기록 없음"}
    assert rows["u"]["badge"] == {"kind": "unmeasured", "text_ko": "누수 감사 전 — 미측정"}
    for model_id in ("n", "z", "old", "g", "x"):
        assert rows[model_id]["badge"] == NO_RECORD, model_id


def test_board_badge_hides_a_stored_measured_evaluation_after_a_later_fail_audit():
    # E0.6 "계산·표시"(R59) — 평가를 계산할 때 pass였어도 같은 (id, 버전)의 가장 최근 감사가 fail(또는 기록 없음·
    # 다른 버전의 pass)이면 저장된 측정 평가로 배지를 내지 않는다. 다음 토요일 평가가 건너뛰거나 실패해도 그렇다
    measured = {
        "status": "measured",
        "n_events": 2,
        "caught": 2,
        "missed": 0,
        "false_alarms": 1,
        "mean_delay": 1.5,
        "start": "1990-01",
        "end": "2026-11",
        "n_episodes": 3,
    }
    specs = [_spec("m")]
    timelines = {"m": _timeline([_kr_day("2024-01-02", "bull")])}
    run = _run_json({"m": "ok"})
    evaluations = {"m": {"model_version": "1", "e3": measured}}
    unmeasured = {"kind": "unmeasured", "text_ko": "누수 감사 전 — 미측정"}

    def badge(audits):
        board = build_board(
            "KR", specs, run, timelines, evaluations, built_at=BUILT_AT, audits=audits
        )
        return board["rows"][0]["badge"]

    passed = _audit("m", "pass", "2026-12-01")
    assert badge([passed])["kind"] == "measured"
    assert badge([passed, _audit("m", "fail", "2026-12-03")]) == unmeasured
    assert badge([passed, _audit("m", "unverified", "2026-12-03")]) == unmeasured
    assert badge([_audit("m", "pass", "2026-12-01", version="0")]) == unmeasured
    assert badge([]) == unmeasured


# ---- 일간 상태 -------------------------------------------------------------------------------------


def test_states_daily_forward_fills_only_forward():
    spec = _spec("a", regions=("KR",))
    timeline = _timeline(
        [_kr_day("2024-01-02", "bull", 1.0), _kr_day("2024-01-05", "bear", -1.0)],
        revised=[_kr_day("2023-12-28", "bear")],  # 사후 행은 일간 상태에 넣지 않는다
    )
    out = build_states_daily("KR", [spec], {"a": timeline}, as_of=D("2024-01-08 21:30"))

    assert list(out.columns) == ["date", "model_id", "state", "scale_value", "score"]
    # 판정일 다음 날부터 다음 판정일까지 — 1/2 판정 전 날짜(1/2 포함)에는 상태가 없다
    assert out["date"].tolist() == _days("2024-01-03", "2024-01-08")
    assert out["state"].tolist() == ["bull"] * 3 + ["bear"] * 3  # 1/5 당일은 직전 상태
    assert out["scale_value"].tolist() == ["bull"] * 3 + ["bear"] * 3
    assert out["score"].tolist() == [1.0] * 3 + [-1.0] * 3
    assert set(out["model_id"]) == {"a"}

    # 회차 날짜(as_of)까지만 채운다 — 그 뒤 판정은 아직 상태가 아니다
    early = build_states_daily("KR", [spec], {"a": timeline}, as_of=D("2024-01-04 21:30"))
    assert early["date"].tolist() == _days("2024-01-03", "2024-01-04")
    assert set(early["state"]) == {"bull"}


def test_states_daily_daily_model_fills_through_missing_rows():
    # 일간 모델은 다음 행까지 채운다(R50) — 행 없는 날이 길어도 null로 끊지 않는다
    spec = _spec("a", regions=("KR",))
    timeline = _timeline([_kr_day("2024-01-02", "bull"), _kr_day("2024-01-12", "bear")])
    out = build_states_daily("KR", [spec], {"a": timeline}, as_of=D("2024-01-14"))
    assert out["date"].tolist() == _days("2024-01-03", "2024-01-14")
    assert out["state"].tolist() == ["bull"] * 10 + ["bear"] * 2


def test_states_daily_stale_unit_stops_at_its_built_at_and_map_shows_null():
    # 갱신이 멈춘 단위(1/31 판정을 2/5 밤에 쓴 뒤로 실패)의 마지막 상태를 회차 날짜까지 칠하지 않는다 — 산출물을 쓴
    # 날(run.json built_at의 KST 날짜, API 마지막 레인과 같은 상한)에서 멈추고 그 뒤 지도 칸은 null이다(설계 §8.3).
    # 행 사이(R50)는 그대로다
    specs = [_spec(model_id, regions=("KR",)) for model_id in ("fresh", "orphan", "stale")]
    timelines = {
        "fresh": _timeline([_kr_day("2024-01-02", "bull"), _kr_day("2024-04-30", "bear")]),
        "stale": _timeline([_kr_day("2024-01-02", "bull"), _kr_day("2024-01-31", "bear")]),
        # run.json에 기록이 없는 단위 — 언제 쓴 산출물인지 몰라 마지막 판정일에서 멈춘다(API 레인과 같다)
        "orphan": _timeline([_kr_day("2024-01-02", "bull"), _kr_day("2024-01-10", "bear")]),
    }
    run = _run_json({"fresh": "ok", "stale": "failed"})
    run["units"]["fresh/KR"]["built_at"] = "2024-05-10T21:35:00+09:00"
    run["units"]["stale/KR"]["built_at"] = "2024-02-05T12:35:00+00:00"  # KST 2024-02-05 21:35
    as_of = D("2024-05-10 21:30")

    out = build_states_daily("KR", specs, timelines, as_of=as_of, run=run)

    days = {
        model_id: group.set_index("date")["state"] for model_id, group in out.groupby("model_id")
    }
    assert days["stale"].index.tolist() == _days("2024-01-03", "2024-02-05")
    assert days["stale"]["2024-02-01":].unique().tolist() == ["bear"]
    assert days["orphan"].index.tolist() == _days("2024-01-03", "2024-01-10")
    assert set(days["orphan"]) == {"bull"}
    assert days["fresh"].index.max() == D("2024-05-10")  # 이번 회차에 쓴 단위는 회차 날짜까지
    maps = build_map("KR", out, specs, {"recessions": [], "bear_markets": []}, as_of=as_of)
    values = {model["model_id"]: model["values"] for model in maps["market"]["models"]}
    assert maps["market"]["months"] == ["2024-01", "2024-02", "2024-03", "2024-04"]
    assert values["stale"] == ["bear", None, None, None]
    assert values["orphan"] == [None] * 4
    assert values["fresh"] == ["bull", "bull", "bull", "bear"]
    # run.json 없이 조립하면(단위 기록을 보지 않는 시험용 호출) 상한이 없다 — 빌더는 늘 run.json을 넘긴다
    bare = build_states_daily("KR", specs, timelines, as_of=as_of)
    assert bare.loc[bare["model_id"] == "stale", "date"].max() == D("2024-05-10")


def test_states_daily_ok_unit_carried_by_saturday_rebuild_fills_the_month_end_cell():
    # 토요일 재구축은 대기 단위만 계산하고 ok 단위는 금요일 밤 증분의 기록(built_at)째 옮긴다. 그 산출물이 최신이라
    # 상한을 두지 않는다 — 5월 마지막 세션(5/31 금) 다음 날인 토요일 6/1이 5월 칸이고, 재구축 회차가 그 칸을 채운다.
    # 같은 회차의 실패 단위는 built_at(4/16)에서 멈춘다
    specs = [_spec("carried", regions=("KR",)), _spec("stale", regions=("KR",))]
    timelines = {
        "carried": _timeline([_kr_day("2024-03-04", "bull"), _kr_day("2024-05-31", "bear")]),
        "stale": _timeline([_kr_day("2024-03-04", "bull"), _kr_day("2024-04-15", "bear")]),
    }
    run = _run_json({"carried": "ok", "stale": "failed"})
    run["units"]["carried/KR"]["built_at"] = "2024-05-31T21:05:00+09:00"
    run["units"]["stale/KR"]["built_at"] = "2024-04-16T21:05:00+09:00"
    as_of = D("2024-06-01 10:00")  # 토요일 재구축 회차

    out = build_states_daily("KR", specs, timelines, as_of=as_of, run=run)

    days = {
        model_id: group.set_index("date")["state"] for model_id, group in out.groupby("model_id")
    }
    assert days["carried"].index.max() == D("2024-06-01")
    assert days["carried"][D("2024-06-01")] == "bear"
    assert days["stale"].index.max() == D("2024-04-16")
    maps = build_map("KR", out, specs, {"recessions": [], "bear_markets": []}, as_of=as_of)
    values = {model["model_id"]: model["values"] for model in maps["market"]["models"]}
    assert maps["market"]["months"] == ["2024-03", "2024-04", "2024-05"]
    assert values == {"carried": ["bull", "bull", "bear"], "stale": ["bull", None, None]}


def test_states_daily_monthly_gap_month_is_null_and_map_shows_null():
    # 월간 모델의 상태는 다음 달 판정 시각(그달 마지막 세션 종가 공표)까지만 버틴다 — 빈 달은 null (R50)
    spec = _spec("p", cadence=Cadence.MONTHLY, regions=("KR",))
    timeline = _timeline(
        [_kr_month("2024-01", "bull"), _kr_month("2024-02", "bear"), _kr_month("2024-04", "bear")]
    )
    as_of = D("2024-05-10 21:30")
    out = build_states_daily("KR", [spec], {"p": timeline}, as_of=as_of)
    states = dict(zip(out["date"], out["state"]))
    assert out["date"].min() == D("2024-02-01")
    assert {states[day] for day in _days("2024-02-01", "2024-02-29")} == {"bull"}
    # 2024-02 판정의 bear는 3월 판정 시각(3/29 18:00)까지 — 3/30~4/30은 상태 없음
    assert {states[day] for day in _days("2024-03-01", "2024-03-29")} == {"bear"}
    assert not set(_days("2024-03-30", "2024-04-30")) & set(states)
    assert {states[day] for day in _days("2024-05-01", "2024-05-10")} == {"bear"}

    maps = build_map("KR", out, [spec], {"recessions": [], "bear_markets": []}, as_of=as_of)
    market = maps["market"]
    assert market["months"] == ["2024-01", "2024-02", "2024-03", "2024-04"]  # 5월은 아직 월말 전
    assert market["models"] == [
        {"model_id": "p", "name_ko": "모델 p", "values": ["bull", "bear", None, "bear"]}
    ]


def test_states_daily_lag_rule_monthly_holds_until_next_publication():
    # 공표 시차 입력만 쓰는 월간 모델(insight_phase 모양)은 다음 달 값의 공표 시각까지 버틴다 — 월말 종가가 아니다
    spec = _spec(
        "phase",
        question=Question.GROWTH_INFLATION,
        horizon=Horizon.COINCIDENT,
        cadence=Cadence.MONTHLY,
        states=PHASE_STATES,
        regions=("US",),
        inputs=LAG_INPUTS,
    )
    timeline = _timeline(
        [
            ("2024-02-20 00:00", "2024-01", "goldilocks", None, "lag_rule"),
            ("2024-03-20 00:00", "2024-02", "reflation", None, "lag_rule"),
            ("2024-05-20 00:00", "2024-04", "reflation", None, "lag_rule"),  # 2024-03 행 없음
        ]
    )
    as_of = D("2024-06-30 21:30")
    out = build_states_daily("US", [spec], {"phase": timeline}, as_of=as_of)
    states = dict(zip(out["date"], out["state"]))
    assert {states[day] for day in _days("2024-02-21", "2024-03-20")} == {"goldilocks"}
    assert {states[day] for day in _days("2024-03-21", "2024-04-20")} == {"reflation"}
    assert not set(_days("2024-04-21", "2024-05-20")) & set(states)  # 2024-03 값 공표(4/20) 뒤
    assert {states[day] for day in _days("2024-05-21", "2024-06-20")} == {"reflation"}
    assert out["date"].max() == D("2024-06-20")  # 2024-05 값 공표(6/20)가 없어 거기서 끝난다

    # US 월말 = 마지막 세션 종가 공표(다음 날 07:00) 다음 날의 상태 — 3월은 성금요일이라 3/28이 마지막 세션
    maps = build_map("US", out, [spec], {"recessions": [], "bear_markets": []}, as_of=as_of)
    phase = maps["growth_inflation"]
    assert phase["months"] == ["2024-02", "2024-03", "2024-04", "2024-05", "2024-06"]
    assert phase["models"][0]["values"] == ["goldilocks", "reflation", None, "reflation", None]


def test_states_daily_monthly_without_known_schedule_fills_to_next_row():
    # 판정 기한을 입력에서 정할 수 없는 월간 모델(빈티지 입력 등)은 일간처럼 다음 행까지 채운다
    spec = _spec(
        "v",
        cadence=Cadence.MONTHLY,
        regions=("KR",),
        inputs=(InputSpec("vintage_x", "X", "vintage", "값"),),
    )
    timeline = _timeline([_kr_month("2024-01", "bull"), _kr_month("2024-04", "bear")])
    out = build_states_daily("KR", [spec], {"v": timeline}, as_of=D("2024-05-02"))
    assert out["date"].tolist() == _days("2024-02-01", "2024-05-02")
    assert set(out.loc[out["date"] <= D("2024-04-30"), "state"]) == {"bull"}


def test_units_whose_state_left_the_spec_get_no_row_and_no_days():
    # 명세에 없는 상태(상태 이름을 바꾼 버전으로 재구축하기 전의 옛 timeline 등)는 행·일간 상태를 만들지 않는다
    specs = [_spec("old"), _spec("pending")]
    timelines = {
        "old": _timeline([_kr_day("2024-01-02", "bull"), _kr_day("2024-01-03", "sideways")]),
        "pending": _timeline([_kr_day("2024-01-02", "sideways")]),
    }
    run = _run_json({"old": "ok", "pending": "rebuild_pending"})
    board = build_board("KR", specs, run, timelines, {}, built_at=BUILT_AT)
    assert board["rows"] == []
    assert board["summaries"]["market"]["excluded"] == [
        {"model_id": "old", "reason": "unknown_state"},
        {"model_id": "pending", "reason": "rebuild_pending"},
    ]
    states = build_states_daily("KR", specs, timelines, as_of=D("2024-01-05"))
    assert states[["date", "model_id", "state"]].values.tolist() == [
        [D("2024-01-03"), "old", "bull"]
    ]


# ---- S3 국면 지도 -----------------------------------------------------------------------------------


def test_map_uses_month_end_state_and_null_before_start():
    specs = [
        _spec("d", regions=("KR",)),
        _spec("m", cadence=Cadence.MONTHLY, regions=("KR",)),
        _spec("z", regions=("KR",)),  # 이력이 아직 없는 모델 — 모든 칸이 null
        _spec("s", question=Question.STRESS, states=STRESS_STATES, regions=("KR",)),
        _spec("us_only", regions=("US",)),  # 다른 지역 모델은 이 지도에 없다
    ]
    timelines = {
        # 1/31(그달 마지막 세션) 판정이 1월 월말 상태다. 2/1 판정은 2월에 든다
        "d": _timeline(
            [
                _kr_day("2024-01-02", "bull"),
                _kr_day("2024-01-31", "bear"),
                _kr_day("2024-02-01", "bull"),
                _kr_day("2024-03-15", "bear"),
            ]
        ),
        "m": _timeline([_kr_month("2024-03", "bull"), _kr_month("2024-04", "bear")]),
        "s": _timeline([_kr_day("2024-02-15", "tense")]),
    }
    as_of = D("2024-05-10 21:30")
    states = build_states_daily("KR", specs, timelines, as_of=as_of)
    official = official_spans(
        [(P("2024-02"), None)], load_cycles("KR"), [(P("2024-01"), P("2024-03"))]
    )
    maps = build_map("KR", states, specs, official, as_of=as_of)

    assert list(maps) == ["stress", "market"]
    market = maps["market"]
    assert list(market) == MAP_KEYS
    assert (market["available"], market["region"], market["question"]) == (True, "KR", "market")
    assert market["scale"] == scale_json(Question.MARKET)
    assert market["months"] == ["2024-01", "2024-02", "2024-03", "2024-04"]
    assert market["models"] == [
        {"model_id": "d", "name_ko": "모델 d", "values": ["bear", "bull", "bear", "bear"]},
        {"model_id": "m", "name_ko": "모델 m", "values": [None, None, "bull", "bear"]},
        {"model_id": "z", "name_ko": "모델 z", "values": [None, None, None, None]},
    ]
    assert market["shading"] == official
    assert (
        market["shading"]["bear_markets_available"] is True
    )  # 지수로 약세장 연표를 정한 회차(R57)
    # 판정 여부가 없는 official은 판정 못함(False)으로 둔다 — 모든 질문 지도에 같은 값
    bare = build_map("KR", states, specs, {"recessions": [], "bear_markets": []}, as_of=as_of)
    assert {entry["shading"]["bear_markets_available"] for entry in bare.values()} == {False}
    # 질문마다 자기 첫 값의 달부터다 — 앞쪽이 모두 null인 달은 없다
    stress = maps["stress"]
    assert stress["months"] == ["2024-02", "2024-03", "2024-04"]
    assert stress["models"] == [{"model_id": "s", "name_ko": "모델 s", "values": ["high"] * 3}]
    assert json.loads(json.dumps(maps, allow_nan=False)) == maps


def test_official_spans_carry_announcements():
    spans = official_spans(
        recession_spans("US"),
        load_cycles("US"),
        [(P("2002-07"), P("2003-10")), (P("2020-01"), None)],
    )
    recessions = spans["recessions"]
    assert all(set(span) == SPAN_KEYS for span in recessions + spans["bear_markets"])
    assert {
        "start": "2007-12",
        "end": "2009-06",
        "announced_start": "2008-12-01",
        "announced_end": "2010-09-20",
    } in recessions
    assert recessions[-1] == {
        "start": "2020-02",
        "end": "2020-04",
        "announced_start": "2020-06-08",
        "announced_end": "2021-07-19",
    }
    assert recessions[0]["announced_start"] is None  # 발표일이 기록되지 않은 옛 사건
    assert spans["bear_markets"] == [
        {"start": "2002-07", "end": "2003-10", "announced_start": None, "announced_end": None},
        {"start": "2020-01", "end": None, "announced_start": None, "announced_end": None},
    ]
    # R57 — 약세장 목록을 받으면(빈 목록 포함) 그 회차가 연표를 정한 것, None이면 지수를 읽지 못해 판정 못함
    assert spans["bear_markets_available"] is True
    none_found = official_spans(recession_spans("US"), load_cycles("US"), [])
    assert (none_found["bear_markets"], none_found["bear_markets_available"]) == ([], True)
    undetermined = official_spans(recession_spans("US"), load_cycles("US"), None)
    assert (undetermined["bear_markets"], undetermined["bear_markets_available"]) == ([], False)
    assert undetermined["recessions"] == recessions


def test_build_prices_is_the_index_close():
    closes = synthetic_daily_prices("2024-01-01", "2024-02-29")
    out = build_prices(as_market_series("kospi_daily", closes, "KR"))
    assert list(out.columns) == ["date", "close"]
    assert out["date"].tolist() == list(closes.index)
    np.testing.assert_allclose(out["close"].to_numpy(), closes.to_numpy())


# ---- 빌더: 엔진 → (재구축) 평가 → 종합 → (증분) 원장 ------------------------------------------------


class _SyntheticLoader:
    """레이크 없이 dm_bear 입력을 주는 가짜 로더. missing 키는 InputMissing, end까지의 합성 영업일 종가."""

    def __init__(self, end="2010-12-31", missing=()):
        self.end, self.missing = end, set(missing)

    def load(self, key):
        if key in self.missing:
            raise InputMissing(f"{key}: 테스트 — 레이크에 없음")
        region = {"kospi_daily": "KR", "spx_daily": "US"}[key]
        return as_market_series(key, synthetic_daily_prices("2000-01-03", self.end), region)


@pytest.fixture
def lab(tmp_path, monkeypatch):
    """dm_bear만 등록한 레지스트리·합성 로더·임시 APP_DATA에서 build_regime_lab 한 회차를 돌린다."""
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    monkeypatch.setattr(bi, "_REGIME_OPTIONS", None)
    # R62 — 패키지 감사 기록과 분리: 빈 감사 파일을 가리킨다(감사가 필요한 시험은 자기 파일로 다시 덮는다)
    empty_audits = tmp_path / "empty_leak_audits.json"
    empty_audits.write_text(json.dumps({"audits": []}))
    monkeypatch.setattr(gate, "DEFAULT_PATH", empty_audits)
    dm_bear = registry.get_model("dm_bear")  # isolated() 안에서는 레지스트리가 비어 있다

    def run(mode, now=NOW, budget_s=None, loader=None):
        monkeypatch.setattr(loaders, "QdataLoader", lambda: loader or _SyntheticLoader())
        budget = budget_s if budget_s is not None else (3600 if mode == "rebuild" else 240)
        options = RunOptions(mode=mode, budget_s=budget, now=now, host="h", commit="c")
        monkeypatch.setattr(bi, "_REGIME_OPTIONS", options)
        return bi.build_regime_lab()

    with registry.isolated():
        registry.register(dm_bear)
        yield run


def _log_lines(capsys) -> list[str]:
    return [line for line in capsys.readouterr().out.splitlines() if line.startswith("regime_lab ")]


def test_build_regime_lab_writes_ledger_from_board_only_incremental(lab, tmp_path):
    ledger = tmp_path / "regimes" / "v1" / "ledger"
    store = RegimeStore()
    lab("rebuild")
    assert not ledger.exists()  # 재구축은 원장을 쓰지 않는다 — 그래도 종합은 한다
    [row] = store.read_board("KR")["rows"]
    # 평가가 종합 앞이라 첫 재구축의 보드도 방금 쓴 evaluation.json을 읽는다(감사 전이라 미측정)
    assert (row["model_id"], row["badge"]["kind"]) == ("dm_bear", "unmeasured")

    lab("incremental")
    files = [p.relative_to(ledger).as_posix() for p in ledger.rglob("*.json")]
    assert files == ["2026/2026-12-01.json"]
    snapshot = json.loads((ledger / files[0]).read_text())
    assert snapshot["schema"] == "board-v1"  # R9
    assert "rows" not in snapshot  # 엔진 행 스냅샷(P0)이 아니다 — 엔진은 원장을 쓰지 않는다
    assert snapshot["boards"] == {"KR": store.read_board("KR"), "US": store.read_board("US")}
    assert (snapshot["date"], snapshot["host"], snapshot["commit"]) == ("2026-12-01", "h", "c")
    assert snapshot["boards"]["KR"]["built_at"] == BUILT_AT
    assert store.read_ledger(date(2026, 12, 1)) == snapshot

    before = (ledger / files[0]).read_bytes()
    lab("incremental", now=D("2026-12-01 22:30"))  # 같은 날 다시 돌려도 덮어쓰지 않는다
    assert (ledger / files[0]).read_bytes() == before
    assert store.read_board("KR")["built_at"] == "2026-12-01T22:30:00+09:00"  # 보드는 새로 쓴다


def test_build_regime_lab_rebuild_with_nothing_pending_still_evaluates_and_synthesises(lab, capsys):
    # R7 — 대기 단위가 없어 엔진이 []를 돌려줘도 평가와 종합은 돈다
    store = RegimeStore()
    lab("rebuild")
    capsys.readouterr()
    built = lab("rebuild", now=D("2026-12-05 21:30"))
    assert built[["model_id", "region", "status"]].values.tolist() == [
        ["dm_bear", "KR", "ok"],
        ["dm_bear", "US", "ok"],
    ]
    lines = _log_lines(capsys)
    assert lines[0] == "regime_lab rebuild: nothing pending — statuses carried from run.json"
    assert "regime_lab evaluate dm_bear/KR ok guard=unmeasured msg=None" in lines
    assert any(line.startswith("regime_lab synthesis KR rows=1 ") for line in lines)
    for region in ("KR", "US"):
        assert (
            store.read_evaluation("dm_bear", region)["computed_at"] == "2026-12-05T21:30:00+09:00"
        )
        assert store.read_board(region)["built_at"] == "2026-12-05T21:30:00+09:00"
    # 방금 쓴 평가를 배지가 읽는다 — 감사 전이라 미측정
    assert store.read_board("KR")["rows"][0]["badge"] == {
        "kind": "unmeasured",
        "text_ko": "누수 감사 전 — 미측정",
    }


@pytest.mark.parametrize("budget, reserve", [(3600, 360.0), (240, 24.0), (100, 20.0)])
def test_build_regime_lab_engine_and_evaluation_keep_a_reserve(lab, monkeypatch, budget, reserve):
    # R7 — 엔진과 평가의 마감은 예산 − max(20초, 예산의 10%)다. 남은 예비는 종합·원장 몫
    seen = {}

    def engine(models, loader, store, options, **_):
        seen["engine"] = (time.monotonic(), options, loader)
        return []

    def evaluate(models, loader, store, audits, deadline, clock, *, now):
        seen["evaluate"] = (deadline, clock, now, loader)
        return []

    monkeypatch.setattr(bi, "_regime_run_engine", engine)
    monkeypatch.setattr(bi, "_regime_evaluate", evaluate)
    began = time.monotonic()
    lab("rebuild", budget_s=budget)
    ended = time.monotonic()

    called, options, engine_loader = seen["engine"]
    deadline, clock, now, evaluate_loader = seen["evaluate"]
    assert began + budget - reserve <= deadline <= ended + budget - reserve
    assert abs((called + options.budget_s) - deadline) < 0.05  # 엔진도 같은 마감에서 멈춘다
    assert clock is time.monotonic
    assert (options.mode, options.write_ledger) == ("rebuild", False)
    assert options.now == now == NOW_KST  # 회차 시각 하나를 엔진·평가가 같이 쓴다
    assert engine_loader is evaluate_loader and engine_loader.cap == NOW  # 같은 시점 상한 로더


def test_build_regime_lab_writes_capped_index_closes(lab, tmp_path):
    # R8 — 지역 지수 일간 종가를 같은 (시점 상한) 로더로 읽어 prices/{kr|us}.parquet에 쓴다.
    # 입력이 없는 지역은 쓰지 않는다. 합성 레이크에는 회차 시각 뒤 값(2027-03까지)도 있다
    store = RegimeStore()
    lab("rebuild", loader=_SyntheticLoader(end="2027-03-31", missing=("spx_daily",)))

    prices = store.read_prices("KR")
    closes = synthetic_daily_prices("2000-01-03", "2027-03-31")
    expected = closes[closes.index <= D("2026-12-01")]  # 12/1 종가(18:00)는 21:30 회차에 공표됐다
    assert list(prices.columns) == ["date", "close"]
    assert prices["date"].tolist() == list(expected.index)
    np.testing.assert_allclose(prices["close"].to_numpy(), expected.to_numpy())
    assert store.read_prices("US") is None
    assert not (tmp_path / "regimes" / "v1" / "prices" / "us.parquet").exists()

    kr = store.read_board("KR")
    assert kr["rows"][0]["decision_date"] <= "2026-12-01T21:30"  # R36 — 회차 뒤 판정 없음
    us = store.read_board("US")
    assert us["rows"] == []
    assert us["summaries"]["market"]["excluded"] == [
        {"model_id": "dm_bear", "reason": "input_missing"}
    ]
    # 지수가 없으면 약세장 음영도 없고 판정 못함이다(R57). KR은 합성 지수의 PS 사후 약세장이 있다
    us_shading = store.read_map("US")["market"]["shading"]
    assert (us_shading["bear_markets"], us_shading["bear_markets_available"]) == ([], False)
    kr_shading = store.read_map("KR")["market"]["shading"]
    assert kr_shading["bear_markets"] and kr_shading["bear_markets_available"] is True
    states = store.read_states_daily("KR")
    assert states["date"].max() <= D("2026-12-01")


def test_build_regime_lab_index_missing_after_good_run_marks_bear_markets_undetermined(lab):
    # R57 — 지수를 읽은 회차 뒤에 지수를 못 읽는 회차(InputMissing)가 오면, 빌더는 종가 파일을 다시 쓰지 않아 이전
    # 회차의 파일이 남는다. 지도 음영은 그 회차의 사정대로 약세장을 판정하지 못했다(False)고 써서 남은 파일과 무관하다
    store = RegimeStore()
    lab("rebuild")
    good = store.read_map("KR")["market"]["shading"]
    assert good["bear_markets"] and good["bear_markets_available"] is True
    prices = store.read_prices("KR")
    assert prices is not None

    lab("incremental", loader=_SyntheticLoader(missing=("kospi_daily",)))

    pd.testing.assert_frame_equal(store.read_prices("KR"), prices)  # 이전 회차의 종가 파일이 남는다
    kr_maps = store.read_map("KR")
    assert kr_maps  # 지도는 이번 회차가 새로 썼다
    for entry in kr_maps.values():
        assert (entry["shading"]["bear_markets"], entry["shading"]["bear_markets_available"]) == (
            [],
            False,
        )
    us = store.read_map("US")["market"]["shading"]  # 지수를 읽은 지역은 그대로 판정했다
    assert us["bear_markets"] and us["bear_markets_available"] is True


def test_build_regime_lab_states_of_a_unit_that_stopped_updating_end_at_its_built_at(
    lab, monkeypatch
):
    # 11/25 밤에 쓴 KR 단위가 12/1에는 입력이 없어 갱신되지 않았다 — 일간 상태는 run.json built_at(11/25)에서 멈춘다.
    # 월간 기한(R50)만 보면 11월 판정 기한(11/30 종가)까지 이어 칠했을 것이다
    from module.regimes import engine

    store = RegimeStore()
    monkeypatch.setattr(engine, "_now", lambda: "2026-11-25T21:35:00+09:00")
    lab("rebuild", now=D("2026-11-25 21:30"), loader=_SyntheticLoader(end="2026-11-25"))
    monkeypatch.setattr(engine, "_now", lambda: "2026-12-01T21:35:00+09:00")
    lab("incremental", loader=_SyntheticLoader(end="2026-12-01", missing=("kospi_daily",)))

    units = store.read_run()["units"]
    assert units["dm_bear/KR"]["status"] == "input_missing"
    assert units["dm_bear/KR"]["built_at"] == "2026-11-25T21:35:00+09:00"
    assert store.read_states_daily("KR")["date"].max() == D("2026-11-25")
    assert units["dm_bear/US"]["status"] == "ok"  # 이번 회차에 쓴 지역은 회차 날짜까지
    assert store.read_states_daily("US")["date"].max() == D("2026-12-01")


def test_build_regime_lab_bear_market_shading_failure_keeps_the_region(lab, monkeypatch, capsys):
    # 약세장 연표(q4_events)가 실패해도(지수 달이 빠지면 ValueError) 그 지역의 보드·일간 상태·지도·종가는 이번 회차로
    # 쓴다 — 음영만 판정 못함(bear_markets_available False, R57)으로 두고 추적을 남긴다. 그 때문에 회차가 실패하거나
    # 그날 원장이 빠지지 않는다
    from module.regimes.evaluate import signals

    store = RegimeStore()
    lab("rebuild", now=D("2026-11-28 10:00"))
    real = signals.q4_events

    def broken(price, region):
        if region == "KR":
            raise ValueError("월말 종가가 빠진 달: 2003-04")
        return real(price, region)

    monkeypatch.setattr(signals, "q4_events", broken)
    capsys.readouterr()

    lab("incremental")  # 2026-12-01 21:30 — 예외 없이 끝난다

    out = capsys.readouterr()
    lines = [line for line in out.out.splitlines() if line.startswith("regime_lab ")]
    assert (
        "regime_lab synthesis KR bear_markets failed msg=ValueError: 월말 종가가 빠진 달: 2003-04"
        in (lines)
    )
    assert "Traceback" in out.err  # 추적을 남긴다
    assert any(line.startswith("regime_lab synthesis KR rows=1 ") for line in lines)
    assert lines[-1] == "regime_lab ledger 2026-12-01 written"
    kr_maps = store.read_map("KR")
    for entry in kr_maps.values():
        shading = entry["shading"]
        assert (shading["bear_markets"], shading["bear_markets_available"]) == ([], False)
        assert (
            shading["recessions"]
            == official_spans(recession_spans("KR"), load_cycles("KR"), None)["recessions"]
        )
    assert store.read_map("US")["market"]["shading"]["bear_markets_available"] is True
    assert store.read_board("KR")["built_at"] == BUILT_AT  # 지역 종합은 이번 회차로 끝났다
    assert len(store.read_states_daily("KR")) and store.read_prices("KR") is not None


def _audits_file(path, *records):
    """leak_audits.json — records = (verdict, date)마다 dm_bear 버전 1의 기록."""
    path.write_text(
        json.dumps(
            {
                "audits": [
                    {
                        "model_id": "dm_bear",
                        "model_version": "1",
                        "verdict": verdict,
                        "audited_commit": "abc1234",
                        "date": day,
                        "report": "docs/reviews/test.md",
                    }
                    for verdict, day in records
                ]
            }
        )
    )


def test_build_regime_lab_board_badge_follows_a_fail_audit_recorded_after_the_evaluation(
    lab, monkeypatch, tmp_path
):
    # R59 — 토요일 평가는 pass 기록으로 측정값을 썼다. 그 뒤 같은 버전에 fail 기록이 들어오면 다음 증분이 평가를 다시
    # 하지 않아도 보드 배지와 그날 원장(보드 스냅샷)은 미측정이다. 저장된 evaluation.json은 측정값 그대로 남는다
    audits = tmp_path / "leak_audits.json"
    monkeypatch.setattr(gate, "DEFAULT_PATH", audits)
    _audits_file(audits, ("pass", "2026-11-28"))
    store = RegimeStore()
    lab("rebuild", now=D("2026-11-28 10:00"))
    for region in ("KR", "US"):
        assert store.read_evaluation("dm_bear", region)["e3"]["status"] == "measured"
        assert store.read_board(region)["rows"][0]["badge"]["kind"] == "measured"

    _audits_file(audits, ("pass", "2026-11-28"), ("fail", "2026-11-30"))
    lab("incremental")  # 2026-12-01 21:30

    unmeasured = {"kind": "unmeasured", "text_ko": "누수 감사 전 — 미측정"}
    snapshot = store.read_ledger(date(2026, 12, 1))
    for region in ("KR", "US"):
        assert store.read_evaluation("dm_bear", region)["e3"]["status"] == "measured"
        assert store.read_board(region)["rows"][0]["badge"] == unmeasured
        assert snapshot["boards"][region]["rows"][0]["badge"] == unmeasured


def test_build_regime_lab_unreadable_audits_show_no_measured_badge_and_fail_the_run(
    lab, monkeypatch, tmp_path, capsys
):
    # 감사 기록을 읽지 못하면 관문은 닫힌 쪽으로 실패한다 — 보드는 쓰되 측정 배지를 하나도 내지 않고(원장도 그 보드),
    # 회차는 모든 단계 뒤에 실패로 낸다(R52)
    audits = tmp_path / "leak_audits.json"
    monkeypatch.setattr(gate, "DEFAULT_PATH", audits)
    _audits_file(audits, ("pass", "2026-11-28"))
    store = RegimeStore()
    lab("rebuild", now=D("2026-11-28 10:00"))
    audits.write_text("{not json")
    capsys.readouterr()

    with pytest.raises(RuntimeError, match=r"^regime_lab: 감사 기록 실패 — ValueError: "):
        lab("incremental")

    lines = _log_lines(capsys)
    assert any(line.startswith("regime_lab audits failed msg=ValueError: ") for line in lines)
    assert lines[-1] == "regime_lab ledger 2026-12-01 written"
    snapshot = store.read_ledger(date(2026, 12, 1))
    for region in ("KR", "US"):
        board = store.read_board(region)
        assert board["built_at"] == BUILT_AT
        assert board["rows"][0]["badge"]["kind"] == "unmeasured"
        assert snapshot["boards"][region] == board


# ---- 빌더 단계 실패(R52): 무엇을 쓰고 무엇을 멈추며, 모든 단계 뒤에 RuntimeError(main은 error·종료 코드 1) --------


def _broken_audits(*args, **kwargs):
    raise ValueError("leak_audits.json: invalid JSON")


def test_build_regime_lab_evaluation_crash_still_synthesises_then_raises(lab, monkeypatch, capsys):
    # 평가 실행기가 통째로 실패해도(감사 파일을 못 읽는 등) 종합은 끝까지 하고, 그 뒤에 회차를 실패로 낸다
    store = RegimeStore()
    monkeypatch.setattr(gate, "load_audits", _broken_audits)
    with pytest.raises(
        RuntimeError, match=r"^regime_lab: 평가 실패 — ValueError: leak_audits.json"
    ):
        lab("rebuild")
    lines = _log_lines(capsys)
    failed = lines.index(
        "regime_lab evaluate failed msg=ValueError: leak_audits.json: invalid JSON"
    )
    assert [line.split(" rows=")[0] for line in lines[failed + 1 :]] == [
        # 보드 배지가 볼 감사 기록도 읽지 못했다 — 배지는 닫힌 쪽(미측정)으로 두고 종합은 이어 간다(R59)
        "regime_lab audits failed msg=ValueError: leak_audits.json: invalid JSON",
        "regime_lab synthesis KR",
        "regime_lab synthesis US",
    ]  # 평가 실패 뒤에도 종합은 두 지역 모두 했고 RuntimeError는 그다음이다
    for region in ("KR", "US"):
        assert store.read_board(region)["built_at"] == BUILT_AT
        assert store.read_evaluation("dm_bear", region) is None  # 평가 파일은 쓰지 않았다
    assert store.read_board("KR")["rows"][0]["badge"] == NO_RECORD  # 그래서 배지 근거도 없다


def test_main_records_regime_lab_error_and_exits_1_when_a_step_fails(lab, monkeypatch, tmp_path):
    # main 경로 — 단계 실패는 data_status의 regime_lab error 행과 종료 코드 1이 되고 결과표는 쓰지 않는다
    written = []
    monkeypatch.setattr(bi, "_write_status", lambda rows: written.extend(rows))
    monkeypatch.setattr(bi, "_git_head", lambda: None)
    monkeypatch.setattr(loaders, "QdataLoader", _SyntheticLoader)
    monkeypatch.setattr(gate, "load_audits", _broken_audits)
    with pytest.raises(SystemExit) as exc:
        bi.main(["--only", "regime_lab", "--regime-mode", "rebuild"])
    assert exc.value.code == 1
    [row] = written
    assert (row["dataset"], row["status"], row["as_of"], row["row_count"]) == (
        "regime_lab",
        "error",
        None,
        None,
    )
    assert row["message"] == (
        "RuntimeError: regime_lab: 평가 실패 — ValueError: leak_audits.json: invalid JSON"
        " · 감사 기록 실패 — ValueError: leak_audits.json: invalid JSON"
    )
    root = tmp_path / "regimes" / "v1"
    assert not (root / "regime_lab.parquet").exists()  # 결과표는 쓰지 않는다
    assert (root / "board" / "kr.json").exists() and (root / "board" / "us.json").exists()


def test_build_regime_lab_region_failure_keeps_other_region_and_withholds_ledger(
    lab, monkeypatch, tmp_path, capsys
):
    # 한 지역의 종합이 실패해도 다른 지역은 쓴다. 실패한 지역은 산출물을 모두 만든 뒤에 쓰므로 이전 파일이 그대로
    # 남고, 원장은 그날 한 번만 쓰므로 일부 지역만 담은 스냅샷을 남기지 않는다
    store = RegimeStore()
    lab("rebuild", now=D("2026-11-28 10:00"))
    kr_board, kr_map = store.read_board("KR"), store.read_map("KR")
    assert kr_map["market"]["months"][-1] == "2026-10"  # 11/28에는 11월 월말 종가가 아직이다
    real_map = synthesis.build_map

    def broken_kr(region, *args, **kwargs):
        if region == "KR":
            raise RuntimeError("지도 조립 실패")
        return real_map(region, *args, **kwargs)

    monkeypatch.setattr(synthesis, "build_map", broken_kr)
    capsys.readouterr()
    with pytest.raises(
        RuntimeError, match=r"^regime_lab: 종합 KR 실패 — RuntimeError: 지도 조립 실패$"
    ):
        lab("incremental")  # 2026-12-01 21:30
    lines = _log_lines(capsys)
    assert "regime_lab synthesis KR failed msg=RuntimeError: 지도 조립 실패" in lines
    assert any(line.startswith("regime_lab synthesis US rows=1 ") for line in lines)
    assert lines[-1] == "regime_lab ledger 2026-12-01 not written — 종합하지 못한 지역이 있다"
    assert store.read_board("KR") == kr_board  # 실패한 지역은 이전 보드·지도 그대로
    assert store.read_map("KR") == kr_map
    assert store.read_board("US")["built_at"] == BUILT_AT  # 다른 지역은 이번 회차로
    assert not (tmp_path / "regimes" / "v1" / "ledger").exists()

    # 고친 뒤 같은 날 다시 돌리면 그날 원장을 쓴다
    monkeypatch.setattr(synthesis, "build_map", real_map)
    lab("incremental", now=D("2026-12-01 22:30"))
    snapshot = store.read_ledger(date(2026, 12, 1))
    assert {region: board["built_at"] for region, board in snapshot["boards"].items()} == {
        "KR": "2026-12-01T22:30:00+09:00",
        "US": "2026-12-01T22:30:00+09:00",
    }
    assert store.read_map("KR")["market"]["months"][-1] == "2026-11"


def test_build_regime_lab_ledger_write_failure_raises_after_boards(
    lab, monkeypatch, tmp_path, capsys
):
    # 원장 쓰기가 실패하면 보드는 이미 쓴 채로 회차를 실패로 낸다 — 다음 회차(같은 날)가 그날 원장을 다시 시도한다
    store = RegimeStore()
    lab("rebuild", now=D("2026-11-28 10:00"))

    def broken(self, day, snapshot):
        raise OSError("S3 PutObject 실패")

    monkeypatch.setattr(RegimeStore, "write_ledger", broken)
    capsys.readouterr()
    with pytest.raises(RuntimeError, match=r"^regime_lab: 원장 실패 — OSError: S3 PutObject 실패$"):
        lab("incremental")
    lines = _log_lines(capsys)
    assert lines[-1] == "regime_lab ledger 2026-12-01 failed msg=OSError: S3 PutObject 실패"
    for region in ("KR", "US"):
        assert store.read_board(region)["built_at"] == BUILT_AT
    assert not (tmp_path / "regimes" / "v1" / "ledger").exists()
