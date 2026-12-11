"""지수·업종 장기 위치 — module/index_position, build_index_position, GET /insight/index-position (합성 데이터).

스펙: docs/superpowers/specs/2026-12-11-index-stock-position-design.md §1, §8.
"""

import json
import os
import sys

import numpy as np
import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers import insight, overview
from datastore import storage
from module import index_position as ip

_SCRIPTS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "scripts"))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

import build_insights as bi  # noqa: E402

AS_OF = "2026-12-10"
CONTRACT_KEYS = {"as_of", "data_state", "groups", "rows", "excluded", "coverage", "method"}


def _ts(day) -> pd.Timestamp:
    return pd.Timestamp(day)


def _series(start, end, values=None, skip=()) -> pd.Series:
    """평일 종가. values가 함수면 i번째 날의 값, 없으면 100 + i. skip 날짜는 휴장으로 뺀다."""
    days = pd.bdate_range(start, end)
    days = days[~days.isin(pd.to_datetime(list(skip)))] if skip else days
    if values is None:
        data = 100.0 + np.arange(len(days))
    elif callable(values):
        data = [float(values(i, day)) for i, day in enumerate(days)]
    else:
        data = list(values)
    return pd.Series(data, index=days, dtype="float64")


def _prices(series_by_code: dict) -> pd.DataFrame:
    frames = [
        pd.DataFrame({"date": s.index, "index_code": code, "close": s.to_numpy()})
        for code, s in series_by_code.items()
    ]
    return pd.concat(frames, ignore_index=True)


def _master(rows) -> pd.DataFrame:
    """rows: (code, name, market_group, launch, n_constituents)."""
    frame = pd.DataFrame(
        rows, columns=["index_code", "index_name", "market_group", "launch_date", "n_constituents"]
    )
    frame["launch_date"] = pd.to_datetime(frame["launch_date"])
    frame["n_constituents"] = frame["n_constituents"].astype("Int64")
    frame.insert(0, "asof", pd.Timestamp(AS_OF))
    return frame


# ---------------------------------------------------------------- 묶음·빼는 지수 (§1.2)


@pytest.mark.parametrize(
    "name, market, group",
    [
        ("코스피", "KOSPI", "market"),
        ("코스닥", "KOSDAQ", "market"),
        ("코스피 200", "KOSPI", "market"),
        ("코스닥 150", "KOSDAQ", "market"),
        ("KRX 100", "KRX", "market"),
        ("KRX 300", "KRX", "market"),
        ("KRX TMI", "KRX", "market"),
        ("코스피 대형주", "KOSPI", "size"),
        ("코스닥 소형주", "KOSDAQ", "size"),
        ("코스피 100", "KOSPI", "size"),
        ("코스피 50", "KOSPI", "size"),
        ("코스피 200 TOP 10", "KOSPI", "size"),
        ("코스피 200 중소형주", "KOSPI", "size"),
        ("코스피 200 초대형제외 지수", "KOSPI", "size"),
        ("코스피200제외 코스피지수", "KOSPI", "size"),
        ("KTOP 30", "KRX", "size"),
        ("KRX 초소형 TMI", "KRX", "size"),
        ("화학", "KOSPI", "kospi"),
        ("운송장비·부품", "KOSPI", "kospi"),
        ("IT 서비스", "KOSPI", "kospi"),
        ("화학", "KOSDAQ", "kosdaq"),
        ("출판·매체복제", "KOSDAQ", "kosdaq"),
        ("코스피 200 정보기술", "KOSPI", "k200"),
        ("코스피 200 철강/소재", "KOSPI", "k200"),
        ("코스피 200 경기방어소비재지수", "KOSPI", "k200"),
        ("KRX 반도체", "KRX", "krx"),
        ("KRX K콘텐츠", "KRX", "krx"),
        ("KRX 300 정보기술", "KRX", "krx"),
        ("KRX 2차전지 TOP 10 지수", "테마", "theme"),
        ("코스피 고배당 50", "테마", "theme"),
        ("코스피 200 비중상한 30%", "KOSPI", "other"),
        ("코스피 200 25/50지수", "KOSPI", "other"),
        ("코스닥 150 정보기술", "KOSDAQ", "other"),
        ("코스닥 우량기업부", "KOSDAQ", "other"),
        ("코스닥 글로벌", "KOSDAQ", "other"),
        ("코리아 밸류업 지수", "KRX", "other"),
        ("새로 생긴 지수", "KRX", "other"),
    ],
)
def test_every_index_lands_in_one_group_by_market_and_name(name, market, group):
    assert ip.classify(name, market) == group


