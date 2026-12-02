"""평가 실행기 — 관문 적용 evaluation.json, 품질 구간 분리(R47), 실행 전체 개수(R48), 예산 내 처리 (ADR-0041).

합성 자료와 임시 APP_DATA만 쓴다(레이크·운영 S3 없음). 지역 지수는 손으로 만든 월 로그 수준이라 PS 사후 약세장이
2002-07 → 2003-10 하나다(test_regimes_e3.test_q4_events_from_price와 같은 수준).
"""

import dataclasses
import json
import logging
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from module.regimes import registry
from module.regimes.engine import RunOptions, run_engine
from module.regimes.evaluate.forward import forward_returns
from module.regimes.evaluate.gate import load_audits
from module.regimes.evaluate.reproduce import REPRODUCERS
from module.regimes.evaluate.runner import evaluate_all
from module.regimes.evaluate.stats import state_stats
from module.regimes.output import ModelOutput
from module.regimes.pit.loaders import InputMissing
from module.regimes.reference import load_cycles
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
    SourceRef,
    StateDef,
)
from module.regimes.store import INDICATOR_COLUMNS, TIMELINE_COLUMNS, RegimeStore
from module.regimes.testing import as_market_series, monthly_to_daily

P = lambda s: pd.Period(s, "M")  # noqa: E731
NOW = pd.Timestamp("2026-12-05 10:00")  # KST naive
COMPUTED_AT = "2026-12-05T10:00:00+09:00"
UNMEASURED = {"status": "unmeasured", "reason": "leak_audit_pending"}
NOT_APPLICABLE = {"status": "not_applicable"}
HORIZONS = (21, 63, 126, 252)
KEYS = {"KR": "kospi_daily", "US": "spx_daily"}


def _levels(knots, start="2000-01"):
    m = np.arange(knots[-1][0] + 1)
    y = np.interp(m, [k for k, _ in knots], [v for _, v in knots])
    return pd.Series(y, index=pd.period_range(start, periods=len(m), freq="M"))


# 2000-01~2005-11 영업일 종가, PS 사후 약세장 2002-07 → 2003-10 하나(포착 창 2002-04~2003-10)
DAILY = monthly_to_daily(_levels([(0, 0.0), (30, 0.60), (45, 0.15), (70, 0.65)]))
PRICES = {region: as_market_series(key, DAILY, region) for region, key in KEYS.items()}
VIX = as_market_series("vix_daily", DAILY / 10.0, "US")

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
    StateDef("stagflation", "스태그플레이션", "Stagflation", "stagflation", "성장↓ 물가↑"),
    StateDef("deflation", "디플레이션", "Deflation", "deflation", "성장↓ 물가↓"),
)


def _spec(
    model_id,
    question=Question.MARKET,
    regions=("KR", "US"),
    cadence=Cadence.DAILY,
    states=MARKET_STATES,
    variants=(),
    version="1",
):
    return ModelSpec(
        id=model_id,
        version=version,
        question=question,
        regions=regions,
        horizon=Horizon.MARKET,
        cadence=cadence,
        kind=Kind.RULE,
        name_ko="가짜 모델",
        name_en="Fake model",
        institution="Test",
        authors="T. Est",
        year=2026,
        sources=(SourceRef("test", "https://example.org", Evidence.ORIGINAL),),
        fidelity=Fidelity.F1,
        substitutions=(),
        states=states,
        score=None,
        inputs=tuple(InputSpec(KEYS[r], KEYS[r], f"{r.lower()}_close", "값") for r in regions),
        rule_ko="가짜 규칙",
        limitations_ko=(),
        fidelity_targets=(),
        variants=variants,
    )


class _Model:
    """명세와 입력 키만 가진 모델(평가는 compute를 부르지 않는다). clock이 있으면 inputs()가 tick초 민다."""

    def __init__(self, spec, inputs=None, clock=None, tick=0.0):
        self.spec = spec
        self._inputs = inputs
        self.clock, self.tick = clock, tick

    def inputs(self, region):
        if self.clock is not None:
            self.clock.t += self.tick
        return self._inputs or (KEYS[region],)


class _Loader:
    def __init__(self, series=None):
        self.series = dict(series or {"kospi_daily": PRICES["KR"], "spx_daily": PRICES["US"]})
        self.calls = []

    def load(self, key):
        self.calls.append(key)
        if key not in self.series:
            raise InputMissing(f"{key} 없음")
        return self.series[key]


