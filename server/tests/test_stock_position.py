"""종목 위치 카드·종목 수급 열 — module/stock_position, build_stock_position, GET /insight/stock-position (합성 데이터).

스펙: docs/superpowers/specs/2026-12-11-index-stock-position-design.md §2, §3, §8.
"""

import json
import os
import sys

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers import insight, overview
from datastore import storage
from module import stock_position as sp

_SCRIPTS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "scripts"))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

import build_insights as bi  # noqa: E402

AS_OF = pd.Timestamp("2026-12-17")
MISSING_FLOW_DAY = pd.Timestamp("2026-12-03")  # 정규장 스냅샷이 없어 수급이 통째로 빈 거래일


def _ts(day) -> pd.Timestamp:
    return pd.Timestamp(day)


def _points(pairs) -> pd.Series:
    """[(날짜, 값)] → 날짜순 Series."""
    return pd.Series(
        [v for _, v in pairs], index=pd.to_datetime([d for d, _ in pairs]), dtype=float
    )


# ---------------------------------------------------------------- 문장 속 숫자 (화면과 같은 글자)


def test_numbers_round_half_up_like_the_screen():
    assert sp.fixed(11.25, 1) == "11.3"  # 파이썬 round()는 11.2
    assert sp.fixed(0.125, 2) == "0.13"
    assert sp.fixed(1.005, 2) == "1.00"  # 이진 근삿값이 1.00499…라 화면 Intl도 1.00이다
    assert sp.fixed(7561.04, 1) == "7,561.0"
    assert sp._half_up(124.5, 0) == 125 and sp._half_up(11.25, 1) == 11.3
    assert sp._price(54321.5) == 54322 and sp._price(87.25) == 87.3


def test_signed_percent_uses_the_true_minus_and_no_sign_on_zero():
    assert sp.signed_pct(-0.1234) == "−12.3%"
    assert sp.signed_pct(0.0505) == "+5.1%"
    assert sp.signed_pct(-0.0004) == "0.0%"
    assert "-" not in sp.signed_pct(-0.5)


@pytest.mark.parametrize(
    "pctile, words",
    [
        (4.0, "하위 4%"),
        (0.2, "하위 1%"),
        (82.0, "상위 18%"),
        (99.9, "상위 1%"),
        (50.0, "중간"),
        (49.5, "하위 50%"),
    ],
)
def test_percentile_words_match_the_screen(pctile, words):
    assert sp.percentile_words(pctile) == words


# ---------------------------------------------------------------- 종목 구분


@pytest.mark.parametrize(
    "ticker, name, kind",
    [
        ("005930", "삼성전자", "common"),
        ("005935", "삼성전자우", "preferred"),
        ("0009K0", "에임드바이오", "common"),
        ("123450", "하나29호스팩", "spac"),
        ("0205H0", "에스케이증권제14호기업인수목적", "spac"),  # '스팩'이 없는 스팩 이름
        ("028050", "스펙트라", "common"),
        ("000020", None, "common"),
    ],
)
def test_kind_of(ticker, name, kind):
    assert sp.kind_of(ticker, name) == kind


def test_spac_end_is_the_first_snapshot_after_the_last_spac_name():
    sectors = pd.DataFrame(
        [
            ("2019-02-01", "000030", "가나스팩3호"),
            ("2019-03-04", "000030", "가나스팩3호"),
            ("2019-04-01", "000030", "마바산업"),
            ("2019-05-02", "000030", "마바산업"),
            ("2026-11-02", "000070", "에스케이증권제9호기업인수목적"),
            ("2026-12-01", "000070", "에스케이증권제9호기업인수목적"),
            ("2026-12-01", "000040", "사아스팩5호"),
            ("2026-12-01", "028050", "스펙트라"),
        ],
        columns=["date", "ticker", "name"],
    )
    names = {
        "000030": "마바산업",
        "000070": "하파로봇",
        "000040": "사아스팩5호",
        "028050": "스펙트라",
    }

    ends = sp.spac_ends(sectors, names, AS_OF)

    # 합병 뒤 첫 스냅샷, 마지막 스냅샷 뒤에 합병했으면 기준일, 지금도 스팩이면 없음, 비슷한 이름은 그대로
    assert ends == {"000030": _ts("2019-04-01"), "000070": AS_OF}


# ---------------------------------------------------------------- 주가 위치


def test_price_window_is_ten_years_and_counts_ties():
    adj = _points(
        [
            ("2015-01-02", 999_000),  # 10년 창 밖 — 위치·고점 어디에도 안 들어간다
            ("2017-01-02", 10_000),
            ("2018-01-02", 20_000),
            ("2019-01-02", 20_000),
            ("2020-01-02", 30_000),
            ("2026-12-17", 20_000),
        ]
    )

    stats = sp.price_stats(adj, 20_000, "2015-01-02", AS_OF)

    assert stats["basis"] == "ten_years" and not stats["short"]
    assert stats["window_start"] == _ts("2017-01-02") and stats["sessions"] == 5
    assert stats["years"] == 10.0
    assert stats["pctile"] == 80.0  # 10,000·20,000·20,000·20,000(오늘) / 5일 — 같은 값도 센다
    assert stats["median"] == 20_000 and stats["p05"] == 12_000
    assert stats["high"] == 30_000 and stats["high_date"] == _ts("2020-01-02")
    assert stats["from_high"] == round(20_000 / 30_000 - 1, 6)
    # 1년 전 = 2025-12-17 이하의 마지막 거래일(여기서는 2020-01-02)
    assert stats["year_ago_date"] == _ts("2020-01-02") and stats["chg_1y"] == -0.333333
    assert stats["range52"] is None  # 52주 안에 오늘 하루뿐이라 범위가 없다
    assert stats["close"] == 20_000


def test_median_rounds_half_up_in_won():
    adj = _points(
        [
            ("2015-01-02", 100_000),
            ("2017-01-02", 124),
            ("2018-01-02", 124),
            ("2019-01-02", 125),
            ("2026-12-17", 125),
        ]
    )

    stats = sp.price_stats(adj, 125, "2015-01-02", AS_OF)

    assert stats["sessions"] == 4
    assert stats["median"] == 125  # 124.5 — 파이썬 round()라면 124


def test_listing_inside_ten_years_is_its_own_window():
    days = pd.bdate_range("2019-05-02", AS_OF)
    adj = pd.Series(1000.0 + np.arange(len(days)) % 300, index=days)

    stats = sp.price_stats(adj, adj.iloc[-1], days[0], AS_OF)

    assert stats["basis"] == "listing" and not stats["short"]
    assert stats["origin"] == _ts("2019-05-02") and stats["window_start"] == _ts("2019-05-02")
    assert stats["pctile"] == round(100 * float((adj <= adj.iloc[-1]).mean()), 1)


def test_short_listing_keeps_change_and_drawdown_but_not_position():
    days = pd.bdate_range("2024-06-03", AS_OF)
    adj = pd.Series(1000.0 + np.arange(len(days)), index=days)

    stats = sp.price_stats(adj, adj.iloc[-1], days[0], AS_OF)

    assert stats["short"] and stats["basis"] == "listing"
    assert stats["pctile"] is None and stats["median"] is None and stats["p05"] is None
    assert stats["from_high"] == 0.0  # 오늘이 상장 뒤 최고
    prior = adj[adj.index <= AS_OF - pd.DateOffset(days=365)]
    assert stats["year_ago_date"] == prior.index[-1]
    assert stats["chg_1y"] == round(adj.iloc[-1] / prior.iloc[-1] - 1, 6)
    assert stats["range52"] == 1.0


def test_three_years_exactly_is_enough_sample():
    origin = AS_OF - pd.DateOffset(years=3)
    days = pd.bdate_range(origin, AS_OF)
    adj = pd.Series(1000.0 + np.arange(len(days)), index=days)
    assert not sp.price_stats(adj, adj.iloc[-1], origin, AS_OF)["short"]
    assert sp.price_stats(adj, adj.iloc[-1], origin + pd.DateOffset(days=1), AS_OF)["short"]


