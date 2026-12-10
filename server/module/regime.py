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

# 점수 구간 경계. 35 미만 낮음, 35 이상 65 이하 중립, 65 초과 높음(반올림 전 점수로 가른다). 화면 API(/regime/gauge)와
# 텔레그램 브리핑이 이 한 곳을 함께 쓴다. 국면 모델 랩 insight_gauge의 구간(35·65)과 같다.
GAUGE_BANDS = (35, 65)

# 입력 지연 규칙(설계 2026-12-10 regime base rates §3.4). 지연이어도 점수는 마지막 관측값으로 계산하고, 표시만 한다.
_DAILY_STALE_DAYS = 7  # 일간 입력: 기준일이 계산일(KST)보다 7일 넘게 이전이면 지연
_MONTHLY_STALE_MONTHS = 3  # 월간 입력: 참조월이 이번 달보다 석 달 이상 이전이면 지연(12월에 9월분이 최신이면 지연)

# risk_gauge_from과 같은 창 — 이 수보다 관측이 적으면 그 입력의 점수 신호가 하나도 나오지 않는다(gauge_missing).
_HY_WINDOW = 126
_UNRATE_WINDOW = 12


def gauge_label(score: float) -> str:
    """위험 압력 점수의 구간 이름 — '낮음'(35 미만)·'중립'(35~65, 경계 포함)·'높음'(65 초과)."""
    low, high = GAUGE_BANDS
    if score < low:
        return "낮음"
    if score <= high:
        return "중립"
    return "높음"


def _percentile(series: pd.Series, value: float) -> float:
    """value의 히스토리 내 백분위 (0~100) — 전체 히스토리 기준."""
    s = series.dropna()
    return float((s < value).mean() * 100)


def _history(series: pd.Series, value: float) -> dict:
    """백분위를 낸 비교 이력의 공개 키 — 첫 관측일·관측 수·지금 값과 같은 관측 수(동률은 '지금보다 낮음'에 세지 않는다)."""
    s = series.dropna()
    return {
        "history_start": s.index.min().strftime("%Y-%m-%d"),
        "n_obs": int(len(s)),
        "n_equal": int((s == value).sum()),
    }


def _staleness(as_of: str, cadence: str, now: datetime) -> tuple[bool, int]:
    """(지연 여부, 나이). 나이는 일간이면 기준일부터 계산일(KST)까지의 날 수, 월간이면 참조월부터 이번 달까지의 개월 수다."""
    day = pd.Timestamp(as_of)
    today = pd.Timestamp(now.astimezone(ZoneInfo("Asia/Seoul")).date())
    if cadence == "monthly":
        age = (today.to_period("M") - day.to_period("M")).n
        return age >= _MONTHLY_STALE_MONTHS, age
    age = (today - day.normalize()).days
    return age > _DAILY_STALE_DAYS, age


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


def _absent_as_empty(read, empty):
    """원천이 레이크에 아예 없으면(KeyError·FileNotFoundError) 빈 값으로 둔다. 연결 오류 같은 다른 예외는 그대로 올린다."""
    try:
        return read()
    except (KeyError, FileNotFoundError):
        return empty


def gauge_inputs() -> dict:
    """위험 압력 점수의 원천 다섯 개 — risk_gauge_from의 인자 이름으로. 읽는 순서는 risk_gauge()와 같다.

    화면 API가 쓴다: 값이 아예 없는 입력을 gauge_missing으로 먼저 걸러 '점수 없음'으로 답한 뒤 risk_gauge_from을 부른다.
    risk_gauge()는 그대로 두어 브리핑·국면 모델 랩이 보는 동작과 예외가 바뀌지 않는다.
    """
    curve = _absent_as_empty(lambda: _fred("T10Y2Y"), pd.Series(dtype="float64"))
    hyg_ief = _absent_as_empty(_hyg_ief, pd.DataFrame())
    hy_oas = _hy_oas()
    vix = _absent_as_empty(lambda: _fred("VIXCLS"), pd.Series(dtype="float64"))
    unrate = _absent_as_empty(lambda: _fred("UNRATE"), pd.Series(dtype="float64"))
    return {"curve": curve, "hyg_ief": hyg_ief, "vix": vix, "unrate": unrate, "hy_oas": hy_oas}


