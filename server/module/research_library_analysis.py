"""Generate and review one library reading note in two scheduled steps."""

import os
from dataclasses import asdict
from datetime import UTC, datetime, timedelta

import httpx

from datastore import research, storage
from module import research_analysis as analysis
from module import research_library, research_reading, research_review
from module import research_library_text as text_source

FINAL = {"ready", "partial", "held", "source_unavailable"}
RETRY_INTERVAL = timedelta(minutes=30)
MODEL = "gpt-6-luna"
# Standard rates in nanodollars/token. Bound input at the 12h cache-write rate.
INPUT_NANOUSD = 250
OUTPUT_NANOUSD = 500


def _published_note(source, brief, review):
    points, held = research_reading.checked_points(brief, review["checks"])
    published = {}
    for name, point in points.items():
        if not point:
            continue
        pages = set()
        for excerpt in point.get("evidence_excerpts", [point["evidence"]]):
            matches = [int(number) for number, text in source.pages.items() if excerpt in text]
            if len(matches) == 1:
                pages.add(matches[0])
            else:
                held[name] = "원문에서 근거 위치를 특정할 수 없음"
                break
        else:
            published[name] = {"text": point["text_ko"], "pages": sorted(n for n in pages if n)}
    if not (published.get("method_data") or published.get("finding")):
        return None
    return {
        "scope": source.scope,
        "url": source.url,
        "page_count": source.page_count,
        "sampled_pages": len(source.pages) if source.scope == "pdf_excerpt" else 0,
        "points": published,
        "status": "partial" if held else "ready",
    }


def _publish(row, source, draft, review, save):
    note = _published_note(source, draft["brief"], review)
    row.pop("_analysis_attempt", None)
    if not note:
        return save("held")
    row["analysis"] = note
    return save(note["status"])


def _draft(path: str) -> dict | None:
    try:
        return storage.read_json(path)
    except FileNotFoundError:
        return None


def run(*, now=None, load_document=text_source.load, call=analysis._response_call) -> dict:
    """At most one model request. The scheduler shares a single writer with collection."""
    state = research_library.load()
    clock = (now or datetime.now(UTC)).astimezone(UTC)
    waiting = []
    for row in state["arrivals"].values():
        after = research.parse_timestamp(row.get("_analysis_attempt", {}).get("retry_at"))
        if row.get("analysis_status") not in FINAL and (not after or after <= clock):
            waiting.append(row)
    if not waiting:
        return {"ok": True, "status": "idle"}
    row = min(waiting, key=lambda r: (r["added"], r["id"]))

    def save(status):
        row["analysis_status"] = status
        storage.write_json(state, research_library.STATE_FILE)
        return {"ok": True, "status": status, "paper": row["id"]}

    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not research_review.enabled() or not api_key:
        return save("provider_unavailable")

    path = f"research_analysis/library/{row['id']}.json"
    cached = _draft(path)
    if cached and cached.get("review"):
        return _publish(
            row, text_source.Extract(**cached["source"]), cached["draft"], cached["review"], save
        )
    stage = "review" if cached else "draft"
    known_attempt = row.get("_analysis_attempt", {})
    attempts = known_attempt["count"] if known_attempt.get("stage") == stage else 0
    if attempts >= analysis.MAX_ATTEMPTS:
        return save("held")
    budget_path, budget = analysis.load_budget(clock)
    pause = research.parse_timestamp(budget.get("provider_pause_until"))
    if pause and clock < pause:
        return save("provider_unavailable")
    try:
        source = text_source.Extract(**cached["source"]) if cached else load_document(row)
        if not source:
            return save("source_unavailable")
        if cached:
            draft = cached["draft"]
            payload = research_review.request_payload(source.text, row["title"], draft["brief"])
            timeout = research_review.REQUEST_TIMEOUT_SECONDS
        else:
            payload = analysis._request_payload(source.text, row["title"])
            payload["instructions"] += (
                "\nThe source is "
                + ("an abstract." if source.scope == "abstract" else "selected text from the PDF.")
                + " State a precise claim in each point and keep the author's stated sample, units, and test conditions."
            )
            timeout = 60
        payload.update(model=MODEL, service_tier="default")

        # Use the current ledger at the time of reservation, including a UTC month rollover.
        spend_at = (now or datetime.now(UTC)).astimezone(UTC)
        if spend_at.strftime("%Y-%m") != clock.strftime("%Y-%m"):
            budget_path, budget = analysis.load_budget(spend_at)
        limit = analysis.budget_limit_nanousd(spend_at)
        reservation = analysis.reserve_request(
            budget_path, budget, payload, INPUT_NANOUSD, OUTPUT_NANOUSD, now=spend_at, limit=limit
        )
        if reservation is None:
            return save("budget_wait")
        row["_analysis_attempt"] = {
            "stage": stage,
            "count": attempts + 1,
            "retry_at": (clock + RETRY_INTERVAL).isoformat(),
        }
        storage.write_json(state, research_library.STATE_FILE)
        output, usage = call(payload, api_key, timeout=timeout)
        budgeted = analysis.settle_request(
            budget_path, budget, reservation, usage, INPUT_NANOUSD, OUTPUT_NANOUSD, limit=limit
        )
        if not cached:
            brief = analysis._ground_response(output, source.text)
            if not (brief["quant_relevant"] and brief["substantive"]):
                return save("held")
            draft = {
                "brief": brief,
                "source_digest": research_review.digest(asdict(source)),
                "analyzed_chars": len(source.text),
                "fingerprint": research_review.digest(payload),
                "model": MODEL,
                "budgeted_nanousd": budgeted,
            }
            storage.write_json({"source": asdict(source), "draft": draft}, path)
            row.pop("_analysis_attempt", None)
            return save("review_pending")

        document = {
            "source_digest": draft["source_digest"],
            "title": row["title"],
            "analysis_scope": source.scope,
        }
        review = research_review.receipt(
            document, draft, output, source.text, clock.isoformat(), model=MODEL
        )
        storage.write_json({**cached, "review": review, "review_budgeted_nanousd": budgeted}, path)
        return _publish(row, source, draft, review, save)
    except httpx.HTTPStatusError as exc:
        # Leave the conservative reservation in the shared ledger if usage was unavailable.
        budget["provider_pause_until"] = (clock + timedelta(hours=1)).isoformat()
        budget["provider_error_type"] = type(exc).__name__
        storage.write_json(budget, budget_path)
        return {**save("provider_unavailable"), "http_status": exc.response.status_code}
    except (
        analysis.AnalysisContractError,
        ValueError,
        TimeoutError,
        OSError,
        httpx.RequestError,
    ) as exc:
        row["_analysis_attempt"] = {
            "stage": stage,
            "count": attempts + 1,
            "retry_at": (clock + RETRY_INTERVAL).isoformat(),
        }
        status = "held" if attempts + 1 >= analysis.MAX_ATTEMPTS else "retry_pending"
        return {**save(status), "error": type(exc).__name__}
