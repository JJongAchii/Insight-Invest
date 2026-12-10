import hashlib
import json
from datetime import date
from urllib.parse import parse_qs, urlsplit

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.routers import institutions as router_module
from module import institutions_actuals, institutions_analyst, institutions_extraction

client = TestClient(app)
READ_SERIES = institutions_actuals.series

GS = "1" * 64
WMR_OLD = "2" * 64
WMR_NEW = "3" * 64
VIX = "4" * 64
LINK_ONLY = "5" * 64


def _item(
    doc_id,
    *,
    series_id,
    firm,
    title,
    first_seen_at,
    fmt="pdf",
    channel="fixed_snapshot",
    display="full",
    division="Asset Management",
    issue_date=None,
):
    sha = hashlib.sha256(doc_id.encode()).hexdigest()
    return {
        "doc_id": doc_id,
        "series_id": series_id,
        "firm": firm,
        "division": division,
        "series_title": title,
        "title": title,
        "title_source": "series",
        "format": fmt,
        "is_data": fmt in {"csv", "json", "xlsx"},
        "channel": channel,
        "first_seen_at": first_seen_at,
        "issue_date": issue_date,
        "url": f"https://example.com/{series_id}.{fmt}",
        "final_url": f"https://example.com/{series_id}.{fmt}",
        "house_view": False,
        "display": display,
        "ai_use": "allowed",
        "revisions": [
            {
                "sha256": sha,
                "seen_at": first_seen_at,
                "bytes": 1234,
                "final_url": f"https://example.com/{series_id}.{fmt}",
                "raw_key": f"institutions/raw/{series_id}/2026/11/{sha}.{fmt}",
            }
        ],
        "latest_sha": sha,
        "pages": 25 if fmt == "pdf" else 1,
        "text_status": "ok",
        "text_error": "",
        "text_file": True,
        "source_etag": "etag",
    }


DOCUMENTS = [
    _item(
        WMR_NEW,
        series_id="jpm-am-weekly-market-recap",
        firm="J.P. Morgan",
        title="Weekly Market Recap",
        first_seen_at="2026-11-30T07:25:00+00:00",
    ),
    _item(
        GS,
        series_id="gsam-weekly-market-monitor",
        firm="Goldman Sachs",
        title="Market Monitor",
        channel="dated_url",
        first_seen_at="2026-11-30T07:30:00+00:00",
        issue_date="2026-11-27",
    ),
    _item(
        VIX,
        series_id="cboe-vix-history",
        firm="Cboe",
        title="VIX index history (CSV)",
        fmt="csv",
        first_seen_at="2026-11-29T02:11:00+00:00",
        division="Cboe",
    ),
    _item(
        WMR_OLD,
        series_id="jpm-am-weekly-market-recap",
        firm="J.P. Morgan",
        title="Weekly Market Recap",
        first_seen_at="2026-11-27T08:12:20+00:00",
    ),
    _item(
        LINK_ONLY,
        series_id="link-only-series",
        firm="MSCI",
        title="Daily Equity Insights",
        first_seen_at="2026-11-26T08:00:00+00:00",
        display="link_only",
        division="MSCI",
    ),
]
# newest first, as the poller writes it
DOCUMENTS.sort(key=lambda d: d["first_seen_at"], reverse=True)


@pytest.fixture
def store(monkeypatch):
    states: dict[str, dict[str, bool]] = {}
    texts = {
        DOCUMENTS[0]["latest_sha"]: {
            "status": "ok",
            "parser_version": "pypdf-6.18.0+1",
            "pages": [f"page {n}" for n in range(1, 26)],
        }
    }
    payload = {
        "documents": {
            "schema_version": 1,
            "generated_at": "2026-11-30T07:38:00+00:00",
            "documents": DOCUMENTS,
        }
    }
    status = {
        "schema_version": 1,
        "last_collected_at": "2026-11-30T07:33:00+00:00",
        "checked_at": "2026-11-30T07:38:00+00:00",
        "series": {"total": 38, "ok": 35, "overdue": 2, "stopped": 1, "failed": 0},
        "stopped": [
            {
                "series_id": "stifel-weekly-market-perspectives",
                "status": "blocked",
                "reason": "blocked with HTTP 403",
            }
        ],
        "overdue": ["factset-earnings-insight", "wf-looking-ahead"],
    }

    def set_state(doc_id, *, key, value):
        current = states.setdefault(doc_id, {"read": False, "saved": False})
        current[key] = value
        return dict(current)

    fake = router_module.store
    monkeypatch.setattr(fake, "load_documents", lambda: payload["documents"])
    monkeypatch.setattr(fake, "load_status", lambda: status)
    monkeypatch.setattr(fake, "load_text", lambda sha: texts.get(sha))
    monkeypatch.setattr(fake, "doc_states", lambda: {k: dict(v) for k, v in states.items()})
    monkeypatch.setattr(
        fake, "set_read", lambda doc_id, *, read: set_state(doc_id, key="read", value=read)
    )
    monkeypatch.setattr(
        fake, "set_saved", lambda doc_id, *, saved: set_state(doc_id, key="saved", value=saved)
    )
    return {"payload": payload, "states": states, "texts": texts}


