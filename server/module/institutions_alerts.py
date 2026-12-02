"""Institutional research alerts (ADR-0039): which Web Push events one poller run raises.

Pure rules. The poller hands in the reader's settings, the status it just wrote, the projection
and what it remembered (when each stop began, which young documents it has decided); this module
returns the events and what to remember next. Alerts stay off until the reader turns them on.
Delivery (one push per event per device) is `module.action_push.dispatch`'s job, so an event
keeps its id for as long as the thing it reports lasts and is offered on every run while it is
news: a failed send is retried by the next run, and receipts keep a device from getting it twice.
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
# A stop or a silence is news for a day: an older one is not announced when alerts are switched
# on or to a device that subscribes later.
ALERT_WINDOW = timedelta(hours=24)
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
    stopped_since: dict[str, str],
    now: datetime,
) -> tuple[list[dict], dict[str, str]]:
    """Collection events (stopped series, a silent collector) and the stop times to remember.

    Stop times are tracked whether or not alerts are on. A stop is forgotten only when its series
    is seen again and not stopped: a run in which it failed or its health file could not be read
    says nothing about recovery, so the same stop keeps its event id."""
    now = now.astimezone(UTC)
    events: list[dict] = []

    last = _timestamp(status.get("last_collected_at"))
    if (
        settings.collection
        and last is not None
        and COLLECTOR_STALL < now - last <= COLLECTOR_STALL + ALERT_WINDOW
    ):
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
        if settings.collection and now - since <= ALERT_WINDOW:
            name = " ".join(part for part in (entry.get("firm"), entry.get("title")) if part)
            events.append(
                _event(
                    f"institutions-stop-{series_id}-{since:%Y%m%d%H%M}",
                    f"수집 멈춤 · {name or series_id}",
                    link=LIBRARY_LINK,
                    severity="high",
                )
            )
    held = {str(s) for s in status.get("failed") or []} | {
        str(s) for s in status.get("unreadable") or []
    }
    for series_id, value in stopped_since.items():
        kept = _timestamp(value)
        if series_id in held and series_id not in next_since and kept is not None:
            next_since[series_id] = kept.isoformat(timespec="seconds")
    return events, next_since


def issue_events(
    *,
    settings: AlertSettings,
    documents: list[dict],
    tracked: dict[str, bool] | None,
    now: datetime,
) -> tuple[list[dict], dict[str, bool]]:
    """New-issue events and the young documents to remember (doc_id → announced).

    Each document first seen within NEW_DOC_WINDOW is decided once, by the first run that sees
    it: announced when its series is followed at that moment and it is not a backfill, so
    following a series never announces issues already there. An announced document is offered
    on every run while it is young and its series followed. With nothing remembered (the first
    run, a lost state file) every young document is remembered unannounced."""
    now = now.astimezone(UTC)
    events: list[dict] = []
    decided: dict[str, bool] = {}
    for item in documents:
        seen = _timestamp(item.get("first_seen_at"))
        doc_id = str(item.get("doc_id") or "")
        if not doc_id or seen is None or now - seen > NEW_DOC_WINDOW:
            continue  # an old document can never be announced: nothing to remember
        followed = item.get("series_id") in settings.series
        if tracked is None:
            announce = False
        elif doc_id in tracked:
            announce = bool(tracked[doc_id])
        else:
            announce = followed and not item.get("backfill")
        decided[doc_id] = announce
        if announce and followed:
            events.append(
                _event(
                    f"institutions-doc-{doc_id}",
                    f"{item['firm']} · {item['title']}",
                    link=f"/institutions/docs/{doc_id}",
                    severity="medium",
                )
            )
    return events, decided
