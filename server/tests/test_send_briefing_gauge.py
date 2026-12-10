"""텔레그램 브리핑의 위험 압력 줄 — 화면과 같은 구간·이름(module/regime.gauge_label)을 쓴다.

설계 2026-12-10 regime base rates §3.2.4: 같은 점수 62가 화면에서는 중립, 브리핑에서는 위험회피가 되던 불일치를 없앤다.
"""

import os
import sys

import pytest

from module import regime

_SCRIPTS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "scripts"))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

import send_briefing as sb  # noqa: E402

PHASE = {"phase": "Goldilocks", "growth_dir": "up", "inflation_dir": "down"}


@pytest.mark.parametrize(
    ("score", "line"),
    [
        (34.9, "위험 압력 35/100 낮음"),  # 반올림 전 점수로 가른다
        (55.9, "위험 압력 56/100 중립"),
        (62.0, "위험 압력 62/100 중립"),  # 예전 브리핑은 60 이상을 '위험회피'라 불렀다
        (65.0, "위험 압력 65/100 중립"),
        (65.1, "위험 압력 65/100 높음"),
    ],
)
def test_macro_line_uses_the_screen_bands_and_names(score, line, monkeypatch, tmp_path):
    monkeypatch.setenv("APP_DATA", str(tmp_path))  # 밸류에이션 줄은 파일이 없어 빠진다
    monkeypatch.setattr(regime, "current_phase", lambda: PHASE)
    monkeypatch.setattr(regime, "risk_gauge", lambda: {"score": score})

    def no_lake(*args, **kwargs):
        raise KeyError("UI fixture — 레이크를 읽지 않는다")

    monkeypatch.setattr(sb.qdata_api, "load_fred", no_lake)

    section = sb._section_macro()

    assert section == f"<b>매크로 · 레짐</b>\n국면 Goldilocks (성장↑ 물가↓) · {line}"
    assert line.rsplit(" ", 1)[1] == regime.gauge_label(score)
