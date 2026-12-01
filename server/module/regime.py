"""매크로 레짐 v2 — 성장(OECD CLI) × 물가(CPI YoY) 4국면 + 리스크 게이지 + 한국 매크로.

데이터는 qdata 레이크(QDATA_LAKE)에서 읽는다. 순수 계산 모듈 — FastAPI 의존 없음.
원천 로드는 5분 단위 캐시로 warm Lambda에서도 새 발행분을 확인한다.
캐시된 원본 DataFrame/Series는 절대 in-place 수정하지 않는다.
"""

import time
from datetime import datetime
from functools import lru_cache
from zoneinfo import ZoneInfo

import pandas as pd
from qdata import api as qdata_api

PHASE_START = "1998-01"

# 국면 매핑: (growth_up, inflation_up) → phase
_PHASES = {
    (True, False): "Goldilocks",
    (True, True): "Reflation",
    (False, True): "Stagflation",
    (False, False): "Deflation",
}


# ── 캐시된 로드 ──────────────────────────────────────────────────────────────


@lru_cache(maxsize=4)
def _cli_for_bucket(country: str, _bucket: int) -> pd.Series:
    return qdata_api.load_oecd_cli(country)


def _cli(country: str = "USA") -> pd.Series:
    return _cli_for_bucket(country, int(time.time() // 300))


@lru_cache(maxsize=16)
def _fred_for_bucket(series: str, _bucket: int) -> pd.Series:
    return qdata_api.load_fred([series])[series]


def _fred(series: str) -> pd.Series:
    return _fred_for_bucket(series, int(time.time() // 300))


def _cpi() -> pd.Series:
    """CPIAUCSL 월간 — qdata FRED 단일 원천(1980~)."""
    return _fred("CPIAUCSL").dropna().sort_index()


@lru_cache(maxsize=1)
def _hyg_ief_for_bucket(_bucket: int) -> pd.DataFrame:
    from datastore import prices

    return prices.us_adj_close_wide(["HYG", "IEF"])


def _hyg_ief() -> pd.DataFrame:
    return _hyg_ief_for_bucket(int(time.time() // 300))


@lru_cache(maxsize=1)
def _ecos_for_bucket(_bucket: int) -> pd.DataFrame:
    return qdata_api.load_ecos(
        ["base_rate", "ktb_3y", "ktb_10y", "usdkrw", "cpi"], start="2010-01-01"
    )


def _ecos() -> pd.DataFrame:
    return _ecos_for_bucket(int(time.time() // 300))


# ── 4국면 (성장 × 물가) ──────────────────────────────────────────────────────


def phase_frame(cli: pd.Series, cpi: pd.Series) -> pd.DataFrame:
    """성장(CLI 3개월 변화) × 물가(CPI YoY 3개월 변화) 국면 — 참조월 기준, 시프트하지 않는다.

    컬럼: cli, cli_delta, cpi_yoy, cpi_yoy_delta, growth_up, inflation_up, phase.
    인덱스: 참조월 Period. 두 입력 모두 값과 변화율이 있는 달만 남긴다(dropna).
    변화·YoY는 위치 기준(diff(3)·pct_change(12))이라 빠진 달이 있으면 그만큼 어긋난다.
    """
    cli = cli.copy()
    cli.index = pd.PeriodIndex(cli.index, freq="M")
    cli_delta = cli.diff(3)

    cpi = cpi.set_axis(pd.PeriodIndex(cpi.index, freq="M"))
    cpi_yoy = cpi.pct_change(12) * 100
    cpi_yoy_delta = cpi_yoy.diff(3)

    df = pd.DataFrame(
        {
            "cli": cli,
            "cli_delta": cli_delta,
            "cpi_yoy": cpi_yoy,
            "cpi_yoy_delta": cpi_yoy_delta,
        }
    ).dropna()
    df["growth_up"] = df["cli_delta"] > 0
    df["inflation_up"] = df["cpi_yoy_delta"] > 0
    df["phase"] = [_PHASES[(g, i)] for g, i in zip(df["growth_up"], df["inflation_up"])]
    return df


def phase_history() -> pd.DataFrame:
    """월간 국면 히스토리 (1998-01~).

    컬럼: cli, cli_delta, cpi_yoy, cpi_yoy_delta, growth_up, inflation_up, phase.
    인덱스: 월간 Period. CLI·CPI 모두 참조월 다음 달 중순 발표라 phase_frame의
    참조월 인덱스를 1개월 앞으로 시프트해 '알려진 시점' 기준으로 정렬한다 (look-ahead 방지).
    2026-08 이전에는 CPI만 시차가 빠져 있어 국면이 실제 발표보다 2~6주 먼저
    바뀌어 보였다 — test_regime_lag가 회귀를 막는다.
    """
    df = phase_frame(_cli("USA"), _cpi())
    df.index = df.index + 1  # 발표 시차 1개월
    return df.loc[pd.Period(PHASE_START, freq="M") :]


def current_phase() -> dict:
    row = phase_history().iloc[-1]
    return {
        "phase": row["phase"],
        "growth_dir": "up" if row["growth_up"] else "down",
        "inflation_dir": "up" if row["inflation_up"] else "down",
        "as_of": str(row.name),
        "cli": float(row["cli"]),
        "cli_delta": float(row["cli_delta"]),
        "cpi_yoy": float(row["cpi_yoy"]),
        "cpi_yoy_delta": float(row["cpi_yoy_delta"]),
    }


# ── 리스크 게이지 ────────────────────────────────────────────────────────────


def _percentile(series: pd.Series, value: float) -> float:
    """value의 히스토리 내 백분위 (0~100) — 전체 히스토리 기준."""
    s = series.dropna()
    return float((s < value).mean() * 100)


def _hy_oas() -> pd.Series | None:
    """표시용 미국 HY OAS(BAMLH0A0HYM2). 원천이 없으면 None — 게이지는 HYG−IEF 상대수익으로 대신 표시한다."""
    try:
        return _fred("BAMLH0A0HYM2")
    except (KeyError, IndexError, FileNotFoundError):
        return None


def risk_gauge() -> dict:
    """리스크오프 게이지 0~100 (높을수록 위험회피). 4개 지표 동일가중.

    원천을 읽어 risk_gauge_from에 넘긴다(읽는 순서는 추출 전과 같다).
    """
    curve = _fred("T10Y2Y")
    hyg_ief = _hyg_ief()
    hy_oas = _hy_oas()
    vix = _fred("VIXCLS")
    unrate = _fred("UNRATE")
    return risk_gauge_from(curve, hyg_ief, vix, unrate, hy_oas)


def risk_gauge_from(
    curve: pd.Series,
    hyg_ief: pd.DataFrame,
    vix: pd.Series,
    unrate: pd.Series,
    hy_oas: pd.Series | None = None,
) -> dict:
    """원천을 받아 리스크오프 게이지를 계산한다 — 원천을 읽지 않는 순수 계산이고 risk_gauge()와 같은 dict다.

    curve: FRED T10Y2Y, hyg_ief: HYG·IEF 수정 종가(열 HYG·IEF), vix: FRED VIXCLS, unrate: FRED UNRATE,
    hy_oas: 표시용 FRED BAMLH0A0HYM2(None이거나 비면 HYG−IEF 상대수익으로 대신 표시하고 점수와는 무관하다).
    빈 값(NaN)은 각 입력에서 버린다. 국면 모델 랩의 재현 검증(E6 current_risk_gauge)이 같은 입력으로 부른다.
    """
    components = []

    # 1) 장단기 금리차 — 낮을수록(역전) 침체 신호
    curve = curve.dropna()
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
    px = hyg_ief.dropna()
    rel = (px["HYG"] / px["HYG"].shift(126) - 1) - (px["IEF"] / px["IEF"].shift(126) - 1)
    rel = rel.dropna()
    rel_latest = float(rel.iloc[-1])
    oas = None if hy_oas is None else hy_oas.dropna()
    if oas is not None and len(oas):
        hy_value = float(oas.iloc[-1])  # 표시용 OAS 레벨
        hy_as_of = oas.index.max().strftime("%Y-%m-%d")
    else:  # 원천이 없거나(_hy_oas) 비었다 — 추출 전 except (KeyError, IndexError, FileNotFoundError)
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
    vix = vix.dropna()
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
    unrate = unrate.dropna()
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


# ── 한국 매크로 ──────────────────────────────────────────────────────────────

_KR_NAMES = {
    "base_rate": "한은 기준금리 (%)",
    "ktb_3y": "국고채 3년 (%)",
    "ktb_10y": "국고채 10년 (%)",
    "usdkrw": "원/달러 환율",
    "cpi_yoy": "소비자물가 YoY (%)",
    "cli_kor": "OECD 경기선행지수 (한국)",
}


def _series_payload(s: pd.Series, date_fmt: str = "%Y-%m-%d") -> list[dict]:
    return [{"date": d.strftime(date_fmt), "value": float(v)} for d, v in s.items()]


def kr_macro() -> dict:
    """한국 매크로 대시보드 시계열 (2010~). 일간은 주간(금요일) 다운샘플."""
    ecos = _ecos()
    out = {}

    for key in ("base_rate", "ktb_3y", "ktb_10y", "usdkrw"):
        s = ecos[key].dropna().sort_index()
        weekly = s.resample("W-FRI").last().dropna()  # 페이로드 축소
        out[key] = {
            "name": _KR_NAMES[key],
            "data": _series_payload(weekly),
            "latest": float(s.iloc[-1]),
            "as_of": s.index[-1].strftime("%Y-%m-%d"),
            "frequency": "daily",
            "source": "ECOS",
        }

    # CPI: 월간 지수 → YoY %
    cpi = ecos["cpi"].dropna()
    cpi = cpi.set_axis(pd.PeriodIndex(cpi.index, freq="M"))
    cpi_yoy = (cpi.pct_change(12) * 100).dropna()
    cpi_yoy.index = cpi_yoy.index.to_timestamp()
    out["cpi_yoy"] = {
        "name": _KR_NAMES["cpi_yoy"],
        "data": _series_payload(cpi_yoy, "%Y-%m-%d"),
        "latest": float(cpi_yoy.iloc[-1]),
        "as_of": cpi_yoy.index[-1].strftime("%Y-%m"),
        "frequency": "monthly",
        "source": "ECOS",
    }

    cli = _cli("KOR").loc["2010-01-01":].dropna()
    out["cli_kor"] = {
        "name": _KR_NAMES["cli_kor"],
        "data": _series_payload(cli, "%Y-%m-%d"),
        "latest": float(cli.iloc[-1]),
        "as_of": cli.index[-1].strftime("%Y-%m"),
        "frequency": "monthly",
        "source": "OECD",
    }
    return out
