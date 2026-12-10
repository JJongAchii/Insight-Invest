"""홈 판단 요약은 방향 충돌과 데이터 신선도를 숨기지 않는다."""

import pandas as pd
import pytest

from app.routers import overview


def _phase_history():
    return pd.DataFrame(
        {
            "phase": ["Goldilocks", "Goldilocks"],
            "growth_up": [True, True],
            "inflation_up": [False, False],
        },
        index=pd.PeriodIndex(["2026-06", "2026-07"], freq="M"),
    )


def test_overview_calls_out_cross_signal_conflict(monkeypatch):
    monkeypatch.setattr(overview.regime_mod, "phase_history", _phase_history)
    # 장중 스냅샷은 이 테스트의 대상이 아니다 — 환경(S3 접근 여부)에 따라 근거가 생기거나 빠지지 않게 고정한다
    monkeypatch.setattr(overview, "_intraday_evidence", lambda: (None, 0, 0))
    monkeypatch.setattr(
        overview.regime_mod,
        "risk_gauge",
        lambda: {"score": 20.0, "as_of": "2026-08-15", "components": []},
    )

    breadth = pd.DataFrame(
        {
            "date": list(pd.bdate_range("2026-08-10", periods=6)) * 2,
            "market": ["KOSPI"] * 6 + ["KOSDAQ"] * 6,
            "pct_above_ma20": [48, 46, 44, 42, 40, 38] * 2,
        }
    )
    flows = pd.DataFrame(
        {
            "date": pd.bdate_range("2026-08-10", periods=5),
            "market": "ALL",
            "investor": "frgn",
            "net_value": [1e10] * 5,
        }
    )

    def read_parquet(*parts, **kwargs):
        if parts[-1] == "breadth_daily.parquet":
            return breadth.copy()
        if parts[-1] == "flows_summary.parquet":
            return flows.copy()
        if parts[-1] == "data_status.parquet":
            raise FileNotFoundError
        raise AssertionError(parts)

    monkeypatch.setattr(overview.storage, "read_parquet", read_parquet)

    out = overview.get_overview()

    assert out["tone"] == "mixed"
    assert any("시장 위험도" in text for text in out["conflicts"])
    assert any("외국인" in text for text in out["conflicts"])
    assert {item["key"] for item in out["evidence"]} == {
        "phase",
        "gauge",
        "breadth",
        "flow",
    }
    assert [item["key"] for item in out["horizons"]] == [
        "intraday",
        "tactical",
        "structural",
    ]
    assert out["tone_label"] == "시간축별 혼조"


def test_valuation_uses_expensive_side_percentile_wording(monkeypatch):
    valuation = pd.DataFrame(
        {
            "date": [pd.Timestamp("2026-08-15")],
            "market": ["KOSPI"],
            "pct_rank_per": [90.0],
            "pct_rank_pbr": [98.0],
        }
    )
    monkeypatch.setattr(overview.storage, "read_parquet", lambda *args, **kwargs: valuation)

    item, pos, neg = overview._valuation_evidence()

    assert item is not None
    assert "역사적 상위 6.0%" in item["title"]
    assert pos == 0
    assert neg == 1


def test_breadth_measures_are_named_by_their_definition(monkeypatch):
    """장중 상승 종목 비율과 20일선 위 종목 비중은 다른 계산이다 — 둘 다 '시장폭'이 아니다."""
    import app.routers.intraday as intraday

    monkeypatch.setattr(
        intraday,
        "_build",
        lambda: {
            "active": True,
            "as_of": "2026-12-09T10:00:00+09:00",
            "breadth": {"advancers": 500, "decliners": 500},
        },
    )
    breadth = pd.DataFrame(
        {
            "date": list(pd.bdate_range("2026-12-02", periods=6)) * 2,
            "market": ["KOSPI"] * 6 + ["KOSDAQ"] * 6,
            "pct_above_ma20": [70, 71, 72, 73, 74, 74] * 2,
        }
    )
    monkeypatch.setattr(overview.storage, "read_parquet", lambda *a, **k: breadth.copy())

    intraday_item, _, _ = overview._intraday_evidence()
    breadth_item, _, _, _ = overview._breadth_evidence()

    assert intraday_item["title"] == "장중 상승 종목 비율 50% · 상승·하락 균형"
    assert breadth_item["title"] == "KR 20일선 위 종목 비중 74% · 참여 확산"
    assert "시장폭" not in intraday_item["title"] + breadth_item["title"]


