"""벤치마크 지수/NAV 시계열.

- "SPY": 앱 us_prices.parquet 수정종가(총수익 계열, datastore.prices 경유)
- "KOSPI"/"KOSDAQ": qdata 레이크 KRX 지수 종가
- "60_40": SPY 60 / IEF 40 고정비중을 엔진(월간 리밸, 비용 0)으로 돌린 NAV
"""

import logging
from datetime import date

import pandas as pd
from qdata import api as qdata_api

from datastore import fx, prices

logger = logging.getLogger(__name__)

BENCHMARKS = ("SPY", "KOSPI", "KOSDAQ", "60_40")
_KRX_CODE = {"KOSPI": "1001", "KOSDAQ": "2001"}
_CURRENCY = {"SPY": "USD", "60_40": "USD", "KOSPI": "KRW", "KOSDAQ": "KRW"}


def _fmt(d) -> str | None:
    return str(d) if d is not None else None


def benchmark_nav(name: str, start_date=None, end_date=None, currency=None) -> pd.Series:
    """벤치마크의 일별 가격/NAV 시계열 (datetime 인덱스). currency 를 주면 그 통화로 바꾼다.

    Raises:
        ValueError: 알 수 없는 벤치마크 이름
    """
    series = _native(name, start_date, end_date)
    return series if currency is None else fx.convert(series, _CURRENCY[name], currency)


def _native(name: str, start_date, end_date) -> pd.Series:
    """제 통화 그대로의 벤치마크."""
    start, end = _fmt(start_date), _fmt(end_date)

    if name == "SPY":
        wide = prices.us_adj_close_wide(["SPY"], start_date=start, end_date=end)
        s = wide["SPY"].dropna() if not wide.empty else pd.Series(dtype=float)
        s.name = name
        return s

    if name in ("KOSPI", "KOSDAQ"):
        # 옛 load_krx_index 는 2016년부터뿐이라 그 전에 시작한 전략과 기간이 어긋난다
        df = qdata_api.load_krx_index_prices(start=start, end=end, codes=[_KRX_CODE[name]])
        s = df.set_index("date")["close"].sort_index().dropna()
        s.index = pd.to_datetime(s.index)
        s.name = name
        return s

    if name == "60_40":
        # Lazy import — datastore는 module 하위 패키지를 기본적으로 참조하지 않는다
        from module.strategy import FixedWeight
        from module.util import calculate_nav

        price = prices.us_adj_close_wide(["SPY", "IEF"], start_date=start, end_date=end).dropna()
        weight = FixedWeight({"SPY": 0.6, "IEF": 0.4}).simulate(price=price, freq="M")
        _, nav = calculate_nav(weight=weight, price=price, cost_bps=0.0)
        s = nav["value"]
        s.name = name
        return s

    raise ValueError(f"unknown benchmark: {name} (expected one of {BENCHMARKS})")