def test_status_and_docs_are_awaiting_before_the_first_projection(store, monkeypatch):
    monkeypatch.setattr(
        router_module.store,
        "load_documents",
        lambda: {"schema_version": 1, "generated_at": None, "documents": []},
    )
    monkeypatch.setattr(router_module.store, "load_status", lambda: None)

    status = client.get("/institutions/status").json()
    docs = client.get("/institutions/docs").json()

    assert status["state"] == "awaiting" and status["documents"] == 0
    assert status["series"] == {
        "total": 0,
        "ok": 0,
        "overdue": 0,
        "stopped": 0,
        "failed": 0,
        "waiting": 0,
        "unreadable": 0,
    }
    assert docs["state"] == "awaiting" and docs["items"] == [] and docs["total"] == 0


def test_status_reports_collection_health(store):
    status = client.get("/institutions/status").json()

    assert status["state"] == "ready"
    assert status["last_collected_at"] == "2026-11-30T07:33:00+00:00"
    assert status["checked_at"] == "2026-11-30T07:38:00+00:00"
    assert status["series"]["stopped"] == 1
    assert status["stopped"][0]["series_id"] == "stifel-weekly-market-perspectives"
    assert status["documents"] == 5


def test_docs_default_hides_data_files_and_sorts_newest_first(store):
    docs = client.get("/institutions/docs").json()

    assert [i["doc_id"] for i in docs["items"]] == [GS, WMR_NEW, WMR_OLD, LINK_ONLY]
    first = docs["items"][0]
    assert first["title"] == "Market Monitor" and first["firm"] == "Goldman Sachs"
    assert first["revision_count"] == 1 and first["read"] is False
    assert "raw_key" not in str(docs) and "source_etag" not in str(docs)
    with_data = client.get("/institutions/docs", params={"format": "all"}).json()
    assert VIX in [i["doc_id"] for i in with_data["items"]]
    only_data = client.get("/institutions/docs", params={"format": "data"}).json()
    assert [i["doc_id"] for i in only_data["items"]] == [VIX]


def test_filters_by_firm_series_state_and_format(store):
    by_firm = client.get("/institutions/docs", params={"firm": "J.P. Morgan"}).json()
    assert [i["doc_id"] for i in by_firm["items"]] == [WMR_NEW, WMR_OLD]
    by_series = client.get(
        "/institutions/docs", params={"series": "gsam-weekly-market-monitor"}
    ).json()
    assert [i["doc_id"] for i in by_series["items"]] == [GS]

    client.put(f"/institutions/docs/{WMR_NEW}/read", json={"read": True})
    client.put(f"/institutions/docs/{GS}/saved", json={"saved": True})
    unread = client.get("/institutions/docs", params={"state": "unread"}).json()
    assert WMR_NEW not in [i["doc_id"] for i in unread["items"]]
    saved = client.get("/institutions/docs", params={"state": "saved"}).json()
    assert [i["doc_id"] for i in saved["items"]] == [GS]

    facets = client.get("/institutions/docs").json()["facets"]
    assert facets["firms"][0] == {"firm": "J.P. Morgan", "count": 2}
    assert {
        "series_id": "gsam-weekly-market-monitor",
        "title": "Market Monitor",
        "firm": "Goldman Sachs",
        "count": 1,
    } in facets["series"]


def test_search_needs_every_token_and_understands_korean_firm_names(store):
    def ids(q):
        return [
            i["doc_id"] for i in client.get("/institutions/docs", params={"q": q}).json()["items"]
        ]

    assert ids("골드만 monitor") == [GS]
    assert ids("ｍｏｎｉｔｏｒ") == [GS]
    assert ids("제이피모건 recap") == [WMR_NEW, WMR_OLD]
    assert ids("monitor recap") == []


