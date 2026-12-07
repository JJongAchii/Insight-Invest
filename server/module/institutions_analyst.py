"""Run institutional view extraction inside the poller (ADR-0040).

Each run takes the documents that may and can be read, in order (the acceptance sample, then
flagship, standard and low priority, newest first), and analyses as many as the time box, the
per-run cap and the monthly budget allow. Every call is reserved at its worst case in this tab's
own ledger before it starts and settled to the real cost after; a request the provider refused is
released, since it is not billed. A timeout or a refusal of one document counts against that
document and the queue moves on; a refusal of the key, quota or request contract pauses analysis
for an hour and says why. The grounded extraction is kept as a draft before the review, so a
failed review never pays for the extraction again. Results go to
`app/institutions/views/{sha256}.json`; the document list carries a status and a few counts.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx
from botocore.exceptions import BotoCoreError, ClientError

from module import institutions_extraction as extraction
from module.institutions_codex import CodexFallback, WaitingForCodex
from module.institutions_projection import DOCUMENTS_KEY, TEXT_PREFIX, get_json, put_json
from module.institutions_views import (
    ACCEPTANCE_SAMPLE,
    ANALYSIS_FIELDS,
    TOPICS,
    analysis_priority,
    passages,
    select_passages,
)

VIEWS_PREFIX = "app/institutions/views/"
LEDGER_PREFIX = "app/institutions/analysis/"
DRAFTS_PREFIX = f"{LEDGER_PREFIX}drafts/"  # grounded extractions waiting for their review
BUDGET_ENV = "INSTITUTIONS_ANALYSIS_MONTHLY_BUDGET_USD"
FALLBACK_ENV = "INSTITUTIONS_CODEX_FALLBACK_ENABLED"
CREDIT_ERRORS = {
    "billing_not_active",
    "insufficient_quota",
    "credit_balance_exhausted",
    "billing_hard_limit_reached",
    "organization_spend_limit_exceeded",
    "project_spend_limit_exceeded",
    "api_key_spend_limit_exceeded",
    "organization_usage_limit_exceeded",
}
CREDIT_REFUSALS = {400, 402, 403, 429}
MAX_ATTEMPTS = 3
RETRY_AFTER = timedelta(minutes=30)
PROVIDER_PAUSE = timedelta(hours=1)
# A call may use the rest of the run, less the writes after it. It starts only with twice its
# estimated time left (extraction.estimated_seconds); without Codex, a stage longer than any run
# waits for a fresh one, which has about FRESH_RUN_SECONDS for analysis.
WRITE_SECONDS = 10
FRESH_RUN_SECONDS = 780
RUN_FLOOR_SECONDS = 15
MAX_DOCS_PER_RUN = 4
# Raise to retry held documents after fixing a limit or timeout; finished analyses are kept.
CONTRACT_REVISION = 1
# A refusal of one document's request; any other refusal is about the key, quota or contract.
DOCUMENT_REFUSALS = (400, 413, 422)
_CONTRACT_CODES = {
    "invalid_json_schema",
    "unsupported_parameter",
    "unsupported_value",
    "model_not_found",
}
_CONTRACT_PARAMS = ("text", "reasoning", "model", "max_output_tokens", "store", "instructions")
# Headroom kept for the review call when an extraction starts; its exact size is known only after.
# The review reads each kept view and forecast with its evidence, about 1,200 bytes a claim.
REVIEW_RESERVE_BOUND = (
    1_200 * (extraction.LIMITS["views"] + extraction.LIMITS["forecasts"]) + 4_000
) * extraction.CACHE_WRITE_12H_NANOUSD_PER_TOKEN + (
    extraction.REVIEW_MAX_OUTPUT_TOKENS * extraction.OUTPUT_NANOUSD_PER_TOKEN
)
ITEM_FIELDS = ANALYSIS_FIELDS
_PRIORITY_RANK = {"flagship": 0, "standard": 1, "low": 2}
_TOPIC_ORDER = {t.id: n for n, t in enumerate(TOPICS)}
_SETTLED = ("ok", "no_text")  # nothing more to do for this key


class _ProviderError(Exception):
    """The provider, not the document: analysis pauses for an hour."""

    def __init__(self, detail: str, *, rejected: bool = False):
        super().__init__(detail)
        self.detail = detail
        self.rejected = rejected


class _CreditExhausted(_ProviderError):
    """OpenAI confirmed a billing refusal before inference."""


class _DeferCall(Exception):
    """This run cannot dispatch the next stage."""


class _ApiTimeout(extraction.ExtractionError):
    """No answer in the call's time; it may still be billed, so it is never called again."""


