"""국내 ETF 주간 자금흐름 — module/etf_flows, build_etf_flows, GET /insight/etf-flows (합성 데이터).

스펙: docs/superpowers/specs/2026-12-10-kr-etf-weekly-flows-design.md §4·§5·§7·§9.
"""

import json
import os
import sys

import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers import insight, overview
from datastore import storage
from module import etf_flows as ef

_SCRIPTS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "scripts"))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

import build_insights as bi  # noqa: E402

CONTRACT_KEYS = {
    "as_of",
    "week",
    "partial",
    "data_state",
    "total",
    "weekly",
    "buckets",
    "top",
    "leverage",
    "maturing",
    "sentences",
    "coverage",
}
MINUS = "−"


def _days(*dates):
    return pd.DatetimeIndex(pd.to_datetime(list(dates)))


def _panel(rows):
    return pd.DataFrame(rows, columns=["date", "ticker", "shares", "nav"]).assign(
        date=lambda frame: pd.to_datetime(frame["date"])
    )


def _flow(daily, day, ticker):
    hit = daily[(daily["date"] == pd.Timestamp(day)) & (daily["ticker"] == ticker)]
    return float(hit["flow"].sum()) if len(hit) else None


# ---------------------------------------------------------------- 일별 흐름 (§4)


def test_listing_day_is_a_creation_but_the_panel_first_day_is_not():
    days = _days("2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08")
    panel = _panel(
        [
            ("2026-01-05", "A", 100, 10.0),
            ("2026-01-06", "A", 100, 10.0),
            ("2026-01-07", "A", 150, 12.0),
            ("2026-01-08", "A", 150, 12.5),
            ("2026-01-07", "B", 50, 20.0),
            ("2026-01-08", "B", 60, 20.0),
        ]
    )
    last_seen = pd.Series(pd.to_datetime(["2026-01-08", "2026-01-08"]), index=["A", "B"])

    daily, counts = ef.daily_flows(panel, days, ["A"], last_seen)

    assert _flow(daily, "2026-01-05", "A") == 0  # 패널 첫날에 이미 있던 ETF — 상장이 아니다
    assert _flow(daily, "2026-01-07", "A") == 50 * 12.0  # Δ좌수 × 그날 NAV
    assert _flow(daily, "2026-01-08", "A") == 0  # NAV만 오른 날은 흐름이 아니다
    assert _flow(daily, "2026-01-07", "B") == 50 * 20.0  # 상장 첫날 좌수 × NAV 전체가 설정
    assert _flow(daily, "2026-01-08", "B") == 10 * 20.0
    assert counts == {"listings": 1, "delistings": 0, "split_guard": 0}


def test_delisting_counts_the_last_aum_as_an_outflow_on_the_next_session():
    days = _days("2026-06-25", "2026-06-26", "2026-06-29", "2026-06-30")
    panel = _panel(
        [
            ("2026-06-25", "A", 100, 10.0),
            ("2026-06-26", "A", 100, 10.0),
            ("2026-06-29", "A", 100, 10.0),
            ("2026-06-30", "A", 100, 10.0),
            ("2026-06-25", "M", 30, 1_000.0),
            ("2026-06-26", "M", 20, 1_001.0),
        ]
    )
    last_seen = pd.Series(pd.to_datetime(["2026-06-30", "2026-06-26"]), index=["A", "M"])

    daily, counts = ef.daily_flows(panel, days, ["A", "M"], last_seen)

    assert _flow(daily, "2026-06-26", "M") == -10 * 1_001.0
    assert _flow(daily, "2026-06-29", "M") == -20 * 1_001.0  # 금요일 상장폐지 → 월요일 환매
    assert _flow(daily, "2026-06-30", "M") is None
    assert counts["delistings"] == 1


def test_split_guard_zeroes_the_day_and_counts_it_both_ways():
    days = _days("2026-03-02", "2026-03-03", "2026-03-04", "2026-03-05")
    panel = _panel(
        [
            ("2026-03-02", "S", 100, 50.0),
            ("2026-03-03", "S", 200, 25.0),  # 1:2 분할 — 좌수 ×2, NAV ×0.5
            ("2026-03-04", "S", 100, 50.0),  # 2:1 병합 — 좌수 ×0.5, NAV ×2
            ("2026-03-05", "S", 200, 45.0),  # 좌수 ×2지만 NAV ×0.9 — 진짜 설정
        ]
    )
    last_seen = pd.Series(pd.to_datetime(["2026-03-05"]), index=["S"])

    daily, counts = ef.daily_flows(panel, days, ["S"], last_seen)

    assert _flow(daily, "2026-03-03", "S") == 0
    assert _flow(daily, "2026-03-04", "S") == 0
    assert _flow(daily, "2026-03-05", "S") == 100 * 45.0
    assert counts["split_guard"] == 2


