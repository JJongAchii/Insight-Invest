"""Incremental full-text index for the institutions library (ADR-0040, 2-B)."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import sqlite3
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

from module import institutions_extraction as extraction
from module import institutions_projection as projection
from module.institutions_analyst import analysis_key
from module.institutions_views import TOPICS

INDEX_PARTS = ("institutions", "search", "v1.sqlite3")
INDEX_KEY = "/".join(("app", *INDEX_PARTS))
TITLE_FIELDS = ("title", "series_title", "firm", "division")
_FIND_WORDS = re.compile(r"[^\W_]+")
_KOREAN = re.compile(r"[가-힣]")
_ACRONYM = re.compile(r"\b(?:[a-z]\.){2,}")
_SHA = re.compile(r"[0-9a-f]{64}")
_BATCH_SIZE = 24

# These are also used by the list's title-only fallback.
FIRM_ALIASES = {
    "제이피모건": "J.P. Morgan",
    "jp모건": "J.P. Morgan",
    "골드만": "Goldman Sachs",
    "골드만삭스": "Goldman Sachs",
    "블랙록": "BlackRock",
    "블랙스톤": "Blackstone",
    "웰스파고": "Wells Fargo",
    "뱅크오브아메리카": "Bank of America",
    "메릴": "Bank of America",
    "시티": "Citi",
    "스테이트스트리트": "State Street",
    "티로우": "T. Rowe Price",
    "프랭클린": "Franklin Templeton",
    "팩트셋": "FactSet",
    "스티펠": "Stifel",
    "유에스뱅크": "U.S. Bank",
    "나스닥": "Nasdaq",
    "뉴욕증권거래소": "NYSE / ICE",
    "씨보": "Cboe",
    "슈왑": "Charles Schwab",
    "모건스탠리": "Morgan Stanley",
    "인베스코": "Invesco",
    "뱅가드": "Vanguard",
    "jpmorgan": "J.P. Morgan",
    "jpm": "J.P. Morgan",
    "usbank": "U.S. Bank",
    "trowe": "T. Rowe Price",
}
TOPIC_NAMES = {topic.id: topic.name_ko for topic in TOPICS}
_TOPIC_ENGLISH = {
    "us_equities": "us stocks",
    "dm_ex_us_equities": "developed market equities",
    "em_equities": "emerging market equities",
    "us_10y": "treasury yields",
    "fed_policy": "fed policy",
    "inflation": "inflation",
    "us_economy": "us economy",
    "usd": "dollar",
    "credit": "credit",
    "gold": "gold",
    "oil": "oil",
    "ai_cycle": "ai investment",
    "china_economy": "china economy",
    "alternatives": "private markets",
}


def _fold(text: str) -> str:
    # Extracted PDF text can contain stray surrogate characters.
    folded = unicodedata.normalize("NFKC", text).casefold().encode("utf-8", "replace").decode()
    return _ACRONYM.sub(lambda match: match[0].replace(".", ""), folded)


def _words(text: str) -> list[str]:
    return _FIND_WORDS.findall(_fold(text))


_QUERY_ALIASES = {
    **{" ".join(_words(TOPIC_NAMES[topic])): english for topic, english in _TOPIC_ENGLISH.items()},
    "미국 근원 pce": "core pce",
    "근원 pce": "core pce",
    "미국 10년 금리": "treasury yields",
    "한국": "korea",
    "유가": "oil price",
    "물가": "inflation",
}
_ALIAS_PATTERN = re.compile(
    r"\b(?:" + "|".join(map(re.escape, sorted(_QUERY_ALIASES, key=len, reverse=True))) + r")\b"
)


def _expression(query: str) -> str:
    words = _words(query)
    if not words:
        return ""
    translated = _ALIAS_PATTERN.sub(lambda match: _QUERY_ALIASES[match[0]], " ".join(words)).split()
    # Quote ordinary words, so pasted punctuation and FTS operators stay literal.
    # Hangul prefixes cover common endings, such as 한국 matching 한국의.
    variants = []
    for variant in (words, translated):
        clause = " ".join(
            f'"{word}"' + ("*" if len(word) > 1 and _KOREAN.search(word) else "")
            for word in variant
        )
        if clause not in variants:
            variants.append(clause)
    return " OR ".join(f"({clause})" for clause in variants)


def _body_key(item: dict) -> str:
    sha = item.get("latest_sha") or ""
    if (
        item.get("display") == "full"
        and item.get("ai_use") == "allowed"
        and not item.get("is_data")
        and item.get("text_status") == "ok"
        and isinstance(sha, str)
        and _SHA.fullmatch(sha)
    ):
        return f"{sha}:{item.get('parser_version') or ''}"
    return ""


def verified_analysis_key(item: dict) -> str:
    if (
        _body_key(item)
        and item.get("analysis_status") == "ok"
        and extraction.PROMPT_VERSION in extraction.ACCEPTED_PROMPT_VERSIONS
        and item.get("analysis_key") == (key := analysis_key(item))
    ):
        return key
    return ""


def verified_tags(item: dict) -> tuple[list[str], bool | None]:
    if not verified_analysis_key(item):
        return [], None
    topics = item.get("topics") or []
    korea = item.get("korea")
    return [topic for topic in TOPIC_NAMES if topic in topics], (
        korea if isinstance(korea, bool) else None
    )


def _title_terms(item: dict) -> list[str]:
    return [
        *(str(item.get(field) or "") for field in TITLE_FIELDS),
        *(alias for alias, firm in FIRM_ALIASES.items() if firm == item.get("firm")),
    ]


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=True).encode()).hexdigest()


def _contents(s3: Any, bucket: str, item: dict, verified: str) -> str:
    sha = item["latest_sha"]
    body = projection.get_json(s3, bucket, f"{projection.TEXT_PREFIX}{sha}.json")
    if (
        not body
        or body.get("status") != "ok"
        or body.get("sha256", sha) != sha
        or (body.get("parser_version") or "") != (item.get("parser_version") or "")
    ):
        raise ValueError("current text is unavailable")
    sections = [*_title_terms(item), *(body.get("pages") or [])]
    if verified:
        result = projection.get_json(s3, bucket, f"app/institutions/views/{sha}.json")
        if (
            not result
            or result.get("key") != verified
            or result.get("prompt_version") not in extraction.ACCEPTED_PROMPT_VERSIONS
        ):
            raise ValueError("verified analysis is unavailable")
        sections.extend(
            entry["text"] for entry in (result.get("summary") or []) if entry.get("text")
        )
        topics, korea = verified_tags(item)
        for topic in topics:
            sections.extend((TOPIC_NAMES[topic], _TOPIC_ENGLISH.get(topic, "")))
        if korea:
            sections.append("한국 Korea")
    return _fold("\n".join(sections))


def _head(s3: Any, bucket: str) -> dict | None:
    try:
        return s3.head_object(Bucket=bucket, Key=INDEX_KEY)
    except ClientError as exc:
        if projection._missing(exc):
            return None
        raise


def refresh(
    *, s3: Any, bucket: str, documents: list[dict], budget_seconds: float
) -> dict[str, Any]:
    """Refresh changed rows, retaining the last published index if the upload fails."""
    cutoff = time.monotonic() + budget_seconds
    desired = {}
    for item in documents:
        body_key = _body_key(item)
        if body_key:
            verified = verified_analysis_key(item)
            parts = [body_key, verified, _title_terms(item), verified_tags(item)]
            # A full re-read keeps the analysis key; marking an excerpt row, and the time of an
            # analysis made since times were recorded, re-indexes the row when a new analysis
            # replaces it, without touching every other row.
            if item.get("analysis_scope") == "excerpt":
                parts.append("excerpt")
            if item.get("analysis_at"):
                parts.append(item["analysis_at"])
            fingerprint = _digest(parts)
            desired[item["doc_id"]] = (item, body_key, verified, fingerprint)
    snapshot = _digest(sorted((doc_id, row[3]) for doc_id, row in desired.items()))
    head = _head(s3, bucket)
    if head and head.get("Metadata", {}).get("fingerprint") == snapshot:
        return {"indexed": len(desired), "pending": 0, "read_errors": 0, "wrote": False}

    with TemporaryDirectory(prefix="institutions-index-") as directory:
        path = Path(directory) / INDEX_PARTS[-1]
        if head:
            response = s3.get_object(Bucket=bucket, Key=INDEX_KEY)
            with closing(response["Body"]) as source, path.open("wb") as target:
                shutil.copyfileobj(source, target)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS records (rowid INTEGER PRIMARY KEY, "
                "doc_id TEXT NOT NULL UNIQUE, body_key TEXT NOT NULL, "
                "verified_key TEXT NOT NULL, fingerprint TEXT NOT NULL)"
            )
            db.execute(
                "CREATE VIRTUAL TABLE IF NOT EXISTS body_search USING fts5(content, detail=column)"
            )
            known = {
                doc_id: (rowid, fingerprint)
                for rowid, doc_id, fingerprint in db.execute(
                    "SELECT rowid, doc_id, fingerprint FROM records"
                )
            }
            removed = known.keys() - desired.keys()
            for doc_id in removed:
                (rowid, _) = known[doc_id]
                db.execute("DELETE FROM body_search WHERE rowid = ?", (rowid,))
                db.execute("DELETE FROM records WHERE rowid = ?", (rowid,))

            changed = [
                doc_id
                for doc_id, row in desired.items()
                if doc_id not in known or row[3] != known[doc_id][1]
            ]
            updated = 0
            read_errors = 0

            def read(doc_id: str) -> str | None:
                item, _, verified, _ = desired[doc_id]
                try:
                    return _contents(s3, bucket, item, verified)
                except (BotoCoreError, ClientError, OSError, TypeError, ValueError):
                    # An unavailable text or analysis is retried on the next run.
                    return None

            with ThreadPoolExecutor(max_workers=projection.MAX_FETCH_WORKERS) as pool:
                for start in range(0, len(changed), _BATCH_SIZE):
                    if time.monotonic() >= cutoff:
                        break
                    batch = changed[start : start + _BATCH_SIZE]
                    for doc_id, content in zip(batch, pool.map(read, batch), strict=True):
                        if content is None:
                            read_errors += 1
                            continue
                        _, body_key, verified, fingerprint = desired[doc_id]
                        if doc_id in known:
                            (rowid, _) = known[doc_id]
                            db.execute("DELETE FROM body_search WHERE rowid = ?", (rowid,))
                            db.execute("DELETE FROM records WHERE rowid = ?", (rowid,))
                        rowid = db.execute(
                            "INSERT INTO records (doc_id, body_key, verified_key, fingerprint) VALUES (?, ?, ?, ?)",
                            (doc_id, body_key, verified, fingerprint),
                        ).lastrowid
                        db.execute(
                            "INSERT INTO body_search (rowid, content) VALUES (?, ?)",
                            (rowid, content),
                        )
                        updated += 1

        pending = len(changed) - updated
        wrote = bool(updated or removed or not head or pending == 0)
        if wrote:
            with path.open("rb") as source:
                # A partial build is usable, and the next poll resumes with the remaining rows.
                s3.put_object(
                    Bucket=bucket,
                    Key=INDEX_KEY,
                    Body=source,
                    ContentType="application/vnd.sqlite3",
                    Metadata={} if pending else {"fingerprint": snapshot},
                )
    return {
        "indexed": len(desired) - pending,
        "pending": pending,
        "read_errors": read_errors,
        "wrote": wrote,
    }


def lookup(path: Path, query: str) -> dict[str, tuple[str, str]]:
    expression = _expression(query)
    if not expression:
        return {}
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro&immutable=1", uri=True)) as db:
        return {
            doc_id: (body_key, verified)
            for doc_id, body_key, verified in db.execute(
                "SELECT doc_id, body_key, verified_key FROM body_search "
                "JOIN records ON records.rowid = body_search.rowid WHERE body_search MATCH ?",
                (expression,),
            )
        }


def current_hit(item: dict, hit: tuple[str, str] | None) -> bool:
    return bool(
        hit and hit[0] == _body_key(item) and (not hit[1] or hit[1] == verified_analysis_key(item))
    )
