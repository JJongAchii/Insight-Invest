"""엔진 — 증분·버전 재구축·체크포인트·예산·격리. 가짜 모델 두 개와 가짜 clock으로 규칙을 고정한다."""

import json
from dataclasses import fields

import numpy as np
import pandas as pd
import pytest

from module.regimes.engine import (
    ENGINE_VERSION,
    BudgetExceeded,
    ComputeContext,
    ModelOutput,
    RunOptions,
    UnitResult,
    run_engine,
    validate_timeline,
)
from module.regimes.pit.loaders import InputMissing
from module.regimes.pit.series import PitSeries
from module.regimes.spec import (
    Cadence,
    Evidence,
    Fidelity,
    Horizon,
    InputSpec,
    Kind,
    ModelSpec,
    Question,
    SourceRef,
    StateDef,
)
from module.regimes.store import INDICATOR_COLUMNS, TIMELINE_COLUMNS, RegimeStore
from module.regimes.testing import as_market_series, synthetic_daily_prices

_KEYS = {"KR": "kospi_daily", "US": "spx_daily"}
NOW = pd.Timestamp("2026-12-01 21:30")  # KST naive


def _spec(
    model_id,
    version="1",
    regions=("KR", "US"),
    kind=Kind.RULE,
    cadence=Cadence.DAILY,
    revised_policy="same",
):
    return ModelSpec(
        id=model_id,
        version=version,
        question=Question.MARKET,
        regions=regions,
        horizon=Horizon.MARKET,
        cadence=cadence,
        kind=kind,
        name_ko="가짜 모델",
        name_en="Fake model",
        institution="Test",
        authors="T. Est",
        year=2026,
        sources=(SourceRef("test", "https://example.org", Evidence.ORIGINAL),),
        fidelity=Fidelity.F1,
        substitutions=(),
        states=(
            StateDef("bull", "강세", "Bull", "bull", "값 > 0"),
            StateDef("bear", "약세", "Bear", "bear", "값 ≤ 0"),
        ),
        score=None,
        inputs=tuple(InputSpec(_KEYS[r], _KEYS[r], f"{r.lower()}_close", "값") for r in regions),
        rule_ko="값 > 0 → 강세",
        limitations_ko=(),
        fidelity_targets=(),
        revised_policy=revised_policy,
    )


def _empty(columns):
    return pd.DataFrame({c: [] for c in columns})


class _Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def advance(self, dt):
        self.t += dt


class _DictLoader:
    def __init__(self, series):
        self.series = dict(series)
        self.calls = {}

    def load(self, key):
        self.calls[key] = self.calls.get(key, 0) + 1
        if key not in self.series:
            raise InputMissing(f"{key} 없음")
        return self.series[key]


def _loader(end="2020-06-30"):
    # 0을 오르내리는 값이라 bull·bear가 섞인다
    values = synthetic_daily_prices("2020-01-01", end) - 100.0
    return _DictLoader(
        {
            "kospi_daily": as_market_series("kospi_daily", values, "KR"),
            "spx_daily": as_market_series("spx_daily", values, "US"),
        }
    )


class _FakeRule:
    """입력 하나: 값 > 0 → bull, 아니면 bear인 일간 규칙. clock이 있으면 계산마다 tick초 전진."""

    def __init__(
        self, model_id, version="1", regions=("KR", "US"), clock=None, tick=0.0, fail=None
    ):
        self.spec = _spec(model_id, version, regions)
        self.clock, self.tick, self.fail = clock, tick, fail
        self.calls = 0

    def inputs(self, region):
        return (_KEYS[region],)

    def _states(self, values):
        return np.where(values > 0, "bull", "bear")

    def compute(self, data, ctx):
        self.calls += 1
        if self.clock is not None:
            self.clock.advance(self.tick)
        if self.fail is not None:
            raise self.fail
        obs = data[_KEYS[ctx.region]].obs
        timeline = pd.DataFrame(
            {
                "decision_date": obs["available_at"],
                "ref_period": obs["ref_period"].dt.strftime("%Y-%m-%d"),
                "mode": "realtime",
                "state": self._states(obs["value"]),
                "score": obs["value"],
                "flags": "",
                "vintage_quality": obs["quality"],
            }
        )
        indicators = pd.DataFrame(
            {
                "date": obs["ref_period"],
                "mode": "realtime",
                "indicator": "value",
                "value": obs["value"],
            }
        )
        return ModelOutput(timeline[TIMELINE_COLUMNS], indicators[INDICATOR_COLUMNS])