def _error_body(response: httpx.Response) -> dict:
    try:
        body = response.json()
    except ValueError:
        return {}
    error = body.get("error") if isinstance(body, dict) else None
    return error if isinstance(error, dict) else {}


def _http_detail(exc: httpx.HTTPStatusError) -> str:
    """'HTTP 400 code (param): message' from the provider's error body, for the ledger and log."""
    error = _error_body(exc.response)
    detail = f"HTTP {exc.response.status_code}"
    if code := error.get("code") or error.get("type"):
        detail += f" {code}"
    if param := error.get("param"):
        detail += f" ({param})"
    if message := error.get("message"):
        detail += f": {message}"
    return detail[:300]


def _contract_refused(response: httpx.Response) -> bool:
    error = _error_body(response)
    param = str(error.get("param") or "")
    return error.get("code") in _CONTRACT_CODES or param.startswith(_CONTRACT_PARAMS)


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


def _reread_due(item: dict, now: datetime) -> bool:
    """An excerpt analysis is read again in full, up to MAX_ATTEMPTS times, RETRY_AFTER apart."""
    if item.get("analysis_scope") != "excerpt":
        return False
    if (item.get("reread_attempts") or 0) >= MAX_ATTEMPTS:
        return False
    retry_at = _timestamp(item.get("reread_retry_at"))
    return retry_at is None or retry_at <= now


def _rereading(item: dict, key: str) -> bool:
    """The shown analysis stays while this one is read again; its status is never changed."""
    return item.get("analysis_status") == "ok" and item.get("analysis_key") == key


def _candidate(item: dict, key: str, now: datetime) -> bool:
    if item.get("analysis_key") != key:
        return True
    status = item.get("analysis_status")
    if status == "ok":
        return _reread_due(item, now)
    if status in _SETTLED:
        return False
    if status == "held":  # until a contract revision gives it another try
        return item.get("analysis_contract") != CONTRACT_REVISION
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
        forecast_count=sum(f.get("speaker") != "guest" for f in result.get("forecasts") or []),
        analysis_scope=result.get("scope") or "full",
        # Which analysis the document shows: a re-read keeps the key, so the views snapshot and
        # the search index tell a new analysis by its time.
        analysis_at=result.get("analyzed_at"),
        reread_attempts=0,
        reread_retry_at=None,
        reread_error="",
    )


def _reread_failed(item: dict, error: str, now: datetime) -> bool:
    attempts = (item.get("reread_attempts") or 0) + 1
    return _set(
        item,
        reread_attempts=attempts,
        reread_retry_at=(now + RETRY_AFTER).isoformat() if attempts < MAX_ATTEMPTS else None,
        reread_error=error[:300],
    )