def test_group_ids_are_the_eight_spec_groups_in_order():
    assert ip.GROUP_IDS == ("market", "size", "kospi", "kosdaq", "k200", "krx", "theme", "other")
    assert [group for group, _, _, default in ip.GROUPS if default] == ["market", "kospi", "kosdaq"]


def test_exclusion_reasons_put_mixed_first_and_keep_unknown_counts():
    assert ip.exclusion("KRX 삼성전자 SK하이닉스 미국채 혼합지수", 0) == "mixed"
    assert ip.exclusion("KRX 삼성전자 지수", 1) == "single_stock"
    assert ip.exclusion("K-샤프지수(1년)", 0) == "no_constituents"
    assert ip.exclusion("코스피", 825) is None
    assert ip.exclusion("코스피", pd.NA) is None  # 구성 종목 수를 모르면 빼지 않는다


def test_display_name_adds_the_market_only_where_the_name_lacks_it():
    assert ip.display_name("화학", "KOSPI") == "코스피 화학"
    assert ip.display_name("화학", "KOSDAQ") == "코스닥 화학"
    assert ip.display_name("코스피 200", "KOSPI") == "코스피 200"
    assert ip.display_name("KRX 반도체", "KRX") == "KRX 반도체"
    assert ip.display_name("코스피 고배당 50", "테마") == "코스피 고배당 50"


# ---------------------------------------------------------------- 정의 (§1.3)


def test_percentile_counts_window_days_at_or_below_today_including_ties():
    window = pd.Series([10.0, 12.0, 11.0, 12.0, 13.0, 12.0])
    # 12 이하: 10, 12, 11, 12, 12(오늘) → 6일 중 5일
    assert ip.percentile(window, 12.0) == pytest.approx(83.3)
    assert ip.percentile(pd.Series([5.0, 5.0, 5.0]), 5.0) == 100.0
    assert ip.percentile(pd.Series([7.0, 9.0, 8.0, 6.0]), 6.0) == 25.0


def test_launch_cut_drops_backfilled_closes_everywhere():
    as_of = _ts(AS_OF)
    launch = _ts("2020-06-01")
    # 발표 전 소급 구간은 1,000대, 발표 뒤는 100대 — 컷이 없으면 고점·평균·위치가 모두 틀린다
    closes = _series(
        "2016-01-01", AS_OF, lambda i, day: 1000 + i if day < launch else 100 + (i % 50)
    )

    stats = ip.index_stats(closes, launch, as_of)

    post = closes[closes.index >= launch]
    assert stats["window_start"] == launch
    assert stats["since_launch"] is True
    assert stats["cut"] is True
    assert stats["sessions"] == len(post)
    assert stats["high"] == post.max() and stats["high"] < 1000
    # 수준값은 2자리, 비율은 6자리, 위치는 1자리로 반올림해 낸다(화면이 그대로 쓴다)
    assert stats["mean"] == pytest.approx(post.mean(), abs=0.005)
    assert stats["median"] == pytest.approx(post.median(), abs=0.005)
    assert stats["p05"] == pytest.approx(np.percentile(post, 5), abs=0.005)
    assert stats["vs_mean"] == pytest.approx(post.iloc[-1] / post.mean() - 1, abs=1e-6)
    assert stats["pctile"] == round(100 * (post <= post.iloc[-1]).mean(), 1)
    assert stats["years"] == round((as_of - launch).days / 365.25, 1)
    assert stats["spark"]["start"] == "2020-06"


def test_full_window_is_ten_years_back_from_as_of():
    as_of = _ts(AS_OF)
    closes = _series("2010-01-04", AS_OF)

    stats = ip.index_stats(closes, _ts("1983-01-04"), as_of)

    start = as_of - pd.DateOffset(years=10)
    assert stats["window_start"] == start
    assert stats["since_launch"] is False and stats["short"] is False
    assert stats["years"] == 10.0
    assert stats["sessions"] == int((closes.index >= start).sum())
    assert stats["pctile"] == 100.0  # 오르기만 한 계열의 오늘은 창의 최고
    assert stats["from_high"] == 0.0
    window = closes[closes.index >= start]
    assert stats["first_date"] == window.index[0] and stats["first"] == window.iloc[0]
    assert stats["chg_window"] == pytest.approx(window.iloc[-1] / window.iloc[0] - 1, abs=1e-6)
    assert (stats["low_date"], stats["high_date"]) == (window.index[0], window.index[-1])


