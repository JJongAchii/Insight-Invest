"""ADR-0040 경계 계약: 국면 산출물은 앱 안에만 둔다."""

import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]


def test_briefing_and_external_paths_do_not_read_regime_lab():
    for rel in ("scripts/send_briefing.py",):
        body = (ROOT / rel).read_text(encoding="utf-8")
        assert "module.regimes" not in body and "regimes/v1" not in body