def _backfill_scope(s3: Any, bucket: str, items: list[dict]) -> tuple[bool, int]:
    """Record once which part of the text each finished analysis read, from its result file.

    Returns whether a document changed and how many result files could not be read.
    """
    changed, read_errors = False, 0
    for item in items:
        if item.get("analysis_status") != "ok" or item.get("analysis_scope"):
            continue
        try:
            result = (
                get_json(s3, bucket, f"{VIEWS_PREFIX}{item['latest_sha']}.json")
                if item.get("latest_sha")
                else None
            )
        except (BotoCoreError, ClientError, OSError, TypeError, ValueError):
            # Only this document waits: its scope is read again on the next run.
            read_errors += 1
            continue
        same = isinstance(result, dict) and result.get("key") == item.get("analysis_key")
        excerpt = same and result.get("scope") == "excerpt"
        changed |= _set(item, analysis_scope="excerpt" if excerpt else "full")
    return changed, read_errors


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

    def release(self, amount: int) -> None:
        """A reservation for a call the provider refused or never received: nothing was billed."""
        self.data["reserved_nanousd"] = max(0, self.reserved - amount)
        self._write()

    def settle(self, reservation: int, usage: dict) -> int:
        actual = extraction.usage_nanousd(usage)
        if actual < 0 or actual > reservation:
            self.data["reserved_nanousd"] = max(self.limit, self.reserved)
            self._write()
            raise ValueError("model usage exceeded the conservative reservation")
        self.data["reserved_nanousd"] = self.reserved + actual - reservation
        self._write()
        return actual

    def credit_paused(self) -> bool:
        if not self.paused():
            return False
        blocked = self.data.get("provider_credit_blocked")
        if blocked is not None:
            return blocked is True
        # Ledgers written before subscription support store the code in the HTTP detail.
        detail = str(self.data.get("provider_error") or "").split(maxsplit=3)
        return (
            len(detail) >= 3
            and detail[0] == "HTTP"
            and detail[1] in {str(status) for status in CREDIT_REFUSALS}
            and detail[2].rstrip(":") in CREDIT_ERRORS
        )

    def pause(self, detail: str, *, credits: bool = False) -> None:
        self.data["provider_pause_until"] = (self.now + PROVIDER_PAUSE).isoformat()
        self.data["provider_error"] = detail
        self.data["provider_credit_blocked"] = credits
        self._write()


def _valid_usage(usage: Any) -> bool:
    return isinstance(usage, dict) and all(
        type(usage.get(n)) is int and usage[n] > 0 for n in ("input_tokens", "output_tokens")
    )


def _call(
    *,
    ledger: _Ledger,
    reservation: int,
    call: Callable,
    request: dict,
    api_key: str,
    timeout: float,
    stage: str,
    doc_id: str,
    calls: list[dict],
) -> tuple[dict, dict, int]:
    """Reserve, call and settle one model call; the parsed output, its usage and its cost."""
    ledger.reserve(reservation)
    started = time.monotonic()

    def note(outcome: str, usage: dict | None = None) -> None:
        calls.append(
            {
                "doc": doc_id[:12],
                "stage": stage,
                "seconds": round(time.monotonic() - started, 1),
                "outcome": outcome,
                "usage": usage or {},
            }
        )

    try:
        parsed, usage = call(request, api_key, timeout=timeout)
    except extraction.ExtractionError as exc:
        note(str(exc)[:120], exc.usage)
        if _valid_usage(exc.usage):
            ledger.settle(reservation, exc.usage)
        raise
    except httpx.HTTPStatusError as exc:
        detail = _http_detail(exc)
        note(detail)
        status = exc.response.status_code
        if 400 <= status < 500 and status != 408:
            ledger.release(reservation)  # a refused request is not billed
        error = _error_body(exc.response)
        code = error.get("code") or error.get("type")
        if status in CREDIT_REFUSALS and isinstance(code, str) and code in CREDIT_ERRORS:
            raise _CreditExhausted(detail, rejected=True) from exc
        if status in DOCUMENT_REFUSALS and not _contract_refused(exc.response):
            raise extraction.ExtractionError(detail) from exc
        raise _ProviderError(detail, rejected=400 <= status < 500 and status != 408) from exc
    except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
        note(type(exc).__name__)
        ledger.release(reservation)  # the request never reached the provider
        raise _ProviderError(type(exc).__name__, rejected=True) from exc
    except httpx.TimeoutException as exc:
        note("timeout")  # the answer may still be billed: the reservation stays spent
        raise _ApiTimeout(f"no answer within {timeout:.0f} s") from exc
    except httpx.TransportError as exc:
        note(type(exc).__name__)
        raise _ProviderError(type(exc).__name__) from exc
    cost = ledger.settle(reservation, usage)
    note("ok", usage)
    return parsed, usage, cost