def test_spac_era_prices_are_cut_at_the_merger():
    days = pd.bdate_range("2016-01-04", AS_OF)
    merger = _ts("2019-04-01")
    adj = pd.Series(
        np.where(days < merger, 2_000.0, 5_000.0 + np.arange(len(days)) % 300), index=days
    )

    stats = sp.price_stats(adj, adj.iloc[-1], merger, AS_OF, merged=True)

    post = adj[adj.index >= merger]
    assert stats["basis"] == "spac_merger" and stats["origin"] == merger
    assert stats["pctile"] == round(100 * float((post <= adj.iloc[-1]).mean()), 1)
    assert stats["sessions"] == len(post)
    assert stats["range52_low"] >= 5_000  # 스팩 시절 2,000원은 어디에도 없다


def test_year_ago_is_null_when_365_days_back_is_before_the_origin():
    days = pd.bdate_range("2016-01-04", AS_OF)
    adj = pd.Series(3_000.0 + np.arange(len(days)) % 100, index=days)
    stats = sp.price_stats(adj, adj.iloc[-1], "2026-03-02", AS_OF, merged=True)
    assert stats["short"] and stats["basis"] == "spac_merger"
    assert stats["chg_1y"] is None and stats["year_ago_date"] is None
    assert stats["range52_since_origin"]


def test_own_history_restarts_after_a_long_gap():
    days = pd.bdate_range("2016-01-04", "2016-05-31").append(pd.bdate_range("2024-03-13", AS_OF))
    assert sp.own_history_start(days) == _ts("2024-03-13")  # 상장폐지 뒤 재상장(코드 재사용)
    holidays = pd.bdate_range("2016-01-04", AS_OF)
    holidays = holidays[
        (holidays < _ts("2017-09-29")) | (holidays > _ts("2017-10-09"))
    ]  # 열흘 연휴
    assert sp.own_history_start(holidays) == _ts("2016-01-04")


def test_own_history_splits_only_on_a_gap_longer_than_thirty_days():
    """공백 30일은 이어진 이력, 31일은 새 이력이다(RELIST_GAP_DAYS)."""
    assert sp.own_history_start([_ts("2026-10-01"), _ts("2026-10-31")]) == _ts("2026-10-01")
    assert sp.own_history_start([_ts("2026-10-01"), _ts("2026-11-01")]) == _ts("2026-11-01")


def test_a_listing_exactly_ten_years_ago_has_the_full_window():
    adj = _points([("2016-12-17", 1_000), ("2020-01-02", 2_000), ("2026-12-17", 1_500)])
    stats = sp.price_stats(adj, 1_500, "2016-12-17", AS_OF)
    assert stats["basis"] == "ten_years" and stats["origin"] is None
    later = sp.price_stats(adj.iloc[1:], 1_500, "2016-12-18", AS_OF)
    assert later["basis"] == "listing"


def test_the_52_week_range_starts_exactly_52_weeks_back():
    """2026-12-17의 52주 앞은 2025-12-18이다 — 그날은 넣고 하루 앞은 넣지 않는다."""
    adj = _points(
        [
            ("2015-01-02", 5_000),
            ("2025-12-17", 100),
            ("2025-12-18", 1_000),
            ("2026-06-01", 3_000),
            ("2026-12-17", 2_000),
        ]
    )
    stats = sp.price_stats(adj, 2_000, "2015-01-02", AS_OF)
    assert (stats["range52_low"], stats["range52_high"], stats["range52"]) == (1_000, 3_000, 0.5)


def test_a_year_ago_price_on_the_listing_day_still_counts():
    adj = _points([("2025-12-17", 1_000), ("2026-12-17", 1_500)])
    stats = sp.price_stats(adj, 1_500, "2025-12-17", AS_OF)
    assert stats["year_ago_date"] == _ts("2025-12-17") and stats["chg_1y"] == 0.5


def test_ten_year_window_does_not_report_an_origin():
    days = pd.bdate_range("2015-01-02", AS_OF)
    adj = pd.Series(1000.0 + np.arange(len(days)) % 300, index=days)
    assert sp.price_stats(adj, adj.iloc[-1], days[0], AS_OF)["origin"] is None


def test_no_price_on_as_of_is_an_error():
    adj = _points([("2016-01-04", 1_000), ("2026-12-16", 1_100)])
    with pytest.raises(ValueError):
        sp.price_stats(adj, 1_100, "2016-01-04", AS_OF)


# ---------------------------------------------------------------- PER·PBR 위치


def _ratio(values, start="2016-12-17"):
    days = pd.bdate_range("2016-12-19", periods=len(values))
    return pd.Series(values, index=days, dtype=float), days[-1], _ts(start)


def test_loss_days_are_dropped_from_the_per_distribution():
    values, end, start = _ratio([5.0, 0.0, 10.0, 0.0, 0.0, 15.0, 20.0, 15.0])

    out = sp.ratio_stats("per", values, 15.0, 1.2, start, end, min_days=3, price_short=False)

    positive = values[values > 0]
    assert out["state"] == "ok"
    assert out["days"] == 5 and out["dropped"] == 3
    assert out["pctile"] == round(100 * float((positive <= 15.0).mean()), 1) == 80.0
    assert out["median"] == 15.0 and out["value"] == 15.0
    assert out["p05"] == round(float(np.percentile(positive, 5)), 1)


def test_ratio_values_round_half_up():
    values, end, start = _ratio([11.25] * 4)
    assert sp.ratio_stats("per", values, 11.25, 1.0, start, end, 3, False)["value"] == 11.3
    values, end, start = _ratio([0.125] * 4)
    assert sp.ratio_stats("pbr", values, 0.125, 9.0, start, end, 3, False)["median"] == 0.13


@pytest.mark.parametrize(
    "metric, today, other, state",
    [
        ("per", 0.0, 1.3, "loss"),
        ("per", -2.0, 1.3, "loss"),
        ("pbr", 0.0, 8.0, "no_book"),
        ("per", 0.0, 0.0, "unpublished"),
        ("pbr", 0.0, np.nan, "unpublished"),
        ("per", np.nan, np.nan, "missing"),
        ("per", None, None, "missing"),
    ],
)
def test_ratio_states_without_a_value_today(metric, today, other, state):
    values, end, start = _ratio([5.0, 6.0, 7.0])
    out = sp.ratio_stats(metric, values, today, other, start, end, 3, False)
    assert out["state"] == state
    assert out["value"] is None and out["pctile"] is None and out["median"] is None


def test_ratio_is_short_when_positive_days_are_fewer_than_three_years():
    values, end, start = _ratio([0.0] * 6 + [8.0, 9.0])
    out = sp.ratio_stats("per", values, 9.0, 1.0, start, end, min_days=3, price_short=False)
    assert out["state"] == "short" and out["short_reason"] == "days"
    assert out["value"] == 9.0 and out["days"] == 2 and out["pctile"] is None


def test_ratio_is_short_when_the_price_window_is_short():
    values, end, start = _ratio([8.0] * 10)
    out = sp.ratio_stats("pbr", values, 8.0, 10.0, start, end, min_days=3, price_short=True)
    assert out["state"] == "short" and out["short_reason"] == "listing"


def test_ratio_window_starts_with_the_price_window():
    values, end, _ = _ratio([100.0, 100.0, 5.0, 6.0, 7.0])
    out = sp.ratio_stats("per", values, 7.0, 1.0, values.index[2], end, 3, False)
    assert out["days"] == 3 and out["pctile"] == 100.0 and out["median"] == 6.0


# ---------------------------------------------------------------- 외국인 지분율 (§5)


