"""종목 비교 지표는 선택 기간 창의 값을 그 창의 이름으로만 내보낸다.

창보다 긴 기간의 수익률(1년·3개월·연초 이후)을 창 길이의 값으로 채우지 않는다.
"""

import json
from datetime import date

import numpy as np
import pandas as pd
import pytest

from app.routers import price

TODAY = date(2026, 12, 10)


class _FixedDate(date):
    @classmethod
    def today(cls):
        return cls(TODAY.year, TODAY.month, TODAY.day)


@pytest.fixture()
def compare(monkeypatch):
    """6년치 일간 가격(매 거래일 0.05% 상승) 한 종목 — 창 경계로 잘라 돌려준다."""
    idx = pd.bdate_range("2020-12-01", "2026-12-09")
    series = pd.Series(100.0 * 1.0005 ** np.arange(len(idx)), index=idx)
    monkeypatch.setattr(price, "date", _FixedDate)
    monkeypatch.setattr(
        price.datastore,
        "meta_df",
        lambda: pd.DataFrame(
            [{"meta_id": 1, "ticker": "AAA", "name": "에이", "sector": "IT", "iso_code": "US"}]
        ),
    )

    def read_price_data(iso_code, meta_ids, start_date, end_date):
        window = series.loc[pd.Timestamp(start_date) : pd.Timestamp(end_date)]
        return pd.DataFrame({"meta_id": 1, "trade_date": window.index, "adj_close": window.values})

    monkeypatch.setattr(price.datastore, "read_price_data", read_price_data)

    def run(period):
        out = price.get_compare_data(meta_ids="1", period=period)
        json.dumps(out)
        return out["stocks"][0]["metrics"]

    return run, series


def _ret(series, start):
    window = series.loc[pd.Timestamp(start) :]
    return window.iloc[-1] / window.iloc[0] - 1


def test_three_month_window_is_not_called_one_year(compare):
    run, series = compare
    m = run("3m")
    assert m["period_return"] == pytest.approx(_ret(series, "2026-09-11"))
    assert m["return_1y"] is None  # 3개월 창은 1년을 덮지 못한다
    assert m["ytd_return"] is None  # 창이 연초 이후에 시작한다
    assert m["return_3m"] == pytest.approx(m["period_return"])


def test_one_month_window_drops_three_month_return(compare):
    run, series = compare
    m = run("1m")
    assert m["period_return"] == pytest.approx(_ret(series, "2026-11-10"))
    assert m["return_3m"] is None
    assert m["return_1y"] is None


def test_long_window_keeps_true_one_year_and_ytd(compare):
    run, series = compare
    m = run("all")  # 최대 5년 창
    assert m["period_return"] == pytest.approx(_ret(series, "2021-12-11"))
    # 1년 수익률은 창 전체가 아니라 마지막 1년이다
    assert m["return_1y"] == pytest.approx(_ret(series, "2025-12-09"))
    assert m["return_1y"] < m["period_return"]
    assert m["ytd_return"] == pytest.approx(_ret(series, "2026-01-01"))
