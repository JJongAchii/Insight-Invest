"""Project the institutions collector's documents for the library screen (ADR-0038).

Reads quant-data's `institutions/docs/*.json` (refetching only keys whose ETag changed) and
`institutions/health/*.json`, extracts text for new revisions into
`app/institutions/text/{sha256}.json`, and writes `app/institutions/documents.json` and
`app/institutions/status.json` only when their content changes.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any

from module.institutions_text import PARSER_VERSION, display_title, extract

DOCS_PREFIX = "institutions/docs/"
HEALTH_PREFIX = "institutions/health/"
DOCUMENTS_KEY = "app/institutions/documents.json"
STATUS_KEY = "app/institutions/status.json"
TEXT_PREFIX = "app/institutions/text/"
SCHEMA_VERSION = 1
DATA_FORMATS = frozenset({"csv", "json", "xlsx"})
MAX_FETCH_WORKERS = 8

_DOC_ID = re.compile(r"^[0-9a-f]{64}$")
_STOPPED = {"blocked", "review_required", "robots_disallowed"}
_REQUIRED = ("doc_id", "series_id", "firm", "title", "format", "channel", "first_seen_at")
_CARRIED = ("title", "title_source", "pages", "text_status", "text_error", "text_file")


def _missing(exc: Exception) -> bool:
    response = getattr(exc, "response", None) or {}
    code = str(response.get("Error", {}).get("Code", ""))
    status = response.get("ResponseMetadata", {}).get("HTTPStatusCode")
    return code in {"404", "NoSuchKey", "NotFound"} or status == 404


def _get(s3: Any, bucket: str, key: str) -> bytes:
    return s3.get_object(Bucket=bucket, Key=key)["Body"].read()


def _get_json(s3: Any, bucket: str, key: str) -> dict | None:
    try:
        return json.loads(_get(s3, bucket, key))
    except Exception as exc:
        if _missing(exc):
            return None
        raise


def _put_json(s3: Any, bucket: str, key: str, payload: dict) -> None:
    s3.put_object(
        Bucket=bucket,
        Key=key,
        Body=json.dumps(payload, ensure_ascii=False, sort_keys=True).encode(),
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


def _read_many(s3: Any, bucket: str, keys: list[str]) -> list[Any]:
    """Parsed JSON per key, or the exception that reading it raised."""

    def read(key: str) -> Any:
        try:
            return json.loads(_get(s3, bucket, key))
        except Exception as exc:  # reported per key by the caller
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
    revisions = record.get("revisions")
    if not isinstance(revisions, list) or not revisions:
        return "no revisions"
    for revision in revisions:
        if not all(revision.get(field) for field in ("sha256", "raw_key", "seen_at")):
            return "a revision lacks sha256, raw_key or seen_at"
    return ""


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
        "series_title": record["title"],
        "title": record["title"],
        "title_source": "series",
        "format": record["format"],
        "is_data": record["format"] in DATA_FORMATS,
        "channel": record["channel"],
        "first_seen_at": record["first_seen_at"],
        "issue_date": issue_key[5:] if issue_key.startswith("date:") else None,
        "url": record.get("url") or "",
        "final_url": record.get("final_url") or "",
        "house_view": bool(record.get("house_view")),
        "display": rights.get("display", "full"),
        "ai_use": rights.get("ai_use", "metadata_only"),
        "revisions": revisions,
        "latest_sha": revisions[-1]["sha256"],
        "pages": None,
        "text_status": "pending",
        "text_error": "",
        "text_file": False,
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
    item["title"], item["title_source"] = display_title(
        text.get("title_meta", ""),
        series_title=item["series_title"],
        firm=item["firm"],
        division=item["division"],
    )


def _ensure_text(s3: Any, bucket: str, item: dict, now: datetime) -> bool:
    """Fill the item's text fields; True when this call extracted the text."""
    key = f"{TEXT_PREFIX}{item['latest_sha']}.json"
    existing = _get_json(s3, bucket, key)
    if existing is not None:
        _apply_text(item, existing)
        return False
    raw = _get(s3, bucket, item["revisions"][-1]["raw_key"])
    result = extract(raw, fmt=item["format"])
    text = {
        "schema_version": SCHEMA_VERSION,
        "sha256": item["latest_sha"],
        "parser_version": PARSER_VERSION,
        "status": result.status,
        "error": result.error,
        "pages": list(result.pages),
        "title_meta": result.title_meta,
        "extracted_at": now.isoformat(timespec="seconds"),
    }
    _put_json(s3, bucket, key, text)
    _apply_text(item, text)
    return True


def _seen(item: dict) -> datetime:
    return datetime.fromisoformat(str(item["first_seen_at"]).replace("Z", "+00:00")).astimezone(UTC)


def _status(s3: Any, bucket: str, now: datetime) -> dict:
    keys = [o["Key"] for o in _list_json(s3, bucket, HEALTH_PREFIX)]
    records = [r for r in _read_many(s3, bucket, keys) if isinstance(r, dict)]
    counts = {"total": len(records), "ok": 0, "overdue": 0, "stopped": 0, "failed": 0}
    stopped, overdue = [], []
    for record in sorted(records, key=lambda r: str(r.get("series_id"))):
        status = record.get("status")
        if status in _STOPPED:
            counts["stopped"] += 1
            stopped.append(
                {
                    "series_id": record.get("series_id"),
                    "status": status,
                    "reason": record.get("reason", ""),
                }
            )
        elif status == "failed":
            counts["failed"] += 1
        elif record.get("overdue"):
            counts["overdue"] += 1
            overdue.append(record.get("series_id"))
        else:
            counts["ok"] += 1
    attempts = [str(r["last_attempt_at"]) for r in records if r.get("last_attempt_at")]
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": now.isoformat(timespec="seconds"),
        "last_collected_at": (
            max(attempts, key=lambda v: datetime.fromisoformat(v)) if attempts else None
        ),
        "series": counts,
        "stopped": stopped,
        "overdue": overdue,
    }


def _write_if_changed(s3: Any, bucket: str, key: str, payload: dict) -> bool:
    """Write unless everything but `generated_at` is already the same."""

    def body(value: dict) -> dict:
        return {k: v for k, v in value.items() if k != "generated_at"}

    current = _get_json(s3, bucket, key)
    if current is not None and body(current) == body(payload):
        return False
    _put_json(s3, bucket, key, payload)
    return True


def reconcile(
    *,
    s3: Any,
    bucket: str,
    now: datetime,
    clock: Callable[[], float] = time.monotonic,
    extract_budget_seconds: float = 200.0,
) -> dict:
    started = clock()
    now = now.astimezone(UTC)
    objects = _list_json(s3, bucket, DOCS_PREFIX)
    etags = {o["Key"]: o.get("ETag") or "" for o in objects}
    current = _get_json(s3, bucket, DOCUMENTS_KEY) or {}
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
    for key, record in zip(refresh, _read_many(s3, bucket, refresh), strict=True):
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
        if item["text_status"] != "pending" and not (
            item["text_status"] == "failed" and not item["text_file"]
        ):
            continue
        if clock() - started > extract_budget_seconds:
            item["text_status"] = "pending"
            backlog += 1
            continue
        try:
            extracted += int(_ensure_text(s3, bucket, item, now))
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
    wrote_status = _write_if_changed(s3, bucket, STATUS_KEY, _status(s3, bucket, now))
    return {
        "documents": len(ordered),
        "refetched": len(refresh),
        "extracted": extracted,
        "text_failed": text_failed,
        "backlog": backlog,
        "invalid": invalid,
        "wrote_documents": wrote_documents,
        "wrote_status": wrote_status,
    }