def test_data_status_marks_failed_required_build(monkeypatch):
    sidecar = pd.DataFrame(
        {
            "dataset": ["us_prices"],
            "status": ["error"],
            "as_of": [None],
            "built_at": ["2026-08-18T09:00:00+09:00"],
            "row_count": [None],
            "message": ["missing dividends"],
        }
    )
    monkeypatch.setattr(overview.storage, "read_parquet", lambda *args, **kwargs: sidecar)

    rows = overview._data_status()

    us = next(row for row in rows if row["dataset"] == "us_prices")
    assert us["level"] == "error"
    assert us["detail"] == "최근 빌드 실패"


def test_calculation_contracts_do_not_overstate_kr_etf_or_execution_timing():
    contracts = {row["key"]: row for row in overview._calculation_contracts()}

    etf = contracts["kr_etf_returns"]
    assert etf["basis"] == "KRX reference-price adjusted return"
    assert "Total Return으로 표시하지 않습니다" in etf["detail"]

    cash = contracts["kr_cash_distributions"]
    assert cash["basis"] == "Unavailable"
    assert cash["version"] == "kr_cash_events_gated_v1"

    study = contracts["factor_signal_returns"]
    assert study["execution"] == "D close signal → D+1 open entry"
    assert study["version"] == "kr_price_return_v2"

    backtest = contracts["backtest_returns"]
    assert backtest["version"] == "backtest_close_execution_v2"
    assert "혼합 시 실행 중단" in backtest["coverage"]

    us_valuation = contracts["us_valuation"]
    assert us_valuation["coverage"] == "PER/PBR 미산출"


@pytest.mark.parametrize(
    "now,dataset,expected",
    [
        ("2026-09-07 10:39", "us_prices", "2026-09-04 21:00"),
        ("2026-09-07 10:40", "us_prices", "2026-09-07 09:00"),
        ("2026-09-07 22:39", "breadth_daily", "2026-09-04 21:00"),
        ("2026-09-07 22:40", "breadth_daily", "2026-09-07 21:00"),
        ("2026-09-07 22:40", "us_prices", "2026-09-07 21:00"),
        ("2026-09-07 19:30", "breadth_daily", "2026-09-04 21:00"),
        # 토 10:00 재구축 회차는 평일 회차 목록에 없다: 주말 내내 금요일 21:00이 기준이다.
        ("2026-09-05 10:30", "breadth_daily", "2026-09-04 21:00"),
        ("2026-09-06 21:00", "us_prices", "2026-09-04 21:00"),
    ],
)
def test_refresh_deadline_respects_batch_window_and_weekend(now, dataset, expected):
    kst = "Asia/Seoul"
    assert overview._required_batch_start(dataset, pd.Timestamp(now, tz=kst)) == pd.Timestamp(
        expected, tz=kst
    )


@pytest.mark.parametrize(
    "dataset,as_of,built_at,expected",
    [
        ("breadth_daily", "2026-09-03", "2026-09-03T19:24:00+09:00", "warn"),
        ("us_prices", "2026-09-02", "2026-09-04T09:11:00+09:00", "warn"),
        ("breadth_daily", "2026-09-07", "2026-09-07T21:24:00+09:00", "ok"),
        # 22:00 시점의 기준은 금요일 21:00 회차: 그 전의 19:24 기록은 놓친 회차다.
        ("breadth_daily", "2026-09-04", "2026-09-04T19:24:00+09:00", "warn"),
        # US Labor Day: a fresh scheduled check can legitimately retain Friday's data.
        ("us_prices", "2026-09-04", "2026-09-07T09:24:00+09:00", "ok"),
        ("breadth_daily", "2026-09-07", None, "unknown"),
    ],
)
def test_data_status_does_not_hide_missed_batch(monkeypatch, dataset, as_of, built_at, expected):
    class Clock:
        @staticmethod
        def now(tz):
            return pd.Timestamp("2026-09-07 22:00", tz=tz).to_pydatetime()

    monkeypatch.setattr(overview, "datetime", Clock)
    sidecar = pd.DataFrame(
        [{"dataset": dataset, "status": "ok", "as_of": as_of, "built_at": built_at}]
    )
    monkeypatch.setattr(overview.storage, "read_parquet", lambda *a, **kw: sidecar)
    row = next(r for r in overview._data_status() if r["dataset"] == dataset)
    assert row["level"] == expected
    if expected == "warn":
        assert "예약 갱신 미확인" in row["detail"]


