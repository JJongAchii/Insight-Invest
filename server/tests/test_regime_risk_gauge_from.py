"""risk_gauge_from — risk_gauge()에서 원천 읽기를 뺀 순수 계산(동작 동일, R44).

참조 구현(_reference_risk_gauge)은 추출 전 module/regime.py(8462060)의 _percentile·risk_gauge를 그대로 옮긴 것이다 —
원천 _fred·_hyg_ief만 이 파일의 합성 자료를 읽는다. 같은 입력이면 risk_gauge()와 risk_gauge_from()이 참조 구현과
calculated_at(계산 시각)을 빼고 비트까지 같은 dict를 낸다.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pytest

from module import regime
from module.regimes.testing import synthetic_daily_prices, synthetic_monthly

# ---- 참조 구현: 추출 전 risk_gauge 그대로(원천만 합성 자료) -------------------------------------------

_SOURCES: dict = {}


def _fred(series: str) -> pd.Series:
    return _SOURCES["fred"](series)


def _hyg_ief() -> pd.DataFrame:
    return _SOURCES["hyg_ief"]


def _percentile(series: pd.Series, value: float) -> float:
    """value의 히스토리 내 백분위 (0~100) — 전체 히스토리 기준."""
    s = series.dropna()
    return float((s < value).mean() * 100)


def _reference_risk_gauge() -> dict:
    """리스크오프 게이지 0~100 (높을수록 위험회피). 4개 지표 동일가중."""
    components = []

    # 1) 장단기 금리차 — 낮을수록(역전) 침체 신호
    curve = _fred("T10Y2Y").dropna()
    level = float(curve.iloc[-1])
    components.append(
        {
            "name": "Yield curve (10Y-2Y)",
            "value": level,
            "value_label": "10Y-2Y 금리차",
            "unit": "%p",
            "signal": "금리차의 역사적 백분위 (낮을수록 위험 점수 상승)",
            "signal_value": level,
            "percentile": _percentile(curve, level),
            "score": 100 - _percentile(curve, level),
            "as_of": curve.index.max().strftime("%Y-%m-%d"),
        }
    )

    # 2) 하이일드 상대강도 (HYG−IEF 126일 상대수익) — 낮을수록 크레딧 스트레스
    px = _hyg_ief().dropna()
    rel = (px["HYG"] / px["HYG"].shift(126) - 1) - (px["IEF"] / px["IEF"].shift(126) - 1)
    rel = rel.dropna()
    rel_latest = float(rel.iloc[-1])
    try:
        oas = _fred("BAMLH0A0HYM2").dropna()
        hy_value = float(oas.iloc[-1])  # 표시용 OAS 레벨
        hy_as_of = oas.index.max().strftime("%Y-%m-%d")
    except (KeyError, IndexError, FileNotFoundError):
        hy_value = rel_latest
        hy_as_of = rel.index.max().strftime("%Y-%m-%d")
    components.append(
        {
            "name": "High yield credit",
            "value": hy_value,
            "value_label": "미국 HY OAS 관측값",
            "unit": "%p",
            "signal": "HYG-IEF 126거래일 상대수익 (낮을수록 위험 점수 상승)",
            "signal_value": rel_latest,
            "percentile": _percentile(rel, rel_latest),
            "score": 100 - _percentile(rel, rel_latest),
            "as_of": min(pd.Timestamp(hy_as_of), rel.index.max()).strftime("%Y-%m-%d"),
        }
    )

    # 3) VIX — 높을수록 위험
    vix = _fred("VIXCLS").dropna()
    vix_latest = float(vix.iloc[-1])
    components.append(
        {
            "name": "VIX",
            "value": vix_latest,
            "value_label": "VIX 지수",
            "unit": "pt",
            "signal": "VIX 역사적 백분위 (높을수록 위험 점수 상승)",
            "signal_value": vix_latest,
            "percentile": _percentile(vix, vix_latest),
            "score": _percentile(vix, vix_latest),
            "as_of": vix.index.max().strftime("%Y-%m-%d"),
        }
    )

    # 4) 실업률 모멘텀 — 최근 12개월 저점 대비 상승폭 (Sahm 룰 근사)
    unrate = _fred("UNRATE").dropna()
    gap = unrate - unrate.rolling(12, min_periods=12).min()
    gap = gap.dropna()
    gap_latest = float(gap.iloc[-1])
    components.append(
        {
            "name": "Unemployment momentum",
            "value": gap_latest,
            "value_label": "12개월 저점 대비 실업률 상승폭",
            "unit": "%p",
            "signal": "상승폭의 역사적 백분위 (높을수록 위험 점수 상승)",
            "signal_value": gap_latest,
            "percentile": _percentile(gap, gap_latest),
            "score": _percentile(gap, gap_latest),
            "as_of": gap.index.max().strftime("%Y-%m-%d"),
        }
    )

    for c in components:
        c["weight"] = 0.25
    score = sum(c["score"] * c["weight"] for c in components)
    # 전체 점수는 가장 느린 구성요소까지만 완전히 관측된 것으로 표시한다. 최신
    # 일간 지표의 날짜(max)를 쓰면 월간 실업률이 오래됐다는 사실이 가려진다.
    as_of = min(pd.Timestamp(c["as_of"]) for c in components).strftime("%Y-%m-%d")
    return {
        "score": score,
        "as_of": as_of,
        "complete_as_of": as_of,
        "calculated_at": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(),
        "components": components,
    }


# ---- 합성 원천 ---------------------------------------------------------------------------------------

DAYS = pd.bdate_range("2005-01-03", "2012-12-31")


def _walk(seed: int, start: float, step: float) -> pd.Series:
    rng = np.random.default_rng(seed)
    return pd.Series(start + np.cumsum(step * rng.standard_normal(len(DAYS))), index=DAYS)


def _holidays(series: pd.Series, every: int) -> pd.Series:
    """FRED 일간처럼 쉬는 날을 빈 값(NaN)으로 둔다 — 화면은 dropna로 버린다."""
    out = series.copy()
    out.iloc[::every] = np.nan
    return out


# 금리차·VIX·OAS는 소수 둘째 자리, 실업률은 첫째 자리라 같은 값(동률)이 많다. HYG는 IEF보다 늦게(2007-04)
# 시작하고 IEF는 이틀이 빠져 두 종가가 다 있는 날만 상대수익이 된다. OAS는 다른 원천보다 먼저 끝난다
CURVE = _holidays(_walk(81, 1.0, 0.03).round(2), every=23)
VIX = _holidays(_walk(82, 20.0, 0.5).clip(lower=9.0).round(2), every=29)
# 금리차·VIX는 마지막 날도 빈 값(휴일)이다 — 화면은 빈 값을 버리고 그 앞 관측을 현재값으로 쓴다
CURVE.iloc[-1] = VIX.iloc[-1] = np.nan
OAS = _holidays(_walk(83, 4.0, 0.05).clip(lower=2.0).round(2), every=31).loc[:"2012-06-29"]
WIDE = pd.DataFrame(
    {
        "HYG": synthetic_daily_prices("2007-04-11", "2012-12-31", seed=84),
        "IEF": synthetic_daily_prices(
            "2005-01-03", "2012-12-31", seed=85, drift=0.0001, vol=0.004, crash=None
        ).drop(DAYS[[1000, 1500]]),
    }
)
UNRATE = synthetic_monthly("2003-01-01", "2012-11-01", seed=86, level=5.0, vol=0.15).round(1)


def _loader(oas: str):
    """FRED 원천 — oas: present(값 있음)·missing(KeyError)·empty(빈 계열)·file_missing(파일 없음)."""
    fred = {"T10Y2Y": CURVE, "VIXCLS": VIX, "UNRATE": UNRATE}
    if oas == "present":
        fred["BAMLH0A0HYM2"] = OAS
    elif oas == "empty":
        fred["BAMLH0A0HYM2"] = OAS.iloc[:0]

    def load(series: str) -> pd.Series:
        if series == "BAMLH0A0HYM2" and oas == "file_missing":
            raise FileNotFoundError(series)
        return fred[series]

    return load


def _without_clock(out: dict) -> dict:
    return {key: value for key, value in out.items() if key != "calculated_at"}


def _reference_keys(out: dict, reference: dict) -> dict:
    """참조 구현이 내는 키만 남긴다 — 화면 공개용으로 더한 키(설계 2026-12-10 regime base rates §3.5)는 빼고, 기존 키가
    비트까지 같은지 본다."""
    assert len(out["components"]) == len(reference["components"])
    kept = {key: out[key] for key in reference if key != "calculated_at"}
    kept["components"] = [
        {key: got[key] for key in ref} for got, ref in zip(out["components"], reference["components"])
    ]
    return kept


@pytest.mark.parametrize("oas", ["present", "missing", "empty", "file_missing"])
def test_risk_gauge_and_pure_function_match_the_reference(oas, monkeypatch):
    load = _loader(oas)
    monkeypatch.setitem(_SOURCES, "fred", load)
    monkeypatch.setitem(_SOURCES, "hyg_ief", WIDE)
    reference = _reference_risk_gauge()

    monkeypatch.setattr(regime, "_fred", load)
    monkeypatch.setattr(regime, "_hyg_ief", lambda: WIDE)
    loaded = regime.risk_gauge()
    hy_oas = {"present": OAS, "empty": OAS.iloc[:0]}.get(oas)
    pure = regime.risk_gauge_from(CURVE, WIDE, VIX, UNRATE, hy_oas)

    assert _reference_keys(loaded, reference) == _without_clock(reference)
    assert _reference_keys(pure, reference) == _without_clock(reference)
    # OAS가 있으면 표시값·기준일이 OAS를 따르고, 없거나 비면 HYG−IEF 상대수익으로 대신 표시한다
    credit = pure["components"][1]
    if oas == "present":
        assert credit["value"] == OAS.dropna().iloc[-1]
        assert credit["as_of"] == f"{OAS.dropna().index[-1]:%Y-%m-%d}" < "2012-07-01"
    else:
        assert credit["value"] == credit["signal_value"]
    for out in (loaded, pure):
        stamp = datetime.fromisoformat(out["calculated_at"])
        assert stamp.utcoffset().total_seconds() == 9 * 3600


def test_risk_gauge_from_reads_no_source(monkeypatch):
    # 순수 계산은 원천(_fred·_hyg_ief)을 부르지 않는다 — 국면 모델 평가가 같은 입력으로 부른다(R44)
    def forbidden(*args, **kwargs):
        raise AssertionError("risk_gauge_from은 원천을 읽지 않는다")

    monkeypatch.setattr(regime, "_fred", forbidden)
    monkeypatch.setattr(regime, "_hyg_ief", forbidden)
    out = regime.risk_gauge_from(CURVE, WIDE, VIX, UNRATE)
    assert 0.0 <= out["score"] <= 100.0
    assert [c["weight"] for c in out["components"]] == [0.25] * 4
