"""Institutions library poller Lambda (ADR-0038, ADR-0039, ADR-0040).

Every 10 minutes, five minutes after the quant-data collector, project its document records into
`app/institutions/` and extract text for new revisions, then raise the reader's alerts (stopped
collection, new issues of followed series) through Web Push, and last, in the time left, extract
key points, views and forecasts. Invalid records fail the run after the summary is printed, so a
broken contract is never reported as "nothing new"; a failing alert or analysis step is reported
in the summary and never fails the run.
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from module import (
    action_push,
    institutions_alerts,
    institutions_analyst,
    institutions_briefing,
    institutions_projection,
    institutions_search,
)

DEFAULT_BUCKET = "insight-invest-datalake"


def _client() -> Any:
    import boto3

    return boto3.client("s3")


DEFAULT_BUDGET_SECONDS = 200.0
WRITE_MARGIN_SECONDS = 60.0  # kept for writing documents.json and status.json after extraction
MIN_BUDGET_SECONDS = 10.0
ANALYSIS_SECONDS = 280.0  # without a Lambda context (tests, a manual run)
ANALYSIS_MARGIN_SECONDS = 20.0  # kept for the summary and the document-list write
# Text extraction stops a PDF before this much of the run is left: search, alerts, the analysis and
# the briefing still run after it.
AFTER_TEXT_SECONDS = 120.0


def _error(exc: Exception) -> str:
    return f"{type(exc).__name__}: {exc}"[:300]


MAX_OUTLOOK_LEADS = 10  # annual outlooks whose conclusion one run reads


def _outlook_leads(s3: Any, bucket: str, documents: list[dict], now: datetime) -> dict[str, str]:
    """The first key point of each young annual outlook's accepted analysis, where there is one."""
    leads: dict[str, str] = {}
    for item in institutions_alerts.young_outlooks(documents, now)[:MAX_OUTLOOK_LEADS]:
        key = institutions_search.verified_analysis_key(item)
        if not key:
            continue
        result = institutions_projection.get_json(
            s3, bucket, f"{institutions_analyst.VIEWS_PREFIX}{item['latest_sha']}.json"
        )
        summary = (
            result.get("summary") if isinstance(result, dict) and result.get("key") == key else None
        )
        first = summary[0] if isinstance(summary, list) and summary else None
        text = str(first.get("text") or "").strip() if isinstance(first, dict) else ""
        if text:
            leads[str(item["doc_id"])] = text
    return leads


def _alerts(s3: Any, bucket: str, now: datetime) -> dict:
    projection = institutions_projection
    documents = (projection.get_json(s3, bucket, projection.DOCUMENTS_KEY) or {}).get("documents")
    status = projection.get_json(s3, bucket, projection.STATUS_KEY) or {}
    settings = institutions_alerts.parse_settings(
        projection.get_json(s3, bucket, institutions_alerts.SETTINGS_KEY)
    )
    stored = projection.get_json(s3, bucket, institutions_alerts.STATE_KEY)
    state = stored if isinstance(stored, dict) else {}
    remembered_stops = state.get("stopped_since")
    remembered_docs = state.get("documents")
    stop_events, stopped_since = institutions_alerts.alert_events(
        settings=settings,
        status=status,
        stopped_since=remembered_stops if isinstance(remembered_stops, dict) else {},
        now=now,
    )
    docs = documents if isinstance(documents, list) else []
    doc_events, tracked = institutions_alerts.issue_events(
        settings=settings,
        documents=docs,
        tracked=remembered_docs if isinstance(remembered_docs, dict) else None,
        now=now,
    )
    # Stance changes come from the views screens' snapshot that the last run published, so an
    # alert names the same change the screens show, one run (ten minutes) later at most.
    snapshot = projection.get_json(s3, bucket, institutions_briefing.KEY)
    stances_error = None
    try:
        changes = institutions_briefing.stance_changes(docs, snapshot, now=now)
    except (KeyError, TypeError, ValueError) as exc:
        # One document the comparison cannot read must not silence the other alerts: stance
        # changes are decided by a later run, and the summary says why they waited.
        changes, stances_error = None, _error(exc)
    remembered_stances = state.get("stances")
    stance_alerts, stances = institutions_alerts.stance_events(
        settings=settings,
        changes=changes,
        decided=remembered_stances if isinstance(remembered_stances, dict) else None,
        now=now,
    )
    remembered_outlooks = state.get("outlooks")
    outlook_alerts, outlooks = institutions_alerts.outlook_events(
        settings=settings,
        documents=docs,
        leads=_outlook_leads(s3, bucket, docs, now) if settings.outlooks else {},
        tracked=remembered_outlooks if isinstance(remembered_outlooks, dict) else None,
        now=now,
    )
    # Saved before sending: a send that fails half-way is offered again by the next run under the
    # same event ids, and a failed alert step leaves the documents undecided for the next run.
    remembered = {
        "stopped_since": stopped_since,
        "documents": tracked,
        "stances": stances,
        "outlooks": outlooks,
    }
    if state.get("schema_version") != institutions_alerts.SCHEMA_VERSION or any(
        state.get(key) != value for key, value in remembered.items()
    ):
        projection.put_json(
            s3,
            bucket,
            institutions_alerts.STATE_KEY,
            {
                "schema_version": institutions_alerts.SCHEMA_VERSION,
                **remembered,
                "updated_at": now.isoformat(timespec="seconds"),
            },
        )
    events = stop_events + doc_events + stance_alerts + outlook_alerts
    push = None
    if events:
        push = action_push.dispatch(
            events,
            notification_title="기관 리서치",
            digest_url="/institutions",
            tag_prefix="insight-institutions",
        )
    summary = {"events": len(events), "push": push}
    if stances_error:
        summary["stances_error"] = stances_error
    return summary


