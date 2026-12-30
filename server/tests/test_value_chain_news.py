"""가치사슬 단계별 보도 — module/value_chain_news와 GET /insight/value-chain/news (설계 2026-12-11 가치사슬 §5). 합성 자료."""

import json
from datetime import datetime

import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers import insight
from datastore import storage
from module import value_chain_news as vcn
from module.kr_intraday import KST

NOW = datetime(2026, 12, 30, 22, 30, tzinfo=KST)


def stock(ticker, name, mktcap, ret, status="aggregated"):
    returns = ret if isinstance(ret, dict) else {"1d": ret, "1w": ret, "1m": ret}
    return {"ticker": ticker, "name": name, "mktcap": mktcap, "returns": returns, "status": status}


def report(stages, unstaged=None, as_of="2026-12-30"):
    return {
        "as_of": as_of,
        "periods": [
            {"key": "1d", "start": "2026-12-29"},
            {"key": "1w", "start": "2026-12-22"},
            {"key": "1m", "start": "2026-11-27"},
        ],
        "chains": [
            {
                "key": "battery",
                "stages": [{"key": key, "stocks": stocks} for key, stocks in stages.items()],
                "unstaged": {"key": "unstaged", "stocks": unstaged} if unstaged else None,
            }
        ],
    }


def news(number, tickers, at="2026-12-30T10:00:00+09:00", **over):
    return {
        "id": f"n{number}", "kind": "news", "tickers": tickers, "title": f"기사 {number}", "publisher": "합성일보",
        "url": f"https://example.com/{number}", "headline": f"합성일보: 기사 {number}", "update": False,
        "published_at": at, **over,
    }


def note(ticker, sources, at="2026-12-30T01:00:00Z"):
    return {
        "id": f"note/open:{ticker}", "kind": "note", "tickers": [ticker], "title": "지수 하락 기여가 가장 컸다.",
        "label": "데이터", "headline": "장중 노트", "chg_pct": None, "sources": sources, "published_at": at,
    }


def saved(*items, since="2026-11-01T00:00:00+09:00", checked="2026-12-30T22:29:00+09:00"):
    return {"since": since, "checked_at": checked, "items": list(items)}


CELL = [stock("000010", "가나배터리", 100e12, 0.01), stock("000020", "다라배터리", 20e12, -0.10),
        stock("000030", "마바배터리", 5e12, 0.02)]


def picked(answer, period="1d", stage="B4"):
    return answer["periods"][period]["chains"]["battery"][stage]


def test_the_stocks_that_moved_the_stage_most_come_first():
    answer = vcn.pick(report({"B4": CELL}), saved(news(1, ["000030"]), news(2, ["000010"]), news(3, ["000020"])), NOW)
    out = picked(answer)
    # 다라 20조가 10% 내려 2.2조, 가나 100조가 1% 올라 1조, 마바 0.1조
    assert [item["ticker"] for item in out["items"]] == ["000020", "000010"]
    assert out["count"] == 3
    first = out["items"][0]
    assert first == {
        "ticker": "000020", "name": "다라배터리", "return": -0.10, "title": "기사 3", "publisher": "합성일보",
        "url": "https://example.com/3", "published_at": "2026-12-30T10:00:00+09:00",
    }


def test_two_stocks_come_before_a_second_article_of_the_same_stock():
    items = [news(1, ["000020"], "2026-12-30T14:00:00+09:00"), news(2, ["000020"], "2026-12-30T09:00:00+09:00"),
             news(3, ["000030"], "2026-12-30T08:00:00+09:00")]
    out = picked(vcn.pick(report({"B4": CELL}), saved(*items), NOW))
    assert [item["url"][-1] for item in out["items"]] == ["1", "3"]
    alone = picked(vcn.pick(report({"B4": CELL}), saved(*items[:2]), NOW))
    assert [item["url"][-1] for item in alone["items"]] == ["1", "2"]


def test_an_article_naming_two_stocks_of_a_stage_is_shown_and_counted_once():
    out = picked(vcn.pick(report({"B4": CELL}), saved(news(1, ["000010", "000020"])), NOW))
    assert out["count"] == 1 and [item["ticker"] for item in out["items"]] == ["000020"]


@pytest.mark.parametrize(
    ("at", "periods"),
    [
        ("2026-12-29T15:29:00+09:00", {"1w", "1m"}),  # 전날 장중 — 1일 수익률이 시작되기 전
        ("2026-12-29T06:30:00Z", {"1d", "1w", "1m"}),  # 전날 15시 30분
        ("2026-12-30T23:59:00+09:00", {"1d", "1w", "1m"}),
        ("2026-12-31T00:00:00+09:00", set()),  # 기준일 다음 날 — 이 수익률 뒤의 글
        ("2026-11-27T15:00:00+09:00", set()),
    ],
)
def test_only_articles_of_the_return_window_count(at, periods):
    answer = vcn.pick(report({"B4": CELL}), saved(news(1, ["000010"], at)), NOW)
    assert {key for key, value in answer["periods"].items() if value["chains"]} == periods