class _Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def _timeline(
    region,
    states=("bull", "bear"),
    bear=("2002-06", "2003-08"),
    quality="market",
    cadence="daily",
    first=None,
    refit=False,
):
    """지역 지수의 세션마다(월간이면 그달 마지막 세션마다) 그 종가 공표 시각의 realtime 판정 행.

    bear 달(양끝 포함)은 states[1], 나머지는 states[0]이고 점수는 0.2·0.8이다. quality는 문자열이거나 달 → 품질
    함수다. first("YYYY-MM")가 있으면 그 달부터. refit이면 flags에 refit=그날(jpm_hmm 실시간 행 모양)."""
    obs = PRICES[region].obs
    days = pd.DatetimeIndex(obs["ref_period"])
    decided = pd.DatetimeIndex(obs["available_at"])
    months = days.to_period("M")
    keep = np.ones(len(days), dtype=bool)
    if cadence == "monthly":
        keep &= ~pd.Series(months).duplicated(keep="last").to_numpy()
    if first is not None:
        keep &= np.asarray(months >= P(first))
    days, decided, months = days[keep], decided[keep], months[keep]
    in_bear = np.asarray((months >= P(bear[0])) & (months <= P(bear[1])))
    refs = days.strftime("%Y-%m-%d") if cadence == "daily" else months.strftime("%Y-%m")
    quality_of = quality if callable(quality) else (lambda _: quality)
    return pd.DataFrame(
        {
            "decision_date": decided,
            "ref_period": np.asarray(refs, dtype=object),
            "mode": "realtime",
            "state": np.where(in_bear, states[1], states[0]).astype(object),
            "score": np.where(in_bear, 0.2, 0.8),
            "flags": [f"refit={day:%Y-%m-%d}" if refit else "" for day in days],
            "vintage_quality": [quality_of(month) for month in months],
        }
    )[TIMELINE_COLUMNS]


def _write_unit(store, model_id, region, timeline, variants=None):
    indicators = pd.DataFrame({column: [] for column in INDICATOR_COLUMNS})
    store.write_unit(model_id, region, ModelOutput(timeline, indicators, variants=variants or {}))


def _write_run(store, units):
    """units: {(model_id, region): (status, model_version)} → run.json 단위 기록."""
    store.write_run(
        {
            "units": {
                f"{model_id}/{region}": {
                    "model_id": model_id,
                    "region": region,
                    "status": status,
                    "model_version": version,
                }
                for (model_id, region), (status, version) in units.items()
            }
        }
    )


def _audits(tmp_path, *pairs):
    """(모델 id, 버전)마다 pass 기록을 넣은 임시 leak_audits.json을 load_audits로 읽는다."""
    path = tmp_path / "leak_audits.json"
    records = [
        {
            "model_id": model_id,
            "model_version": version,
            "verdict": "pass",
            "audited_commit": "abc1234",
            "date": "2026-12-01",
            "report": "docs/reviews/test.md",
        }
        for model_id, version in pairs
    ]
    path.write_text(json.dumps({"audits": records}))
    return load_audits(path)


def _run(store, models, audits=(), loader=None, deadline=float("inf"), clock=None):
    return evaluate_all(
        models, loader or _Loader(), store, list(audits), deadline, clock or _Clock(), now=NOW
    )


def _jpm():
    """실제 jpm_hmm 명세(Q4 일간, 수익형 목표 jpm2017_risk) + US 실시간 행과 반대 상태의 사후 행."""
    realtime = _timeline("US", states=("up", "down"), refit=True)
    revised = realtime.assign(mode="revised", state="down", flags="")
    timeline = pd.concat([realtime, revised], ignore_index=True)
    return _Model(registry.get_model("jpm_hmm").spec), timeline, realtime


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    return RegimeStore()


def _cells(e2, state):
    return {int(h): cell for h, cell in e2[state].items()}


