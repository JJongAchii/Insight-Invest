"""엔진 — 증분·버전 재구축·체크포인트·예산·격리. 가짜 모델 두 개와 가짜 clock으로 규칙을 고정한다."""

import json
from dataclasses import fields, replace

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
    validate_indicators,
    validate_timeline,
    validate_variants,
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
    variants=(),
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
        variants=variants,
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


class _BadIndicatorsRule(_FakeRule):
    """indicators 열이 빠진 고장 난 규칙 — validate_indicators가 막아야 한다."""

    def compute(self, data, ctx):
        out = super().compute(data, ctx)
        return ModelOutput(out.timeline, out.indicators.drop(columns=["value"]))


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
    options.setdefault("host", "test-host")
    options.setdefault("commit", "abc123")
    opts = RunOptions(mode=mode, **options)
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
        "skipped_at",
        "host",
        "commit",
        "libraries",
        "reason",
        "units",
    ]
    assert (run["engine_version"], run["mode"], run["host"], run["commit"]) == (
        ENGINE_VERSION,
        "incremental",
        "test-host",
        "abc123",
    )
    assert run["skipped_at"] is None
    # 결정성 기록(설계 §8.3): 배포판 버전, 알 수 없으면 None
    assert set(run["libraries"]) == {"pandas", "numpy", "exchange_calendars", "qdata"}
    assert run["libraries"]["pandas"] == pd.__version__
    assert run["libraries"]["numpy"] == np.__version__
    assert list(run["units"]) == ["alpha/KR", "zeta/KR", "zeta/US"]
    unit = run["units"]["zeta/KR"]
    assert set(unit) == {f.name for f in fields(UnitResult)} | {
        "engine_version",
        "built_at",
        "built_host",
        "built_commit",
    }
    assert unit["engine_version"] == ENGINE_VERSION and unit["built_at"]
    assert (unit["built_host"], unit["built_commit"]) == ("test-host", "abc123")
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
    assert [r.elapsed_s for r in results] == [10.0, 10.0, 0.0]  # 단위마다 쓴 clock 시간
    assert store.read_run()["units"]["a/US"]["elapsed_s"] == 10.0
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

    # 증분은 timeline이 없는 단위를 계산하지 않고, 체크포인트 기록(진행률)을 지우지 않는다
    nightly = _run([model], loader, store, "incremental", clock=clock)
    assert [(r.status, r.message) for r in nightly] == [("checkpoint", first[0].message)]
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


@pytest.mark.parametrize("breakage", ["compute_raises", "input_missing"])
def test_engine_version_bump_non_ok_rebuild_stays_pending(store, breakage):
    full = _loader()
    _run([_FakeRule("a", regions=("KR",))], full, store, "rebuild")
    v1_timeline = store.read_timeline("a", "KR")
    broken = _FakeRule("a", version="2", regions=("KR",))
    loader, status = _DictLoader({}), "input_missing"
    if breakage == "compute_raises":
        broken.fail, loader, status = RuntimeError("boom"), full, "failed"
    [rebuilt] = _run([broken], loader, store, "rebuild")
    assert rebuilt.status == status
    record = store.read_run()["units"]["a/KR"]
    assert (record["model_version"], record["engine_version"]) == ("1", ENGINE_VERSION)
    pd.testing.assert_frame_equal(store.read_timeline("a", "KR"), v1_timeline)

    v2 = _FakeRule("a", version="2", regions=("KR",))
    [nightly] = _run([v2], full, store, "incremental")
    # 대기로 남고 v1 timeline 위에서 v2를 돌리지 않는다
    assert nightly.status == "rebuild_pending" and v2.calls == 0
    assert f"(직전: {status} — {rebuilt.message})" in nightly.message