class _UnknownStateRule(_FakeRule):
    """명세에 없는 상태를 내는 고장 난 규칙 — validate_timeline이 막아야 한다."""

    def _states(self, values):
        return np.full(len(values), "sideways")


class _FakeEstimated:
    """prior.params에 없는 월말마다 '적합' 1회 — 적합할 때마다 가짜 clock을 10초 전진."""

    def __init__(self, clock, model_id="est", version="1", regions=("KR",)):
        self.spec = _spec(model_id, version, regions, kind=Kind.ESTIMATED, cadence=Cadence.MONTHLY)
        self.clock = clock
        self.fits = 0

    def inputs(self, region):
        return (_KEYS[region],)

    def compute(self, data, ctx):
        obs = data[_KEYS[ctx.region]].obs
        month_ends = obs.groupby(obs["ref_period"].dt.to_period("M")).tail(1)
        params = dict(ctx.prior.params) if ctx.prior is not None else {}
        for ref in month_ends["ref_period"]:
            refit = ref.strftime("%Y-%m-%d")
            if refit in params:
                continue
            if ctx.deadline is not None and ctx.clock() >= ctx.deadline:
                partial = ModelOutput(
                    _empty(TIMELINE_COLUMNS),
                    _empty(INDICATOR_COLUMNS),
                    params=dict(params),
                    complete=False,
                )
                raise BudgetExceeded(partial, f"월말 {len(params)}/{len(month_ends)}")
            self.fits += 1
            self.clock.advance(10.0)
            params[refit] = {"mean": float(obs.loc[obs["ref_period"] <= ref, "value"].mean())}
        score = month_ends["ref_period"].dt.strftime("%Y-%m-%d").map(lambda k: params[k]["mean"])
        timeline = pd.DataFrame(
            {
                "decision_date": month_ends["available_at"].to_numpy(),
                "ref_period": month_ends["ref_period"].dt.strftime("%Y-%m").to_numpy(),
                "mode": "realtime",
                "state": np.where(score > 0, "bull", "bear"),
                "score": score.to_numpy(),
                "flags": "",
                "vintage_quality": "market",
            }
        )
        return ModelOutput(timeline[TIMELINE_COLUMNS], _empty(INDICATOR_COLUMNS), params=params)


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    return RegimeStore()


def _run(models, loader, store, mode, clock=None, **options):
    options.setdefault("now", NOW)
    opts = RunOptions(mode=mode, host="test-host", commit="abc123", **options)
    return run_engine(models, loader, store, opts, clock=clock if clock is not None else _Clock())


def _statuses(results):
    return {f"{r.model_id}/{r.region}": r.status for r in results}


def test_engine_first_run_marks_new_units_rebuild_pending(store, tmp_path):
    model = _FakeRule("rule")
    results = _run([model], _loader(), store, "incremental")
    assert [(r.model_id, r.region, r.status) for r in results] == [
        ("rule", "KR", "rebuild_pending"),
        ("rule", "US", "rebuild_pending"),
    ]
    assert model.calls == 0
    assert not list(tmp_path.glob("regimes/v1/models/**/timeline.parquet"))
    assert _statuses(results) == {k: u["status"] for k, u in store.read_run()["units"].items()}
    assert not (tmp_path / "regimes/v1/ledger").exists()  # 판정이 없는 날은 원장을 쓰지 않는다


