"""가치사슬 — module/value_chain, build_value_chain, GET /insight/value-chain (합성 데이터).

스펙: docs/superpowers/specs/2026-12-11-value-chain-design.md §1·§2·§3·§7.
종목코드와 이름은 모두 지어낸 것이다(Z로 시작하는 6자 코드는 KRX에 없다).
"""

import copy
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
from module import value_chain as vc

_SCRIPTS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "scripts"))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

import build_insights as bi  # noqa: E402

AS_OF = "2026-12-10"
HOLIDAY = "2026-12-03"  # 합성 휴장일 — 기간은 달력이 아니라 거래일로 센다
DAYS = pd.bdate_range("2026-10-20", AS_OF).drop(pd.Timestamp(HOLIDAY))
MINUS = "−"
CONTRACT_KEYS = {
    "as_of",
    "calculation_version",
    "classification_version",
    "basis_period",
    "data_state",
    "periods",
    "flows",
    "chains",
    "coverage",
    "method",
}

CHAINS = [
    {
        "key": "semi",
        "name": "반도체",
        "stages": [
            {"key": "S1", "name": "설계"},
            {"key": "S2", "name": "소재·부품"},
            {"key": "S4", "name": "소자"},
        ],
    },
    {
        "key": "ship",
        "name": "조선",
        "stages": [
            {"key": "H1", "name": "엔진·기계"},
            {"key": "H3", "name": "조선소"},
            {"key": "H4", "name": "사후 서비스"},
        ],
    },
]


def _member(ticker, name, chain, stage, share=80.0, bounds=None):
    return {
        "ticker": ticker,
        "name": name,
        "chain": chain,
        "stage": stage,
        "chain_share_pct": share,
        "bounds": bounds,
        "period": "2026년 1~3분기 누계",
        "rcept_no": "20261114000001",
        "basis": [
            {"item": "합성 품목", "share_pct": share, "chain": chain, "stage": stage},
            {"item": "기타", "share_pct": round(100 - share, 1), "chain": None, "stage": None},
        ],
        "reason": "합성 픽스처의 판정 이유입니다.",
    }


MEMBERS = [
    _member("Z10001", "합성설계1", "semi", "S1"),
    _member("Z10002", "합성설계2", "semi", "S1"),
    _member("Z10003", "합성설계3", "semi", "S1"),
    _member("Z10008", "합성설계4", "semi", "S1"),  # 기준일 전전날까지만 시세가 있다
    _member("Z10004", "합성소재1", "semi", "S2"),
    _member("Z10005", "합성소재2", "semi", "S2", share=50.0),  # 정확히 50%도 넣는다
    _member("Z10006", "합성소재3", "semi", "S2"),  # 20일 평균 거래대금 5천만 원 — 거래 적음
    _member("Z10007", "합성소자1", "semi", "S4", share=60.0, bounds={"lower": 60.0, "upper": 75.0}),
    _member("Z20001", "합성엔진1", "ship", "H1"),
    _member("Z20002", "합성엔진2", "ship", "H1"),
    _member("Z20003", "합성조선1", "ship", "H3"),
    _member("Z20004", "합성조선2", "ship", "H3"),
]
EXCLUDED = [
    {
        "ticker": "Z90001",
        "name": "합성제외1",
        "decision": "out",
        "reason": "체인 관련 매출이 30%입니다.",
        "largest_chain": "semi",
        "largest_chain_upper_pct": 30.0,
    },
    {
        "ticker": "Z90002",
        "name": "합성제외2",
        "decision": "insufficient",
        "reason": "표로 나눌 수 없습니다.",
    },
]


def _classification() -> dict:
    return copy.deepcopy(
        {
            "classification_version": "v1",
            "basis_period": "2026년 3분기 보고서(1~3분기 누계)",
            "chains": CHAINS,
            "members": MEMBERS,
            "excluded": EXCLUDED,
        }
    )


# 종목 → ((1개월, 1주, 1일 수익률), 시가총액(십억 원) at (1개월·1주·1일 시작일, 기준일), 하루 거래대금)
SPEC = {
    "Z10001": ((0.02, 0.01, 0.005), (100, 100, 100, 100), 5e8),
    "Z10002": ((0.0, 0.01, -0.005), (100, 100, 100, 100), 5e8),
    "Z10003": ((-0.01, 0.01, 0.002), (100, 100, 100, 100), 5e8),
    "Z10008": ((0.03, 0.01, 0.0), (100, 100, 100, 100), 5e8),
    "Z10004": ((0.10, 0.02, 0.01), (900, 500, 300, 100), 5e8),
    "Z10005": ((-0.10, 0.02, -0.01), (100, 500, 700, 900), 1e8),
    "Z10006": ((0.50, 0.0, 0.0), (50, 50, 50, 50), 5e7),
    "Z10007": ((0.12, 0.03, -0.002), (5000, 5000, 5000, 5000), 5e9),
    "Z20001": ((0.01, -0.04, -0.01), (1000, 1000, 1000, 1000), 5e9),
    "Z20002": ((0.40, -0.04, -0.02), (50, 50, 50, 50), 5e8),
    "Z20003": ((0.005, -0.02, -0.03), (2000, 2000, 2000, 2000), 5e9),
    "Z20004": ((0.04, -0.02, -0.004), (1000, 1000, 1000, 1000), 5e9),
}
GONE = ("Z10008",)


def _steps(at_1m, at_1w, at_1d, at_end, n):
    """기간 시작일 값이 정확히 맞는 계단 — [..1개월 시작일] [..1주 시작일] [..1일 시작일] [기준일]."""
    out = np.empty(n)
    out[: n - 21] = at_1m
    out[n - 21 : n - 5] = at_1w
    out[n - 5 : n - 1] = at_1d
    out[n - 1] = at_end
    return out


def _prices(days=DAYS, spec=SPEC, gone=GONE) -> pd.DataFrame:
    """기준일 수정주가 100에서 거꾸로 맞춘 시세. gone 종목은 기준일 전전날까지만 있다."""
    rows = []
    n = len(days)
    for ticker, ((r1m, r1w, r1d), caps, value) in spec.items():
        adj = _steps(100 / (1 + r1m), 100 / (1 + r1w), 100 / (1 + r1d), 100.0, n)
        cap = _steps(*(c * 1e9 for c in caps), n)
        for i in range(n - 2 if ticker in gone else n):
            rows.append(
                {
                    "date": days[i],
                    "ticker": ticker,
                    "adj_close": adj[i],
                    "mktcap": cap[i],
                    "value": value,
                }
            )
    return pd.DataFrame(rows)


