"""Institutions library API (ADR-0038): archived institutional research for the '자료' screen.

Reads the poller's projection; archive links are short-lived S3 URLs signed with this function's
role, so file bytes never pass through the API or the client proxy.
"""

import logging
import os
import re
import sqlite3
import unicodedata
from collections import Counter
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app.routers import institutions_briefing
from datastore import institutions as store
from datastore import notifications as notification_store
from module import action_push
from module import institutions_actuals as actuals
from module import institutions_alerts as alerts
from module import institutions_extraction as extraction
from module import institutions_search as search
from module.institutions_analyst import analysis_key
from module.institutions_views import TOPICS, VARIABLES

router = APIRouter(prefix="/institutions", tags=["Institutions"])
router.include_router(institutions_briefing.router)
logger = logging.getLogger(__name__)

DOC_ID = re.compile(r"^[0-9a-f]{64}$")
SHA256 = r"^[0-9a-f]{64}$"
ARCHIVE_SECONDS = 300
DEFAULT_BUCKET = "insight-invest-datalake"
EMPTY_SERIES = {
    "total": 0,
    "ok": 0,
    "overdue": 0,
    "stopped": 0,
    "failed": 0,
    "waiting": 0,
    "unreadable": 0,
}
ARCHIVE_NOTE = "이 주소는 지금 더 새 호를 보여 줍니다. 이 호는 수집본으로 보세요."
NO_ARCHIVE = "이 자료는 수집본을 열 수 없습니다."
ARCHIVE_MISSING = "수집본 파일을 찾지 못했습니다. 원문으로 보세요."
ARCHIVE_UNAVAILABLE = "수집본을 지금 열 수 없습니다. 잠시 뒤 다시 시도하세요."
CONTENT_TYPES = {
    "pdf": "application/pdf",
    "csv": "text/csv",
    "json": "application/json",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}
PUBLIC_FIELDS = (
    "doc_id",
    "series_id",
    "firm",
    "division",
    "series_title",
    "title",
    "title_source",
    "format",
    "is_data",
    "first_seen_at",
    "issue_date",
    "published_at",
    "url",
    "text_status",
    "text_error",
    "pages",
    "media_url",
    "media_type",
)


class InstitutionReadRequest(BaseModel):
    read: bool = True


class InstitutionSavedRequest(BaseModel):
    saved: bool = True


class InstitutionAlertRequest(BaseModel):
    enabled: bool


def _normalise(value: str) -> str:
    # Dots dropped on both sides: "JP Morgan" finds "J.P. Morgan", "US Bank" finds "U.S. Bank".
    folded = unicodedata.normalize("NFKC", " ".join(value.split())).casefold()
    return folded.replace(".", "")


def _token_matches(token: str, searchable: str) -> bool:
    if token in searchable:
        return True
    for alias, firm in search.FIRM_ALIASES.items():
        if alias in token:
            return _normalise(firm) in searchable
    return False


def _matches(item: dict, query: str) -> bool:
    searchable = _normalise(" ".join(str(item.get(f) or "") for f in search.TITLE_FIELDS))
    return all(_token_matches(token, searchable) for token in _normalise(query).split())


def _seen(item: dict) -> datetime:
    return datetime.fromisoformat(str(item["first_seen_at"]).replace("Z", "+00:00"))


def _public(item: dict, states: dict) -> dict:
    state = states.get(item["doc_id"], {})
    topics, korea = search.verified_tags(item)
    return {
        **{field: item.get(field) for field in PUBLIC_FIELDS},
        # Items projected before listing channels existed carry no flag.
        "backfill": bool(item.get("backfill")),
        "revision_count": len(item.get("revisions") or []),
        "read": bool(state.get("read")),
        "saved": bool(state.get("saved")),
        "topics": [{"id": topic, "name": search.TOPIC_NAMES[topic]} for topic in topics],
        "korea": korea,
    }


def _validate(doc_id: str) -> None:
    if not DOC_ID.fullmatch(doc_id):
        raise HTTPException(status_code=422, detail="invalid institutions document id")


