"""테크 피드 API — ai-company가 게시한 tech.json만 읽고, 본 시각은 주요 뉴스와 따로 기억한다."""

from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.main import app
from datastore import storage
from module.kr_intraday import KST


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    monkeypatch.delenv("API_TOKEN", raising=False)
    return TestClient(app)


def ago(**delta):
    return (datetime.now(KST) - timedelta(**delta)).isoformat()


def post(key, received, *, source="geeknews", published=None, **fields):
    return {"source": source, "title": f"글 {key}", "summary": "피드에 있던 설명", "url": f"https://news.hada.io/topic?id={key}",
            "published_at": published or received, "received_at": received, **fields}


def publish(items, *, checked=None, sources=None):
    checked = checked or ago(minutes=5)
    storage.write_json({"version": 1, "checked_at": checked, "items": items, "sources": sources or [
        {"id": "geeknews", "publisher": "GeekNews", "last_success": checked},
        {"id": "toss-tech", "publisher": "토스 기술 블로그", "last_success": checked},
    ]}, "market_desk", "tech.json")
    return checked


def read(client):
    response = client.get("/market-desk/tech")
    assert response.status_code == 200
    return response.json()


def titles(payload):
    return [item["title"] for item in payload["items"]]


def test_before_the_first_publication_the_tab_is_empty_not_broken(client):
    assert read(client) == {"state": "awaiting", "checked_at": None, "items": [], "sources": [], "seen_through": None}


def test_posts_are_listed_by_the_time_the_feed_delivered_them(client):
    late = post("late", ago(minutes=3), source="toss-tech", published=ago(hours=9))
    checked = publish([post("old", ago(hours=5)), late, post("new", ago(minutes=20))])
    saved = read(client)
    assert titles(saved) == ["글 late", "글 new", "글 old"]
    assert saved["state"] == "ready" and saved["checked_at"] == checked
    assert saved["items"][0] == late
    assert [(s["id"], s["publisher"], s["stopped"]) for s in saved["sources"]] == [
        ("geeknews", "GeekNews", False), ("toss-tech", "토스 기술 블로그", False)]


@pytest.mark.parametrize("minutes, state", [(59, "ready"), (61, "stale")])
def test_an_hour_without_a_collection_is_late(client, minutes, state):
    publish([post("a", ago(hours=2))], checked=ago(minutes=minutes))
    saved = read(client)
    assert saved["state"] == state and titles(saved) == ["글 a"]


def test_a_malformed_post_is_left_out_without_taking_the_others(client):
    good = post("good", ago(minutes=5))
    undated = post("undated", ago(minutes=5))
    del undated["received_at"]
    publish([post("script", ago(minutes=1), url="javascript:alert(1)"), undated, "글이 아님", None,
             post("stranger", ago(minutes=1), source="unregistered"), post("empty", ago(minutes=1), title=""), good])
    assert titles(read(client)) == ["글 good"]


def test_only_a_source_that_fails_while_others_succeed_is_reported_as_stopped(client):
    checked = ago(minutes=5)
    sources = [{"id": "geeknews", "publisher": "GeekNews", "last_success": checked},
               {"id": "deepmind", "publisher": "Google DeepMind", "last_success": ago(minutes=5, hours=23)},
               {"id": "github", "publisher": "GitHub Engineering", "last_success": ago(minutes=5, hours=25)},
               {"id": "added", "publisher": "새 소스", "last_success": None}]
    publish([post("a", ago(hours=2))], checked=checked, sources=sources)
    saved = read(client)
    assert {s["id"]: s["stopped"] for s in saved["sources"]} == {
        "geeknews": False, "deepmind": False, "github": True, "added": True}
    assert saved["sources"][2]["last_success"] == sources[2]["last_success"]


def test_a_stopped_collector_is_one_late_feed_not_twelve_stopped_sources(client):
    two_days = ago(days=2)
    publish([post("a", ago(days=2, hours=1))], checked=two_days)
    saved = read(client)
    assert saved["state"] == "stale" and not any(source["stopped"] for source in saved["sources"])


@pytest.mark.parametrize("raw", ["{broken", "{}", '{"version": 2, "checked_at": "2026-12-29T10:00:00+09:00"}', "[]"])
def test_an_unreadable_publication_is_an_error(client, tmp_path, raw):
    (tmp_path / "market_desk").mkdir()
    (tmp_path / "market_desk" / "tech.json").write_text(raw)
    assert client.get("/market-desk/tech").status_code == 503


def test_a_visit_is_remembered_apart_from_the_news_and_never_moves_back(client):
    first, second = ago(hours=2), ago(minutes=30)
    publish([post("a", first), post("b", second)])
    assert client.put("/market-desk/tech/seen", json={"through": second}).json() == {"seen_through": second}
    assert client.put("/market-desk/tech/seen", json={"through": first}).json() == {"seen_through": second}
    assert read(client)["seen_through"] == second
    assert client.get("/market-desk/news/status").json()["seen_through"] is None
    client.put("/market-desk/news/seen", json={"through": first})
    assert read(client)["seen_through"] == second


def test_a_visit_cannot_be_recorded_ahead_of_now(client):
    publish([post("a", ago(minutes=30))])
    ahead = (datetime.now(KST) + timedelta(days=2)).isoformat()
    seen = datetime.fromisoformat(client.put("/market-desk/tech/seen", json={"through": ahead}).json()["seen_through"])
    assert seen <= datetime.now(KST) + timedelta(seconds=5)
    assert client.put("/market-desk/tech/seen", json={"through": "2026-12-29T10:00:00"}).status_code == 422
