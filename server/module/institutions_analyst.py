"""Run institutional view extraction inside the poller (ADR-0040).

Each run takes the documents that may and can be read, in order (the acceptance sample, then
flagship, standard and low priority, newest first), and analyses as many as the time box, the
per-run cap and the monthly budget allow. Every call is reserved at its worst case in this tab's
own ledger before it starts and settled to the real cost after. Results go to
`app/institutions/views/{sha256}.json`; the document list carries a status and a few counts.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from module import institutions_extraction as extraction
from module.institutions_projection import DOCUMENTS_KEY, TEXT_PREFIX, get_json, put_json
from module.institutions_views import (
    ACCEPTANCE_SAMPLE,
    INPUT_CHARS,
    TOPICS,
    analysis_priority,
    passages,
    select_passages,
)

VIEWS_PREFIX = "app/institutions/views/"
LEDGER_PREFIX = "app/institutions/analysis/"
BUDGET_ENV = "INSTITUTIONS_ANALYSIS_MONTHLY_BUDGET_USD"
MAX_ATTEMPTS = 3
RETRY_AFTER = timedelta(minutes=30)
PROVIDER_PAUSE = timedelta(hours=1)
EXTRACT_TIMEOUT = 100
REVIEW_TIMEOUT = 40
DOC_SECONDS = 150  # a document is started only with this much time left in the Lambda
MAX_DOCS_PER_RUN = 4
# Headroom kept for the review call when an extraction starts; its exact size is known only after.
REVIEW_RESERVE_BOUND = (60_000 + 4_000) * extraction.INPUT_NANOUSD_PER_TOKEN + (
    extraction.REVIEW_MAX_OUTPUT_TOKENS * extraction.OUTPUT_NANOUSD_PER_TOKEN
)
ITEM_FIELDS = (
    "analysis_status",
    "analysis_key",
    "analysis_attempts",
    "analysis_retry_at",
    "analysis_error",
    "topics",
    "korea",
    "view_count",
    "forecast_count",
)
_PRIORITY_RANK = {"flagship": 0, "standard": 1, "low": 2}
_TOPIC_ORDER = {t.id: n for n, t in enumerate(TOPICS)}
_SETTLED = ("ok", "held", "no_text")  # nothing more to do for this key


def budget_limit_nanousd() -> int:
    """This tab's monthly cap in nanoUSD; unset or "0" switches analysis off."""
    raw = os.environ.get(BUDGET_ENV, "0").strip()
    try:
        amount = Decimal(raw)
    except InvalidOperation as exc:
        raise ValueError(f"{BUDGET_ENV} must be decimal USD") from exc
    if not amount.is_finite() or amount < 0:
        raise ValueError(f"{BUDGET_ENV} must be a finite, non-negative amount")
    return int(amount * 1_000_000_000)


def analysis_key(item: dict) -> str:
    """Names one analysis: this revision, read by this parser, under these prompts."""
    return (
        f"{item['latest_sha']}:{item.get('parser_version')}:"
        f"{extraction.PROMPT_VERSION}:{extraction.REVIEW_PROMPT_VERSION}"
    )


