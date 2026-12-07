"""Verified evidence for the institutional views screens and their deterministic comparisons."""

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from hashlib import sha1
from statistics import median
from time import monotonic
from typing import Any

from module import institutions_extraction as extraction
from module.institutions_alerts import STANCE_WINDOW
from module.institutions_projection import MAX_FETCH_WORKERS, get_json, put_json
from module.institutions_search import verified_analysis_key
from module.institutions_views import TOPICS, VARIABLES

FILE = ("institutions", "briefing.json")
KEY = "app/" + "/".join(FILE)
VERSION = 1
FRESH_DAYS = {"tactical": 90, "strategic": 400}
# Collector v1 has a division label, with no representative-division field.
PRIMARY_DIVISIONS = {
    "BlackRock": "BlackRock",
    "Franklin Templeton": "Franklin Templeton Institute",
    "J.P. Morgan": "Asset Management",
}
TOPIC_BY_ID = {topic.id: topic for topic in TOPICS}
# Analysis states that never add views under a document's current revision (institutions_analyst).
SETTLED_ANALYSIS = frozenset({"no_text", "not_allowed", "not_applicable", "held"})
VARIABLE_BY_ID = {variable.id: variable for variable in VARIABLES}
DOC_FIELDS = (
    "doc_id",
    "firm",
    "division",
    "title",
    "series_id",
    "series_title",
    "format",
    "channel",
    "first_seen_at",
    "published_at",
    "issue_date",
    "backfill",
)
RESULT_FIELDS = ("views", "forecasts", "korea_mentions")
COMPARABLE_BASES = {"year_end", "annual_average", "q4_over_q4"}


def _candidate(item: dict) -> str:
    return verified_analysis_key(item) if _has_claims(item) else ""


def _has_claims(item: dict) -> bool:
    return bool(item.get("view_count") or item.get("forecast_count") or item.get("korea"))


def _scope(entry: dict) -> str:
    return entry.get("scope") or "full"


def _shows(entry: dict, doc: dict) -> bool:
    """Whether a cached entry still copies the analysis the document shows. A full re-read keeps
    the analysis key, so the part of the text read and the analysis's time tell them apart;
    analyses made before the time was recorded have none on either side."""
    same_scope = _scope(entry) == (doc.get("analysis_scope") or "full")
    return same_scope and entry.get("analysis_at") == doc.get("analysis_at")


def _cache(snapshot: dict | None) -> dict:
    if snapshot and snapshot.get("schema_version") == VERSION:
        return snapshot["analyses"]
    return {}


def refresh(
    *, s3: Any, bucket: str, documents: list[dict], now: datetime, budget_seconds: float
) -> dict:
    """Copy only current accepted results with displayable claims. Retry missing results next run."""
    deadline = monotonic() + budget_seconds
    snapshot = get_json(s3, bucket, KEY)
    previous = _cache(snapshot)
    wanted = {key: doc for doc in documents if (key := _candidate(doc))}
    analyses = {
        key: previous[key]
        for key in wanted.keys() & previous.keys()
        if _shows(previous[key], wanted[key])
    }
    missing = [key for key in wanted if key not in analyses]

    def fetch(key: str) -> tuple[str, dict | None]:
        sha = wanted[key]["latest_sha"]
        result = get_json(s3, bucket, f"app/institutions/views/{sha}.json")
        if (
            isinstance(result, dict)
            and result.get("key") == key
            and result.get("sha256") == sha
            and result.get("prompt_version") in extraction.ACCEPTED_PROMPT_VERSIONS
        ):
            entry = {field: result.get(field) or [] for field in RESULT_FIELDS}
            if result.get("scope") == "excerpt":
                entry["scope"] = "excerpt"
            if analysis_at := wanted[key].get("analysis_at"):
                entry["analysis_at"] = analysis_at
            return key, entry
        return key, None

    if missing:
        with ThreadPoolExecutor(max_workers=MAX_FETCH_WORKERS) as pool:
            for start in range(0, len(missing), MAX_FETCH_WORKERS):
                if monotonic() >= deadline:
                    break
                for key, result in pool.map(fetch, missing[start : start + MAX_FETCH_WORKERS]):
                    if result is not None:
                        analyses[key] = result

    wrote = not snapshot or snapshot.get("schema_version") != VERSION or analyses != previous
    if wrote:
        put_json(
            s3,
            bucket,
            KEY,
            {
                "schema_version": VERSION,
                "generated_at": now.isoformat(timespec="seconds"),
                "analyses": analyses,
            },
        )
    return {
        "analyses": len(analyses),
        "pending": len(wanted) - len(analyses),
        "wrote": wrote,
    }


