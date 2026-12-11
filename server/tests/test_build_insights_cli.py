"""인사이트 배치 선택 실행·필수 산출물 실패 계약."""

import json
import os
import sys
from datetime import timedelta

import pandas as pd
import pytest

_SCRIPTS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "scripts"))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

import build_insights as bi  # noqa: E402


def test_only_runs_selected_builder_and_records_status(monkeypatch):
    called = []
    written = []

    def selected():
        called.append("selected")
        return pd.DataFrame({"value": [1], "as_of": ["2026-08-17"]})

    def unselected():
        raise AssertionError("선택되지 않은 빌더가 실행됨")

    monkeypatch.setattr(
        bi,
        "BUILDERS",
        [("selected.parquet", selected, {}), ("unselected.parquet", unselected, {})],
    )
    monkeypatch.setattr(bi.storage, "write_parquet", lambda df, *parts, **kwargs: "/tmp/out")
    monkeypatch.setattr(bi, "_write_status", lambda rows: written.extend(rows))

    bi.main(["--only", "selected", "--require", "selected"])

    assert called == ["selected"]
    assert written[0]["dataset"] == "selected"
    assert written[0]["status"] == "ok"
    assert written[0]["as_of"] == "2026-08-17"


def test_required_builder_none_is_pipeline_failure(monkeypatch):
    monkeypatch.setattr(bi, "BUILDERS", [("us_prices.parquet", lambda: None, {})])
    statuses = []
    monkeypatch.setattr(bi, "_write_status", lambda rows: statuses.extend(rows))

    with pytest.raises(SystemExit) as exc:
        bi.main(["--only", "us_prices", "--require", "us_prices"])

    assert exc.value.code == 1
    assert statuses[0]["status"] == "error"


def test_us_price_as_of_comes_from_us_panel(monkeypatch):
    dates = pd.to_datetime(["2026-08-14", "2026-08-17"])
    px = pd.DataFrame(
        {
            "date": dates,
            "ticker": "SPY",
            "close": [640.0, 642.0],
            "adj_close": [640.0, 642.0],
        }
    )
    div = pd.DataFrame({"ticker": [], "ex_date": [], "cash_amount": []})
    md = pd.DataFrame({"meta_id": [1], "ticker": ["SPY"], "iso_code": ["US"]})
    monkeypatch.setenv("US_PRICES_CUTOVER", "1")
    monkeypatch.setattr(bi.meta, "meta_df", lambda: md)
    monkeypatch.setattr(
        bi.qdata_api,
        "load_us_prices",
        lambda start=None, end=None, tickers=None, columns=None: px[
            (px["date"] >= start) & (px["date"] <= end)
        ].copy(),
    )
    monkeypatch.setattr(bi.qdata_api, "load_us_dividends", lambda **kwargs: div.copy())
    monkeypatch.setattr(
        bi.qdata_api,
        "load_us_ticker_events",
        lambda **kwargs: (_ for _ in ()).throw(FileNotFoundError()),
        raising=False,
    )
    monkeypatch.setattr(
        bi.qdata_api,
        "load_us_ticker_details",
        lambda **kwargs: (_ for _ in ()).throw(FileNotFoundError()),
        raising=False,
    )
    monkeypatch.setattr(bi, "_as_of", lambda: "2099-12-31")

    out = bi.build_us_prices()

    assert set(out["as_of"]) == {"2026-08-17"}


def test_external_events_preserve_last_good_provider_rows(monkeypatch, tmp_path):
    today = pd.Timestamp.now(tz="Asia/Seoul").date()
    scheduled = (today + timedelta(days=3)).isoformat()
    previous = bi.external_events.empty_events()
    previous.loc[0] = {
        "event_key": f"fred:10:{scheduled}",
        "kind": "event",
        "category": "macro",
        "market": "US",
        "scope": "market",
        "severity": "high",
        "title": "US CPI",
        "detail": "last good",
        "link": "https://fred.stlouisfed.org/release?rid=10",
        "meta_id": None,
        "ticker": None,
        "name": None,
        "occurred_at": scheduled,
        "available_at": f"{today.isoformat()}T10:00:00+09:00",
        "data_as_of": scheduled,
        "scheduled_for": scheduled,
        "source": "fred",
        "event_status": "confirmed",
    }
    previous["as_of"] = today.isoformat()
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    bi.storage.write_parquet(previous, "insight", "external_events.parquet")
    monkeypatch.setattr(
        bi,
        "_tracked_assets",
        lambda: pd.DataFrame(columns=["meta_id", "ticker", "name", "iso_code", "scope"]),
    )
    monkeypatch.setattr(bi.qdata_settings, "lake_root", lambda: tmp_path)
    monkeypatch.setattr(bi.qdata_settings, "fred_api_key", lambda: "key")

    def fred_failure(*args, **kwargs):
        raise bi.external_events.ProviderUnavailable("temporary failure")

    monkeypatch.setattr(bi.external_events, "fetch_fred_events", fred_failure)
    monkeypatch.setattr(
        bi.external_events,
        "fetch_fomc_events",
        lambda *args, **kwargs: bi.external_events.ProviderResult(
            bi.external_events.empty_events(), "none", today.isoformat()
        ),
    )

    out = bi.build_external_events()
    statuses = bi.storage.read_parquet("insight", "external_event_sources.parquet").set_index(
        "provider"
    )

    assert out["event_key"].tolist() == [f"fred:10:{scheduled}"]
    assert statuses.loc["fred", "status"] == "preserved"
    assert statuses.loc["fred", "coverage"] == "이전 1건 보존"