# 레이크가 비워 둔 세션(정규장 스냅샷이 없던 날)을 하나 둔다 — 수급 창은 그날을 건너뛴다
FLOW_DAYS = DAYS[-10:].drop(DAYS[-3])


def _flows(days=FLOW_DAYS) -> pd.DataFrame:
    rows = []

    def add(day, ticker, investor, value):
        rows.append({"date": day, "ticker": ticker, "investor": investor, "net_value": value})

    for day in days:
        # 창(마지막 5세션) 밖인 DAYS[-7]의 큰 값은 5세션 합에 들어가면 안 된다
        add(day, "Z10004", "frgn", 1e12 if day == DAYS[-7] else 1e8)
        add(day, "Z10004", "inst", -5e7)
        add(day, "Z10004", "indiv", -5e10)  # 개인은 세지 않는다
        add(day, "Z10005", "inst", 1e8)
        add(day, "Z10006", "frgn", 9e9)  # 거래 적음 — 단계 합에 넣지 않는다
        add(day, "Z10007", "frgn", -2e9)
        add(day, "Z10007", "inst", 1e9)
        add(day, "Z10001", "frgn", 1e7)
        add(day, "Z20001", "frgn", 3e8)
        add(day, "Z20003", "inst", -1e8)
    return pd.DataFrame(rows)


@pytest.fixture(scope="module")
def report():
    return vc.build_report(_classification(), _prices(), _flows())


def _chain(report, key):
    return next(chain for chain in report["chains"] if chain["key"] == key)


def _stage(report, chain, key):
    return next(stage for stage in _chain(report, chain)["stages"] if stage["key"] == key)


def _stock(report, ticker):
    for chain in report["chains"]:
        for stage in chain["stages"]:
            for row in stage["stocks"]:
                if row["ticker"] == ticker:
                    return row
    raise KeyError(ticker)


# ---------------------------------------------------------------- 분류표 (§1)


def _broken(mutate):
    data = _classification()
    mutate(data)
    return data


def test_validator_accepts_the_fixture_with_a_share_of_exactly_fifty():
    data = _classification()
    assert vc.validate_classification(data) is data
    assert vc.member_tickers(data) == sorted(SPEC)


@pytest.mark.parametrize(
    "mutate, message",
    [
        (lambda d: d["members"][0].update(chain_share_pct=49.99), "50 미만"),
        (lambda d: d["members"][0].update(chain_share_pct=100.5), "100을 넘"),
        (lambda d: d["members"][0].update(stage="H3"), "단계 'H3'는 체인 semi에 없습니다"),
        (lambda d: d["members"][0].update(chain="battery"), "모르는 체인"),
        (
            lambda d: d["members"].append(copy.deepcopy(d["members"][1])),
            "편입 목록에 종목코드 Z10002 중복",
        ),
        (
            lambda d: d["excluded"].append(copy.deepcopy(d["excluded"][1])),
            "제외 목록에 종목코드 Z90002 중복",
        ),
        (
            lambda d: d["excluded"].append(
                {"ticker": "Z10003", "name": "합성설계3", "decision": "out", "reason": "다시 판정"}
            ),
            "Z10003가 편입과 제외에 함께",
        ),
        (lambda d: d["members"][0].update(ticker="Z1000"), "종목코드"),
        (lambda d: d["members"][0].update(ticker="Z100011"), "종목코드"),
        (lambda d: d["members"][0].update(ticker="z10001"), "종목코드"),
        (lambda d: d["members"][0].update(ticker=5930), "종목코드"),
        (lambda d: d["excluded"][0].update(ticker="Z9000"), "종목코드"),
        (lambda d: d["members"][0].update(bounds={"lower": 45.0, "upper": 85.0}), "하한"),
        (lambda d: d["members"][0].pop("bounds"), "'bounds' 칸이 없습니다"),
        (lambda d: d["members"][0]["basis"][0].update(stage="H1"), r"basis\[0\]"),
        (lambda d: d["members"][0].update(rcept_no="2026111400"), "접수번호"),
        (lambda d: d["members"][0].update(reason=""), "'reason'"),
        (lambda d: d["excluded"][0].update(decision="in"), "decision"),
        (lambda d: d["excluded"][0].update(largest_chain="battery"), "모르는 체인"),
        (lambda d: d["excluded"][0].pop("largest_chain"), "largest_chain_upper_pct만"),
        (
            lambda d: d["chains"][0]["stages"].append({"key": "S1", "name": "다시"}),
            "단계 키 S1 중복",
        ),
        (lambda d: d.update(members=[]), "편입 종목이 없습니다"),
    ],
)
def test_validator_refuses_a_broken_classification(mutate, message):
    with pytest.raises(ValueError, match=message):
        vc.validate_classification(_broken(mutate))


def test_load_classification_refuses_a_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError, match="분류표가 없습니다"):
        vc.load_classification(tmp_path / "v1.json")


def test_load_classification_reads_and_checks_the_file(tmp_path):
    path = tmp_path / "v1.json"
    path.write_text(json.dumps(_classification(), ensure_ascii=False), encoding="utf-8")
    assert vc.load_classification(path) == _classification()
    path.write_text(
        json.dumps(_broken(lambda d: d["members"][0].update(stage="H1"))), encoding="utf-8"
    )
    with pytest.raises(ValueError, match="체인 semi에 없습니다"):
        vc.load_classification(path)


@pytest.mark.skipif(
    not vc.CLASSIFICATION_PATH.exists(), reason="분류표 v1은 판정을 마친 뒤 들어온다(스펙 §1.2)"
)
def test_committed_classification_passes_the_checks():
    data = vc.load_classification()
    assert data["classification_version"] == "v1"


# ---------------------------------------------------------------- 문장 도구 (§2)


def test_signed_pct_uses_the_true_minus_and_the_screen_rounding():
    assert vc.signed_pct(0.134) == "+13.4%"
    assert vc.signed_pct(-0.02) == f"{MINUS}2.0%"
    assert vc.signed_pct(0.0004) == "0.0%" and vc.signed_pct(-0.0004) == "0.0%"
    # 화면 toFixed와 같다: 1.25는 올리고(파이썬 '.1f'는 1.2), 이진수로 1.149…인 1.15는 내린다
    assert vc.signed_pct(0.0125) == "+1.3%"
    assert vc.signed_pct(0.0115) == "+1.1%"


def test_share_text_keeps_small_shares_readable():
    assert vc.share_text(0.7234) == "72%"
    assert vc.share_text(0.725) == "73%"
    assert vc.share_text(0.006) == "1%"
    assert vc.share_text(0.004) == "0.4%"
    assert vc.share_text(0.0003) == "0.1% 미만"