def _foreign(start="2014-01-02", end="2026-12-17", value=lambda i: 20.0 + (i % 100) / 10):
    days = pd.bdate_range(start, end)
    return pd.Series([value(i) for i in range(len(days))], index=days, dtype=float)


def _foreign_stats(values, *, origin="2014-01-02", as_of="2026-12-17", have=None, short=False):
    price_days = pd.bdate_range("2014-01-02", as_of)
    have = values.index if have is None else have
    return sp.foreign_stats(values, _ts(origin), _ts(as_of), price_days, have, short)


def test_foreign_holding_position_covers_ten_years_of_published_rates():
    values = _foreign()
    out = _foreign_stats(values)
    window = values["2016-12-17":]
    today = values.iloc[-1]
    assert out["state"] == "ok" and out["days"] == len(window)
    assert out["value"] == today
    assert out["pctile"] == round(100 * float((window <= today).mean()), 1)
    assert out["median"] == round(float(window.median()), 2)
    assert out["p05"] == round(float(np.percentile(window, 5)), 2)
    assert (out["year_ago_date"], out["year_ago"]) == (_ts("2025-12-17"), values["2025-12-17"])


def test_foreign_change_is_the_difference_of_the_two_published_rates():
    values = _foreign(value=lambda i: 25.70)
    values[:"2025-12-17"] = 20.10
    assert _foreign_stats(values)["chg_1y"] == 5.6  # 25.7 − 20.1은 실수로 5.599999…이다


def test_foreign_position_waits_until_every_trading_day_of_the_window_is_collected():
    late = _foreign(start="2020-01-02")
    out = _foreign_stats(late)
    assert out["state"] == "collecting" and out["pctile"] is None and out["median"] is None
    assert out["value"] == late.iloc[-1] and out["chg_1y"] is not None
    hole = _foreign().drop(_ts("2019-05-07"))
    assert _foreign_stats(hole)["state"] == "collecting"
    assert _foreign_stats(late["2026-06-01":])["chg_1y"] is None
    # 2021년에 상장한 종목은 그때부터만 있으면 된다
    assert _foreign_stats(late, origin="2021-03-02")["state"] == "ok"


def test_foreign_holding_uses_its_own_last_day():
    values = _foreign(end="2026-12-16")
    out = _foreign_stats(values)
    assert out["state"] == "ok" and out["value"] == values.iloc[-1]


def test_a_one_day_jump_that_came_back_is_left_out_of_the_comparisons():
    values = _foreign(value=lambda i: 13.0 + (i % 4) / 10)
    values["2025-12-17"] = 64.04  # 병합 첫날 KRX가 새 주식 수로 옛 보유 수량을 나눈 값
    out = _foreign_stats(values)
    assert (out["year_ago_date"], out["year_ago"]) == (_ts("2025-12-16"), values["2025-12-16"])
    assert out["days"] == len(values["2016-12-17":]) - 1
    assert out["chg_1y"] == round(values.iloc[-1] - values["2025-12-16"], 2)


def test_a_change_that_stays_or_a_small_wobble_is_kept():
    stayed = _foreign(value=lambda i: 13.0)
    stayed["2025-12-17":] = 45.0
    assert _foreign_stats(stayed)["year_ago"] == 45.0
    wobble = _foreign(value=lambda i: 13.0)
    wobble["2025-12-17"] = 15.9  # 2.9%p — 작은 종목에서는 실제 매매로 이만큼 움직인다
    assert _foreign_stats(wobble)["year_ago"] == 15.9
    last = _foreign(value=lambda i: 13.0)
    last.iloc[-1] = 60.0  # 오늘은 아직 돌아왔는지 모른다
    assert _foreign_stats(last)["value"] == 60.0


def test_a_day_without_a_published_rate_steps_back_one_session_only():
    hole = _foreign(value=lambda i: 13.0)
    hole["2025-12-16"] = 12.0
    hole["2025-12-17"] = np.nan
    assert _foreign_stats(hole)["year_ago"] == 12.0
    hole["2025-12-16"] = np.nan
    assert _foreign_stats(hole)["year_ago"] is None


def test_foreign_rate_waits_when_the_share_count_was_just_reset():
    out = sp.foreign_stats(
        _foreign(),
        _ts("2014-01-02"),
        _ts("2026-12-17"),
        pd.bdate_range("2014-01-02", "2026-12-17"),
        _foreign().index,
        False,
        rebased=True,
    )
    assert out["state"] == "rebased"
    assert all(value is None for key, value in out.items() if key != "state")


def test_foreign_states_without_a_position():
    values = _foreign()
    assert _foreign_stats(values[:0], have=pd.DatetimeIndex([]))["state"] == "awaiting"
    assert _foreign_stats(values.iloc[:-1], have=values.index)["state"] == "missing"
    short = _foreign_stats(
        values["2025-01-02":], origin="2025-01-02", have=values.index, short=True
    )
    assert short["state"] == "short" and short["value"] is not None and short["pctile"] is None


# ---------------------------------------------------------------- 1년 변화를 이익과 PER로 나누기

SPLIT_DAYS = pd.bdate_range("2025-12-01", AS_OF)
MAY = _ts("2026-05-04")  # KRX가 새 사업연도 이익으로 바꾸는 날


def _split(eps, *, adj=None, factor=None, per=None, pbr=None, then="2025-12-17"):
    """날짜 → 값 함수로 한 종목의 1년을 만들어 나눈다."""

    def series(fn, default):
        return pd.Series([float((fn or default)(day)) for day in SPLIT_DAYS], index=SPLIT_DAYS)

    adj = series(adj, lambda day: 150.0 if day >= MAY else 100.0) * 100
    factor = series(factor, lambda day: 1.0)
    eps = series(eps, None)
    per = series(per, None) if per else (adj / factor / eps.where(eps > 0)).round(2).fillna(0)
    pbr = series(pbr, lambda day: 1.0)
    resets = sp.eps_resets(factor.to_frame("t"), eps.to_frame("t"))["t"]
    then = None if then is None else _ts(then)
    return sp.year_split(adj, factor, eps, per, pbr, resets, then, AS_OF)


def test_a_year_of_price_change_splits_into_earnings_and_per():
    out = _split(lambda day: 1_200 if day >= MAY else 1_000)
    assert out["state"] == "ok" and out["base_date"] == _ts("2025-12-17")
    assert out["eps_chg"] == 0.2 and out["per_chg"] == 0.25
    assert out["per_then"] == 10.0 and out["per_now"] == 12.5
    assert out["sentence"] == "이익이 늘었고 주가는 그보다 더 올랐습니다."


def test_the_shown_per_is_the_published_one():
    """15,000원 ÷ 3,615원 = 4.1494배를 KRX는 4.15로 낸다 — 카드의 PER 줄처럼 4.2로 보인다."""
    assert _split(lambda day: 3_615)["per_now"] == 4.2


def test_a_split_that_krx_carried_into_the_earnings_is_not_a_change():
    day = _ts("2026-08-03")  # 5:1 분할
    out = _split(
        lambda d: 240 if d >= day else 1_200 if d >= MAY else 1_000,
        factor=lambda d: 1.0 if d >= day else 0.2,
    )
    assert out["state"] == "ok" and out["eps_chg"] == 0.2 and out["per_chg"] == 0.25


@pytest.mark.parametrize("eps_after", [1_200, 1_150])
def test_a_rights_issue_without_matching_earnings_is_not_split(eps_after):
    day = _ts("2026-08-03")
    out = _split(
        lambda d: eps_after if d >= day else 1_200 if d >= MAY else 1_000,
        factor=lambda d: 1.0 if d >= day else 0.8,
    )
    assert out["state"] == "rebased" and out["eps_chg"] is None and out["sentence"] is None


def test_a_reset_before_the_year_does_not_matter():
    day = _ts("2025-12-10")
    out = _split(lambda d: 1_200 if d >= MAY else 1_000, factor=lambda d: 1.0 if d >= day else 0.8)
    assert out["state"] == "ok"


