"""환율 — qdata ECOS 미러의 USDKRW 시계열과 원화 환산 헬퍼."""

from functools import lru_cache

import pandas as pd
from qdata import api as qdata_api


@lru_cache(maxsize=1)
def usdkrw() -> pd.Series:
    """USDKRW 일별 환율 (datetime 인덱스). 프로세스 수명 동안 캐시."""
    s = qdata_api.load_ecos("usdkrw")["usdkrw"].dropna()
    s.index = pd.to_datetime(s.index)
    return s.sort_index()


def _rate(index: pd.DatetimeIndex) -> pd.Series:
    """날짜마다 그날까지 나온 마지막 환율. 환율이 시작되기 전 날짜는 첫 환율을 쓴다."""
    return usdkrw().reindex(index, method="ffill").bfill()


def to_krw(price_df: pd.DataFrame, tickers_iso: dict[str, str]) -> pd.DataFrame:
    """US 티커 컬럼을 원화 환산한다 (KR 컬럼은 그대로)."""
    rate = _rate(price_df.index)
    out = price_df.copy()
    for col in out.columns:
        if tickers_iso.get(col) == "US":
            out[col] = out[col] * rate
    return out


def convert(series: pd.Series, source: str, target: str) -> pd.Series:
    """시계열을 다른 통화로 ("USD"·"KRW"). 같은 통화면 그대로."""
    if source == target:
        return series
    rate = _rate(series.index)
    return (series * rate if target == "KRW" else series / rate).rename(series.name)