def test_josa_follows_the_word_before_the_parenthesis_and_reads_percent():
    assert vc.josa("+5.2%(시총가중)", "은", "는") == "는"
    assert vc.josa(f"{MINUS}3.1%", "과", "와") == "와"
    assert vc.josa("+2.3%", "이", "가") == "가"
    assert vc.josa("소재·부품(체인 시총의 16%, +8.0%)", "이", "가") == "이"
    assert vc.josa("설계(+1.0%)", "이", "가") == "가"
    assert vc.josa("셀", "이", "가") == "이"
    assert vc.josa("체계종합(체인 시총의 60%, −1.0%)", "이", "가") == "이"


def _stages(*rows):
    return [
        {"name": name, "chain_weight": w, "cap_weighted": r, "contribution": w * r}
        for name, w, r in rows
    ]


def test_chain_sentence_names_the_lead_and_the_top_stage():
    stages = _stages(("설계", 0.2, 0.09), ("소자", 0.8, 0.05))
    assert vc.chain_sentence("반도체", "1개월", 0.058, stages) == (
        "반도체 체인 1개월 +5.8%(시총가중)는 소자(체인 시총의 80%, +5.0%)가 좌우했습니다. "
        "가장 많이 오른 단계는 설계(+9.0%)입니다."
    )


def test_chain_sentence_when_one_stage_leads_and_rises_most():
    stages = _stages(("부품", 0.3, 0.01), ("셀", 0.7, 0.04))
    assert vc.chain_sentence("2차전지", "1주", 0.031, stages) == (
        "2차전지 체인 1주 +3.1%(시총가중)는 셀(체인 시총의 70%, +4.0%)이 좌우했습니다. "
        "셀(+4.0%)이 가장 많이 오르며 체인을 이끌었습니다."
    )


def test_chain_sentence_for_a_falling_chain():
    stages = _stages(("엔진·기계", 0.25, -0.08), ("조선소", 0.75, -0.02))
    assert vc.chain_sentence("조선", "1개월", -0.035, stages) == (
        f"조선 체인 1개월 {MINUS}3.5%(시총가중)는 엔진·기계(체인 시총의 25%, {MINUS}8.0%)가 좌우했습니다. "
        f"엔진·기계({MINUS}8.0%)가 가장 크게 내리며 체인 하락을 이끌었습니다."
    )
    stages = _stages(("엔진·기계", 0.1, -0.09), ("조선소", 0.9, -0.03))
    assert vc.chain_sentence("조선", "1개월", -0.036, stages) == (
        f"조선 체인 1개월 {MINUS}3.6%(시총가중)는 조선소(체인 시총의 90%, {MINUS}3.0%)가 좌우했습니다. "
        f"가장 크게 내린 단계는 엔진·기계({MINUS}9.0%)입니다."
    )


def test_chain_sentence_skips_the_second_sentence_when_nothing_rose():
    stages = _stages(("체계종합", 1.0, 0.0))
    assert vc.chain_sentence("방산", "1일", 0.0, stages) == (
        "방산 체인 1일 0.0%(시총가중)는 체계종합(체인 시총의 100%, 0.0%)이 좌우했습니다."
    )
    assert vc.chain_sentence("방산", "1일", None, stages) is None


def test_chain_sentence_reads_the_printed_value_not_the_raw_sign():
    # −0.03%는 '0.0%'로 찍힌다: 하락 문장('가장 크게 내리며…')을 쓰면 찍힌 값과 어긋난다.
    stages = _stages(("소재", 0.5, -0.0002), ("장비", 0.5, -0.0004))
    assert vc.chain_sentence("반도체", "1일", -0.0003, stages) == (
        "반도체 체인 1일 0.0%(시총가중)는 소재(체인 시총의 50%, 0.0%)가 좌우했습니다."
    )


DRIVER = {"name": "합성소자1", "chain_weight": 0.72, "equal_weight": 0.2, "return": 0.15}


def test_divergence_sentence_needs_three_points_between_the_printed_values():
    assert vc.divergence_sentence(0.05, 0.02, DRIVER) == (
        "시총가중 +5.0%와 동일가중 +2.0%가 3.0%p 벌어집니다. 차이를 가장 크게 만든 종목은 합성소자1(+15.0%)입니다. "
        "이 종목의 비중은 시총가중에서 72%, 동일가중에서 20%입니다."
    )
    # 4.99%는 +5.0%로 찍히므로 문장 속 차는 3.0%p다 — 판정도 찍힌 값으로 한다
    assert vc.divergence_sentence(0.0499, 0.02, DRIVER).startswith(
        "시총가중 +5.0%와 동일가중 +2.0%가 3.0%p"
    )
    assert vc.divergence_sentence(0.0494, 0.02, DRIVER) is None
    assert vc.divergence_sentence(-0.01, 0.025, DRIVER) == (
        f"시총가중 {MINUS}1.0%와 동일가중 +2.5%가 3.5%p 벌어집니다. 차이를 가장 크게 만든 종목은 합성소자1(+15.0%)입니다. "
        "이 종목의 비중은 시총가중에서 72%, 동일가중에서 20%입니다."
    )


# ---------------------------------------------------------------- 보고서 (§2·§3)


def test_report_is_anchored_on_the_last_trading_date_of_the_prices(report):
    assert set(report) == CONTRACT_KEYS
    assert report["as_of"] == AS_OF
    assert report["calculation_version"] == "kr_value_chain_v1"
    assert report["classification_version"] == "v1"
    assert report["data_state"] == {"status": "confirmed", "source": "KRX", "cadence": "매일 21시"}
    # 1주 = 5거래일, 1개월 = 21거래일 — 휴장일(12-03)은 세지 않는다
    assert [(p["key"], p["label"], p["sessions"], p["start"]) for p in report["periods"]] == [
        ("1d", "1일", 1, "2026-12-09"),
        ("1w", "1주", 5, "2026-12-02"),
        ("1m", "1개월", 21, "2026-11-10"),
    ]
    assert [p["start"] for p in report["periods"]] == [
        DAYS[-2].strftime("%Y-%m-%d"),
        DAYS[-6].strftime("%Y-%m-%d"),
        DAYS[-22].strftime("%Y-%m-%d"),
    ]


def test_windows_follow_the_data_when_it_ends_a_day_earlier():
    prices = _prices()
    shorter = prices[prices["date"] < DAYS[-1]]

    report = vc.build_report(_classification(), shorter, _flows())

    assert report["as_of"] == DAYS[-2].strftime("%Y-%m-%d")
    assert [p["start"] for p in report["periods"]] == [
        DAYS[i].strftime("%Y-%m-%d") for i in (-3, -7, -23)
    ]
    # 새 기준일(12-09)과 1일 시작일(12-08)은 같은 계단 안이라 1일 수익률이 0이다
    assert _stock(report, "Z10007")["returns"]["1d"] == 0.0