def test_search_ignores_dots_and_knows_short_firm_names(store):
    def ids(q):
        return [
            i["doc_id"] for i in client.get("/institutions/docs", params={"q": q}).json()["items"]
        ]

    assert ids("JP Morgan") == [WMR_NEW, WMR_OLD]
    assert ids("jpmorgan") == [WMR_NEW, WMR_OLD]
    assert ids("jpm recap") == [WMR_NEW, WMR_OLD]


def test_pagination_with_offset_and_limit(store):
    page = client.get("/institutions/docs", params={"limit": 2, "offset": 1}).json()

    assert page["total"] == 4 and page["offset"] == 1 and page["limit"] == 2
    assert [i["doc_id"] for i in page["items"]] == [WMR_NEW, WMR_OLD]


def test_detail_opens_the_archive_first_for_an_overwritten_fixed_address(store):
    old = client.get(f"/institutions/docs/{WMR_OLD}").json()
    new = client.get(f"/institutions/docs/{WMR_NEW}").json()

    assert old["open_default"] == "archive"
    assert (
        old["original_note"] == "이 주소는 지금 더 새 호를 보여 줍니다. 이 호는 수집본으로 보세요."
    )
    assert new["open_default"] == "original" and new["original_note"] == ""
    assert [p["doc_id"] for p in new["previous"]] == [WMR_OLD]
    assert new["revisions"] == [
        {
            "sha256": DOCUMENTS[1]["latest_sha"],
            "seen_at": DOCUMENTS[1]["first_seen_at"],
            "bytes": 1234,
        }
    ]


class _CheckedS3:
    """A real signer (offline) whose head_object answers from a script instead of S3."""

    def __init__(self, signer, head_error=None):
        self.signer = signer
        self.head_error = head_error
        self.heads = []

    def head_object(self, *, Bucket, Key):  # noqa: N803
        self.heads.append((Bucket, Key))
        if self.head_error:
            raise self.head_error
        return {}

    def generate_presigned_url(self, *args, **kwargs):
        return self.signer.generate_presigned_url(*args, **kwargs)


@pytest.fixture
def s3(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "AKIATESTTESTTESTTEST")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test-secret")
    monkeypatch.setenv("AWS_REGION", "ap-northeast-2")
    monkeypatch.setenv("INSTITUTIONS_BUCKET", "insight-invest-datalake")
    fake = _CheckedS3(router_module._s3())
    monkeypatch.setattr(router_module, "_s3", lambda: fake)
    return fake


def test_archive_link_is_presigned_for_five_minutes(store, s3):
    link = client.get(f"/institutions/docs/{GS}/archive").json()

    parts = urlsplit(link["url"])
    query = parse_qs(parts.query)
    gs = next(d for d in DOCUMENTS if d["doc_id"] == GS)
    assert gs["revisions"][0]["raw_key"] in parts.path
    assert "insight-invest-datalake" in parts.netloc + parts.path
    assert query["X-Amz-Algorithm"] == ["AWS4-HMAC-SHA256"]
    assert query["X-Amz-Expires"] == ["300"]
    assert link["filename"] == "gsam-weekly-market-monitor-2026-11-27.pdf"
    assert link["content_type"] == "application/pdf"
    assert set(link) == {"url", "expires_at", "filename", "content_type"}
    assert s3.heads == [("insight-invest-datalake", gs["revisions"][0]["raw_key"])]


def test_archive_of_a_missing_or_unreadable_original_says_why(store, s3):
    from botocore.exceptions import ClientError

    s3.head_error = ClientError(
        {"Error": {"Code": "404"}, "ResponseMetadata": {"HTTPStatusCode": 404}}, "HeadObject"
    )
    missing = client.get(f"/institutions/docs/{GS}/archive")
    assert missing.status_code == 404
    assert missing.json()["detail"] == "수집본 파일을 찾지 못했습니다. 원문으로 보세요."

    s3.head_error = ClientError(
        {"Error": {"Code": "SlowDown"}, "ResponseMetadata": {"HTTPStatusCode": 503}}, "HeadObject"
    )
    busy = client.get(f"/institutions/docs/{GS}/archive")
    assert busy.status_code == 503
    assert busy.json()["detail"] == "수집본을 지금 열 수 없습니다. 잠시 뒤 다시 시도하세요."