def test_engine_rebuild_then_incremental_ok(store, tmp_path):
    zeta, alpha = _FakeRule("zeta", regions=("US", "KR")), _FakeRule("alpha", regions=("KR",))
    loader = _loader()
    built = _run([zeta, alpha], loader, store, "rebuild")
    assert [(r.model_id, r.region, r.status) for r in built] == [  # 모델 id → 지역 순
        ("alpha", "KR", "ok"),
        ("zeta", "KR", "ok"),
        ("zeta", "US", "ok"),
    ]
    assert loader.calls == {"kospi_daily": 1, "spx_daily": 1}  # 같은 키는 한 실행에서 한 번만

    results = _run([zeta, alpha], loader, store, "incremental")
    assert [r.status for r in results] == ["ok", "ok", "ok"]
    last = loader.series["kospi_daily"].obs["ref_period"].max()
    by = {(r.model_id, r.region): r for r in results}
    kr, us = by[("zeta", "KR")], by[("zeta", "US")]
    # KRX 종가는 당일 18:00, 미국 종가는 다음 날 07:00(KST)에 판정할 수 있다
    assert kr.last_decision_date == (last + pd.offsets.Hour(18)).isoformat()
    assert us.last_decision_date == (last + pd.offsets.Hour(31)).isoformat()
    assert kr.last_ref_period == last.strftime("%Y-%m-%d")
    assert kr.inputs_as_of == {"kospi_daily": last.strftime("%Y-%m-%d")}
    assert (kr.model_version, kr.cadence, kr.message) == ("1", "daily", None)

    run = store.read_run()
    assert list(run) == [
        "engine_version",
        "mode",
        "started_at",
        "finished_at",
        "host",
        "commit",
        "reason",
        "units",
    ]
    assert (run["engine_version"], run["mode"], run["host"], run["commit"]) == (
        ENGINE_VERSION,
        "incremental",
        "test-host",
        "abc123",
    )
    assert list(run["units"]) == ["alpha/KR", "zeta/KR", "zeta/US"]
    unit = run["units"]["zeta/KR"]
    assert set(unit) == {f.name for f in fields(UnitResult)} | {"engine_version", "built_at"}
    assert unit["engine_version"] == ENGINE_VERSION and unit["built_at"]
    registry = json.loads((tmp_path / "regimes/v1/registry.json").read_text())
    assert [m["id"] for m in registry["models"]] == ["alpha", "zeta"]

    # 대기 단위가 없는 재구축은 계산도 쓰기도 하지 않고 []를 돌려준다
    run_before, calls_before = (tmp_path / "regimes/v1/run.json").read_text(), zeta.calls
    assert _run([zeta, alpha], loader, store, "rebuild") == []
    assert (tmp_path / "regimes/v1/run.json").read_text() == run_before
    assert zeta.calls == calls_before


def test_engine_version_bump_marks_only_that_model(store):
    loader = _loader()
    b = _FakeRule("b")
    _run([_FakeRule("a"), b], loader, store, "rebuild")

    a2 = _FakeRule("a", version="2")
    results = _run([a2, b], loader, store, "incremental")
    assert _statuses(results) == {
        "a/KR": "rebuild_pending",
        "a/US": "rebuild_pending",
        "b/KR": "ok",
        "b/US": "ok",
    }
    assert a2.calls == 0
    # 대기 중인 단위는 화면이 보이는 디스크 산출물의 버전(1)을 그대로 적는다
    assert {r.model_version for r in results if r.model_id == "a"} == {"1"}

    b_calls, units_before = b.calls, store.read_run()["units"]
    rebuilt = _run([a2, b], loader, store, "rebuild")
    assert set(_statuses(rebuilt).values()) == {"ok"}
    assert a2.calls == 2 and b.calls == b_calls  # 대기 단위만 다시 만든다
    units = store.read_run()["units"]
    assert (units["a/KR"]["model_version"], units["a/US"]["model_version"]) == ("2", "2")
    assert (units["b/KR"], units["b/US"]) == (units_before["b/KR"], units_before["b/US"])


def test_engine_budget_stops_before_next_unit(store):
    clock = _Clock()
    a = _FakeRule("a", clock=clock, tick=10.0)
    b = _FakeRule("b", regions=("KR",), clock=clock, tick=10.0)
    loader = _loader()
    built = _run([a, b], loader, store, "rebuild", clock=clock, budget_s=3600.0)
    timeline_before = store.read_timeline("b", "KR")

    results = _run([a, b], loader, store, "incremental", clock=clock, budget_s=15.0)
    assert [(r.model_id, r.region, r.status) for r in results] == [
        ("a", "KR", "ok"),
        ("a", "US", "ok"),  # 시작 시각 < deadline이면 계산한다(10초 경과)
        ("b", "KR", "skipped_budget"),  # 20초 ≥ 15초 — 시작하지 않는다
    ]
    assert b.calls == 1
    pd.testing.assert_frame_equal(store.read_timeline("b", "KR"), timeline_before)
    assert results[2].last_decision_date == built[2].last_decision_date
    assert store.read_run()["units"]["b/KR"]["status"] == "skipped_budget"