def test_member_statuses_and_coverage(report):
    statuses = {
        row["ticker"]: row["status"]
        for chain in report["chains"]
        for stage in chain["stages"]
        for row in stage["stocks"]
    }
    assert sorted(statuses) == sorted(SPEC)
    assert statuses["Z10006"] == "thin"
    assert statuses["Z10008"] == "missing"
    assert statuses["Z10005"] == "aggregated"  # 20일 평균 거래대금이 정확히 1억 원
    coverage = report["coverage"]
    assert (coverage["members"], coverage["aggregated"], coverage["thin"], coverage["missing"]) == (
        12,
        10,
        1,
        1,
    )
    assert coverage["basis_period"] == "2026년 3분기 보고서(1~3분기 누계)"
    assert coverage["excluded"] == {"out": 1, "insufficient": 1}


def test_a_member_missing_from_the_latest_prices_is_a_warning_not_a_silent_drop(report):
    coverage = report["coverage"]
    assert coverage["missing_members"] == [
        {"ticker": "Z10008", "name": "합성설계4", "chain": "semi", "stage": "S1"}
    ]
    assert coverage["warnings"] == [
        "기준일 시세에 없는 편입 종목 1개: 합성설계4(Z10008). 빼지 않고 '기준일 시세 없음'으로 둡니다."
    ]
    s1 = _stage(report, "semi", "S1")
    assert (s1["members"], s1["aggregated"], s1["missing"]) == (4, 3, 1)
    gone = s1["stocks"][-1]
    assert gone["ticker"] == "Z10008" and gone["status"] == "missing"
    assert gone["mktcap"] is None
    assert gone["returns"] == {"1d": None, "1w": None, "1m": None}
    assert s1["periods"]["1m"]["n"] == 3


def test_thin_trading_is_listed_but_not_aggregated(report):
    s2 = _stage(report, "semi", "S2")
    assert (s2["members"], s2["aggregated"], s2["thin"]) == (3, 2, 1)
    thin = _stock(report, "Z10006")
    assert thin["status"] == "thin" and thin["value_20d"] == 50_000_000
    assert thin["returns"]["1m"] == pytest.approx(0.5)  # 목록에는 수익률이 나온다
    one_month = s2["periods"]["1m"]
    assert one_month["n"] == 2
    # Z10006의 +50%가 섞였다면 동일가중이 0이 아니다
    assert one_month["equal_weighted"] == 0.0
    assert one_month["up_ratio"] == 0.5
    assert [row["ticker"] for row in s2["stocks"]] == ["Z10005", "Z10004", "Z10006"]


def test_thin_trading_uses_the_last_twenty_sessions_of_traded_value():
    """옛날 거래대금은 세지 않는다. 20거래일 평균이 1억 원 이상이어야 집계한다(거래 없는 날은 0원 행이다)."""
    classification = _classification()
    classification["members"] = [
        _member("Z30001", "합성평균1", "semi", "S1"),
        _member("Z30002", "합성평균2", "semi", "S1"),
    ]
    rows = []
    for i, day in enumerate(DAYS):
        recent = i >= len(DAYS) - 20
        for ticker, busy in (("Z30001", 2.1e8), ("Z30002", 1.9e8)):
            value = (busy if i % 2 else 0.0) if recent else 1e12
            rows.append(
                {"date": day, "ticker": ticker, "adj_close": 100.0, "mktcap": 1e11, "value": value}
            )

    report = vc.build_report(classification, pd.DataFrame(rows), _flows())

    stocks = {row["ticker"]: row for row in _stage(report, "semi", "S1")["stocks"]}
    assert stocks["Z30001"]["status"] == "aggregated"
    assert stocks["Z30001"]["value_20d"] == 105_000_000
    assert stocks["Z30002"]["status"] == "thin"
    assert stocks["Z30002"]["value_20d"] == 95_000_000


def test_cap_weights_are_taken_at_the_start_of_each_period(report):
    s2 = _stage(report, "semi", "S2")["periods"]
    # 1개월 시작일 시총 900:100, 기준일 시총은 100:900 — 기준일 시총으로 가중했다면 −8%다
    assert s2["1m"]["cap_weighted"] == pytest.approx(0.9 * 0.10 + 0.1 * -0.10, abs=1e-6)
    assert s2["1m"]["top"] == {"ticker": "Z10004", "name": "합성소재1", "weight": 0.9}
    # 1일 시작일 시총은 300:700
    assert s2["1d"]["cap_weighted"] == pytest.approx(0.3 * 0.01 + 0.7 * -0.01, abs=1e-6)
    assert s2["1d"]["top"] == {"ticker": "Z10005", "name": "합성소재2", "weight": 0.7}
    assert s2["1w"]["top"]["ticker"] == "Z10004"  # 500:500 같은 값이면 종목코드 순


def _expected_chain_return(chain, period):
    """종목 전체의 시작일 시총가중 수익률 — 모듈과 다른 길로 셈한다."""
    index = {"1m": 0, "1w": 1, "1d": 2}[period]  # SPEC의 수익률·시총 순서
    pooled = [
        (SPEC[m["ticker"]][1][index] * 1e9, SPEC[m["ticker"]][0][index])
        for m in MEMBERS
        if m["chain"] == chain and m["ticker"] not in ("Z10006", "Z10008")
    ]
    total = sum(cap for cap, _ in pooled)
    return sum(cap * ret for cap, ret in pooled) / total


@pytest.mark.parametrize("chain", ["semi", "ship"])
@pytest.mark.parametrize("period", ["1d", "1w", "1m"])
def test_stage_contributions_add_up_to_the_chain_return(report, chain, period):
    block = _chain(report, chain)
    stages = [stage["periods"][period] for stage in block["stages"]]
    total = sum(stage["contribution"] for stage in stages if stage["n"])
    weights = sum(stage["chain_weight"] for stage in stages if stage["n"])
    assert total == pytest.approx(block["periods"][period]["cap_weighted"], abs=5e-6)
    assert weights == pytest.approx(1.0, abs=5e-6)
    assert block["periods"][period]["cap_weighted"] == pytest.approx(
        _expected_chain_return(chain, period), abs=1e-6
    )
    for stage in stages:
        if stage["n"]:
            assert stage["contribution"] == pytest.approx(
                stage["chain_weight"] * stage["cap_weighted"], abs=1e-6
            )