def test_archive_of_an_unknown_revision_is_404(store, s3):
    response = client.get(f"/institutions/docs/{GS}/archive", params={"sha": "f" * 64})

    assert response.status_code == 404


def test_link_only_document_has_no_archive_or_text(store):
    archive = client.get(f"/institutions/docs/{LINK_ONLY}/archive")
    text = client.get(f"/institutions/docs/{LINK_ONLY}/text")
    detail = client.get(f"/institutions/docs/{LINK_ONLY}").json()

    assert archive.status_code == 404
    assert archive.json()["detail"] == "이 자료는 수집본을 열 수 없습니다."
    assert text.status_code == 404
    assert detail["open_default"] == "original" and detail["display"] == "link_only"


def test_text_is_served_in_page_chunks(store):
    chunk = client.get(
        f"/institutions/docs/{DOCUMENTS[0]['doc_id']}/text", params={"start": 11, "count": 10}
    ).json()

    assert chunk["status"] == "ok" and chunk["total_pages"] == 25 and chunk["start"] == 11
    assert [p["n"] for p in chunk["pages"]] == list(range(11, 21))
    assert chunk["pages"][0]["text"] == "page 11"
    too_many = client.get(f"/institutions/docs/{DOCUMENTS[0]['doc_id']}/text", params={"count": 21})
    assert too_many.status_code == 422


def test_text_reports_a_failed_original_instead_of_pending(store):
    failed = dict(next(d for d in DOCUMENTS if d["doc_id"] == WMR_OLD))
    failed.update(text_status="failed", text_error="ClientError: AccessDenied", text_file=False)
    store["payload"]["documents"] = {
        **store["payload"]["documents"],
        "documents": [failed if d["doc_id"] == WMR_OLD else d for d in DOCUMENTS],
    }

    text = client.get(f"/institutions/docs/{WMR_OLD}/text").json()
    detail = client.get(f"/institutions/docs/{WMR_OLD}").json()

    assert text["status"] == "failed" and text["error"] == "ClientError: AccessDenied"
    assert detail["text_status"] == "failed" and detail["text_error"] == "ClientError: AccessDenied"


def test_text_is_pending_before_extraction(store):
    pending = client.get(f"/institutions/docs/{WMR_OLD}/text").json()

    assert pending == {
        "status": "pending",
        "error": "",
        "parser_version": None,
        "total_pages": 0,
        "source_pages": 0,
        "start": 1,
        "pages": [],
    }


def test_read_and_saved_round_trip_through_the_api(store):
    read = client.put(f"/institutions/docs/{GS}/read", json={"read": True}).json()
    saved = client.put(f"/institutions/docs/{GS}/saved", json={"saved": True}).json()
    unread = client.put(f"/institutions/docs/{GS}/read", json={"read": False}).json()

    assert read == {"doc_id": GS, "read": True, "saved": False}
    assert saved == {"doc_id": GS, "read": True, "saved": True}
    assert unread == {"doc_id": GS, "read": False, "saved": True}
    assert client.get(f"/institutions/docs/{GS}").json()["saved"] is True


def test_bad_doc_id_is_422_and_unknown_is_404(store):
    assert client.get("/institutions/docs/not-a-hash").status_code == 422
    assert client.put("/institutions/docs/not-a-hash/read", json={"read": True}).status_code == 422
    missing = client.get(f"/institutions/docs/{'e' * 64}")
    assert missing.status_code == 404
    assert missing.json()["detail"] == "자료를 찾지 못했습니다."


def test_router_is_registered_behind_the_access_middleware(store, monkeypatch):
    access_code = "test-access-code-with-enough-entropy"
    monkeypatch.setenv("API_TOKEN", "test-api-key")
    monkeypatch.setenv("SITE_ACCESS_HASH", hashlib.sha256(access_code.encode()).hexdigest())

    assert client.get("/institutions/status").status_code == 401
    allowed = client.get(
        "/institutions/status",
        headers={"X-API-Key": "test-api-key", "X-Site-Access": access_code},
    )
    assert allowed.status_code == 200


LISTING_DOC = "e" * 64