def test_an_earnings_update_on_an_ordinary_day_counts_as_earnings():
    """3월·6월 결산 회사는 5월이 아닌 달에 이익이 바뀐다."""
    assert _split(lambda d: 1_500 if d >= _ts("2026-09-18") else 1_000)["eps_chg"] == 0.5


@pytest.mark.parametrize(
    ("now", "then", "pbr", "state", "end"),
    [
        (0, 1_000, 1.0, "loss", "now"),
        (1_000, 0, 1.0, "loss", "then"),
        (0, 0, 1.0, "loss", "both"),
        (0, 0, 0.0, "unpublished", "both"),
        (float("nan"), 1_000, 1.0, "unpublished", "now"),
    ],
)
def test_no_split_without_earnings_at_both_ends(now, then, pbr, state, end):
    out = _split(lambda d: now if d >= MAY else then, pbr=lambda d: pbr)
    assert (out["state"], out["end"]) == (state, end)
    assert out["eps_chg"] is None and out["per_chg"] is None


@pytest.mark.parametrize(("now", "then"), [(49, 1_000), (1_000, 49), (74, 1_000)])
def test_tiny_earnings_are_not_split(now, then):
    """주당 50원 미만이거나 PER이 200을 넘는다(15,000원 ÷ 74원)."""
    assert _split(lambda d: now if d >= MAY else then)["state"] == "tiny"


def test_no_split_without_a_year_of_prices():
    assert _split(lambda d: 1_000, then=None)["state"] == "new"


@pytest.mark.parametrize(
    ("price", "eps", "sentence"),
    [
        (0.1, 0.3, "주가가 이익이 는 만큼은 오르지 않았습니다."),
        (-0.1, 0.3, "이익은 늘었는데 주가는 내렸습니다."),
        (-0.5, -0.2, "이익이 줄었고 주가는 그보다 더 내렸습니다."),
        (-0.1, -0.3, "주가가 이익이 준 만큼은 내리지 않았습니다."),
        (0.2, -0.3, "이익은 줄었는데 주가는 올랐습니다."),
        (0.2, 0.2, "주가가 이익만큼 움직였습니다."),
        (0.2, 0.0001, "이익이 그대로라 주가 변화가 모두 PER 변화입니다."),
        (0.0, 0.2, "이익이 늘었지만 주가는 그대로입니다."),
        (0.0, -0.2, "이익이 줄었지만 주가는 그대로입니다."),
        (0.0, 0.0, "주가도 이익도 거의 그대로입니다."),
    ],
)
def test_split_sentence_follows_the_shown_numbers(price, eps, sentence):
    assert sp.split_sentence(price, eps, (1 + price) / (1 + eps) - 1) == sentence


# ---------------------------------------------------------------- 결론 문장


def _price(**overrides):
    base = {"short": False, "basis": "ten_years", "pctile": 88.0, "origin": _ts("2006-01-02")}
    return {**base, **overrides}


def _ok(value, median, pctile):
    return {"state": "ok", "value": value, "median": median, "pctile": pctile}


LOSS = {"state": "loss"}
NO_BOOK = {"state": "no_book"}
UNPUBLISHED = {"state": "unpublished"}
MISSING = {"state": "missing"}
SHORT_DAYS = {"state": "short", "short_reason": "days"}


@pytest.mark.parametrize(
    "price, per, pbr, sentence",
    [
        (
            _price(),
            _ok(9.8, 11.2, 18.2),
            _ok(1.1, 1.3, 30.0),
            "주가는 10년 중 상위 12%, PER은 10년 중앙값 11.2배보다 낮은 하위 18%입니다.",
        ),
        (
            _price(pctile=8.0),
            _ok(15.0, 11.2, 91.0),
            _ok(1.1, 1.3, 30.0),
            "주가는 10년 중 하위 8%, PER은 10년 중앙값 11.2배보다 높은 상위 9%입니다.",
        ),
        (
            _price(),
            _ok(11.24, 11.21, 52.0),  # 화면 자릿수로 같으면 '부근'
            _ok(1.1, 1.3, 30.0),
            "주가는 10년 중 상위 12%, PER은 10년 중앙값 11.2배 부근인 상위 48%입니다.",
        ),
        (
            _price(),
            _ok(11.2, 11.2, 50.0),
            _ok(1.1, 1.3, 30.0),
            "주가는 10년 중 상위 12%, PER은 10년 중앙값 11.2배 부근입니다.",
        ),
        (
            _price(basis="listing", origin=_ts("2019-05-02")),
            _ok(9.8, 11.2, 18.2),
            _ok(1.1, 1.3, 30.0),
            "주가는 2019년 상장 이후 상위 12%, PER은 상장 이후 중앙값 11.2배보다 낮은 하위 18%입니다.",
        ),
        (
            _price(basis="spac_merger", origin=_ts("2020-07-01"), pctile=5.0),
            LOSS,
            _ok(0.9, 3.54, 0.5),
            "주가는 2020년 스팩 합병 이후 하위 5%, PBR은 스팩 합병 이후 중앙값 3.54배보다 낮은 하위 1%입니다. "
            "적자라 PER은 없습니다.",
        ),
        (
            _price(),
            UNPUBLISHED,
            UNPUBLISHED,
            "주가는 10년 중 상위 12%입니다. KRX가 오늘 PER·PBR을 내지 않았습니다.",
        ),
        (
            _price(),
            MISSING,
            MISSING,
            "주가는 10년 중 상위 12%입니다. KRX가 이 종목의 PER·PBR을 내지 않습니다.",
        ),
        (
            _price(),
            LOSS,
            SHORT_DAYS,
            "주가는 10년 중 상위 12%입니다. 적자라 PER은 없습니다. PBR이 있던 날이 3년치가 안 돼 PBR 위치는 내지 "
            "않습니다.",
        ),
        (
            _price(),
            SHORT_DAYS,
            NO_BOOK,
            "주가는 10년 중 상위 12%입니다. PER이 있던 날이 3년치가 안 돼 PER 위치는 내지 않습니다. 자본이 0 이하라 "
            "PBR은 없습니다.",
        ),
        (
            _price(),
            SHORT_DAYS,
            SHORT_DAYS,
            "주가는 10년 중 상위 12%입니다. PER·PBR이 있던 날이 3년치가 안 돼 두 위치는 내지 않습니다.",
        ),
        (
            _price(),
            SHORT_DAYS,
            _ok(2.0, 1.5, 70.0),
            "주가는 10년 중 상위 12%, PBR은 10년 중앙값 1.50배보다 높은 상위 30%입니다. PER이 있던 날이 3년치가 안 돼 "
            "PER 위치는 내지 않습니다.",
        ),
    ],
)
def test_position_sentence_branches(price, per, pbr, sentence):
    assert sp.position_sentence("common", price, per, pbr) == sentence


def test_short_sentence_says_why_and_gives_drawdown_and_year_change():
    price = {"short": True, "basis": "listing", "from_high": -0.1234, "chg_1y": 0.0505}
    assert sp.position_sentence("common", price, SHORT_DAYS, SHORT_DAYS) == (
        "상장한 지 3년이 안 돼 10년 중 위치를 내지 않습니다. 상장 이후 고점 대비 −12.3%, 1년 전 대비 +5.1%입니다."
    )
    price = {"short": True, "basis": "spac_merger", "from_high": 0.0, "chg_1y": None}
    assert sp.position_sentence("common", price, LOSS, SHORT_DAYS) == (
        "스팩 합병 뒤 3년이 안 돼 10년 중 위치를 내지 않습니다. 스팩 합병 이후 고점과 같은 수준입니다."
    )


def test_excluded_kinds_say_why_there_is_no_position():
    assert sp.position_sentence("spac", None, None, None) == (
        "스팩은 합병 전까지 공모가 부근에 묶여 있어 위치를 내지 않습니다."
    )
    assert sp.position_sentence("preferred", None, None, None) == (
        "우선주라 위치를 내지 않습니다. 이 카드는 국내 보통주만 계산합니다."
    )