@pytest.mark.parametrize(
    "now,as_of,elapsed,level",
    [
        ("2026-09-08 00:30", "2026-09-04", 0, "ok"),
        ("2026-09-08 10:45", "2026-09-04", 1, "ok"),
        ("2026-09-08 20:50", "2026-09-04", 1, "ok"),
        ("2026-09-09 10:45", "2026-09-04", 2, "warn"),
        ("2026-11-03 07:59", "2026-10-30", 0, "ok"),
        ("2026-11-03 08:00", "2026-10-30", 1, "ok"),
    ],
)
def test_us_age_uses_settled_et_day_across_kst_midnight_and_dst(
    monkeypatch, now, as_of, elapsed, level
):
    current = pd.Timestamp(now, tz="Asia/Seoul")

    class Clock:
        @staticmethod
        def now(tz):
            return current.tz_convert(tz).to_pydatetime()

    monkeypatch.setattr(overview, "datetime", Clock)
    sidecar = pd.DataFrame(
        [{"dataset": "us_prices", "status": "ok", "as_of": as_of, "built_at": current.isoformat()}]
    )
    monkeypatch.setattr(overview.storage, "read_parquet", lambda *a, **kw: sidecar)
    us = next(row for row in overview._data_status() if row["dataset"] == "us_prices")
    assert us["market_sessions_old"] == elapsed
    assert us["level"] == level


def _kst_clock(now):
    current = pd.Timestamp(now, tz="Asia/Seoul")

    class Clock:
        @staticmethod
        def now(tz):
            return current.tz_convert(tz).to_pydatetime()

    return Clock


@pytest.mark.parametrize(
    "now,built_at,level",
    [
        # 21:00 회차의 완료 기한은 22:40(failsafe)이다. 그 직전까지는 이전 회차가 기준.
        ("2026-09-07 22:39", "2026-09-04T21:20:00+09:00", "ok"),
        ("2026-09-07 22:39", "2026-09-04T20:59:00+09:00", "warn"),
        ("2026-09-07 22:40", "2026-09-04T21:20:00+09:00", "warn"),
        ("2026-09-07 22:40", "2026-09-07T21:20:00+09:00", "ok"),
        # 토요일 10:00 재구축은 월요일 21:00 회차를 대신하지 않는다.
        ("2026-09-07 22:40", "2026-09-05T10:20:00+09:00", "warn"),
        # 월요일 오전에는 금요일 21:00 회차가 기준이라 토요일 기록은 최신으로 인정된다.
        ("2026-09-07 10:00", "2026-09-05T10:20:00+09:00", "ok"),
        # 금요일 21:00 이전의 기록은 토요일 일정과 무관하게 놓친 회차다.
        ("2026-09-07 10:00", "2026-09-04T20:59:00+09:00", "warn"),
    ],
)
def test_weekday_full_batch_is_2100_and_saturday_rebuild_does_not_shift_it(
    monkeypatch, now, built_at, level
):
    monkeypatch.setattr(overview, "datetime", _kst_clock(now))
    sidecar = pd.DataFrame(
        [{"dataset": "breadth_daily", "status": "ok", "as_of": "2026-09-04", "built_at": built_at}]
    )
    monkeypatch.setattr(overview.storage, "read_parquet", lambda *a, **kw: sidecar)
    row = next(r for r in overview._data_status() if r["dataset"] == "breadth_daily")
    assert row["level"] == level


def _regime_sidecar(status, as_of="2026-11-27", built_at="2026-11-30T21:20:00+09:00"):
    return pd.DataFrame(
        [{"dataset": "regime_lab", "status": status, "as_of": as_of, "built_at": built_at}]
    )


def test_overview_lists_regime_lab(monkeypatch):
    monkeypatch.setattr(overview, "datetime", _kst_clock("2026-11-30 22:00"))
    sidecar = _regime_sidecar("ok")
    monkeypatch.setattr(overview.storage, "read_parquet", lambda *a, **kw: sidecar)
    rows = overview._data_status()
    row = next(r for r in rows if r["dataset"] == "regime_lab")
    assert row["label"] == "국면 모델"
    assert row["level"] == "ok"
    assert row["expected_lag_sessions"] == 2


def test_overview_regime_lab_preserved_is_warn(monkeypatch):
    monkeypatch.setattr(overview, "datetime", _kst_clock("2026-11-30 22:00"))
    sidecar = _regime_sidecar("preserved")
    monkeypatch.setattr(overview.storage, "read_parquet", lambda *a, **kw: sidecar)
    row = next(r for r in overview._data_status() if r["dataset"] == "regime_lab")
    assert row["level"] == "warn"
    assert row["detail"] == "이전 파일 보존"


