"""regime_lab 빌더·CLI 옵션 계약."""

import json
import os
import re
import sys

import pandas as pd
import pytest

_SCRIPTS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "scripts"))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

import build_insights as bi  # noqa: E402

from module.regimes import registry  # noqa: E402
from module.regimes.engine import RunOptions, UnitResult  # noqa: E402
from module.regimes.pit import loaders  # noqa: E402
from module.regimes.store import RegimeStore  # noqa: E402
from module.regimes.testing import as_market_series, synthetic_daily_prices  # noqa: E402


@pytest.fixture(autouse=True)
def _isolated_app_data(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_DATA", str(tmp_path))


@pytest.fixture(autouse=True)
def _restore_regime_options(monkeypatch):
    monkeypatch.setattr(bi, "_REGIME_OPTIONS", None)  # main()이 바꿔도 teardown에서 복원


class _NoLake:
    """레이크를 읽지 않는 로더 — 종합이 지역 지수를 로더로 읽으므로, 가짜 엔진 테스트도 운영 레이크에 닿지 않게
    모든 키를 없는 입력으로 본다. 입력이 필요한 테스트는 QdataLoader를 다시 바꿔 끼운다."""

    def load(self, key):
        raise loaders.InputMissing(f"{key}: 테스트에는 레이크가 없다")


@pytest.fixture(autouse=True)
def _no_lake(monkeypatch):
    monkeypatch.setattr(loaders, "QdataLoader", _NoLake)


SYNTHESIS_SKIPPED = "regime_lab synthesis skipped — run.json 없음"
NOTHING_PENDING = "regime_lab rebuild: nothing pending — statuses carried from run.json"


@pytest.fixture
def only_dm_bear():
    """등록된 모델을 그대로 쓰는 테스트는 dm_bear만 등록한 레지스트리에서 돈다 — 모델이 늘어도
    단위 목록·로그 줄 수가 그대로다."""
    dm_bear = registry.get_model("dm_bear")  # isolated() 안에서는 레지스트리가 비어 있다
    with registry.isolated():
        registry.register(dm_bear)
        yield


def _unit(model_id, cadence, last_ref, status="ok", region="KR", message=None):
    return UnitResult(
        model_id=model_id,
        region=region,
        model_version="1",
        cadence=cadence,
        status=status,
        message=message,
        last_decision_date=last_ref,
        last_ref_period=last_ref,
        history_changed_rows=0,
        inputs_as_of={},
    )


def _log_lines(capsys) -> list[str]:
    return [line for line in capsys.readouterr().out.splitlines() if line.startswith("regime_lab ")]


def _summary(mode, ok=0, pending=0, failed=0, input_missing=0, skipped=0) -> str:
    counts = (
        f"ok {ok} · pending {pending} · failed {failed} · input_missing {input_missing} · "
        f"skipped {skipped}"
    )
    return rf"regime_lab {mode}: {re.escape(counts)} · elapsed \d+\.\ds"


def test_regime_lab_is_a_builder_choice():
    assert "regime_lab" in [bi._builder_name(p) for p, _, _ in bi.BUILDERS]


def test_regime_cli_defaults_and_overrides():
    a = bi._parse_args(["--only", "regime_lab"])
    assert (a.regime_mode, a.regime_budget_seconds, a.regime_reason) == ("incremental", 240, None)
    a = bi._parse_args(
        ["--only", "regime_lab", "--regime-mode", "rebuild", "--regime-budget-seconds", "3600"]
    )
    assert (a.regime_mode, a.regime_budget_seconds) == ("rebuild", 3600)


def test_build_regime_lab_passes_options_and_sets_as_of(monkeypatch):
    seen = {}

    def fake_run(models, loader, store, options, **_):
        seen["options"] = options
        return [_unit("dm_bear", "monthly", "2026-10"), _unit("x_daily", "daily", "2026-11-27")]

    monkeypatch.setattr(bi, "_regime_run_engine", fake_run)
    monkeypatch.setattr(bi, "_REGIME_OPTIONS", bi._regime_options("incremental", 240, None))
    df = bi.build_regime_lab()
    assert seen["options"].mode == "incremental"
    assert set(df["as_of"]) == {"2026-11-27"}


def test_build_regime_lab_as_of_falls_back_to_max_ok_without_daily(monkeypatch):
    units = [
        _unit("a", "monthly", "2026-09"),
        _unit("b", "monthly", "2026-10"),
        _unit("c", "monthly", "2026-12", status="failed"),
    ]
    monkeypatch.setattr(bi, "_regime_run_engine", lambda *a, **k: units)
    monkeypatch.setattr(bi, "_REGIME_OPTIONS", bi._regime_options("incremental", 240, None))
    assert set(bi.build_regime_lab()["as_of"]) == {"2026-10"}


def test_build_regime_lab_no_ok_no_failed_returns_none(monkeypatch):
    units = [
        _unit("a", "monthly", None, status="rebuild_pending"),
        _unit("b", "monthly", None, status="input_missing"),
    ]
    monkeypatch.setattr(bi, "_regime_run_engine", lambda *a, **k: units)
    monkeypatch.setattr(bi, "_REGIME_OPTIONS", bi._regime_options("incremental", 240, None))
    assert bi.build_regime_lab() is None


def test_build_regime_lab_no_ok_with_failed_raises(monkeypatch):
    units = [_unit("a", "monthly", None, status="failed"), _unit("b", "daily", None, "failed")]
    monkeypatch.setattr(bi, "_regime_run_engine", lambda *a, **k: units)
    monkeypatch.setattr(bi, "_REGIME_OPTIONS", bi._regime_options("incremental", 240, None))
    with pytest.raises(RuntimeError, match="실패 2개"):
        bi.build_regime_lab()


def _main_with_units(monkeypatch, units):
    written = []
    monkeypatch.setattr(bi, "_regime_run_engine", lambda *a, **k: units)
    monkeypatch.setattr(bi.storage, "write_parquet", lambda df, *parts, **kw: "/tmp/out")
    monkeypatch.setattr(bi, "_write_status", lambda rows: written.extend(rows))
    monkeypatch.setattr(bi, "_git_head", lambda: None)
    return written


def test_main_no_ok_no_failed_is_preserved(monkeypatch):
    written = _main_with_units(monkeypatch, [_unit("a", "monthly", None, "rebuild_pending")])
    bi.main(["--only", "regime_lab"])
    assert (written[0]["dataset"], written[0]["status"], written[0]["as_of"]) == (
        "regime_lab",
        "preserved",
        None,
    )


def test_main_no_ok_with_failed_is_error_exit_1(monkeypatch):
    written = _main_with_units(monkeypatch, [_unit("a", "monthly", None, "failed")])
    with pytest.raises(SystemExit) as exc:
        bi.main(["--only", "regime_lab"])
    assert exc.value.code == 1
    assert written[0]["status"] == "error"
    assert "실패 1개" in written[0]["message"]


def test_main_partial_failure_is_ok_with_real_as_of(monkeypatch):
    written = _main_with_units(
        monkeypatch,
        [_unit("a", "daily", "2026-11-27"), _unit("b", "monthly", None, "failed")],
    )
    bi.main(["--only", "regime_lab"])
    assert (written[0]["status"], written[0]["as_of"]) == ("ok", "2026-11-27")


def test_regime_options_not_built_for_other_builders(monkeypatch):
    def boom():
        raise AssertionError("_git_head 호출됨")

    monkeypatch.setattr(bi, "_git_head", boom)
    monkeypatch.setattr(bi, "BUILDERS", [("other.parquet", lambda: None, {})])
    monkeypatch.setattr(bi, "_write_status", lambda rows: None)
    bi.main(["--only", "other"])
    assert bi._REGIME_OPTIONS is None


def test_regime_budget_rejects_negative():
    with pytest.raises(SystemExit):
        bi._parse_args(["--only", "regime_lab", "--regime-budget-seconds", "-1"])


def test_build_regime_lab_skip_returns_none(monkeypatch):
    seen = {}

    def fake_run(models, loader, store, options, **_):
        seen["mode"] = options.mode
        return []

    monkeypatch.setattr(bi, "_regime_run_engine", fake_run)
    monkeypatch.setattr(bi, "_REGIME_OPTIONS", bi._regime_options("skip", 240, "점검"))
    assert bi.build_regime_lab() is None
    assert seen["mode"] == "skip"


def test_build_regime_lab_rebuild_without_pending_keeps_status(monkeypatch):
    from module.regimes.store import RegimeStore

    RegimeStore().write_run(
        {
            "engine_version": "1",
            "mode": "incremental",
            "units": {
                "dm_bear/KR": {
                    **_unit("dm_bear", "monthly", "2026-10").__dict__,
                    "engine_version": "1",
                },
                "x_daily/KR": {
                    **_unit("x_daily", "daily", "2026-11-27").__dict__,
                    "engine_version": "1",
                },
            },
        }
    )
    monkeypatch.setattr(bi, "_regime_run_engine", lambda *a, **k: [])
    monkeypatch.setattr(bi, "_REGIME_OPTIONS", bi._regime_options("rebuild", 3600, None))
    df = bi.build_regime_lab()
    assert len(df) == 2
    assert set(df["as_of"]) == {"2026-11-27"}
    assert set(df["status"]) == {"ok"}


def test_build_regime_lab_rebuild_without_pending_and_no_run_returns_none(monkeypatch):
    monkeypatch.setattr(bi, "_regime_run_engine", lambda *a, **k: [])
    monkeypatch.setattr(bi, "_REGIME_OPTIONS", bi._regime_options("rebuild", 3600, None))
    assert bi.build_regime_lab() is None


def test_main_records_regime_lab_status_row(monkeypatch):
    written = []
    monkeypatch.setattr(
        bi, "_regime_run_engine", lambda *a, **k: [_unit("x_daily", "daily", "2026-11-27")]
    )
    monkeypatch.setattr(bi.storage, "write_parquet", lambda df, *parts, **kw: "/tmp/out")
    monkeypatch.setattr(bi, "_write_status", lambda rows: written.extend(rows))
    monkeypatch.setattr(bi, "_git_head", lambda: None)

    bi.main(["--only", "regime_lab", "--regime-mode", "incremental"])

    assert written[0]["dataset"] == "regime_lab"
    assert written[0]["status"] == "ok"
    assert written[0]["as_of"] == "2026-11-27"
    assert bi._REGIME_OPTIONS.mode == "incremental"
    assert bi._REGIME_OPTIONS.budget_s == 240


def test_git_head_returns_none_on_failure(monkeypatch):
    import subprocess

    def boom(*a, **k):
        raise OSError("no git")

    monkeypatch.setattr(subprocess, "run", boom)
    assert bi._git_head() is None


# ---- 파이프라인 로그: 단위마다 한 줄 + 요약 한 줄 ---------------------------------------------------


def test_build_regime_lab_logs_each_unit_and_summary_incremental(monkeypatch, capsys):
    units = [
        _unit("dm_bear", "monthly", "2026-10"),
        _unit(
            "dm_bear", "monthly", None, "rebuild_pending", "US", "완결 산출물 없음 — 재구축 대기"
        ),
        _unit("x_daily", "daily", "2026-11-26", "skipped_budget", message="시간 예산 240초 소진"),
    ]
    monkeypatch.setattr(bi, "_regime_run_engine", lambda *a, **k: units)
    monkeypatch.setattr(bi, "_REGIME_OPTIONS", bi._regime_options("incremental", 240, None))
    bi.build_regime_lab()
    lines = _log_lines(capsys)
    assert lines[:3] == [
        "regime_lab incremental dm_bear/KR ok last_ref=2026-10 msg=None",
        "regime_lab incremental dm_bear/US rebuild_pending last_ref=None "
        "msg=완결 산출물 없음 — 재구축 대기",
        "regime_lab incremental x_daily/KR skipped_budget last_ref=2026-11-26 msg=시간 예산 240초 소진",
    ]
    assert re.fullmatch(_summary("incremental", ok=1, pending=1, skipped=1), lines[3])
    assert lines[4:] == [SYNTHESIS_SKIPPED]  # 가짜 엔진은 run.json을 쓰지 않는다


def test_build_regime_lab_logs_on_preserved_and_error_paths(monkeypatch, capsys):
    monkeypatch.setattr(bi, "_REGIME_OPTIONS", bi._regime_options("incremental", 240, None))
    pending = [_unit("a", "monthly", None, "rebuild_pending", message="기록 없음 — 재구축 대기")]
    monkeypatch.setattr(bi, "_regime_run_engine", lambda *a, **k: pending)
    assert bi.build_regime_lab() is None  # preserved — 그래도 로그는 남는다
    lines = _log_lines(capsys)
    assert (
        lines[0]
        == "regime_lab incremental a/KR rebuild_pending last_ref=None msg=기록 없음 — 재구축 대기"
    )
    assert re.fullmatch(_summary("incremental", pending=1), lines[1])
    assert lines[2:] == [SYNTHESIS_SKIPPED]

    failed = [_unit("a", "monthly", None, "failed", message="ValueError: 첫 줄\n둘째 줄")]
    monkeypatch.setattr(bi, "_regime_run_engine", lambda *a, **k: failed)
    with pytest.raises(RuntimeError, match="실패 1개"):
        bi.build_regime_lab()
    lines = _log_lines(capsys)
    assert (
        lines[0] == "regime_lab incremental a/KR failed last_ref=None msg=ValueError: 첫 줄 둘째 줄"
    )
    assert re.fullmatch(_summary("incremental", failed=1), lines[1])
    assert lines[2:] == [SYNTHESIS_SKIPPED]


def test_build_regime_lab_logs_rebuild_without_pending(monkeypatch, capsys, only_dm_bear):
    RegimeStore().write_run(
        {
            "units": {
                "dm_bear/KR": {**_unit("dm_bear", "monthly", "2026-10").__dict__},
                "dm_bear/US": {
                    **_unit(
                        "dm_bear", "monthly", None, "input_missing", "US", "load_prices: '^GSPC'"
                    ).__dict__
                },
            }
        }
    )
    monkeypatch.setattr(bi, "_regime_run_engine", lambda *a, **k: [])  # 대기 단위 없음
    monkeypatch.setattr(bi, "_REGIME_OPTIONS", bi._regime_options("rebuild", 3600, None))
    assert bi.build_regime_lab() is not None
    lines = _log_lines(capsys)
    assert lines[:3] == [
        NOTHING_PENDING,  # R7 — 단위 줄이 이전 run.json 기록이라는 것을 먼저 적는다
        "regime_lab rebuild dm_bear/KR ok last_ref=2026-10 msg=None",
        "regime_lab rebuild dm_bear/US input_missing last_ref=None msg=load_prices: '^GSPC'",
    ]
    assert re.fullmatch(_summary("rebuild", ok=1, input_missing=1), lines[3])
    # 대기 단위가 없어도 평가·종합은 돈다(R7) — ok 기록인데 timeline이 없으면 그 단위 평가만 실패한다
    assert lines[4] == (
        "regime_lab evaluate dm_bear/KR failed guard=None "
        "msg=ValueError: dm_bear/KR: run.json은 ok인데 timeline이 없다"
    )
    assert re.fullmatch(
        r"regime_lab evaluate: ok 0 · failed 1 · skipped 0 · elapsed \d+\.\ds", lines[5]
    )
    assert lines[6:] == [
        "regime_lab synthesis KR rows=0 counted=0 excluded=1 states=0 prices=input_missing",
        "regime_lab synthesis US rows=0 counted=0 excluded=1 states=0 prices=input_missing",
    ]


def test_build_regime_lab_logs_skip_with_preserved_last_ref(monkeypatch, capsys, only_dm_bear):
    RegimeStore().write_run(
        {"units": {"dm_bear/KR": {"status": "ok", "last_ref_period": "2026-10"}}}
    )
    modes = []
    monkeypatch.setattr(bi, "_regime_run_engine", lambda *a, **k: modes.append(a[3].mode) or [])
    monkeypatch.setattr(bi, "_REGIME_OPTIONS", bi._regime_options("skip", 240, "time_budget"))
    assert bi.build_regime_lab() is None
    assert modes == ["skip"]
    lines = _log_lines(capsys)
    assert lines[:2] == [  # 등록된 모델·지역마다 한 줄
        "regime_lab skip dm_bear/KR skipped last_ref=2026-10 msg=time_budget",
        "regime_lab skip dm_bear/US skipped last_ref=None msg=time_budget",
    ]
    assert re.fullmatch(_summary("skip", skipped=2), lines[2]) and len(lines) == 3


# ---- 기본 전체 실행은 regime_lab을 돌리지 않는다 --------------------------------------------------


def test_default_run_excludes_regime_lab(monkeypatch):
    ran = []
    monkeypatch.setattr(
        bi,
        "BUILDERS",
        [
            ("other.parquet", lambda: ran.append("other"), {}),
            ("regimes/v1/regime_lab.parquet", lambda: ran.append("regime_lab"), {}),
        ],
    )
    monkeypatch.setattr(bi, "_write_status", lambda rows: None)
    monkeypatch.setattr(bi, "_git_head", lambda: None)

    bi.main([])  # --only 없는 전체 실행(맥북 기본값 APP_DATA는 운영 S3) — 원장을 쓰지 않는다
    assert ran == ["other"] and bi._REGIME_OPTIONS is None
    ran.clear()
    bi.main(["--exclude", "other"])  # --exclude만 준 실행도 기본 전체 실행이다
    assert ran == []
    with pytest.raises(SystemExit, match="필수 빌더가 실행 대상이 아님"):
        bi.main(["--require", "regime_lab"])
    bi.main(["--only", "regime_lab"])  # 직접 고를 때만 돈다
    assert ran == ["regime_lab"]


# ---- 실제 dm_bear로 끝까지: run_engine + RegimeStore + build_regime_lab --------------------------


class _SyntheticLoader:
    """레이크 없이 dm_bear 입력을 주는 가짜 로더 — 합성 2000~2010 영업일 종가."""

    _REGION = {"kospi_daily": "KR", "spx_daily": "US"}

    def load(self, key):
        return as_market_series(key, synthetic_daily_prices(), self._REGION[key])


def test_real_dm_bear_rebuild_then_incremental(monkeypatch, tmp_path, capsys, only_dm_bear):
    monkeypatch.setattr(loaders, "QdataLoader", _SyntheticLoader)
    now = pd.Timestamp("2026-12-01 21:30")  # KST naive — 원장 날짜

    def run(mode, budget_s):
        options = RunOptions(mode=mode, budget_s=budget_s, now=now, host="h", commit="c")
        monkeypatch.setattr(bi, "_REGIME_OPTIONS", options)
        return bi.build_regime_lab()

    built = run("rebuild", 3600)
    assert built[["model_id", "region", "status"]].values.tolist() == [
        ["dm_bear", "KR", "ok"],
        ["dm_bear", "US", "ok"],
    ]
    assert set(built["as_of"]) == {"2010-12"}
    store, ledger = RegimeStore(), tmp_path / "regimes" / "v1" / "ledger"
    assert store.has_timeline("dm_bear", "KR") and store.has_timeline("dm_bear", "US")
    assert not ledger.exists()  # 재구축은 원장을 쓰지 않는다

    nightly = run("incremental", 240)
    assert nightly["status"].tolist() == ["ok", "ok"]
    assert nightly["history_changed_rows"].tolist() == [0, 0]  # 같은 입력이면 이력이 그대로다
    files = [p.relative_to(ledger).as_posix() for p in ledger.rglob("*.json")]
    assert files == ["2026/2026-12-01.json"]
    # 원장은 엔진 행이 아니라 그날 보드 스냅샷이다(Task 15, R9)
    snapshot = json.loads((ledger / files[0]).read_text())
    assert snapshot["schema"] == "board-v1"
    assert [
        (region, row["model_id"], row["ref_period"], row["unit_status"])
        for region, board in snapshot["boards"].items()
        for row in board["rows"]
    ] == [("KR", "dm_bear", "2010-12", "ok"), ("US", "dm_bear", "2010-12", "ok")]
    run_json = store.read_run()
    assert {k: u["status"] for k, u in run_json["units"].items()} == {
        "dm_bear/KR": "ok",
        "dm_bear/US": "ok",
    }
    assert run_json["mode"] == "incremental" and run_json["libraries"]["pandas"] == pd.__version__
    lines = _log_lines(capsys)
    assert "regime_lab rebuild dm_bear/US ok last_ref=2010-12 msg=None" in lines
    assert "regime_lab incremental dm_bear/KR ok last_ref=2010-12 msg=None" in lines
    assert any(re.fullmatch(_summary("incremental", ok=2), line) for line in lines)
    assert lines[-1] == "regime_lab ledger 2026-12-01 written"