# ---------------------------------------------------------------- 수급 열


def _flow_axis(n=25):
    return pd.bdate_range(end=AS_OF, periods=n)


def test_flow_blocks_fill_untraded_days_and_leave_pre_listing_empty():
    axis = _flow_axis()
    tickers = ["000010", "000020"]
    cap = pd.DataFrame(1e12, index=axis, columns=tickers)
    cap.loc[axis[:-3], "000020"] = np.nan  # 000020은 마지막 3세션 전에 상장 전
    frgn = pd.DataFrame(1e9, index=axis, columns=tickers)
    frgn.loc[axis[-2], "000010"] = np.nan  # 기록된 세션에 행이 없다 → 0
    frgn.loc[axis[:-3], "000020"] = np.nan
    inst = pd.DataFrame(-2e8, index=axis, columns=tickers)
    indiv = pd.DataFrame(np.nan, index=axis, columns=tickers)  # 개인 행이 하나도 없다 → 상장 뒤 0

    blocks = sp.flow_blocks({"frgn": frgn, "inst": inst, "indiv": indiv}, cap)

    first = {row["investor"]: row for row in blocks["000010"]["rows"]}
    assert blocks["000010"]["observed"] == 20
    assert first["frgn"]["d1"] == 1_000_000_000
    assert first["frgn"]["d5"] == 4_000_000_000  # 빈 칸 하루가 0
    assert first["frgn"]["d20"] == 19_000_000_000
    assert first["frgn"]["pct20"] == round(19e9 / 1e12, 6)
    assert first["frgn"]["streak"] == 1  # 0인 날에서 연속이 끊긴다
    assert first["inst"]["streak"] == -25 and first["inst"]["d20"] == -4_000_000_000
    assert first["indiv"] == {
        "investor": "indiv",
        "name": "개인",
        "d1": 0,
        "d5": 0,
        "d20": 0,
        "pct20": 0.0,
        "streak": 0,
    }
    second = {row["investor"]: row for row in blocks["000020"]["rows"]}
    assert blocks["000020"]["observed"] == 3
    assert second["frgn"]["d20"] == 3_000_000_000 and second["frgn"]["streak"] == 3


def test_a_day_without_market_cap_does_not_shorten_the_listing():
    """상장 뒤 시총이 하루 빠져도 '상장 뒤 19거래일'이 되지 않는다. 상장일은 시총이 처음 나온 날로 센다."""
    axis = _flow_axis()
    cap = pd.DataFrame(1e12, index=axis, columns=["000010"])
    cap.loc[axis[-4], "000010"] = np.nan
    panel = pd.DataFrame(1e9, index=axis, columns=["000010"])
    block = sp.flow_blocks({"frgn": panel, "inst": panel, "indiv": panel}, cap)["000010"]
    assert block["observed"] == 20
    assert sp.flows_sentence(block["rows"], block["observed"]).startswith("최근 20거래일 ")


def test_a_halted_stock_without_any_flow_row_reads_zero():
    """기록된 세션에 행이 없으면 아무 주체도 거래하지 않은 것이다 — 거래정지 종목은 창 전체에 행이 없어도 0원이 맞다."""
    axis = _flow_axis()
    cap = pd.DataFrame(1e12, index=axis, columns=["000010"])
    empty = pd.DataFrame(np.nan, index=axis, columns=["000010"])
    block = sp.flow_blocks({"frgn": empty, "inst": empty, "indiv": empty}, cap)["000010"]
    assert [row["d20"] for row in block["rows"]] == [0, 0, 0]
    sentence = sp.flows_sentence(block["rows"], block["observed"])
    assert sentence == "최근 20거래일 세 주체 모두 순매수가 0원입니다."


def test_flow_blocks_without_a_listing_on_the_axis_are_empty():
    axis = _flow_axis()
    cap = pd.DataFrame(np.nan, index=axis, columns=["000099"])
    panel = pd.DataFrame(np.nan, index=axis, columns=["000099"])
    block = sp.flow_blocks({"frgn": panel, "inst": panel, "indiv": panel}, cap)["000099"]
    assert block["observed"] == 0
    assert all(
        row["d20"] is None and row["d1"] is None and row["streak"] == 0 for row in block["rows"]
    )
    assert sp.flows_sentence(block["rows"], block["observed"]) is None


def _flow_rows(d20, streak=(0, 0, 0), pct=(0.0035, 0.001, 0.0045)):
    return [
        {
            "investor": key,
            "name": sp.INVESTOR_NAMES[key],
            "d20": amount,
            "pct20": share,
            "streak": run,
        }
        for key, amount, share, run in zip(sp.INVESTORS, d20, pct, streak)
    ]


def test_flows_sentence_names_the_biggest_buyer_and_seller_and_the_longest_streak():
    rows = _flow_rows((1.2e12, -0.3e12, -0.9e12), streak=(5, -2, -7))
    assert sp.flows_sentence(rows, 20) == (
        "최근 20거래일 외국인이 +1.2조(시총의 0.35%) 순매수, 개인이 −9,000억(시총의 0.45%) 순매도했습니다. "
        "개인은 7거래일째 순매도 중입니다."
    )


def test_flows_sentence_handles_one_side_short_history_and_tiny_shares():
    rows = _flow_rows((3e8, 1e8, 0.0), streak=(2, 1, 0), pct=(0.00004, 0.00001, 0.0))
    assert (
        sp.flows_sentence(rows, 4)
        == "상장 뒤 4거래일 외국인이 +3.0억(시총의 0.01% 미만) 순매수했습니다."
    )


def test_flows_sentence_keeps_small_amounts_and_says_zero_only_for_zero():
    rows = _flow_rows((2.3e7, -1.2e6, 0.0), streak=(3, 0, 0), pct=(0.0012, -0.0001, 0.0))
    assert sp.flows_sentence(rows, 20) == (
        "최근 20거래일 외국인이 +2,300만(시총의 0.12%) 순매수, 기관이 −120만(시총의 0.01%) 순매도했습니다. "
        "외국인은 3거래일째 순매수 중입니다."
    )
    rows = _flow_rows((0, 0, 0), pct=(0.0, 0.0, 0.0))
    assert sp.flows_sentence(rows, 20) == "최근 20거래일 세 주체 모두 순매수가 0원입니다."
    rows = _flow_rows((0.3, -0.2, 0.0), pct=(0.0, 0.0, 0.0))
    assert sp.flows_sentence(rows, 20) == "최근 20거래일 세 주체 모두 순매수가 0원입니다."


@pytest.mark.parametrize(
    "won, text",
    [
        (1.15e12, "+1.2조"),
        (-2.9535e12, "−3.0조"),
        (-8.12e11, "−8,120억"),
        (9.996e9, "+100억"),
        (9.994e9, "+99.9억"),
        (1.234e9, "+12.3억"),
        (-9.4e7, "−9,400만"),
        (-2.3e6, "−230만"),
        (153_000, "+153,000원"),
        (0.4, "0원"),
    ],
)
def test_format_change_matches_the_screen(won, text):
    assert sp.format_change(won) == text


# ---------------------------------------------------------------- 합성 레이크 전체