def test_external_events_marks_us_earnings_setup_required(monkeypatch, tmp_path):
    today = pd.Timestamp.now(tz="Asia/Seoul").date()
    assets = pd.DataFrame(
        [
            {
                "meta_id": 1,
                "ticker": "AAPL",
                "name": "Apple",
                "iso_code": "US",
                "scope": "portfolio",
            }
        ]
    )
    empty = lambda *args, **kwargs: bi.external_events.ProviderResult(
        bi.external_events.empty_events(), "none", today.isoformat()
    )
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    monkeypatch.delenv("FINNHUB_API_KEY", raising=False)
    monkeypatch.setattr(bi, "_tracked_assets", lambda: assets)
    monkeypatch.setattr(bi.qdata_settings, "lake_root", lambda: tmp_path)
    monkeypatch.setattr(bi.qdata_settings, "fred_api_key", lambda: "key")
    monkeypatch.setattr(bi.qdata_settings, "massive_api_key", lambda: "key")
    monkeypatch.setattr(bi.external_events, "fetch_fred_events", empty)
    monkeypatch.setattr(bi.external_events, "fetch_fomc_events", empty)
    monkeypatch.setattr(bi.external_events, "fetch_sec_filings", empty)

    def no_massive_access(*args, **kwargs):
        raise bi.external_events.EntitlementRequired("paid entitlement")

    monkeypatch.setattr(bi.external_events, "fetch_massive_earnings", no_massive_access)

    bi.build_external_events()
    statuses = bi.storage.read_parquet("insight", "external_event_sources.parquet").set_index(
        "provider"
    )

    assert statuses.loc["us_earnings", "status"] == "configuration_required"
    assert "FINNHUB_API_KEY" in statuses.loc["us_earnings", "message"]


def test_earnings_hub_adds_sec_result_signal_without_filling_actuals(monkeypatch, tmp_path):
    today = pd.Timestamp.now(tz="Asia/Seoul").date()
    master = pd.DataFrame(
        [
            {
                "meta_id": 1,
                "ticker": "AAPL",
                "name": "Apple",
                "iso_code": "US",
                "security_type": "STOCK",
                "marketcap": 100,
                "as_of": today.isoformat(),
            }
        ]
    )
    reference = pd.DataFrame([{"ticker": "AAPL", "cik": "320193", "type": "CS"}])
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    monkeypatch.setenv("FINNHUB_API_KEY", "key")
    monkeypatch.setattr(bi.qdata_settings, "lake_root", lambda: tmp_path)
    monkeypatch.setattr(bi.qdata_settings, "contact_email", lambda: "research@example.com")
    monkeypatch.setattr(bi.meta, "meta_df", lambda: master)
    monkeypatch.setattr(bi.qdata_api, "load_us_tickers", lambda active=True: reference)
    monkeypatch.setattr(bi, "_tracked_assets", lambda: pd.DataFrame())

    def finnhub(api_key, universe, start, end, available_at):
        events = bi.earnings.normalize_calendar(
            [
                {
                    "symbol": "AAPL",
                    "date": today.isoformat(),
                    "year": today.year,
                    "quarter": 3,
                    "epsActual": None,
                    "epsEstimate": 2.0,
                }
            ],
            universe,
            available_at,
        )
        return events, {"calendar_calls": 1}

    def sec(events, contact, start, end, available_at):
        assert contact == "research@example.com"
        out = events.copy()
        values = {
            "official_result_status": "filed",
            "official_result_source": "sec",
            "official_result_form": "8-K",
            "official_result_url": "https://www.sec.gov/example",
        }
        for column, value in values.items():
            out[column] = pd.Series(value, index=out.index, dtype="object")
        return out, {"status": "ok", "events_enriched": 1}

    monkeypatch.setattr(bi.earnings, "fetch_finnhub_calendar", finnhub)
    monkeypatch.setattr(bi.earnings, "enrich_sec_result_filings", sec)

    result = bi.build_earnings_hub()
    source = bi.storage.read_parquet("insight", "earnings_source.parquet").iloc[0]
    coverage = json.loads(source["coverage"])

    assert result.iloc[0]["official_result_status"] == "filed"
    assert pd.isna(result.iloc[0]["eps_actual"])
    assert result.iloc[0]["lifecycle"] == "scheduled"
    assert source["label"] == "Finnhub Earnings + SEC Results"
    assert coverage["fetch"]["sec_results"]["events_enriched"] == 1