def _documents() -> tuple[dict, list[dict]]:
    payload = store.load_documents()
    return payload, payload["documents"]


def _find(doc_id: str) -> tuple[dict, list[dict]]:
    _validate(doc_id)
    _, documents = _documents()
    for item in documents:
        if item["doc_id"] == doc_id:
            return item, documents
    raise HTTPException(status_code=404, detail="자료를 찾지 못했습니다.")


def _revision(item: dict, sha: str | None) -> dict:
    target = sha or item["latest_sha"]
    for revision in item.get("revisions") or []:
        if revision["sha256"] == target:
            return revision
    raise HTTPException(status_code=404, detail="이 판을 찾지 못했습니다.")


def _require_full(item: dict) -> None:
    if item.get("display") != "full":
        raise HTTPException(status_code=404, detail=NO_ARCHIVE)


def _s3():
    import boto3
    from botocore.config import Config

    return boto3.client(
        "s3",
        region_name=os.environ.get("AWS_REGION", "ap-northeast-2"),
        config=Config(signature_version="s3v4"),
    )


@router.get("/status")
def get_status() -> dict:
    payload, documents = _documents()
    status = store.load_status() or {}
    return {
        "state": "ready" if payload.get("generated_at") else "awaiting",
        "generated_at": payload.get("generated_at"),
        "last_collected_at": status.get("last_collected_at"),
        "checked_at": status.get("checked_at"),
        "series": status.get("series") or dict(EMPTY_SERIES),
        "stopped": status.get("stopped") or [],
        "documents": len(documents),
    }