def test_runner_writes_unmeasured_without_audit(store):
    model, timeline, realtime = _jpm()
    _write_unit(store, "jpm_hmm", "US", timeline)
    _write_run(store, {("jpm_hmm", "US"): ("ok", "1")})

    out = _run(store, [model])

    assert out == [
        {
            "model_id": "jpm_hmm",
            "region": "US",
            "status": "ok",
            "guard": "unmeasured",
            "message": None,
            "elapsed_s": 0.0,
        }
    ]
    ev = store.read_evaluation("jpm_hmm", "US")
    assert (ev["protocol"], ev["protocol_version"]) == ("ADR-0041", 1)
    assert (ev["model_id"], ev["region"], ev["model_version"]) == ("jpm_hmm", "US", "1")
    assert ev["computed_at"] == COMPUTED_AT
    assert ev["guard"] == {"status": "unmeasured", "reason": "leak_audit_pending"}
    assert ev["e2"] == UNMEASURED and ev["e3"] == UNMEASURED
    # E1은 수익형이 아니라 관문 밖 — realtime 행만 세고, 2상태 확률 모형이라 RCM까지 낸다
    assert ev["e1"] == state_stats(realtime, "daily", prob=realtime["score"], states=["up", "down"])
    assert ev["e1"]["n"] == len(realtime) and ev["e1"]["rcm"] is not None
    assert ev["sample"] == {
        "start": "2000-01-03",
        "end": "2005-11-30",
        "n_decisions": len(realtime),
        "quality_segments": [
            {
                "quality": "market",
                "start": "2000-01-03",
                "end": "2005-11-30",
                "n_decisions": len(realtime),
            }
        ],
    }
    assert ev["lag_rule"] is None
    # 수익형 재현 목표도 관문 — 자료를 읽기 전에 미측정
    assert [(t["target_id"], t["status"], t["note"]) for t in ev["e6"]] == [
        ("jpm2017_risk", "unmeasured", "leak_audit_pending")
    ]


def test_runner_measured_after_audit_record(store, tmp_path):
    model, timeline, realtime = _jpm()
    _write_unit(store, "jpm_hmm", "US", timeline)
    _write_run(store, {("jpm_hmm", "US"): ("ok", "1")})
    audits = _audits(tmp_path, ("jpm_hmm", "1"))
    loader = _Loader()

    out = _run(store, [model], audits, loader=loader)

    assert [(r["status"], r["guard"]) for r in out] == [("ok", "measured")]
    assert loader.calls == ["spx_daily"]  # 모델 입력·E2·E3가 같은 지역 지수를 한 번만 읽는다
    ev = store.read_evaluation("jpm_hmm", "US")
    assert ev["guard"] == {"status": "measured", "reason": None}
    # E2: 같은 지역 지수(spx_daily)를 자르지 않고 realtime 행에 — 기간 키는 문자열
    e2 = ev["e2"]
    expected = forward_returns(realtime, PRICES["US"], cadence="daily")
    assert (e2["status"], e2["asset"]) == ("measured", "spx_daily")
    assert [key for key in e2 if key not in ("status", "asset")] == [
        "up",
        "down",
        "all",
        "entry_rule",
        "price_kind",
        "note",
    ]
    for state in ("up", "down", "all"):
        assert list(e2[state]) == [str(h) for h in HORIZONS]
        assert _cells(e2, state) == expected[state]
    assert (e2["entry_rule"], e2["price_kind"], e2["note"]) == (
        "next_session_close",
        "price_index",
        None,
    )
    # E3: PS 사후 약세장 2002-07 → 2003-10을 2002-06에 시작한 down 에피소드가 1개월 앞서 포착
    e3 = ev["e3"]
    assert e3["status"] == "measured"
    assert (e3["n_events"], e3["caught"], e3["missed"], e3["false_alarms"]) == (1, 1, 0, 0)
    assert e3["delays"] == [-1] and e3["per_event"][0]["first_signal"] == "2002-06"
    assert (e3["start"], e3["end"], e3["pre_months"], e3["risk_off"]) == (
        "2000-01",
        "2005-11",
        3,
        "bear",
    )
    assert (e3["n_episodes"], e3["events_outside_sample"]) == (1, 0)
    # 수익형 재현 목표는 관문을 지나 원문 표본 검사에서 멈춘다(합성 자료는 1975-01~2017-04를 덮지 못한다)
    assert ev["e6"][0]["status"] == "unmeasured"
    assert ev["e6"][0]["note"] == "표본 미보유: 1975-01~2017-04 필요"