def gauge_missing(
    curve: pd.Series,
    hyg_ief: pd.DataFrame,
    vix: pd.Series,
    unrate: pd.Series,
    hy_oas: pd.Series | None = None,
) -> list[str]:
    """점수 신호가 하나도 나오지 않는 입력의 key(risk_gauge_from의 components 순서).

    risk_gauge_from과 같은 기준이다: 빈 값(NaN)을 버린 뒤 금리차·VIX는 관측이 없을 때, HY는 HYG·IEF가 함께 있는 날이
    126일 이하일 때(126거래일 상대수익이 없다), 실업률은 관측이 12개월 미만일 때(12개월 최저가 없다). 표시용 HY OAS는
    점수와 무관해 보지 않는다.
    """
    missing = []
    if curve.dropna().empty:
        missing.append("yield_curve")
    if not {"HYG", "IEF"} <= set(hyg_ief.columns) or len(hyg_ief.dropna()) <= _HY_WINDOW:
        missing.append("hy_credit")
    if vix.dropna().empty:
        missing.append("vix")
    if len(unrate.dropna()) < _UNRATE_WINDOW:
        missing.append("unemployment")
    return missing


def gauge_unavailable(missing: list[str]) -> dict:
    """입력이 아예 없어 점수를 내지 않을 때의 응답 — 오류가 아니라 빈 상태다(화면이 이유를 쓴다)."""
    return {
        "score": None,
        "label": None,
        "bands": list(GAUGE_BANDS),
        "missing": list(missing),
        "stale_count": 0,
        "as_of": None,
        "complete_as_of": None,
        "calculated_at": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(),
        "components": [],
    }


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

    공개 키(설계 2026-12-10 regime base rates §3.5)는 더하기만 했다 — 점수와 기존 키는 그대로다(test_regime_gauge_pin).
    최상위: label·bands·missing([])·stale_count. 입력마다: key·cadence·signal_unit('pct' 비율·'%p'·'pt')·history_start·
    n_obs·n_equal·contribution(score × weight)·stale·stale_by(지연일 때 나이 — 일간은 날 수, 월간은 개월 수, 아니면 None).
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
            "key": "yield_curve",
            "cadence": "daily",
            "signal_unit": "%p",
            **_history(curve, level),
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
            "key": "hy_credit",
            "cadence": "daily",
            "signal_unit": "pct",  # 상대수익 비율(−0.003 = −0.3%)
            **_history(rel, rel_latest),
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
            "key": "vix",
            "cadence": "daily",
            "signal_unit": "pt",
            **_history(vix, vix_latest),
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
            "key": "unemployment",
            "cadence": "monthly",
            "signal_unit": "%p",
            **_history(gap, gap_latest),
        }
    )

    for c in components:
        c["weight"] = 0.25
    score = sum(c["score"] * c["weight"] for c in components)
    # 전체 점수는 가장 느린 구성요소까지만 완전히 관측된 것으로 표시한다. 최신
    # 일간 지표의 날짜(max)를 쓰면 월간 실업률이 오래됐다는 사실이 가려진다.
    as_of = min(pd.Timestamp(c["as_of"]) for c in components).strftime("%Y-%m-%d")
    now = datetime.now(ZoneInfo("Asia/Seoul"))
    # 공개용 키(설계 2026-12-10 regime base rates §3.5) — 위의 점수 계산과 기존 키는 건드리지 않고 더하기만 한다.
    for c in components:
        c["contribution"] = c["score"] * c["weight"]
        stale, age = _staleness(c["as_of"], c["cadence"], now)
        c["stale"] = stale
        c["stale_by"] = age if stale else None
    return {
        "score": score,
        "as_of": as_of,
        "complete_as_of": as_of,
        "calculated_at": now.isoformat(),
        "components": components,
        "label": gauge_label(score),
        "bands": list(GAUGE_BANDS),
        "missing": [],
        "stale_count": sum(1 for c in components if c["stale"]),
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