@router.get("/docs")
def list_docs(
    firm: str | None = None,
    series: str | None = None,
    format: Literal["documents", "data", "all"] = "documents",
    state: Literal["all", "unread", "saved"] = "all",
    q: Annotated[str | None, Query(max_length=200)] = None,
    topic: str | None = None,
    korea: bool | None = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> dict:
    if topic is not None and topic not in search.TOPIC_NAMES:
        raise HTTPException(status_code=422, detail="등록된 주제를 선택하세요.")
    payload, documents = _documents()
    states = store.doc_states()
    if format != "all":
        documents = [d for d in documents if bool(d.get("is_data")) == (format == "data")]
    facets_source = documents
    if firm:
        documents = [d for d in documents if d.get("firm") == firm]
    if series:
        documents = [d for d in documents if d.get("series_id") == series]
    if state == "unread":
        documents = [d for d in documents if not states.get(d["doc_id"], {}).get("read")]
    elif state == "saved":
        documents = [d for d in documents if states.get(d["doc_id"], {}).get("saved")]
    topic_counts = Counter(tag for item in documents for tag in search.verified_tags(item)[0])
    if topic is not None or korea is not None:
        selected = []
        for item in documents:
            topics, mentions_korea = search.verified_tags(item)
            if (topic is None or topic in topics) and (korea is None or mentions_korea is korea):
                selected.append(item)
        documents = selected

    body_search_ready = None
    if q and q.strip():
        hits = {}
        body_search_ready = False
        try:
            path = store.load_search_index(*search.INDEX_PARTS)
            if path is not None:
                hits = search.lookup(path, q)
                body_search_ready = True
        except (BotoCoreError, ClientError, OSError, sqlite3.Error) as exc:
            logger.warning("institutions search index unavailable: %s", type(exc).__name__)
        documents = [
            d for d in documents if _matches(d, q) or search.current_hit(d, hits.get(d["doc_id"]))
        ]

    firms: dict[str, int] = {}
    series_counts: dict[str, dict] = {}
    for item in facets_source:
        firms[item["firm"]] = firms.get(item["firm"], 0) + 1
        entry = series_counts.setdefault(
            item["series_id"],
            {
                "series_id": item["series_id"],
                "title": item["series_title"],
                "firm": item["firm"],
                "count": 0,
            },
        )
        entry["count"] += 1
    return {
        "state": "ready" if payload.get("generated_at") else "awaiting",
        "total": len(documents),
        "body_search_ready": body_search_ready,
        "offset": offset,
        "limit": limit,
        "items": [_public(d, states) for d in documents[offset : offset + limit]],
        "facets": {
            "firms": [
                {"firm": name, "count": count}
                for name, count in sorted(firms.items(), key=lambda kv: (-kv[1], kv[0]))
            ],
            "series": sorted(series_counts.values(), key=lambda s: (s["firm"], s["title"])),
            "topics": [
                {"id": topic_id, "name": name, "count": topic_counts[topic_id]}
                for topic_id, name in search.TOPIC_NAMES.items()
            ],
        },
    }


@router.get("/docs/{doc_id}")
def get_doc(doc_id: str) -> dict:
    item, documents = _find(doc_id)
    states = store.doc_states()
    same_series = [d for d in documents if d["series_id"] == item["series_id"]]
    newer_exists = any(_seen(d) > _seen(item) for d in same_series)
    archive_first = (
        item.get("channel") == "fixed_snapshot" and newer_exists and item.get("display") == "full"
    )
    previous = [_public(d, states) for d in same_series if _seen(d) < _seen(item)][:10]
    return {
        **_public(item, states),
        "channel": item.get("channel"),
        "display": item.get("display"),
        "revisions": [
            {"sha256": r["sha256"], "seen_at": r["seen_at"], "bytes": r.get("bytes")}
            for r in item.get("revisions") or []
        ],
        "open_default": "archive" if archive_first else "original",
        "original_note": ARCHIVE_NOTE if archive_first else "",
        "previous": previous,
    }


@router.get("/docs/{doc_id}/archive")
def get_archive_link(doc_id: str, sha: Annotated[str | None, Query(pattern=SHA256)] = None) -> dict:
    item, _ = _find(doc_id)
    _require_full(item)
    revision = _revision(item, sha)
    extension = revision["raw_key"].rsplit(".", 1)[-1]
    day = item.get("issue_date") or str(item["first_seen_at"])[:10]
    filename = f"{item['series_id']}-{day}.{extension}"
    content_type = CONTENT_TYPES.get(extension, "application/octet-stream")
    client = _s3()
    bucket = os.environ.get("INSTITUTIONS_BUCKET", DEFAULT_BUCKET)
    # A signed link to a missing object opens an S3 error page; check before signing.
    try:
        client.head_object(Bucket=bucket, Key=revision["raw_key"])
    except ClientError as exc:
        code = str(exc.response.get("Error", {}).get("Code", ""))
        status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
        if code in {"404", "NoSuchKey", "NotFound"} or status == 404:
            raise HTTPException(status_code=404, detail=ARCHIVE_MISSING) from exc
        raise HTTPException(status_code=503, detail=ARCHIVE_UNAVAILABLE) from exc
    url = client.generate_presigned_url(
        "get_object",
        Params={
            "Bucket": bucket,
            "Key": revision["raw_key"],
            "ResponseContentDisposition": f'inline; filename="{filename}"',
            "ResponseContentType": content_type,
        },
        ExpiresIn=ARCHIVE_SECONDS,
    )
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=ARCHIVE_SECONDS)
    return {
        "url": url,
        "expires_at": expires_at.isoformat(timespec="seconds"),
        "filename": filename,
        "content_type": content_type,
    }


