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

from module.desk_news import ROUNDUP

KEEP_DAYS = 30
HEARTBEAT = timedelta(hours=1)  # 새 글이 없어도 살아 있다는 기록을 남기는 간격
STALE = timedelta(hours=3)

# 세 글자 이하인데 기사 제목에 홀로 쓰여도 다른 뜻이 없는 이름. 목록에 없는 짧은 이름은 연결하지 않는다
# (디오·레이·모비스·율촌·로젠처럼 사람·다른 회사로 읽히거나, 대상·나무가처럼 보통 말이 된다).
_SHORT = set(
    """
    KT LF BYC DMS F&F GKL HLB HMM KCC NHN SFA SKC TYM 기아 농심 뉴온 노타 다날 닷밀 루닛 메쥬 멜콘 미코 바텍 베셀 뷰노 빅텍
    삐아 삼립 센코 솔본 심텍 쎄크 쏘카 씨젠 아톤 안랩 알멕 알톤 앱코 앱튼 엑셈 엔젯 엔켐 엠로 영풍 오텍 원텍 웹젠 윈팩 이렘
    인콘 인팩 제닉 컨텍 코셈 코칩 코콤 코텍 쿠콘 톱텍 툴젠 트윔 파두 팬젠 팸텍 퓨릿 풍산 핀텔 한샘 한섬 한싹 한컴 한켐 한탑
    한텍 휴럼 휴젤 희림 가비아 골프존 국순당 글로본 나노팀 나이벡 네오뷰 네오셈 네오팜 네이블 네패스 넥스틴 넥스틸 넷마블
    노머스 노바텍 녹십자 뉴로핏 뉴보텍 뉴인텍 다스코 덴티스 덴티움 듀오백 드림텍 디모아 디씨엠 디아이 디알젬 디알텍 디어유
    디와이 디젠스 디지캡 디티씨 라닉스 라온텍 라이콤 라파스 래블업 루미르 리메드 링네트 마니커 매드업 매커스 메지온 메카로
    모나미 모아텍 모토닉 모헨즈 미투온 민테크 바로팜 밸로프 버넥트 베뉴지 벨로크 부스타 뷰웍스 브릴스 브이씨 브이엠 브이티
    블루콤 비나텍 비덴트 비엠티 비투엔 비피도 빅솔론 빅텐츠 빙그레 삼양사 새빗켐 샌즈랩 샤페론 세니젠 센서뷰 셀리드 셀비온
    소마젠 솔루엠 쇼박스 수젠텍 스코넥 스페코 시디즈 시큐브 신라젠 신스틸 쎄노텍 쎄니트 쏘닉스 쏠리드 씨어스 씨이랩 씨큐브
    아난티 아모텍 아바코 아바텍 아셈스 아스트 아이윈 아이진 아이텍 알루코 알체라 액트로 앤씨앤 앱클론 양지사 에넥스 에스넷
    에스엘 에스엠 에스원 에스켐 에스텍 에이텀 에이텍 에코캡 엑시콘 엔비티 엔시스 엔알비 엔케이 엔텔스 엔투텍 엘디티 엘컴텍
    엘티씨 엠게임 엠비디 엠오티 엠투엔 예림당 예스티 오디텍 오뚜기 오리온 오리콤 오브젠 오비고 오토앤 오픈놀 올릭스 옵티팜
    와이랩 와이솔 와이씨 와이엠 우리넷 월덱스 웰크론 웹케시 위닉스 위드텍 위지트 윌비스 윙스풋 유니드 유니셈 유니슨 유니켐
    유라클 유비온 유엔젤 이글벳 이노뎁 이노션 이노진 이녹스 이니텍 이랜텍 이루온 이마트 이엔셀 이엘씨 이엘피 이엠넷 이엠텍
    이월드 이퓨쳐 인바디 인산가 인탑스 인터엠 인투셀 자이글 저스템 제너셈 제넥신 제노코 제이오 제이티 제테마 젬백스 져스텍
    종근당 지누스 지씨셀 지엔코 진에어 체시스 카카오 카티스 캠시스 컴투스 케어젠 케이씨 케이엠 케일럼 코렌텍 코맥스 코메론
    코미코 코미팜 코세스 코아스 코웨이 코위버 큐라클 큐렉소 큐로셀 큐알티 클로봇 클리오 테라뷰 테크엘 테크윙 토비스 트루엔
    티쓰리 티앤엘 티엘비 티엠씨 파라텍 파미셀 파세코 파워넷 파인텍 파커스 파트론 팜스빌 팜스코 팬오션 퍼스텍 퍼시스 펨트론
    펩트론 포메탈 폴레드 푸드웰 풀무원 퓨쳐켐 프로텍 플리토 피씨엘 피엔티 피엠티 하이딥 하이브 한네트 한진칼 한패스 해치텍
    현대차 휴니드 휴맥스 휴비스 휴비츠 휴스틸 휴온스
    """.split()
)
# 네 글자 이상인데 보통명사·그룹 이름·언론사·다른 기관으로 읽히는 이름.
_UNSAFE = set(
    "미래산업 우리산업 우리기술 우리바이오 하나기술 특수건설 평화산업 고려산업 부산산업 진흥기업 미래반도체 바이오플러스 "
    "바이오솔루션 바이오인프라 디바이스 플래스크 드래곤플라이 롤링스톤 뷰티스킨 멀티캠퍼스 알파AI 에이전트AI 모나리자 파라다이스 노브랜드 코리아나 한국공항 한국석유 한국가구 한국철강 한국화장품 한국컴퓨터 대한과학 "
    "서울가스 메가스터디 HD현대 HS효성 NICE KCTC SKAI 아시아경제 한국경제TV 디지틀조선 iMBC".split()
)
# 기사에서 쓰는 다른 이름 → 종목 마스터의 이름.
_ALIASES = {
    "네이버": "NAVER", "삼성SDS": "삼성에스디에스", "에쓰오일": "S-Oil", "포스코홀딩스": "POSCO홀딩스",
    "한국전력공사": "한국전력", "한전": "한국전력", "현대자동차": "현대차", "SKT": "SK텔레콤", "하이닉스": "SK하이닉스",
    "LG엔솔": "LG에너지솔루션", "LGD": "LG디스플레이", "SK이노": "SK이노베이션", "한화에어로": "한화에어로스페이스",
    "한국항공우주산업": "한국항공우주", "KAI": "한국항공우주", "한국타이어": "한국타이어앤테크놀로지", "엔씨소프트": "NC",
    "JYP엔터테인먼트": "JYP Ent.", "SM엔터테인먼트": "에스엠", "GC녹십자": "녹십자", "IBK기업은행": "기업은행",
    "하나금융": "하나금융지주", "우리금융": "우리금융지주", "신한금융": "신한지주", "신한금융지주": "신한지주",
    "KB금융지주": "KB금융", "BNK금융": "BNK금융지주",
}
# 함께 있어야 그 회사로 보는 말.
_NEEDS = {"기아": re.compile(r"현대차|현대자동차|자동차|완성차|전기차|하이브리드|노조|임단협|리콜|SUV|PBV|EV\d")}
# 함께 있으면 그 회사가 아닌 말.
_NOT_WITH = {"오리온": re.compile(r"우주|NASA|나사|달 탐사|아르테미스|별자리|성운")}
# 경기 기사는 구단 이야기다 — 회사 소식으로 싣지 않는다.
_SPORTS = re.compile(r"농구|배구|야구|축구|탁구|배드민턴|핸드볼|e스포츠|V리그|K리그|KBO|KBL|LCK|\d연패|전적\]|홈경기|[Kk][Tt] ?위즈|롤스터|소닉붐")
# 증권사는 남의 종목에 의견을 낸 쪽으로 제목에 자주 나온다.
_RATING = re.compile(r"목표가|목표주가|적정주가|투자의견")
_QUOTES = "\"“”'‘’"