def _date(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        date = datetime.fromisoformat(value)
    except ValueError:
        return None
    return date.replace(tzinfo=date.tzinfo or UTC).astimezone(UTC)


def _source_date(item: dict) -> datetime:
    seen = _date(item["first_seen_at"])
    # A dated backfill can establish older context. Collecting it today does not make it newer.
    published = _date(item.get("published_at")) or _date(item.get("issue_date"))
    return min(seen, published) if published else seen


def _order(item: dict) -> tuple:
    seen = _date(item["first_seen_at"])
    date = _date(item["date"]) if "date" in item else _source_date(item)
    return (date if item.get("backfill") else seen, date, seen, item["doc_id"])


def _replay_key(item: dict) -> tuple:
    """Where a document falls when the history is replayed in the order it arrived."""
    return (_date(item["first_seen_at"]), _order(item))


def _ref(item: dict) -> dict:
    return {
        **{field: item.get(field) for field in DOC_FIELDS},
        "sha": item["latest_sha"],
        "date": _source_date(item).isoformat(),
    }


def _primaries(documents: list[dict]) -> dict[str, str]:
    divisions = defaultdict(set)
    for doc in documents:
        if doc.get("house_view") and not doc.get("is_data"):
            divisions[doc["firm"]].add(doc.get("division") or "")
    return {
        firm: PRIMARY_DIVISIONS[firm] if firm in PRIMARY_DIVISIONS else next(iter(choices))
        for firm, choices in divisions.items()
        if firm in PRIMARY_DIVISIONS or len(choices) == 1
    }


def _history(
    records: list[dict], keys: tuple[str, ...], values: tuple[str, ...]
) -> tuple[list[dict], list[dict]]:
    latest = {}
    changes = []
    # Replay what had actually arrived by each observation. An older backfill can establish a
    # baseline once seen, without replacing newer research or inventing a past change.
    for record in sorted(records, key=lambda r: _replay_key(r["doc"])):
        doc = record["doc"]
        key = (doc["firm"], doc["division"], *(record[name] for name in keys))
        prior = latest.get(key)
        if prior and _order(doc) < _order(prior["doc"]):
            continue
        latest[key] = record
        if doc.get("backfill"):
            continue
        if prior and (
            _date(prior["doc"]["first_seen_at"]) >= _date(doc["first_seen_at"])
            or all(prior[name] == record[name] for name in values)
        ):
            continue
        changes.append({"before": prior, "after": record})
    return list(latest.values()), list(reversed(changes))


def _comparable(forecast: dict) -> bool:
    # Forecasts anchored to “next 12 months” can have different start dates within the same year.
    return forecast["comparable"] and forecast["basis"] in COMPARABLE_BASES


def build(
    documents: list[dict],
    snapshot: dict | None,
    *,
    now: datetime,
    horizon: str,
    korea: bool,
) -> dict:
    """Join on the live document revision and rights before doing any grouping."""
    analyses = _cache(snapshot)
    ready = bool(snapshot and snapshot.get("schema_version") == VERSION)
    primary = _primaries(documents)
    selected, views, forecasts, mentions, recent = [], [], [], [], []
    pending = 0
    week, fortnight = now - timedelta(days=7), now - timedelta(days=14)
    current = sorted(
        (doc for doc in documents if not doc.get("is_data") and _date(doc["first_seen_at"]) <= now),
        key=_order,
    )
    for item in current:
        verified = verified_analysis_key(item)
        key = verified if _has_claims(item) else ""
        result = analyses.get(key)
        has_korea = bool(verified and item.get("korea") is True)
        is_selected = not korea or has_korea
        doc = _ref(item)
        if is_selected:
            selected.append({**doc, "topics": (item.get("topics") or []) if verified else []})
            if (
                (item.get("house_view") or item.get("priority") == "flagship")
                and not item.get("backfill")
                and _date(item["first_seen_at"]) >= week
            ):
                recent.append(doc)
        if result is None:
            pending += bool(key)
            continue
        for view in result["views"]:
            topic = TOPIC_BY_ID.get(view["topic"])
            index = view["stance_index"]
            if (
                topic
                and view["horizon"] == horizon
                and view["speaker"] != "guest"
                and 0 <= index < len(topic.stances)
                and view["stance"] == topic.stances[index]
            ):
                views.append(
                    {
                        **view,
                        "topic_name": topic.name_ko,
                        "doc": doc,
                        "korea": has_korea,
                        "house": bool(item.get("house_view")) and view["speaker"] == "house",
                    }
                )
        for forecast in result["forecasts"]:
            variable = VARIABLE_BY_ID.get(forecast["variable"])
            if forecast["speaker"] != "guest" and variable:
                forecasts.append(
                    {
                        **forecast,
                        "variable_name": variable.name_ko,
                        "doc": doc,
                        "korea": has_korea,
                        "house": bool(item.get("house_view")) and forecast["speaker"] == "house",
                    }
                )
        if (
            has_korea
            and _date(item["first_seen_at"]) >= fortnight
            and _source_date(item) >= fortnight
        ):
            mentions.extend(
                {**mention, "doc": doc} for mention in reversed(result["korea_mentions"])
            )

    latest_views, view_events = _history(
        [view for view in views if view["house"]],
        ("topic",),
        ("stance",),
    )
    latest_forecasts, forecast_events = _history(
        [f for f in forecasts if f["house"] and _comparable(f)],
        ("variable", "period", "basis", "unit"),
        ("value", "value_high"),
    )

    def visible(record: dict) -> bool:
        return not korea or record["korea"]

    def representative(record: dict) -> bool:
        doc = record["doc"]
        return visible(record) and primary.get(doc["firm"]) == doc["division"]

    def recent_event(event: dict) -> bool:
        return _date(event["after"]["doc"]["first_seen_at"]) >= week

    view_events = [event for event in view_events if visible(event["after"])] if not pending else []
    forecast_events = (
        [event for event in forecast_events if event["before"] and visible(event["after"])]
        if not pending
        else []
    )
    fresh = now - timedelta(days=FRESH_DAYS[horizon])
    for view in latest_views:
        view["stale"] = _date(view["doc"]["date"]) < fresh
        view["representative"] = representative(view)

    topics = []
    for topic in TOPICS:
        points = [
            view
            for view in latest_views
            if view["topic"] == topic.id and view["representative"] and not view["stale"]
        ]
        points.sort(key=lambda view: (view["stance_index"], view["doc"]["firm"]))
        counts = [
            sum(point["stance_index"] == i for point in points) for i in range(len(topic.stances))
        ]
        n = len(points)
        agreement = None
        if n >= 4:
            share = max(counts) / n
            agreement = "consensus" if share >= 0.75 else "disagreement" if share < 0.60 else None
        changes = [
            event
            for event in view_events
            if event["before"]
            and event["after"]["topic"] == topic.id
            and representative(event["after"])
        ]
        topics.append(
            {
                "id": topic.id,
                "name": topic.name_ko,
                "stances": topic.stances,
                "points": points,
                "counts": counts,
                "agreement": agreement,
                "firm_count": len({doc["firm"] for doc in selected if topic.id in doc["topics"]}),
                "changes": sum(recent_event(event) for event in changes),
                "last_change_at": changes[0]["after"]["doc"]["first_seen_at"] if changes else None,
            }
        )
    return {
        "state": ("updating" if pending else "ready") if ready else "awaiting",
        "generated_at": snapshot["generated_at"] if ready else None,
        "topics": topics,
        "view_events": view_events,
        "forecast_events": forecast_events,
        "week_views": [e for e in view_events if recent_event(e) and representative(e["after"])],
        "week_forecasts": [
            e for e in forecast_events if recent_event(e) and representative(e["after"])
        ],
        "views": [view for view in latest_views if visible(view)],
        "opinions": [view for view in reversed(views) if not view["house"] and visible(view)],
        "forecasts": [f for f in latest_forecasts if visible(f)],
        "representative_forecasts": [f for f in latest_forecasts if representative(f)],
        "other_forecasts": [
            f for f in reversed(forecasts) if visible(f) and not (f["house"] and _comparable(f))
        ],
        "recent": list(reversed(recent)),
        "korea": list(reversed(mentions)),
        "documents": list(reversed(selected)),
        "primary": primary,
    }


def forecast_groups(forecasts: list[dict]) -> list[dict]:
    grouped = defaultdict(list)
    for forecast in forecasts:
        grouped[tuple(forecast[field] for field in ("period", "basis", "unit"))].append(forecast)
    groups = []
    for (period, basis, unit), items in sorted(grouped.items(), reverse=True):
        points = [item["value"] for item in items if item["value_high"] is None]
        groups.append(
            {
                "period": period,
                "basis": basis,
                "unit": unit,
                "median": median(points) if points else None,
                "min": min(item["value"] for item in items),
                "max": max(
                    item["value_high"] if item["value_high"] is not None else item["value"]
                    for item in items
                ),
                "items": sorted(items, key=lambda item: item["doc"]["firm"]),
            }
        )
    return groups


def stance_changes(
    documents: list[dict], snapshot: dict | None, *, now: datetime
) -> list[dict] | None:
    """House-view stance changes of each firm's representative division, both horizons, exactly
    as the views screens count them (ADR-0039 alerts). None while the snapshot is missing or
    still waiting for an accepted result, when a comparison could invent or miss a change.

    A change also waits while a house view of the same division that arrived before it is still
    to be analysed: once that result lands the replay can move the change to it (동결 → [waiting]
    → 인하 지속 becomes a change at the waiting one), and the change would be announced twice. It
    waits only while that house view is young enough for a change of its own to be announced."""
    since = now - STANCE_WINDOW
    waiting = defaultdict(list)
    for item in documents:
        if (
            item.get("house_view")
            and not item.get("is_data")
            and not item.get("backfill")
            and item.get("analysis_status") not in SETTLED_ANALYSIS
            and not verified_analysis_key(item)
            and since <= _date(item["first_seen_at"]) <= now
        ):
            waiting[(item["firm"], item.get("division") or "")].append(_replay_key(item))
    changes = []
    for horizon in ("tactical", "strategic"):
        board = build(documents, snapshot, now=now, horizon=horizon, korea=False)
        if board["state"] != "ready":
            return None
        primary = board["primary"]
        for event in board["view_events"]:
            before, after = event["before"], event["after"]
            doc = after["doc"]
            if not before or primary.get(doc["firm"]) != doc["division"]:
                continue
            earlier = waiting.get((doc["firm"], doc["division"] or ""), ())
            if any(key < _replay_key(doc) for key in earlier):
                continue
            identity = (
                f"{doc['firm']}|{doc['division'] or ''}|{after['topic']}|{horizon}|{doc['doc_id']}"
            )
            changes.append(
                {
                    "id": "institutions-stance-" + sha1(identity.encode()).hexdigest()[:16],
                    "firm": doc["firm"],
                    "topic": after["topic"],
                    "topic_name": after["topic_name"],
                    "horizon": horizon,
                    "before": before["stance"],
                    "after": after["stance"],
                    "doc_id": doc["doc_id"],
                    "first_seen_at": doc["first_seen_at"],
                    "backfill": bool(doc.get("backfill")),
                }
            )
    return changes
