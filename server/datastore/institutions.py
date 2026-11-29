"""Institutions library projection and the single-user read/saved state (ADR-0038).

The poller writes `institutions/documents.json`, `institutions/status.json` and
`institutions/text/{sha256}.json` under APP_DATA; the API reads them here and keeps the user's
read/saved marks in one parquet object outside the poller's prefix.
"""

import logging
from datetime import datetime, timezone

import pandas as pd
import pyarrow as pa

from datastore import storage

DOCUMENTS_FILE = ("institutions", "documents.json")
STATUS_FILE = ("institutions", "status.json")
STATE_FILE = "institutions_read_state.parquet"
STATE_COLUMNS = ["doc_id", "read_at", "saved_at"]

logger = logging.getLogger(__name__)


def empty_documents() -> dict:
    return {"schema_version": 1, "generated_at": None, "documents": []}


def load_documents() -> dict:
    if not storage.exists(*DOCUMENTS_FILE):
        return empty_documents()
    payload = storage.read_json(*DOCUMENTS_FILE)
    if payload.get("schema_version") != 1 or not isinstance(payload.get("documents"), list):
        raise ValueError("institutions/documents.json schema가 유효하지 않다")
    return payload


def load_status() -> dict | None:
    return storage.read_json(*STATUS_FILE) if storage.exists(*STATUS_FILE) else None


def load_text(sha256: str) -> dict | None:
    parts = ("institutions", "text", f"{sha256}.json")
    return storage.read_json(*parts) if storage.exists(*parts) else None


def _state_frame(*, for_write: bool = False) -> pd.DataFrame:
    if not storage.exists(STATE_FILE):
        return pd.DataFrame(columns=STATE_COLUMNS)
    try:
        frame = storage.read_parquet(STATE_FILE)
    # A damaged file must not take the library down; the next write replaces it.
    except pa.ArrowInvalid:
        logger.warning("institutions read state is not parquet, starting empty")
        return pd.DataFrame(columns=STATE_COLUMNS)
    # Anything else (timeout, throttling) may be transient: reads show no marks, but a write
    # must fail rather than replace the user's marks with an empty file.
    except Exception as exc:
        if for_write:
            raise
        logger.warning("institutions read state unreadable: %s", type(exc).__name__)
        return pd.DataFrame(columns=STATE_COLUMNS)
    for column in STATE_COLUMNS:
        if column not in frame.columns:
            frame[column] = None
    return frame[STATE_COLUMNS].drop_duplicates(subset="doc_id", keep="last")


def doc_states() -> dict[str, dict[str, bool]]:
    return {
        str(row.doc_id): {
            "read": bool(pd.notna(row.read_at)),
            "saved": bool(pd.notna(row.saved_at)),
        }
        for row in _state_frame().itertuples(index=False)
    }


def _set(doc_id: str, *, column: str, enabled: bool) -> dict[str, bool]:
    frame = _state_frame(for_write=True)
    current = frame.loc[frame["doc_id"] == doc_id]
    row = (
        current.iloc[-1].to_dict()
        if not current.empty
        else {"doc_id": doc_id, "read_at": None, "saved_at": None}
    )
    row[column] = datetime.now(timezone.utc) if enabled else None
    rows = frame.loc[frame["doc_id"] != doc_id].to_dict("records") + [row]
    out = pd.DataFrame(rows, columns=STATE_COLUMNS)
    active = out.loc[out["read_at"].notna() | out["saved_at"].notna()].copy()
    for name in ("read_at", "saved_at"):
        active[name] = pd.to_datetime(active[name], utc=True, errors="coerce")
    storage.write_parquet(active.reindex(columns=STATE_COLUMNS), STATE_FILE)
    return {"read": bool(pd.notna(row["read_at"])), "saved": bool(pd.notna(row["saved_at"]))}


def set_read(doc_id: str, *, read: bool) -> dict[str, bool]:
    return _set(doc_id, column="read_at", enabled=read)


def set_saved(doc_id: str, *, saved: bool) -> dict[str, bool]:
    return _set(doc_id, column="saved_at", enabled=saved)