def test_freshness_registry_covers_exactly_the_scheduled_builders():
    """새 빌더가 신선도 계약 없이 들어오거나, 사라진 빌더가 계약에 남으면 실패한다."""
    import re
    from pathlib import Path

    script = Path(__file__).parents[2] / "scripts" / "build_insights.py"
    block = script.read_text().split("BUILDERS = [", 1)[1].split("\n]\n", 1)[0]
    builders = {Path(rel).stem for rel in re.findall(r'"([\w/]+\.parquet)",\s*\n?\s*build_', block)}
    assert builders == set(overview.APP_DATASETS)
    assert set(overview.CORE_DATASETS) <= builders


def test_data_status_endpoint_surfaces_stale_non_core_builds_and_orphans(monkeypatch):
    class Clock:
        @staticmethod
        def now(tz):
            return pd.Timestamp("2026-12-09 22:30", tz=tz).to_pydatetime()

    monkeypatch.setattr(overview, "datetime", Clock)
    fresh = "2026-12-09T21:26:44+09:00"
    sidecar = pd.DataFrame(
        [
            {"dataset": "breadth_daily", "status": "ok", "as_of": "2026-12-09", "built_at": fresh},
            # 정기 회차에서 빠져 석 달 전 판이 그대로인 산출물: 핵심 6개 밖이어도 경고해야 한다
            {
                "dataset": "market_groups",
                "status": "ok",
                "as_of": "2026-09-07",
                "built_at": "2026-09-08T07:09:10+00:00",
            },
            # 활성 전략이 없으면 빌더가 이전 파일을 두는 것이 정상이다
            {"dataset": "rebal_signals", "status": "preserved", "as_of": None, "built_at": fresh},
            # 월말 기준 월간 자료: 열흘 지난 11월 말 기준은 정상
            {"dataset": "regime_asset_perf", "status": "ok", "as_of": "2026-11-30", "built_at": fresh},
            {"dataset": "live_nav", "status": "ok", "as_of": "2026-12-08", "built_at": fresh},
            # 어떤 빌더도 더 이상 만들지 않는 행
            {
                "dataset": "kr_etf_meta",
                "status": "ok",
                "as_of": "2026-08-19",
                "built_at": "2026-08-19T22:54:05+09:00",
            },
        ]
    )
    monkeypatch.setattr(overview.storage, "read_parquet", lambda *a, **kw: sidecar)

    out = overview.get_data_status()
    rows = {row["dataset"]: row for row in out["rows"]}

    assert set(rows) == set(overview.APP_DATASETS)
    assert [row["core"] for row in out["rows"]] == sorted(
        (row["core"] for row in out["rows"]), reverse=True
    )
    assert rows["breadth_daily"]["level"] == "ok"
    assert rows["market_groups"]["level"] == "warn"
    assert "예약 갱신 미확인" in rows["market_groups"]["detail"]
    assert rows["rebal_signals"]["level"] == "ok"
    assert rows["regime_asset_perf"]["level"] == "ok"
    assert rows["regime_asset_perf"]["lag_unit"] == "days"
    assert rows["live_nav"]["level"] == "ok"
    assert rows["spotlight"]["level"] == "unknown"
    assert rows["spotlight"]["detail"] == "상태표 미발행"
    assert [o["dataset"] for o in out["orphans"]] == ["kr_etf_meta"]
    # 홈 요약과 검토할 일은 계속 핵심 6개만 본다
    assert [row["dataset"] for row in overview._data_status()] == list(overview.CORE_DATASETS)


def test_monthly_dataset_warns_only_after_its_day_budget(monkeypatch):
    class Clock:
        @staticmethod
        def now(tz):
            return pd.Timestamp("2027-02-05 22:30", tz=tz).to_pydatetime()

    monkeypatch.setattr(overview, "datetime", Clock)
    sidecar = pd.DataFrame(
        [
            {
                "dataset": "regime_asset_perf",
                "status": "ok",
                "as_of": "2026-11-30",
                "built_at": "2027-02-05T21:30:00+09:00",
            }
        ]
    )
    monkeypatch.setattr(overview.storage, "read_parquet", lambda *a, **kw: sidecar)
    row = next(r for r in overview.get_data_status()["rows"] if r["dataset"] == "regime_asset_perf")
    assert row["level"] == "warn" and row["detail"] == "기준일 67일 경과"