# ---------------------------------------------------------------- 보고 주 (§4)


def _week(period):
    return None if period is None else period.end_time.strftime("%Y-%m-%d")


def test_report_week_is_the_last_finished_week():
    # 금요일 자료까지 → 그 주가 보고 주이고 진행 중인 주가 없다
    friday = pd.bdate_range("2026-11-23", "2026-12-04")
    assert [_week(p) for p in ef.complete_week(friday)] == ["2026-12-04", None]

    # 목요일 자료까지 → 지난주가 보고 주, 이번 주는 진행 중
    thursday = pd.bdate_range("2026-11-23", "2026-12-10")
    assert [_week(p) for p in ef.complete_week(thursday)] == ["2026-12-04", "2026-12-11"]

    # 금요일이 휴장인 주 — 목요일까지로는 아직 진행 중, 다음 주 첫 거래일 자료가 들어와야 끝난다
    holiday = pd.bdate_range("2026-11-23", "2026-12-03")
    assert [_week(p) for p in ef.complete_week(holiday)] == ["2026-11-27", "2026-12-04"]
    monday = holiday.append(pd.DatetimeIndex(["2026-12-07"]))
    assert [_week(p) for p in ef.complete_week(monday)] == ["2026-12-04", "2026-12-11"]


# ---------------------------------------------------------------- 분류 (§4)

CLASSIFIED = [
    # 스펙이 고정한 대표 ETF
    ("KODEX 200", "코스피 200", False, False, "equity_kr_broad"),
    ("KODEX 머니마켓액티브", "KAP MMF 지수(TR)", False, False, "money"),
    (
        "KODEX CD1년금리플러스액티브(합성)",
        "KAP 1년은행 CD+추가금리 지수(총수익지수)",
        False,
        False,
        "money",
    ),
    (
        "RISE 삼성전자SK하이닉스채권혼합50",
        "KAP 삼성전자SK하이닉스채권혼합50 지수",
        False,
        False,
        "mixed",
    ),
    (
        "ACE 미국30년국채액티브(H)",
        "Bloomberg U.S Treasury 20+ Year Total Return Index",
        False,
        False,
        "bond_foreign",
    ),
    (
        "KODEX 미국AI전력핵심인프라",
        "iSelect 미국AI전력핵심인프라 지수(Price Return)",
        False,
        False,
        "equity_foreign",
    ),
    (
        "RISE 미국S&P500엔화노출(합성 H)",
        "S&P500 Yen Hedged Index(PR)",
        False,
        False,
        "equity_foreign",
    ),
    ("TIGER 배당커버드콜액티브", "코스피 200 커버드콜 5% OTM", False, False, "equity_kr_broad"),
    ("TIGER 200 IT", "코스피 200 정보기술", False, False, "equity_kr_theme"),
    # 나머지 자산군
    (
        "KODEX 26-12 회사채(AA-이상)액티브",
        "KAP 26-12 회사채 총수익 지수(AA-이상)",
        False,
        False,
        "bond_kr",
    ),
    ("ACE KRX금현물", "KRX 금현물지수", False, False, "commodity"),
    ("KODEX 미국달러선물", "미국달러선물지수", False, False, "currency"),
    ("TIGER 미국MSCI리츠(합성 H)", "MSCI US REIT Index", False, False, "reit"),
    ("KODEX 코스닥150", "코스닥 150", False, False, "equity_kr_broad"),
    (
        "TIGER 200타겟위클리커버드콜",
        "코스피 200 타겟 7% 위클리 커버드콜 지수",
        False,
        False,
        "equity_kr_broad",
    ),
    ("TIGER 미국S&P500", "S&P 500", False, False, "equity_foreign"),
    ("KODEX 레버리지", "코스피 200", True, False, "leverage"),
    ("KODEX 200선물인버스2X", "코스피 200 선물지수", True, True, "inverse"),
    ("KODEX 인버스", "코스피 200 선물지수", False, True, "inverse"),
    # 해외 낱말을 품은 국내 표기 — 해외로 잡지 않는다
    (
        "TIGER 200커뮤니케이션서비스",
        "코스피 200 커뮤니케이션서비스",
        False,
        False,
        "equity_kr_theme",
    ),
    ("1Q K반도체TOP2+", "NICE K반도체 TOP2 MAX+ 지수", False, False, "equity_kr_theme"),
    ("TIGER Fn메타버스", "FnGuide 메타버스테마 지수", False, False, "equity_kr_theme"),
    ("HANARO 탄소효율그린뉴딜", "KRX/S&P 탄소효율 그린뉴딜지수", False, False, "equity_kr_theme"),
    ("KIWOOM 코리아테크TOP10", "Solactive K-TechTOP10 Index(PR)", False, False, "equity_kr_theme"),
    (
        "TIGER 중기종합채권(A-이상)액티브",
        "NICE 중기종합채권(A-이상)(총수익지수)",
        False,
        False,
        "bond_kr",
    ),
    # 해외 낱말보다 먼저 원자재로 잡는 것
    ("TIGER 은액티브", "ICE Silver Spot 지수 (시장가격)", False, False, "commodity"),
    ("KODEX 콩선물(H)", "S&P GSCI Soybeans Index(TR)", False, False, "commodity"),
    # 만기 자동연장 채권은 이름에 YY-MM이 없어도 국내 채권
    (
        "TIGER 12월자동연장금융채(AA-이상)액티브",
        "KIS 12월 만기 자동연장금융채(AA-이상) 총수익지수",
        False,
        False,
        "bond_kr",
    ),
]