def run(
    *,
    s3: Any | None = None,
    now: datetime | None = None,
    budget_seconds: float = DEFAULT_BUDGET_SECONDS,
    remaining: Callable[[], float] | None = None,
) -> dict:
    started = time.monotonic()
    if remaining is None:

        def remaining() -> float:
            return ANALYSIS_SECONDS - (time.monotonic() - started)

    client = s3 if s3 is not None else _client()
    bucket = os.environ.get("INSTITUTIONS_BUCKET", DEFAULT_BUCKET)
    now = (now or datetime.now(UTC)).astimezone(UTC)
    summary = institutions_projection.reconcile(
        s3=client,
        bucket=bucket,
        now=now,
        extract_budget_seconds=budget_seconds,
        text_seconds_left=lambda: remaining() - AFTER_TEXT_SECONDS,
    )
    result = {"ok": not summary["invalid"], **summary}
    search_budget = min(35.0, remaining() - 15.0)
    if result["ok"] and search_budget > 0:
        try:
            payload = (
                institutions_projection.get_json(
                    client, bucket, institutions_projection.DOCUMENTS_KEY
                )
                or {}
            )
            result["search"] = institutions_search.refresh(
                s3=client,
                bucket=bucket,
                documents=payload.get("documents", []),
                budget_seconds=search_budget,
            )
        except Exception as exc:  # the previous index survives a failed refresh
            result["search"] = {"error": _error(exc)}
    try:
        result["alerts"] = _alerts(client, bucket, now)
    except Exception as exc:  # alerts never fail the projection or the status heartbeat
        result["alerts"] = {"error": _error(exc)}
    try:
        result["analysis"] = institutions_analyst.run(
            s3=client,
            bucket=bucket,
            now=now,
            remaining=remaining,
            api_key=os.environ.get("OPENAI_API_KEY", "").strip() or None,
        )
    except Exception as exc:  # nor does the analysis step
        result["analysis"] = {"error": _error(exc)}
    briefing_budget = min(25.0, remaining() - 5.0)
    if result["ok"] and briefing_budget > 0:
        try:
            payload = (
                institutions_projection.get_json(
                    client, bucket, institutions_projection.DOCUMENTS_KEY
                )
                or {}
            )
            result["briefing"] = institutions_briefing.refresh(
                s3=client,
                bucket=bucket,
                documents=payload.get("documents", []),
                now=now,
                budget_seconds=briefing_budget,
            )
        except Exception as exc:  # the previous snapshot remains readable
            result["briefing"] = {"error": _error(exc)}
    return result


def _budget(context: Any) -> float:
    remaining = getattr(context, "get_remaining_time_in_millis", None)
    if remaining is None:
        return DEFAULT_BUDGET_SECONDS
    seconds = remaining() / 1000 - WRITE_MARGIN_SECONDS
    return max(MIN_BUDGET_SECONDS, min(DEFAULT_BUDGET_SECONDS, seconds))


def _remaining(context: Any) -> Callable[[], float] | None:
    left = getattr(context, "get_remaining_time_in_millis", None)
    if left is None:
        return None
    return lambda: left() / 1000 - ANALYSIS_MARGIN_SECONDS


def handler(event: dict | None, context: Any) -> dict:  # noqa: ARG001
    result = run(budget_seconds=_budget(context), remaining=_remaining(context))
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    if not result["ok"]:
        raise RuntimeError(f"invalid institutions records: {result['invalid'][:5]}")
    return result