def _lake():
    """보통주(10년·상장 후 짧음·스팩 합병·리츠·새 형식 코드), 우선주, 스팩, 상장폐지 종목의 합성 레이크."""
    days = pd.bdate_range("2015-01-01", AS_OF)
    series = {}

    def put(ticker, market, start, close, adj=None, end=AS_OF):
        mine = days[(days >= _ts(start)) & (days <= _ts(end))]
        i = np.arange(len(mine))
        closes = np.asarray(close(i, mine), dtype=float)
        adjs = closes if adj is None else np.asarray(adj(i, mine, closes), dtype=float)
        series[ticker] = pd.DataFrame(
            {
                "date": mine,
                "ticker": ticker,
                "market": market,
                "close": closes,
                "adj_close": adjs,
                "mktcap": closes * 1e7,
            }
        )

    # 2020년 전 2:1 액면분할 — 그 전 종가는 두 배, 수정주가는 오늘 단위
    put(
        "000010",
        "KOSPI",
        "2015-01-01",
        lambda i, d: np.where(d < _ts("2020-01-02"), 2, 1) * (10_000 + (i * 37) % 5_000),
        lambda i, d, c: 10_000 + (i * 37) % 5_000,
    )
    put("000020", "KOSDAQ", "2024-06-03", lambda i, d: 3_000 + (i % 50) * 10)
    put(
        "000030",
        "KOSDAQ",
        "2016-03-02",
        lambda i, d: np.where(d < _ts("2019-04-01"), 2_000, 5_000 + (i * 7) % 900),
    )
    put("000035", "KOSPI", "2015-01-01", lambda i, d: 7_000 + (i * 11) % 3_000)
    put("000040", "KOSDAQ", "2025-03-04", lambda i, d: np.full(len(i), 2_000))
    put("000050", "KOSPI", "2018-06-01", lambda i, d: 5_000 + (i * 3) % 400)
    put("000060", "KOSDAQ", "2015-01-01", lambda i, d: 1_000 + i % 10, end="2025-06-30")
    put("0009K0", "KOSDAQ", "2025-09-01", lambda i, d: 20_000 - i * 10)
    prices = pd.concat(series.values(), ignore_index=True)

    fund_rows = []
    for ticker, frame in series.items():
        if ticker == "000050":  # 리츠: KRX가 PER·PBR을 내지 않는다
            continue
        for n, day in enumerate(frame["date"]):
            if ticker == "000010":
                per = (
                    0.0
                    if _ts("2021-01-01") <= day < _ts("2022-01-01")
                    else 8.0 + (n * 13) % 90 / 10
                )
                pbr = 0.8 + (n * 7) % 60 / 100
            elif ticker == "000020":
                per, pbr = (0.0, 2.5) if day >= _ts("2025-01-02") else (30.0, 2.5)
            elif ticker == "0009K0":
                per, pbr = 0.0, 0.0
            elif ticker == "000035":
                per, pbr = 0.0, 0.0
            else:
                per, pbr = 12.0 + n % 7, 1.5
            fund_rows.append((day, ticker, per, pbr))
    fundamentals = pd.DataFrame(fund_rows, columns=["date", "ticker", "per", "pbr"])
    eps = fundamentals[["date", "ticker"]].assign(eps=0.0)
    for ticker, then, now in (("000010", 800, 1_000), ("000030", 400, 300)):
        mine = eps["ticker"] == ticker
        eps.loc[mine, "eps"] = np.where(eps.loc[mine, "date"] >= MAY, now, then)

    flow_days = days[days >= AS_OF - pd.DateOffset(years=3)]
    flow_days = flow_days[flow_days != MISSING_FLOW_DAY]
    flow_rows = []
    for ticker, frame in series.items():
        listed = set(frame["date"])
        for n, day in enumerate(flow_days):
            if day not in listed:
                continue
            if ticker == "000010" and day == _ts("2026-12-15"):
                continue  # 기록된 세션에 이 종목 행이 없다 → 0
            frgn = (n % 9 - 3) * 1e8
            inst = np.nan if ticker == "000010" and n % 5 == 0 else -1.5e8
            flow_rows.append((ticker, day, frgn, inst, 2e7 * (n % 4 - 1)))
    flows = pd.DataFrame(flow_rows, columns=["ticker", "date", "frgn_net", "inst_net", "indiv_net"])

    snapshots = [
        day
        for day in days
        if day.day <= 3 and (day == days[(days.year == day.year) & (days.month == day.month)][0])
    ]
    sector_rows = []
    for day in snapshots:
        for ticker, frame in series.items():
            if not ((frame["date"] <= day).any() and (frame["date"] >= day).any()):
                continue
            name = {
                "000010": "가나전자",
                "000020": "다라바이오",
                "000030": "가나스팩3호" if day < _ts("2019-04-01") else "마바산업",
                "000035": "가나전자우",
                "000040": "사아스팩5호",
                "000050": "자차리츠",
                "000060": "카타전기",
                "0009K0": "파하테크",
            }[ticker]
            sector_rows.append((day, ticker, name))
    sectors = pd.DataFrame(sector_rows, columns=["date", "ticker", "name"])
    names = dict(sectors[sectors["date"] == sectors["date"].max()][["ticker", "name"]].to_numpy())
    foreign = prices.loc[prices["ticker"].ne("000050"), ["date", "ticker"]].copy()
    foreign["foreign_pct"] = (10 + (foreign.groupby("ticker").cumcount() * 7) % 900 / 100).round(2)
    return {
        "prices": prices,
        "foreign": foreign,
        "fundamentals": fundamentals,
        "eps": eps,
        "flows": flows,
        "sectors": sectors,
        "names": names,
    }


@pytest.fixture(scope="module")
def lake():
    return _lake()


@pytest.fixture(scope="module")
def built(lake):
    return sp.build_rows(
        lake["prices"],
        lake["fundamentals"],
        lake["flows"],
        lake["sectors"],
        lake["names"],
        lake["foreign"],
        lake["eps"],
    )


def _report(built, ticker) -> dict:
    row = built[built["ticker"] == ticker].iloc[0]
    return sp.merge(row["report_json"], row["common_json"])


def test_one_row_per_listed_ticker_sorted_with_one_shared_common_part(built):
    assert list(built.columns) == [
        "ticker",
        "as_of",
        "calculation_version",
        "report_json",
        "common_json",
    ]
    assert built["ticker"].tolist() == [
        "000010",
        "000020",
        "000030",
        "000035",
        "000040",
        "000050",
        "0009K0",
    ]
    assert set(built["as_of"]) == {"2026-12-17"}
    assert set(built["calculation_version"]) == {"kr_stock_position_v3"}
    assert built["common_json"].nunique() == 1
    for text in [*built["report_json"], built["common_json"].iloc[0]]:
        json.loads(text, parse_constant=lambda name: pytest.fail(f"엄격한 JSON이 아니다: {name}"))


def test_common_part_carries_state_coverage_missing_flow_day_and_method(built):
    common = json.loads(built["common_json"].iloc[0])
    assert common["as_of"] == "2026-12-17"
    assert common["data_state"] == {
        "status": "confirmed",
        "source": "KRX",
        "cadence": "매일 21시",
        "fundamental_as_of": "2026-12-17",
        "foreign_as_of": "2026-12-17",
        "flows_as_of": "2026-12-17",
        "flows_source": "KRX 투자자별 거래실적",
    }
    assert common["flows_missing"] == ["2026-12-03"]
    coverage = common["coverage"]
    assert (coverage["listed"], coverage["common"], coverage["preferred"], coverage["spac"]) == (
        7,
        5,
        1,
        1,
    )
    assert coverage["short"] == 2 and coverage["spac_merger"] == 1 and coverage["ten_years"] == 1
    assert coverage["listing"] == 3
    assert (
        coverage["per"]["loss"] == 1
        and coverage["per"]["unpublished"] == 1
        and coverage["per"]["missing"] == 1
    )
    assert len(common["method"]["notes"]) == len(sp.METHOD_NOTES)


def test_built_foreign_holding_sits_beside_the_other_positions(built, lake):
    out = _report(built, "000010")["foreign"]
    mine = lake["foreign"].query("ticker == '000010'").set_index("date")["foreign_pct"]
    window = mine[mine.index >= AS_OF - pd.DateOffset(years=10)]
    assert out["state"] == "ok" and out["value"] == mine.iloc[-1] and out["days"] == len(window)
    assert out["pctile"] == round(100 * float((window <= mine.iloc[-1]).mean()), 1)
    assert _report(built, "000020")["foreign"]["state"] == "short"
    assert _report(built, "000050")["foreign"]["state"] == "missing"
    assert _report(built, "000035")["foreign"] is None  # 우선주
    counts = json.loads(built["common_json"].iloc[0])["coverage"]["foreign"]
    assert counts == {
        "ok": 2,
        "short": 2,
        "collecting": 0,
        "rebased": 0,
        "awaiting": 0,
        "missing": 1,
    }