def test_short_sample_keeps_change_and_drawdown_but_not_position():
    as_of = _ts(AS_OF)
    launch = _ts("2024-12-09")
    closes = _series("2019-01-02", AS_OF, lambda i, day: 200 - (i % 30))

    stats = ip.index_stats(closes, launch, as_of)

    assert stats["short"] is True
    for key in ("pctile", "mean", "median", "p05", "vs_mean"):
        assert stats[key] is None, key
    assert stats["chg_1y"] is not None
    assert stats["from_high"] is not None and stats["from_high"] <= 0
    assert stats["range52"] is not None
    assert stats["years"] == round((as_of - launch).days / 365.25, 1)


def test_three_years_exactly_is_enough_sample():
    as_of = _ts(AS_OF)
    launch = as_of - pd.DateOffset(years=3)
    stats = ip.index_stats(_series("2020-01-01", AS_OF), launch, as_of)
    assert stats["short"] is False and stats["pctile"] is not None


def test_year_ago_uses_the_last_close_on_or_before_365_days_back():
    as_of = _ts("2026-12-07")  # 월요일 — 365일 전 2025-12-07은 일요일
    closes = _series("2024-01-01", "2026-12-07", skip=["2025-12-05"])  # 그 금요일도 휴장

    stats = ip.index_stats(closes, _ts("2000-01-04"), as_of)

    assert stats["year_ago_date"] == _ts("2025-12-04")
    expected = closes.loc[_ts("2026-12-07")] / closes.loc[_ts("2025-12-04")] - 1
    assert stats["chg_1y"] == pytest.approx(expected, abs=1e-6)


def test_year_ago_is_null_when_365_days_back_falls_before_launch():
    as_of = _ts(AS_OF)
    launch = as_of - pd.Timedelta(days=200)
    closes = _series("2023-01-02", AS_OF)  # 발표 전 소급 시세가 있어도 쓰지 않는다

    stats = ip.index_stats(closes, launch, as_of)

    assert stats["year_ago_date"] is None and stats["year_ago"] is None
    assert stats["chg_1y"] is None
    assert stats["range52_since_launch"] is True  # 52주 범위도 발표 이후만


def test_range52_is_cut_at_52_weeks_and_at_launch():
    as_of = _ts(AS_OF)
    closes = _series("2024-01-01", AS_OF, lambda i, day: 500.0 if i == 0 else 100 + (i % 20))
    # 2024-01-01의 500은 52주 밖이다
    stats = ip.index_stats(closes, _ts("1990-01-03"), as_of)
    recent = closes[closes.index >= as_of - pd.Timedelta(weeks=52)]
    today = closes.iloc[-1]
    expected = (today - recent.min()) / (recent.max() - recent.min())
    assert stats["range52"] == pytest.approx(expected, abs=1e-6)
    assert stats["range52_since_launch"] is False


def test_month_end_sparkline_ends_on_today():
    as_of = _ts("2026-03-11")
    closes = _series("2026-01-01", "2026-03-11")

    stats = ip.index_stats(closes, _ts("2025-12-15"), as_of)

    spark = stats["spark"]
    assert spark["start"] == "2026-01"
    assert spark["values"] == [
        closes[closes.index.month == 1].iloc[-1],
        closes[closes.index.month == 2].iloc[-1],
        closes.loc[as_of],
    ]


def test_month_end_sparkline_keeps_a_gap_month_as_null():
    as_of = _ts("2026-04-10")
    closes = _series("2026-01-01", "2026-04-10")
    closes = closes[closes.index.month != 2]

    spark = ip.month_end_spark(closes)

    assert spark["start"] == "2026-01"
    assert spark["values"][1] is None
    assert spark["values"][-1] == closes.iloc[-1]


def test_sparkline_points_keep_four_significant_digits():
    days = pd.to_datetime(["2026-01-30", "2026-02-27", "2026-03-31"])
    spark = ip.month_end_spark(pd.Series([2610.357, 105.234, 12345.6], index=days))
    assert spark["values"] == [2610, 105.2, 12350]


def test_no_close_on_as_of_means_no_row():
    closes = _series("2020-01-01", "2026-12-09")
    assert ip.index_stats(closes, _ts("2000-01-04"), _ts(AS_OF)) is None


