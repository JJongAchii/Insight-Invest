"""Durable handoff for one institutional analysis stage at a time."""

from __future__ import annotations

import hashlib
import json

from botocore.exceptions import ClientError
from jsonschema import Draft202012Validator, ValidationError

from module.institutions_extraction import ExtractionError
from module.institutions_projection import get_json, json_body, put_json

PREFIX = "app/institutions/analysis/codex/"
REQUEST_KEY = PREFIX + "request.json"
RESULT_PREFIX = PREFIX + "results/"
# The company worker's limit for one request (research_fallback.MAX_BYTES), in written bytes.
MAX_JOB_BYTES = 8 * 1024 * 1024


class WaitingForCodex(Exception):
    """The company worker has not returned the queued subscription request yet."""


class CodexFallback:
    def __init__(self, s3, bucket):
        self.s3, self.bucket = s3, bucket
        self.current = self._read(REQUEST_KEY)

    def _read(self, key):
        try:
            return get_json(self.s3, self.bucket, key)
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") not in {"AccessDenied", "403"}:
                raise
            listing = self.s3.list_objects_v2(Bucket=self.bucket, Prefix=key, MaxKeys=1)
            if any(item["Key"] == key for item in listing.get("Contents", [])):
                raise
            return None

    @staticmethod
    def job(doc_id, analysis_key, stage, request):
        payload = {
            "version": 1,
            "document": doc_id,
            "analysis_key": analysis_key,
            "stage": stage,
            "instructions": request["instructions"],
            # Drafts are reloaded from sorted S3 JSON between the two stages.
            # The task ID depends on the input values, not their JSON key order.
            "input": json.dumps(
                json.loads(request["input"]),
                sort_keys=True,
                ensure_ascii=False,
                separators=(",", ":"),
                allow_nan=False,
            ),
            "schema": request["text"]["format"]["schema"],
        }
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
        return {**payload, "id": hashlib.sha256(encoded.encode()).hexdigest()}

    @staticmethod
    def attempt_job(job, *, attempt, revision):
        """The request for one Codex attempt. The first try under the first contract keeps the
        stage's ID; a retry or a contract revision is a new request the company server hashes the
        same way."""
        if attempt == 0 and revision == 1:
            return job
        payload = {name: value for name, value in job.items() if name != "id"}
        if attempt > 0:
            payload["attempt"] = attempt
        if revision != 1:
            payload["revision"] = revision
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
        return {**payload, "id": hashlib.sha256(encoded.encode()).hexdigest()}

    def matches(self, item, key):
        return bool(
            self.current
            and self.current["document"] == item["doc_id"]
            and self.current["analysis_key"] == key
        )

    def get_result(self, job):
        result = self._read(RESULT_PREFIX + job["id"] + ".json")
        if result is not None and (
            result.get("version") != 1
            or result.get("id") != job["id"]
            or result.get("state") not in {"complete", "failed"}
        ):
            raise ExtractionError("invalid institutional Codex receipt")
        return result

    def resolve(self, job, *, enqueue):
        result = self.get_result(job)
        if result:
            if result["state"] == "failed":
                reason = result.get("reason") or "unknown"
                raise ExtractionError(f"institutional Codex request failed: {reason}")
            output, model = result.get("output"), result.get("model")
            if not isinstance(model, str) or not model:
                raise ExtractionError("invalid institutional Codex receipt model")
            try:
                Draft202012Validator(job["schema"]).validate(output)
            except ValidationError:
                raise ExtractionError(
                    "institutional Codex result did not match its schema"
                ) from None
            usage = result.get("usage") or {}
            return (
                output,
                {
                    **usage,
                    "backend": "codex_cli",
                    "billing_mode": "subscription",
                    "actual_model": model,
                },
                0,
            )
        if self.current and self.current["id"] == job["id"]:
            raise WaitingForCodex
        if not enqueue:
            return None
        # Measured as put_json writes it; the company worker refuses a larger request.
        size = len(json_body(job))
        if size > MAX_JOB_BYTES:
            raise ExtractionError(
                f"analysis request is too large for the Codex mailbox ({size:,} bytes)"
            )
        if self.current is None or self.get_result(self.current) is not None:
            put_json(self.s3, self.bucket, REQUEST_KEY, job)
            self.current = job
        raise WaitingForCodex

    def api_receipt(self, job):
        return self._read(PREFIX + "api/" + job["id"] + ".json")

    def save_api_receipt(self, job, state, **fields):
        put_json(
            self.s3, self.bucket, PREFIX + "api/" + job["id"] + ".json", {"state": state, **fields}
        )
