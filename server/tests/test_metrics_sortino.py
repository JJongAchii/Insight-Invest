"""소르티노 분모는 하방 편차다 — 기준 0 아래로 벗어난 몫만 벌점으로 삼는다."""

import numpy as np
import pandas as pd
import pytest

from module import metrics


def _prices(returns: list[float]) -> pd.DataFrame:
    return pd.DataFrame({"value": 100.0 * np.cumprod([1.0, *[1.0 + r for r in returns]])})


def test_sortino_divides_by_downside_deviation_hand_computed():
    # 일간 수익률 +10%, -10%, 0%, +10% (가격 100 → 110 → 99 → 99 → 108.9)
    prices = _prices([0.10, -0.10, 0.0, 0.10])
    assert prices["value"].iloc[-1] == pytest.approx(108.9)

    # 0 아래 몫: [0, -0.1, 0, 0] → 제곱 평균 0.01 / 4 = 0.0025 (0 이상인 날도 개수에 넣는다)
    # 연환산: 0.0025 × 252 = 0.63
    assert metrics.ann_semi_variances(prices)["value"] == pytest.approx(0.63)
    assert metrics.ann_semi_volatilies(prices)["value"] == pytest.approx(0.63**0.5)

    # 분자는 그대로 연수익(CAGR) — 가격 5개 = 5/252년
    cagr = 1.089 ** (252 / 5) - 1
    assert metrics.ann_returns(prices)["value"] == pytest.approx(cagr)
    assert metrics.sortino_ratios(prices)["value"] == pytest.approx(cagr / 0.63**0.5)


def test_sortino_denominator_ignores_upside_moves():
    # 손실일은 같고 상승폭만 다르다 — 하방 편차는 같아야 한다 (상방 반분산이면 달라진다)
    calm = _prices([0.01, -0.02, 0.01, -0.01])
    wild = _prices([0.08, -0.02, 0.12, -0.01])
    expected = (0.02**2 + 0.01**2) / 4 * 252
    assert metrics.ann_semi_variances(calm)["value"] == pytest.approx(expected)
    assert metrics.ann_semi_variances(wild)["value"] == pytest.approx(expected)


def test_sortino_falls_when_losses_deepen():
    # 같은 상승일에 손실만 깊어지면 소르티노는 내려간다
    shallow = _prices([0.03, -0.01, 0.03, -0.01, 0.02])
    deep = _prices([0.03, -0.03, 0.03, -0.03, 0.02])
    assert metrics.sortino_ratios(deep)["value"] < metrics.sortino_ratios(shallow)["value"]
