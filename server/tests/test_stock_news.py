"""종목이 나온 뉴스·장중 노트 모으기 — 이름 맞추기 규칙과 30일 보관 (설계 2026-12-11 §4). 회사는 규칙 확인용이다."""

from datetime import datetime, timedelta

import pytest

from module import stock_news
from module.kr_intraday import KST

NOW = datetime(2026, 12, 30, 10, 0, tzinfo=KST)
NAMES = {
    "005930": "삼성전자", "000660": "SK하이닉스", "452400": "이닉스", "035720": "카카오", "323410": "카카오뱅크",
    "005380": "현대차", "000270": "기아", "267790": "배럴", "011370": "서한", "053620": "태양", "012790": "신일제약",
    "035420": "NAVER", "018260": "삼성에스디에스", "033780": "KT&G", "030200": "KT", "000880": "한화",
    "012450": "한화에어로스페이스", "032800": "판타지오", "025560": "미래산업", "034120": "SBS", "015760": "한국전력",
    "042660": "한화오션", "003550": "LG", "066570": "LG전자", "028050": "삼성E&A", "010950": "S-Oil", "001440": "대한전선",
    "000810": "삼성화재", "067160": "SOOP", "039490": "키움증권", "139480": "이마트", "030610": "교보증권", "024110": "기업은행",
    "373220": "LG에너지솔루션", "034220": "LG디스플레이", "086790": "하나금융지주", "174900": "앱클론", "271560": "오리온",
    "039570": "디오", "250060": "모비스", "038620": "위즈코프", "214610": "롤링스톤",
}


@pytest.fixture(scope="module")
def find():
    return stock_news.matcher(NAMES)


@pytest.mark.parametrize(
    ("text", "tickers"),
    [
        ("신한투자증권, 삼성전자·SK하이닉스 목표주가 하향", ["005930", "000660"]),
        ("삼성전자가 새 공정을 공개했다", ["005930"]),
        ("'삼성전자' 노사, 임금 합의", ["005930"]),
        ("카카오뱅크, 외화통장 출시", ["323410"]),
        ("카카오톡 이용 약관 변경", []),
        ("네이버·카카오, 광고 요금 조정", ["035420", "035720"]),
        ("삼성SDS 물류 플랫폼 수주", ["018260"]),
        ("KT&G 해외 공장 가동", ["033780"]),
        ("KT, 해킹 피해 보상안 발표", ["030200"]),
        ("한화에어로스페이스, 천검 출하식 개최", ["012450"]),
        ("두산에너빌리티·LS전선·대한전선 수주잔고 증가", ["001440"]),
        ("삼성E&A와 S-Oil 계약", ["028050", "010950"]),
        ("한국전력공사 요금 동결", ["015760"]),
        ("한전KPS 신임 사장 선임", []),
        ("현대차그룹 인사 단행", []),
    ],
)
def test_a_company_is_found_only_where_its_whole_name_stands(find, text, tickers):
    assert find(text) == tickers


@pytest.mark.parametrize(
    "text",
    [
        "WTI 2월물 1.2% 하락…배럴당 78.93달러 마감",
        "국제유가 배럴 기준 가격 공개",
        "쿠바 공습 관련 공개서한 게재",
        "중국 태양광 생산능력 조절",
        "태양 활동 극대기 관측",
        "한화 회장, 신년사 발표",
        "LG 트윈스 우승",
        "정부, 미래산업 육성 계획",
        "SBS 보도: 전세대출 제한",
        "수단 기아 위기 심화",
    ],
)
def test_ordinary_words_group_names_and_outlets_are_never_companies(find, text):
    assert find(text) == []


def test_kia_needs_a_word_about_cars(find):
    assert find("현대차·기아, 미국 50개주와 합의") == ["005380", "000270"]
    assert find("기아 노조, 임단협 가결") == ["000270"]


@pytest.mark.parametrize(
    "text",
    [
        "'왕빈 빠진' 삼성화재 3위 도약…SOOP은 4연패 탈출(종합)",
        "여자배구 삼성화재, 홈경기서 은퇴식",
        "[프로농구 수원전적] KT 76-74 LG",
        "KT 위즈, 새 외국인 투수 영입",
    ],
)
def test_a_match_report_is_not_company_news(find, text):
    assert find(text) == []


@pytest.mark.parametrize(
    ("text", "tickers"),
    [
        ('키움증권 "이마트, 자회사 실적 반등 기대"…목표가↑', ["139480"]),
        ('키움증권 "내년 코스피 상단 상향"', []),
        ('"삼성전자 4분기 영업익 최대 전망"…교보증권', ["005930"]),
        ("키움증권, 이마트 목표주가 하향", ["139480"]),
        ("키움증권, 3분기 영업이익 20% 증가", ["039490"]),
        ("금감원, 키움증권·교보증권 현장 검사", ["039490", "030610"]),
    ],
)
def test_a_broker_quoted_for_its_view_is_not_the_subject(find, text, tickers):
    assert find(text) == tickers