@pytest.mark.parametrize("name, index_name, lev, inv, expected", CLASSIFIED)
def test_classify_pins_representative_etfs(name, index_name, lev, inv, expected):
    assert ef.classify(name, index_name, lev, inv) == expected


def test_classify_falls_back_to_theme_and_never_leaves_a_bucket_empty():
    assert ef.classify("KODEX 2차전지산업", "FnGuide 2차전지 산업 지수", False, False) == (
        "equity_kr_theme"
    )
    assert ef.classify("이름만", None, False, False) == "equity_kr_theme"
    assert {ef.classify(*row[:4]) for row in CLASSIFIED} <= set(ef.BUCKET_IDS)


@pytest.mark.parametrize(
    "name, index_name, lev, inv, expected",
    [
        ("KODEX 레버리지", "코스피 200", True, False, "k200_lev"),
        ("TIGER 200선물레버리지", "코스피 200 선물지수", True, False, "k200_lev"),
        ("KODEX 코스닥150레버리지", "코스닥 150", True, False, "kq150_lev"),
        ("RISE 코스닥150선물레버리지", "F-코스닥150 지수", True, False, "kq150_lev"),
        ("RISE 삼성전자단일종목레버리지", "KRX 삼성전자 지수", True, False, "single_lev"),
        ("TIGER 200IT레버리지", "코스피 200 정보기술", True, False, "other_lev"),
        ("KIWOOM 미국달러선물레버리지", "미국달러선물지수", True, False, "other_lev"),
        ("KODEX 인버스", "코스피 200 선물지수", False, True, "k200_inv"),
        ("KODEX 200선물인버스2X", "코스피 200 선물지수", True, True, "k200_inv2x"),
        ("KODEX 코스닥150선물인버스", "F-코스닥150 지수", False, True, "kq150_inv"),
        ("PLUS 삼성전자선물단일종목인버스2X", "KRX 삼성전자 선물 지수", True, True, "other_inv"),
        ("KODEX 200", "코스피 200", False, False, None),
    ],
)
def test_lev_group_compares_the_normalised_index_name(name, index_name, lev, inv, expected):
    assert ef.lev_group(name, index_name, lev, inv) == expected


# ---------------------------------------------------------------- 누적·백분위·연속 (§4)


def test_streak_counts_signed_weeks_and_breaks_at_zero():
    assert ef.streak([5, -1, -2, -3]) == -3
    assert ef.streak([3, 1, 0, 2, 4]) == 2
    assert ef.streak([1, 2, 0]) == 0
    assert ef.streak([]) == 0


def test_percentile_needs_fifty_two_weeks():
    assert ef.percentile(range(51), 10) == (None, 51)
    assert ef.percentile(range(52), 10) == (pytest.approx(100 * 11 / 52, abs=0.05), 52)
    assert ef.percentile(range(60), None) == (None, 60)


