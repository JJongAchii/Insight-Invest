"""Curated reading and incremental arrivals from named publication series."""

import json
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path

from datastore import storage
from module import action_push, research_library_sources as sources

STATE_FILE = "research_library.json"
HISTORY_DAYS = 120
HISTORY_LIMIT = 2
HISTORY_DETAIL_LIMIT = 6
# The poller Lambda stops at 300 s; leave time for the state write and push delivery.
SCAN_BUDGET_SECONDS = 200
SCAN_GRACE_SECONDS = 30
# An item page that fails this many scheduled runs in a row (about a day) is given up.
RETRY_LIMIT = 4
MASS_CHANGE = 25
# Sources whose listing changed in the release that started recording listing addresses.
# Their saved states predate the record, so the change is named here once.
RELISTED_BEFORE_RECORDING = frozenset({"rfs", "jf", "jfe", "jfec", "nber", "bis", "feds", "man"})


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


def visible(row):
    """Stored items stay in the state file; the shelves show what meets the current rules."""
    return sources.qualifies(row.get("source"), row)


def view():
    state = load()
    status = []
    shown = [row for row in state["arrivals"].values() if visible(row)]
    registered = Counter(row.get("source") for row in shown)
    for key, source in sources.SOURCES.items():
        saved = state["sources"].get(key, {})
        status.append({
            "id": key, "name": source.name, "url": source.url, "scope": source.scope, "shelf": source.shelf,
            "last_success": saved.get("last_success"), "error": saved.get("error"),
            "listed_count": saved.get("listed_count"), "registered_count": registered[key],
            "latest_issue": saved.get("latest_issue"),
        })
    public_rows = [
        {**{key: value for key, value in row.items() if not key.startswith("_")},
         "shelf": sources.SOURCES[row["source"]].shelf}
        for row in shown
    ]
    arrivals = sorted(public_rows, key=lambda row: (row["added"], not row.get("backfilled"), row.get("issued", ""), row["title"]), reverse=True)
    return {"papers": catalog(), "arrivals": arrivals, "sources": status}


def _within_history(row, start, today):
    issued = row.get("issued") or ""
    return len(issued) in (7, 10) and start[:len(issued)] <= issued <= today[:len(issued)]


