"""Quant Data's published objects and bounded observation-date metadata."""

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from functools import lru_cache, partial
from pathlib import PurePosixPath
from urllib.parse import urlsplit

from botocore.exceptions import BotoCoreError, ClientError

from datastore import institutions, storage

logger = logging.getLogger(__name__)

READ_ERRORS = (BotoCoreError, ClientError, ImportError, OSError, RuntimeError, ValueError)
GROUPS = ("한국 시장", "미국 시장", "거시 지표", "공시·IPO", "이력·참조", "기타")
RADAR_HEALTH_PREFIX = "research-radar/realtime/health"

# Only use a date axis whose meaning is known. New publications still appear in
# the catalog while their observation date is unconfigured.
DATASETS = {
    "krx_prices": ("한국 시장", "KRX 주식 일간 시세", "date", "거래일"),
    "krx_flows": ("한국 시장", "KRX 투자자별 수급", "date", "거래일"),
    "krx_fundamental": ("한국 시장", "KRX 주식 투자지표", "date", "거래일"),
    "krx_etf": ("한국 시장", "KRX ETF 시세", "date", "거래일"),
    "krx_etf_meta": ("한국 시장", "KRX ETF 거래 정보", "date", "거래일"),
    "krx_etf_profile": ("한국 시장", "KRX ETF 기본 정보", "asof", "스냅샷일"),
    "krx_index": ("한국 시장", "코스피·코스닥 지수", "date", "거래일"),
    "krx_index_prices": ("한국 시장", "KRX 전체 지수 시세", "date", "거래일"),
    "krx_index_fundamental": ("한국 시장", "KRX 지수 투자지표", "date", "거래일"),
    "krx_index_master": ("한국 시장", "KRX 지수 목록", "asof", "스냅샷일"),
    "krx_sector": ("한국 시장", "KRX 업종 분류", "date", "분류 기준일"),
    "krx_stock_master": ("한국 시장", "KRX 종목 목록", "asof", "스냅샷일"),
    "krx_close_prices": ("한국 시장", "KRX 정규장 종가", "date", "거래일"),
    "krx_close_index": ("한국 시장", "KRX 정규장 지수", "date", "거래일"),
    "krx_close_flows": ("한국 시장", "KRX 정규장 수급", "date", "거래일"),
    "prices": ("미국 시장", "Yahoo Finance 미국 ETF·주가", "date", "거래일"),
    "us_prices": ("미국 시장", "Massive 미국 전 종목 시세", "date", "거래일"),
    "us_shortvol": ("미국 시장", "FINRA 공매도 거래량", "date", "거래일"),
    "us_symbols": ("미국 시장", "Nasdaq Trader 종목 코드", "date", "스냅샷일"),
    "us_dividends": ("미국 시장", "미국 배당 이벤트", "asof", "스냅샷일"),
    "us_splits": ("미국 시장", "미국 주식분할 이벤트", "asof", "스냅샷일"),
    "us_tickers": ("미국 시장", "Massive 미국 상장 종목", "asof", "스냅샷일"),
    "us_ticker_details": ("미국 시장", "미국 종목 상세", "asof", "스냅샷일"),
    "us_ticker_events": ("미국 시장", "미국 종목 변경 이벤트", "asof", "스냅샷일"),
    "us_etp_master": ("미국 시장", "미국 ETP 목록", "end", "분류 구간 종료일"),
    "fred": ("거시 지표", "FRED 미국 경제지표", "date", "관측일"),
    "ecos": ("거시 지표", "ECOS 한국 경제지표", "date", "관측일"),
    "oecd_cli": ("거시 지표", "OECD 경기선행지수", "period", "기준월"),
    "dart_fundamental": ("공시·IPO", "DART 한국 기업 공시", "effective_dt", "공시 반영일"),
    "ipo_events": ("공시·IPO", "IPO 공모 이벤트", "first_filed", "최초 접수일"),
    "ipo_documents": ("공시·IPO", "IPO 공시 문서", "filed_date", "접수일"),
    "ipo_observations": ("공시·IPO", "IPO 공시 관측치", "filed_date", "접수일"),
    "sec_filings": ("공시·IPO", "SEC 제출 목록", "filed", "제출일"),
    "sec_fundamental": ("공시·IPO", "SEC 재무 공시", "filed", "제출일"),
    "sec_insider": ("공시·IPO", "SEC 내부자 거래 공시", "filed", "제출일"),
    "sec_13f": ("공시·IPO", "SEC 13F 기관 보유내역", "filed", "제출일"),
    "sec_nport": ("공시·IPO", "SEC N-PORT 펀드 보유내역", "filed", "제출일"),
    "sec_nport_fund": ("공시·IPO", "SEC N-PORT 펀드 정보", "filed", "제출일"),
    "sec_tickers": ("공시·IPO", "SEC 상장사 목록", "asof", "스냅샷일"),
    "binance_usdtm_klines": ("이력·참조", "가상자산 선물 시세 이력", "event_time", "거래일(UTC)"),
    "cusip_map": ("이력·참조", "미국 증권 식별번호 매핑", None, "정적 매핑"),
    "krx_security_continuity_coverage": ("이력·참조", "KRX 종목 연결 범위", "window_end", "이력 종료일"),
    "krx_security_continuity_events": ("이력·참조", "KRX 종목 변경 사건", "effective_date", "이력 사건일"),
    "krx_security_continuity_legs": ("이력·참조", "KRX 종목 승계 연결", "successor_available_date", "승계 종목 확인일"),
    "us_ticker_history": ("이력·참조", "미국 종목 코드 변경 이력", "valid_from", "변경 적용일"),
}


