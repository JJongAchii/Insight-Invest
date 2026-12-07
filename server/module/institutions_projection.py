"""Project the institutions collector's documents for the library screen (ADR-0038).

Reads quant-data's `institutions/docs/*.json` (refetching only keys whose ETag changed) and
`institutions/health/*.json`, extracts text for new revisions (and again when a format's parser
version changes) into `app/institutions/text/{sha256}.json`, and writes
`app/institutions/documents.json` only when its content changes and `app/institutions/status.json`
every run. A record S3 fails to hand over keeps its last projection; only malformed records are
invalid.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from module.institutions_text import Extracted, display_title, extract, parser_version
from module.institutions_views import ANALYSIS_FIELDS, PRIORITIES

DOCS_PREFIX = "institutions/docs/"
HEALTH_PREFIX = "institutions/health/"
DOCUMENTS_KEY = "app/institutions/documents.json"
STATUS_KEY = "app/institutions/status.json"
TEXT_PREFIX = "app/institutions/text/"
SCHEMA_VERSION = 1
DATA_FORMATS = frozenset({"csv", "json", "xlsx"})
MAX_FETCH_WORKERS = 8

_DOC_ID = re.compile(r"^[0-9a-f]{64}$")
RAW_PREFIX = "institutions/raw/"
# Written before an extraction starts; if the run is killed mid-extraction (timeout, memory), the
# document stays failed instead of crashing every later run.
UNFINISHED = "추출이 끝나지 않았습니다(시간 초과나 메모리 부족으로 보입니다)"
_STOPPED = {"blocked", "review_required", "robots_disallowed"}
_REQUIRED = ("doc_id", "series_id", "firm", "title", "format", "channel", "first_seen_at")
_CARRIED = (
    "title",
    "title_source",
    "pages",
    "text_status",
    "text_error",
    "text_file",
    "parser_version",
    "source_pages",
    "media_url",
    "media_type",
    *ANALYSIS_FIELDS,  # the analysis of this revision (ADR-0040)
)


def _missing(exc: Exception) -> bool:
    response = getattr(exc, "response", None) or {}
    code = str(response.get("Error", {}).get("Code", ""))
    status = response.get("ResponseMetadata", {}).get("HTTPStatusCode")
    return code in {"404", "NoSuchKey", "NotFound"} or status == 404


def _get(s3: Any, bucket: str, key: str) -> bytes:
    return s3.get_object(Bucket=bucket, Key=key)["Body"].read()


def get_json(s3: Any, bucket: str, key: str) -> dict | None:
    try:
        return json.loads(_get(s3, bucket, key))
    except Exception as exc:
        if _missing(exc):
            return None
        raise


def json_body(payload: dict) -> bytes:
    """The bytes put_json writes."""
    # pypdf can return lone surrogates; they must not make a text file unwritable.
    return json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8", "replace")


def put_json(s3: Any, bucket: str, key: str, payload: dict) -> None:
    s3.put_object(
        Bucket=bucket,
        Key=key,
        Body=json_body(payload),
        ContentType="application/json",
    )


def _list_json(s3: Any, bucket: str, prefix: str) -> list[dict]:
    objects: list[dict] = []
    token = ""
    while True:
        kwargs: dict[str, Any] = {"Bucket": bucket, "Prefix": prefix}
        if token:
            kwargs["ContinuationToken"] = token
        response = s3.list_objects_v2(**kwargs)
        objects.extend(o for o in response.get("Contents", []) if o["Key"].endswith(".json"))
        if not response.get("IsTruncated"):
            return sorted(objects, key=lambda o: o["Key"])
        token = response["NextContinuationToken"]


@dataclass(frozen=True)
class _Unread:
    """An object S3 did not hand over (a transient error): not a statement about its content."""

    error: str


def _read_many(s3: Any, bucket: str, keys: list[str]) -> list[Any]:
    """Parsed JSON per key; `_Unread` when the object could not be read, or the ValueError that
    parsing it raised."""

    def read(key: str) -> Any:
        try:
            body = _get(s3, bucket, key)
        except Exception as exc:  # reported per key by the caller
            return _Unread(f"{type(exc).__name__}: {exc}"[:300])
        try:
            return json.loads(body)
        except ValueError as exc:  # not JSON (or not UTF-8): a format error
            return exc

    if not keys:
        return []
    with ThreadPoolExecutor(max_workers=min(MAX_FETCH_WORKERS, len(keys))) as pool:
        return list(pool.map(read, keys))


def _invalid(record: Any) -> str:
    if not isinstance(record, dict):
        return f"not a JSON object: {type(record).__name__}"
    if record.get("schema_version") != 1:
        return f"schema_version {record.get('schema_version')!r} is not 1"
    missing = [field for field in _REQUIRED if not record.get(field)]
    if missing:
        return f"missing {', '.join(missing)}"
    if not _DOC_ID.match(str(record["doc_id"])):
        return "doc_id is not a sha256 hex digest"
    if _timestamp(record["first_seen_at"]) is None:
        return "first_seen_at is not an ISO timestamp with a timezone"
    for field in ("url", "final_url"):
        value = record.get(field) or ""
        if value and not value.startswith(("https://", "http://")):
            return f"{field} is not an http(s) address"
    rights = record.get("rights")
    if not isinstance(rights, dict) or not rights.get("display"):
        return "rights are missing"
    revisions = record.get("revisions")
    if not isinstance(revisions, list) or not revisions:
        return "no revisions"
    for revision in revisions:
        if not all(revision.get(field) for field in ("sha256", "raw_key", "seen_at")):
            return "a revision lacks sha256, raw_key or seen_at"
        if not str(revision["raw_key"]).startswith(RAW_PREFIX):
            return f"a revision's raw_key is outside {RAW_PREFIX}"
    return ""


def _timestamp(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def _item(record: dict, *, etag: str, prior: dict | None) -> dict:
    revisions = [
        {
            "sha256": r["sha256"],
            "seen_at": r["seen_at"],
            "bytes": r.get("bytes"),
            "final_url": r.get("final_url", ""),
            "raw_key": r["raw_key"],
        }
        for r in record["revisions"]
    ]
    rights = record.get("rights") or {}
    issue_key = str(record.get("issue_key") or "")
    item = {
        "doc_id": record["doc_id"],
        "series_id": record["series_id"],
        "firm": record["firm"],
        "division": record.get("division") or "",
        # Listing documents (feeds, sitemaps, listing pages) carry their own title and name their
        # series; older records only have the series title.
        "series_title": record.get("series_title") or record["title"],
        "title": record["title"],
        "title_source": "listing" if record.get("title_source") == "listing" else "series",
        "format": record["format"],
        "is_data": record["format"] in DATA_FORMATS,
        "channel": record["channel"],
        "first_seen_at": record["first_seen_at"],
        "issue_date": issue_key[5:] if issue_key.startswith("date:") else None,
        "published_at": record["published_at"] if _timestamp(record.get("published_at")) else None,
        "backfill": bool(record.get("backfill")),
        "url": record.get("url") or "",
        "final_url": record.get("final_url") or "",
        "house_view": bool(record.get("house_view")),
        # The collector's analysis priority when its record carries one (ADR-0040).
        "priority": record.get("priority") if record.get("priority") in PRIORITIES else None,
        "display": rights.get("display", "full"),
        "ai_use": rights.get("ai_use", "metadata_only"),
        "revisions": revisions,
        "latest_sha": revisions[-1]["sha256"],
        "pages": None,
        "text_status": "pending",
        "text_error": "",
        "text_file": False,
        "parser_version": "",
        "source_pages": None,
        "media_url": "",
        "media_type": "",
        "source_etag": etag,
    }
    if (
        prior
        and prior.get("latest_sha") == item["latest_sha"]
        and prior.get("text_status") != "pending"
    ):
        item.update({field: prior.get(field) for field in _CARRIED})
    return item


def _apply_text(item: dict, text: dict) -> None:
    item["text_status"] = text["status"]
    item["text_error"] = text.get("error", "")
    item["pages"] = len(text.get("pages") or []) or None
    item["text_file"] = True
    item["parser_version"] = text.get("parser_version") or ""
    item["source_pages"] = text.get("source_pages") or None
    item["media_url"] = text.get("media_url") or ""
    item["media_type"] = text.get("media_type") or ""
    if item["title_source"] == "listing":
        return  # the listing named the document; PDF metadata is a worse guess
    item["title"], item["title_source"] = display_title(
        text.get("title_meta", ""),
        series_title=item["series_title"],
        firm=item["firm"],
        division=item["division"],
    )


def _text_payload(item: dict, now: datetime, result: Extracted) -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "sha256": item["latest_sha"],
        "parser_version": parser_version(item["format"]),
        "status": result.status,
        "error": result.error,
        "pages": list(result.pages),
        "title_meta": result.title_meta,
        "source_pages": result.source_pages,
        "media_url": result.media_url,
        "media_type": result.media_type,
        "extracted_at": now.isoformat(timespec="seconds"),
    }


def _needs_text(item: dict) -> bool:
    return (
        item["text_status"] == "pending"
        or (item["text_status"] == "failed" and not item["text_file"])
        or item.get("parser_version") != parser_version(item["format"])
    )


def _ensure_text(
    s3: Any,
    bucket: str,
    item: dict,
    now: datetime,
    seconds_left: Callable[[], float] | None = None,
) -> bool:
    """Fill the item's text fields; True when this call extracted the text. A text file written
    by another parser version is extracted again and overwritten."""
    key = f"{TEXT_PREFIX}{item['latest_sha']}.json"
    existing = get_json(s3, bucket, key)
    if existing is not None and existing.get("parser_version") == parser_version(item["format"]):
        _apply_text(item, existing)
        return False
    raw = _get(s3, bucket, item["revisions"][-1]["raw_key"])
    put_json(s3, bucket, key, _text_payload(item, now, Extracted("failed", (), "", UNFINISHED)))
    result = extract(raw, fmt=item["format"], seconds_left=seconds_left)
    text = _text_payload(item, now, result)
    put_json(s3, bucket, key, text)
    _apply_text(item, text)
    return True


def _seen(item: dict) -> datetime:
    return datetime.fromisoformat(str(item["first_seen_at"]).replace("Z", "+00:00")).astimezone(UTC)


def _status(s3: Any, bucket: str, now: datetime) -> dict:
    keys = [o["Key"] for o in _list_json(s3, bucket, HEALTH_PREFIX)]
    results = _read_many(s3, bucket, keys)
    # Series switched off in the registry are marked retired by the collector: not counted.
    records = [r for r in results if isinstance(r, dict) and r.get("status") != "retired"]
    unreadable = sorted(
        key.rsplit("/", 1)[-1].removesuffix(".json")
        for key, r in zip(keys, results, strict=True)
        if not isinstance(r, dict)
    )
    counts = {
        "total": len(records) + len(unreadable),
        "ok": 0,
        "overdue": 0,
        "stopped": 0,
        "failed": 0,
        "waiting": 0,
        "unreadable": len(unreadable),
    }
    stopped, overdue, failed = [], [], []
    for record in sorted(records, key=lambda r: str(r.get("series_id"))):
        status = record.get("status")
        if status in _STOPPED:
            counts["stopped"] += 1
            stopped.append(
                {
                    "series_id": record.get("series_id"),
                    "firm": record.get("firm", ""),
                    "title": record.get("title", ""),
                    "status": status,
                    "reason": record.get("reason", ""),
                }
            )
        elif status == "failed":
            counts["failed"] += 1
            failed.append(record.get("series_id"))
        elif status == "never_run":  # reset, or switched on and waiting for its first visit
            counts["waiting"] += 1
        elif record.get("overdue"):
            counts["overdue"] += 1
            overdue.append(record.get("series_id"))
        else:
            counts["ok"] += 1
    attempts = [
        (stamp, str(r["last_attempt_at"]))
        for r in records
        if (stamp := _timestamp(r.get("last_attempt_at"))) is not None
    ]
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": now.isoformat(timespec="seconds"),
        # The poller's heartbeat: written every run so the screen can tell a stalled poller.
        "checked_at": now.isoformat(timespec="seconds"),
        "last_collected_at": max(attempts)[1] if attempts else None,
        "series": counts,
        "stopped": stopped,
        "overdue": overdue,
        # Named so the alert step can tell a failed attempt or an unreadable file from a recovery.
        "failed": failed,
        "unreadable": unreadable,
    }


def _write_if_changed(s3: Any, bucket: str, key: str, payload: dict) -> bool:
    """Write unless everything but `generated_at` is already the same."""

    def body(value: dict) -> dict:
        return {k: v for k, v in value.items() if k != "generated_at"}

    current = get_json(s3, bucket, key)
    if current is not None and body(current) == body(payload):
        return False
    put_json(s3, bucket, key, payload)
    return True


def reconcile(
    *,
    s3: Any,
    bucket: str,
    now: datetime,
    clock: Callable[[], float] = time.monotonic,
    extract_budget_seconds: float = 200.0,
    text_seconds_left: Callable[[], float] | None = None,
) -> dict:
    started = clock()
    now = now.astimezone(UTC)
    objects = _list_json(s3, bucket, DOCS_PREFIX)
    etags = {o["Key"]: o.get("ETag") or "" for o in objects}
    current = get_json(s3, bucket, DOCUMENTS_KEY) or {}
    prior_items = (
        current.get("documents", []) if current.get("schema_version") == SCHEMA_VERSION else []
    )
    prior = {item["doc_id"]: item for item in prior_items}

    def doc_id(key: str) -> str:
        return key.rsplit("/", 1)[-1].removesuffix(".json")

    items = {doc_id(k): prior[doc_id(k)] for k in etags if doc_id(k) in prior}
    refresh = [
        k for k in etags if not etags[k] or prior.get(doc_id(k), {}).get("source_etag") != etags[k]
    ]
    invalid: list[dict] = []
    unreadable: list[dict] = []
    for key, record in zip(refresh, _read_many(s3, bucket, refresh), strict=True):
        if isinstance(record, _Unread):
            # A read error says nothing about the record: its last projection stays, and the
            # changed ETag makes the next run read it again.
            unreadable.append({"key": key, "error": record.error})
            continue
        error = (
            f"{type(record).__name__}: {record}"[:300]
            if isinstance(record, Exception)
            else _invalid(record)
        )
        if error:
            invalid.append({"key": key, "error": error})
            items.pop(doc_id(key), None)
            continue
        items[record["doc_id"]] = _item(record, etag=etags[key], prior=prior.get(record["doc_id"]))

    ordered = sorted(items.values(), key=lambda i: i["doc_id"])
    ordered.sort(key=_seen, reverse=True)
    extracted, backlog, text_failed = 0, 0, []
    for item in ordered:
        if not _needs_text(item):
            continue
        out_of_time = text_seconds_left is not None and text_seconds_left() <= 0
        if clock() - started > extract_budget_seconds or out_of_time:
            if not item["text_file"]:
                item["text_status"] = "pending"
            # else: an older parser's text stays on screen until the next run replaces it
            backlog += 1
            continue
        try:
            extracted += int(_ensure_text(s3, bucket, item, now, text_seconds_left))
        except Exception as exc:  # unreadable raw: retried on the next run
            item.update(
                text_status="failed",
                text_error=f"{type(exc).__name__}: {exc}"[:300],
                text_file=False,
            )
        if item["text_status"] == "failed" and not item["text_file"]:
            text_failed.append(item["doc_id"])

    documents = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": now.isoformat(timespec="seconds"),
        "documents": ordered,
    }
    wrote_documents = _write_if_changed(s3, bucket, DOCUMENTS_KEY, documents)
    put_json(s3, bucket, STATUS_KEY, _status(s3, bucket, now))  # heartbeat: every run
    wrote_status = True
    return {
        "documents": len(ordered),
        "refetched": len(refresh),
        "extracted": extracted,
        "text_failed": text_failed,
        "backlog": backlog,
        "invalid": invalid,
        "unreadable": unreadable,
        "wrote_documents": wrote_documents,
        "wrote_status": wrote_status,
    }