def test_few_members_flag(report):
    few = {
        (chain["key"], stage["key"]): stage["periods"]["1m"]["few"]
        for chain in report["chains"]
        for stage in chain["stages"]
    }
    assert few == {
        ("semi", "S1"): False,  # 집계 3개
        ("semi", "S2"): True,  # 집계 2개(거래 적음 1개는 세지 않는다)
        ("semi", "S4"): True,
        ("ship", "H1"): True,
        ("ship", "H3"): True,
        ("ship", "H4"): True,  # 종목이 없다
    }
    empty = _stage(report, "ship", "H4")
    assert empty["members"] == 0 and empty["cap"] is None
    assert empty["periods"]["1m"] == {
        "n": 0,
        "cap_weighted": None,
        "equal_weighted": None,
        "up_ratio": None,
        "few": True,
        "chain_weight": None,
        "contribution": None,
        "top": None,
    }


def test_stage_values_for_one_month(report):
    s1 = _stage(report, "semi", "S1")["periods"]["1m"]
    assert s1["n"] == 3
    assert s1["cap_weighted"] == pytest.approx(0.01 / 3, abs=1e-6)
    assert s1["equal_weighted"] == pytest.approx(0.01 / 3, abs=1e-6)
    assert s1["up_ratio"] == pytest.approx(1 / 3, abs=1e-6)  # 0%는 오른 것이 아니다
    assert s1["top"] == {
        "ticker": "Z10001",
        "name": "합성설계1",
        "weight": pytest.approx(1 / 3, abs=1e-6),
    }
    assert s1["chain_weight"] == pytest.approx(300 / 6300, abs=1e-6)


def test_chain_sentence_and_divergence_driven_by_the_largest_stock(report):
    one_month = _chain(report, "semi")["periods"]["1m"]
    assert one_month["cap_weighted"] == pytest.approx(681 / 6300, abs=1e-6)
    assert one_month["equal_weighted"] == pytest.approx(0.13 / 6, abs=1e-6)
    assert (one_month["lead_stage"], one_month["top_stage"]) == ("S4", "S4")
    assert one_month["sentence"] == (
        "반도체 체인 1개월 +10.8%(시총가중)는 소자(체인 시총의 79%, +12.0%)가 좌우했습니다. "
        "소자(+12.0%)가 가장 많이 오르며 체인을 이끌었습니다."
    )
    divergence = one_month["divergence"]
    assert divergence["sentence"] == (
        "시총가중 +10.8%와 동일가중 +2.2%가 8.6%p 벌어집니다. 차이를 가장 크게 만든 종목은 합성소자1(+12.0%)입니다. "
        "이 종목의 비중은 시총가중에서 79%, 동일가중에서 17%입니다."
    )
    assert divergence["driver"]["ticker"] == "Z10007"
    assert divergence["driver"]["term"] == pytest.approx((5000 / 6300 - 1 / 6) * 0.12, abs=1e-6)
    assert divergence["driver"]["equal_weight"] == pytest.approx(1 / 6, abs=1e-6)


def test_divergence_names_the_term_with_the_gaps_sign_not_the_largest_stock(report):
    """동일가중이 높은 쪽으로 벌어지면, 시총은 작고 크게 오른 종목의 (wᵢ − 1/n)·rᵢ가 가장 음수다."""
    one_month = _chain(report, "ship")["periods"]["1m"]
    assert one_month["sentence"] == (
        "조선 체인 1개월 +2.0%(시총가중)는 조선소(체인 시총의 74%, +1.7%)가 좌우했습니다. "
        "가장 많이 오른 단계는 엔진·기계(+2.9%)입니다."
    )
    driver = one_month["divergence"]["driver"]
    assert driver["ticker"] == "Z20002"  # 체인 시총 1위(Z20003)가 아니다
    assert driver["term"] < 0
    assert one_month["divergence"]["sentence"] == (
        "시총가중 +2.0%와 동일가중 +11.4%가 9.4%p 벌어집니다. 차이를 가장 크게 만든 종목은 합성엔진2(+40.0%)입니다. "
        "이 종목의 비중은 시총가중에서 1%, 동일가중에서 25%입니다."
    )


def test_no_divergence_sentence_under_three_points(report):
    one_week = _chain(report, "ship")["periods"]["1w"]
    assert one_week["divergence"] is None
    assert one_week["gap"] == pytest.approx(-102 / 4050 + 0.03, abs=1e-6)


def test_falling_chain_sentences(report):
    ship = _chain(report, "ship")["periods"]
    assert ship["1d"]["cap_weighted"] == pytest.approx(-75 / 4050, abs=1e-6)
    assert ship["1d"]["sentence"] == (
        f"조선 체인 1일 {MINUS}1.9%(시총가중)는 조선소(체인 시총의 74%, {MINUS}2.1%)가 좌우했습니다. "
        f"조선소({MINUS}2.1%)가 가장 크게 내리며 체인 하락을 이끌었습니다."
    )
    assert (ship["1w"]["lead_stage"], ship["1w"]["top_stage"]) == ("H3", "H1")
    assert ship["1w"]["sentence"] == (
        f"조선 체인 1주 {MINUS}2.5%(시총가중)는 조선소(체인 시총의 74%, {MINUS}2.0%)가 좌우했습니다. "
        f"가장 크게 내린 단계는 엔진·기계({MINUS}4.0%)입니다."
    )


def test_flows_sum_five_sessions_and_skip_the_empty_one(report):
    assert report["flows"] == {
        "sessions": 5,
        "start": DAYS[-6].strftime("%Y-%m-%d"),
        "end": AS_OF,
        "missing_sessions": [DAYS[-3].strftime("%Y-%m-%d")],
    }
    assert _stock(report, "Z10004")["flows"] == {
        "frgn": 500_000_000,
        "inst": -250_000_000,
        "net": 250_000_000,
    }
    # 수급이 기록된 날 행이 없으면 그 투자자가 그 종목을 거래하지 않은 것이다 — 종목 화면과 같이 0이다
    assert _stock(report, "Z10005")["flows"] == {
        "frgn": 0,
        "inst": 500_000_000,
        "net": 500_000_000,
    }
    assert _stock(report, "Z10002")["flows"] == {"frgn": 0, "inst": 0, "net": 0}
    unpriced = [
        row
        for chain in report["chains"]
        for stage in [*chain["stages"], *filter(None, [chain["unstaged"]])]
        for row in stage["stocks"]
        if row["status"] == "missing"
    ]
    assert unpriced and all(
        row["flows"] == {"frgn": None, "inst": None, "net": None} for row in unpriced
    )