@pytest.mark.parametrize(
    ("text", "tickers"),
    [
        ("IBK기업은행, 소상공인 대출 확대", ["024110"]),
        ("하이닉스, 청주 공장 증설", ["000660"]),
        ("LG엔솔·LGD 신규 수주", ["373220", "034220"]),
        ("함영주 하나금융 회장 신년사", ["086790"]),
        ("하나금융그룹 임원 인사", []),
        ("앱클론, 임상 2상 결과 발표", ["174900"]),
        ("위즈코프, 휴게소 운영권 확보", ["038620"]),
        ("오리온, 저당 제품 수출 확대", ["271560"]),
        ("NASA 달 탐사선 오리온, 귀환 성공", []),
        ("디오, 새 앨범 발표", []),
        ("모비스, 중국 사업 확대", []),
        ("롤링스톤이 선정한 올해의 앨범", []),
    ],
)
def test_short_and_press_names(find, text, tickers):
    assert find(text) == tickers


def test_a_name_two_companies_share_is_not_linked():
    find = stock_news.matcher({"111110": "합성바이오텍", "222220": "합성바이오텍"})
    assert find("합성바이오텍 상장") == []


def test_only_common_shares_are_candidates():
    find = stock_news.matcher({"005935": "삼성전자우", "005930": "삼성전자", "999990": "삼성스팩9호"})
    assert find("삼성전자우 급등, 삼성스팩9호 상장") == []


def article(identity, minutes_ago, title, headline=None, **fields):
    published = (NOW - timedelta(minutes=minutes_ago)).isoformat()
    return {
        "id": identity, "kind": "news", "title": title, "publisher": "합성일보", "headline": headline or title,
        "published_at": published, "update": False, "body": None,
        "sources": [{"title": title, "publisher": "합성일보", "url": f"https://example.test/{identity}",
                     "published_at": published}],
        **fields,
    }


def note(identity, minutes_ago, *stocks):
    published = (NOW - timedelta(minutes=minutes_ago)).isoformat()
    return {"id": identity, "kind": "scheduled", "observed_at": published, "published_at": published,
            "headline": "반도체가 지수를 끌었다", "drivers": [],
            "stocks": [{"name": name, "ticker": ticker, "chg_pct": 1.2, "reason": "수주 소식에 올랐다",
                        "label": label, "sources": []} for name, ticker, label in stocks]}


def names():
    return NAMES


def test_only_articles_about_a_company_are_kept_newest_first():
    kept = stock_news.collect(None, [article("a", 30, "삼성전자 새 공정"), article("b", 5, "환율 하락 마감"),
                                     article("c", 1, "카카오 실적")], [], NOW, names)
    assert [(item["id"], item["tickers"]) for item in kept["items"]] == [("c", ["035720"]), ("a", ["005930"])]
    assert kept["since"] == NOW.isoformat() and kept["checked_at"] == NOW.isoformat()
    assert kept["items"][1] == {
        "id": "a", "kind": "news", "tickers": ["005930"], "title": "삼성전자 새 공정", "publisher": "합성일보",
        "url": "https://example.test/a", "headline": "삼성전자 새 공정", "update": False,
        "published_at": (NOW - timedelta(minutes=30)).isoformat(),
    }


def test_the_editors_headline_also_finds_the_company_without_the_outlets_name():
    item = article("a", 5, "[단독] 새 공정 공개", headline="합성일보: 삼성전자, 새 공정 공개")
    assert stock_news.collect(None, [item], [], NOW, names)["items"][0]["tickers"] == ["005930"]
    outlet = article("b", 5, "전세대출 제한", headline="삼성전자: 전세대출 제한")  # 앞머리는 매체 표시다
    assert stock_news.collect(None, [outlet], [], NOW, names)["items"] == []


def test_nothing_new_reads_no_names_and_writes_only_once_an_hour():
    def unread():
        raise AssertionError("새 기사가 없으면 이름표를 읽지 않는다")

    board = [article("a", 30, "삼성전자 새 공정"), article("b", 5, "환율 하락 마감")]
    first = stock_news.collect(None, board, [], NOW, names)
    assert stock_news.collect(first, board, [], NOW + timedelta(minutes=2), unread) is None
    later = stock_news.collect(first, board, [], NOW + timedelta(minutes=61), unread)
    assert later["items"] == first["items"] and later["checked_at"] == (NOW + timedelta(minutes=61)).isoformat()


