"""종목이 나온 뉴스와 장중 노트를 30일 모은다 (설계 2026-12-11 §4).

뉴스는 편집팀 발행본(`market_desk/board.json`) 하나에서만 온다. 발행본에는 반나절에서 하루치만 남고 회사 표시도 없다.
그래서 알림 폴러가 새 글을 볼 때마다 제목에서 회사 이름을 찾아, 찾은 글만 `market_desk/stock_news.json`에 쌓는다.

틀린 연결보다 빠진 연결을 택한다.
- 이름의 앞뒤가 다른 글자로 이어지면 그 회사가 아니다(카카오뱅크 ≠ 카카오, 배럴당 ≠ 배럴). 뒤에는 조사만 허용한다
- 세 글자 이하 이름은 다른 뜻이 없는 것만 골라 허용한다. 그룹 이름(한화·LG), 보통명사, 언론사 이름은 연결하지 않는다
- 제목에 없고 본문에만 나온 회사는 연결하지 않는다
"""

import re
from collections import Counter
from collections.abc import Callable
from datetime import datetime, timedelta

KEEP_DAYS = 30
HEARTBEAT = timedelta(hours=1)  # 새 글이 없어도 살아 있다는 기록을 남기는 간격
STALE = timedelta(hours=3)

# 세 글자 이하인데 기사 제목에서 다른 뜻으로 쓰이지 않는 이름.
_SHORT = set(
    "안랩 쏘카 휴젤 루닛 뷰노 씨젠 엔켐 파두 웹젠 쿠콘 농심 한샘 한섬 영풍 풍산 기아 KT HMM "
    "카카오 현대차 이마트 오뚜기 넷마블 하이브 빙그레 풀무원 종근당 녹십자 코웨이 진에어 팬오션 컴투스 신라젠 "
    "인바디 덴티움 메지온 큐렉소 젬백스 쏠리드 솔루엠 이노션 한진칼 쇼박스 아난티 케어젠 펩트론 올릭스 모나미 "
    "가비아 덱스터 클리오 파트론 테크윙 클로봇".split()
)
# 네 글자 이상인데 보통명사·그룹 이름·언론사·다른 기관으로 읽히는 이름.
_UNSAFE = set(
    "미래산업 우리산업 우리기술 우리바이오 하나기술 특수건설 평화산업 고려산업 부산산업 미래반도체 바이오플러스 디바이스 "
    "모나리자 파라다이스 노브랜드 한국공항 한국석유 한국가구 한국철강 한국컴퓨터 대한과학 서울가스 메가스터디 HD현대 "
    "HS효성 NICE KCTC SKAI 아시아경제 한국경제TV 디지틀조선 iMBC".split()
)
# 기사에서 쓰는 다른 이름 → 종목 마스터의 이름.
_ALIASES = {
    "네이버": "NAVER", "삼성SDS": "삼성에스디에스", "에쓰오일": "S-Oil", "포스코홀딩스": "POSCO홀딩스",
    "한국전력공사": "한국전력", "한전": "한국전력", "현대자동차": "현대차", "SKT": "SK텔레콤", "엔씨소프트": "NC",
    "JYP엔터테인먼트": "JYP Ent.", "SM엔터테인먼트": "에스엠",
}
# 함께 있어야 그 회사로 보는 말.
_NEEDS = {"기아": re.compile(r"현대차|현대자동차|자동차|완성차|전기차|하이브리드|노조|임단협|리콜|SUV|PBV|EV\d")}
_NOT_NEXT = {"KT": r"(?!\s?(?:위즈|롤스터|소닉붐))"}

_LETTER = "가-힣A-Za-z0-9&"
_PARTICLES = (
    "에서는|에서|에게|에는|에도|으로|까지|부터|보다|이나|이며|측은|측이|측|등이|등은|등의|등|"
    "은|는|이|가|을|를|의|에|와|과|도|로|만|나|며"
)
# "연합뉴스: …" — 편집팀 제목 앞의 매체 표시.
_CREDIT = re.compile(r"^[^:：\n]{1,40}[:：]\s+")


