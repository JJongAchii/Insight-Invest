"""Generate and review one library reading note in two scheduled steps."""

import os
from dataclasses import asdict
from datetime import UTC, datetime, timedelta

import httpx

from datastore import research, storage
from module import research_analysis as analysis
from module import research_library, research_reading, research_review
from module import research_library_codex as codex
from module import research_library_text as text_source

FINAL = {"ready", "partial", "held", "source_unavailable", "api_result_unknown"}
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
    row["analysis"] = {
        **note,
        "draft_model": draft["model"],
        "review_model": review["model"],
        "draft_backend": draft.get("backend", "api"),
        "review_backend": review.get("backend", "api"),
    }
    return save(note["status"])


class Waiting(Exception):
    def __init__(self, status, **details):
        super().__init__(status)
        self.status, self.details = status, details


def _subscription(job):
    codex.record_api(job, "subscription")
    receipt = codex.resolve(job, enqueue=True)
    if not receipt:
        raise Waiting("subscription_pending")
    return receipt["output"], receipt["model"], "subscription", 0


def _response(job, payload, api_key, when, call, timeout):
    prior = codex.api_receipt(job) if job else None
    if prior:
        status = prior["state"]
        if status == "subscription":
            return _subscription(job)
        if status == "complete":
            return prior["output"], MODEL, "api", prior["budgeted_nanousd"]
        if status in {"running", "unknown"}:
            raise Waiting("api_result_unknown")
        if status == "invalid":
            raise analysis.AnalysisContractError("previous API response was invalid")
    if not api_key:
        if job:
            return _subscription(job)
        raise Waiting("provider_unavailable")

    budget_path, budget = analysis.load_budget(when)
    pause = research.parse_timestamp(budget.get("provider_pause_until"))
    if pause and when < pause:
        if budget.get("provider_error_code") in analysis.BILLING_ERROR_CODES:
            if job:
                return _subscription(job)
            raise Waiting("billing_wait")
        raise Waiting("provider_unavailable")
    limit = analysis.budget_limit_nanousd(when)
    reservation = analysis.reserve_request(
        budget_path, budget, payload, INPUT_NANOUSD, OUTPUT_NANOUSD, now=when, limit=limit
    )
    if reservation is None:
        if job:
            return _subscription(job)
        raise Waiting("budget_wait")
    if job:
        codex.record_api(job, "running")
    try:
        output, usage = call(payload, api_key, timeout=timeout)
    except httpx.HTTPStatusError as exc:
        code = analysis.provider_error_code(exc.response)
        status = exc.response.status_code
        billing_rejected = status in {400, 402, 403, 429} and code in analysis.BILLING_ERROR_CODES
        if billing_rejected:
            budget["reserved_nanousd"] -= reservation
        cooldown = timedelta(minutes=10) if code == "rate_limit_exceeded" else timedelta(hours=1)
        budget.update(provider_pause_until=(when + cooldown).isoformat(), provider_error_code=code)
        storage.write_json(budget, budget_path)
        if job:
            if billing_rejected:
                return _subscription(job)
            if status >= 500 or status == 408:
                codex.record_api(job, "unknown")
                raise Waiting("api_result_unknown", http_status=status) from None
            codex.record_api(job, "refused")
        raise Waiting(
            "billing_wait" if billing_rejected else "provider_unavailable",
            http_status=status,
            provider_code=code,
        ) from None
    except (httpx.RequestError, TimeoutError, OSError):
        if job:
            codex.record_api(job, "unknown")
            raise Waiting("api_result_unknown") from None
        raise
    except analysis.AnalysisContractError:
        if job:
            codex.record_api(job, "invalid")
        raise
    budgeted = analysis.settle_request(
        budget_path, budget, reservation, usage, INPUT_NANOUSD, OUTPUT_NANOUSD, limit=limit
    )
    if job:
        codex.record_api(job, "complete", output=output, budgeted_nanousd=budgeted)
    return output, MODEL, "api", budgeted


