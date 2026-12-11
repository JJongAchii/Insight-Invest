import pandas as pd
import pytest

from module import asset_master as am


def _source_parts():
    kr_master = pd.DataFrame(
        {
            "asof": pd.to_datetime(["2026-08-20", "2026-08-20"]),
            "ticker": ["005930", "462860"],
            "market": ["KOSPI", "KOSDAQ"],
            "name": ["삼성전자", "더즌"],
            "sector": ["전기전자", "통신"],
            "mktcap": [500_000, 150_000],
        }
    )
    etf = pd.DataFrame(
        {
            "date": pd.to_datetime(["2026-08-20"]),
            "ticker": ["069500"],
            "name": ["KODEX 200"],
            "index_name": ["코스피 200"],
            "mktcap": [10_000],
            "aum": [0],
            "shares": [100],
        }
    )
    etf_prices = pd.DataFrame(
        {
            "date": pd.to_datetime(["2026-08-19", "2026-08-20"]),
            "ticker": ["069500", "069500"],
            "nav": [94.0, 95.5],
        }
    )
    us = pd.DataFrame(
        {
            "asof": pd.to_datetime(["2026-08-20", "2026-08-20", "2026-08-20"]),
            "ticker": ["AAPL", "SPY", "WARRANT"],
            "name": ["Apple", "SPDR S&P 500 ETF", "Some Warrant"],
            "type": ["CS", "ETF", "WARRANT"],
            "active": [True, True, True],
        }
    )
    details = pd.DataFrame(
        {
            "ticker": ["AAPL", "SPY"],
            "asof": pd.to_datetime(["2026-08-18", "2026-08-19"]),
            "market_cap": [3_000_000, None],
            "shares_outstanding": [15_000, 1_000],
            "weighted_shares_outstanding": [14_000, None],
            "sic_description": ["Technology", None],
            "list_date": pd.to_datetime(["1980-12-12", "1993-01-22"]),
        }
    )
    prices = pd.DataFrame(
        {
            "date": pd.to_datetime(["2026-08-20", "2026-08-20"]),
            "ticker": ["AAPL", "SPY"],
            "close": [200.0, 500.0],
        }
    )
    return (
        am.kr_stock_rows(kr_master),
        am.kr_etf_rows(etf, etf_prices),
        am.us_rows(us, details, prices),
    )


def test_reconcile_preserves_ids_and_adds_new_listing_stably():
    source = am.compose_source_master(*_source_parts())
    assert str(source["marketcap"].dtype) == "Int64"
    assert str(source["shares_outstanding"].dtype) == "Int64"
    assert str(source["fund_size"].dtype) == "Int64"
    aapl = source[source["ticker"].eq("AAPL")].iloc[0]
    spy = source[source["ticker"].eq("SPY")].iloc[0]
    assert aapl["security_subtype"] == "CS"
    assert aapl["marketcap"] == 2_800_000
    assert aapl["marketcap_source"] == "massive_close_x_weighted_shares"
    assert aapl["marketcap_as_of"] == "2026-08-20"
    assert aapl["reference_as_of"] == "2026-08-18"
    assert pd.isna(spy["marketcap"])
    assert spy["fund_size"] == 500_000
    assert spy["fund_size_source"] == "estimate_close_x_share_class_shares"
    # KRX 순자산총액이 0으로 와도 같은 날 상장좌수 × NAV로 잰다 (100좌 × 95.5).
    kodex = source[source["ticker"].eq("069500")].iloc[0]
    assert kodex["fund_size"] == 9_550
    assert kodex["fund_size_source"] == "krx_shares_x_nav"
    registry = pd.DataFrame(
        [
            {"meta_id": 2951, "iso_code": "KR", "ticker": "005930", "created_at": "old"},
            {"meta_id": 1, "iso_code": "US", "ticker": "SPY", "created_at": "old"},
        ]
    )

    master, updated, added = am.reconcile_registry(source, registry, "2026-08-20")

    ids = master.set_index(["iso_code", "ticker"])["meta_id"]
    assert ids[("KR", "005930")] == 2951
    assert ids[("US", "SPY")] == 1
    assert ids[("KR", "462860")] > 2951
    assert master.loc[master["ticker"].eq("462860"), "name"].item() == "더즌"
    assert "WARRANT" not in set(master["ticker"])
    assert added == 3

    rerun, rerun_registry, rerun_added = am.reconcile_registry(source, updated, "2026-08-21")
    pd.testing.assert_series_equal(master["meta_id"], rerun["meta_id"])
    pd.testing.assert_frame_equal(updated, rerun_registry)
    assert rerun_added == 0


def test_compose_rejects_cross_source_duplicate_key():
    kr, etf, us = _source_parts()
    etf = etf.copy()
    etf.loc[:, "ticker"] = "005930"
    with pytest.raises(ValueError, match="키 중복"):
        am.compose_source_master(kr, etf, us)


def test_reference_coverage_fails_loudly():
    source = am.compose_source_master(*_source_parts())
    registry = pd.DataFrame(columns=am.REGISTRY_COLUMNS)
    master, _, _ = am.reconcile_registry(source, registry, "2026-08-20")

    with pytest.raises(ValueError, match="462999"):
        am.assert_ticker_coverage(master, "intraday", ["462860", "462999"])


def test_catalog_is_code_owned_not_storage(monkeypatch):
    from datastore import catalog

    assert catalog.strategy_df()["strategy"].tolist() == ["eq", "dual_mmt"]
    assert "CPIAUCSL" in set(catalog.macro_df()["fred"])