def test_engine_version_bump_checkpoint_stays_queued(store):
    clock = _Clock()
    loader = _loader(end="2020-05-29")
    _run([_FakeEstimated(clock)], loader, store, "rebuild", clock=clock)
    v2 = _FakeEstimated(clock, version="2")
    [first] = _run([v2], loader, store, "rebuild", clock=clock, budget_s=25.0)
    assert (first.status, first.model_version, v2.fits) == ("checkpoint", "1", 3)

    [nightly] = _run([v2], loader, store, "incremental", clock=clock)
    assert (nightly.status, nightly.message) == ("checkpoint", first.message)
    assert v2.fits == 3  # 증분은 v1 산출물 위에서 v2를 계산하지 않는다

    [done] = _run([v2], loader, store, "rebuild", clock=clock, budget_s=25.0)
    assert (done.status, done.model_version, v2.fits) == ("ok", "2", 5)  # v2 모수만 이어받았다


def test_engine_pending_message_keeps_input_missing_cause(store):
    model = _FakeRule("a", regions=("US",))
    [first] = _run([model], _DictLoader({}), store, "rebuild")
    assert first.status == "input_missing"
    for _ in range(2):  # 다음 재구축 시도 전까지는 밤이 지나도 사유가 남는다
        [nightly] = _run([model], _DictLoader({}), store, "incremental")
        assert nightly.status == "rebuild_pending"
        assert f"(직전: input_missing — {first.message})" in nightly.message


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