def test_docs_expose_publication_time_and_backfill(store):
    listing = _item(
        LISTING_DOC,
        series_id="apollo-daily-spark",
        firm="Apollo",
        title="Rates Are Still Restrictive",
        first_seen_at="2026-11-30T07:40:00+00:00",
        fmt="html",
        channel="feed",
        division="Apollo Academy",
    )
    listing.update(
        series_title="The Daily Spark",
        title_source="listing",
        published_at="2026-11-27T13:00:00+00:00",
        backfill=True,
    )
    store["payload"]["documents"] = {
        **store["payload"]["documents"],
        "documents": [listing, *DOCUMENTS],
    }

    items = client.get("/institutions/docs").json()["items"]

    first = items[0]
    assert first["doc_id"] == LISTING_DOC
    assert (first["published_at"], first["backfill"]) == ("2026-11-27T13:00:00+00:00", True)
    assert (first["title"], first["series_title"]) == (
        "Rates Are Still Restrictive",
        "The Daily Spark",
    )
    older = next(item for item in items if item["doc_id"] == GS)
    assert (older["published_at"], older["backfill"]) == (None, False)
    detail = client.get(f"/institutions/docs/{LISTING_DOC}").json()
    assert (detail["published_at"], detail["backfill"]) == ("2026-11-27T13:00:00+00:00", True)


@pytest.fixture
def alert_store(store, monkeypatch):
    saved = {"payload": None}
    subscriptions = {"rows": [{"subscription_id": "phone"}]}
    monkeypatch.setattr(router_module.store, "load_alert_settings", lambda: saved["payload"])
    monkeypatch.setattr(
        router_module.store, "save_alert_settings", lambda payload: saved.update(payload=payload)
    )
    monkeypatch.setattr(router_module.action_push, "config", lambda: {"enabled": True})
    monkeypatch.setattr(
        router_module.notification_store,
        "list_subscriptions",
        lambda active_only=True: pd.DataFrame(subscriptions["rows"]),
    )
    return {"saved": saved, "subscriptions": subscriptions}


def test_alert_settings_round_trip(alert_store):
    assert client.get("/institutions/alerts").json() == {
        "collection": False,
        "series": [],
        "topics": [],
        "outlooks": False,
        "push_ready": True,
    }

    on = client.put("/institutions/alerts/collection", json={"enabled": True}).json()
    followed = client.put(
        "/institutions/alerts/series/jpm-am-weekly-market-recap", json={"enabled": True}
    ).json()

    off = {"topics": [], "outlooks": False, "push_ready": True}
    assert on == {"collection": True, "series": [], **off}
    assert followed == {"collection": True, "series": ["jpm-am-weekly-market-recap"], **off}
    stored = alert_store["saved"]["payload"]
    assert (stored["schema_version"], stored["series"]) == (1, ["jpm-am-weekly-market-recap"])
    assert client.get("/institutions/alerts").json() == followed
    unfollowed = client.put(
        "/institutions/alerts/series/jpm-am-weekly-market-recap", json={"enabled": False}
    ).json()
    assert unfollowed == {"collection": True, "series": [], **off}


def test_topic_and_outlook_alerts_are_saved_and_listed(alert_store):
    followed = client.put("/institutions/alerts/topics/fed_policy", json={"enabled": True}).json()
    outlooks = client.put("/institutions/alerts/outlooks", json={"enabled": True}).json()

    assert followed == {
        "collection": False,
        "series": [],
        "topics": ["fed_policy"],
        "outlooks": False,
        "push_ready": True,
    }
    assert (outlooks["topics"], outlooks["outlooks"]) == (["fed_policy"], True)
    stored = alert_store["saved"]["payload"]
    assert (stored["topics"], stored["outlooks"]) == (["fed_policy"], True)
    assert client.get("/institutions/alerts").json() == outlooks
    off = client.put("/institutions/alerts/topics/fed_policy", json={"enabled": False}).json()
    assert (off["topics"], off["outlooks"]) == ([], True)


def test_each_alert_setting_keeps_the_others(alert_store):
    client.put("/institutions/alerts/topics/fed_policy", json={"enabled": True})
    client.put("/institutions/alerts/outlooks", json={"enabled": True})
    client.put("/institutions/alerts/collection", json={"enabled": True})
    latest = client.put(
        "/institutions/alerts/series/jpm-am-weekly-market-recap", json={"enabled": True}
    ).json()

    assert latest == {
        "collection": True,
        "series": ["jpm-am-weekly-market-recap"],
        "topics": ["fed_policy"],
        "outlooks": True,
        "push_ready": True,
    }