def matcher(names: dict[str, str]) -> Callable[[str], list[str]]:
    """종목코드 → 이름표로 제목에서 종목코드를 찾는 함수를 만든다. 나온 순서대로, 중복 없이."""
    common = {t: n.strip() for t, n in names.items() if n and t.endswith("0") and "스팩" not in n}
    shared = {name for name, count in Counter(common.values()).items() if count > 1}
    tickers = {
        name: ticker
        for ticker, name in common.items()
        if name not in shared and name not in _UNSAFE and (len(name) > 3 or name in _SHORT)
    }
    by_name = {name: ticker for ticker, name in common.items() if name not in shared}
    tickers.update({alias: by_name[name] for alias, name in _ALIASES.items() if name in by_name})
    if not tickers:
        return lambda text: []
    listed = "|".join(re.escape(name) + _NOT_NEXT.get(name, "") for name in sorted(tickers, key=len, reverse=True))
    pattern = re.compile(f"(?<![{_LETTER}])({listed})(?=(?:{_PARTICLES})?(?![{_LETTER}]))")

    def find(text: str) -> list[str]:
        found = (m[1] for m in pattern.finditer(text))
        return list(dict.fromkeys(tickers[n] for n in found if n not in _NEEDS or _NEEDS[n].search(text)))

    return find


def _article(item: dict, find) -> dict | None:
    source = next((s for s in item["sources"] if s.get("title") == item["title"]), None) or next(
        iter(item["sources"]), None
    )
    if not source:
        return None
    tickers = find(f"{item['title']}\n{_CREDIT.sub('', item['headline'])}")
    if not tickers:
        return None
    return {
        "id": item["id"], "kind": "news", "tickers": tickers, "title": item["title"], "publisher": item["publisher"],
        "url": str(source["url"]), "headline": item["headline"], "update": item["update"],
        "published_at": item["published_at"],
    }


def _notes(note: dict) -> list[dict]:
    """노트가 종목코드와 함께 든 종목마다 한 건. 이름만 있는 종목은 연결하지 않는다."""
    return [
        {
            "id": f"{note['id']}:{stock['ticker']}", "kind": "note", "tickers": [stock["ticker"]],
            "title": stock["reason"], "label": stock["label"], "headline": note["headline"],
            "chg_pct": stock.get("chg_pct"), "sources": stock.get("sources") or [],
            "published_at": note["published_at"],
        }
        for stock in note.get("stocks") or []
        if stock.get("ticker")
    ]


def _at(item: dict) -> datetime:
    return datetime.fromisoformat(item["published_at"])


def collect(
    saved: dict | None, articles: list[dict], notes: list[dict], now: datetime, names: Callable[[], dict[str, str]]
) -> dict | None:
    """보관본에 새 글을 더한 새 보관본. 바뀐 것이 없고 기록할 때도 아니면 None.

    `names`는 처음 보는 뉴스가 있을 때만 부른다(이름표 읽기는 2분마다 하기에 비싸다).
    """
    seen = set((saved or {}).get("seen") or [])
    keys = {f"{item['id']}@{item['published_at']}": item for item in articles}
    note_keys = {f"{note['id']}@{note['published_at']}": note for note in notes}
    fresh = [item for key, item in keys.items() if key not in seen]
    fresh_notes = [note for key, note in note_keys.items() if key not in seen]
    if saved and not fresh and not fresh_notes and now - datetime.fromisoformat(saved["checked_at"]) < HEARTBEAT:
        return None
    items = {item["id"]: item for item in (saved or {}).get("items") or []}
    if fresh:
        find = matcher(names())
        # 오래된 것부터 — 한 사건의 최신 글이 앞선 글을 대신한다
        for item in sorted(fresh, key=_at):
            items.pop(item["id"], None)
            if kept := _article(item, find):
                items[kept["id"]] = kept
    for note in fresh_notes:
        items.update({kept["id"]: kept for kept in _notes(note)})
    recent = [item for item in items.values() if now - _at(item) < timedelta(days=KEEP_DAYS)]
    return {
        "version": 1,
        "since": (saved or {}).get("since") or now.isoformat(),
        "checked_at": now.isoformat(),
        "seen": sorted([*keys, *note_keys]),
        "items": sorted(recent, key=_at, reverse=True),
    }


def common_ticker(ticker: str) -> str:
    """우선주는 보통주의 소식을 본다."""
    return ticker[:5] + "0"


def view(saved: dict | None, ticker: str, now: datetime) -> dict:
    """한 종목의 소식. 상태: awaiting(아직 모으기 전), ready, stale(세 시간 넘게 확인하지 못함)."""
    if not saved:
        return {"state": "awaiting", "since": None, "checked_at": None, "days": KEEP_DAYS, "items": []}
    wanted = common_ticker(ticker)
    late = now - datetime.fromisoformat(saved["checked_at"]) > STALE
    return {
        "state": "stale" if late else "ready",
        "since": saved["since"],
        "checked_at": saved["checked_at"],
        "days": KEEP_DAYS,
        "items": [
            {key: value for key, value in item.items() if key != "tickers"}
            for item in saved["items"]
            if wanted in item["tickers"]
        ],
    }
