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
TOPIC_ID = re.compile(r"^[a-z][a-z0-9_]{1,40}$")
LIBRARY_LINK = "/institutions"
# A stance change waits for its document's analysis, so it can surface days after the document
# arrived; one about a document older than this is history, not news.
STANCE_WINDOW = timedelta(days=7)
# An annual outlook goes out with its conclusion once its analysis has one, or plainly after this.
OUTLOOK_WAIT = timedelta(hours=12)
DECISION_KEEP = timedelta(days=14)  # how long a stance or outlook decision is remembered
MAX_TITLE = 160
_OUTLOOK_WORDS = re.compile(r"\boutlook\b|\byear[-\s]?ahead\b", re.I)
# An outlook that comes out more often than yearly, or names a quarter or a half, is not annual.
_CADENCE = re.compile(
    r"\b(?:daily|weekly|monthly|quarterly|mid-?\s?year|half-?\s?year(?:ly)?"
    r"|semi-?\s?annual(?:ly)?|q[1-4]|[1-4]q|h[12]|[12]h)\b",
    re.I,
)
_MONTH = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
    r"|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
_PART = r"(?:first|second|third|fourth|1st|2nd|3rd|4th)\s+(?:quarter|half)"
# A year that dates part of a year or a day ("December 1, 2026", "Fall 2026", "Fourth Quarter
# 2026", "second half of 2026", "mid-2026", "2026 second half", "2026-12-01") is not the year an
# outlook covers; "Outlook 2027 | December 1, 2026" still covers 2027.
_DATED_YEAR = re.compile(
    rf"\b(?:{_MONTH}\.?\s+(?:\d{{1,2}}(?:st|nd|rd|th)?,?\s+)?"
    r"|(?:spring|summer|fall|autumn|winter)\s+"
    rf"|(?:{_PART}|mid|early|late|end)[\s,'-]*(?:of\s+)?)20\d\d\b"
    rf"|\b20\d\d[\s,'-]*{_PART}\b"
    r"|\b20\d\d[-/.]\d{1,2}[-/.]\d{1,2}\b|\b\d{1,2}[-/.]\d{1,2}[-/.]20\d\d\b",
    re.I,
)
_YEAR = re.compile(r"\b(20\d\d)\b")


@dataclass(frozen=True)
class AlertSettings:
    collection: bool = False  # stopped series and a silent collector
    series: frozenset[str] = frozenset()  # followed series: their new issues
    topics: frozenset[str] = frozenset()  # followed topics: their house-view stance changes
    outlooks: bool = False  # new annual outlooks of house-view series


def parse_settings(payload: Any) -> AlertSettings:
    """Settings from the stored object; a key added later reads as off when absent, and anything
    malformed means every alert is off."""
    if not isinstance(payload, dict) or payload.get("schema_version") != SCHEMA_VERSION:
        return AlertSettings()
    collection = payload.get("collection", False)
    series = payload.get("series", [])
    topics = payload.get("topics", [])
    outlooks = payload.get("outlooks", False)
    if not isinstance(collection, bool) or not isinstance(outlooks, bool):
        return AlertSettings()
    if not isinstance(series, list) or not isinstance(topics, list):
        return AlertSettings()
    if not all(isinstance(s, str) and SERIES_ID.fullmatch(s) for s in series):
        return AlertSettings()
    if not all(isinstance(t, str) and TOPIC_ID.fullmatch(t) for t in topics):
        return AlertSettings()
    return AlertSettings(
        collection=collection,
        series=frozenset(series),
        topics=frozenset(topics),
        outlooks=outlooks,
    )


def settings_payload(settings: AlertSettings, now: datetime) -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "collection": settings.collection,
        "series": sorted(settings.series),
        "topics": sorted(settings.topics),
        "outlooks": settings.outlooks,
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


def _clip(text: str) -> str:
    return text if len(text) <= MAX_TITLE else text[: MAX_TITLE - 1] + "…"


def _remembered(entries: dict | None, field: str, now: datetime) -> dict[str, dict]:
    """Decisions younger than DECISION_KEEP; damaged entries are dropped."""
    kept: dict[str, dict] = {}
    for key, entry in (entries or {}).items():
        if not isinstance(entry, dict) or not isinstance(entry.get("announce"), bool):
            continue
        at = _timestamp(entry.get(field))
        if at is not None and now - at <= DECISION_KEEP:
            kept[str(key)] = entry
    return kept