# ---------------------------------------------------------------- 문장 (§1.4)


def _rows(pctiles, names=None):
    names = names or [f"지수{i}" for i in range(len(pctiles))]
    return [
        {"code": f"{i:04d}", "name": name, "pctile": p, "short": p is None}
        for i, (name, p) in enumerate(zip(names, pctiles))
    ]


def test_group_sentence_counts_the_top_and_names_the_bottom():
    rows = _rows(
        [95.0, 85.0, 79.6, 79.4, 50.0, 15.0, 3.0, None],
        ["반도체", "조선", "기계", "화학", "유통", "건설", "종이·목재", "IT 서비스"],
    )
    # 79.6 → '상위 20%'(화면과 같은 반올림), 79.4 → '상위 21%'. 표본 부족(None)은 세지 않는다.
    # 이름 안에 '·'가 있어 이름 사이는 쉼표로 나눈다.
    assert ip.group_sentence("코스피 업종", rows) == (
        "코스피 업종 7개 중 3개가 10년 범위 상위 20%에 있습니다. 하위 20%는 종이·목재, 건설 2개입니다."
    )


def test_group_sentence_lists_at_most_three_bottom_names():
    rows = _rows([90.0, 1.0, 2.0, 3.0, 4.0], ["가", "나", "다", "라", "마"])
    assert ip.group_sentence("KRX 업종", rows) == (
        "KRX 업종 5개 중 1개가 10년 범위 상위 20%에 있습니다. 하위 20%는 나, 다, 라 등 4개입니다."
    )


def test_group_sentence_says_all_and_none():
    assert ip.group_sentence("시장 지수", _rows([99.0, 97.5, 90.1])) == (
        "시장 지수 3개 모두 10년 범위 상위 20%에 있습니다."
    )
    assert ip.group_sentence("테마 지수", _rows([60.0, 40.0])) == (
        "테마 지수 2개 중 10년 범위 상위 20%에 있는 지수는 없습니다. "
        "하위 20%에 있는 지수도 없습니다."
    )
    assert ip.group_sentence("기타 지수", _rows([None, None])) == (
        "기타 지수 2개 모두 표본이 3년보다 짧아 10년 중 위치를 내지 않았습니다."
    )
    assert ip.group_sentence("규모 지수", []) is None


# ---------------------------------------------------------------- 보고서 (§1.4·§1.5)

MASTER_ROWS = [
    ("1001", "코스피", "KOSPI", "1983-01-04", 825),
    ("1008", "화학", "KOSPI", "1983-01-04", 102),
    ("1046", "IT 서비스", "KOSPI", "2024-12-09", 25),
    ("2001", "코스닥", "KOSDAQ", "1997-01-03", 1813),
    ("2065", "화학", "KOSDAQ", "1997-01-03", 125),
    ("1152", "코스피 200 중공업", "KOSPI", "2011-04-01", 17),
    ("5044", "KRX 반도체", "KRX", "2006-01-23", 21),
    ("5302", "코리아 밸류업 지수", "KRX", "2024-09-30", 100),
    ("5412", "KRX 2차전지 TOP 10 지수", "테마", "2020-09-07", 10),
    ("1002", "코스피 대형주", "KOSPI", "2003-02-17", 100),
    ("1925", "KRX 삼성전자 지수", "KRX", "2026-05-18", 1),
    ("1939", "K-샤프지수(1년)", "KRX", "2026-06-29", 0),
    ("5457", "KRX 삼성전자 SK하이닉스 미국채 혼합지수", "테마", "2026-04-13", 0),
    ("9001", "멈춘 지수", "KRX", "2010-01-04", 30),
]


@pytest.fixture
def lake():
    """합성 레이크: 마스터 14행(뺄 것 4개 포함)과 2015년부터의 종가."""
    master = _master(MASTER_ROWS)
    rng = np.random.default_rng(7)
    series = {}
    for code, *_ in MASTER_ROWS:
        if code == "9001":
            series[code] = _series("2015-01-01", "2026-11-30")  # as_of 종가가 없다
            continue
        steps = rng.normal(0.0004, 0.01, len(pd.bdate_range("2015-01-01", AS_OF)))
        series[code] = _series(
            "2015-01-01", AS_OF, lambda i, day, s=steps: 1000 * np.exp(s[: i + 1].sum())
        )
    # 코스닥 화학만 마지막 날 급락 — 같은 이름의 코스피 화학과 숫자가 달라야 한다
    series["2065"].iloc[-1] = series["2065"].min() * 0.9
    series["8888"] = _series("2020-01-01", AS_OF)  # 마스터에 없는 시세
    return master, _prices(series)


