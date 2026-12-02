import json
from datetime import date

import numpy as np
import pandas as pd
import pytest

from module.regimes.output import ModelOutput
from module.regimes.store import INDICATOR_COLUMNS, TIMELINE_COLUMNS, RegimeStore


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    return RegimeStore()


def _output(complete=True):
    timeline = pd.DataFrame(
        {
            "decision_date": pd.to_datetime(["2008-11-01 07:00", "2008-12-01 07:00"]),
            "ref_period": ["2008-10-31", "2008-11"],
            "mode": ["realtime", "backfill"],
            "state": ["bear", "bull"],
            "score": [np.nan, 0.5],
            "flags": ["", "x"],
            "vintage_quality": ["exact", "revised"],
        }
    )[TIMELINE_COLUMNS]
    indicators = pd.DataFrame(
        {
            "date": pd.to_datetime(["2008-10-31"]),
            "mode": ["realtime"],
            "indicator": ["ret"],
            "value": [-0.1],
        }
    )[INDICATOR_COLUMNS]
    return ModelOutput(
        timeline=timeline,
        indicators=indicators,
        params={"2009-01-30": {"a": 1}},
        variants={"alt": timeline.copy()},
        complete=complete,
    )


def test_write_unit_then_read_timeline_round_trips(store):
    out = _output()
    store.write_unit("dm_bear", "us", out)
    got = store.read_timeline("dm_bear", "us")
    assert list(got.columns) == TIMELINE_COLUMNS
    assert got["decision_date"].dtype == out.timeline["decision_date"].dtype
    assert got["decision_date"].iloc[0] == pd.Timestamp("2008-11-01 07:00")
    assert np.isnan(got["score"].iloc[0])
    assert got["ref_period"].tolist() == ["2008-10-31", "2008-11"]
    pd.testing.assert_frame_equal(got, out.timeline)
    assert store.read_params("dm_bear", "us") == {"2009-01-30": {"a": 1}}


def test_incomplete_output_writes_params_only(store, tmp_path):
    store.write_unit("dm_bear", "us", _output(complete=False))
    base = tmp_path / "regimes/v1/models/dm_bear/us"
    assert (base / "params/2009-01-30.json").exists()
    assert not (base / "timeline.parquet").exists()
    assert not (base / "indicators.parquet").exists()
    assert not (base / "variants").exists()
    assert store.read_timeline("dm_bear", "us") is None


def _spy_writes(monkeypatch):
    from module.regimes import store as store_module

    written = []
    real_parquet, real_json = store_module.storage.write_parquet, store_module.storage.write_json

    def parquet(df, *parts, **kwargs):
        written.append("/".join(parts[-2:]) if parts[-2] == "variants" else parts[-1])
        return real_parquet(df, *parts, **kwargs)

    def write_json(obj, *parts):
        written.append("/".join(parts[-2:]))
        return real_json(obj, *parts)

    monkeypatch.setattr(store_module.storage, "write_parquet", parquet)
    monkeypatch.setattr(store_module.storage, "write_json", write_json)
    return written


def test_write_unit_writes_timeline_last(store, monkeypatch):
    # 끊겨도 새 timeline 옆에 낡은 indicators·variants가 남지 않게 timeline을 맨 마지막에 쓴다
    written = _spy_writes(monkeypatch)
    store.write_unit("dm_bear", "us", _output())
    assert written == [
        "params/2009-01-30.json",
        "indicators.parquet",
        "variants/alt.parquet",
        "timeline.parquet",
    ]


def test_write_unit_interrupted_before_timeline_keeps_previous_timeline(store, monkeypatch):
    first = _output()
    store.write_unit("dm_bear", "us", first)
    from module.regimes import store as store_module

    real_parquet = store_module.storage.write_parquet

    def fail_on_timeline(df, *parts, **kwargs):
        if parts[-1] == "timeline.parquet":
            raise OSError("connection reset")
        return real_parquet(df, *parts, **kwargs)

    monkeypatch.setattr(store_module.storage, "write_parquet", fail_on_timeline)
    second = _output()
    second.timeline["state"] = ["bull", "bear"]
    with pytest.raises(OSError):
        store.write_unit("dm_bear", "us", second)
    pd.testing.assert_frame_equal(store.read_timeline("dm_bear", "us"), first.timeline)


def test_incomplete_output_write_order_is_params_only(store, monkeypatch):
    written = _spy_writes(monkeypatch)
    store.write_unit("dm_bear", "us", _output(complete=False))
    assert written == ["params/2009-01-30.json"]