def test_a_follow_up_replaces_its_event_and_a_departed_article_stays():
    first = stock_news.collect(None, [article("a", 30, "삼성전자 새 공정"), article("b", 20, "카카오 실적")], [], NOW, names)
    after = NOW + timedelta(hours=2)
    newer = article("a", -90, "삼성전자 새 공정, 고객사 확보", update=True)
    kept = stock_news.collect(first, [newer], [], after, names)
    assert [(item["id"], item["title"]) for item in kept["items"]] == [
        ("a", "삼성전자 새 공정, 고객사 확보"), ("b", "카카오 실적")]
    assert kept["since"] == NOW.isoformat()


def test_an_article_that_no_longer_names_the_company_is_dropped():
    first = stock_news.collect(None, [article("a", 30, "삼성전자 새 공정")], [], NOW, names)
    kept = stock_news.collect(first, [article("a", -10, "반도체 새 공정")], [], NOW + timedelta(minutes=12), names)
    assert kept["items"] == []


def test_thirty_days_are_kept():
    first = stock_news.collect(None, [article("a", 30, "삼성전자 새 공정")], [], NOW, names)
    kept = stock_news.collect(first, [article("b", -60 * 24 * 30, "카카오 실적")], [], NOW + timedelta(days=30), names)
    assert [item["id"] for item in kept["items"]] == ["b"]


def test_a_note_is_kept_for_each_stock_it_names_with_a_ticker():
    kept = stock_news.collect(None, [], [note("n1", 10, ("삼성전자", "005930", "보도"), ("미상", None, "해석"))], NOW, names)
    assert kept["items"] == [{
        "id": "n1:005930", "kind": "note", "tickers": ["005930"], "title": "수주 소식에 올랐다", "label": "보도",
        "headline": "반도체가 지수를 끌었다", "chg_pct": 1.2, "sources": [],
        "published_at": (NOW - timedelta(minutes=10)).isoformat()}]


def test_an_article_without_a_usable_link_is_left_out():
    item = article("a", 5, "삼성전자 새 공정")
    item["sources"] = []
    assert stock_news.collect(None, [item], [], NOW, names)["items"] == []


def test_a_roundup_page_is_not_offered_as_the_article():
    """원문 제목을 모르면 편집 제목을 보인다. 그때 링크는 인용한 그 기사여야지 헤드라인 모음이면 안 된다."""
    item = article("a", 5, "삼성전자, 새 공정 공개")
    roundup = {"title": "[합성뉴스 이 시각 헤드라인]", "publisher": "합성뉴스", "url": "https://example.test/roundup"}
    item["sources"] = [roundup]
    assert stock_news.collect(None, [item], [], NOW, names)["items"] == []
    item["sources"] = [roundup, {"title": "", "publisher": "합성일보", "url": "https://example.test/cited"}]
    assert stock_news.collect(None, [item], [], NOW, names)["items"][0]["url"] == "https://example.test/cited"


def test_a_note_whose_ticker_and_name_disagree_is_not_linked():
    kept = stock_news.collect(None, [], [note("n1", 10, ("카카오", "005930", "보도"), ("삼성SDS", "018260", "보도"),
                                              ("없는회사", "999990", "보도"))], NOW, names)
    assert [item["tickers"] for item in kept["items"]] == [["018260"]]


def test_a_note_about_a_preferred_share_is_kept_for_the_company_without_its_price_change():
    listed = {**NAMES, "005935": "삼성전자우"}
    kept = stock_news.collect(None, [], [note("n1", 10, ("삼성전자우", "005935", "보도"))], NOW, lambda: listed)
    item = stock_news.view(kept, "005930", NOW)["items"][0]
    assert (item["title"], item["chg_pct"]) == ("수주 소식에 올랐다", None)


def test_a_revised_note_replaces_all_it_said_before():
    first = stock_news.collect(None, [], [note("n1", 10, ("삼성전자", "005930", "보도"), ("카카오", "035720", "보도"))], NOW, names)
    kept = stock_news.collect(first, [], [note("n1", 1, ("SK하이닉스", "000660", "보도"))], NOW, names)
    assert [item["id"] for item in kept["items"]] == ["n1:000660"]


def test_a_stocks_view_lists_its_items_and_says_since_when():
    kept = stock_news.collect(None, [article("a", 30, "삼성전자 새 공정"), article("c", 1, "카카오 실적")], [], NOW, names)
    view = stock_news.view(kept, "005930", NOW + timedelta(minutes=5))
    assert view["state"] == "ready" and [item["id"] for item in view["items"]] == ["a"]
    assert (view["since"], view["days"]) == (NOW.isoformat(), 30)
    assert "tickers" not in view["items"][0]
    assert stock_news.view(kept, "005935", NOW)["items"] == view["items"]  # 우선주는 보통주 소식을 본다
    assert stock_news.view(kept, "005930", NOW + timedelta(hours=4))["state"] == "stale"
    assert stock_news.view(None, "005930", NOW) == {"state": "awaiting", "since": None, "checked_at": None,
                                                    "days": 30, "items": []}