def test_report_accounts_for_every_master_row_exactly_once(lake):
    master, prices = lake

    report = ip.build_report(master, prices)

    shown = [row["code"] for row in report["rows"]]
    excluded = [row["code"] for row in report["excluded"]]
    assert len(shown) == len(set(shown))
    assert set(shown).isdisjoint(excluded)
    assert sorted(shown + excluded) == sorted(master["index_code"])
    assert all(row["group"] in ip.GROUP_IDS for row in report["rows"])
    assert sum(group["count"] for group in report["groups"]) == len(shown)
    coverage = report["coverage"]
    assert coverage["master"] == 14 and coverage["shown"] == 10
    assert coverage["excluded"] == {
        "mixed": 1,
        "single_stock": 1,
        "no_constituents": 1,
        "no_launch": 0,
        "no_price": 1,
    }
    assert coverage["prices_without_master"] == 1
    assert {row["code"]: row["reason"] for row in report["excluded"]} == {
        "1925": "single_stock",
        "1939": "no_constituents",
        "5457": "mixed",
        "9001": "no_price",
    }


def test_report_keeps_same_name_indices_of_two_markets_apart(lake):
    master, prices = lake

    rows = {row["code"]: row for row in ip.build_report(master, prices)["rows"]}

    kospi, kosdaq = rows["1008"], rows["2065"]
    assert (kospi["name"], kosdaq["name"]) == ("화학", "화학")
    assert (kospi["group"], kosdaq["group"]) == ("kospi", "kosdaq")
    assert (kospi["display_name"], kosdaq["display_name"]) == ("코스피 화학", "코스닥 화학")
    assert kosdaq["pctile"] == pytest.approx(round(100 / kosdaq["sessions"], 1))
    assert kospi["close"] != kosdaq["close"]


def test_report_as_of_is_the_last_trading_date_in_the_data(lake):
    master, prices = lake
    report = ip.build_report(master, prices)
    assert report["as_of"] == AS_OF
    assert set(report) == CONTRACT_KEYS
    assert report["data_state"] == {"status": "confirmed", "source": "KRX", "cadence": "매일 21시"}


def test_report_groups_carry_defaults_counts_and_sentences(lake):
    master, prices = lake

    report = ip.build_report(master, prices)

    groups = {group["id"]: group for group in report["groups"]}
    assert list(groups) == list(ip.GROUP_IDS)
    assert [g for g in groups if groups[g]["default"]] == ["market", "kospi", "kosdaq"]
    assert groups["kospi"]["count"] == 2 and groups["kospi"]["short"] == 1
    assert groups["kospi"]["sentence"].startswith("코스피 업종 1개 중 ")
    assert groups["other"]["count"] == 1 and groups["other"]["short"] == 1
    assert groups["k200"]["label"] == "코스피 200 섹터"
    assert all(group["rule"] for group in groups.values())
    short = [row["code"] for row in report["rows"] if row["short"]]
    assert sorted(short) == ["1046", "5302"]
    assert report["coverage"]["short"] == 2
    # 표시하는 지수 가운데 10년 창 안에 발표 전 시세가 있던 것: 1046·5302·5412(2015년부터 시세가 있다)
    assert report["coverage"]["cut_before_launch"] == 3


def test_report_rows_are_sorted_by_group_then_position(lake):
    master, prices = lake
    rows = ip.build_report(master, prices)["rows"]
    order = [ip.GROUP_IDS.index(row["group"]) for row in rows]
    assert order == sorted(order)
    for group in ip.GROUP_IDS:
        ranked = [row["pctile"] for row in rows if row["group"] == group and not row["short"]]
        assert ranked == sorted(ranked, reverse=True)


def test_report_json_is_strict_json(lake):
    master, prices = lake
    text = ip.report_json(ip.build_report(master, prices))
    assert "NaN" not in text
    json.loads(text)


def test_duplicate_prices_or_master_rows_fail_loudly(lake):
    master, prices = lake
    with pytest.raises(ValueError, match="중복"):
        ip.build_report(pd.concat([master, master.iloc[:1]]), prices)
    with pytest.raises(ValueError, match="중복"):
        ip.build_report(master, pd.concat([prices, prices.iloc[:1]]))


