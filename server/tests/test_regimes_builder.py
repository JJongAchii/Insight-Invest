"""regime_lab 빌더·CLI 옵션 계약."""

import os
import sys

import pandas as pd
import pytest

_SCRIPTS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "scripts"))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

import build_insights as bi  # noqa: E402

from module.regimes.engine import UnitResult  # noqa: E402


@pytest.fixture(autouse=True)
def _isolated_app_data(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_DATA", str(tmp_path))


@pytest.fixture(autouse=True)
def _restore_regime_options(monkeypatch):
    monkeypatch.setattr(bi, "_REGIME_OPTIONS", None)  # main()이 바꿔도 teardown에서 복원


def _unit(model_id, cadence, last_ref, status="ok"):
    return UnitResult(
        model_id=model_id,
        region="KR",
        model_version="1",
        cadence=cadence,
        status=status,
        message=None,
        last_decision_date=last_ref,
        last_ref_period=last_ref,
        history_changed_rows=0,
        inputs_as_of={},
    )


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