@pytest.mark.parametrize(
    ("rate", "adj", "shares", "state"),
    [
        (64.04, 0.2, 5.0, "rebased"),  # 5:1 병합 첫날, 보유 수량은 아직 옛 주식 수
        (13.5, 0.2, 5.0, "ok"),  # 병합이지만 KRX가 같은 날 맞춰 냈다
        (64.04, 2.0, 1.0, "ok"),  # 권리락: 기준가만 바뀌고 주식 수는 그대로다
        (64.04, 1.0, 0.5, "ok"),  # 새 주식이 상장됐지만 기준가는 그대로다
        (64.04, 1.0, 1.0, "ok"),
    ],
)
def test_built_foreign_rate_on_a_split_or_merge_day(lake, rate, adj, shares, state):
    prices, foreign = lake["prices"].copy(), lake["foreign"].copy()
    before = (prices["ticker"] == "000010") & (prices["date"] < AS_OF)
    prices.loc[before, "close"] = prices.loc[before, "adj_close"] * adj
    prices.loc[before, "mktcap"] = prices.loc[before, "close"] * 1e7 * shares
    foreign.loc[foreign["ticker"] == "000010", "foreign_pct"] = 13.0
    today = (foreign["ticker"] == "000010") & (foreign["date"] == AS_OF)
    foreign.loc[today, "foreign_pct"] = rate
    parts = [lake[k] for k in ("fundamentals", "flows", "sectors", "names")]
    built = sp.build_rows(prices, *parts, foreign, lake["eps"])
    out = _report(built, "000010")["foreign"]
    assert out["state"] == state and out["value"] == (None if state == "rebased" else rate)


def test_built_split_multiplies_back_to_the_price_change(built, lake):
    report = _report(built, "000010")
    split, price = report["split"], report["price"]
    assert split["state"] == "ok" and split["base_date"] == price["year_ago_date"]
    assert split["eps_chg"] == 0.25
    product = (1 + split["eps_chg"]) * (1 + split["per_chg"]) - 1
    assert product == pytest.approx(price["chg_1y"], abs=2e-6)
    assert _report(built, "000020")["split"]["state"] == "loss"
    assert _report(built, "000050")["split"]["state"] == "unpublished"
    assert _report(built, "0009K0")["split"]["state"] == "unpublished"
    assert _report(built, "000035")["split"] is None  # 우선주
    counts = json.loads(built["common_json"].iloc[0])["coverage"]["split"]
    assert counts == {
        "ok": 2,
        "tiny": 0,
        "loss": 1,
        "unpublished": 2,
        "rebased": 0,
        "new": 0,
        "awaiting": 0,
    }


def test_built_split_waits_for_the_day_of_the_price(lake):
    """이익이 시세보다 하루 늦으면 다른 날끼리 나누지 않는다."""
    parts = [lake[k] for k in ("prices", "fundamentals", "flows", "sectors", "names", "foreign")]
    late = lake["eps"][lake["eps"]["date"] < AS_OF]
    built = sp.build_rows(*parts, late)
    assert _report(built, "000010")["split"]["state"] == "awaiting"


def test_built_without_foreign_holdings_says_it_is_waiting(lake):
    parts = [lake[k] for k in ("prices", "fundamentals", "flows", "sectors", "names")]
    built = sp.build_rows(*parts, None, lake["eps"])
    report = _report(built, "000010")
    assert report["foreign"]["state"] == "awaiting" and report["price"]["pctile"] is not None
    assert report["data_state"]["foreign_as_of"] is None


def test_built_price_position_uses_adjusted_prices(built, lake):
    report = _report(built, "000010")
    px = lake["prices"]
    mine = px[px["ticker"] == "000010"].set_index("date")
    window = mine.loc[mine.index >= AS_OF - pd.DateOffset(years=10), "adj_close"]
    today = window.iloc[-1]
    assert report["kind"] == "common" and report["status"] == "ok" and report["tag"] is None
    assert report["price"]["pctile"] == round(100 * float((window <= today).mean()), 1)
    # 분할 전 종가(두 배)로 쟀다면 위치가 크게 낮아진다
    raw = mine.loc[window.index, "close"]
    assert round(100 * float((raw <= today).mean()), 1) != report["price"]["pctile"]
    prior = mine.loc[mine.index <= AS_OF - pd.DateOffset(days=365), "adj_close"]
    assert report["price"]["chg_1y"] == round(today / prior.iloc[-1] - 1, 6)


def test_built_per_drops_the_loss_year(built, lake):
    report = _report(built, "000010")
    fund = lake["fundamentals"]
    mine = fund[fund["ticker"] == "000010"].set_index("date")["per"]
    window = mine[mine.index >= AS_OF - pd.DateOffset(years=10)]
    positive = window[window > 0]
    assert report["per"]["state"] == "ok"
    assert report["per"]["dropped"] == int((window <= 0).sum()) > 200
    assert report["per"]["pctile"] == round(100 * float((positive <= mine.iloc[-1]).mean()), 1)
    assert (
        report["sentence"].startswith("주가는 10년 중 ")
        and ", PER은 10년 중앙값 " in report["sentence"]
    )


def test_built_ratio_missing_on_the_last_day_is_not_filled_with_an_older_one(lake):
    fund = lake["fundamentals"]
    last = (fund["ticker"] == "000010") & (fund["date"] == fund["date"].max())
    rows = sp.build_rows(
        lake["prices"],
        fund[~last],
        *(lake[key] for key in ("flows", "sectors", "names", "foreign", "eps")),
    )
    report = _report(rows, "000010")
    assert (report["per"]["state"], report["per"]["value"]) == ("missing", None)
    assert report["pbr"]["state"] == "missing"


def test_built_short_listing_and_loss_making_per(built):
    report = _report(built, "000020")
    assert report["price"]["short"] and report["price"]["basis"] == "listing"
    assert report["per"]["state"] == "loss" and report["pbr"]["state"] == "short"
    assert report["sentence"].startswith("상장한 지 3년이 안 돼 10년 중 위치를 내지 않습니다.")


def test_built_spac_merger_cuts_the_window(built):
    report = _report(built, "000030")
    assert report["name"] == "마바산업"
    assert report["price"]["basis"] == "spac_merger" and report["price"]["origin"] == "2019-04-01"
    assert report["price"]["range52_low"] >= 5_000 and report["price"]["p05"] >= 5_000
    assert report["sentence"].startswith("주가는 2019년 스팩 합병 이후 ")


def test_built_excluded_kinds_keep_flows_with_a_tag(built):
    preferred = _report(built, "000035")
    spac = _report(built, "000040")
    for report, kind, tag in ((preferred, "preferred", "우선주"), (spac, "spac", "스팩")):
        assert report["kind"] == kind and report["tag"] == tag and report["status"] == "excluded"
        assert report["price"] is None and report["per"] is None and report["pbr"] is None
        assert report["flows"]["rows"] and report["flows"]["sentence"]


def test_built_reit_and_new_listing_ratio_states(built):
    assert _report(built, "000050")["per"]["state"] == "missing"
    assert _report(built, "000050")["sentence"].endswith("KRX가 이 종목의 PER·PBR을 내지 않습니다.")
    new = _report(built, "0009K0")
    assert new["per"]["state"] == "unpublished" and new["pbr"]["state"] == "unpublished"