def _source_scan(source_id, previous, now, history_since, known, read_listing, read_paper):
    """Record each listing and bring in a small set of recent papers silently."""
    saved = dict(previous)
    try:
        rows = read_listing(source_id)
    except sources.Deferred:
        return {**saved, "last_attempt": now}, []
    except Exception as exc:
        return {**saved, "last_attempt": now, "error": type(exc).__name__}, []
    observed = {sources.entry_id(row["url"]): row for row in rows}
    source = sources.SOURCES.get(source_id)
    listing = source.listing if source else None
    revision = source.revision if source else 1
    first = not previous.get("baseline")
    seen = set(saved.get("seen", ()))
    # A new listing address shows the publisher's back catalogue. Treat it like a first scan:
    # everything listed now is the baseline, and a small silent history import runs again.
    # Many unseen items at once mean the publisher reorganised the list (a split sitemap, a
    # new page layout), not that it published them all today.
    relisted = not first and (
        (previous["listing"] != listing if "listing" in previous else source_id in RELISTED_BEFORE_RECORDING)
        or previous.get("revision", 1) != revision
        or len(observed.keys() - seen) > MASS_CHANGE
    )
    history_done = previous.get("history_imported") and not relisted
    if first or relisted:
        saved["baseline"] = saved.get("baseline") if relisted else now
        seen.update(observed)
    previously_seen = seen.copy()
    previous_retries = {} if relisted else saved.get("retry", {})
    retry, additions, failed = {}, [], []

    def qualify(key, row, *, historical):
        if known & _identities(row):
            seen.add(key)
            return False
        attempts = previous_retries.get(key, {}).get("_attempts", 0)
        row = {k: v for k, v in row.items() if k not in {"_attempts", "_listing_date_hint"}}
        try:
            paper = read_paper(source_id, row)
        except sources.Deferred:
            retry[key] = {**row, "_attempts": attempts}
            return False
        except Exception:
            if attempts + 1 >= RETRY_LIMIT:
                seen.add(key)  # the item page keeps failing: give it up, not the whole source
                return False
            retry[key] = {**row, "_attempts": attempts + 1}
            failed.append(key)
            return False
        seen.add(key)
        if not paper or known & _identities(paper):
            return False
        if historical and not _within_history(paper, history_since, now[:10]):
            return False
        additions.append((paper, not historical))
        return True

    for key, row in {**previous_retries, **observed}.items():
        if key not in seen or key in previous_retries:
            qualify(key, row, historical=key in seen)

    if not history_done:
        # Undated listings are confirmed on the item page, which must give a recent date.
        candidates = [
            (key, row) for key, row in observed.items()
            if (key in previously_seen and key not in previous_retries and not known & _identities(row)
                and (_within_history(row, history_since, now[:10]) or not row.get("issued")))
        ]
        # Sitemap edit dates and archive years can order detail requests. Publication still
        # comes from the item, including for the history window and notifications.
        candidates.sort(key=lambda item: (
            item[1].get("_listing_date_hint", ""),
            bool(sources.QUANT_METHODS.search(item[1]["title"])), item[1].get("issued", ""), item[1]["url"],
        ), reverse=True)
        imported = 0
        for key, row in candidates[:HISTORY_DETAIL_LIMIT]:
            imported += qualify(key, row, historical=True)
            if imported >= HISTORY_LIMIT:
                break

    dates = [row["issued"] for row in rows if row.get("issued")]
    dates.extend(paper["issued"] for paper, _ in additions if paper.get("issued"))
    latest = max(dates, default=saved.get("latest_issue"))
    saved.update(last_attempt=now, seen=sorted(seen), retry=retry, listed_count=len(observed), latest_issue=latest,
                 error="원문 링크 재확인 중" if failed else None, history_imported=True, listing=listing,
                 revision=revision)
    if not failed:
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
    history_since = (clock.date() - timedelta(days=HISTORY_DAYS)).isoformat()
    pending = {key for key in state["pending"] if state["arrivals"][key]["added"] >= expiry}
    before = len(state["arrivals"])

    deadline = sources.monotonic() + SCAN_BUDGET_SECONDS

    def scan(key):
        sources.bind_deadline(deadline)
        return _source_scan(key, state["sources"].get(key, {}), stamp, history_since, known, read_listing, read_paper)

    # Requests that cannot start inside the scheduled run's budget wait for the next run. A
    # publisher that trickles a response past the budget is left behind so the state is saved.
    pool = ThreadPoolExecutor(max_workers=len(sources.SOURCES))
    futures = {key: pool.submit(scan, key) for key in sources.SOURCES}
    done, _ = wait(futures.values(), timeout=SCAN_BUDGET_SECONDS + SCAN_GRACE_SECONDS)
    pool.shutdown(wait=False, cancel_futures=True)
    results = {
        key: future.result() if future in done
        else ({**state["sources"].get(key, {}), "last_attempt": stamp, "error": "응답 지연"}, [])
        for key, future in futures.items()
    }
    for key, (saved, additions) in results.items():
        state["sources"][key] = saved
        for row, newly_listed in additions:
            aliases = _identities(row)
            if known & aliases:
                continue
            known.update(aliases)
            paper_id = sources.entry_id(row["url"])
            # Listings have different date precision. A newly listed old edition (or one whose
            # page gives no date) stays available to read without a new-publication alert.
            issued = row.get("issued", "")
            recent = max(saved["baseline"][:10], recent_since)
            fresh = newly_listed and bool(issued) and issued >= recent[:len(issued)]
            state["arrivals"][paper_id] = {**row, "id": paper_id, "source": key, "added": stamp,
                                           "backfilled": not fresh}
            if fresh and sources.SOURCES[key].shelf == "institution":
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