def _identity(item: dict) -> tuple:
    return tuple(item.get(key) for key in ("uri", "size_bytes", "last_modified", "etag", "version_id"))


@lru_cache(maxsize=256)
def _footer(dataset: str, identity: tuple) -> tuple[int, dict]:
    from qdata.api import inspect_dataset

    inspected = inspect_dataset(dataset, sample_rows=0)
    if _identity(inspected["source"]) != identity:
        raise ValueError("Lake publication changed after listing")
    return inspected["row_count"], inspected["date_bounds"]


def _dataset(item: dict, *, inspect: bool = True) -> dict:
    name = item["dataset"]
    group, label, column, date_label = DATASETS.get(name, ("기타", name, None, None))
    published = item["last_modified"]
    if isinstance(published, (int, float)):
        published = datetime.fromtimestamp(published, UTC).isoformat()
    row = {
        "dataset": name,
        "group": group,
        "label": label,
        "published_at": published,
        "date_label": date_label,
        "as_of": None,
        "row_count": None,
        "date_state": "reference" if date_label else "unconfigured",
    }
    if column is None:
        return row
    if not inspect:
        row["date_state"] = "unchecked"
        return row

    row["date_state"] = "unavailable"
    try:
        row_count, bounds = _footer(name, _identity(item))
    except READ_ERRORS as exc:
        logger.info("Lake metadata unavailable for %s: %s", name, type(exc).__name__)
        return row

    row["row_count"] = row_count
    bound = bounds.get(column, {})
    if bound.get("statistics_complete") is True and bound.get("max"):
        latest = bound["max"]
        row["as_of"] = latest[:7] if column == "period" else latest[:10]
        row["date_state"] = "observed"
    return row


def _institutions_status() -> dict | None:
    try:
        status = institutions.load_status()
    except READ_ERRORS as exc:
        logger.warning("Institution collection status unavailable: %s", type(exc).__name__)
        return None
    if not isinstance(status, dict) or not status:
        return None
    return {
        **{key: status.get(key) for key in ("checked_at", "last_collected_at", "series")},
        "attention": [
            {"series_id": series_id, "state": state}
            for state in ("failed", "overdue", "unreadable")
            for series_id in status.get(state) or []
            if isinstance(series_id, str)
        ] + [
            {"series_id": item["series_id"], "state": "stopped"}
            for item in status.get("stopped") or []
            if isinstance(item, dict) and isinstance(item.get("series_id"), str)
        ],
    }


def _radar_source(fs, path: str) -> dict:
    source = PurePosixPath(path).stem
    row = {"source_id": source, "state": "unknown", "last_attempt_at": None, "last_success_at": None}
    try:
        health = json.loads(fs.cat_file(path, end=64 * 1024))
    except READ_ERRORS as exc:
        logger.info("Radar status unavailable for %s: %s", source, type(exc).__name__)
        return row
    if isinstance(health, dict) and health.get("source_id") == source:
        for key in ("last_attempt_at", "last_success_at"):
            row[key] = health[key] if isinstance(health.get(key), str) else None
        if health.get("state") in ("ok", "partial", "error"):
            row["state"] = health["state"]
    return row


def _radar_status(pool: ThreadPoolExecutor) -> list[dict] | None:
    root = urlsplit(storage.app_data_root())
    if root.scheme != "s3":
        return None

    import s3fs

    fs = s3fs.S3FileSystem(
        use_listings_cache=False,
        config_kwargs={"connect_timeout": 3, "read_timeout": 8, "retries": {"max_attempts": 1}},
    )
    try:
        entries = fs.ls(f"{root.netloc}/{RADAR_HEALTH_PREFIX}", detail=True)
    except READ_ERRORS as exc:
        logger.warning("Radar collection status unavailable: %s", type(exc).__name__)
        return None
    paths = sorted(
        item["name"] for item in entries
        if item["type"] == "file" and item["name"].endswith(".json") and item["size"] <= 64 * 1024
    )
    return list(pool.map(partial(_radar_source, fs), paths))


def snapshot(group: str | None = None) -> dict:
    if group == "radar":
        with ThreadPoolExecutor(max_workers=8) as pool:
            radar = _radar_status(pool)
        return {"checked_at": datetime.now(UTC).isoformat(), "datasets": [], "institutions": None, "radar": radar}

    from qdata.api import dataset_catalog

    catalog = dataset_catalog()
    rows = [_dataset(item, inspect=False) for item in catalog["datasets"]]
    if group is not None:
        names = {row["dataset"] for row in rows if row["group"] == group}
        # Only open footers for the requested group. Cache by publication identity.
        with ThreadPoolExecutor(max_workers=8) as pool:
            rows = list(pool.map(_dataset, (item for item in catalog["datasets"] if item["dataset"] in names)))
    rows.sort(key=lambda row: (GROUPS.index(row["group"]), row["dataset"]))
    return {
        "checked_at": catalog["observed_at"],
        "datasets": rows,
        "institutions": _institutions_status() if group is None else None,
        "radar": None,
    }