class _SpyRule(_FakeRule):
    """받은 입력의 마지막 공표 시각을 지역마다 적어 둔다."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.last_available = {}

    def compute(self, data, ctx):
        self.last_available[ctx.region] = max(s.obs["available_at"].max() for s in data.values())
        return super().compute(data, ctx)


def test_engine_caps_inputs_at_run_time(store):
    # 회차 시각 now 뒤에 공표되는 관측은 쓰지 않는다 — now 뒤 판정일의 행도 없다 (R36)
    loader = _loader()  # 2020-01-01~2020-06-30 영업일 — 레이크에는 now 뒤 공표값까지 있다
    # KST naive — KRX 3/31 종가(18:00)는 공표됐고 미국 3/31 종가(4/1 07:00)는 아직이다
    now = pd.Timestamp("2020-03-31 20:00")
    model = _SpyRule("a")
    by = {r.region: r for r in _run([model], loader, store, "rebuild", now=now)}
    assert {r.status for r in by.values()} == {"ok"}
    assert model.last_available == {
        "KR": pd.Timestamp("2020-03-31 18:00"),
        "US": pd.Timestamp("2020-03-31 07:00"),  # 3/30 종가
    }
    for region in ("KR", "US"):
        assert store.read_timeline("a", region)["decision_date"].max() <= now
    assert (by["KR"].last_decision_date, by["US"].last_decision_date) == (
        "2020-03-31T18:00:00",
        "2020-03-31T07:00:00",
    )
    assert by["KR"].inputs_as_of == {"kospi_daily": "2020-03-31"}  # 자른 입력의 마지막 관측일
    assert by["US"].inputs_as_of == {"spx_daily": "2020-03-30"}
    assert loader.series["kospi_daily"].obs["available_at"].max() > now  # 로더 원본은 그대로다

    # tz가 있는 now는 KST로 바꿔 자른다 — UTC 11:00 = KST 20:00
    utc = _SpyRule("b")
    _run([utc], loader, store, "rebuild", now=pd.Timestamp("2020-03-31 11:00", tz="UTC"))
    assert utc.last_available == model.last_available
    for region in ("KR", "US"):
        pd.testing.assert_frame_equal(
            store.read_timeline("b", region), store.read_timeline("a", region)
        )

    # now 앞에 공표된 관측이 없으면 입력이 없는 것이다
    early = _SpyRule("c", regions=("KR",))
    [missing] = _run([early], loader, store, "rebuild", now=pd.Timestamp("2020-01-01 17:59"))
    assert (missing.status, early.calls) == ("input_missing", 0)
    assert "kospi_daily" in missing.message and "2020-01-01 17:59" in missing.message


class _GaugeLikeRule(_FakeRule):
    """insight_gauge처럼 판정 시각을 공표 시각 이후 첫 07:00으로 올려 잡는다. 사후 이력은 따로 내고(separate) 비기본
    변형 "alt"도 같은 판정일에 낸다."""

    def __init__(self, model_id):
        super().__init__(model_id, regions=("KR",))
        self.spec = _spec(
            model_id, regions=("KR",), revised_policy="separate", variants=("base", "alt")
        )

    def compute(self, data, ctx):
        self.calls += 1
        obs = data["kospi_daily"].obs
        seven = obs["available_at"].dt.normalize() + pd.offsets.Hour(7)
        decided = seven.where(seven >= obs["available_at"], seven + pd.offsets.Day(1))
        realtime = pd.DataFrame(
            {
                "decision_date": decided,
                "ref_period": obs["ref_period"].dt.strftime("%Y-%m-%d"),
                "mode": "realtime",
                "state": np.where(obs["value"] > 0, "bull", "bear"),
                "score": obs["value"],
                "flags": "",
                "vintage_quality": obs["quality"],
            }
        )[TIMELINE_COLUMNS]
        timeline = pd.concat([realtime, realtime.assign(mode="revised")], ignore_index=True)
        indicators = pd.DataFrame(
            {
                "date": obs["ref_period"],
                "mode": "realtime",
                "indicator": "value",
                "value": obs["value"],
            }
        )[INDICATOR_COLUMNS]
        return ModelOutput(timeline, indicators, variants={"alt": realtime.copy()})


def test_engine_drops_rows_decided_after_run_time(store):
    # 입력을 회차 시각까지 잘라도(R36) 판정을 공표 뒤 첫 07:00으로 올리는 모델은 회차 뒤 판정을 낸다 — 엔진이
    # 실시간·사후 행과 변형 행에서 그것을 버린다(R53). 00:00~07:00 KST에 수동으로 돌린 회차가 그 예다
    days = pd.bdate_range("2020-01-06", "2020-01-17")
    obs = pd.DataFrame(
        {
            "ref_period": days,
            "available_at": days,  # 그날 00:00 공표(MonthlyLag처럼)
            "value": np.linspace(-1.0, 1.0, len(days)),
            "quality": "market",
        }
    )
    loader = _DictLoader({"kospi_daily": PitSeries("kospi_daily", obs)})
    model = _GaugeLikeRule("gauge")
    [night] = _run([model], loader, store, "rebuild", now=pd.Timestamp("2020-01-15 03:00"))
    assert night.status == "ok"
    timeline = store.read_timeline("gauge", "KR")
    seventh = pd.Timestamp("2020-01-14 07:00")  # 1/15 00:00 값의 판정(1/15 07:00)은 아직이다
    for mode in ("realtime", "revised"):
        lane = timeline[timeline["mode"] == mode]
        assert (len(lane), lane["decision_date"].max()) == (7, seventh)  # 1/6~1/14 영업일
    assert store.read_variant("gauge", "KR", "alt")["decision_date"].max() == seventh
    assert night.last_decision_date == "2020-01-14T07:00:00"
    # 1/15 값은 읽었다 — 판정 행만 아직이다. 지표는 판정 행이 아니라 그대로 둔다
    assert night.inputs_as_of == {"kospi_daily": "2020-01-15"}
    assert store.read_indicators("gauge", "KR")["date"].max() == pd.Timestamp("2020-01-15")

    # 07:00이 지난 회차는 그 판정을 쓴다
    [morning] = _run([model], loader, store, "incremental", now=pd.Timestamp("2020-01-15 08:00"))
    assert (morning.status, morning.last_decision_date) == ("ok", "2020-01-15T07:00:00")
    later = store.read_timeline("gauge", "KR")
    assert (later["decision_date"] <= pd.Timestamp("2020-01-15 08:00")).all()
    last_by_mode = later.groupby("mode")["decision_date"].max()
    assert last_by_mode.tolist() == [pd.Timestamp("2020-01-15 07:00")] * 2  # realtime·revised

    # 판정일이 회차 시각과 같으면 회차 뒤가 아니다 — 그 행을 쓴다
    [sharp] = _run([model], loader, store, "incremental", now=pd.Timestamp("2020-01-16 07:00"))
    assert (sharp.status, sharp.last_decision_date) == ("ok", "2020-01-16T07:00:00")


def test_engine_failure_keeps_previous_files(store):
    loader = _loader()
    models = [_FakeRule(m, regions=("KR",)) for m in ("a", "b", "c", "d")]
    _run(models, loader, store, "rebuild")
    before = {m: store.read_timeline(m, "KR") for m in ("b", "c", "d")}

    broken = [
        _FakeRule("a", regions=("KR",)),
        _FakeRule("b", regions=("KR",), fail=RuntimeError("boom")),
        _UnknownStateRule("c", regions=("KR",)),
        _BadIndicatorsRule("d", regions=("KR",)),
    ]
    by = {r.model_id: r for r in _run(broken, loader, store, "incremental")}
    assert by["a"].status == "ok"
    assert (by["b"].status, by["b"].message) == ("failed", "RuntimeError: boom")
    assert by["c"].status == "failed" and by["c"].message.startswith("ValueError: ")
    assert by["d"].status == "failed" and "indicators" in by["d"].message
    for m in ("b", "c", "d"):
        pd.testing.assert_frame_equal(store.read_timeline(m, "KR"), before[m])
    assert store.read_run()["units"]["b/KR"]["message"] == "RuntimeError: boom"


def test_engine_write_failure_is_recorded_as_failed(store, monkeypatch):
    loader = _loader()
    models = [_FakeRule("a", regions=("KR",)), _FakeRule("b", regions=("KR",))]
    _run(models, loader, store, "rebuild")
    real_write = store.write_unit

    def flaky(model_id, region, output, **kwargs):
        if model_id == "b":
            raise OSError("disk full")
        real_write(model_id, region, output, **kwargs)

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
    ledger = tmp_path / "regimes/v1/ledger"
    first = _run(models, loader, store, "incremental", now=now)
    first_bytes = (ledger / "2026/2026-12-02.json").read_bytes()
    second = _run(models, loader, store, "incremental", now=now)
    assert [r.status for r in first + second] == ["ok"] * 4
    assert [r.history_changed_rows for r in first + second] == [0] * 4

    assert [p.relative_to(ledger).as_posix() for p in ledger.rglob("*.json")] == [
        "2026/2026-12-02.json"
    ]
    assert (ledger / "2026/2026-12-02.json").read_bytes() == first_bytes  # recorded_at까지 그대로
    rows = json.loads(first_bytes)["rows"]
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


def test_engine_writes_only_new_params(store, monkeypatch):
    from module.regimes import store as store_module

    written = []
    real_write_json = store_module.storage.write_json

    def spy(obj, *parts):
        if "params" in parts:
            written.append(parts[-1])
        return real_write_json(obj, *parts)

    monkeypatch.setattr(store_module.storage, "write_json", spy)
    clock = _Clock()
    model = _FakeEstimated(clock)
    _run([model], _loader(end="2020-05-29"), store, "rebuild", clock=clock)
    assert written == [f"{d}.json" for d in _MONTH_ENDS] + ["_all.json"]  # 재추정 파일 뒤에 색인
    written.clear()
    for _ in range(2):
        [result] = _run([model], _loader(end="2020-05-29"), store, "incremental", clock=clock)
        assert result.status == "ok"
    assert written == []  # 새 재추정이 없으면 params 파일도 색인도 다시 쓰지 않는다
    [result] = _run([model], _loader(end="2020-06-30"), store, "incremental", clock=clock)
    # 새 월말 하나와 색인만 쓴다
    assert result.status == "ok" and written == ["2020-06-30.json", "_all.json"]


_MONTH_ENDS = ["2020-01-31", "2020-02-28", "2020-03-31", "2020-04-30", "2020-05-29"]


def _envelope(body, version="1"):
    return {"model_version": version, "engine_version": ENGINE_VERSION, "params": body}


def _index(tmp_path, model_id="est", region="KR"):
    path = tmp_path / "regimes/v1/models" / model_id / region / "params/_all.json"
    return json.loads(path.read_text())


def test_engine_params_index_holds_every_current_version_refit(store, tmp_path):
    clock = _Clock()
    model = _FakeEstimated(clock)
    _run([model], _loader(end="2020-05-29"), store, "rebuild", clock=clock)
    index = _index(tmp_path)
    assert list(index) == _MONTH_ENDS
    # 색인 본문은 재추정 파일과 같은 버전 봉투다
    for refit in _MONTH_ENDS:
        per_file = tmp_path / f"regimes/v1/models/est/KR/params/{refit}.json"
        assert index[refit] == json.loads(per_file.read_text())

    # 증분: 이미 있던 재추정(prior.params)과 새 월말을 함께 담는다
    [result] = _run([model], _loader(end="2020-06-30"), store, "incremental", clock=clock)
    assert result.status == "ok" and list(_index(tmp_path)) == [*_MONTH_ENDS, "2020-06-30"]

    # 버전을 올린 재구축은 새 버전 모수만 색인에 둔다
    v2 = _FakeEstimated(clock, version="2")
    [rebuilt] = _run([v2], _loader(end="2020-06-30"), store, "rebuild", clock=clock)
    assert rebuilt.status == "ok"
    assert {body["model_version"] for body in _index(tmp_path).values()} == {"2"}


def test_engine_checkpoint_writes_params_index(store, tmp_path):
    clock = _Clock()
    model = _FakeEstimated(clock)
    loader = _loader(end="2020-05-29")
    [first] = _run([model], loader, store, "rebuild", clock=clock, budget_s=25.0)
    assert first.status == "checkpoint"
    index = _index(tmp_path)
    assert list(index) == _MONTH_ENDS[:3]
    assert all(body == _envelope(body["params"]) for body in index.values())
    [second] = _run([model], loader, store, "rebuild", clock=clock, budget_s=25.0)
    assert second.status == "ok" and list(_index(tmp_path)) == _MONTH_ENDS
    assert model.fits == len(_MONTH_ENDS)  # 색인으로 이어받아 다시 적합하지 않는다


def test_engine_reads_params_through_the_index_once(store, monkeypatch):
    clock = _Clock()
    model = _FakeEstimated(clock)
    _run([model], _loader(end="2020-05-29"), store, "rebuild", clock=clock)
    from module.regimes import store as store_module

    params_reads = []
    real_read_json = store_module.storage.read_json

    def spy(*parts):
        if "params" in parts:
            params_reads.append(parts[-1])
        return real_read_json(*parts)

    monkeypatch.setattr(store_module.storage, "read_json", spy)
    [result] = _run([model], _loader(end="2020-05-29"), store, "incremental", clock=clock)
    assert result.status == "ok" and model.fits == len(_MONTH_ENDS)
    assert params_reads == ["_all.json"]  # 재추정 파일 다섯 개가 아니라 색인 하나


def test_engine_noop_rebuild_does_not_read_timelines(store, monkeypatch, tmp_path):
    loader = _loader()
    models = [_FakeRule("a")]
    _run(models, loader, store, "rebuild")
    run_before = (tmp_path / "regimes/v1/run.json").read_text()
    reads = []

    def transient(*args, **kwargs):
        reads.append(args)
        raise OSError("transient")

    monkeypatch.setattr(store, "read_timeline", transient)
    assert _run(models, loader, store, "rebuild") == []
    assert reads == []  # 대기 여부는 존재만 보고 정한다 — 계산하지 않는 단위는 읽지 않는다
    monkeypatch.setattr(store, "has_timeline", transient)
    assert _run(models, loader, store, "rebuild") == []  # 판단하지 못하면 기록을 건드리지 않는다
    assert (tmp_path / "regimes/v1/run.json").read_text() == run_before

    # 증분은 그 단위만 failed로 남긴다(다음 밤에 다시 본다)
    results = _run(models, loader, store, "incremental")
    assert {(r.status, r.message) for r in results} == {("failed", "OSError: transient")}


def test_engine_records_built_host_and_commit(store):
    loader = _loader()
    a, b = _FakeRule("a", regions=("KR",)), _FakeRule("b", regions=("KR",))
    _run([a, b], loader, store, "rebuild", host="h1", commit="c1")
    b.fail = RuntimeError("boom")
    _run([a, b], loader, store, "incremental", host="h2", commit="c2")
    c = _FakeRule("c", regions=("KR",))
    _run([a, b, c], loader, store, "rebuild", host="h3", commit="c3")
    units = store.read_run()["units"]
    built = {k: (u["built_host"], u["built_commit"]) for k, u in units.items()}
    assert built == {
        "a/KR": ("h2", "c2"),  # 증분이 다시 만든 파일
        "b/KR": ("h1", "c1"),  # 실패한 단위는 파일을 만든 회차를 그대로 둔다
        "c/KR": ("h3", "c3"),  # 재구축이 새로 만든 단위
    }
    assert (store.read_run()["host"], store.read_run()["commit"]) == ("h3", "c3")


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
    # started_at·finished_at은 마지막 계산 회차의 것이다 — skip 시각은 skipped_at에 따로 적는다
    assert before["skipped_at"] is None
    assert pd.Timestamp(run["skipped_at"]) >= pd.Timestamp(before["finished_at"])
    assert (run["started_at"], run["finished_at"]) == (before["started_at"], before["finished_at"])
    changed = ("mode", "reason", "skipped_at")
    assert {k: v for k, v in run.items() if k not in changed} == {
        k: v for k, v in before.items() if k not in changed
    }
    assert (model.calls, loader.calls) == (calls, loads)


def test_engine_library_versions_are_best_effort(monkeypatch):
    from importlib import metadata

    from module.regimes import engine

    real = metadata.version

    def version(name):
        if name == "qdata":
            raise metadata.PackageNotFoundError(name)
        return real(name)

    monkeypatch.setattr(metadata, "version", version)
    versions = engine._library_versions()
    assert versions["qdata"] is None  # 설치 정보가 없으면 None — 실행은 막지 않는다
    assert versions["pandas"] == pd.__version__


def test_engine_skip_without_previous_run_writes_an_empty_record(store):
    assert _run([_FakeRule("a")], _loader(), store, "skip", reason="time_budget") == []
    run = store.read_run()
    assert (run["mode"], run["reason"], run["units"]) == ("skip", "time_budget", {})
    assert (run["started_at"], run["finished_at"]) == (None, None)
    assert run["skipped_at"] and set(run["libraries"]) >= {"pandas", "numpy"}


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
        pytest.param(
            _timeline(ref_period=[None, "2020-01-03"]), "ref_period", id="null-ref-period"
        ),
        pytest.param(
            _timeline(vintage_quality=[None, "market"]), "vintage_quality", id="null-quality"
        ),
        pytest.param(
            _timeline(vintage_quality=["market", "exact"]), "vintage_quality", id="unknown-quality"
        ),
    ],
)
def test_validate_timeline_rejects_bad_frames(frame, match):
    with pytest.raises(ValueError, match=match):
        validate_timeline(frame, _spec("a", revised_policy="separate"))


@pytest.mark.parametrize(
    "cadence, refs",
    [
        pytest.param(Cadence.DAILY, ["2020-01", "2020-02"], id="daily-month"),
        pytest.param(Cadence.DAILY, ["2020-1-2", "2020-01-03"], id="daily-unpadded"),
        pytest.param(Cadence.DAILY, ["2020-02-30", "2020-03-02"], id="daily-no-such-day"),
        pytest.param(Cadence.DAILY, ["2020-01-02 00:00:00", "2020-01-03"], id="daily-with-time"),
        pytest.param(
            Cadence.DAILY, list(pd.to_datetime(["2020-01-02", "2020-01-03"])), id="daily-timestamp"
        ),
        pytest.param(Cadence.MONTHLY, ["2020-01-31", "2020-02-29"], id="monthly-day"),
        pytest.param(Cadence.MONTHLY, ["2020-1", "2020-02"], id="monthly-unpadded"),
        pytest.param(Cadence.MONTHLY, ["2020-12", "2020-13"], id="monthly-no-such-month"),
    ],
)
def test_validate_timeline_rejects_ref_period_format_of_cadence(cadence, refs):
    with pytest.raises(ValueError, match=f"{cadence.value} 모델의 ref_period는"):
        validate_timeline(_timeline(ref_period=refs), _spec("a", cadence=cadence))


@pytest.mark.parametrize(
    "cadence, refs",
    [
        (Cadence.DAILY, ["2020-01-02", "2020-01-03"]),
        (Cadence.MONTHLY, ["2020-01", "2020-02"]),
        (Cadence.WEEKLY, ["2020-W01", "2020-W02"]),  # 주간·분기는 아직 형식을 보지 않는다
        (Cadence.QUARTERLY, ["2020Q1", "2020Q2"]),
    ],
)
def test_validate_timeline_accepts_ref_period_format_of_cadence(cadence, refs):
    validate_timeline(_timeline(ref_period=refs), _spec("a", cadence=cadence))


def test_validate_timeline_checks_ref_period_under_copy_on_write():
    # pandas 3는 copy-on-write가 기본이다 — to_numpy()가 읽기 전용 배열을 주므로 그 배열에 쓰면 깨진다
    daily, monthly = _spec("a", cadence=Cadence.DAILY), _spec("a", cadence=Cadence.MONTHLY)
    with pd.option_context("mode.copy_on_write", True):
        validate_timeline(_timeline(), daily)
        validate_timeline(_timeline(ref_period=["2020-01", "2020-02"]), monthly)
        with pytest.raises(ValueError, match="daily 모델의 ref_period는"):
            validate_timeline(_timeline(ref_period=["2020-01-02", "2020-02-30"]), daily)


_VARIANTS = (
    "base",
    "alt",
    "wide",
)  # 첫 원소가 기본 변형 — timeline에 담고 variants에는 넣지 않는다


def test_validate_variants_accepts_every_non_default_variant():
    spec = _spec("a", revised_policy="separate", variants=_VARIANTS)
    # 아직 행이 없는 변형도 timeline 모양의 빈 표로 낸다
    validate_variants({"alt": _timeline(), "wide": _timeline().iloc[:0]}, spec)
    validate_variants({}, _spec("a"))  # 변형이 없는 모델


@pytest.mark.parametrize(
    "variants, match",
    [
        pytest.param({"alt": _timeline()}, r"빠진 변형 \['wide'\]", id="missing"),
        pytest.param(
            {"alt": _timeline(), "wide": _timeline(), "base": _timeline()},
            r"남는 변형 \['base'\]",
            id="default-in-variants",
        ),
        pytest.param(
            {"alt": _timeline(), "wide": _timeline(), "zoom": _timeline()},
            r"남는 변형 \['zoom'\]",
            id="unknown-name",
        ),
        pytest.param(
            {"alt": _timeline(mode=["realtime", "revised"]), "wide": _timeline()},
            r"variants\['alt'\]에는 realtime 행만",
            id="revised-rows",
        ),
        pytest.param(
            {"alt": _timeline(), "wide": _timeline(state=["bull", "sideways"])},
            r"variants\['wide'\].*없는 state",
            id="broken-frame",
        ),
        pytest.param(
            {"alt": _timeline(ref_period=["2020-01", "2020-02"]), "wide": _timeline()},
            r"variants\['alt'\].*ref_period",
            id="ref-period-format",
        ),
    ],
)
def test_validate_variants_rejects_bad_variants(variants, match):
    with pytest.raises(ValueError, match=match):
        validate_variants(variants, _spec("a", revised_policy="separate", variants=_VARIANTS))


def test_validate_variants_rejects_variants_of_a_model_without_them():
    with pytest.raises(ValueError, match=r"남는 변형 \['alt'\]"):
        validate_variants({"alt": _timeline()}, _spec("a"))


class _VariantRule(_FakeRule):
    """변형 alt·wide도 내는 일간 규칙(KR). drop에 준 변형은 빠뜨린다(고장 난 모델)."""

    def __init__(self, model_id, drop=None):
        super().__init__(model_id, regions=("KR",))
        self.spec = replace(self.spec, variants=_VARIANTS)
        self.drop = drop

    def compute(self, data, ctx):
        out = super().compute(data, ctx)
        names = [name for name in self.spec.variants[1:] if name != self.drop]
        return ModelOutput(out.timeline, out.indicators, variants={n: out.timeline for n in names})


def test_engine_writes_every_variant_and_fails_a_unit_missing_one(store, tmp_path):
    results = _run(
        [_VariantRule("good"), _VariantRule("gap", drop="wide")], _loader(), store, "rebuild"
    )
    assert _statuses(results) == {"gap/KR": "failed", "good/KR": "ok"}
    gap = next(r for r in results if r.model_id == "gap")
    assert "variants" in gap.message and "wide" in gap.message
    units = tmp_path / "regimes" / "v1" / "models"
    assert sorted(p.name for p in (units / "good" / "KR" / "variants").iterdir()) == [
        "alt.parquet",
        "wide.parquet",
    ]
    assert not (units / "gap" / "KR").exists()  # 계약을 어긴 단위는 아무 파일도 쓰지 않는다


def _indicators(**columns):
    base = {
        "date": pd.to_datetime(["2020-01-02", "2020-01-03"]),
        "mode": ["realtime", "realtime"],
        "indicator": ["value", "value"],
        "value": [1.0, -1.0],
    }
    base.update(columns)
    return pd.DataFrame(base)[INDICATOR_COLUMNS]


@pytest.mark.parametrize(
    "frame, policy, match",
    [
        pytest.param(_indicators().drop(columns=["value"]), "separate", "열", id="missing-column"),
        pytest.param(_indicators()[INDICATOR_COLUMNS[::-1]], "separate", "열", id="column-order"),
        pytest.param(
            _indicators(mode=["realtime", "live"]), "separate", "쓸 수 없는 mode", id="unknown-mode"
        ),
        pytest.param(
            _indicators(mode=["realtime", "revised"]), "same", "쓸 수 없는 mode", id="revised-same"
        ),
    ],
)
def test_validate_indicators_rejects_bad_frames(frame, policy, match):
    with pytest.raises(ValueError, match=match):
        validate_indicators(frame, _spec("a", revised_policy=policy))


def test_validate_indicators_accepts_valid_frames():
    validate_indicators(_indicators(), _spec("a"))
    validate_indicators(
        _indicators(mode=["realtime", "revised"]), _spec("a", revised_policy="separate")
    )


def test_run_options_rejects_unknown_mode_and_bad_budget():
    with pytest.raises(ValueError):
        RunOptions(mode="full")
    with pytest.raises(ValueError):
        RunOptions(mode="incremental", budget_s=float("nan"))
