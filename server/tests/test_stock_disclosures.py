"""종목별 공시 목록 — 최근 1년, 원문 제목 그대로 (설계 2026-12-11 §4). 회사와 공시는 합성이다."""

import json
import os
import sys

import pandas as pd
import pytest

from module import stock_disclosures as mod

_SCRIPTS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "scripts"))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

import build_insights as bi  # noqa: E402


def filing(no, day, ticker="900110", kind="I", title="단일판매ㆍ공급계약체결", rm="코", filer="합성바이오"):
    names = {"A": "정기공시", "B": "주요사항보고", "D": "지분공시", "I": "거래소공시"}
    return (no, pd.Timestamp(day), ticker, kind, names[kind], title, filer, rm, "합성바이오")


def table(*rows):
    return pd.DataFrame(rows, columns=mod.COLUMNS)


def report(df, ticker="900110", trading_days=()):
    out = mod.build_rows(df, pd.DatetimeIndex(trading_days))
    return mod.merge(*out.loc[out.ticker == ticker, ["report_json", "common_json"]].iloc[0])


def test_each_stock_lists_its_filings_newest_first():
    r = report(table(filing("20261201000001", "2026-12-01", kind="A", title="분기보고서 (2026.09)"),
                     filing("20261229000009", "2026-12-29"), filing("20261229000002", "2026-12-29", ticker="005930")))
    assert [(f["date"], f["title"], f["type"]) for f in r["filings"]] == [
        ("2026-12-29", "단일판매·공급계약체결", "거래소공시"), ("2026-12-01", "분기보고서 (2026.09)", "정기공시")]
    assert r["filings"][0]["url"] == "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20261229000009"
    assert (r["as_of"], r["ticker"]) == ("2026-12-29", "900110")


@pytest.mark.parametrize(
    ("raw", "title", "marks"),
    [("[기재정정]단일판매ㆍ공급계약체결", "단일판매·공급계약체결", ["기재정정"]),
     ("[첨부정정]주요사항보고서(유상증자결정)", "주요사항보고서(유상증자결정)", ["첨부정정"]),
     ("영업(잠정)실적(공정공시)", "영업(잠정)실적(공정공시)", [])],
)
def test_a_correction_is_a_mark_not_part_of_the_title(raw, title, marks):
    f = report(table(filing("20261229000009", "2026-12-29", title=raw)))["filings"][0]
    assert (f["title"], f["marks"], f["detail"]) == (title, marks, None)


@pytest.mark.parametrize(
    ("raw", "detail"),
    [("투자판단관련주요경영사항              (합성 신약(임상 2상) 승인)", "합성 신약(임상 2상) 승인"),
     ("투자판단관련주요경영사항              (국책과제 선정 (모델 개발,        1단계))", "국책과제 선정 (모델 개발, 1단계)"),
     ("투자판단관련주요경영사항     안내", "안내")],
)
def test_what_the_company_added_after_the_form_name_is_a_second_line(raw, detail):
    r = report(table(filing("20261229000009", "2026-12-29", title=raw)))
    assert (r["filings"][0]["title"], r["filings"][0]["detail"]) == ("투자판단관련주요경영사항", detail)
    assert r["sentence"].endswith("가장 최근은 12월 29일 투자판단관련주요경영사항입니다.")


def test_a_filing_corrected_or_withdrawn_later_says_so():
    df = table(filing("20261201000001", "2026-12-01", rm="코정"), filing("20261202000001", "2026-12-02"),
               filing("20261203000001", "2026-12-03", title="[기재정정]투자설명서", rm="정철"))
    assert [f["marks"] for f in report(df)["filings"]] == [["기재정정", "이후 정정됨", "철회됨"], [], ["이후 정정됨"]]


def test_the_sentence_says_when_the_latest_is_a_correction():
    df = table(filing("20261229000001", "2026-12-29", title="[기재정정]단일판매ㆍ공급계약체결"))
    assert report(df)["sentence"].endswith("12월 29일 단일판매·공급계약체결 기재정정입니다.")


def test_the_filer_is_shown_only_when_it_is_not_the_company():
    df = table(filing("20261201000001", "2026-12-01"), filing("20261202000001", "2026-12-02", kind="D", filer="국민연금공단",
                                                           title="주식등의대량보유상황보고서(약식)"))
    assert [f["filer"] for f in report(df)["filings"]] == ["국민연금공단", None]


def test_ownership_filings_keep_the_latest_twenty_and_their_count():
    rows = [filing(f"202612{d:02d}0000{i:02d}", f"2026-12-{d:02d}", kind="D", title="임원ㆍ주요주주특정증권등소유상황보고서")
            for d in range(1, 11) for i in range(5)]
    r = report(table(*rows, filing("20260301000001", "2026-03-01")))
    assert sum(f["type"] == "지분공시" for f in r["filings"]) == 20
    assert r["counts"] == {"거래소공시": 1, "지분공시": 50}
    assert r["filings"][-1]["type"] == "거래소공시"  # 지분공시가 많아도 다른 공시를 밀어내지 않는다