def test_runner_stops_at_deadline_keeps_old(store):
    clock = _Clock()
    model = _Model(_spec("fake"), clock=clock, tick=10.0)  # 단위 평가가 시계를 10초 민다
    for region in ("KR", "US"):
        _write_unit(store, "fake", region, _timeline(region))
    _write_run(store, {("fake", "KR"): ("ok", "1"), ("fake", "US"): ("ok", "1")})
    store.write_evaluation("fake", "US", {"old": True})

    out = evaluate_all([model], _Loader(), store, [], 5.0, clock, now=NOW)

    assert [(r["region"], r["status"]) for r in out] == [("KR", "ok"), ("US", "skipped_budget")]
    assert out[0]["elapsed_s"] == 10.0
    assert out[1]["guard"] is None and out[1]["elapsed_s"] is None
    assert "시간 예산" in out[1]["message"]
    assert store.read_evaluation("fake", "KR")["computed_at"] == COMPUTED_AT
    assert store.read_evaluation("fake", "US") == {"old": True}

    # 시작 전에 이미 deadline이면 어느 단위도 시작하지 않고 파일을 건드리지 않는다
    kr = store.read_evaluation("fake", "KR")
    late = evaluate_all(
        [model], _Loader(), store, [], 0.0, _Clock(), now=pd.Timestamp("2027-01-01")
    )
    assert [r["status"] for r in late] == ["skipped_budget", "skipped_budget"]
    assert store.read_evaluation("fake", "KR") == kr
    assert store.read_evaluation("fake", "US") == {"old": True}


def test_runner_counts_models_regions_variants(store):
    a = _Model(_spec("a_model", variants=("base", "alt1", "alt2")))
    b = _Model(_spec("b_model", regions=("US",)))
    c = _Model(_spec("c_model", regions=("KR",)))  # run.json failed — 평가 대상이 아니다
    d = _Model(_spec("d_model", regions=("KR",)))  # run.json 기록 없음 — 평가 대상이 아니다
    for region in ("KR", "US"):
        lane = _timeline(region)
        _write_unit(store, "a_model", region, lane, variants={"alt1": lane, "alt2": lane})
    _write_unit(store, "b_model", "US", _timeline("US"))
    _write_unit(store, "c_model", "KR", _timeline("KR"))
    _write_run(
        store,
        {
            ("a_model", "KR"): ("ok", "1"),
            ("a_model", "US"): ("ok", "1"),
            ("b_model", "US"): ("ok", "1"),
            ("c_model", "KR"): ("failed", "1"),
        },
    )

    out = _run(store, [d, c, b, a])

    evaluated = [("a_model", "KR"), ("a_model", "US"), ("b_model", "US")]
    assert [(r["model_id"], r["region"]) for r in out] == evaluated
    assert all(r["status"] == "ok" for r in out)
    # 실행 전체: 모델 2개, 지역 2개, 변형 레인 = a 3개 × 2지역 + b 1개 = 7 (R48)
    for model_id, region in evaluated:
        assert store.read_evaluation(model_id, region)["counts"] == {
            "models": 2,
            "regions": 2,
            "variants": 7,
        }
    assert store.read_evaluation("c_model", "KR") is None
    assert store.read_evaluation("d_model", "KR") is None
    # 기본 변형만 평가한다(R48) — 평가한 변형 이름을 남긴다
    assert store.read_evaluation("a_model", "KR")["variant"] == "base"
    assert store.read_evaluation("b_model", "US")["variant"] is None