def test_ranked_ratio_drops_small_bases_and_the_report_week_from_the_sample():
    weeks = pd.period_range("2025-01-10", periods=70, freq="W-FRI")
    flows = pd.Series(1e9, index=weeks)
    aum = pd.Series(2e11, index=weeks)
    aum.iloc[:10] = 5e10  # 1,000억 미만 바탕 — 그다음 주들은 분포에서 빠진다
    flows.iloc[-1] = 4e9

    out = ef.ranked_ratio(flows, aum, 1)
    # 70주 중 첫 주(바탕 없음)·바탕이 작은 다음 10주·보고 주를 빼면 58주
    assert out == {"ratio": 0.02, "pctile": 100.0, "sample": 58}

    aum.iloc[-2] = 9e10  # 보고 주의 바탕이 1,000억 미만이면 비율만 낸다(표본은 그대로 낸다)
    out = ef.ranked_ratio(flows, aum, 1)
    assert out["pctile"] is None and out["sample"] == 58
    assert out["ratio"] == pytest.approx(4e9 / 9e10, abs=1e-6)

    short = ef.ranked_ratio(flows.iloc[-40:], pd.Series(2e11, index=weeks[-40:]), 1)
    assert short["pctile"] is None and short["sample"] == 38  # 표본 52주 미만


# ---------------------------------------------------------------- 청산 진행도 (§4)


def test_units_index_uses_today_nav_and_reports_the_peak_day():
    panel = _panel(
        [
            ("2026-01-05", "L1", 100, 10.0),
            ("2026-01-06", "L1", 120, 8.0),
            ("2026-01-07", "L1", 90, 30.0),
            ("2026-01-05", "L2", 10, 50.0),
            ("2026-01-06", "L2", 10, 55.0),  # 다음 날 상장폐지 — 마지막 NAV(55)로 환산
            ("2026-01-05", "X", 1_000, 1.0),  # 묶음 밖
        ]
    )
    group_of = pd.Series({"L1": "k200_lev", "L2": "k200_lev"})
    nav_now = pd.Series({"L1": 30.0, "L2": 55.0, "X": 1.0})

    units = ef.units_index(panel, group_of, nav_now, pd.Timestamp("2026-01-01"))["k200_lev"]

    assert units.tolist() == [100 * 30 + 10 * 55, 120 * 30 + 10 * 55, 90 * 30]
    change, peak = ef.peak_change(units)
    assert peak == pd.Timestamp("2026-01-06")
    assert change == round(2700 / 4150 - 1, 3)
    assert ef.peak_change(pd.Series([0.0, 0.0])) == (None, None)


# ---------------------------------------------------------------- 만기 (§4)


def test_maturing_reads_yy_mm_for_this_and_next_month_only():
    as_of = pd.Timestamp("2026-12-09")
    alive = pd.DataFrame(
        {
            "name": [
                "KODEX 26-12 회사채(AA-이상)액티브",
                "HK 27-01 은행채액티브",
                "RISE 27-02 국고채",
                "TIGER 12월자동연장금융채(AA-이상)액티브",
                "ACE 11월만기자동연장회사채AA-이상액티브",
                "KODEX 2026-12 회사채",
                "SOL 26-13 이상한채",
            ],
            "aum": [1.5e11, 1.2e11, 9e10, 4e11, 3e11, 1e10, 1e10],
        },
        index=["a", "b", "c", "d", "e", "f", "g"],
    )

    rows = ef.maturing(alive, as_of)

    assert [(row["ticker"], row["month"]) for row in rows] == [("a", "2026-12"), ("b", "2027-01")]
    assert ef.maturity_month("TIGER 12월자동연장금융채(AA-이상)액티브") is None
    assert ef.maturity_month("KODEX 26-12 회사채(AA-이상)액티브") == "2026-12"


# ---------------------------------------------------------------- 문장 (§5)


def _rows(*items):
    labels = dict(ef.BUCKETS)
    return [
        {"id": bucket, "label": labels[bucket], "w1": w1, "streak": streak}
        for bucket, w1, streak in items
    ]


def test_headline_formats_amounts_and_names_the_leaders():
    week = {"start": "2026-11-30", "end": "2026-12-04", "word": "지난주"}
    as_of = pd.Timestamp("2026-12-09")
    rows = _rows(
        ("equity_foreign", 6.731e11, 38), ("equity_kr_theme", -4.388e11, -3), ("money", 0, 0)
    )

    line = ef.headline(week, 1.2803e11, rows, as_of)
    assert line == (
        "지난주(11월 30일~12월 4일) 국내 ETF에 +1,280억 순유입. "
        f"해외 주식 +6,731억, 국내 주식 · 업종·테마 {MINUS}4,388억."
    )

    line = ef.headline({**week, "start": "2025-12-29", "end": "2026-01-02"}, -1.26e12, rows, as_of)
    assert line.startswith(f"지난주(2025년 12월 29일~1월 2일) 국내 ETF에서 {MINUS}1.3조 순유출.")

    nothing = ef.headline(week, 0, _rows(("money", 0, 0)), as_of)
    assert nothing == "지난주(11월 30일~12월 4일) 국내 ETF에 0억 순유입."


