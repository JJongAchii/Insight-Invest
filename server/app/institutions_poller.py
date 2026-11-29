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


def run(*, s3: Any | None = None, now: datetime | None = None) -> dict:
    summary = institutions_projection.reconcile(
        s3=s3 if s3 is not None else _client(),
        bucket=os.environ.get("INSTITUTIONS_BUCKET", DEFAULT_BUCKET),
        now=now or datetime.now(UTC),
    )
    return {"ok": not summary["invalid"], **summary}


def handler(event: dict | None, context: Any) -> dict:  # noqa: ARG001
    result = run()
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    if not result["ok"]:
        raise RuntimeError(f"invalid institutions records: {result['invalid'][:5]}")
    return result