def test_engine_rebuild_budget_keeps_pending(store, tmp_path):
    clock = _Clock()
    a = _FakeRule("a", clock=clock, tick=10.0)
    b = _FakeRule("b", regions=("KR",), clock=clock, tick=10.0)
    results = _run([a, b], _loader(), store, "rebuild", clock=clock, budget_s=20.0)
    # 경계: 세 번째 단위 시작 시각 20초 == deadline이면 시작하지 않는다(clock() >= deadline)
    assert _statuses(results) == {"a/KR": "ok", "a/US": "ok", "b/KR": "rebuild_pending"}
    assert b.calls == 0
    assert not (tmp_path / "regimes/v1/models/b/KR/timeline.parquet").exists()
    assert store.read_run()["units"]["b/KR"]["status"] == "rebuild_pending"


def test_engine_checkpoint_resumes(store):
    clock = _Clock()
    model = _FakeEstimated(clock)
    loader = _loader(end="2020-05-29")  # 월말 5개(1~5월)
    n_month_ends = 5

    first = _run([model], loader, store, "rebuild", clock=clock, budget_s=25.0)
    assert [r.status for r in first] == ["checkpoint"]
    assert "모수 3개" in first[0].message and "3/5" in first[0].message  # 진행률
    assert sorted(store.read_params("est", "KR")) == ["2020-01-31", "2020-02-28", "2020-03-31"]
    assert store.read_timeline("est", "KR") is None  # 체크포인트는 params만 쓴다

    # 예산이 없는 재구축은 체크포인트 기록을 그대로 둔다
    kept = _run([model], loader, store, "rebuild", clock=clock, budget_s=0.0)
    assert [(r.status, r.message) for r in kept] == [("checkpoint", first[0].message)]
    assert model.fits == 3

    # 증분은 timeline이 없는 단위를 계산하지 않는다
    assert [r.status for r in _run([model], loader, store, "incremental", clock=clock)] == [
        "rebuild_pending"
    ]
    assert model.fits == 3

    second = _run([model], loader, store, "rebuild", clock=clock, budget_s=25.0)
    assert [r.status for r in second] == ["ok"]
    assert model.fits == n_month_ends  # 이어받아서 중복 적합이 없다
    assert len(store.read_params("est", "KR")) == n_month_ends
    assert store.read_timeline("est", "KR")["ref_period"].tolist() == [
        "2020-01",
        "2020-02",
        "2020-03",
        "2020-04",
        "2020-05",
    ]


def test_engine_version_bump_refits_estimated_model_from_scratch(store):
    clock = _Clock()
    loader = _loader(end="2020-05-29")
    v1 = _FakeEstimated(clock)
    _run([v1], loader, store, "rebuild", clock=clock)
    _run([v1], loader, store, "incremental", clock=clock)
    assert v1.fits == 5  # 증분은 저장된 모수를 이어받는다

    v2 = _FakeEstimated(clock, version="2")
    [result] = _run([v2], loader, store, "rebuild", clock=clock)
    assert result.status == "ok" and result.model_version == "2"
    assert v2.fits == 5  # 옛 버전이 쓴 모수는 prior로 넘기지 않는다


def test_engine_input_missing_isolated(store):
    full = _loader()
    a, b = _FakeRule("a"), _FakeRule("b")
    _run([a, b], full, store, "rebuild")
    timeline_before = store.read_timeline("a", "US")
    record_before = store.read_run()["units"]["a/US"]

    partial = _DictLoader({"kospi_daily": full.series["kospi_daily"]})
    results = _run([a, b], partial, store, "incremental")
    assert _statuses(results) == {
        "a/KR": "ok",
        "a/US": "input_missing",
        "b/KR": "ok",
        "b/US": "input_missing",
    }
    assert partial.calls == {"kospi_daily": 1, "spx_daily": 1}  # 없는 키도 한 번만 시도한다
    pd.testing.assert_frame_equal(store.read_timeline("a", "US"), timeline_before)
    missing = next(r for r in results if (r.model_id, r.region) == ("a", "US"))
    assert "spx_daily" in missing.message
    assert missing.last_decision_date == record_before["last_decision_date"]
    assert missing.history_changed_rows == 0


class _MutatingRule(_FakeRule):
    """받은 입력의 obs를 제자리에서 망가뜨린다 — 다른 단위가 영향을 받으면 안 된다."""

    def compute(self, data, ctx):
        data[_KEYS[ctx.region]].obs["value"] = -1.0
        return super().compute(data, ctx)