def test_note_sentences_are_not_news_but_the_articles_they_cite_are():
    cited = {"title": "가나배터리, 새 공장 착공", "publisher": "합성통신", "url": "https://example.com/c",
             "published_at": "2026-12-30T00:11:17Z"}
    general = {**cited, "title": "코스피 하락 마감", "url": "https://example.com/g"}
    roundup = {**cited, "title": "[합성통신 이 시각 헤드라인] 가나배터리 착공", "url": "https://example.com/r"}
    out = picked(vcn.pick(report({"B4": CELL}), saved(note("000010", [general, roundup, cited])), NOW))
    assert out["count"] == 1
    assert (out["items"][0]["title"], out["items"][0]["publisher"]) == ("가나배터리, 새 공장 착공", "합성통신")
    assert vcn.pick(report({"B4": CELL}), saved(note("000010", [])), NOW)["periods"]["1d"]["chains"] == {}


def test_stocks_left_out_of_the_stage_figures_bring_no_article():
    stocks = [stock("000010", "가나배터리", 1e12, 0.01, status="thin"), stock("000020", "다라배터리", None, None, "missing"),
              stock("000030", "마바배터리", 5e12, {"1d": 0.02, "1w": None, "1m": None})]
    answer = vcn.pick(report({"B4": stocks}), saved(news(1, ["000010"]), news(2, ["000020"]), news(3, ["000030"])), NOW)
    assert picked(answer)["count"] == 1 and answer["periods"]["1w"]["chains"] == {}


def test_the_unstaged_block_has_its_own_articles():
    answer = vcn.pick(report({"B4": CELL}, unstaged=[stock("000090", "사아전지", 1e12, 0.03)]), saved(news(1, ["000090"])), NOW)
    assert picked(answer, stage="unstaged")["count"] == 1 and "B4" not in answer["periods"]["1d"]["chains"]["battery"]


@pytest.mark.parametrize(
    ("since", "covered"),
    [
        ("2026-12-01T00:00:00+09:00", {"1d": "full", "1w": "full", "1m": "partial"}),
        ("2026-12-30T13:29:29+09:00", {"1d": "partial", "1w": "partial", "1m": "partial"}),
        ("2026-12-31T09:00:00+09:00", {"1d": "none", "1w": "none", "1m": "none"}),
    ],
)
def test_it_says_how_much_of_the_period_was_collected(since, covered):
    answer = vcn.pick(report({"B4": CELL}), saved(since=since), NOW)
    assert {key: value["covered"] for key, value in answer["periods"].items()} == covered


def test_articles_older_than_the_collection_are_still_shown_as_partial():
    # 모으기 시작할 때 발행본에 남아 있던 앞선 글
    answer = vcn.pick(report({"B4": CELL}), saved(news(1, ["000010"]), since="2026-12-31T09:00:00+09:00"), NOW)
    assert picked(answer)["count"] == 1 and answer["periods"]["1d"]["covered"] == "partial"


def test_a_month_longer_than_the_kept_days_is_partial():
    answer = vcn.pick(report({"B4": CELL}), saved(since="2026-01-01T00:00:00+09:00"), NOW)
    # 1개월(11월 27일부터 33일)은 30일 보관보다 길다
    assert answer["periods"]["1m"]["covered"] == "partial" and answer["periods"]["1w"]["covered"] == "full"


def test_states():
    late = saved(checked="2026-12-30T18:00:00+09:00")
    assert vcn.pick(report({"B4": CELL}), late, NOW)["state"] == "stale"
    assert vcn.pick(report({"B4": CELL}), saved(), NOW)["state"] == "ready"
    empty = vcn.pick(report({"B4": CELL}), None, NOW)
    assert (empty["state"], empty["periods"]) == ("awaiting", {})


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    app = FastAPI()
    app.include_router(insight.router)
    return TestClient(app)


def test_the_api_joins_the_built_report_and_the_kept_news(client):
    assert client.get("/insight/value-chain/news").json() == {"as_of": None}
    row = {"as_of": "2026-12-30", "calculation_version": "x", "report_json": json.dumps(report({"B4": CELL}))}
    storage.write_parquet(pd.DataFrame([row]), "insight", "value_chain.parquet")
    assert client.get("/insight/value-chain/news").json()["state"] == "awaiting"
    storage.write_json(saved(news(1, ["000010"])), "market_desk", "stock_news.json")
    answer = client.get("/insight/value-chain/news").json()
    assert answer["as_of"] == "2026-12-30" and picked(answer)["count"] == 1


def test_an_unreadable_news_file_does_not_fail_the_request(client, monkeypatch):
    row = {"as_of": "2026-12-30", "calculation_version": "x", "report_json": json.dumps(report({"B4": CELL}))}
    storage.write_parquet(pd.DataFrame([row]), "insight", "value_chain.parquet")
    monkeypatch.setattr(storage, "read_json", lambda *parts: (_ for _ in ()).throw(OSError("S3")))
    response = client.get("/insight/value-chain/news")
    assert response.status_code == 200 and response.json()["state"] == "unavailable"