@router.get("/docs/{doc_id}/text")
def get_text(
    doc_id: str,
    sha: Annotated[str | None, Query(pattern=SHA256)] = None,
    start: Annotated[int, Query(ge=1)] = 1,
    count: Annotated[int, Query(ge=1, le=20)] = 10,
) -> dict:
    item, _ = _find(doc_id)
    _require_full(item)
    revision = _revision(item, sha)
    text = store.load_text(revision["sha256"])
    if text is None and item.get("text_status") == "failed":
        # The poller could not read the original; it retries, but "pending" would promise too much.
        return {
            "status": "failed",
            "error": item.get("text_error", ""),
            "parser_version": None,
            "total_pages": 0,
            "source_pages": 0,
            "start": start,
            "pages": [],
        }
    if text is None:
        return {
            "status": "pending",
            "error": "",
            "parser_version": None,
            "total_pages": 0,
            "source_pages": 0,
            "start": start,
            "pages": [],
        }
    if text.get("status") != "ok":
        return {
            "status": text.get("status"),
            "error": text.get("error", ""),
            "parser_version": text.get("parser_version"),
            "total_pages": 0,
            "source_pages": text.get("source_pages") or 0,
            "start": start,
            "pages": [],
        }
    pages = text.get("pages") or []
    chunk = pages[start - 1 : start - 1 + count]
    return {
        "status": "ok",
        "error": "",
        "parser_version": text.get("parser_version"),
        "total_pages": len(pages),
        # The original's own page count (a PDF cut at the page cap); text from before 1-C has none.
        "source_pages": text.get("source_pages") or len(pages),
        "start": start,
        "pages": [{"n": start + i, "text": page} for i, page in enumerate(chunk)],
    }


@router.put("/docs/{doc_id}/read")
def update_read(doc_id: str, body: InstitutionReadRequest) -> dict:
    _find(doc_id)
    return {"doc_id": doc_id, **store.set_read(doc_id, read=body.read)}


@router.put("/docs/{doc_id}/saved")
def update_saved(doc_id: str, body: InstitutionSavedRequest) -> dict:
    _find(doc_id)
    return {"doc_id": doc_id, **store.set_saved(doc_id, saved=body.saved)}


def _push_ready() -> bool:
    if not action_push.config()["enabled"]:
        return False
    return len(notification_store.list_subscriptions(active_only=True)) > 0


def _alerts_body(settings: alerts.AlertSettings) -> dict:
    return {
        "collection": settings.collection,
        "series": sorted(settings.series),
        "topics": sorted(settings.topics),
        "outlooks": settings.outlooks,
        "push_ready": _push_ready(),
    }


def _save_alerts(settings: alerts.AlertSettings) -> dict:
    store.save_alert_settings(alerts.settings_payload(settings, datetime.now(timezone.utc)))
    return _alerts_body(settings)


@router.get("/alerts")
def get_alerts() -> dict:
    return _alerts_body(alerts.parse_settings(store.load_alert_settings()))


@router.put("/alerts/collection")
def update_collection_alerts(body: InstitutionAlertRequest) -> dict:
    current = alerts.parse_settings(store.load_alert_settings())
    return _save_alerts(replace(current, collection=body.enabled))


@router.put("/alerts/series/{series_id}")
def update_series_alerts(series_id: str, body: InstitutionAlertRequest) -> dict:
    if not alerts.SERIES_ID.fullmatch(series_id):
        raise HTTPException(status_code=422, detail="invalid institutions series id")
    _, documents = _documents()
    # Only following needs a series in the library; one that left it can still be unfollowed.
    if body.enabled and not any(item.get("series_id") == series_id for item in documents):
        raise HTTPException(status_code=404, detail="이 시리즈를 찾지 못했습니다.")
    current = alerts.parse_settings(store.load_alert_settings())
    series = current.series | {series_id} if body.enabled else current.series - {series_id}
    return _save_alerts(replace(current, series=series))


@router.put("/alerts/topics/{topic_id}")
def update_topic_alerts(topic_id: str, body: InstitutionAlertRequest) -> dict:
    """Stance changes of one topic (§7.7). Every setting update keeps the others."""
    if not alerts.TOPIC_ID.fullmatch(topic_id):
        raise HTTPException(status_code=422, detail="invalid institutions topic id")
    # Only following needs a topic of the current list; one that left it can still be unfollowed.
    if body.enabled and topic_id not in _TOPIC_NAMES:
        raise HTTPException(status_code=404, detail="이 주제를 찾지 못했습니다.")
    current = alerts.parse_settings(store.load_alert_settings())
    topics = current.topics | {topic_id} if body.enabled else current.topics - {topic_id}
    return _save_alerts(replace(current, topics=topics))