def test_engine_gives_each_unit_its_own_inputs(store):
    loader = _loader()
    clean = _FakeRule("b", regions=("KR",))
    _run([_MutatingRule("a", regions=("KR",)), clean], loader, store, "rebuild")
    assert set(store.read_timeline("a", "KR")["state"]) == {"bear"}
    expected = clean.compute(
        {"kospi_daily": loader.series["kospi_daily"]}, ComputeContext("KR", None, None, _Clock())
    ).timeline
    pd.testing.assert_frame_equal(store.read_timeline("b", "KR"), expected)
    assert set(expected["state"]) == {"bull", "bear"}


def test_engine_failure_keeps_previous_files(store):
    loader = _loader()
    models = [_FakeRule(m, regions=("KR",)) for m in ("a", "b", "c")]
    _run(models, loader, store, "rebuild")
    before = {m: store.read_timeline(m, "KR") for m in ("b", "c")}

    broken = [
        _FakeRule("a", regions=("KR",)),
        _FakeRule("b", regions=("KR",), fail=RuntimeError("boom")),
        _UnknownStateRule("c", regions=("KR",)),
    ]
    by = {r.model_id: r for r in _run(broken, loader, store, "incremental")}
    assert by["a"].status == "ok"
    assert (by["b"].status, by["b"].message) == ("failed", "RuntimeError: boom")
    assert by["c"].status == "failed" and by["c"].message.startswith("ValueError: ")
    for m in ("b", "c"):
        pd.testing.assert_frame_equal(store.read_timeline(m, "KR"), before[m])
    assert store.read_run()["units"]["b/KR"]["message"] == "RuntimeError: boom"


def test_engine_write_failure_is_recorded_as_failed(store, monkeypatch):
    loader = _loader()
    models = [_FakeRule("a", regions=("KR",)), _FakeRule("b", regions=("KR",))]
    _run(models, loader, store, "rebuild")
    real_write = store.write_unit

    def flaky(model_id, region, output):
        if model_id == "b":
            raise OSError("disk full")
        real_write(model_id, region, output)

    monkeypatch.setattr(store, "write_unit", flaky)
    results = _run(models, loader, store, "incremental")
    assert [(r.model_id, r.status, r.message) for r in results] == [
        ("a", "ok", None),
        ("b", "failed", "OSError: disk full"),
    ]
    assert store.read_run()["units"]["b/KR"]["status"] == "failed"


def test_engine_incremental_is_idempotent(store, tmp_path):
    loader = _loader()
    models = [_FakeRule("a")]
    _run(models, loader, store, "rebuild")
    now = pd.Timestamp("2026-12-01 16:00", tz="UTC")  # KST로는 2026-12-02 01:00
    first = _run(models, loader, store, "incremental", now=now)
    second = _run(models, loader, store, "incremental", now=now)
    assert [r.status for r in first + second] == ["ok"] * 4
    assert [r.history_changed_rows for r in first + second] == [0] * 4

    ledger = tmp_path / "regimes/v1/ledger"
    assert [p.relative_to(ledger).as_posix() for p in ledger.rglob("*.json")] == [
        "2026/2026-12-02.json"
    ]
    rows = json.loads((ledger / "2026/2026-12-02.json").read_text())["rows"]
    assert [(r["model_id"], r["region"]) for r in rows] == [("a", "KR"), ("a", "US")]
    timeline = store.read_timeline("a", "KR")
    last = timeline[timeline["mode"] == "realtime"].iloc[-1]
    assert rows[0] == {
        "model_id": "a",
        "region": "KR",
        "model_version": "1",
        "decision_date": last["decision_date"].isoformat(),
        "ref_period": last["ref_period"],
        "state": last["state"],
        "score": pytest.approx(last["score"]),
        "vintage_quality": "market",
    }


def test_engine_history_changed_rows_counts_revisions(store):
    model = _FakeRule("a", regions=("KR",))
    _run([model], _loader(), store, "rebuild")
    # 같은 시드라 앞 구간은 그대로이고 뒤에 행이 붙는다
    obs = _loader(end="2020-07-15").series["kospi_daily"].obs.copy()
    obs.loc[10, "value"] += 1e-9  # score만 바뀐다(1e-12 초과)
    obs.loc[20, "value"] *= -1.0  # state와 score가 바뀐다
    obs.loc[30, "value"] += 1e-13  # 1e-12 이하 — 바뀌지 않은 것으로 센다
    revised = _DictLoader({"kospi_daily": PitSeries("kospi_daily", obs)})
    [result] = _run([model], revised, store, "incremental")
    assert result.status == "ok"
    assert result.history_changed_rows == 2  # 새로 붙은 행은 이력 변경이 아니다