def test_built_flows_skip_the_missing_day_and_zero_fill_missing_rows(built, lake):
    report = _report(built, "000010")
    flows = lake["flows"]
    mine = flows[flows["ticker"] == "000010"].set_index("date")
    sessions = pd.DatetimeIndex(sorted(flows["date"].unique()))
    last20 = sessions[-20:]
    assert (
        MISSING_FLOW_DAY not in last20 and last20[0] < MISSING_FLOW_DAY
    )  # 빠진 날을 건너뛰어 21거래일에 걸친다
    rows = {row["investor"]: row for row in report["flows"]["rows"]}
    frgn = mine["frgn_net"].reindex(last20).fillna(0.0)
    inst = mine["inst_net"].reindex(last20).fillna(0.0)
    assert rows["frgn"]["d20"] == int(frgn.sum()) and rows["frgn"]["d1"] == int(frgn.iloc[-1])
    assert rows["frgn"]["d5"] == int(frgn.iloc[-5:].sum())
    assert rows["inst"]["d20"] == int(inst.sum())
    assert report["flows"]["as_of"] == "2026-12-17" and report["flows"]["observed"] == 20
    cap = lake["prices"].set_index(["ticker", "date"]).loc[("000010", AS_OF), "mktcap"]
    assert rows["frgn"]["pct20"] == round(frgn.sum() / cap, 6)


# ---------------------------------------------------------------- 빌더·API·/data-trust


def _loaders(monkeypatch, tmp_path, lake, prices=None, foreign=True):
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    monkeypatch.setattr(bi, "_cache", {})
    seen = {}

    def load_krx_prices(start=None, end=None, tickers=None, market=None, columns=None):
        seen["prices"] = (start, columns)
        return (lake["prices"] if prices is None else prices).copy()

    def load_krx_fundamental(start=None, end=None, tickers=None, market=None, columns=None):
        if columns == ["eps"]:
            seen["eps"] = start
            return lake["eps"][lake["eps"]["date"] >= start].copy()
        seen["fundamental"] = (start, columns)
        return lake["fundamentals"].copy()

    def load_krx_foreign(start=None, end=None, tickers=None, columns=None):
        seen["foreign"] = (start, columns)
        if not foreign:
            raise FileNotFoundError("clean/krx_foreign.parquet 없음")
        return lake["foreign"].copy()

    def load_krx_sector(start=None, end=None, market=None):
        return lake["sectors"].assign(market="KOSPI", sector="기타")

    def load_krx_stock_master(asof=None):
        seen["master"] = asof
        return pd.DataFrame({"asof": [asof], "ticker": ["000010"], "name": ["가나전자홀딩스"]})

    monkeypatch.setattr(bi.qdata_api, "load_krx_prices", load_krx_prices)
    monkeypatch.setattr(bi.qdata_api, "load_krx_fundamental", load_krx_fundamental)
    monkeypatch.setattr(bi.qdata_api, "load_krx_foreign", load_krx_foreign, raising=False)
    monkeypatch.setattr(bi.qdata_api, "load_krx_sector", load_krx_sector)
    monkeypatch.setattr(bi.qdata_api, "load_krx_stock_master", load_krx_stock_master)
    storage.write_parquet(lake["flows"], "insight", "flows_by_ticker.parquet")
    return seen


def test_builder_reads_ten_years_and_the_app_flows_file(monkeypatch, tmp_path, capsys, lake):
    seen = _loaders(monkeypatch, tmp_path, lake)

    df = bi.build_stock_position()

    assert len(df) == 7 and df["as_of"].iloc[0] == "2026-12-17"
    assert seen["prices"][1] == ["market", "close", "adj_close", "mktcap"]
    assert seen["fundamental"][1] == ["per", "pbr"]
    assert seen["master"] == "2026-12-17"
    assert seen["eps"] == "2025-11-02"  # 365일 전에서 45일 더
    start = pd.Timestamp(seen["prices"][0])
    assert start <= pd.Timestamp.today() - pd.DateOffset(years=10, days=44)
    # 이름은 기준일 종목 마스터가 업종 스냅샷보다 먼저다
    assert (
        json.loads(df.loc[df["ticker"] == "000010", "report_json"].iloc[0])["name"]
        == "가나전자홀딩스"
    )
    log = capsys.readouterr().out
    assert "[stock_position] 2026-12-17 종목 7개(보통주 5, 우선주 1, 스팩 1)" in log
    assert seen["foreign"] == (seen["prices"][0], ["foreign_pct"])
    assert "외국인 보유 2026-12-17(ok 2, short 2, missing 1)" in log
    assert "1년 변화 나누기(ok 2, loss 1, unpublished 2)" in log


def test_builder_goes_on_before_foreign_holdings_are_collected(monkeypatch, tmp_path, capsys, lake):
    _loaders(monkeypatch, tmp_path, lake, foreign=False)
    df = bi.build_stock_position()
    assert _report(df, "000010")["foreign"]["state"] == "awaiting"
    assert "외국인 보유 없음(awaiting 5)" in capsys.readouterr().out


def test_builder_refuses_a_lake_too_stale_for_ten_years(monkeypatch, tmp_path, lake):
    recent = lake["prices"][lake["prices"]["date"] >= "2020-01-01"]
    _loaders(monkeypatch, tmp_path, lake, prices=recent)
    with pytest.raises(RuntimeError, match="10년 창"):
        bi.build_stock_position()


def test_builder_is_registered_and_listed_on_data_trust():
    entry = ("insight/stock_position.parquet", bi.build_stock_position, {"row_group_size": 64})
    assert entry in bi.BUILDERS
    assert overview.APP_DATASETS["stock_position"]["label"] == "종목 위치·수급"
    assert "stock_position" not in bi._EXPLICIT_ONLY


def _api(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    app = FastAPI()
    app.include_router(insight.router)
    return TestClient(app)


def test_api_answers_empty_without_a_file(monkeypatch, tmp_path):
    assert _api(monkeypatch, tmp_path).get("/insight/stock-position/005930").json() == {
        "as_of": None
    }


def test_api_reads_one_row_group_and_merges_the_common_part(monkeypatch, tmp_path, built):
    client = _api(monkeypatch, tmp_path)
    path = storage.write_parquet(built, "insight", "stock_position.parquet", row_group_size=2)
    assert pq.ParquetFile(path).num_row_groups == 4

    answer = client.get("/insight/stock-position/000030").json()

    assert answer == _report(built, "000030")
    assert answer["as_of"] == "2026-12-17" and answer["ticker"] == "000030"
    assert {
        "data_state",
        "coverage",
        "method",
        "flows_missing",
        "price",
        "per",
        "pbr",
        "flows",
    } <= set(answer)


def test_api_answers_unknown_tickers_with_the_built_date(monkeypatch, tmp_path, built):
    client = _api(monkeypatch, tmp_path)
    storage.write_parquet(built, "insight", "stock_position.parquet", row_group_size=2)
    bi._write_status(
        [
            {
                "dataset": "stock_position",
                "status": "ok",
                "as_of": "2026-12-17",
                "built_at": "2026-12-17T21:40:00+09:00",
                "row_count": 7,
                "message": "",
            }
        ]
    )

    assert client.get("/insight/stock-position/000060").json() == {
        "as_of": "2026-12-17",
        "ticker": "000060",
        "status": "unknown",
    }
    assert client.get("/insight/stock-position/00593").status_code == 422
    assert client.get("/insight/stock-position/aapl12").status_code == 422


def test_data_trust_lists_stock_position(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    bi._write_status(
        [
            {
                "dataset": "stock_position",
                "status": "ok",
                "as_of": "2026-12-17",
                "built_at": "2026-12-17T21:40:00+09:00",
                "row_count": 2771,
                "message": "",
            }
        ]
    )

    rows = {row["dataset"]: row for row in overview.get_data_status()["rows"]}

    assert rows["stock_position"]["label"] == "종목 위치·수급"
    assert rows["stock_position"]["as_of"] == "2026-12-17"
