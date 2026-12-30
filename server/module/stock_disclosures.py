"""종목별 공시 목록 — 최근 1년 DART 접수 공시의 제목 (설계 2026-12-11 §4).

레이크 `dart_disclosures`(quant-data ADR-0051)를 종목마다 한 행으로 묶는다. 제목은 원문의 글자 그대로이고(가운뎃점만 화면
글자로 바꾼다), 말머리와 부제만 떼어 따로 싣는다. 본문은 읽지 않으므로 공시의 내용·중요도를 판단하지 않는다. 임원·주요주주 보고처럼 수가 많은 지분공시만 따로 세고,
최근 것만 싣는다.

첫 1년치는 여러 저녁에 나눠 받는다. 빠진 거래일이 있으면 그 앞은 쓰지 않고 '언제부터'인지 밝힌다 — 있는 날만 센 건수를
전부로 읽히지 않게 한다.
"""

import json
import re

import pandas as pd

COLUMNS = ["rcept_no", "date", "ticker", "type_code", "type_name", "report_nm", "flr_nm", "rm", "corp_name"]
OWNERSHIP = "D"
KEEP_OWNERSHIP = 20
KEEP_OTHERS = 100
RECENT_DAYS = 30
VIEWER = "https://dart.fss.or.kr/dsaf001/main.do?rcpNo="
_TAGS = re.compile(r"^((?:\[[^\]]+\]\s*)+)")


def _title(report_nm: str) -> tuple[str, str | None, list[str]]:
    """(서식 이름, 회사가 덧붙인 부제, 앞의 대괄호 말머리). 원천은 서식 이름과 부제 사이를 긴 공백으로 띄운다."""
    form, *rest = re.split(r"\s{2,}", report_nm.replace("ㆍ", "·").strip())
    detail = " ".join(rest)
    if detail.startswith("(") and detail.endswith(")"):
        detail = detail[1:-1].strip()
    head = _TAGS.match(form)
    if not head or head.end() == len(form):
        return form, detail or None, []
    return form[head.end() :], detail or None, re.findall(r"\[([^\]]+)\]", head[1])


def _filing(row) -> dict:
    title, detail, marks = _title(row.report_nm)
    # 비고의 '정'·'철'은 접수된 뒤 정정 신고가 있었거나 철회된 공시에 원천이 붙인다
    later = [mark for sign, mark in (("정", "이후 정정됨"), ("철", "철회됨")) if sign in (row.rm or "")]
    return {
        "id": row.rcept_no,
        "date": f"{row.date:%Y-%m-%d}",
        "type": row.type_name,
        "ownership": row.type_code == OWNERSHIP,
        "title": title,
        "detail": detail,
        "marks": marks + later,
        "filer": None if row.flr_nm == row.corp_name else row.flr_nm,
        "url": VIEWER + row.rcept_no,
    }


def _day(stamp: pd.Timestamp, as_of: pd.Timestamp) -> str:
    year = "" if stamp.year == as_of.year else f"{stamp.year}년 "
    return f"{year}{stamp.month}월 {stamp.day}일"


def _latest(row: pd.Series, as_of: pd.Timestamp) -> str:
    title, _, marks = _title(row["report_nm"])
    return f"가장 최근은 {_day(row['date'], as_of)} {' '.join([title, *marks])}입니다."


def _sentence(g: pd.DataFrame, as_of: pd.Timestamp, since: pd.Timestamp) -> str:
    """g는 최신순이다."""
    start = as_of - pd.Timedelta(days=RECENT_DAYS - 1)
    span = f"최근 {RECENT_DAYS}일" if since <= start else f"{_day(since, as_of)}부터"
    recent = g[g["date"] >= start]
    owned = int(recent["type_code"].eq(OWNERSHIP).sum())
    if recent.empty:
        return f"{span} 공시가 없습니다. {_latest(g.iloc[0], as_of)}"
    if owned == len(recent):
        return f"{span} 공시 {len(recent)}건은 모두 지분공시입니다."
    latest = _latest(g[g["type_code"].ne(OWNERSHIP)].iloc[0], as_of)
    if owned:
        return f"{span} 공시 {len(recent)}건(지분공시 {owned}건 포함). 지분공시를 빼면 {latest}"
    return f"{span} 공시 {len(recent)}건. {latest}"


def build_rows(filings: pd.DataFrame, trading_days: pd.DatetimeIndex) -> pd.DataFrame:
    """종목코드 순으로 [as_of, ticker, report_json, common_json]. 기준일은 목록의 마지막 접수일이다.

    공시가 한 건도 없는 거래일(`trading_days`)은 받지 못한 날이다. 그런 날이 있으면 마지막 빠진 날 다음부터만 쓴다.
    """
    if filings.empty:
        raise ValueError("DART 공시 목록이 비어 있다")
    as_of = filings["date"].max()
    since = as_of - pd.DateOffset(years=1) + pd.Timedelta(days=1)
    asked = trading_days[(trading_days >= since) & (trading_days <= as_of)]
    missed = asked.difference(pd.DatetimeIndex(filings["date"]))
    if len(missed):
        since = missed.max() + pd.Timedelta(days=1)
    period = f"{_day(since, as_of)}부터" if len(missed) else "최근 1년"
    common = json.dumps({"as_of": f"{as_of:%Y-%m-%d}", "period": period}, ensure_ascii=False)
    df = filings[filings["date"] >= since].dropna(subset=["ticker"])
    df = df.sort_values(["date", "rcept_no"], ascending=False)
    rows = []
    for ticker, g in df.groupby("ticker", sort=True):
        owned = g["type_code"].eq(OWNERSHIP)
        shown = pd.concat([g[owned].head(KEEP_OWNERSHIP), g[~owned].head(KEEP_OTHERS)])
        shown = shown.sort_values(["date", "rcept_no"], ascending=False)
        report = {
            "ticker": ticker,
            "sentence": _sentence(g, as_of, since),
            "counts": {str(k): int(v) for k, v in g["type_name"].value_counts().sort_index().items()},
            "filings": [_filing(row) for row in shown.itertuples()],
        }
        rows.append((f"{as_of:%Y-%m-%d}", ticker, json.dumps(report, ensure_ascii=False), common))
    return pd.DataFrame(rows, columns=["as_of", "ticker", "report_json", "common_json"])


def merge(report_json: str, common_json: str) -> dict:
    """API가 돌려줄 한 종목의 공시."""
    return {"state": "ready", **json.loads(common_json), **json.loads(report_json)}


def none(ticker: str, common_json: str) -> dict:
    """목록에 이 종목의 공시가 한 건도 없다."""
    return {"state": "none", **json.loads(common_json), "ticker": ticker, "sentence": None, "counts": {}, "filings": []}