def test_stage_flows_as_a_share_of_stage_market_cap(report):
    s2 = _stage(report, "semi", "S2")
    assert s2["cap"] == 1_000_000_000_000  # 기준일 시총 100 + 900(십억), 거래 적음은 빼고
    assert s2["flows"] == {
        "frgn": 500_000_000,
        "inst": 250_000_000,
        "net": 750_000_000,
        "net_to_cap": 0.00075,
        "covered": 2,
    }
    s4 = _stage(report, "semi", "S4")["flows"]
    assert (s4["net"], s4["net_to_cap"]) == (-5_000_000_000, -0.001)
    h3 = _stage(report, "ship", "H3")["flows"]
    assert h3 == {
        "frgn": 0,
        "inst": -500_000_000,
        "net": -500_000_000,
        "net_to_cap": round(-5e8 / 3e12, 6),
        "covered": _stage(report, "ship", "H3")["aggregated"],
    }
    assert _stage(report, "ship", "H4")["flows"] == {
        "frgn": None,
        "inst": None,
        "net": None,
        "net_to_cap": None,
        "covered": 0,
    }


def test_flows_that_lag_the_prices_are_flagged():
    flows = _flows()
    report = vc.build_report(_classification(), _prices(), flows[flows["date"] < DAYS[-1]])
    assert report["flows"]["end"] == DAYS[-2].strftime("%Y-%m-%d")
    assert report["flows"]["missing_sessions"] == [
        DAYS[-3].strftime("%Y-%m-%d"),
        DAYS[-1].strftime("%Y-%m-%d"),
    ]
    assert (
        f"수급 마지막 세션({DAYS[-2]:%Y-%m-%d})이 기준일({AS_OF})보다 앞섭니다."
        in report["coverage"]["warnings"]
    )


def test_fewer_than_five_flow_sessions_means_no_flows():
    report = vc.build_report(_classification(), _prices(), _flows(days=FLOW_DAYS[-4:]))
    assert report["flows"]["start"] is None and report["flows"]["end"] is None
    assert _stage(report, "semi", "S2")["flows"]["net"] is None
    assert (
        "기준일까지 수급 세션이 5개가 안 돼 수급을 내지 않았습니다."
        in report["coverage"]["warnings"]
    )


def test_stock_rows_carry_the_classification_evidence(report):
    row = _stock(report, "Z10007")
    assert row["chain_share_pct"] == 60.0
    assert row["bounds"] == {"lower": 60.0, "upper": 75.0}
    assert row["rcept_no"] == "20261114000001"
    assert row["source_url"] == "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20261114000001"
    assert row["mktcap"] == 5_000_000_000_000
    assert row["basis"][0] == {
        "item": "합성 품목",
        "share_pct": 60.0,
        "chain": "semi",
        "stage": "S4",
    }


def test_report_json_is_strict_json(report):
    text = vc.report_json(report)
    assert "NaN" not in text
    assert json.loads(text) == report


def test_duplicate_prices_or_flows_fail_loudly():
    prices, flows = _prices(), _flows()
    with pytest.raises(ValueError, match="중복"):
        vc.build_report(_classification(), pd.concat([prices, prices.iloc[:1]]), flows)
    with pytest.raises(ValueError, match="중복"):
        vc.build_report(_classification(), prices, pd.concat([flows, flows.iloc[:1]]))


# ---------------------------------------------------------------- 빌더·상태표·API (§3)