def _invoke(
    *,
    ledger: _Ledger,
    fallback: CodexFallback | None,
    key: str,
    remaining: Callable[[], float],
    attempt: int,
    extra_reservation: int = 0,
    **kwargs,
) -> tuple[dict, dict, int]:
    request = kwargs["request"]
    fits = ledger.fits(kwargs["reservation"] + extra_reservation)
    need = 2 * extraction.estimated_seconds(request)
    limit = remaining() - WRITE_SECONDS
    if fallback is None:
        if not fits:
            raise _DeferCall("monthly_budget_reached")
        if limit < min(need, FRESH_RUN_SECONDS):
            raise _DeferCall("time")
        return _call(ledger=ledger, timeout=limit, **kwargs)

    # The API receipt belongs to the stage; each Codex attempt is its own request.
    job = fallback.job(kwargs["doc_id"], key, kwargs["stage"], request)
    codex_job = fallback.attempt_job(job, attempt=attempt, revision=CONTRACT_REVISION)
    handed = False
    prior = fallback.api_receipt(job)
    if prior:
        if prior["state"] == "complete":
            return prior["output"], prior["usage"], prior["cost_nanousd"]
        if prior["state"] == "invalid":
            raise extraction.ExtractionError(
                "previous API result did not meet the analysis contract"
            )
        # A call that timed out or never recorded its end may still be billed: Codex takes it.
        handed = prior["state"] != "refused"

    queue = (
        handed
        or not kwargs["api_key"]
        or ledger.credit_paused()
        or not fits
        or need > FRESH_RUN_SECONDS
    )
    completed = fallback.resolve(codex_job, enqueue=queue)
    if completed is not None:
        return completed
    if ledger.paused():
        raise _DeferCall("provider_paused")
    if limit < need:
        raise _DeferCall("time")

    # Persist the paid route before dispatch. An interrupted reservation must not
    # be replayed on the API after the worker restarts.
    fallback.save_api_receipt(job, "running")
    try:
        output, usage, cost = _call(ledger=ledger, timeout=limit, **kwargs)
    except _ApiTimeout:
        fallback.save_api_receipt(job, "timed_out")
        return fallback.resolve(codex_job, enqueue=True)
    except _CreditExhausted as exc:
        fallback.save_api_receipt(job, "refused")
        ledger.pause(exc.detail, credits=True)
        return fallback.resolve(codex_job, enqueue=True)
    except _ProviderError as exc:
        if exc.rejected:
            fallback.save_api_receipt(job, "refused")
        raise
    except extraction.ExtractionError as exc:
        if _valid_usage(exc.usage):
            fallback.save_api_receipt(job, "invalid")
        raise
    fallback.save_api_receipt(job, "complete", output=output, usage=usage, cost_nanousd=cost)
    return output, usage, cost


