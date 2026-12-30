"""종목별 공시 목록 — 최근 1년 DART 접수 공시의 제목 (설계 2026-12-11 §4).

레이크 `dart_disclosures`(quant-data ADR-0051)를 종목마다 한 행으로 묶는다. 제목은 원문 그대로이고 가운뎃점만 화면 글자로
바꾼다. 본문은 읽지 않으므로 공시의 내용·중요도를 판단하지 않는다. 임원·주요주주 보고처럼 수가 많은 지분공시만 따로 세고,
최근 것만 싣는다.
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


def _title(report_nm: str) -> tuple[str, str | None]:
    """('단일판매·공급계약체결', '기재정정') — 앞의 대괄호 말머리는 꼬리표로 뗀다."""
    name = report_nm.replace("ㆍ", "·").strip()
    head = _TAGS.match(name)
    if not head or head.end() == len(name):
        return name, None
    return name[head.end() :], "·".join(re.findall(r"\[([^\]]+)\]", head[1]))


def _filing(row) -> dict:
    title, tag = _title(row.report_nm)
    return {
        "id": row.rcept_no,
        "date": f"{row.date:%Y-%m-%d}",
        "type": row.type_name,
        "ownership": row.type_code == OWNERSHIP,
        "title": title,
        "tag": tag,
        "corrected_later": "정" in (row.rm or ""),
        "filer": None if row.flr_nm == row.corp_name else row.flr_nm,
        "url": VIEWER + row.rcept_no,
    }


def _day(stamp: pd.Timestamp) -> str:
    return f"{stamp.month}월 {stamp.day}일"


def _sentence(g: pd.DataFrame, as_of: pd.Timestamp) -> str:
    """g는 최신순이다."""
    recent = g[g["date"] > as_of - pd.Timedelta(days=RECENT_DAYS)]
    owned = int(recent["type_code"].eq(OWNERSHIP).sum())
    others = g[g["type_code"].ne(OWNERSHIP)]
    if recent.empty:
        last = g.iloc[0]
        return f"최근 {RECENT_DAYS}일 공시가 없습니다. 가장 최근은 {_day(last['date'])} {_title(last['report_nm'])[0]}입니다."
    if owned == len(recent):
        return f"최근 {RECENT_DAYS}일 공시 {len(recent)}건은 모두 지분공시입니다."
    last = others.iloc[0]
    latest = f"가장 최근은 {_day(last['date'])} {_title(last['report_nm'])[0]}입니다."
    if owned:
        return f"최근 {RECENT_DAYS}일 공시 {len(recent)}건(지분공시 {owned}건 포함). 지분공시를 빼면 {latest}"
    return f"최근 {RECENT_DAYS}일 공시 {len(recent)}건. {latest}"


def build_rows(filings: pd.DataFrame) -> pd.DataFrame:
    """종목코드 순으로 [as_of, ticker, report_json, common_json]. 기준일은 목록의 마지막 접수일이다."""
    if filings.empty:
        raise ValueError("DART 공시 목록이 비어 있다")
    as_of = filings["date"].max()
    df = filings[filings["date"] > as_of - pd.DateOffset(years=1)]
    common = json.dumps(
        {"as_of": f"{as_of:%Y-%m-%d}", "since": f"{df['date'].min():%Y-%m-%d}", "recent_days": RECENT_DAYS},
        ensure_ascii=False,
    )
    df = df.dropna(subset=["ticker"]).sort_values(["date", "rcept_no"], ascending=False)
    rows = []
    for ticker, g in df.groupby("ticker", sort=True):
        owned = g["type_code"].eq(OWNERSHIP)
        shown = pd.concat([g[owned].head(KEEP_OWNERSHIP), g[~owned].head(KEEP_OTHERS)])
        shown = shown.sort_values(["date", "rcept_no"], ascending=False)
        report = {
            "ticker": ticker,
            "sentence": _sentence(g, as_of),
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