def test_an_unknown_topic_cannot_be_followed(alert_store):
    unknown = client.put("/institutions/alerts/topics/no_such_topic", json={"enabled": True})
    malformed = client.put("/institutions/alerts/topics/Bad-Topic", json={"enabled": True})
    gone = client.put("/institutions/alerts/topics/old_topic", json={"enabled": False})

    assert (unknown.status_code, unknown.json()["detail"]) == (404, "이 주제를 찾지 못했습니다.")
    assert malformed.status_code == 422
    assert gone.status_code == 200 and gone.json()["topics"] == []  # unfollowing always works


def test_push_is_not_ready_without_an_active_subscription(alert_store):
    alert_store["subscriptions"]["rows"] = []

    assert client.get("/institutions/alerts").json()["push_ready"] is False


def test_following_an_unknown_series_is_404(alert_store):
    unknown = client.put("/institutions/alerts/series/no-such-series", json={"enabled": True})
    malformed = client.put("/institutions/alerts/series/Bad_Series", json={"enabled": True})

    assert unknown.status_code == 404
    assert malformed.status_code == 422
    assert alert_store["saved"]["payload"] is None


def test_text_reports_the_source_page_count(store):
    doc = DOCUMENTS[0]
    store["texts"][doc["latest_sha"]]["source_pages"] = 340

    cut = client.get(f"/institutions/docs/{doc['doc_id']}/text").json()
    del store["texts"][doc["latest_sha"]]["source_pages"]  # text written before 1-C
    older = client.get(f"/institutions/docs/{doc['doc_id']}/text").json()

    assert (cut["total_pages"], cut["source_pages"]) == (25, 340)
    assert (older["total_pages"], older["source_pages"]) == (25, 25)


def test_podcast_detail_carries_the_audio_address(store):
    episode = _item(
        "6" * 64,
        series_id="gs-the-markets",
        firm="Goldman Sachs",
        title="The Markets",
        first_seen_at="2026-11-30T08:00:00+00:00",
        fmt="podcast",
        channel="podcast",
    )
    episode.update(media_url="https://cdn.example.com/ep-1.mp3", media_type="audio/mpeg")
    store["payload"]["documents"]["documents"] = [episode, *DOCUMENTS]

    detail = client.get(f"/institutions/docs/{episode['doc_id']}").json()
    listed = client.get("/institutions/docs").json()["items"][0]

    assert (detail["media_url"], detail["media_type"]) == (
        "https://cdn.example.com/ep-1.mp3",
        "audio/mpeg",
    )
    assert listed["doc_id"] == episode["doc_id"]
    assert listed["media_url"] == "https://cdn.example.com/ep-1.mp3"


def test_a_series_gone_from_the_library_can_still_be_unfollowed(alert_store):
    alert_store["saved"]["payload"] = {
        "schema_version": 1,
        "collection": False,
        "series": ["merrill-cio-weekly-letter"],
    }

    response = client.put(
        "/institutions/alerts/series/merrill-cio-weekly-letter", json={"enabled": False}
    )

    assert response.status_code == 200
    assert response.json()["series"] == []


EVIDENCE = [{"page": 3, "text": "We remain overweight U.S. equities over the next 12 months."}]
KOREA_LINE = "한국 수출 기업이 AI 투자의 수혜를 본다."


def _views_file(item, **overrides):
    result = {
        "schema_version": 1,
        "doc_id": item["doc_id"],
        "sha256": item["latest_sha"],
        "key": institutions_analyst.analysis_key(item),
        "prompt_version": institutions_extraction.PROMPT_VERSION,
        "scope": "excerpt",
        "source_chars": 90_000,
        "analyzed_chars": 48_000,
        "pages": [1, 12],
        "analyzed_at": "2026-12-01T09:05:00+00:00",
        "summary": [{"text": "미국 주식 비중 확대를 유지한다.", "evidence": EVIDENCE}],
        "views": [
            {
                "topic": "us_equities",
                "stance": "확대",
                "stance_index": 0,
                "horizon": "tactical",
                "speaker": "house",
                "reason": "이익 성장이 이어진다.",
                "evidence": EVIDENCE,
            },
            {
                "topic": "credit",
                "stance": "축소",
                "stance_index": 2,
                "horizon": "tactical",
                "speaker": "guest",
                "reason": "스프레드가 좁다.",
                "evidence": EVIDENCE,
            },
        ],
        "mentions": [{"topic": "ai_cycle", "evidence": EVIDENCE}],
        "forecasts": [
            {
                "variable": "sp500_level",
                "period": "2027",
                "basis": "year_end",
                "comparable": True,
                "value": 7400,
                "value_high": None,
                "unit": "index",
                "speaker": "house",
                "evidence": EVIDENCE,
            },
            {
                "variable": "us_10y",
                "period": "2027",
                "basis": "year_end",
                "comparable": True,
                "value": 4.5,
                "value_high": None,
                "unit": "pct",
                "speaker": "guest",
                "evidence": EVIDENCE,
            },
        ],
        "korea_mentions": [{"text": KOREA_LINE, "evidence": EVIDENCE}],
    }
    result.update(overrides)
    return result