def test_runner_lag_rule_unit_goes_to_separate_block(store, tmp_path):
    # insight_gauge 모양: Q2 일간, 모든 행 lag_rule, 입력은 지역 지수가 아니다
    spec = _spec("gauge_like", question=Question.STRESS, regions=("US",), states=STRESS_STATES)
    model = _Model(spec, inputs=("vix_daily",))
    rows = _timeline("US", states=("calm", "tense"), quality="lag_rule")
    _write_unit(store, "gauge_like", "US", rows)
    _write_run(store, {("gauge_like", "US"): ("ok", "1")})
    loader = _Loader({"spx_daily": PRICES["US"], "vix_daily": VIX})

    _run(store, [model], _audits(tmp_path, ("gauge_like", "1")), loader=loader)

    assert sorted(loader.calls) == ["spx_daily", "vix_daily"]  # 지역 지수는 입력이 아니어도 읽는다
    ev = store.read_evaluation("gauge_like", "US")
    assert ev["sample"]["quality_segments"] == [
        {
            "quality": "lag_rule",
            "start": "2000-01-03",
            "end": "2005-11-30",
            "n_decisions": len(rows),
        }
    ]
    # 배지 근거(vintage·market) 행이 없다 — E1은 빈 요약, E2는 평가할 행이 없어 None, E3는 Q2라 대상 아님
    assert ev["e1"]["n"] == 0 and ev["e1"]["time_share"] is None
    assert ev["e2"] is None and ev["e3"] == NOT_APPLICABLE
    lagged = ev["lag_rule"]
    assert set(lagged) == {"e1", "e2", "e3"}
    assert lagged["e1"] == state_stats(rows, "daily", states=["calm", "tense"])
    # E2 자산은 모델 입력이 아니라 같은 지역 지수다(E0.2)
    assert (lagged["e2"]["status"], lagged["e2"]["asset"]) == ("measured", "spx_daily")
    expected = forward_returns(rows, PRICES["US"], cadence="daily")
    assert _cells(lagged["e2"], "tense") == expected["tense"]
    assert lagged["e3"] == NOT_APPLICABLE


def test_runner_mixed_unit_splits_rows_by_quality(store, tmp_path):
    model = _Model(_spec("mixed", regions=("KR",)))
    timeline = _timeline("KR", quality=lambda m: "lag_rule" if m < P("2002-01") else "market")
    _write_unit(store, "mixed", "KR", timeline)
    _write_run(store, {("mixed", "KR"): ("ok", "1")})

    _run(store, [model], _audits(tmp_path, ("mixed", "1")))

    ev = store.read_evaluation("mixed", "KR")
    market = timeline[timeline["vintage_quality"] == "market"].reset_index(drop=True)
    lagged = timeline[timeline["vintage_quality"] == "lag_rule"].reset_index(drop=True)
    assert ev["sample"]["n_decisions"] == len(timeline)
    assert ev["sample"]["quality_segments"] == [
        {
            "quality": "lag_rule",
            "start": "2000-01-03",
            "end": lagged["ref_period"].iloc[-1],
            "n_decisions": len(lagged),
        },
        {
            "quality": "market",
            "start": market["ref_period"].iloc[0],
            "end": "2005-11-30",
            "n_decisions": len(market),
        },
    ]
    # 머리 e1~e3는 배지 근거(market) 행만 — 가격은 자르지 않은 지역 지수
    assert ev["e1"] == state_stats(market, "daily", states=["bull", "bear"])
    expected = forward_returns(market, PRICES["KR"], cadence="daily")
    for state in ("bull", "bear", "all"):
        assert _cells(ev["e2"], state) == expected[state]
    assert (ev["e3"]["start"], ev["e3"]["n_events"], ev["e3"]["caught"]) == ("2002-01", 1, 1)
    # lag_rule 행은 별도 블록 — 사건 창(2002-04~2003-10)이 그 구간(~2001-12) 밖이라 사건이 없다
    block = ev["lag_rule"]
    assert block["e1"] == state_stats(lagged, "daily", states=["bull", "bear"])
    assert (
        block["e2"]["all"]["21"]
        == forward_returns(lagged, PRICES["KR"], cadence="daily")["all"][21]
    )
    assert (block["e3"]["end"], block["e3"]["n_events"]) == ("2001-12", 0)
    assert block["e3"]["events_outside_sample"] == 1