def run(
    *, now=None, load_document=text_source.load, call=analysis._response_call, use_subscription=None
) -> dict:
    """At most one model request. The scheduler shares a single writer with collection."""
    state = research_library.load()
    clock = (now or datetime.now(UTC)).astimezone(UTC)
    waiting = []
    for row in state["arrivals"].values():
        after = research.parse_timestamp(row.get("_analysis_attempt", {}).get("retry_at"))
        status = row.get("analysis_status")
        # An item the loader could not read is tried again once the loader has learned more.
        retry_source = status == "source_unavailable" and row.get("_source_loader", 1) < text_source.VERSION
        if (research_library.visible(row) and (status not in FINAL or retry_source)
                and (not after or after <= clock)):
            waiting.append(row)
    if not waiting:
        return {"ok": True, "status": "idle"}
    # Institution research first, then new publications before backfilled ones.
    row = min(waiting, key=lambda r: (
        research_library.sources.SOURCES[r["source"]].shelf != "institution",
        bool(r.get("backfilled")), r["added"], r["id"],
    ))

    def save(status):
        row["analysis_status"] = status
        storage.write_json(state, research_library.STATE_FILE)
        return {"ok": True, "status": status, "paper": row["id"]}

    if not research_review.enabled():
        return save("provider_unavailable")
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if use_subscription is None:
        use_subscription = storage.app_data_root().startswith("s3://")
    if not api_key and not use_subscription:
        return save("provider_unavailable")

    path = f"research_analysis/library/{row['id']}.json"
    cached = codex.read(path) or {}
    if cached.get("review"):
        return _publish(
            row, text_source.Extract(**cached["source"]), cached["draft"], cached["review"], save
        )
    draft = cached.get("draft")
    stage = "review" if draft else "draft"
    known_attempt = row.get("_analysis_attempt", {})
    attempts = known_attempt["count"] if known_attempt.get("stage") == stage else 0
    if attempts >= analysis.MAX_ATTEMPTS:
        return save("held")
    try:
        source = text_source.Extract(**cached["source"]) if cached else load_document(row)
        if not source:
            row["_source_loader"] = text_source.VERSION
            return save("source_unavailable")
        if draft:
            payload = research_review.request_payload(source.text, row["title"], draft["brief"])
            timeout = research_review.REQUEST_TIMEOUT_SECONDS
        else:
            payload = analysis._request_payload(source.text, row["title"])
            payload["instructions"] += (
                "\nThe source is "
                + {"abstract": "an abstract.", "index_abstract": "an abstract.",
                   "page_text": "the publisher's own web article."}.get(
                    source.scope, "selected text from the PDF.")
                + " State a precise claim in each point and keep the author's stated sample, units, and test conditions."
            )
            timeout = 60
        payload.update(model=MODEL, service_tier="default")

        source_data = asdict(source)
        source_digest = research_review.digest(source_data)
        job = codex.job(row["id"], source_digest, stage, payload) if use_subscription else None
        if not cached:
            storage.write_json({"source": source_data}, path)
        spend_at = (now or datetime.now(UTC)).astimezone(UTC)
        output, model, backend, budgeted = _response(job, payload, api_key, spend_at, call, timeout)
        if not draft:
            brief = analysis._ground_response(output, source.text)
            if not (brief["quant_relevant"] and brief["substantive"]):
                return save("held")
            draft = {
                "brief": brief,
                "source_digest": source_digest,
                "analyzed_chars": len(source.text),
                "fingerprint": research_review.digest(payload),
                "model": model,
                "backend": backend,
                "budgeted_nanousd": budgeted,
            }
            storage.write_json({"source": source_data, "draft": draft}, path)
            row.pop("_analysis_attempt", None)
            return save("review_pending")

        document = {
            "source_digest": draft["source_digest"],
            "title": row["title"],
            "analysis_scope": source.scope,
        }
        review = research_review.receipt(
            document, draft, output, source.text, clock.isoformat(), model=model
        )
        review["backend"] = backend
        storage.write_json({**cached, "review": review, "review_budgeted_nanousd": budgeted}, path)
        return _publish(row, source, draft, review, save)
    except Waiting as pending:
        return {**save(pending.status), **pending.details}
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
