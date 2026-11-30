"""Institutions library poller Lambda (ADR-0038).

Every 10 minutes, five minutes after the quant-data collector, project its document records into
`app/institutions/` and extract text for new revisions. Invalid records fail the run after the
summary is printed, so a broken contract is never reported as "nothing new".
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from typing import Any

from module import institutions_projection

DEFAULT_BUCKET = "insight-invest-datalake"


def _client() -> Any:
    import boto3

    return boto3.client("s3")


DEFAULT_BUDGET_SECONDS = 200.0
WRITE_MARGIN_SECONDS = 60.0  # kept for writing documents.json and status.json after extraction
MIN_BUDGET_SECONDS = 10.0


def run(
    *,
    s3: Any | None = None,
    now: datetime | None = None,
    budget_seconds: float = DEFAULT_BUDGET_SECONDS,
) -> dict:
    summary = institutions_projection.reconcile(
        s3=s3 if s3 is not None else _client(),
        bucket=os.environ.get("INSTITUTIONS_BUCKET", DEFAULT_BUCKET),
        now=now or datetime.now(UTC),
        extract_budget_seconds=budget_seconds,
    )
    return {"ok": not summary["invalid"], **summary}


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
