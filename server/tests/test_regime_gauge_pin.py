"""위험 압력 점수의 회귀 고정값 — 산식은 바꾸지 않는다(설계 2026-12-10 regime base rates §3.1·§7).

국면 모델 랩의 E6 재현(current_risk_gauge)과 텔레그램 브리핑이 risk_gauge()·risk_gauge_from()을 그대로 부른다. 화면 공개를
위해 키를 더해도 기존 키의 값은 이 고정값과 같아야 한다. 합성 원천은 난수 없이 식으로 만든다. 값은 키를 더하기 전
module/regime.py로 계산해 적었다.
"""

import numpy as np
import pandas as pd
import pytest

from module import regime

DAYS = pd.bdate_range("2014-01-01", "2020-12-31")
_I = np.arange(len(DAYS))
CURVE = pd.Series(np.round(1.0 + 0.8 * np.sin(_I / 50.0), 2), index=DAYS)
CURVE.iloc[::17] = np.nan  # FRED 일간처럼 쉬는 날은 빈 값
VIX = pd.Series(np.round(20 + 6 * np.sin(_I / 40.0), 2), index=DAYS)
OAS = pd.Series(np.round(4.0 + np.sin(_I / 60.0), 2), index=DAYS).loc[:"2020-12-24"]
WIDE = pd.DataFrame(
    {
        "HYG": 100 * (1 + 0.0002 * _I + 0.01 * np.sin(_I / 30.0)),
        "IEF": 100 * (1 + 0.0001 * _I),
    },
    index=DAYS,
)
MONTHS = pd.date_range("2000-01-01", "2020-11-01", freq="MS")
UNRATE = pd.Series(np.round(5.0 + np.sin(np.arange(len(MONTHS)) / 10.0), 1), index=MONTHS)

PINNED = {
    "score": 84.3477730966322,
    "as_of": "2020-11-01",
    "complete_as_of": "2020-11-01",
    "components": [
        {
            "name": "Yield curve (10Y-2Y)",
            "value": 0.26,
            "value_label": "10Y-2Y 금리차",
            "unit": "%p",
            "signal": "금리차의 역사적 백분위 (낮을수록 위험 점수 상승)",
            "signal_value": 0.26,
            "percentile": 12.332751599767306,
            "score": 87.6672484002327,
            "as_of": "2020-12-31",
            "weight": 0.25,
        },
        {
            "name": "High yield credit",
            "value": 3.12,
            "value_label": "미국 HY OAS 관측값",
            "unit": "%p",
            "signal": "HYG-IEF 126거래일 상대수익 (낮을수록 위험 점수 상승)",
            "signal_value": 0.00025871978683777996,
            "percentile": 27.278071722516167,
            "score": 72.72192827748384,
            "as_of": "2020-12-24",
            "weight": 0.25,
        },
        {
            "name": "VIX",
            "value": 25.97,
            "value_label": "VIX 지수",
            "unit": "pt",
            "signal": "VIX 역사적 백분위 (높을수록 위험 점수 상승)",
            "signal_value": 25.97,
            "percentile": 96.16858237547893,
            "score": 96.16858237547893,
            "as_of": "2020-12-31",
            "weight": 0.25,
        },
        {
            "name": "Unemployment momentum",
            "value": 0.8000000000000007,
            "value_label": "12개월 저점 대비 실업률 상승폭",
            "unit": "%p",
            "signal": "상승폭의 역사적 백분위 (높을수록 위험 점수 상승)",
            "signal_value": 0.8000000000000007,
            "percentile": 80.83333333333333,
            "score": 80.83333333333333,
            "as_of": "2020-11-01",
            "weight": 0.25,
        },
    ],
}


def _same(actual, expected):
    """숫자는 마지막 자리 반올림 차이만 허용하고, 문자열·날짜는 그대로 같아야 한다."""
    if isinstance(expected, float):
        assert actual == pytest.approx(expected, rel=1e-12, abs=1e-12)
    else:
        assert actual == expected


def _assert_pinned(out: dict) -> None:
    for key in ("score", "as_of", "complete_as_of"):
        _same(out[key], PINNED[key])
    assert len(out["components"]) == len(PINNED["components"])
    for got, want in zip(out["components"], PINNED["components"]):
        for key, value in want.items():  # 기존 키만 본다 — 더한 키는 이 고정값과 무관하다
            _same(got[key], value)


def test_risk_gauge_from_keeps_its_pinned_output():
    _assert_pinned(regime.risk_gauge_from(CURVE, WIDE, VIX, UNRATE, OAS))


def test_risk_gauge_reads_the_same_sources_and_keeps_its_pinned_output(monkeypatch):
    fred = {"T10Y2Y": CURVE, "VIXCLS": VIX, "UNRATE": UNRATE, "BAMLH0A0HYM2": OAS}
    monkeypatch.setattr(regime, "_fred", lambda series: fred[series])
    monkeypatch.setattr(regime, "_hyg_ief", lambda: WIDE)
    _assert_pinned(regime.risk_gauge())


@pytest.mark.parametrize("empty", ["curve", "vix", "unrate"])
def test_an_empty_input_still_raises_like_before(empty):
    # 입력 하나가 아예 비면 점수를 내지 않는다 — 함수는 예외로 멈춘다(라우터가 먼저 빈 입력을 걸러 낸다)
    inputs = {"curve": CURVE, "vix": VIX, "unrate": UNRATE}
    inputs[empty] = inputs[empty].iloc[:0]
    with pytest.raises(IndexError):
        regime.risk_gauge_from(inputs["curve"], WIDE, inputs["vix"], inputs["unrate"], OAS)
