"""Institutional research alerts (ADR-0039): which Web Push events one poller run raises.

Pure rules. The poller hands in the reader's settings, the status it just wrote, the documents
this run added and the stop times it remembered; this module returns the events and the stop
times to remember next. Alerts stay off until the reader turns them on. Delivery (one push per
event per subscription) is `module.action_push.dispatch`'s job, so an event keeps its id for as
long as the thing it reports lasts.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

# One settings object, reached two ways: the API through `storage` (APP_DATA), the poller
# through its S3 client.
SETTINGS_FILE = "institutions_alerts.json"
SETTINGS_KEY = "app/institutions_alerts.json"
STATE_KEY = "app/institutions/alert_state.json"  # the poller's memory of when stops began
SCHEMA_VERSION = 1
COLLECTOR_STALL = timedelta(hours=26)  # the collector runs every 10 minutes
NEW_DOC_WINDOW = timedelta(hours=24)
SERIES_ID = re.compile(r"^[a-z0-9][a-z0-9-]{2,63}$")
LIBRARY_LINK = "/institutions"


@dataclass(frozen=True)
class AlertSettings:
    collection: bool = False  # stopped series and a silent collector
    series: frozenset[str] = frozenset()  # followed series: their new issues


def parse_settings(payload: Any) -> AlertSettings:
    """Settings from the stored object; anything malformed means every alert is off."""
    if not isinstance(payload, dict) or payload.get("schema_version") != SCHEMA_VERSION:
        return AlertSettings()
    collection = payload.get("collection", False)
    series = payload.get("series", [])
    if not isinstance(collection, bool) or not isinstance(series, list):
        return AlertSettings()
    if not all(isinstance(s, str) and SERIES_ID.fullmatch(s) for s in series):
        return AlertSettings()
    return AlertSettings(collection=collection, series=frozenset(series))


def settings_payload(settings: AlertSettings, now: datetime) -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "collection": settings.collection,
        "series": sorted(settings.series),
        "updated_at": now.isoformat(timespec="seconds"),
    }


def _timestamp(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.astimezone(UTC) if parsed.tzinfo is not None else None


def _event(event_id: str, title: str, *, link: str, severity: str) -> dict:
    return {
        "event_id": event_id,
        "title": title,
        "link": link,
        "severity": severity,
        "state": "new",
    }


def alert_events(
    *,
    settings: AlertSettings,
    status: dict,
    added: list[dict],
    stopped_since: dict[str, str],
    now: datetime,
) -> tuple[list[dict], dict[str, str]]:
    """Events for this run and the stop times to remember. Stop times are tracked whether or
    not alerts are on, so turning them on later does not report an old stop as new."""
    now = now.astimezone(UTC)
    events: list[dict] = []

    last = _timestamp(status.get("last_collected_at"))
    if settings.collection and last is not None and now - last > COLLECTOR_STALL:
        hours = int((now - last).total_seconds() // 3600)
        events.append(
            _event(
                f"institutions-stall-{last:%Y%m%d%H}",
                f"기관 수집기가 {hours}시간째 새 기록이 없습니다",
                link=LIBRARY_LINK,
                severity="high",
            )
        )

    next_since: dict[str, str] = {}
    for entry in status.get("stopped") or []:
        series_id = str(entry.get("series_id") or "")
        if not series_id:
            continue
        since = _timestamp(stopped_since.get(series_id)) or now
        next_since[series_id] = since.isoformat(timespec="seconds")
        if settings.collection:
            name = " ".join(part for part in (entry.get("firm"), entry.get("title")) if part)
            events.append(
                _event(
                    f"institutions-stop-{series_id}-{since:%Y%m%d%H%M}",
                    f"수집 멈춤 · {name or series_id}",
                    link=LIBRARY_LINK,
                    severity="high",
                )
            )

    for item in added:
        if item.get("series_id") not in settings.series or item.get("backfill"):
            continue
        seen = _timestamp(item.get("first_seen_at"))
        if seen is None or now - seen > NEW_DOC_WINDOW:
            continue
        events.append(
            _event(
                f"institutions-doc-{item['doc_id']}",
                f"{item['firm']} · {item['title']}",
                link=f"/institutions/docs/{item['doc_id']}",
                severity="medium",
            )
        )
    return events, next_since