@pytest.fixture
def views(store, monkeypatch):
    files: dict[str, dict] = {}
    monkeypatch.setattr(router_module.store, "load_views", lambda sha: files.get(sha))
    # Forecasts carry our own value beside them; these tests never read the lake.
    monkeypatch.setattr(institutions_actuals, "series", lambda variable: None)
    house = {**DOCUMENTS[0], "house_view": True, "parser_version": "pypdf-6.18.0+1"}
    store["payload"]["documents"]["documents"] = [house, *DOCUMENTS[1:]]
    return {"files": files, "doc": house, "store": store}


def test_analysis_is_served_with_stances_and_keeps_its_evidence(views):
    doc = views["doc"]
    views["files"][doc["latest_sha"]] = _views_file(doc)

    body = client.get(f"/institutions/docs/{doc['doc_id']}/analysis").json()

    assert (body["status"], body["verified"], body["scope"], body["pages"]) == (
        "ok",
        True,
        "excerpt",
        [1, 12],
    )
    # The screen shows no quoted sentences, but a client from before that change still reads
    # them: the server and the client deploy separately.
    assert body["summary"] == [{"text": "미국 주식 비중 확대를 유지한다.", "evidence": EVIDENCE}]
    (view,) = body["views"]
    assert view == {
        "topic": "us_equities",
        "topic_name": "미국 주식",
        "stances": ["확대", "중립", "축소"],
        "stance": "확대",
        "stance_index": 0,
        "horizon": "tactical",
        "speaker": "house",
        "kind": "house",
        "reason": "이익 성장이 이어진다.",
        "evidence": EVIDENCE,
    }
    assert body["mentions"] == [
        {"topic": "ai_cycle", "topic_name": "AI 투자 사이클", "evidence": EVIDENCE}
    ]
    (forecast,) = body["forecasts"]
    assert (forecast["variable_name"], forecast["comparable"], forecast["value"]) == (
        "S&P 500 지수",
        True,
        7400,
    )
    assert forecast["evidence"] == EVIDENCE
    assert body["korea_mentions"] == [{"text": KOREA_LINE, "evidence": EVIDENCE}]


def test_views_come_in_topic_order(views):
    doc = views["doc"]
    stored = _views_file(doc)
    house = stored["views"][0]
    stored["views"] = [
        {**house, "topic": "ai_cycle", "stance": "지속"},
        house,
        {**house, "topic": "fed_policy", "stance": "동결", "stance_index": 1},
    ]
    views["files"][doc["latest_sha"]] = stored

    body = client.get(f"/institutions/docs/{doc['doc_id']}/analysis").json()

    assert [v["topic"] for v in body["views"]] == ["us_equities", "fed_policy", "ai_cycle"]
    assert body["views"][1]["stances"] == ["인하 지속", "동결", "인상 쪽"]


def test_korea_mentions_of_v1_results_pass_through_without_a_korean_line(views):
    doc = views["doc"]
    views["files"][doc["latest_sha"]] = _views_file(doc, korea_mentions=[{"evidence": EVIDENCE}])

    body = client.get(f"/institutions/docs/{doc['doc_id']}/analysis").json()

    assert body["korea_mentions"] == [{"evidence": EVIDENCE}]  # the screen skips a line-less one


def test_views_of_a_series_that_is_not_a_house_view_are_individual(views):
    doc = {**views["doc"], "house_view": False}
    views["store"]["payload"]["documents"]["documents"][0] = doc
    views["files"][doc["latest_sha"]] = _views_file(doc)

    body = client.get(f"/institutions/docs/{doc['doc_id']}/analysis").json()

    assert [v["kind"] for v in body["views"]] == ["individual"]


def test_guest_views_are_not_served(views):
    doc = views["doc"]
    views["files"][doc["latest_sha"]] = _views_file(doc)

    body = client.get(f"/institutions/docs/{doc['doc_id']}/analysis").json()

    assert [v["speaker"] for v in body["views"]] == ["house"]