@pytest.mark.parametrize("future_actual", [None, 2.2])
def test_action_center_projects_tracked_rows_from_ready_earnings_hub(monkeypatch, tmp_path, future_actual):
    today = pd.Timestamp.now(tz="Asia/Seoul").date()
    release = (today + timedelta(days=20)).isoformat()
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    bi.storage.write_parquet(
        pd.DataFrame([{"status": "ok", "data_as_of": today.isoformat()}]),
        "insight",
        "earnings_source.parquet",
    )
    row = {column: None for column in bi.earnings.EVENT_COLUMNS}
    row.update(
        {
            "event_id": "earnings:1:2026:q3",
            "meta_id": 1,
            "ticker": "AAPL",
            "name": "Apple",
            "scope": "portfolio",
            "release_date": release,
            "release_timing": "amc",
            "lifecycle": "scheduled",
            "eps_estimate": 2.1,
            "eps_actual": future_actual,
            "revenue_estimate": 100_000_000_000,
            "stock_link": "/stock/1",
            "available_at": f"{today.isoformat()}T10:00:00+09:00",
            "data_as_of": today.isoformat(),
            "fiscal_year": 2026,
            "fiscal_quarter": 3,
        }
    )
    bi.storage.write_parquet(pd.DataFrame([row]), "insight", "earnings_events.parquet")
    assets = pd.DataFrame(
        [
            {
                "meta_id": 1,
                "ticker": "AAPL",
                "name": "Apple",
                "iso_code": "US",
                "scope": "portfolio",
            }
        ]
    )

    result = bi._earnings_hub_action_events(
        assets, today - timedelta(days=7), today + timedelta(days=180)
    )

    assert result is not None
    assert result.events["event_key"].tolist() == [f"finnhub:earnings:AAPL:{release}"]
    assert result.events["event_status"].tolist() == ["projected"]
    assert result.events["severity"].tolist() == ["high"]
    assert "Revenue estimate $100.00B" in result.events.iloc[0]["detail"]
    summary = json.loads(result.events.iloc[0]["result_summary"])
    assert summary["metrics"][0]["estimate"] == 2.1
    assert summary["metrics"][0]["actual"] is None
    assert "EPS actual" not in result.events.iloc[0]["detail"]
    assert summary["metrics"][1]["estimate"] == 100_000_000_000
    assert summary["status"] == "scheduled"


def test_macro_results_keep_recent_release_dates_in_the_existing_action_window(
    monkeypatch, tmp_path
):
    today = pd.Timestamp.now(tz="Asia/Seoul").date()
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    monkeypatch.setattr(bi, "_tracked_assets", lambda: pd.DataFrame(columns=["iso_code"]))
    monkeypatch.setattr(bi.qdata_settings, "lake_root", lambda: tmp_path)
    monkeypatch.setattr(bi.qdata_settings, "fred_api_key", lambda: "test-key")
    called = []

    def fred(key, start, end, available_at):
        assert start == today - timedelta(days=7)
        assert end == today + timedelta(days=180)
        return bi.external_events.ProviderResult(bi.external_events.empty_events(), "test")

    def enrich(events, key, available_at):
        called.append(key)
        return events

    empty = lambda *args: bi.external_events.ProviderResult(
        bi.external_events.empty_events(), "test"
    )
    monkeypatch.setattr(bi.external_events, "fetch_fred_events", fred)
    monkeypatch.setattr(bi.macro_event_results, "enrich_fred_results", enrich)
    monkeypatch.setattr(bi.external_events, "fetch_fomc_events", empty)
    bi.build_external_events()
    assert called == ["test-key"]