def test_kr_etf_fund_size_is_blank_without_that_days_nav():
    meta = pd.DataFrame(
        {
            "date": pd.to_datetime(["2026-12-09", "2026-12-09"]),
            "ticker": ["069500", "0000D0"],
            "name": ["KODEX 200", "새 ETF"],
            "index_name": ["코스피 200", "새 지수"],
            "mktcap": [20_000, 400],
            "aum": [0, 0],
            "shares": [250, 10],
        }
    )
    # 0000D0은 전날 NAV만 있다 — 다른 날 NAV로 채우지 않고 비워 둔다.
    prices = pd.DataFrame(
        {
            "date": pd.to_datetime(["2026-12-09", "2026-12-08"]),
            "ticker": ["069500", "0000D0"],
            "nav": [82_040.79, 10_000.0],
        }
    )
    rows = am.kr_etf_rows(meta, prices).set_index("ticker")
    assert rows.loc["069500", "fund_size"] == round(250 * 82_040.79)
    assert pd.isna(rows.loc["0000D0", "fund_size"])
    assert set(rows["fund_size_source"]) == {"krx_shares_x_nav"}
    # 가격 표 없이 부르면 0이 아니라 빈 값이다.
    assert am.kr_etf_rows(meta)["fund_size"].isna().all()


def _us_listings_with_blank_names():
    """2026-12-10 Massive 빈티지 — 그날 상장한 STSY는 이름이 비어 와서 마스터 빌드가 멈췄다."""
    tickers = pd.DataFrame(
        {
            "asof": pd.to_datetime(["2026-12-10"] * 4),
            "ticker": ["AAPL", "STSY", "BLNK", "NONM"],
            "name": ["Apple Inc.", None, "  ", None],
            "type": ["CS", "ETF", "ETF", "ETF"],
            "active": [True, True, True, True],
        }
    )
    details = pd.DataFrame(
        {
            "ticker": ["AAPL"],
            "asof": pd.to_datetime(["2026-12-09"]),
            "market_cap": [3_000_000],
            "shares_outstanding": [15_000],
            "weighted_shares_outstanding": [14_000],
            "sic_description": ["Technology"],
            "list_date": pd.to_datetime(["1980-12-12"]),
        }
    )
    # 같은 날 Nasdaq Trader 심볼 디렉터리(qdata us_symbols 스키마). NONM은 여기에도 없다.
    symbols = pd.DataFrame(
        {
            "date": pd.to_datetime(["2026-12-10"] * 3),
            "ticker": ["AAPL", "STSY", "BLNK"],
            "name": [
                "Apple Inc. - Common Stock",
                "iShares Systematic Treasury Active ETF",
                "Blank Name Test ETF",
            ],
            "exchange": ["NASDAQ", "CBOE BZX", "NYSE ARCA"],
            "is_etf": [False, True, True],
            "is_test": [False, False, False],
            "financial_status": ["N", None, None],
            "round_lot": pd.array([100, 100, 100], dtype="Int64"),
        }
    )
    return tickers, details, symbols


def _registry(*keys):
    return pd.DataFrame(
        [
            {"meta_id": i + 1, "iso_code": iso, "ticker": ticker, "created_at": "old"}
            for i, (iso, ticker) in enumerate(keys)
        ],
        columns=am.REGISTRY_COLUMNS,
    )


def test_fill_blank_names_takes_the_symbol_directory_name():
    tickers, details, symbols = _us_listings_with_blank_names()
    rows = am.us_rows(tickers, details)
    assert am.blank_name_tickers(rows) == ["BLNK", "NONM", "STSY"]  # 공백뿐인 이름도 빈 이름이다

    filled = am.fill_blank_names(rows, symbols)

    names = filled.set_index("ticker")["name"]
    assert names["STSY"] == "iShares Systematic Treasury Active ETF"
    assert names["BLNK"] == "Blank Name Test ETF"
    assert names["AAPL"] == "Apple Inc."  # Massive 이름이 있으면 디렉터리 표기로 바꾸지 않는다
    assert am.blank_name_tickers(filled) == ["NONM"]


def test_an_unnamed_listing_without_an_app_id_is_left_out_and_the_rest_composes():
    tickers, details, symbols = _us_listings_with_blank_names()
    rows = am.fill_blank_names(am.us_rows(tickers, details), symbols)

    us, dropped = am.drop_unnamed(rows, _registry(("KR", "005930"), ("US", "AAPL")))

    assert dropped == ["NONM"]
    kr, etf, _ = _source_parts()
    source = am.compose_source_master(kr, etf, us)
    assert set(source.loc[source["iso_code"].eq("US"), "ticker"]) == {"AAPL", "STSY", "BLNK"}


def test_an_unnamed_ticker_that_already_has_an_app_id_stops_instead_of_dropping():
    # 이미 ID가 있는 종목은 보유·관심·전략이 참조할 수 있다 — 빼면 그 화면이 깨지므로 예전처럼 멈춘다.
    tickers, details, symbols = _us_listings_with_blank_names()
    rows = am.fill_blank_names(am.us_rows(tickers, details), symbols)

    with pytest.raises(ValueError, match="NONM"):
        am.drop_unnamed(rows, _registry(("US", "AAPL"), ("US", "NONM")))


def test_compose_still_stops_on_a_blank_korean_name():
    # 이름 없는 종목을 빼는 것은 미국 신규 상장 한정이다 — 한국 원천의 빈 이름은 여전히 빌드를 멈춘다.
    kr, etf, us = _source_parts()
    etf = etf.copy()
    etf.loc[:, "name"] = None
    with pytest.raises(ValueError, match="종목명 누락"):
        am.compose_source_master(kr, etf, us)
