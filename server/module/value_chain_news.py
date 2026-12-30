"""가치사슬 단계별 보도 — 기간마다 그 단계 종목이 나온 원문 기사를 두 건까지 고른다 (설계 2026-12-11 가치사슬 §5).

재료는 둘이다: 저녁 배치가 쓴 보고서(insight/value_chain.parquet)와 알림 폴러가 30일 모은 종목 뉴스
(market_desk/stock_news.json). 새로 모으는 것은 없다.

- 기간은 수익률과 같다. 시작일 장 마감(15:30)부터 기준일 자정까지 나온 글만 센다. 기준일 뒤의 글은 이 수익률보다 뒤의
  일이다.
- 단계 값에 넣은 종목만 본다('거래 적음'과 그 기간 수익률이 없는 종목은 뺀다).
- 순서는 단계 시가총액을 많이 움직인 종목부터다. 움직인 금액 = 기준일 시가총액 × 수익률 ÷ (1 + 수익률)의 크기. 종목마다
  가장 최근 글 하나씩 먼저 싣고, 자리가 남으면 둘째 글을 싣는다.
- 장중 노트의 종목 문장은 대부분 지수 기여를 말로 옮긴 것이라 싣지 않는다. 노트가 인용한 기사 가운데 제목에 그 회사가
  나온 것만 싣는다.
- 같은 때 나온 글이라는 뜻이고, 움직인 까닭이라고 확인한 것은 아니다. 화면도 그렇게 적는다.
"""

from datetime import datetime, time, timedelta

from module import stock_news
from module.desk_news import ROUNDUP
from module.kr_intraday import KST

PER_STAGE = 2
CLOSE = time(15, 30)


def _blocks(chain: dict) -> list[dict]:
    return [*chain["stages"], *([chain["unstaged"]] if chain["unstaged"] else [])]


def _moved(stock: dict, period: str) -> float | None:
    """기간 동안 움직인 시가총액의 크기(원). 단계 값에 넣지 않은 종목은 None."""
    ret, cap = stock["returns"][period], stock["mktcap"]
    if stock["status"] != "aggregated" or ret is None or cap is None or ret <= -1:
        return None
    return abs(cap * ret / (1 + ret))


def _articles(items: list[dict], names: dict[str, str]) -> dict[str, list[dict]]:
    """종목코드 → 그 회사가 나온 기사(최신순). 같은 주소는 한 번만 센다."""
    find = stock_news.matcher(names)
    by_url: dict[str, tuple[dict, list[str]]] = {}
    for item in items:
        if item["kind"] == "news":
            by_url[item["url"]] = (item, item["tickers"])
            continue
        for source in item["sources"]:
            title = source.get("title") or ""
            if not ROUNDUP.match(title) and (tickers := find(title)):
                by_url.setdefault(source["url"], (source, tickers))
    found: dict[str, list[dict]] = {}
    for url, (source, tickers) in by_url.items():
        article = {"title": source["title"], "publisher": source["publisher"], "url": url,
                   "published_at": source["published_at"]}
        for ticker in tickers:
            found.setdefault(ticker, []).append(article)
    for articles in found.values():
        articles.sort(key=_at, reverse=True)
    return found


def _at(article: dict) -> datetime:
    return datetime.fromisoformat(article["published_at"])


def _stage(stocks: list[dict], period: str, articles: dict, start: datetime, end: datetime) -> dict | None:
    counted = [(moved, stock) for stock in stocks if (moved := _moved(stock, period)) is not None]
    counted.sort(key=lambda row: (-row[0], row[1]["ticker"]))
    ranked, urls = [], set()
    for rank, (_, stock) in enumerate(counted):
        inside = [a for a in articles.get(stock["ticker"], []) if start <= _at(a) < end]
        urls.update(a["url"] for a in inside)
        ranked += [(turn, rank, stock, article) for turn, article in enumerate(inside)]
    items: dict[str, dict] = {}
    for _, _, stock, article in sorted(ranked, key=lambda row: row[:2]):
        if len(items) < PER_STAGE and article["url"] not in items:
            items[article["url"]] = {
                "ticker": stock["ticker"], "name": stock["name"], "return": stock["returns"][period], **article,
            }
    return {"count": len(urls), "items": list(items.values())} if items else None


def _day(iso: str) -> datetime:
    return datetime.fromisoformat(iso[:10]).replace(tzinfo=KST)


def pick(report: dict, saved: dict | None, now: datetime) -> dict:
    """{state, as_of, since, checked_at, periods: {기간: {from, to, covered, chains: {체인: {단계: {count, items}}}}}}.

    covered는 그 기간을 얼마나 모았는지다: full, partial(모으기 시작한 때나 보관 기간이 기간 시작보다 늦다), none.
    since는 그때부터 모은 글이 남아 있다는 때다. 시작할 때 발행본에 있던 조금 앞선 글도 섞여 있다. 기사가 없는 단계는 싣지 않는다.
    """
    if not saved:
        return {"state": "awaiting", "as_of": report["as_of"], "since": None, "checked_at": None, "periods": {}}
    since = max(datetime.fromisoformat(saved["since"]), now - timedelta(days=stock_news.KEEP_DAYS))
    names = {
        stock["ticker"]: stock["name"] for chain in report["chains"] for block in _blocks(chain) for stock in block["stocks"]
    }
    articles = _articles(saved["items"], names)
    end = _day(report["as_of"]) + timedelta(days=1)
    periods = {}
    for period in report["periods"]:
        if not period["start"]:
            continue
        start = datetime.combine(_day(period["start"]), CLOSE, tzinfo=KST)
        chains = {}
        for chain in report["chains"]:
            stages = {
                block["key"]: found
                for block in _blocks(chain)
                if (found := _stage(block["stocks"], period["key"], articles, start, end))
            }
            if stages:
                chains[chain["key"]] = stages
        periods[period["key"]] = {
            "from": start.isoformat(),
            "to": end.isoformat(),
            "covered": "full" if since <= start else "none" if since >= end and not chains else "partial",
            "chains": chains,
        }
    late = now - datetime.fromisoformat(saved["checked_at"]) > stock_news.STALE
    return {
        "state": "stale" if late else "ready",
        "as_of": report["as_of"],
        "since": since.isoformat(),
        "checked_at": saved["checked_at"],
        "periods": periods,
    }