def _timestamp(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.astimezone(UTC) if parsed.tzinfo is not None else None


def _ineligible(item: dict) -> str | None:
    if item.get("ai_use") != "allowed":
        return "not_allowed"  # metadata_only: never sent to a model (§11)
    if item.get("is_data"):
        return "not_applicable"
    if item.get("text_status") == "pending":
        return "waiting_text"
    if item.get("text_status") != "ok":
        return "no_text"
    return None


def _candidate(item: dict, key: str, now: datetime) -> bool:
    if item.get("analysis_key") != key:
        return True
    status = item.get("analysis_status")
    if status in _SETTLED:
        return False
    if status == "failed":
        retry_at = _timestamp(item.get("analysis_retry_at"))
        return retry_at is None or retry_at <= now
    return True  # pending or waiting for the budget under this key


def _order(item: dict) -> tuple:
    sample = {doc_id: n for n, doc_id in enumerate(ACCEPTANCE_SAMPLE)}
    seen = _timestamp(item.get("first_seen_at"))
    return (
        item["doc_id"] not in sample,
        sample.get(item["doc_id"], 0),
        _PRIORITY_RANK[analysis_priority(item)],
        -(seen.timestamp() if seen else 0.0),
    )


def _set(item: dict, **fields: Any) -> bool:
    changed = any(item.get(name) != value for name, value in fields.items())
    item.update(fields)
    return changed


def _apply(item: dict, result: dict, key: str) -> bool:
    views = [v for v in result.get("views") or [] if v.get("speaker") != "guest"]
    topics = {v["topic"] for v in views} | {m["topic"] for m in result.get("mentions") or []}
    return _set(
        item,
        analysis_status="ok",
        analysis_key=key,
        analysis_attempts=0,
        analysis_retry_at=None,
        analysis_error="",
        topics=sorted(topics, key=lambda t: _TOPIC_ORDER.get(t, len(_TOPIC_ORDER))),
        korea=bool(result.get("korea_mentions")),
        view_count=len(views),
        forecast_count=len(result.get("forecasts") or []),
    )


class _Ledger:
    """This tab's monthly ledger: reserve before a call, settle to the real cost after."""

    def __init__(self, s3: Any, bucket: str, now: datetime, limit: int):
        self.s3, self.bucket, self.now, self.limit = s3, bucket, now, limit
        self.key = f"{LEDGER_PREFIX}budget-{now:%Y-%m}.json"
        stored = get_json(s3, bucket, self.key)
        self.data = stored if isinstance(stored, dict) else {}
        self.data.setdefault("reserved_nanousd", 0)

    @property
    def reserved(self) -> int:
        return int(self.data["reserved_nanousd"])

    def paused(self) -> bool:
        until = _timestamp(self.data.get("provider_pause_until"))
        return until is not None and self.now < until

    def fits(self, amount: int) -> bool:
        return self.reserved + amount <= self.limit

    def _write(self) -> None:
        self.data["updated_at"] = self.now.isoformat(timespec="seconds")
        put_json(self.s3, self.bucket, self.key, self.data)

    def reserve(self, amount: int) -> None:
        self.data["reserved_nanousd"] = self.reserved + amount
        self._write()

    def settle(self, reservation: int, usage: dict) -> int:
        actual = (
            usage["input_tokens"] * extraction.INPUT_NANOUSD_PER_TOKEN
            + usage["output_tokens"] * extraction.OUTPUT_NANOUSD_PER_TOKEN
        )
        if actual < 0 or actual > reservation:
            self.data["reserved_nanousd"] = max(self.limit, self.reserved)
            self._write()
            raise ValueError("model usage exceeded the conservative reservation")
        self.data["reserved_nanousd"] = self.reserved + actual - reservation
        self._write()
        return actual

    def pause(self, exc: Exception) -> None:
        self.data["provider_pause_until"] = (self.now + PROVIDER_PAUSE).isoformat()
        status = getattr(getattr(exc, "response", None), "status_code", None)
        self.data["provider_error"] = f"{type(exc).__name__}" + (f" {status}" if status else "")
        self._write()


def _valid_usage(usage: Any) -> bool:
    return isinstance(usage, dict) and all(
        type(usage.get(n)) is int and usage[n] > 0 for n in ("input_tokens", "output_tokens")
    )


def _analyse(
    *,
    s3: Any,
    bucket: str,
    item: dict,
    key: str,
    now: datetime,
    ledger: _Ledger,
    api_key: str,
    extract_call: Callable,
    review_call: Callable,
) -> dict | str:
    """The written result, or a status when no model call was made ("no_text",
    "waiting_budget")."""
    text = get_json(s3, bucket, f"{TEXT_PREFIX}{item['latest_sha']}.json")
    if not isinstance(text, dict) or not isinstance(text.get("pages"), list):
        raise extraction.ExtractionError("text file is missing")
    numbered = passages([str(page) for page in text["pages"]])
    chosen, scope = select_passages(numbered, INPUT_CHARS[analysis_priority(item)])
    if not any(p.citable for p in chosen):
        return "no_text"
    request = extraction.request_payload(
        firm=item.get("firm", ""),
        series_title=item.get("series_title", ""),
        title=item.get("title", ""),
        passages=chosen,
        scope=scope,
    )
    reservation = extraction.reservation_nanousd(
        request,
        input_rate=extraction.INPUT_NANOUSD_PER_TOKEN,
        output_rate=extraction.OUTPUT_NANOUSD_PER_TOKEN,
    )
    if not ledger.fits(reservation + REVIEW_RESERVE_BOUND):
        return "waiting_budget"
    ledger.reserve(reservation)
    try:
        raw, usage = extract_call(request, api_key, timeout=EXTRACT_TIMEOUT)
    except extraction.ExtractionError as exc:
        if _valid_usage(exc.usage):
            ledger.settle(reservation, exc.usage)
        raise
    cost = ledger.settle(reservation, usage)
    grounded = extraction.ground(raw, chosen)
    review_usage: dict = {}
    review_request = extraction.review_payload(grounded)
    if review_request is not None:
        review_reservation = extraction.reservation_nanousd(
            review_request,
            input_rate=extraction.INPUT_NANOUSD_PER_TOKEN,
            output_rate=extraction.OUTPUT_NANOUSD_PER_TOKEN,
        )
        if not ledger.fits(review_reservation):
            return "waiting_budget"  # the extraction is paid for; the next month redoes it
        ledger.reserve(review_reservation)
        try:
            verdicts, review_usage = review_call(review_request, api_key, timeout=REVIEW_TIMEOUT)
        except extraction.ExtractionError as exc:
            if _valid_usage(exc.usage):
                ledger.settle(review_reservation, exc.usage)
            raise
        cost += ledger.settle(review_reservation, review_usage)
        grounded = extraction.apply_review(grounded, verdicts)
    else:
        grounded["review"] = {"checked": 0, "rejected": 0}
    result = {
        "schema_version": 1,
        "doc_id": item["doc_id"],
        "sha256": item["latest_sha"],
        "key": key,
        "model": extraction.MODEL,
        "prompt_version": extraction.PROMPT_VERSION,
        "review_prompt_version": extraction.REVIEW_PROMPT_VERSION,
        "reasoning_effort": extraction.REASONING_EFFORT,
        "parser_version": item.get("parser_version"),
        **scope,
        **{name: grounded[name] for name in extraction.LIMITS},
        "dropped": grounded["dropped"],
        "review": grounded["review"],
        "usage": {"extract": usage, "review": review_usage},
        "cost_nanousd": cost,
        "analyzed_at": now.isoformat(timespec="seconds"),
    }
    put_json(s3, bucket, f"{VIEWS_PREFIX}{item['latest_sha']}.json", result)
    return result


def run(
    *,
    s3: Any,
    bucket: str,
    now: datetime,
    remaining: Callable[[], float],
    api_key: str | None,
    extract_call: Callable = extraction.call,
    review_call: Callable = extraction.call,
) -> dict:
    now = now.astimezone(UTC)
    limit = budget_limit_nanousd()
    summary = {
        "enabled": False,
        "reason": "",
        "analyzed": 0,
        "cached": 0,
        "failed": 0,
        "held": 0,
        "waiting_budget": 0,
        "reserved_nanousd": 0,
        "limit_nanousd": limit,
    }
    if not api_key:
        summary["reason"] = "missing_api_key"
        return summary
    if limit <= 0:
        summary["reason"] = "budget_disabled"
        return summary
    summary["enabled"] = True
    payload = get_json(s3, bucket, DOCUMENTS_KEY)
    items = payload.get("documents") if isinstance(payload, dict) else None
    if not isinstance(items, list):
        summary["reason"] = "no_documents"
        return summary
    ledger = _Ledger(s3, bucket, now, limit)
    changed = False
    candidates = []
    for item in items:
        status = _ineligible(item)
        if status is not None:
            changed |= _set(item, analysis_status=status)
        elif _candidate(item, analysis_key(item), now):
            candidates.append(item)
    candidates.sort(key=_order)

    stop = ""
    called = 0
    for item in candidates:
        key = analysis_key(item)
        if stop:
            waiting = "waiting_budget" if stop == "monthly_budget_reached" else "pending"
            summary["waiting_budget"] += waiting == "waiting_budget"
            changed |= _set(item, analysis_status=waiting)
            continue
        if called >= MAX_DOCS_PER_RUN:
            stop = "max_documents"
        elif remaining() < DOC_SECONDS:
            stop = "time"
        elif ledger.paused():
            stop = "provider_paused"
        if stop:
            changed |= _set(item, analysis_status="pending")
            continue
        cached = get_json(s3, bucket, f"{VIEWS_PREFIX}{item['latest_sha']}.json")
        if isinstance(cached, dict) and cached.get("key") == key:
            changed |= _apply(item, cached, key)  # a run that died after writing it
            summary["cached"] += 1
            continue
        try:
            outcome = _analyse(
                s3=s3,
                bucket=bucket,
                item=item,
                key=key,
                now=now,
                ledger=ledger,
                api_key=api_key,
                extract_call=extract_call,
                review_call=review_call,
            )
        except extraction.ExtractionError as exc:
            called += 1
            attempts = (
                (item.get("analysis_attempts") or 0) + 1 if item.get("analysis_key") == key else 1
            )
            held = attempts >= MAX_ATTEMPTS
            changed |= _set(
                item,
                analysis_status="held" if held else "failed",
                analysis_key=key,
                analysis_attempts=attempts,
                analysis_retry_at=None if held else (now + RETRY_AFTER).isoformat(),
                analysis_error=str(exc)[:300],
            )
            summary["held" if held else "failed"] += 1
            continue
        except httpx.HTTPError as exc:  # the provider, not the document: stop for an hour
            ledger.pause(exc)
            stop = "provider_paused"
            changed |= _set(item, analysis_status="pending")
            continue
        if outcome == "waiting_budget":
            stop = "monthly_budget_reached"
            summary["waiting_budget"] += 1
            changed |= _set(item, analysis_status="waiting_budget")
        elif outcome == "no_text":
            changed |= _set(item, analysis_status="no_text", analysis_key=key)
        else:
            called += 1
            changed |= _apply(item, outcome, key)
            summary["analyzed"] += 1
    if changed:
        put_json(s3, bucket, DOCUMENTS_KEY, payload)
    summary["reason"] = stop or "settled"
    summary["reserved_nanousd"] = ledger.reserved
    return summary
