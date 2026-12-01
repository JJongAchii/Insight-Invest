"""설계 §7.8·§7.9의 미구현·2차 자료 모델 카탈로그 (읽기 전용 자료)."""

import json
from pathlib import Path

_PATH = Path(__file__).resolve().parent / "unimplemented.json"


def load_unimplemented() -> dict:
    """{"not_implemented": [...41], "secondary_only": [...5]} — 설계 문서 표 그대로."""
    return json.loads(_PATH.read_text(encoding="utf-8"))