def test_streak_sentence_only_for_the_leaders_with_four_weeks_or_more():
    rows = _rows(("equity_foreign", 9e11, 5), ("money", 1e11, 12), ("bond_kr", -2e11, -4))
    assert ef.streak_sentences(rows) == [
        "해외 주식은 5주 연속 유입입니다.",
        "국내 채권은 4주 연속 유출입니다.",
    ]
    assert ef.streak_sentences(_rows(("equity_foreign", 9e11, 3), ("bond_kr", -2e11, -1))) == []


def test_reversal_sentences_keep_the_two_longest_prior_runs():
    rows = _rows(
        ("leverage", -2e9, -1),
        ("money", 5e9, 1),
        ("bond_kr", -1e9, -1),
        ("reit", 3e8, 1),
        ("equity_foreign", 0, 0),
    )
    before = {"leverage": 6, "money": -4, "bond_kr": 7, "reit": 3, "equity_foreign": 9}

    assert ef.reversal_sentences(rows, before) == [
        "국내 채권이 7주 연속 유입 뒤 유출로 돌았습니다.",
        "레버리지가 6주 연속 유입 뒤 유출로 돌았습니다.",
    ]
    assert ef.reversal_sentences(rows, {"money": -4}) == [
        "금리·단기자금이 4주 연속 유출 뒤 유입으로 돌았습니다."
    ]


def test_leverage_sentence_follows_the_template_and_its_edge_cases():
    as_of = pd.Timestamp("2026-12-09")

    def group(label, aum, change, day):
        return {"label": label, "aum": aum, "peak_change": change, "peak_date": day}

    groups = [
        group("코스피200 레버리지", 4.2e12, -0.187, "2025-12-19"),
        group("코스닥150 인버스", 1.9e11, -0.393, "2026-03-12"),
        group("업종·해외 레버리지", 3.8e12, -0.012, "2026-11-30"),
        group("코스피200 인버스2X", 9e10, -0.5, "2026-06-25"),  # 1,000억 미만 — 세지 않는다
    ]
    assert ef.leverage_sentence(groups, as_of) == (
        "코스닥150 인버스는 좌수가 52주 고점(3월 12일)보다 39.3% 적고, "
        f"업종·해외 레버리지는 고점 근처({MINUS}1.2%)입니다."
    )
    assert ef.leverage_sentence(groups[:2], as_of) == (
        "코스닥150 인버스는 좌수가 52주 고점(3월 12일)보다 39.3% 적고, "
        "가장 덜 줄어든 코스피200 레버리지도 고점(2025년 12월 19일)보다 18.7% 적습니다."
    )
    assert ef.leverage_sentence(groups[2:], as_of) == (
        f"업종·해외 레버리지는 좌수가 52주 고점 근처({MINUS}1.2%)입니다."
    )
    assert ef.leverage_sentence(groups[3:], as_of) is None


def test_josa_follows_the_last_syllable_before_a_parenthesis():
    assert ef._josa("해외 주식", "은", "는") == "은"
    assert ef._josa("레버리지", "이", "가") == "가"
    assert ef._josa("코스피200 인버스2X", "은", "는") == "는"
    assert ef._josa("그 밖의 인버스(채권·달러·원유·해외·단일종목)", "은", "는") == "는"
    assert ef._josa("TDF", "은", "는") == "은(는)"


# ---------------------------------------------------------------- 보고서 전체 (합성 레이크)

AS_OF = "2026-12-09"
SESSIONS = pd.bdate_range("2025-01-06", AS_OF)
ETFS = {
    # ticker: (name, index_name, is_leveraged, is_inverse)
    "069500": ("KODEX 200", "코스피 200", False, False),
    "360750": ("TIGER 미국S&P500", "S&P 500", False, False),
    "122630": ("KODEX 레버리지", "코스피 200", True, False),
    "114800": ("KODEX 인버스", "코스피 200 선물지수", False, True),
    "0000Y0": (
        "HK 26-12 회사채(AA-이상)액티브",
        "KAP 26-12 회사채 총수익 지수(AA-이상)",
        False,
        False,
    ),
    "0136A0": (
        "TIGER 12월자동연장금융채(AA-이상)액티브",
        "KIS 12월 만기 자동연장금융채(AA-이상) 총수익지수",
        False,
        False,
    ),
    "0OLD00": ("KODEX 25-06 국고채", "KAP 25-06 국고채 지수", False, False),
    "0MMF00": ("KODEX 머니마켓액티브", "KAP MMF 지수(TR)", False, False),
}
LEV_INFLOW_MONDAYS = pd.DatetimeIndex(
    ["2026-10-19", "2026-10-26", "2026-11-02", "2026-11-09", "2026-11-16", "2026-11-23"]
)