def _classification_file(monkeypatch, tmp_path, data=None):
    path = tmp_path / "v1.json"
    path.write_text(json.dumps(data or _classification(), ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(bi.value_chain, "CLASSIFICATION_PATH", path)
    return path


def _loaders(monkeypatch, prices=None):
    prices = _prices() if prices is None else prices
    flows = _flows()
    seen = {"prices": [], "flows": []}

    def load_krx_prices(start=None, end=None, tickers=None, market=None, columns=None):
        seen["prices"].append({"start": start, "tickers": tickers, "columns": columns})
        rows = prices
        if start is not None:
            rows = rows[rows["date"] >= pd.Timestamp(start)]
        if tickers is not None:
            rows = rows[rows["ticker"].isin(tickers)]
        rows = rows.assign(market="KOSPI", close=rows["adj_close"])
        keep = [
            "date",
            "ticker",
            *(columns if columns is not None else ["market", "close", *vc.PRICE_FIELDS]),
        ]
        return rows[keep].reset_index(drop=True)

    def load_krx_flows(start=None, end=None, tickers=None, market=None):
        seen["flows"].append({"start": start, "tickers": tickers})
        rows = flows
        if start is not None:
            rows = rows[rows["date"] >= pd.Timestamp(start)]
        if tickers is not None:
            rows = rows[rows["ticker"].isin(tickers)]
        return rows.assign(market="KOSPI", buy_value=0, sell_value=0, net_volume=0).reset_index(
            drop=True
        )

    monkeypatch.setattr(bi.qdata_api, "load_krx_prices", load_krx_prices)
    monkeypatch.setattr(bi.qdata_api, "load_krx_flows", load_krx_flows)
    return seen


def test_builder_writes_one_row_from_the_last_trading_date(monkeypatch, tmp_path, capsys):
    _classification_file(monkeypatch, tmp_path)
    seen = _loaders(monkeypatch)

    df = bi.build_value_chain()

    assert list(df.columns) == ["as_of", "calculation_version", "report_json"]
    assert len(df) == 1 and df["as_of"].iloc[0] == AS_OF
    assert df["calculation_version"].iloc[0] == "kr_value_chain_v1"
    report = json.loads(df["report_json"].iloc[0])
    assert set(report) == CONTRACT_KEYS
    assert report == vc.build_report(_classification(), _prices(), _flows())
    tickers = sorted(SPEC)
    # 편입 종목의 시세 날짜로 마지막 거래일을 찾고(벽시계가 아니다), 그 앞 21거래일부터 읽는다
    assert seen["prices"] == [
        {"start": None, "tickers": tickers, "columns": []},
        {
            "start": DAYS[-22].strftime("%Y-%m-%d"),
            "tickers": tickers,
            "columns": ["adj_close", "mktcap", "value"],
        },
    ]
    assert seen["flows"] == [{"start": DAYS[-22].strftime("%Y-%m-%d"), "tickers": tickers}]
    log = capsys.readouterr().out
    assert (
        "[value_chain] 2026-12-10 분류표 v1(2026년 3분기 보고서(1~3분기 누계)) 편입 12종목: 집계 10"
        in log
    )
    assert "기준일 시세 없음 1(합성설계4(Z10008))" in log


def test_builder_refuses_without_the_classification(monkeypatch, tmp_path):
    monkeypatch.setattr(bi.value_chain, "CLASSIFICATION_PATH", tmp_path / "v1.json")

    def never(*args, **kwargs):
        raise AssertionError("분류표 없이 레이크를 읽었다")

    monkeypatch.setattr(bi.qdata_api, "load_krx_prices", never)
    monkeypatch.setattr(bi.qdata_api, "load_krx_flows", never)
    with pytest.raises(FileNotFoundError, match="가치사슬 분류표가 없습니다"):
        bi.build_value_chain()


def test_builder_refuses_a_broken_classification_before_reading_the_lake(monkeypatch, tmp_path):
    _classification_file(
        monkeypatch, tmp_path, _broken(lambda d: d["members"][0].update(chain_share_pct=40.0))
    )

    def never(*args, **kwargs):
        raise AssertionError("검사에 걸린 분류표로 레이크를 읽었다")

    monkeypatch.setattr(bi.qdata_api, "load_krx_prices", never)
    with pytest.raises(ValueError, match="50 미만"):
        bi.build_value_chain()


def test_builder_is_registered_and_listed_on_data_trust():
    assert ("insight/value_chain.parquet", bi.build_value_chain, {}) in bi.BUILDERS
    assert overview.APP_DATASETS["value_chain"]["label"] == "가치사슬"
    assert "value_chain" not in bi._EXPLICIT_ONLY


def _api(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    app = FastAPI()
    app.include_router(insight.router)
    return TestClient(app)


def test_api_answers_empty_before_the_first_build(monkeypatch, tmp_path):
    assert _api(monkeypatch, tmp_path).get("/insight/value-chain").json() == {"as_of": None}


def test_api_passes_the_report_through(monkeypatch, tmp_path):
    _classification_file(monkeypatch, tmp_path)
    _loaders(monkeypatch)
    df = bi.build_value_chain()
    client = _api(monkeypatch, tmp_path / "app")
    storage.write_parquet(df, "insight", "value_chain.parquet")

    body = client.get("/insight/value-chain").json()

    assert body == json.loads(df["report_json"].iloc[0])
    assert (body["as_of"], body["calculation_version"], body["classification_version"]) == (
        AS_OF,
        "kr_value_chain_v1",
        "v1",
    )
    assert [chain["key"] for chain in body["chains"]] == ["semi", "ship"]


def _status_row(monkeypatch, tmp_path, prices=None) -> dict:
    """빌드 한 번 + 상태표 한 행(21:40 정상 빌드) → /data-trust의 value_chain 행. 시계는 기준일 23:00."""

    class Clock:
        @staticmethod
        def now(tz):
            return pd.Timestamp(f"{AS_OF} 23:00", tz=tz).to_pydatetime()

    monkeypatch.setattr(overview, "datetime", Clock)
    monkeypatch.setenv("APP_DATA", str(tmp_path / "app"))
    _classification_file(monkeypatch, tmp_path)
    _loaders(monkeypatch, prices)
    storage.write_parquet(bi.build_value_chain(), "insight", "value_chain.parquet")
    bi._write_status(
        [
            {
                "dataset": "value_chain",
                "status": "ok",
                "as_of": AS_OF,
                "built_at": f"{AS_OF}T21:40:00+09:00",
                "row_count": 1,
                "message": None,
            }
        ]
    )
    rows = {row["dataset"]: row for row in overview.get_data_status()["rows"]}
    return rows["value_chain"]


def test_data_trust_lists_value_chain(monkeypatch, tmp_path):
    row = _status_row(monkeypatch, tmp_path, _prices(gone=()))

    assert (row["label"], row["as_of"], row["core"]) == ("가치사슬", AS_OF, False)
    assert (row["level"], row["detail"]) == ("ok", "정상")


def test_data_trust_warns_while_a_member_has_no_price_on_the_base_date(monkeypatch, tmp_path):
    """새로 빌드했어도 분류표 종목이 기준일 시세에 없으면 경고로 남는다 — 조용히 빼지 않는다(§1.3)."""
    row = _status_row(monkeypatch, tmp_path)

    assert row["level"] == "warn"
    assert row["detail"] == "기준일 시세 없는 편입 종목 1개: 합성설계4(Z10008)"


# ---------------------------------------------------------------- 단계 미정 (§1·§2)
# 체인 편입은 확실하지만 공시에 단계별 금액이 없어 가장 큰 몫의 단계를 정할 수 없는 종목. 단계를 단정하지 않고
# stage=null·stage_candidates로 두며, 체인 합계에는 넣고 단계 집계에서는 뺀다.


def _unstaged_member(ticker="Z20005", name="합성미정1", candidates=("H1", "H3")):
    member = _member(ticker, name, "ship", None)
    member["stage_candidates"] = list(candidates)
    member["basis"] = [
        {"item": "엔진 부품과 선체 블록이 섞인 품목", "share_pct": 70.0, "chain": "ship", "stage": None},
        {"item": "합성 엔진 부품", "share_pct": 10.0, "chain": "ship", "stage": "H1"},
        {"item": "기타", "share_pct": 20.0, "chain": None, "stage": None},
    ]
    return member


def _with_unstaged() -> dict:
    data = _classification()
    data["members"].append(_unstaged_member())
    return data


def _broken_unstaged(mutate):
    data = _with_unstaged()
    mutate(data["members"][-1])
    return data


def test_validator_accepts_a_member_whose_stage_the_filing_cannot_settle():
    data = _with_unstaged()
    assert vc.validate_classification(data) is data


@pytest.mark.parametrize(
    "mutate, message",
    [
        (lambda m: m.pop("stage_candidates"), "단계 후보"),
        (lambda m: m.update(stage_candidates=["H1"]), "단계 후보가 둘 이상"),
        (lambda m: m.update(stage_candidates=["H1", "H1"]), "단계 후보가 둘 이상"),
        (lambda m: m.update(stage_candidates=["H1", "S1"]), "단계 'S1'는 체인 ship에 없습니다"),
        (lambda m: m.update(stage="H1"), "stage_candidates"),
        (lambda m: m["basis"][0].update(chain="semi"), r"basis\[0\]"),
        (lambda m: m["basis"][0].update(stage="H3"), "단계를 모르는 근거 행이 없습니다"),
    ],
)
def test_validator_refuses_a_broken_unstaged_member(mutate, message):
    with pytest.raises(ValueError, match=message):
        vc.validate_classification(_broken_unstaged(mutate))


def _settled_with_a_loose_row(settled, loose, rival=0.0) -> dict:
    """단계를 정한 종목(H1)인데 체인 행 하나는 어느 단계인지 공시가 적지 않은 경우."""
    data = _classification()
    member = _member("Z20006", "합성정함1", "ship", "H1")
    member["basis"] = [
        {"item": "합성 엔진 부품", "share_pct": settled, "chain": "ship", "stage": "H1"},
        {"item": "합성 선체 블록", "share_pct": rival, "chain": "ship", "stage": "H3"},
        {"item": "단계를 적지 않은 선박 품목", "share_pct": loose, "chain": "ship", "stage": None},
    ]
    data["members"].append(member)
    return data


def test_a_staged_member_may_keep_a_loose_row_too_small_to_change_its_stage():
    """단계를 모르는 행을 다른 단계에 모두 더해도 정한 단계가 가장 크면 단계는 금액으로 정해진 것이다."""
    data = _settled_with_a_loose_row(settled=52.0, loose=11.0, rival=20.0)
    assert vc.validate_classification(data) is data


@pytest.mark.parametrize("settled, loose, rival", [(40.0, 40.0, 0.0), (40.0, 25.0, 20.0), (0.0, 60.0, 0.0)])
def test_a_staged_member_may_not_keep_a_loose_row_that_could_change_its_stage(settled, loose, rival):
    data = _settled_with_a_loose_row(settled, loose, rival)
    with pytest.raises(ValueError, match=r"Z20006.*단계를 모르는 근거 행"):
        vc.validate_classification(data)


def test_the_unstaged_key_is_reserved():
    data = _broken(lambda d: d["chains"][1]["stages"].append({"key": "unstaged", "name": "미정"}))
    with pytest.raises(ValueError, match="'unstaged'"):
        vc.validate_classification(data)


UNSTAGED_SPEC = {**SPEC, "Z20005": ((0.10, 0.05, 0.03), (1500, 1500, 1500, 1500), 5e9)}


@pytest.fixture(scope="module")
def unstaged_report():
    return vc.build_report(_with_unstaged(), _prices(spec=UNSTAGED_SPEC), _flows())


def test_an_unstaged_member_is_listed_apart_from_the_stations(unstaged_report):
    ship = _chain(unstaged_report, "ship")
    for stage in ship["stages"]:
        assert "Z20005" not in [row["ticker"] for row in stage["stocks"]]
    block = ship["unstaged"]
    assert block["key"] == "unstaged" and block["name"] == "단계 미정"
    assert [row["ticker"] for row in block["stocks"]] == ["Z20005"]
    assert block["stocks"][0]["stage_candidates"] == ["H1", "H3"]
    assert (block["members"], block["aggregated"]) == (1, 1)
    assert ship["members"] == 5
    assert _chain(unstaged_report, "semi")["unstaged"] is None
    assert _stock(unstaged_report, "Z20001")["stage_candidates"] is None


@pytest.mark.parametrize("period", ["1d", "1w", "1m"])
def test_the_chain_return_counts_the_unstaged_member(unstaged_report, period):
    ship = _chain(unstaged_report, "ship")
    blocks = [stage["periods"][period] for stage in ship["stages"]] + [ship["unstaged"]["periods"][period]]
    assert sum(b["contribution"] for b in blocks if b["n"]) == pytest.approx(
        ship["periods"][period]["cap_weighted"], abs=5e-6
    )
    assert sum(b["chain_weight"] for b in blocks if b["n"]) == pytest.approx(1.0, abs=5e-6)
    index = {"1m": 0, "1w": 1, "1d": 2}[period]
    pooled = [(UNSTAGED_SPEC[t][1][index], UNSTAGED_SPEC[t][0][index]) for t in ("Z20001", "Z20002", "Z20003", "Z20004", "Z20005")]
    expected = sum(cap * ret for cap, ret in pooled) / sum(cap for cap, _ in pooled)
    assert ship["periods"][period]["cap_weighted"] == pytest.approx(expected, abs=1e-6)


def test_the_unstaged_block_can_lead_the_chain_but_is_never_the_top_stage(unstaged_report):
    month = _chain(unstaged_report, "ship")["periods"]["1m"]
    assert (month["lead_stage"], month["top_stage"]) == ("unstaged", "H1")
    assert month["sentence"] == (
        "조선 체인 1개월 +4.1%(시총가중)는 단계 미정 종목(체인 시총의 27%, +10.0%)이 좌우했습니다. "
        "가장 많이 오른 단계는 엔진·기계(+2.9%)입니다."
    )


def test_method_notes_count_the_companies_the_filings_cannot_settle(report):
    """판정 불가 회사는 화면에 없으므로 몇 곳을 왜 뺐는지 방법 설명이 말한다."""
    count = report["coverage"]["excluded"]["insufficient"]
    assert count > 0
    assert any(f"회사 {count}곳은 넣지 않았습니다" in note for note in report["method"]["notes"])
    assert not any("넣지 않았습니다" in note for note in vc.method_notes("합성 기간", undecided=0))


def test_method_notes_explain_the_unstaged_block():
    assert any("단계 미정" in note for note in vc.method_notes("합성 기간"))


# pandas 3은 문자열 열의 None을 NaN으로 바꾼다(future.infer_string). 단계 미정 종목의 빈 단계가 응답에 NaN으로 새면
# report_json(allow_nan=False)이 멈추므로, 두 길(기준일 시세 없음 목록·괴리 문장의 종목)을 pandas 3 방식으로도 잰다.
@pytest.fixture(params=[False, True], ids=["pandas2-strings", "pandas3-strings"])
def string_inference(request):
    with pd.option_context("future.infer_string", request.param):
        yield


def test_an_unstaged_member_without_a_base_date_price_keeps_a_null_stage(string_inference):
    report = vc.build_report(_with_unstaged(), _prices(spec=UNSTAGED_SPEC, gone=("Z10008", "Z20005")), _flows())
    gone = [row for row in report["coverage"]["missing_members"] if row["ticker"] == "Z20005"]
    assert gone == [{"ticker": "Z20005", "name": "합성미정1", "chain": "ship", "stage": None}]
    assert json.loads(vc.report_json(report))["coverage"]["missing_members"][-1]["stage"] is None


# 시총이 작고 크게 오른 단계 미정 종목이 동일가중을 끌어올려 괴리 문장의 종목이 된다
DRIVER_SPEC = {**SPEC, "Z20005": ((0.80, 0.05, 0.03), (50, 50, 50, 50), 5e8)}


def test_an_unstaged_gap_driver_keeps_a_null_stage(string_inference):
    report = vc.build_report(_with_unstaged(), _prices(spec=DRIVER_SPEC), _flows())
    driver = _chain(report, "ship")["periods"]["1m"]["divergence"]["driver"]
    assert (driver["ticker"], driver["stage"]) == ("Z20005", None)
    text = vc.report_json(report)
    assert json.loads(text)["chains"][1]["periods"]["1m"]["divergence"]["driver"]["stage"] is None