def test_each_forecast_says_where_our_data_stands(views, monkeypatch):
    doc = views["doc"]
    views["files"][doc["latest_sha"]] = _views_file(doc)
    index = pd.Series([7300.0, 7257.08], index=pd.to_datetime(["2026-12-04", "2026-12-08"]))
    monkeypatch.setattr(
        institutions_actuals,
        "series",
        lambda variable: index if variable == "sp500_level" else None,
    )
    monkeypatch.setattr(institutions_actuals, "kst_today", lambda: date(2026, 12, 8))

    body = client.get(f"/institutions/docs/{doc['doc_id']}/analysis").json()

    (forecast,) = body["forecasts"]
    assert forecast["check"] == {
        "state": "open",
        "position": "below",
        "distance": round((7400 / 7257.08 - 1) * 100, 4),
        "distance_unit": "pct",
        "period_end": "2027-12-31",
        "weekdays_left": 278,
        "actual": {"value": 7257.08, "date": "2026-12-08"},
    }
    assert forecast["evidence"] == EVIDENCE


def test_a_forecast_whose_source_fails_still_serves_the_analysis(views, monkeypatch):
    doc = views["doc"]
    views["files"][doc["latest_sha"]] = _views_file(doc)

    def unavailable(*args, **kwargs):
        raise OSError("mirror unavailable")

    # The real reader again, over a lake that does not answer.
    monkeypatch.setattr(institutions_actuals, "series", READ_SERIES)
    monkeypatch.setattr(institutions_actuals.qdata_api, "load_prices", unavailable)
    institutions_actuals._series_for_bucket.cache_clear()
    try:
        response = client.get(f"/institutions/docs/{doc['doc_id']}/analysis")
    finally:
        institutions_actuals._series_for_bucket.cache_clear()

    assert response.status_code == 200
    (forecast,) = response.json()["forecasts"]
    assert (forecast["check"]["state"], forecast["check"]["actual"]) == ("no_data", None)


def test_guest_forecasts_are_not_served(views):
    doc = views["doc"]
    views["files"][doc["latest_sha"]] = _views_file(doc)

    body = client.get(f"/institutions/docs/{doc['doc_id']}/analysis").json()

    assert [(f["variable"], f["speaker"]) for f in body["forecasts"]] == [("sp500_level", "house")]


def test_analysis_of_an_older_revision_is_not_shown(views):
    doc = views["doc"]
    views["files"][doc["latest_sha"]] = _views_file(doc, key="older-sha:pypdf-6.18.0+1:v0:r0")

    body = client.get(f"/institutions/docs/{doc['doc_id']}/analysis").json()

    assert body["status"] == "pending"
    assert body["summary"] == body["views"] == body["forecasts"] == []


def test_an_unaccepted_prompt_is_served_as_unverified(views, monkeypatch):
    doc = views["doc"]
    views["files"][doc["latest_sha"]] = _views_file(doc)
    monkeypatch.setattr(institutions_extraction, "ACCEPTED_PROMPT_VERSIONS", {})

    body = client.get(f"/institutions/docs/{doc['doc_id']}/analysis").json()

    assert body["status"] == "ok" and body["verified"] is False


def test_analysis_status_without_a_file(views):
    doc = views["doc"]
    waiting = {**doc, "analysis_status": "waiting_budget"}
    views["store"]["payload"]["documents"]["documents"][0] = waiting

    body = client.get(f"/institutions/docs/{doc['doc_id']}/analysis").json()
    views["store"]["payload"]["documents"]["documents"][0] = doc
    untouched = client.get(f"/institutions/docs/{doc['doc_id']}/analysis").json()

    assert body["status"] == "waiting_budget" and body["views"] == []
    assert untouched["status"] == "pending" and untouched["verified"] is False
    assert client.get(f"/institutions/docs/{LINK_ONLY}/analysis").status_code == 404


def test_a_document_that_may_no_longer_be_read_hides_its_analysis(views):
    doc = {**views["doc"], "ai_use": "metadata_only"}
    views["store"]["payload"]["documents"]["documents"][0] = doc
    views["files"][doc["latest_sha"]] = _views_file(doc)

    body = client.get(f"/institutions/docs/{doc['doc_id']}/analysis").json()

    assert body["status"] == "not_allowed" and body["views"] == [] and body["summary"] == []