def test_value_baseline_covers_the_twenty_sessions_through_the_latest_close(monkeypatch):
    days = pd.bdate_range("2026-10-20", "2026-11-26")
    daily = pd.DataFrame({"date": days, "ticker": "053800", "value": [float(i) for i in range(len(days))]})
    asked = {}

    def load(**kwargs):
        asked.update(kwargs)
        return daily.copy()

    monkeypatch.setattr(bi.qdata_api, "load_krx_prices", load)
    out = bi.build_value_baseline()
    last20 = [float(i) for i in range(len(days))][-20:]
    row = out.set_index("ticker").loc["053800"]
    assert row["avg_value"] == pytest.approx(sum(last20) / 20)
    assert pd.Timestamp(row["as_of"]) == pd.Timestamp("2026-11-26")
    assert asked["columns"] == ["value"]


def _stub_asset_master_sources(
    monkeypatch,
    tmp_path,
    load_us_symbols,
    *,
    us_names=("Apple Inc.", None, None),
    kr_etf_name="KODEX 200",
    registered_us=(),
):
    """build_asset_master가 읽는 qdata 원천 — 2026-12-10 STSY 상장일과 같은 모양.

    Massive는 기본으로 STSY·NONM 이름을 비워 보낸다. 앱 저장소는 임시 경로다(운영 S3 기본값을 쓰지 않는다).
    registered_us는 이미 앱 ID가 있는 미국 티커다.
    """
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    registry = [{"meta_id": 1, "iso_code": "KR", "ticker": "005930", "created_at": "old"}]
    registry += [
        {"meta_id": 100 + i, "iso_code": "US", "ticker": ticker, "created_at": "old"}
        for i, ticker in enumerate(registered_us)
    ]
    bi.storage.write_parquet(pd.DataFrame(registry), "asset_id_registry.parquet")
    kr = pd.DataFrame(
        {
            "asof": pd.to_datetime(["2026-12-10"]),
            "ticker": ["005930"],
            "market": ["KOSPI"],
            "name": ["삼성전자"],
            "sector": ["전기전자"],
            "mktcap": [500_000],
        }
    )
    etf = pd.DataFrame(
        {
            "date": pd.to_datetime(["2026-12-10"]),
            "ticker": ["069500"],
            "name": [kr_etf_name],
            "index_name": ["코스피 200"],
            "mktcap": [10_000],
            "aum": [0],
            "shares": [100],
        }
    )
    etf_prices = pd.DataFrame(
        {"date": pd.to_datetime(["2026-12-10"]), "ticker": ["069500"], "nav": [95.5]}
    )
    us = pd.DataFrame(
        {
            "asof": pd.to_datetime(["2026-12-10"] * 3),
            "ticker": ["AAPL", "STSY", "NONM"],
            "name": list(us_names),
            "type": ["CS", "ETF", "ETF"],
            "active": [True, True, True],
        }
    )
    monkeypatch.setattr(bi.qdata_api, "load_krx_stock_master", lambda: kr)
    monkeypatch.setattr(bi.qdata_api, "load_krx_etf_meta", lambda start: etf)
    monkeypatch.setattr(bi.qdata_api, "load_krx_etf_prices", lambda start: etf_prices)
    monkeypatch.setattr(bi.qdata_api, "load_us_tickers", lambda active=True: us)
    monkeypatch.setattr(bi.qdata_api, "load_us_ticker_details", lambda tickers: pd.DataFrame())
    monkeypatch.setattr(bi.qdata_api, "load_us_prices", lambda start, columns: pd.DataFrame())
    monkeypatch.setattr(bi.qdata_api, "load_us_symbols", load_us_symbols)


def _symbol_directory(date, names):
    """qdata us_symbols 한 날치 — names는 {티커: Nasdaq Trader 이름}."""
    n = len(names)
    return pd.DataFrame(
        {
            "date": pd.to_datetime([date] * n),
            "ticker": list(names),
            "name": list(names.values()),
            "exchange": ["CBOE BZX"] * n,
            "is_etf": [True] * n,
            "is_test": [False] * n,
            "financial_status": [None] * n,
            "round_lot": pd.array([100] * n, dtype="Int64"),
        }
    )