def stance_events(
    *,
    settings: AlertSettings,
    changes: list[dict] | None,
    decided: dict | None,
    now: datetime,
) -> tuple[list[dict], dict | None]:
    """Stance-change events for followed topics and the decisions to remember (id → announce).

    `changes` are the house-view stance changes the views screens show (representative
    divisions, accepted analyses); None means they could not be compared this run, which then
    decides nothing and returns `decided` as it came — None stays None, so the first complete
    run still only remembers. Each change is decided once, by the first run that sees it:
    announced when its topic is followed at that moment and its document is not a backfill, so
    following a topic never announces a change already seen. An announced change is offered for
    a day while its topic stays followed. With nothing remembered every change is remembered
    unannounced."""
    now = now.astimezone(UTC)
    if changes is None:
        return [], decided
    kept = _remembered(decided, "at", now)
    events: list[dict] = []
    for change in changes:
        seen = _timestamp(change.get("first_seen_at"))
        key = str(change.get("id") or "")
        if not key or seen is None or now - seen > STANCE_WINDOW:
            continue  # history, never news: nothing to remember
        entry = kept.get(key)
        if entry is None:
            announce = (
                decided is not None
                and change.get("topic") in settings.topics
                and not change.get("backfill")
            )
            entry = {"announce": bool(announce), "at": now.isoformat(timespec="seconds")}
            kept[key] = entry
        at = _timestamp(entry["at"])
        if (
            entry["announce"]
            and change.get("topic") in settings.topics
            and at is not None
            and now - at <= ALERT_WINDOW
        ):
            title = (
                f"{change['firm']} · {change['topic_name']}: {change['before']} → {change['after']}"
            )
            if change.get("horizon") == "strategic":
                title += " · 장기"
            events.append(
                _event(
                    key,
                    _clip(title),
                    link=f"/institutions/docs/{change['doc_id']}",
                    severity="medium",
                )
            )
    return events, kept


def _years(title: str) -> list[int]:
    return [int(year) for year in _YEAR.findall(title)]


def _outlook_year(title: str) -> int | None:
    """The year an outlook title covers: its latest year that does not date a part of a year."""
    years = _years(_DATED_YEAR.sub(" ", title))
    return max(years) if years else None


def is_annual_outlook(item: dict) -> bool:
    """A house-view series' outlook for a whole year ("2027 Global Investment Outlook", "Outlook
    2027", "the Year Ahead ... 2027"); not a monthly, weekly, quarterly, midyear or half-year one,
    not one for a month, season, quarter or half ("December 2026 Market Outlook"), not one about a
    year already past when it arrived, and not a backfill."""
    title = str(item.get("title") or "")
    if not item.get("house_view") or item.get("is_data") or item.get("backfill"):
        return False
    if not _OUTLOOK_WORDS.search(title) or _CADENCE.search(title):
        return False
    year = _outlook_year(title)
    seen = _timestamp(item.get("first_seen_at"))
    return year is not None and seen is not None and year >= seen.year


def outlook_events(
    *,
    settings: AlertSettings,
    documents: list[dict],
    leads: dict[str, str],
    tracked: dict | None,
    now: datetime,
) -> tuple[list[dict], dict]:
    """New-annual-outlook events and the decisions to remember (doc_id → announce).

    Each annual outlook first seen within NEW_DOC_WINDOW is decided once, like a new issue. An
    announced one is sent with its conclusion (`leads`, the analysis's first key point) once that
    exists, or without it after OUTLOOK_WAIT, and is offered for a day after that wait."""
    now = now.astimezone(UTC)
    kept = _remembered(tracked, "seen", now)
    events: list[dict] = []
    for item in documents:
        doc_id = str(item.get("doc_id") or "")
        seen = _timestamp(item.get("first_seen_at"))
        if not doc_id or seen is None or not is_annual_outlook(item):
            continue
        entry = kept.get(doc_id)
        if entry is None:
            if now - seen > NEW_DOC_WINDOW:
                continue  # an old document can never be announced: nothing to remember
            entry = {
                "announce": tracked is not None and settings.outlooks,
                "seen": seen.isoformat(timespec="seconds"),
            }
            kept[doc_id] = entry
        if not (entry["announce"] and settings.outlooks):
            continue
        age = now - seen
        lead = str(leads.get(doc_id) or "").strip()
        if age > OUTLOOK_WAIT + ALERT_WINDOW or (not lead and age < OUTLOOK_WAIT):
            continue
        title = f"{item['firm']} {_outlook_year(item['title'])} 전망 · {item['title']}"
        if lead:
            title += f" — {lead}"
        events.append(
            _event(
                f"institutions-outlook-{doc_id}",
                _clip(title),
                link=f"/institutions/docs/{doc_id}",
                severity="medium",
            )
        )
    return events, kept


def young_outlooks(documents: list[dict], now: datetime) -> list[dict]:
    """Annual outlooks still young enough to be sent: the ones whose conclusion is worth reading."""
    now = now.astimezone(UTC)
    young = []
    for item in documents:
        seen = _timestamp(item.get("first_seen_at"))
        if (
            seen is not None
            and now - seen <= OUTLOOK_WAIT + ALERT_WINDOW
            and is_annual_outlook(item)
        ):
            young.append(item)
    return young