def _shares(ticker, day):
    """합성 좌수 경로 — 아래 테스트의 기대값은 전부 이 규칙에서 나온다."""
    if ticker == "069500":  # 둘째 주부터 매주 월요일 +10만 좌 × 1만원 = +10억
        return 2e7 + 1e5 * ((SESSIONS[: SESSIONS.get_loc(day) + 1].dayofweek == 0).sum() - 1)
    if ticker == "122630":  # 6주 연속 +20억 → 보고 주 −20억 → 이번 주 −40억
        shares = 1e7 + 1e5 * (LEV_INFLOW_MONDAYS <= day).sum()
        if day >= pd.Timestamp("2026-11-30"):
            shares -= 1e5
        if day >= pd.Timestamp("2026-12-07"):
            shares -= 2e5
        return shares
    if ticker == "114800":  # 2026-06-01 −600만 좌 × 5천원 = −300억
        return 3.6e7 if day < pd.Timestamp("2026-06-01") else 3e7
    return {"360750": 3e7, "0000Y0": 1e6, "0136A0": 4e6, "0OLD00": 2e6, "0MMF00": 5e6}[ticker]


def _nav(ticker, i):
    if ticker == "360750":  # 가격만 오른다(거래일마다 +10원) — 가격 효과의 유일한 원천
        return 1e4 + 10 * i
    return {"122630": 2e4, "114800": 5e3}.get(ticker, 1e4)


def _alive(ticker, day):
    if ticker == "0000Y0":
        return day >= pd.Timestamp("2026-03-02")
    if ticker == "0OLD00":
        return day <= pd.Timestamp("2025-06-27")
    if ticker == "0MMF00":
        return day >= pd.Timestamp("2026-12-01")
    return True


def _lake():
    meta, prices = [], []
    for i, day in enumerate(SESSIONS):
        for ticker, (name, index_name, lev, inv) in ETFS.items():
            if not _alive(ticker, day):
                continue
            meta.append(
                {
                    "date": day,
                    "ticker": ticker,
                    "name": name,
                    "index_name": index_name,
                    "index_kind": None,
                    "aum": 0,  # 레이크 순자산총액은 쓰지 않는다
                    "mktcap": 0,
                    "shares": _shares(ticker, day),
                    "is_leveraged": lev,
                    "is_inverse": inv,
                }
            )
            nav = _nav(ticker, i)
            if ticker == "360750" and day == pd.Timestamp("2025-03-12"):
                nav = float("nan")  # NAV 없는 날 하나 — 빼고 센다
            prices.append(
                {"date": day, "ticker": ticker, "nav": nav, "close": nav, "adj_factor": 1}
            )
    prices.append(  # 메타 없는 시세 한 줄
        {
            "date": pd.Timestamp("2026-01-05"),
            "ticker": "999999",
            "nav": 1e4,
            "close": 1e4,
            "adj_factor": 1,
        }
    )
    return pd.DataFrame(meta), pd.DataFrame(prices)


@pytest.fixture(scope="module")
def lake():
    return _lake()


@pytest.fixture(scope="module")
def report(lake):
    meta, prices = lake
    return ef.build_report(meta, prices)


def test_report_has_the_contract_and_fixed_orders(report):
    assert set(report) == CONTRACT_KEYS
    assert report["as_of"] == AS_OF
    assert [row["id"] for row in report["buckets"]] == list(ef.BUCKET_IDS)
    assert [row["id"] for row in report["leverage"]] == list(ef.GROUP_IDS)
    assert report["data_state"] == {"status": "confirmed", "source": "KRX", "cadence": "매일 21시"}
    json.loads(ef.report_json(report))  # NaN 없이 직렬화된다


def test_report_week_partial_week_and_chart(report):
    assert report["week"] == {
        "start": "2026-11-30",
        "end": "2026-12-04",
        "sessions": 5,
        "word": "지난주",
    }
    assert report["partial"] == {
        "start": "2026-12-07",
        "end": "2026-12-09",
        "sessions": 3,
        "flow": int(1e9 - 4e9),
    }
    chart = report["weekly"]
    assert len(chart) == 53 and [bar["provisional"] for bar in chart].count(True) == 1
    assert chart[-1] == {**report["partial"], "provisional": True}
    assert chart[-2]["end"] == "2026-12-04" and chart[-2]["flow"] == int(4.9e10)
    assert chart[0]["end"] == "2025-12-12"