def test_has_timeline_tracks_complete_writes(store):
    assert store.has_timeline("dm_bear", "us") is False
    store.write_unit("dm_bear", "us", _output(complete=False))
    assert store.has_timeline("dm_bear", "us") is False  # params만 쓴 체크포인트
    store.write_unit("dm_bear", "us", _output())
    assert store.has_timeline("dm_bear", "us") is True


def test_missing_reads_return_none_or_empty(store):
    assert store.read_run() is None
    assert store.read_timeline("x", "kr") is None
    assert store.read_params("x", "kr") == {}


def test_run_and_registry(store, tmp_path):
    store.write_run({"status": "ok"})
    assert store.read_run() == {"status": "ok"}
    store.write_registry([])
    reg = json.loads((tmp_path / "regimes/v1/registry.json").read_text())
    assert reg == {"version": 1, "models": []}


def test_ledger_never_overwrites(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    store = RegimeStore()
    assert store.write_ledger(date(2026, 12, 1), {"rows": [1]}) is True
    assert store.write_ledger(date(2026, 12, 1), {"rows": [2]}) is False
    assert json.loads((tmp_path / "regimes/v1/ledger/2026/2026-12-01.json").read_text())[
        "rows"
    ] == [1]


def test_read_run_and_timeline_propagate_store_errors(store, monkeypatch):
    def boom(*a, **k):
        raise PermissionError("denied")

    monkeypatch.setattr("module.regimes.store.storage.read_json", boom)
    monkeypatch.setattr("module.regimes.store.storage.read_parquet", boom)
    with pytest.raises(PermissionError):
        store.read_run()
    with pytest.raises(PermissionError):
        store.read_timeline("dm_bear", "us")


def test_read_params_lists_only_json_files(store, tmp_path):
    d = tmp_path / "regimes/v1/models/dm_bear/us/params"
    d.mkdir(parents=True)
    (d / "2009-01-30.json").write_text('{"a": 1}')
    (d / "2010-01-29.json").write_text('{"a": 2}')
    (d / "notes.txt").write_text("x")
    assert store.read_params("dm_bear", "us") == {
        "2009-01-30": {"a": 1},
        "2010-01-29": {"a": 2},
    }


# ---- params 색인(_all.json) — 야간 증분이 재추정 파일 수백 개를 하나씩 읽지 않게 한다(R5) ----------


def test_write_unit_writes_params_index_after_refit_files(store, monkeypatch):
    written = _spy_writes(monkeypatch)
    index = {"2008-12-31": {"a": 0}, "2009-01-30": {"a": 1}}
    store.write_unit("est", "us", _output(complete=False), params_index=index)
    assert written == ["params/2009-01-30.json", "params/_all.json"]
    assert store.read_params("est", "us") == index


def test_write_unit_without_params_index_writes_no_index(store, tmp_path):
    store.write_unit("est", "us", _output(), params_index={})
    params = tmp_path / "regimes/v1/models/est/us/params"
    assert sorted(p.name for p in params.iterdir()) == ["2009-01-30.json"]


def test_read_params_reads_only_the_index_when_present(store, tmp_path, monkeypatch):
    d = tmp_path / "regimes/v1/models/est/us/params"
    d.mkdir(parents=True)
    for name in ("2009-01-30", "2009-02-27", "2009-03-31"):
        (d / f"{name}.json").write_text('{"a": 1}')
    (d / "_all.json").write_text('{"2009-01-30": {"a": 1}, "2009-02-27": {"a": 2}}')
    from module.regimes import store as store_module

    reads = []
    real_read_json = store_module.storage.read_json

    def spy(*parts):
        reads.append(parts[-1])
        return real_read_json(*parts)

    monkeypatch.setattr(store_module.storage, "read_json", spy)
    # 색인이 있으면 색인만 믿는다(GET 한 번) — 재추정 파일은 열지 않는다
    assert store.read_params("est", "us") == {"2009-01-30": {"a": 1}, "2009-02-27": {"a": 2}}
    assert reads == ["_all.json"]


def test_read_params_fallback_listing_never_counts_the_index_as_a_refit_date(
    store, tmp_path, monkeypatch
):
    # 색인을 읽지 못해(없는 파일로 보여) 목록으로 돌아갈 때도 _all은 재추정일이 아니다
    d = tmp_path / "regimes/v1/models/est/us/params"
    d.mkdir(parents=True)
    (d / "2009-01-30.json").write_text('{"a": 1}')
    (d / "_all.json").write_text('{"2009-01-30": {"a": 1}}')
    from module.regimes import store as store_module

    real_read_json = store_module.storage.read_json

    def index_unreadable(*parts):
        if parts[-1] == "_all.json":
            raise FileNotFoundError(parts[-1])
        return real_read_json(*parts)

    monkeypatch.setattr(store_module.storage, "read_json", index_unreadable)
    assert store.read_params("est", "us") == {"2009-01-30": {"a": 1}}


def test_evaluation_round_trips_and_missing_is_none(store, tmp_path):
    assert store.read_evaluation("dm_bear", "us") is None
    body = {"protocol": "ADR-0041", "e2": {"bull": {"21": {"mean": 1.5, "ci90": [0.5, 2.5]}}}}
    store.write_evaluation("dm_bear", "us", body)
    assert store.read_evaluation("dm_bear", "us") == body
    path = tmp_path / "regimes/v1/models/dm_bear/us/evaluation.json"
    assert json.loads(path.read_text()) == body


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), np.int64(1)])
def test_write_evaluation_rejects_non_standard_json_and_writes_nothing(store, tmp_path, bad):
    # NaN·무한대는 표준 JSON이 아니고 numpy 정수는 JSON 형이 아니다 — 쓰기 전에 거른다
    with pytest.raises((ValueError, TypeError)):
        store.write_evaluation("dm_bear", "us", {"e1": {"rcm": bad}})
    assert not (tmp_path / "regimes/v1/models/dm_bear/us/evaluation.json").exists()