def _analyse(
    *,
    s3: Any,
    bucket: str,
    item: dict,
    key: str,
    now: datetime,
    ledger: _Ledger,
    api_key: str | None,
    fallback: CodexFallback | None,
    remaining: Callable[[], float],
    attempt: int,
    extract_call: Callable,
    review_call: Callable,
    calls: list[dict],
) -> dict | str:
    """Return the written result or "no_text" when there are no citable passages."""
    sha = item["latest_sha"]
    draft_key = f"{DRAFTS_PREFIX}{sha}.json"
    draft = get_json(s3, bucket, draft_key)
    if (
        isinstance(draft, dict)
        and draft.get("key") == key
        and isinstance(draft.get("grounded"), dict)
        # An excerpt draft from before full reads is extracted again.
        and isinstance(draft.get("scope"), dict)
        and draft["scope"].get("scope") == "full"
    ):
        # Extracted and paid for by an earlier run whose review failed or did not fit the budget.
        grounded, scope = draft["grounded"], draft["scope"]
        review_source = draft.get("review_source")
        extract_usage, cost = draft.get("usage") or {}, int(draft.get("cost_nanousd") or 0)
    else:
        text = get_json(s3, bucket, f"{TEXT_PREFIX}{sha}.json")
        if not isinstance(text, dict) or not isinstance(text.get("pages"), list):
            raise extraction.ExtractionError("text file is missing")
        pages = [str(page) for page in text["pages"]]
        numbered = passages(pages)
        chosen, scope = select_passages(numbered)
        if not any(p.citable for p in chosen):
            return "no_text"
        review_source = {
            "firm": item.get("firm", ""),
            "series_title": item.get("series_title", ""),
            "title": item.get("title", ""),
            "published_at": item.get("published_at") or item.get("issue_date"),
            "source_notes": extraction.source_notes(pages),
        }
        request = extraction.request_payload(
            passages=chosen,
            scope=scope,
            **review_source,
        )
        reservation = extraction.reservation_nanousd(request)
        raw, extract_usage, cost = _invoke(
            ledger=ledger,
            fallback=fallback,
            key=key,
            remaining=remaining,
            attempt=attempt,
            extra_reservation=REVIEW_RESERVE_BOUND,
            reservation=reservation,
            call=extract_call,
            request=request,
            api_key=api_key,
            stage="extract",
            doc_id=item["doc_id"],
            calls=calls,
        )
        grounded = extraction.ground(raw, chosen, context_passages=numbered)
        put_json(
            s3,
            bucket,
            draft_key,
            {
                "schema_version": 1,
                "key": key,
                "scope": scope,
                "grounded": grounded,
                "review_source": review_source,
                "usage": extract_usage,
                "cost_nanousd": cost,
                "drafted_at": now.isoformat(timespec="seconds"),
            },
        )
    review_usage: dict = {}
    review_request = extraction.review_payload(grounded, source=review_source)
    if review_request is not None:
        review_reservation = extraction.reservation_nanousd(review_request)
        verdicts, review_usage, review_cost = _invoke(
            ledger=ledger,
            fallback=fallback,
            key=key,
            remaining=remaining,
            attempt=attempt,
            reservation=review_reservation,
            call=review_call,
            request=review_request,
            api_key=api_key,
            stage="review",
            doc_id=item["doc_id"],
            calls=calls,
        )
        cost += review_cost
        grounded = extraction.apply_review(grounded, verdicts)
    else:
        grounded = {**grounded, "review": {"checked": 0, "rejected": 0}}
    result = {
        "schema_version": 1,
        "doc_id": item["doc_id"],
        "sha256": sha,
        "key": key,
        "model": extract_usage.get("actual_model", extraction.MODEL),
        "prompt_version": extraction.PROMPT_VERSION,
        "review_prompt_version": extraction.REVIEW_PROMPT_VERSION,
        "reasoning_effort": extraction.REASONING_EFFORT,
        "parser_version": item.get("parser_version"),
        **scope,
        **{name: grounded[name] for name in extraction.LIMITS},
        "dropped": grounded["dropped"],
        "review": grounded["review"],
        "usage": {"extract": extract_usage, "review": review_usage},
        "cost_nanousd": cost,
        "analyzed_at": now.isoformat(timespec="seconds"),
    }
    put_json(s3, bucket, f"{VIEWS_PREFIX}{sha}.json", result)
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
        "reread": 0,
        "reread_failed": 0,
        "scope_read_errors": 0,
        "cached": 0,
        "failed": 0,
        "held": 0,
        "waiting_budget": 0,
        "reserved_nanousd": 0,
        "limit_nanousd": limit,
        "provider_error": None,
        "api_provider_error": None,
        "calls": [],
    }
    fallback_enabled = os.environ.get(FALLBACK_ENV, "").lower() == "true"
    if not api_key and not fallback_enabled:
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
    fallback = CodexFallback(s3, bucket) if fallback_enabled else None
    if ledger.paused() and not (fallback and ledger.credit_paused()):
        summary["provider_error"] = ledger.data.get("provider_error")
    changed, summary["scope_read_errors"] = _backfill_scope(s3, bucket, items)
    candidates = []
    for item in items:
        status = _ineligible(item)
        if status is not None:
            changed |= _set(item, analysis_status=status)
        elif _candidate(item, analysis_key(item), now):
            candidates.append(item)
    # The mailbox's document first, then documents without an analysis, then full re-reads.
    candidates.sort(
        key=lambda item: (
            not (fallback and fallback.matches(item, analysis_key(item))),
            _rereading(item, analysis_key(item)),
            _order(item),
        )
    )

    stop = ""
    called = 0
    for item in candidates:
        key = analysis_key(item)
        rereading = _rereading(item, key)
        if stop:
            if not rereading:
                waiting = "waiting_budget" if stop == "monthly_budget_reached" else "pending"
                summary["waiting_budget"] += waiting == "waiting_budget"
                changed |= _set(item, analysis_status=waiting)
            continue
        if called >= MAX_DOCS_PER_RUN:
            stop = "max_documents"
        elif remaining() < RUN_FLOOR_SECONDS:
            stop = "time"
        elif ledger.paused() and not (
            fallback and (not api_key or ledger.credit_paused() or fallback.matches(item, key))
        ):
            stop = "provider_paused"
        if stop:
            if not rereading:
                changed |= _set(item, analysis_status="pending")
            continue
        cached = get_json(s3, bucket, f"{VIEWS_PREFIX}{item['latest_sha']}.json")
        if (
            isinstance(cached, dict)
            and cached.get("key") == key
            and (not rereading or cached.get("scope") == "full")
        ):
            changed |= _apply(item, cached, key)  # a run that died after writing it
            summary["cached"] += 1
            continue
        same = (
            item.get("analysis_key") == key and item.get("analysis_contract") == CONTRACT_REVISION
        )
        if rereading:
            attempt = item.get("reread_attempts") or 0
        else:
            attempt = (item.get("analysis_attempts") or 0) if same else 0
        try:
            outcome = _analyse(
                s3=s3,
                bucket=bucket,
                item=item,
                key=key,
                now=now,
                ledger=ledger,
                api_key=api_key,
                fallback=fallback,
                remaining=remaining,
                attempt=attempt,
                extract_call=extract_call,
                review_call=review_call,
                calls=summary["calls"],
            )
        except WaitingForCodex:
            stop = "waiting_codex"
            if not rereading:
                changed |= _set(item, analysis_status="pending")
            continue
        except _DeferCall as exc:
            stop = str(exc)
            if not rereading:
                budget_wait = stop == "monthly_budget_reached"
                summary["waiting_budget"] += budget_wait
                changed |= _set(
                    item, analysis_status="waiting_budget" if budget_wait else "pending"
                )
            continue
        except extraction.ExtractionError as exc:
            called += 1
            if rereading:
                changed |= _reread_failed(item, str(exc), now)
                summary["reread_failed"] += 1
                continue
            attempts = (item.get("analysis_attempts") or 0) + 1 if same else 1
            held = attempts >= MAX_ATTEMPTS
            changed |= _set(
                item,
                analysis_status="held" if held else "failed",
                analysis_key=key,
                analysis_contract=CONTRACT_REVISION,
                analysis_attempts=attempts,
                analysis_retry_at=None if held else (now + RETRY_AFTER).isoformat(),
                analysis_error=str(exc)[:300],
            )
            summary["held" if held else "failed"] += 1
            continue
        except _ProviderError as exc:  # the provider, not the document: stop for an hour
            ledger.pause(exc.detail, credits=isinstance(exc, _CreditExhausted))
            summary["provider_error"] = exc.detail
            stop = "provider_paused"
            if not rereading:
                changed |= _set(item, analysis_status="pending")
            continue
        if outcome == "no_text" and rereading:
            changed |= _reread_failed(item, "no citable passages in the full text", now)
            summary["reread_failed"] += 1
        elif outcome == "no_text":
            changed |= _set(item, analysis_status="no_text", analysis_key=key)
        else:
            called += 1
            changed |= _apply(item, outcome, key)
            summary["reread" if rereading else "analyzed"] += 1
    if changed:
        put_json(s3, bucket, DOCUMENTS_KEY, payload)
    if fallback and ledger.credit_paused():
        summary["api_provider_error"] = ledger.data.get("provider_error")
    summary["reason"] = stop or "settled"
    summary["reserved_nanousd"] = ledger.reserved
    return summary