def test_totals_sum_the_buckets_and_decompose_the_year(report):
    total, buckets = report["total"], report["buckets"]
    assert total["w1"] == int(
        1e9 - 2e9 + 5e10
    )  # KODEX 200 +10억, 레버리지 −20억, 머니마켓 상장 +500억
    for key in ("w1", "w4", "w13", "w52"):
        assert abs(sum(row[key] for row in buckets) - total[key]) <= len(buckets)
    # 52주 순자산 변화 = 순유입 + 가격 효과. 가격이 움직인 것은 TIGER 미국S&P500(3천만 좌, 거래일마다 +10원)뿐이다
    moved = len(pd.bdate_range("2025-12-08", "2026-12-04"))
    assert total["price_effect"] == int(3e7 * 10 * moved)
    assert abs(total["aum"] - total["aum_1y"] - total["w52"] - total["price_effect"]) <= 1
    assert total["aum_1y_date"] == "2025-12-05"
    # 합계가 마지막으로 음수였던 주는 인버스 −300억이 나간 6월 5일 주 — 그 뒤 26주 연속 유입
    assert total["streak"] == 26
    assert set(total["pctile"]) == {"w1", "w4", "w13"}


def test_bucket_rows_carry_counts_streaks_and_empty_ranks(report):
    rows = {row["id"]: row for row in report["buckets"]}
    broad = rows["equity_kr_broad"]
    assert broad["etfs"] == 1 and broad["streak"] == 99 and broad["w1"] == int(1e9)
    assert (
        broad["sample"] == 98 and broad["pctile"] == 0.0
    )  # 바탕이 커질수록 같은 10억의 비율은 작아진다
    assert len(broad["spark"]) == 13
    assert (
        rows["money"]["w1"] == int(5e10) and rows["money"]["ratio"] is None
    )  # 그 전 주말 순자산 0
    assert rows["bond_kr"]["etfs"] == 2  # 상장폐지된 25-06은 세지 않는다
    assert rows["currency"] == {
        **rows["currency"],
        "etfs": 0,
        "aum": 0,
        "w1": 0,
        "ratio": None,
        "pctile": None,
        "sample": 0,
        "streak": 0,
    }


def test_sentences_from_the_synthetic_lake(report):
    assert report["sentences"] == {
        "headline": (
            "지난주(11월 30일~12월 4일) 국내 ETF에 +490억 순유입. "
            f"금리·단기자금 +500억, 레버리지 {MINUS}20억."
        ),
        "streaks": [],
        "reversals": ["레버리지가 6주 연속 유입 뒤 유출로 돌았습니다."],
        "leverage": (
            "코스피200 인버스는 좌수가 52주 고점(2025년 12월 10일)보다 16.7% 적고, "
            f"코스피200 레버리지는 고점 근처({MINUS}2.8%)입니다."
        ),
    }


def test_leverage_rows_mix_week_end_size_with_today_units(report):
    rows = {row["id"]: row for row in report["leverage"]}
    lev = rows["k200_lev"]
    assert lev["etfs"] == 1 and lev["examples"] == ["KODEX 레버리지"]
    assert lev["aum"] == int(1.05e7 * 2e4)  # 보고 주 마지막 거래일
    assert (lev["w1"], lev["w4"], lev["w13"], lev["streak"]) == (
        int(-2e9),
        int(4e9),
        int(1e10),
        -1,
    )
    assert (lev["peak_change"], lev["peak_date"]) == (round(1.03 / 1.06 - 1, 3), "2026-11-23")
    inv = rows["k200_inv"]
    assert (inv["peak_change"], inv["peak_date"]) == (round(3 / 3.6 - 1, 3), "2025-12-10")
    empty = rows["kq150_lev"]
    assert empty["etfs"] == 0 and empty["peak_change"] is None and empty["peak_date"] is None


def test_top_etfs_mark_listings_and_skip_ratio_without_a_base(report):
    inflow, outflow = report["top"]["inflow"], report["top"]["outflow"]
    assert [row["ticker"] for row in inflow] == ["0MMF00", "069500"]
    assert inflow[0] == {
        "ticker": "0MMF00",
        "name": "KODEX 머니마켓액티브",
        "bucket": "money",
        "w1": int(5e10),
        "ratio": None,
        "w4": int(5e10),
        "streak": 1,
        "event": "listing",
    }
    assert [row["ticker"] for row in outflow] == ["122630"]
    assert outflow[0]["ratio"] == pytest.approx(-2e9 / (1.06e7 * 2e4), abs=1e-6)
    assert outflow[0]["event"] is None