def test_asset_master_build_names_a_new_us_listing_and_leaves_out_the_unnamed(
    monkeypatch, tmp_path, capsys
):
    asked = []

    def symbols(asof=None):
        asked.append(asof)
        return _symbol_directory("2026-12-10", {"STSY": "iShares Systematic Treasury Active ETF"})

    _stub_asset_master_sources(monkeypatch, tmp_path, symbols)

    master = bi.build_asset_master()

    # Massive 빈티지 날짜 이하의 최신 디렉터리를 읽는다.
    assert asked == ["2026-12-10"]
    names = master.set_index("ticker")["name"]
    assert names["STSY"] == "iShares Systematic Treasury Active ETF"
    assert "NONM" not in names.index
    err = capsys.readouterr().err
    assert "[warn] asset_master" in err and "NONM" in err


def test_asset_master_build_reads_the_symbol_directory_only_on_blank_name_days(
    monkeypatch, tmp_path
):
    def must_not_read(asof=None):
        raise AssertionError("빈 이름이 없는 날 us_symbols를 읽었다")

    _stub_asset_master_sources(
        monkeypatch,
        tmp_path,
        must_not_read,
        us_names=("Apple Inc.", "iShares Systematic Treasury Active ETF", "Named ETF"),
    )

    master = bi.build_asset_master()

    assert set(master.loc[master["iso_code"].eq("US"), "ticker"]) == {"AAPL", "STSY", "NONM"}


@pytest.mark.parametrize(
    "error",
    [
        FileNotFoundError("clean/us_symbols.parquet 없음"),
        KeyError("2026-12-10 이전 심볼 스냅샷이 없다"),
    ],
)
def test_asset_master_build_goes_on_without_the_symbol_directory(
    monkeypatch, tmp_path, capsys, error
):
    def unreadable(asof=None):
        raise error

    _stub_asset_master_sources(monkeypatch, tmp_path, unreadable)

    master = bi.build_asset_master()

    assert set(master.loc[master["iso_code"].eq("US"), "ticker"]) == {"AAPL"}
    err = capsys.readouterr().err
    assert type(error).__name__ in err and "STSY" in err and "NONM" in err


def test_asset_master_build_ignores_a_stale_symbol_directory(monkeypatch, tmp_path, capsys):
    # 9일 묵은 스냅샷 — 그사이 재사용된 티커라면 옛 종목 이름이 붙는다.
    def stale(asof=None):
        return _symbol_directory("2026-12-01", {"STSY": "Old Company Using The Same Ticker"})

    _stub_asset_master_sources(monkeypatch, tmp_path, stale)

    master = bi.build_asset_master()

    assert "STSY" not in set(master["ticker"])
    assert "2026-12-01" in capsys.readouterr().err


def test_asset_master_build_stops_when_an_unnamed_ticker_already_has_an_app_id(
    monkeypatch, tmp_path
):
    def symbols(asof=None):
        return _symbol_directory("2026-12-10", {"STSY": "iShares Systematic Treasury Active ETF"})

    _stub_asset_master_sources(monkeypatch, tmp_path, symbols, registered_us=("NONM",))

    with pytest.raises(ValueError, match="NONM"):
        bi.build_asset_master()
    # 멈추면 레지스트리도 그대로다 — 앱은 직전 마스터를 계속 쓴다.
    assert len(bi.storage.read_parquet("asset_id_registry.parquet")) == 2


def test_asset_master_build_still_stops_on_a_blank_korean_name(monkeypatch, tmp_path):
    def must_not_read(asof=None):
        raise AssertionError("빈 이름이 없는 날 us_symbols를 읽었다")

    # 069500은 레지스트리에 없다 — 한국 행이 미국 신규 상장처럼 빠지면 이 테스트가 깨진다.
    _stub_asset_master_sources(
        monkeypatch,
        tmp_path,
        must_not_read,
        us_names=("Apple Inc.", "iShares Systematic Treasury Active ETF", "Named ETF"),
        kr_etf_name=None,
    )

    with pytest.raises(ValueError, match=r"종목명 누락: \[\{'iso_code': 'KR', 'ticker': '069500'"):
        bi.build_asset_master()


def test_asset_master_build_fails_loudly_on_an_unexpected_directory_read_error(
    monkeypatch, tmp_path
):
    # 없음(파일·스냅샷)만 대체 없이 넘어간다. 권한·손상 같은 읽기 오류는 그대로 멈춘다.
    def broken(asof=None):
        raise OSError("s3 읽기 실패")

    _stub_asset_master_sources(monkeypatch, tmp_path, broken)

    with pytest.raises(OSError, match="s3 읽기 실패"):
        bi.build_asset_master()