_LETTER = "가-힣A-Za-z0-9&"
_PARTICLES = (
    "에서는|에서|에게|에는|에도|으로|까지|부터|보다|이나|이며|측은|측이|측|등이|등은|등의|등|"
    "은|는|이|가|을|를|의|에|와|과|도|로|만|나|며"
)
# "연합뉴스: …" — 편집팀 제목 앞의 매체 표시.
_CREDIT = re.compile(r"^[^:：\n]{1,40}[:：]\s+")


def _is_subject(name: str, text: str) -> bool:
    if name in _NEEDS:
        return bool(_NEEDS[name].search(text))
    if name in _NOT_WITH:
        return not _NOT_WITH[name].search(text)
    if not name.endswith("증권"):
        return True
    quoted = rf"{re.escape(name)}\s*[{_QUOTES}]|[{_QUOTES}][\s\-…·]*{re.escape(name)}"
    return not (_RATING.search(text) or re.search(quoted, text))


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
    listed = "|".join(re.escape(name) for name in sorted(tickers, key=len, reverse=True))
    pattern = re.compile(f"(?<![{_LETTER}])({listed})(?=(?:{_PARTICLES})?(?![{_LETTER}]))")

    def find(text: str) -> list[str]:
        if _SPORTS.search(text):
            return []
        names_found = (m[1] for m in pattern.finditer(text))
        return list(dict.fromkeys(tickers[name] for name in names_found if _is_subject(name, text)))

    return find


