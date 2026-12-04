"""One durable subscription request for the company worker."""

import hashlib
import json

from datastore import storage
from module.research_analysis import AnalysisContractError

PREFIX = "research_analysis/library/codex/"
REQUEST = PREFIX + "request.json"
RESULTS = PREFIX + "results/"


def read(path):
    try:
        return storage.read_json(path)
    except FileNotFoundError:
        return None


def job(document, source_digest, stage, payload):
    values = {
        "version": 1,
        "document": document,
        "analysis_key": source_digest,
        "stage": stage,
        "instructions": payload["instructions"],
        "input": json.dumps(
            json.loads(payload["input"]),
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        ),
        "schema": payload["text"]["format"]["schema"],
    }
    wire = json.dumps(values, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return {**values, "id": hashlib.sha256(wire.encode()).hexdigest()}


def resolve(job, *, enqueue):
    """Return a matching receipt or leave the request available to the worker."""
    result = read(RESULTS + job["id"] + ".json")
    if result is not None:
        if result.get("id") != job["id"] or result.get("version") != 1:
            raise AnalysisContractError("invalid subscription receipt identity")
        if (
            result.get("state") != "complete" or not isinstance(result.get("output"), dict)
            or not isinstance(result.get("model"), str) or not result["model"]
        ):
            raise AnalysisContractError("subscription did not return a reading note")
        return result
    if enqueue:
        current = read(REQUEST)
        if current is None or (
            current["id"] != job["id"] and read(RESULTS + current["id"] + ".json") is not None
        ):
            storage.write_json(job, REQUEST)
    return None


def api_receipt(job):
    return read(PREFIX + "api/" + job["id"] + ".json")


def record_api(job, state, **values):
    storage.write_json({"state": state, **values}, PREFIX + "api/" + job["id"] + ".json")
