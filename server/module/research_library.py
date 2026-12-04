"""Curated reading and incremental arrivals from named publication series."""

import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path

from datastore import storage
from module import action_push, research_library_sources as sources

STATE_FILE = "research_library.json"


@lru_cache(maxsize=1)
def catalog():
    return json.loads(Path(__file__).with_name("research_library_catalog.json").read_text())


def load():
    try:
        data = storage.read_json(STATE_FILE)
    except FileNotFoundError:
        return {"version": 1, "sources": {}, "arrivals": {}, "pending": []}
    if data.get("version") != 1 or not all(
        isinstance(data.get(k), t) for k, t in (("sources", dict), ("arrivals", dict), ("pending", list))
    ):
        raise ValueError("연구 서재 상태를 읽을 수 없음")
    return data


def view():
    state = load()
    status = []
    for key, source in sources.SOURCES.items():
        saved = state["sources"].get(key, {})
        status.append({
            "id": key, "name": source.name, "url": source.url, "scope": source.scope,
            "last_success": saved.get("last_success"), "error": saved.get("error"),
        })
    public_rows = [
        {key: value for key, value in row.items() if key != "_analysis_attempt"}
        for row in state["arrivals"].values()
    ]
    arrivals = sorted(public_rows, key=lambda row: (row["added"], row["title"]), reverse=True)
    return {"papers": catalog(), "arrivals": arrivals, "sources": status}


def _source_scan(source_id, previous, now, recent_since, read_listing, read_paper):
    """Bootstrap each list silently. Retain a failed detail across a listing rollover."""
    saved = dict(previous)
    try:
        rows = read_listing(source_id)
    except Exception as exc:
        return {**saved, "last_attempt": now, "error": type(exc).__name__}, []
    observed = {sources.entry_id(row["url"]): row for row in rows}
    if not previous.get("baseline"):
        return {"baseline": now, "last_success": now, "last_attempt": now,
                "seen": sorted(observed), "retry": {}, "error": None, "recent_imported": True}, []
    seen = set(saved["seen"])
    previous_retries = saved.get("retry", {})
    candidates = {**previous_retries, **observed}
    retry, additions = {}, []
    for key, row in candidates.items():
        # Bring in this week's dated publications on the first analysis rollout,
        # including those seen by the preceding metadata-only baseline.
        issued = row.get("issued", "")
        recently_listed = (
            not saved.get("recent_imported") and len(issued) == 10
            and recent_since <= issued <= now[:10]
        )
        newly_listed = key not in seen
        if not newly_listed and not recently_listed and key not in previous_retries:
            continue
        try:
            paper = read_paper(source_id, row)
        except Exception:
            retry[key] = row
            continue
        seen.add(key)
        if paper:
            additions.append((paper, newly_listed))
    saved.update(last_attempt=now, seen=sorted(seen), retry=retry,
                 error="원문 링크 재확인 중" if retry else None, recent_imported=True)
    if not retry:
        saved["last_success"] = now
    return saved, additions


def _identities(row):
    aliases = {sources.identity(row[k]) for k in ("url", "pdf", "original") if row.get(k)}
    title = " ".join(re.findall(r"\w+", row["title"].casefold()))
    author = re.split(r" · | and ", row.get("authors", ""))[0].strip()
    surname = author.split(",", 1)[0] if "," in author else author.split(" ")[-1]
    if len(title.split()) >= 4 and surname:
        aliases.add(f"work:{title}:{surname.casefold()}")
    return aliases


def refresh(*, now=None, read_listing=sources.read_listing,
            read_paper=sources.paper_from_article, dispatch=None):
    """Scheduled single writer. Persist arrivals before delivery so failed delivery can retry."""
    clock = (now or datetime.now(UTC)).astimezone(UTC)
    stamp = clock.isoformat(timespec="seconds")
    state = load()
    known = {identity for row in [*catalog(), *state["arrivals"].values()]
             for identity in _identities(row)}
    # A device enabled later can read all arrivals. A failed push expires after two days.
    expiry = (clock - timedelta(days=2)).isoformat(timespec="seconds")
    recent_since = (clock.date() - timedelta(days=7)).isoformat()
    pending = {key for key in state["pending"] if state["arrivals"][key]["added"] >= expiry}
    before = len(state["arrivals"])

    def scan(key):
        return _source_scan(key, state["sources"].get(key, {}), stamp, recent_since, read_listing, read_paper)

    with ThreadPoolExecutor(max_workers=len(sources.SOURCES)) as pool:
        results = list(pool.map(scan, sources.SOURCES))
    for key, (saved, additions) in zip(sources.SOURCES, results):
        state["sources"][key] = saved
        for row, newly_listed in additions:
            aliases = _identities(row)
            if known & aliases:
                continue
            known.update(aliases)
            paper_id = sources.entry_id(row["url"])
            state["arrivals"][paper_id] = {**row, "id": paper_id, "source": key, "added": stamp}
            # Listings have different date precision. A newly listed old edition stays
            # available to read, with its own issue date, without an old-release alert.
            issued = row.get("issued", "")
            recent = max(saved["baseline"][:10], recent_since)
            if newly_listed and (not issued or issued >= recent[:len(issued)]):
                pending.add(paper_id)

    state["pending"] = sorted(pending)
    storage.write_json(state, STATE_FILE)
    push = None
    if pending:
        events = [
            {"event_id": "library:" + key, "severity": "medium", "state": "new",
             "title": state["arrivals"][key]["title"], "link": "/research/library?paper=" + key}
            for key in sorted(pending)
        ]
        push = (dispatch or action_push.dispatch)(
            events, notification_title="연구 서재 · 새 원문",
            digest_url="/research/library?section=new", tag_prefix="insight-library",
        )
        if push.get("enabled") and push.get("subscriptions", 0) > push.get("disabled", 0) and (
            push.get("failed", 0) == push.get("disabled", 0)
        ):
            state["pending"] = []
            storage.write_json(state, STATE_FILE)
    errors = {k: v["error"] for k, v in state["sources"].items() if v.get("error")}
    return {"ok": not errors and (not push or not push.get("failed")),
            "added": len(state["arrivals"]) - before, "pending": len(state["pending"]),
            "source_errors": errors, "push": push}