def test_read_indicators_and_variant(store):
    out = _output()
    assert store.read_indicators("dm_bear", "us") is None
    assert store.read_variant("dm_bear", "us", "alt") is None
    store.write_unit("dm_bear", "us", out)
    pd.testing.assert_frame_equal(store.read_indicators("dm_bear", "us"), out.indicators)
    pd.testing.assert_frame_equal(store.read_variant("dm_bear", "us", "alt"), out.variants["alt"])
    assert store.read_variant("dm_bear", "us", "missing") is None


# ---- 종합 산출물(보드·지도·일간 상태·지수 종가)과 원장 -------------------------------------------------


def test_synthesis_artifacts_round_trip_under_lowercase_region(store, tmp_path):
    board = {"available": True, "region": "KR", "summaries": {}, "rows": [{"score": None}]}
    maps = {"market": {"available": True, "months": ["2024-01"], "models": []}}
    states = pd.DataFrame(
        {
            "date": pd.to_datetime(["2024-01-03", "2024-01-04"]),
            "model_id": ["a", "a"],
            "state": ["bull", "bear"],
            "scale_value": ["bull", "bear"],
            "score": [np.nan, -1.0],
        }
    )
    prices = pd.DataFrame({"date": pd.to_datetime(["2024-01-02"]), "close": [2655.28]})
    for read in (store.read_board, store.read_map, store.read_states_daily, store.read_prices):
        assert read("KR") is None
    store.write_board("KR", board)
    store.write_map("KR", maps)
    store.write_states_daily("KR", states)
    store.write_prices("KR", prices)
    base = tmp_path / "regimes/v1"
    assert sorted(p.relative_to(base).as_posix() for p in base.rglob("*.*")) == [
        "board/kr.json",
        "map/kr.json",
        "prices/kr.parquet",
        "states_daily/kr.parquet",
    ]
    assert store.read_board("KR") == board and store.read_map("KR") == maps
    pd.testing.assert_frame_equal(store.read_states_daily("KR"), states)
    pd.testing.assert_frame_equal(store.read_prices("KR"), prices)
    for read in (store.read_board, store.read_map, store.read_states_daily, store.read_prices):
        assert read("US") is None


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), np.int64(2)])
def test_write_board_and_map_reject_non_standard_json_and_write_nothing(store, tmp_path, bad):
    with pytest.raises((ValueError, TypeError)):
        store.write_board("KR", {"rows": [{"score": {"value": bad}}]})
    with pytest.raises((ValueError, TypeError)):
        store.write_map("KR", {"market": {"models": [{"values": [bad]}]}})
    assert not (tmp_path / "regimes/v1/board").exists()
    assert not (tmp_path / "regimes/v1/map").exists()


def test_read_ledger_reads_unmarked_p0_snapshots_as_engine_rows(store):
    # R9 — P1a 원장은 schema "board-v1"이고, schema가 없는 같은 디렉터리의 P0 엔진 행 스냅샷은 "engine-rows-v0"로 읽는다
    p0 = {"date": "2026-11-30", "engine_version": "1", "rows": [{"model_id": "dm_bear"}]}
    board = {"schema": "board-v1", "date": "2026-12-01", "boards": {"KR": {"rows": []}}}
    assert store.write_ledger(date(2026, 11, 30), p0) is True
    assert store.write_ledger(date(2026, 12, 1), board) is True
    assert store.read_ledger(date(2026, 11, 30)) == {"schema": "engine-rows-v0", **p0}
    assert store.read_ledger(date(2026, 12, 1)) == board
    assert store.read_ledger(date(2026, 12, 2)) is None
