"""§7.8·§7.9 미구현·2차 자료 모델 카탈로그 시험 — 설계 문서 표와 글자 그대로 같아야 한다."""

from collections import Counter
from pathlib import Path

from module.regimes.catalog import load_unimplemented

SPEC = (
    Path(__file__).resolve().parents[2]
    / "docs/superpowers/specs/2026-11-27-regime-model-lab-design.md"
)
NI_KEYS = ("group", "name", "reason")
SO_KEYS = ("name", "institution", "rule", "source_type", "blocked")


def _table_rows(section: str, first_header: str) -> list[list[str]]:
    rows = []
    for line in section.splitlines():
        if not line.startswith("| ") or line.startswith((first_header, "|---")):
            continue
        rows.append(line.split("|")[1:-1])
    return [[c.strip(" ") for c in r] for r in rows]


def _spec_tables():
    t = SPEC.read_text(encoding="utf-8")
    s = t[t.index("### 7.8") : t.index("### 7.9")]
    u = t[t.index("### 7.9") : t.index("## 8.")]
    return _table_rows(s, "| 묶음"), _table_rows(u, "| 모델")


def test_catalog_counts_match_spec():
    cat = load_unimplemented()
    assert len(cat["not_implemented"]) == 41
    assert len(cat["secondary_only"]) == 5


def test_catalog_has_no_empty_reason():
    cat = load_unimplemented()
    for row in cat["not_implemented"]:
        assert row["group"].strip() and row["name"].strip() and row["reason"].strip()
    for row in cat["secondary_only"]:
        assert all(row[k].strip() for k in SO_KEYS)


def test_catalog_names_unique_within_group():
    cat = load_unimplemented()
    c = Counter((r["group"], r["name"]) for r in cat["not_implemented"])
    assert [k for k, n in c.items() if n > 1] == []
    c2 = Counter(r["name"] for r in cat["secondary_only"])
    assert [k for k, n in c2.items() if n > 1] == []


def test_catalog_equals_spec_tables_cell_for_cell():
    ni, so = _spec_tables()
    cat = load_unimplemented()
    assert [[r[k] for k in NI_KEYS] for r in cat["not_implemented"]] == ni
    assert [[r[k] for k in SO_KEYS] for r in cat["secondary_only"]] == so
    assert all(len(r) == 3 for r in ni) and all(len(r) == 5 for r in so)