def test_maturing_and_coverage(report):
    assert report["maturing"] == [
        {
            "ticker": "0000Y0",
            "name": "HK 26-12 회사채(AA-이상)액티브",
            "month": "2026-12",
            "aum": int(1e10),
        }
    ]
    assert report["coverage"] == {
        "since": "2025-01-06",
        "listed": 7,
        "unclassified": 0,
        "listings": 2,
        "delistings": 1,
        "split_guard": 0,
        "nav_missing": 1,
        "prices_without_meta": 1,
    }


def test_friday_as_of_reports_this_week_without_a_partial(lake):
    meta, prices = lake
    cut = pd.Timestamp("2026-12-04")
    report = ef.build_report(meta[meta["date"] <= cut], prices[prices["date"] <= cut])
    assert report["week"]["word"] == "이번 주" and report["partial"] is None
    assert report["sentences"]["headline"].startswith("이번 주(11월 30일~12월 4일)")
    assert not any(bar["provisional"] for bar in report["weekly"])


# ---------------------------------------------------------------- 빌더·상태표·API (§7)


def _loaders(monkeypatch, lake):
    meta, prices = lake
    seen = {}

    def load_krx_etf_meta(start=None, end=None, tickers=None):
        seen["meta"] = start
        return meta[meta["date"] >= pd.Timestamp(start)].reset_index(drop=True)

    def load_krx_etf_prices(start=None, end=None, tickers=None):
        seen["prices"] = start
        return prices[prices["date"] >= pd.Timestamp(start)].reset_index(drop=True)

    monkeypatch.setattr(bi.qdata_api, "load_krx_etf_meta", load_krx_etf_meta)
    monkeypatch.setattr(bi.qdata_api, "load_krx_etf_prices", load_krx_etf_prices)
    return seen


def test_builder_writes_one_row_from_2012(monkeypatch, capsys, lake):
    seen = _loaders(monkeypatch, lake)

    df = bi.build_etf_flows()

    assert seen == {"meta": "2012-01-02", "prices": "2012-01-02"}
    assert list(df.columns) == ["as_of", "calculation_version", "report_json"]
    assert len(df) == 1 and df["as_of"].iloc[0] == AS_OF
    assert df["calculation_version"].iloc[0] == "kr_etf_flows_v1"
    assert set(json.loads(df["report_json"].iloc[0])) == CONTRACT_KEYS
    log = capsys.readouterr().out
    assert "[etf_flows] 보고 주 2026-11-30~2026-12-04(5거래일): 합계 +490억, 자산군 12개" in log
    assert "상장 7개(미분류 0)" in log


def _api(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    app = FastAPI()
    app.include_router(insight.router)
    return TestClient(app)


def test_api_answers_empty_without_a_file(monkeypatch, tmp_path):
    assert _api(monkeypatch, tmp_path).get("/insight/etf-flows").json() == {"as_of": None}


def test_api_passes_the_report_through(monkeypatch, tmp_path, lake):
    _loaders(monkeypatch, lake)
    df = bi.build_etf_flows()
    client = _api(monkeypatch, tmp_path)
    storage.write_parquet(df, "insight", "etf_flows.parquet")

    body = client.get("/insight/etf-flows").json()

    assert body == json.loads(df["report_json"].iloc[0])


def test_status_lists_etf_flows_and_retires_kr_etf_meta(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    old = pd.DataFrame(
        [
            {
                "dataset": "kr_etf_meta",
                "status": "ok",
                "as_of": "2026-08-19",
                "built_at": "2026-08-19T22:54:05+09:00",
                "row_count": 1_100,
                "message": "",
            },
            {
                "dataset": "flows_brief",
                "status": "ok",
                "as_of": "2026-12-09",
                "built_at": "2026-12-09T21:20:00+09:00",
                "row_count": 6,
                "message": "",
            },
        ]
    )
    storage.write_parquet(old, "data_status.parquet")
    storage.write_parquet(pd.DataFrame({"ticker": ["069500"]}), "kr_etf_meta.parquet")
    assert [o["dataset"] for o in overview.get_data_status()["orphans"]] == ["kr_etf_meta"]

    bi._write_status(
        [
            {
                "dataset": "etf_flows",
                "status": "ok",
                "as_of": AS_OF,
                "built_at": "2026-12-09T21:30:00+09:00",
                "row_count": 1,
                "message": "",
            }
        ]
    )

    status = storage.read_parquet("data_status.parquet")
    assert sorted(status["dataset"]) == ["etf_flows", "flows_brief"]
    out = overview.get_data_status()
    rows = {row["dataset"]: row for row in out["rows"]}
    assert rows["etf_flows"]["label"] == "국내 ETF 자금흐름"
    assert out["orphans"] == []
    assert storage.exists("kr_etf_meta.parquet")  # 옛 산출물 파일은 지우지 않는다
