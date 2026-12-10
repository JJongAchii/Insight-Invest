"""텔레그램 신호 섹션 — 과거 성적이 기준선 이하인 신호는 후보 목록 밖 '관찰만' 아래로."""

import os
import sys

import pandas as pd

_SCRIPTS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "scripts"))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

import send_briefing as sb  # noqa: E402


def test_signal_section_moves_groups_below_the_baseline_to_watch_only(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    (tmp_path / "insight").mkdir()
    pd.DataFrame(
        {
            "signal_type": ["bull_divergence", "frgn_streak10", "near_52w_high_hold"],
            "rank": [1, 1, 1],
            "name": ["매집A", "연속C", "고점F"],
            "hold_days": [None, None, 30],
            "streak": [3, 12, 11],
            "intensity_20d": [1.5, 0.8, 0.2],
        }
    ).to_parquet(tmp_path / "insight" / "spotlight.parquet", index=False)
    pd.DataFrame(
        [
            ["baseline", 20, 6_000_000, -1.80, 41.20],
            ["near_52w_high_hold", 20, 404_104, -1.36, 44.42],
            ["frgn_streak10", 20, 20_464, -1.54, 41.56],
            ["bull_divergence", 20, 74_562, -2.12, 40.54],
        ],
        columns=["signal_type", "horizon", "n_events", "median_excess", "hit_rate"],
    ).assign(calculation_version="kr_price_return_v2").to_parquet(
        tmp_path / "insight" / "signal_study.parquet", index=False
    )

    lines = sb._section_signals().split("\n")

    assert lines[0] == "<b>신호</b>"
    cut = lines.index("<i>관찰만 · 과거 성적이 기준선보다 낮은 신호</i>")
    candidates, watch_only = lines[1:cut], lines[cut + 1 :]
    assert candidates[0] == "52주 신고가 근접 유지: 고점F(30일째)"
    assert any(line.startswith("외인 연속 순매수 10일+: 연속C(12일)") for line in candidates)
    assert not any("매집" in line for line in candidates)
    assert watch_only == [
        "매집형 (주가↓·외인 매집): 매집A(강도 1.5%)",
        "  └ 과거 7.5만건 · 20일 뒤 기준선 대비 -0.3%p (승률 -0.7%p)",
    ]
