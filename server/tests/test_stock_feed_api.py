"""GET /insight/stock-feed/{ticker} — 한 종목의 뉴스·노트와 공시 (설계 2026-12-11 §4)."""

from datetime import datetime, timedelta

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import app
from datastore import storage
from module import stock_disclosures, stock_news
from module.kr_intraday import KST

client = TestClient(app)


@pytest.fixture(autouse=True)
def lake(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    monkeypatch.delenv("API_TOKEN", raising=False)
    return tmp_path


def save_news(checked=None):
    now = checked or datetime.now(KST)
    at = (now - timedelta(minutes=5)).isoformat()
    item = {"id": "a", "title": "삼성전자 새 공정", "publisher": "합성일보", "headline": "삼성전자 새 공정", "update": False,
            "published_at": at, "sources": [{"title": "삼성전자 새 공정", "url": "https://example.test/a"}]}
    storage.write_json(stock_news.collect(None, [item], [], now, lambda: {"005930": "삼성전자"}),
                       "market_desk", "stock_news.json")


def save_filings():
    df = pd.DataFrame([("20261229000001", pd.Timestamp("2026-12-29"), "005930", "I", "거래소공시", "현금ㆍ현물배당결정", "합성", "유", "합성")],
                      columns=stock_disclosures.COLUMNS)
    storage.write_parquet(stock_disclosures.build_rows(df, pd.DatetimeIndex(["2026-12-28"])), "insight", "stock_disclosures.parquet")


def test_before_anything_is_collected_both_parts_wait():
    body = client.get("/insight/stock-feed/005930").json()
    assert (body["ticker"], body["news"]["state"], body["filings"]) == ("005930", "awaiting", {"state": "awaiting"})


def test_one_stock_gets_its_news_and_filings():
    save_news()
    save_filings()
    body = client.get("/insight/stock-feed/005930").json()
    assert (body["news"]["state"], [i["id"] for i in body["news"]["items"]]) == ("ready", ["a"])
    assert (body["filings"]["state"], body["filings"]["filings"][0]["title"]) == ("ready", "현금·현물배당결정")


def test_a_preferred_share_reads_the_companys_items():
    save_news()
    save_filings()
    body = client.get("/insight/stock-feed/005935").json()
    assert len(body["news"]["items"]) == 1 and len(body["filings"]["filings"]) == 1


def test_a_stock_without_filings_says_which_days_were_read():
    save_filings()
    filings = client.get("/insight/stock-feed/900110").json()["filings"]
    assert (filings["state"], filings["filings"], filings["period"], filings["as_of"]) == ("none", [], "12월 29일부터", "2026-12-29")


def test_a_damaged_news_file_does_not_hide_the_filings(lake):
    save_filings()
    (lake / "market_desk").mkdir()
    (lake / "market_desk" / "stock_news.json").write_text("{")
    body = client.get("/insight/stock-feed/005930").json()
    assert (body["news"]["state"], body["filings"]["state"]) == ("unavailable", "ready")