def test_runner_gates_the_lag_rule_block_without_audit(store):
    # 관문(E0.6)은 lag_rule 블록("사후값 기반" 표, R47)에도 걸린다 — 감사 기록이 없으면 그 e2와 e3(Q4일 때)도
    # 미측정이다. E1은 수익형이 아니라 관문 밖이고, Q2의 e3는 감사와 무관하게 대상 아님이다
    mixed = _Model(_spec("mixed", regions=("KR",)))
    timeline = _timeline("KR", quality=lambda m: "lag_rule" if m < P("2002-01") else "market")
    _write_unit(store, "mixed", "KR", timeline)
    gauge_like = _Model(
        _spec("gauge_like", question=Question.STRESS, regions=("US",), states=STRESS_STATES),
        inputs=("vix_daily",),
    )
    rows = _timeline("US", states=("calm", "tense"), quality="lag_rule")
    _write_unit(store, "gauge_like", "US", rows)
    _write_run(store, {("mixed", "KR"): ("ok", "1"), ("gauge_like", "US"): ("ok", "1")})
    loader = _Loader({"kospi_daily": PRICES["KR"], "spx_daily": PRICES["US"], "vix_daily": VIX})

    out = _run(store, [mixed, gauge_like], loader=loader)

    assert [(r["model_id"], r["status"], r["guard"]) for r in out] == [
        ("gauge_like", "ok", "unmeasured"),
        ("mixed", "ok", "unmeasured"),
    ]
    ev = store.read_evaluation("mixed", "KR")
    lagged = timeline[timeline["vintage_quality"] == "lag_rule"].reset_index(drop=True)
    assert ev["e2"] == ev["e3"] == UNMEASURED
    assert ev["lag_rule"]["e2"] == ev["lag_rule"]["e3"] == UNMEASURED
    assert ev["lag_rule"]["e1"] == state_stats(lagged, "daily", states=["bull", "bear"])
    gauge = store.read_evaluation("gauge_like", "US")
    assert gauge["lag_rule"]["e2"] == UNMEASURED
    assert gauge["lag_rule"]["e3"] == NOT_APPLICABLE
    assert gauge["lag_rule"]["e1"]["n"] == len(rows)


def test_runner_e3_counts_only_events_overlapping_the_sample(store, tmp_path):
    model = _Model(_spec("late"))
    # KR은 포착 창(2002-04~2003-10)이 열린 뒤 2002-05부터, US는 저점 뒤 2004-01부터 판정한다
    _write_unit(store, "late", "KR", _timeline("KR", first="2002-05"))
    _write_unit(store, "late", "US", _timeline("US", first="2004-01"))
    _write_run(store, {("late", "KR"): ("ok", "1"), ("late", "US"): ("ok", "1")})
    audits = iter(_audits(tmp_path, ("late", "1")))  # 한 번만 도는 반복자여도 단위마다 같은 관문

    out = evaluate_all([model], _Loader(), store, audits, float("inf"), _Clock(), now=NOW)

    assert [r["guard"] for r in out] == ["measured", "measured"]
    kr = store.read_evaluation("late", "KR")["e3"]
    assert (kr["n_events"], kr["caught"], kr["delays"], kr["events_outside_sample"]) == (
        1,
        1,
        [-1],
        0,
    )
    us = store.read_evaluation("late", "US")["e3"]
    assert (us["start"], us["n_events"], us["missed"], us["false_alarms"]) == ("2004-01", 0, 0, 0)
    assert us["events_outside_sample"] == 1


@pytest.mark.parametrize("audited", [False, True])
def test_runner_e3_not_applicable_outside_market_question(store, tmp_path, audited):
    spec = _spec(
        "phase_like",
        question=Question.GROWTH_INFLATION,
        regions=("US",),
        cadence=Cadence.MONTHLY,
        states=PHASE_STATES,
    )
    rows = _timeline("US", states=("goldilocks", "reflation"), cadence="monthly")
    _write_unit(store, "phase_like", "US", rows)
    _write_run(store, {("phase_like", "US"): ("ok", "1")})
    audits = _audits(tmp_path, ("phase_like", "1")) if audited else []

    _run(store, [_Model(spec)], audits)

    ev = store.read_evaluation("phase_like", "US")
    # 사건 정의가 없는 질문은 감사와 무관하게 대상 아님(관문보다 먼저)
    assert ev["e3"] == NOT_APPLICABLE
    assert ev["e1"]["n"] == len(rows) and ev["e1"]["duration_unit"] == "months"
    if not audited:
        assert ev["e2"] == UNMEASURED
        return
    e2 = ev["e2"]
    states = ["goldilocks", "reflation", "stagflation", "deflation"]
    assert [key for key in e2 if key in states] == states  # 명세 순서, 행이 없는 상태도 싣는다
    expected = forward_returns(rows, PRICES["US"], cadence="monthly")
    assert _cells(e2, "reflation") == expected["reflation"]
    for state in ("stagflation", "deflation"):
        for h in HORIZONS:
            cell = e2[state][str(h)]
            assert set(cell) == set(e2["all"][str(h)])  # forward_returns 칸과 같은 모양
            assert (cell["n_obs"], cell["n_episodes"], cell["insufficient"]) == (0, 0, True)
            assert cell["mean"] is None and cell["ci90"] is None