def test_the_sentence_counts_the_last_thirty_days_and_names_the_latest():
    df = table(filing("20261130000001", "2026-11-30"), filing("20261129000001", "2026-11-29"),
               filing("20261229000001", "2026-12-29", kind="D", title="임원ㆍ주요주주특정증권등소유상황보고서"),
               filing("20261215000001", "2026-12-15", title="현금ㆍ현물배당결정"))
    assert report(df)["sentence"] == (
        "최근 30일 공시 3건(지분공시 1건 포함). 지분공시를 빼면 가장 최근은 12월 15일 현금·현물배당결정입니다.")


def test_the_sentence_when_nothing_was_filed_recently():
    df = table(filing("20261001000001", "2026-10-01"), filing("20261229000002", "2026-12-29", ticker="005930"))
    assert report(df)["sentence"] == "최근 30일 공시가 없습니다. 가장 최근은 10월 1일 단일판매·공급계약체결입니다."


def test_the_sentence_with_only_ownership_filings():
    df = table(filing("20261220000001", "2026-12-20", kind="D", title="주식등의대량보유상황보고서(일반)"),
               filing("20261229000002", "2026-12-29", ticker="005930"))
    assert report(df)["sentence"] == "최근 30일 공시 1건은 모두 지분공시입니다."


def test_rows_without_a_ticker_and_older_than_a_year_are_left_out():
    df = table(filing("20261229000001", "2026-12-29"), filing("20251229000001", "2025-12-29"),
               filing("20251230000001", "2025-12-30"), filing("20261229000002", "2026-12-29", ticker=None))
    out = mod.build_rows(df, pd.DatetimeIndex([]))
    assert list(out.ticker) == ["900110"]
    assert [f["date"] for f in report(df)["filings"]] == ["2026-12-29", "2025-12-30"]


def test_a_full_year_is_called_a_year():
    df = table(filing("20261229000001", "2026-12-29"), filing("20251230000001", "2025-12-30", ticker="005930"))
    r = report(df, trading_days=["2025-12-29", "2025-12-30", "2026-12-29"])
    assert (r["period"], r["as_of"]) == ("최근 1년", "2026-12-29")


def test_until_a_year_is_collected_the_period_says_since_when():
    df = table(filing("20261229000001", "2026-12-29"), filing("20261001000001", "2026-10-01"))
    r = report(df, trading_days=["2026-09-30", "2026-10-01", "2026-12-29"])
    assert (r["period"], len(r["filings"])) == ("10월 1일부터", 2)


def test_filings_before_a_day_that_was_not_collected_are_left_out():
    """빠진 거래일 앞의 공시까지 세면 '전부'로 읽힌다."""
    df = table(filing("20261229000001", "2026-12-29"), filing("20261201000001", "2026-12-01"))
    r = report(df, trading_days=["2026-12-01", "2026-12-02", "2026-12-29"])
    assert (r["period"], r["counts"]) == ("12월 3일부터", {"거래소공시": 1})
    assert r["sentence"] == "12월 3일부터 공시 1건. 가장 최근은 12월 29일 단일판매·공급계약체결입니다."


def test_a_date_in_another_year_carries_its_year():
    df = table(filing("20251231000001", "2025-12-31"), filing("20261229000001", "2026-12-29", ticker="005930"))
    assert report(df)["sentence"] == "최근 30일 공시가 없습니다. 가장 최근은 2025년 12월 31일 단일판매·공급계약체결입니다."


def test_an_empty_table_is_refused():
    with pytest.raises(ValueError, match="공시"):
        mod.build_rows(table(), pd.DatetimeIndex([]))


def test_rows_are_ordered_by_ticker_for_row_group_reads():
    out = mod.build_rows(table(filing("1", "2026-12-29", ticker="900110"), filing("2", "2026-12-29", ticker="005930")),
                         pd.DatetimeIndex([]))
    assert list(out.ticker) == ["005930", "900110"] and json.loads(out.common_json.iloc[0])["as_of"] == "2026-12-29"


def test_the_builder_reads_the_lake_and_keeps_every_column_it_needs(monkeypatch):
    asked = {}

    def load(start):
        asked["start"] = start
        return table(filing("20261229000001", "2026-12-29")).assign(corp_code="1", market="KOSDAQ")

    monkeypatch.setattr(bi.qdata_api, "load_dart_disclosures", load, raising=False)
    monkeypatch.setattr(bi.qdata_api, "load_krx_prices", lambda **_: pd.DataFrame({"date": [pd.Timestamp("2026-12-28")]}))
    out = bi.build_stock_disclosures()
    assert list(out.ticker) == ["900110"] and out.as_of.iloc[0] == "2026-12-29" and "start" in asked
    assert json.loads(out.common_json.iloc[0])["period"] == "12월 29일부터"
