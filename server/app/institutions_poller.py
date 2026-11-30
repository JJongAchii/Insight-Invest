"""Institutions library poller Lambda (ADR-0038, ADR-0039).

Every 10 minutes, five minutes after the quant-data collector, project its document records into
`app/institutions/` and extract text for new revisions, then raise the reader's alerts (stopped
collection, new issues of followed series) through Web Push. Invalid records fail the run after
the summary is printed, so a broken contract is never reported as "nothing new"; a failing alert
step is reported in the summary and never fails the run.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from typing import Any

from module import action_push, institutions_alerts, institutions_projection

DEFAULT_BUCKET = "insight-invest-datalake"


def _client() -> Any:
    import boto3

    return boto3.client("s3")


DEFAULT_BUDGET_SECONDS = 200.0
WRITE_MARGIN_SECONDS = 60.0  # kept for writing documents.json and status.json after extraction
MIN_BUDGET_SECONDS = 10.0


def _error(exc: Exception) -> str:
    return f"{type(exc).__name__}: {exc}"[:300]


def _doc_ids(s3: Any, bucket: str) -> set[str] | None:
    """The projection's documents before this run; None when there is none to compare with (a
    first or rebuilt projection, whose documents are not news)."""
    current = institutions_projection.get_json(s3, bucket, institutions_projection.DOCUMENTS_KEY)
    if not isinstance(current, dict) or (
        current.get("schema_version") != institutions_projection.SCHEMA_VERSION
    ):
        return None
    return {item["doc_id"] for item in current.get("documents", [])}


def _alerts(s3: Any, bucket: str, now: datetime, before: set[str] | None) -> dict:
    projection = institutions_projection
    after = projection.get_json(s3, bucket, projection.DOCUMENTS_KEY) or {}
    status = projection.get_json(s3, bucket, projection.STATUS_KEY) or {}
    added = (
        []
        if before is None
        else [item for item in after.get("documents", []) if item["doc_id"] not in before]
    )
    settings = institutions_alerts.parse_settings(
        projection.get_json(s3, bucket, institutions_alerts.SETTINGS_KEY)
    )
    state = projection.get_json(s3, bucket, institutions_alerts.STATE_KEY)
    remembered = state.get("stopped_since") if isinstance(state, dict) else None
    stopped_since = remembered if isinstance(remembered, dict) else {}
    events, next_since = institutions_alerts.alert_events(
        settings=settings, status=status, added=added, stopped_since=stopped_since, now=now
    )
    # Stop times are saved before sending, so a send that fails half-way is retried next run
    # under the same event ids instead of announcing the same stop again.
    if next_since != stopped_since or not isinstance(state, dict):
        projection.put_json(
            s3,
            bucket,
            institutions_alerts.STATE_KEY,
            {
                "schema_version": institutions_alerts.SCHEMA_VERSION,
                "stopped_since": next_since,
                "updated_at": now.isoformat(timespec="seconds"),
            },
        )
    push = None
    if events:
        push = action_push.dispatch(
            events,
            notification_title="기관 리서치",
            digest_url="/institutions",
            tag_prefix="insight-institutions",
        )
    return {"events": len(events), "push": push}


def run(
    *,
    s3: Any | None = None,
    now: datetime | None = None,
    budget_seconds: float = DEFAULT_BUDGET_SECONDS,
) -> dict:
    client = s3 if s3 is not None else _client()
    bucket = os.environ.get("INSTITUTIONS_BUCKET", DEFAULT_BUCKET)
    now = (now or datetime.now(UTC)).astimezone(UTC)
    try:
        before, before_error = _doc_ids(client, bucket), ""
    except Exception as exc:  # the projection below still runs; only this run's alerts are lost
        before, before_error = None, _error(exc)
    summary = institutions_projection.reconcile(
        s3=client, bucket=bucket, now=now, extract_budget_seconds=budget_seconds
    )
    result = {"ok": not summary["invalid"], **summary}
    try:
        if before_error:
            raise RuntimeError(f"projection before the run: {before_error}")
        result["alerts"] = _alerts(client, bucket, now, before)
    except Exception as exc:  # alerts never fail the projection or the status heartbeat
        result["alerts"] = {"error": _error(exc)}
    return result


def _budget(context: Any) -> float:
    remaining = getattr(context, "get_remaining_time_in_millis", None)
    if remaining is None:
        return DEFAULT_BUDGET_SECONDS
    seconds = remaining() / 1000 - WRITE_MARGIN_SECONDS
    return max(MIN_BUDGET_SECONDS, min(DEFAULT_BUDGET_SECONDS, seconds))


def handler(event: dict | None, context: Any) -> dict:  # noqa: ARG001
    result = run(budget_seconds=_budget(context))
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    if not result["ok"]:
        raise RuntimeError(f"invalid institutions records: {result['invalid'][:5]}")
    return result