# ---------------------------------------------------------------- 빌더·상태표·API (§1.5)


def _loaders(monkeypatch, lake, master_days=(AS_OF,)):
    master, prices = lake
    seen = {"master": [], "prices": []}

    def load_krx_index_master(asof=None):
        seen["master"].append(asof)
        if asof is None or asof not in master_days:
            return master.iloc[0:0]
        return master.assign(asof=pd.Timestamp(asof))

    def load_krx_index_prices(start=None, end=None, codes=None):
        seen["prices"].append((start, end, codes))
        rows = prices
        if start is not None:
            rows = rows[rows["date"] >= pd.Timestamp(start)]
        if end is not None:
            rows = rows[rows["date"] <= pd.Timestamp(end)]
        if codes is not None:
            rows = rows[rows["index_code"].isin(codes)]
        return rows.assign(open=rows["close"], high=rows["close"], low=rows["close"]).reset_index(
            drop=True
        )

    monkeypatch.setattr(bi.qdata_api, "load_krx_index_master", load_krx_index_master)
    monkeypatch.setattr(bi.qdata_api, "load_krx_index_prices", load_krx_index_prices)
    return seen


def test_builder_writes_one_row_from_the_as_of_snapshot(monkeypatch, capsys, lake):
    seen = _loaders(monkeypatch, lake)

    df = bi.build_index_position()

    assert list(df.columns) == ["as_of", "calculation_version", "report_json"]
    assert len(df) == 1 and df["as_of"].iloc[0] == AS_OF
    assert df["calculation_version"].iloc[0] == "kr_index_position_v1"
    report = json.loads(df["report_json"].iloc[0])
    assert set(report) == CONTRACT_KEYS
    assert seen["master"] == [AS_OF]
    # 코스피 시세로 마지막 거래일을 찾고(벽시계를 쓰지 않는다), 그날 − 10년부터 전부 읽는다
    assert seen["prices"] == [(None, None, ["1001"]), ("2016-12-10", None, None)]
    assert report["coverage"]["master_asof"] == AS_OF
    log = capsys.readouterr().out
    assert "[index_position] 2026-12-10 지수 14개 중 표시 10개" in log


def test_builder_falls_back_to_the_latest_snapshot_before_as_of(monkeypatch, lake):
    seen = _loaders(monkeypatch, lake, master_days=("2026-12-08",))

    report = json.loads(bi.build_index_position()["report_json"].iloc[0])

    assert seen["master"] == [AS_OF, "2026-12-09", "2026-12-08"]
    assert report["coverage"]["master_asof"] == "2026-12-08"


def test_builder_refuses_without_any_snapshot(monkeypatch, lake):
    _loaders(monkeypatch, lake, master_days=())
    with pytest.raises(RuntimeError, match="지수 마스터"):
        bi.build_index_position()


def test_builder_is_registered_and_listed_on_data_trust():
    assert ("insight/index_position.parquet", bi.build_index_position, {}) in bi.BUILDERS
    assert overview.APP_DATASETS["index_position"]["label"] == "지수·업종 장기 위치"
    assert "index_position" not in bi._EXPLICIT_ONLY


def _api(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    app = FastAPI()
    app.include_router(insight.router)
    return TestClient(app)


def test_api_answers_empty_without_a_file(monkeypatch, tmp_path):
    assert _api(monkeypatch, tmp_path).get("/insight/index-position").json() == {"as_of": None}


def test_api_passes_the_report_through(monkeypatch, tmp_path, lake):
    _loaders(monkeypatch, lake)
    df = bi.build_index_position()
    client = _api(monkeypatch, tmp_path)
    storage.write_parquet(df, "insight", "index_position.parquet")

    assert client.get("/insight/index-position").json() == json.loads(df["report_json"].iloc[0])


def test_data_trust_lists_index_position(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    bi._write_status(
        [
            {
                "dataset": "index_position",
                "status": "ok",
                "as_of": AS_OF,
                "built_at": "2026-12-10T21:40:00+09:00",
                "row_count": 1,
                "message": "",
            }
        ]
    )

    rows = {row["dataset"]: row for row in overview.get_data_status()["rows"]}

    assert rows["index_position"]["label"] == "지수·업종 장기 위치"
    assert rows["index_position"]["as_of"] == AS_OF