@router.put("/alerts/outlooks")
def update_outlook_alerts(body: InstitutionAlertRequest) -> dict:
    """New annual outlooks of house-view series (§7.7)."""
    current = alerts.parse_settings(store.load_alert_settings())
    return _save_alerts(replace(current, outlooks=body.enabled))


_TOPIC_NAMES = {t.id: t.name_ko for t in TOPICS}
_TOPIC_STANCES = {t.id: list(t.stances) for t in TOPICS}
_TOPIC_ORDER = {t.id: n for n, t in enumerate(TOPICS)}
_VARIABLE_NAMES = {v.id: v.name_ko for v in VARIABLES}
_NO_ANALYSIS = {
    "verified": False,
    "prompt_version": None,
    "scope": None,
    "source_chars": 0,
    "analyzed_chars": 0,
    "pages": [],
    "analyzed_at": None,
    "summary": [],
    "views": [],
    "mentions": [],
    "forecasts": [],
    "korea_mentions": [],
}


@router.get("/docs/{doc_id}/analysis")
def get_analysis(doc_id: str, sha: Annotated[str | None, Query(pattern=SHA256)] = None) -> dict:
    """Key points, views and forecasts extracted from this revision, '검증 중' until the prompt
    version passes the quality acceptance (ADR-0040). The reading aid shows no quoted evidence,
    but the response keeps it: a client from before that change still reads it, and the server
    and the client deploy separately."""
    item, _ = _find(doc_id)
    _require_full(item)
    # A stored analysis is not shown once its document may no longer be read by a model (§7.3).
    if item.get("ai_use") != "allowed":
        return {"status": "not_allowed", **_NO_ANALYSIS}
    if item.get("is_data"):
        return {"status": "not_applicable", **_NO_ANALYSIS}
    revision = _revision(item, sha)
    expected = analysis_key({**item, "latest_sha": revision["sha256"]})
    result = store.load_views(revision["sha256"])
    if not isinstance(result, dict) or result.get("key") != expected:
        # Another revision's or another prompt's analysis is never shown for this one.
        status = item.get("analysis_status")
        return {"status": status if status and status != "ok" else "pending", **_NO_ANALYSIS}
    kind = "house" if item.get("house_view") else "individual"
    return {
        "status": "ok",
        "verified": result.get("prompt_version") in extraction.ACCEPTED_PROMPT_VERSIONS,
        "prompt_version": result.get("prompt_version"),
        "scope": result.get("scope"),
        "source_chars": result.get("source_chars", 0),
        "analyzed_chars": result.get("analyzed_chars", 0),
        "pages": result.get("pages") or [],
        "analyzed_at": result.get("analyzed_at"),
        "summary": result.get("summary") or [],
        "views": [
            {
                "topic": view["topic"],
                "topic_name": _TOPIC_NAMES.get(view["topic"], view["topic"]),
                "stances": _TOPIC_STANCES.get(view["topic"], []),
                "stance": view["stance"],
                "stance_index": view["stance_index"],
                "horizon": view["horizon"],
                "speaker": view["speaker"],
                "kind": kind,
                "reason": view["reason"],
                "evidence": view["evidence"],
            }
            for view in sorted(
                result.get("views") or [],
                key=lambda view: _TOPIC_ORDER.get(view["topic"], len(_TOPIC_ORDER)),
            )
            if view.get("speaker") != "guest"  # stored, never shown as a view (§8.8)
        ],
        "mentions": [
            {
                "topic": mention["topic"],
                "topic_name": _TOPIC_NAMES.get(mention["topic"], mention["topic"]),
                "evidence": mention["evidence"],
            }
            for mention in result.get("mentions") or []
        ],
        # Each with where our own data stands against it now (spec 2026-12-10 §2.3).
        "forecasts": actuals.attach(
            [
                {**forecast, "variable_name": _VARIABLE_NAMES.get(forecast["variable"], "")}
                for forecast in result.get("forecasts") or []
                # not the institution's number, like guest views
                if forecast.get("speaker") != "guest"
            ]
        ),
        # v2 adds a Korean line; v1 results carry only the sentences, which the screen skips.
        "korea_mentions": result.get("korea_mentions") or [],
    }