def test_runner_records_failing_unit_and_continues(store, caplog):
    broken = _Model(_spec("broken", regions=("KR",)))  # run.json ok인데 timeline이 없다
    stale = _Model(_spec("stale", regions=("KR",), version="2"))  # run.json 산출물은 버전 1
    good = _Model(_spec("good", regions=("KR",)))
    _write_unit(store, "stale", "KR", _timeline("KR"))
    _write_unit(store, "good", "KR", _timeline("KR"))
    _write_run(
        store,
        {
            ("broken", "KR"): ("ok", "1"),
            ("stale", "KR"): ("ok", "1"),
            ("good", "KR"): ("ok", "1"),
        },
    )
    store.write_evaluation("broken", "KR", {"old": "broken"})

    with caplog.at_level(logging.ERROR, logger="module.regimes.evaluate.runner"):
        out = _run(store, [good, stale, broken])

    by_id = {r["model_id"]: r for r in out}
    assert [r["model_id"] for r in out] == ["broken", "good", "stale"]
    assert by_id["broken"]["status"] == "failed" and "timeline" in by_id["broken"]["message"]
    assert by_id["broken"]["message"].startswith("ValueError: ")
    assert by_id["stale"]["status"] == "failed" and "'1'" in by_id["stale"]["message"]
    assert by_id["good"]["status"] == "ok"
    # 실패한 단위의 이전 evaluation은 그대로, 성공한 단위만 새로 쓴다
    assert store.read_evaluation("broken", "KR") == {"old": "broken"}
    assert store.read_evaluation("stale", "KR") is None
    assert store.read_evaluation("good", "KR")["computed_at"] == COMPUTED_AT
    logged = " ".join(r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR)
    assert "broken/KR" in logged and "stale/KR" in logged
    assert all(r.exc_info for r in caplog.records if r.levelno >= logging.ERROR)  # 추적 포함


def test_runner_without_run_json_evaluates_nothing(store):
    assert _run(store, [_Model(_spec("fake"))]) == []
    assert store.read_evaluation("fake", "KR") is None


def _reject_constant(token):
    raise AssertionError(f"표준 JSON이 아닌 토큰 {token}")


def test_evaluation_json_round_trips(store, tmp_path, monkeypatch):
    written = {}
    write = store.write_evaluation

    def spy(model_id, region, evaluation):
        written[(model_id, region)] = evaluation
        write(model_id, region, evaluation)

    monkeypatch.setattr(store, "write_evaluation", spy)
    model, timeline, _ = _jpm()
    _write_unit(store, "jpm_hmm", "US", timeline)
    _write_run(store, {("jpm_hmm", "US"): ("ok", "1")})

    out = _run(store, [model], _audits(tmp_path, ("jpm_hmm", "1")))

    json.dumps(out, allow_nan=False)
    ev = written[("jpm_hmm", "US")]
    # 메모리 형태가 이미 JSON 기본형이다 — 문자열 키(기간 "21" 등), 리스트, NaN 없음
    assert json.loads(json.dumps(ev, allow_nan=False)) == ev
    assert store.read_evaluation("jpm_hmm", "US") == ev
    raw = (tmp_path / "regimes/v1/models/jpm_hmm/US/evaluation.json").read_text()
    assert json.loads(raw, parse_constant=_reject_constant) == ev
    assert list(ev) == [
        "protocol",
        "protocol_version",
        "model_id",
        "region",
        "model_version",
        "variant",
        "computed_at",
        "guard",
        "sample",
        "counts",
        "e1",
        "e2",
        "e3",
        "lag_rule",
        "e6",
    ]