def test_engine_skip_mode_records_reason(store):
    loader = _loader()
    model = _FakeRule("a")
    _run([model], loader, store, "rebuild")
    before, calls, loads = store.read_run(), model.calls, dict(loader.calls)

    assert _run([model], loader, store, "skip", reason="time_budget") == []
    run = store.read_run()
    assert run["mode"] == "skip"
    assert run["reason"] == "time_budget"
    assert run["units"] == before["units"]
    assert {k: v for k, v in run.items() if k not in ("mode", "reason")} == {
        k: v for k, v in before.items() if k not in ("mode", "reason")
    }
    assert (model.calls, loader.calls) == (calls, loads)


def test_engine_write_order(store, monkeypatch):
    calls = []
    for name in ("write_unit", "write_registry", "write_run", "write_ledger"):

        def record(*args, _real=getattr(store, name), _name=name, **kwargs):
            calls.append(_name)
            return _real(*args, **kwargs)

        monkeypatch.setattr(store, name, record)
    loader = _loader()
    models = [_FakeRule("a", regions=("KR",)), _FakeRule("b", regions=("KR",))]

    _run(models, loader, store, "rebuild")  # 재구축은 원장을 쓰지 않는다
    assert calls == ["write_unit", "write_unit", "write_registry", "write_run"]
    calls.clear()
    _run(models, loader, store, "incremental")
    assert calls == ["write_unit", "write_unit", "write_registry", "write_run", "write_ledger"]
    calls.clear()
    _run(models, loader, store, "incremental", write_ledger=False)
    assert calls == ["write_unit", "write_unit", "write_registry", "write_run"]


def _timeline(**columns):
    base = {
        "decision_date": pd.to_datetime(["2020-01-02 18:00", "2020-01-03 18:00"]),
        "ref_period": ["2020-01-02", "2020-01-03"],
        "mode": ["realtime", "realtime"],
        "state": ["bull", "bear"],
        "score": [1.0, -1.0],
        "flags": ["", ""],
        "vintage_quality": ["market", "market"],
    }
    base.update(columns)
    return pd.DataFrame(base)[TIMELINE_COLUMNS]


def test_validate_timeline_rejects_revised_rows_when_policy_same():
    revised = _timeline(mode=["realtime", "revised"])
    with pytest.raises(ValueError, match="revised"):
        validate_timeline(revised, _spec("a", revised_policy="same"))
    validate_timeline(revised, _spec("a", revised_policy="separate"))
    validate_timeline(_timeline(), _spec("a"))


_DAYS = ["2020-01-02 18:00", "2020-01-03 18:00"]


@pytest.mark.parametrize(
    "frame, match",
    [
        pytest.param(_timeline().drop(columns=["flags"]), "열", id="missing-column"),
        pytest.param(_timeline()[TIMELINE_COLUMNS[::-1]], "열", id="column-order"),
        pytest.param(_timeline(state=["bull", "sideways"]), "없는 state", id="unknown-state"),
        pytest.param(_timeline(mode=["realtime", "live"]), "쓸 수 없는 mode", id="unknown-mode"),
        pytest.param(
            _timeline(decision_date=pd.to_datetime(_DAYS[::-1])), "오름차순", id="descending"
        ),
        pytest.param(
            _timeline(decision_date=pd.to_datetime(_DAYS[:1] * 2)), "중복", id="duplicate"
        ),
        pytest.param(
            _timeline(mode=["revised", "realtime"]), "오름차순", id="revised-before-realtime"
        ),
        pytest.param(_timeline(decision_date=pd.to_datetime([None, _DAYS[1]])), "NaT", id="nat"),
        pytest.param(
            _timeline(decision_date=pd.to_datetime(_DAYS).tz_localize("Asia/Seoul")),
            "naive",
            id="tz-aware",
        ),
    ],
)
def test_validate_timeline_rejects_bad_frames(frame, match):
    with pytest.raises(ValueError, match=match):
        validate_timeline(frame, _spec("a", revised_policy="separate"))


def test_run_options_rejects_unknown_mode_and_bad_budget():
    with pytest.raises(ValueError):
        RunOptions(mode="full")
    with pytest.raises(ValueError):
        RunOptions(mode="incremental", budget_s=float("nan"))