def _original(item: dict) -> dict | None:
    """보이는 제목의 기사. 원문 제목을 몰라 편집 제목을 보이는 글은 인용한 기사로 잇되, 헤드라인 모음으로는 잇지 않는다."""
    titled = (source for source in item["sources"] if source.get("title") == item["title"])
    cited = (source for source in item["sources"] if not ROUNDUP.match(source.get("title") or ""))
    return next(titled, None) or next(cited, None)


def _article(item: dict, find) -> dict | None:
    source = _original(item)
    tickers = find(f"{item['title']}\n{_CREDIT.sub('', item['headline'])}") if source else []
    if not tickers:
        return None
    return {
        "id": item["id"], "kind": "news", "tickers": tickers, "title": item["title"], "publisher": item["publisher"],
        "url": str(source["url"]), "headline": item["headline"], "update": item["update"],
        "published_at": item["published_at"],
    }


def common_ticker(ticker: str) -> str:
    """우선주는 보통주의 소식을 본다."""
    return ticker[:5] + "0"


def _notes(note: dict, listed: dict[str, str], find) -> list[dict]:
    """노트가 종목코드와 함께 든 종목마다 한 건. 코드와 이름이 같은 회사일 때만 잇는다.

    우선주를 다룬 노트는 보통주 화면에도 나오므로 우선주의 등락률은 싣지 않는다.
    """
    kept = []
    for stock in note.get("stocks") or []:
        ticker = stock.get("ticker") or ""
        if listed.get(ticker) != stock["name"] and ticker not in find(stock["name"]):
            continue
        common = common_ticker(ticker)
        kept.append({
            "id": f"{note['id']}:{ticker}", "kind": "note", "tickers": [common], "title": stock["reason"],
            "label": stock["label"], "headline": note["headline"],
            "chg_pct": stock.get("chg_pct") if ticker == common else None, "sources": stock.get("sources") or [],
            "published_at": note["published_at"],
        })
    return kept


def _at(item: dict) -> datetime:
    return datetime.fromisoformat(item["published_at"])


def collect(
    saved: dict | None, articles: list[dict], notes: list[dict], now: datetime, names: Callable[[], dict[str, str]]
) -> dict | None:
    """보관본에 새 글을 더한 새 보관본. 바뀐 것이 없고 기록할 때도 아니면 None.

    `names`는 처음 보는 글이 있을 때만 부른다(이름표 읽기는 2분마다 하기에 비싸다).
    """
    seen = set((saved or {}).get("seen") or [])
    keys = {f"{item['id']}@{item['published_at']}": item for item in articles}
    note_keys = {f"{note['id']}@{note['published_at']}": note for note in notes}
    fresh = [item for key, item in keys.items() if key not in seen]
    fresh_notes = [note for key, note in note_keys.items() if key not in seen]
    if saved and not fresh and not fresh_notes and now - datetime.fromisoformat(saved["checked_at"]) < HEARTBEAT:
        return None
    items = {item["id"]: item for item in (saved or {}).get("items") or []}
    if fresh or fresh_notes:
        listed = names()
        find = matcher(listed)
        # 오래된 것부터 — 한 사건의 최신 글이 앞선 글을 대신한다
        for item in sorted(fresh, key=_at):
            items.pop(item["id"], None)
            if kept := _article(item, find):
                items[kept["id"]] = kept
        for note in sorted(fresh_notes, key=_at):
            items = {key: item for key, item in items.items() if not key.startswith(f"{note['id']}:")}
            items.update({kept["id"]: kept for kept in _notes(note, listed, find)})
    recent = [item for item in items.values() if now - _at(item) < timedelta(days=KEEP_DAYS)]
    return {
        "version": 1,
        "since": (saved or {}).get("since") or now.isoformat(),
        "checked_at": now.isoformat(),
        "seen": sorted([*keys, *note_keys]),
        "items": sorted(recent, key=_at, reverse=True),
    }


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
