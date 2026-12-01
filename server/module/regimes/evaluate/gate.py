"""누수 감사 관문: (모델, 버전)별 가장 최근 감사가 pass일 때만 수익형 수치를 계산한다."""

import json
import re
from dataclasses import dataclass
from datetime import date as _date
from pathlib import Path
from typing import Literal, Optional

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "audits" / "leak_audits.json"
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
VERDICTS = ("pass", "fail", "unverified")


@dataclass(frozen=True)
class AuditRecord:
    model_id: str
    model_version: str
    verdict: Literal["pass", "fail", "unverified"]
    audited_commit: str
    date: str  # ISO "YYYY-MM-DD"
    report: str


_FIELDS = tuple(AuditRecord.__dataclass_fields__)


def _parse(raw: object, index: int) -> AuditRecord:
    if not isinstance(raw, dict):
        raise ValueError(f"audit #{index}: object expected")
    for name in _FIELDS:
        if not isinstance(raw.get(name), str):
            raise ValueError(f"audit #{index}: field '{name}' missing or not a string")
    unknown = set(raw) - set(_FIELDS)
    if unknown:
        raise ValueError(f"audit #{index}: unknown fields {sorted(unknown)}")
    if raw["verdict"] not in VERDICTS:
        raise ValueError(f"audit #{index}: unknown verdict '{raw['verdict']}'")
    try:
        if not _ISO_DATE.fullmatch(raw["date"]):
            raise ValueError
        _date.fromisoformat(raw["date"])
    except ValueError:
        raise ValueError(f"audit #{index}: date '{raw['date']}' is not YYYY-MM-DD") from None
    return AuditRecord(**{name: raw[name] for name in _FIELDS})


def load_audits(path: Optional[Path] = None) -> list[AuditRecord]:
    path = DEFAULT_PATH if path is None else Path(path)
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ValueError(f"{path}: invalid JSON ({e})") from e
    if not isinstance(doc, dict) or not isinstance(doc.get("audits"), list):
        raise ValueError(f"{path}: top-level object with an 'audits' list expected")
    return [_parse(raw, i) for i, raw in enumerate(doc["audits"])]


def is_measured(model_id: str, model_version: str, audits: list[AuditRecord]) -> bool:
    """같은 (id, version)의 date가 가장 늦은 기록(동률이면 파일에서 뒤쪽)이 pass일 때만 True."""
    latest = None
    for a in audits:
        if a.model_id == model_id and a.model_version == model_version:
            if latest is None or _date.fromisoformat(a.date) >= _date.fromisoformat(latest.date):
                latest = a
    return latest is not None and latest.verdict == "pass"