def test_runner_hands_stored_artifacts_to_reproducers(store, tmp_path, monkeypatch):
    seen = []
    result = {
        "target_id": "runner_capture",
        "status": "qualitative",
        "computed": None,
        "expected": None,
        "tolerance_ko": "없음",
        "note": None,
    }

    def capture(ctx):
        seen.append(ctx)
        return result

    monkeypatch.setitem(REPRODUCERS, "runner_capture", capture)
    target = FidelityTarget("runner_capture", "실행기가 넘기는 맥락", "없음", "descriptive")
    spec = dataclasses.replace(
        _spec("ctx_model", regions=("US",), variants=("base", "alt")), fidelity_targets=(target,)
    )
    timeline = _timeline("US")
    indicators = pd.DataFrame(
        {
            "date": pd.to_datetime(["2001-01-31", "2001-02-28"]),
            "mode": ["realtime", "realtime"],
            "indicator": ["fast_excess_1m", "fast_excess_1m"],
            "value": [0.01, -0.02],
        }
    )[INDICATOR_COLUMNS]
    alt = timeline.iloc[:10]
    store.write_unit("ctx_model", "US", ModelOutput(timeline, indicators, variants={"alt": alt}))
    _write_run(store, {("ctx_model", "US"): ("ok", "1")})
    audits = _audits(tmp_path, ("ctx_model", "1"))

    _run(store, [_Model(spec)], audits)

    (ctx,) = seen
    assert ctx.spec is spec and ctx.region == "US"
    pd.testing.assert_frame_equal(ctx.timeline, timeline)
    # 입력은 로더가 준 그대로다(자르거나 베끼지 않는다 — R36)
    assert list(ctx.inputs) == ["spx_daily"] and ctx.inputs["spx_daily"] is PRICES["US"]
    pd.testing.assert_frame_equal(ctx.indicators, indicators)
    assert list(ctx.variants) == ["alt"]  # 비기본 변형만
    pd.testing.assert_frame_equal(ctx.variants["alt"], alt)
    pd.testing.assert_frame_equal(ctx.chronology, load_cycles("US"))
    assert list(ctx.audits) == audits
    assert store.read_evaluation("ctx_model", "US")["e6"] == [result]


def _guard_cases():
    """누수 가드의 모델별 합성 입력 — 등록 관문이 모델마다 케이스를 강제하므로 새 모델도 여기에 들어온다."""
    leakage = str(Path(__file__).parent / "regimes" / "leakage")
    if leakage not in sys.path:
        sys.path.insert(0, leakage)
    from regime_guard_cases import GUARD_CASES

    return GUARD_CASES


def test_runner_evaluates_every_registered_rule_model(store, tmp_path):
    # 엔진 → 평가(Task 15 순서)를 등록된 실제 모델에 — 추정형(jpm_hmm)은 EM이 무거워 빼고 명세 그대로 위에서 본다
    cases = _guard_cases()
    models = [m for m in registry.all_models() if m.spec.kind != Kind.ESTIMATED]
    series = {}
    for model in models:
        for region in model.spec.regions:
            for key, value in cases[model.spec.id].build_inputs(region).items():
                if key in series:  # 같은 키를 두 케이스가 다르게 만들면 한 로더로 합칠 수 없다
                    pd.testing.assert_frame_equal(series[key].obs, value.obs)
                series[key] = value
    loader = _Loader(series)
    built = run_engine(
        models, loader, store, RunOptions(mode="rebuild", budget_s=1e9, write_ledger=False)
    )
    assert {unit.status for unit in built} == {"ok"}
    audits = _audits(tmp_path, *[(m.spec.id, m.spec.version) for m in models])

    out = _run(store, models, audits, loader=loader)

    units = [(m.spec.id, r) for m in models for r in sorted(m.spec.regions)]
    assert [(r["model_id"], r["region"], r["status"]) for r in out] == [u + ("ok",) for u in units]
    for model in models:
        spec = model.spec
        for region in spec.regions:
            ev = store.read_evaluation(spec.id, region)
            assert ev["guard"]["status"] == "measured" and ev["variant"] == (
                spec.variants[0] if spec.variants else None
            )
            assert ev["counts"]["models"] == len(models)
            # 한 품질 묶음이라도 행이 있고, 행이 있는 묶음의 e2는 계산된다
            blocks = [ev] + ([ev["lag_rule"]] if ev["lag_rule"] else [])
            filled = [block for block in blocks if block["e1"]["n"] > 0]
            assert filled and all(block["e2"]["status"] == "measured" for block in filled)
            want = "measured" if spec.question == Question.MARKET else "not_applicable"
            assert all(block["e3"]["status"] == want for block in filled)
            assert [t["target_id"] for t in ev["e6"]] == (
                [t.id for t in spec.fidelity_targets] or [None]
            )
            json.dumps(ev, allow_nan=False)
