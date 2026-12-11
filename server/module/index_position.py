"""지수·업종 장기 위치 — /insight 지수·시장폭 탭 '지수·업종 장기 위치표'의 계산.

스펙: docs/superpowers/specs/2026-12-11-index-stock-position-design.md §1.
scripts/build_insights.py의 build_index_position이 레이크 두 원천(krx_index_master의 기준일 스냅샷, krx_index_prices의
종가)을 읽어 build_report에 넘기고, 결과는 insight/index_position.parquet 한 행(report_json)으로 나간다. API는 그 JSON을
그대로 돌려준다. 이 모듈은 레이크를 읽지 않는다.

정의(§1.3):
- as_of = 시세의 마지막 거래일(벽시계가 아니다). 지수의 '지금'은 as_of 종가이고, as_of 종가가 없는 지수는 뺀다.
- 창 = max(발표일, as_of − 10년) ~ as_of. 발표일 전 시세는 어디에도 쓰지 않는다(krx-data-contract: 발표 전 구간은
  나중에 정한 규칙으로 거슬러 계산한 값이다).
- 10년 중 위치 = 창 안 거래일 가운데 종가가 오늘 종가 이하인 날의 비율(오늘 포함, 같은 값도 센다) × 100.
- 10년 평균·중앙값·하위 5% 선 = 창 안 종가의 평균·중앙값·5번째 백분위수(선형 보간).
- 1년 전 = as_of − 365일 이하의 마지막 거래일 종가. 그날(as_of − 365일)이 발표일보다 앞이면 null.
- 고점 대비 = 오늘 종가 ÷ 창 안 최고 종가 − 1 (0 이하). 최고·최저는 모두 종가로 잰다.
- 52주 범위 = (오늘 − 52주 최저) ÷ (52주 최고 − 52주 최저). 52주 창도 발표일에서 자른다.
- 추세 = 창 안 월말 종가(마지막 점은 as_of 종가). 거래일이 없는 달은 null로 자리를 지킨다. 추세 열의 정렬 기준은
  창 전체 등락(chg_window = 오늘 종가 ÷ 창 첫 거래일 종가 − 1)이다.
- 표본 = 창 길이(년). 창이 3년보다 짧으면 표본 부족: 위치·평균·중앙값·하위 5%는 null, 1년 전 대비·고점 대비는 낸다.

묶음(§1.2)은 시장 구분과 이름 규칙으로 나누고, 어느 규칙에도 안 맞으면 '기타'에 넣는다(조용히 버리지 않는다).
빼는 지수는 이름에 '혼합'이 있는 지수, 구성 종목이 1개(단일 종목)·0개(산출 지수)인 지수, 발표일이 없는 지수,
as_of 종가가 없는 지수이고 이유별로 센다. 조인 키는 index_code다 — 이름은 시장마다 겹친다(코스피·코스닥 '화학').

숫자는 화면이 쓰는 자릿수로 반올림해 낸다: 지수 수준 2자리, 비율(분수) 6자리, 위치 1자리, 창 길이 1자리,
추세 점 유효숫자 4자리.
"""

import json
import math
import re

import numpy as np
import pandas as pd

CALCULATION_VERSION = "kr_index_position_v1"
SOURCE = "KRX"
CADENCE = "매일 21시"
MASTER_COLUMNS = ("index_code", "index_name", "market_group", "launch_date", "n_constituents")
PRICE_COLUMNS = ("date", "index_code", "close")

WINDOW_YEARS = 10
MIN_YEARS = 3  # 창이 이보다 짧으면 표본 부족
YEAR_AGO_DAYS = 365
RANGE_WEEKS = 52
EDGE = 20  # 문장의 '상위 20%'·'하위 20%'
NAMES_SHOWN = 3  # 문장이 이름을 적는 하위 지수 수

# (id, 칩 이름, 문장 주어, 기본 표시) — 화면의 칩과 표의 묶음 순서다(§1.2).
GROUPS = (
    ("market", "시장", "시장 지수", True),
    ("size", "규모", "규모 지수", False),
    ("kospi", "코스피 업종", "코스피 업종", True),
    ("kosdaq", "코스닥 업종", "코스닥 업종", True),
    ("k200", "코스피 200 섹터", "코스피 200 섹터", False),
    ("krx", "KRX 업종", "KRX 업종", False),
    ("theme", "테마", "테마 지수", False),
    ("other", "기타", "기타 지수", False),
)
GROUP_IDS = tuple(group for group, *_ in GROUPS)
RULES = {
    "market": "코스피·코스닥·코스피 200·코스닥 150·KRX 100·KRX 300·KRX TMI",
    "size": "이름에 대형·중형·소형·제외·TOP이 들어간 지수와 코스피 100·코스피 50",
    "kospi": "코스피 시장의 업종 지수(이름이 '코스피'로 시작하지 않는 지수)",
    "kosdaq": "코스닥 시장의 업종 지수(이름이 '코스닥'으로 시작하지 않는 지수)",
    "k200": "'코스피 200' 뒤에 섹터 이름이 붙은 지수(정보기술·금융·중공업 등 12개)",
    "krx": "'KRX' 또는 'KRX 300' 뒤에 업종 이름이 붙은 지수(KRX 반도체·KRX 300 정보기술 등)",
    "theme": "거래소가 테마 지수로 분류한 지수",
    "other": "위 규칙에 맞지 않는 지수(비중상한·코스닥 150 섹터·소속부 지수 등)",
}

# 빼는 이유 — 위에서부터 처음 맞는 것 하나로 센다(혼합 지수는 구성 0개여도 '혼합'이다).
EXCLUSIONS = (
    ("mixed", "혼합 지수"),
    ("single_stock", "단일 종목 지수"),
    ("no_constituents", "구성 종목 없는 지수"),
    ("no_launch", "발표일 없는 지수"),
    ("no_price", "기준일 종가 없는 지수"),
)
EXCLUSION_IDS = tuple(reason for reason, _ in EXCLUSIONS)

# ---------------------------------------------------------------- 분류 낱말 (§1.2)

MARKET_NAMES = frozenset(
    {"코스피", "코스닥", "코스피 200", "코스닥 150", "KRX 100", "KRX 300", "KRX TMI"}
)
THEME_MARKET = "테마"
SIZE_NAMES = frozenset({"코스피 100", "코스피 50"})
SIZE_WORDS = ("대형", "중형", "소형", "제외", "TOP")
K200_PREFIX = "코스피 200 "
K200_SECTORS = frozenset(
    {
        "커뮤니케이션서비스", "건설", "중공업", "철강/소재", "에너지/화학", "정보기술", "금융",
        "생활소비재", "경기소비재", "산업재", "헬스케어", "경기방어소비재",
    }
)  # fmt: skip
KRX_SECTOR = re.compile(r"^KRX (?:300 )?(.+)$")
KRX_SECTORS = frozenset(
    {
        "자동차", "반도체", "헬스케어", "은행", "에너지화학", "철강", "방송통신", "건설", "증권", "기계장비",
        "보험", "운송", "경기소비재", "필수소비재", "K콘텐츠", "정보기술", "유틸리티", "금융", "자유소비재",
        "산업재", "커뮤니케이션서비스", "소재",
    }
)  # fmt: skip
MARKET_WORD = {"KOSPI": "코스피", "KOSDAQ": "코스닥"}


def _plain_sector(name: str, market_word: str) -> bool:
    """시장 이름으로 시작하지 않고, 숫자도 '지수' 꼬리도 없는 이름 — 시장의 업종 지수다('화학', 'IT 서비스')."""
    return (
        not name.startswith(market_word)
        and not name.endswith("지수")
        and not any(ch.isdigit() for ch in name)
    )


def classify(name, market_group) -> str:
    """§1.2 묶음 — 위에서부터 처음 맞는 규칙. 어느 것에도 안 맞으면 'other'(기타)."""
    name = str(name).strip()
    market_group = str(market_group).strip()
    if name in MARKET_NAMES:
        return "market"
    if market_group == THEME_MARKET:
        return "theme"
    if name in SIZE_NAMES or any(word in name for word in SIZE_WORDS):
        return "size"
    if (
        name.startswith(K200_PREFIX)
        and name[len(K200_PREFIX) :].removesuffix("지수").strip() in K200_SECTORS
    ):
        return "k200"
    match = KRX_SECTOR.match(name)
    if market_group == "KRX" and match and match.group(1).strip() in KRX_SECTORS:
        return "krx"
    if market_group in MARKET_WORD and _plain_sector(name, MARKET_WORD[market_group]):
        return "kospi" if market_group == "KOSPI" else "kosdaq"
    return "other"


def exclusion(name, n_constituents):
    """빼는 이유(EXCLUSIONS의 id) 또는 None. 구성 종목 수를 모르면(결측) 그것으로는 빼지 않는다."""
    if "혼합" in str(name):
        return "mixed"
    if n_constituents is None or pd.isna(n_constituents):
        return None
    if int(n_constituents) == 1:
        return "single_stock"
    if int(n_constituents) <= 0:
        return "no_constituents"
    return None


def display_name(name, market_group) -> str:
    """화면 이름 — 시장 구분이 이름에 없으면 붙인다('화학' → '코스피 화학'·'코스닥 화학')."""
    name = str(name).strip()
    word = MARKET_WORD.get(str(market_group).strip())
    return f"{word} {name}" if word and not name.startswith(word) else name


# ---------------------------------------------------------------- 작은 도구


def _ns(values):
    """날짜를 datetime64[ns]로 맞춘다 — 레이크(ms)와 합성 입력(ns)이 섞여도 같은 날로 맞물린다."""
    if isinstance(values, pd.Series):
        return pd.to_datetime(values).astype("datetime64[ns]")
    return pd.DatetimeIndex(pd.to_datetime(values)).astype("datetime64[ns]")


def _round(value, digits: int):
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return round(value, digits) if math.isfinite(value) else None


def _iso(value) -> str:
    return pd.Timestamp(value).strftime("%Y-%m-%d")


def _clean(value):
    """JSON으로 내보낼 트리 — numpy 값을 파이썬 값으로, NaN을 None으로, 날짜를 'YYYY-MM-DD'로."""
    if isinstance(value, dict):
        return {key: _clean(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(item) for item in value]
    if value is None or value is pd.NaT:
        return None
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        return float(value) if math.isfinite(value) else None
    if isinstance(value, (pd.Timestamp, np.datetime64)):
        return _iso(value)
    return value


def _js_round(value: float) -> int:
    """화면(Math.round)과 같은 반올림 — .5는 올린다. 파이썬 round()의 짝수 반올림과 다르다."""
    return math.floor(value + 0.5)


def top_share(pctile: float) -> int:
    """'상위 n%'의 n — 화면 percentileText와 같은 셈(1 아래로는 내리지 않는다)."""
    return max(1, _js_round(100 - pctile))


def bottom_share(pctile: float) -> int:
    """'하위 n%'의 n."""
    return max(1, _js_round(pctile))


def is_top(pctile) -> bool:
    return pctile is not None and pctile > 50 and top_share(pctile) <= EDGE


def is_bottom(pctile) -> bool:
    return pctile is not None and pctile < 50 and bottom_share(pctile) <= EDGE


# ---------------------------------------------------------------- 정의 (§1.3)


def percentile(window: pd.Series, today: float) -> float:
    """창 안 날 가운데 종가가 오늘 이하인 날의 비율 0~100(1자리). 오늘과 같은 값도 센다."""
    values = pd.Series(window, dtype="float64").dropna()
    return round(100 * float((values <= float(today)).mean()), 1)


def _spark_value(value):
    """추세 점 — 작은 선이라 유효숫자 4자리면 충분하다(지수 160개 × 121점의 JSON을 줄인다)."""
    value = _round(value, 2)
    if value is None:
        return None
    value = float(f"{value:.4g}")
    return int(value) if value.is_integer() else value


def month_end_spark(window: pd.Series) -> dict:
    """{start: 'YYYY-MM', values: [...]} — 창 첫 달부터 달마다 마지막 종가(유효숫자 4자리). 거래일이 없는 달은 None.

    마지막 달의 값은 기준일 종가다. 창의 최고·최저 날은 화면이 이 선에 끼워 넣어 표시한다(행의 high_date·low_date).
    """
    monthly = window.resample("ME").last()
    return {
        "start": monthly.index[0].strftime("%Y-%m"),
        "values": [_spark_value(value) for value in monthly],
    }


def index_stats(closes: pd.Series, launch, as_of) -> dict | None:
    """한 지수의 §1.3 숫자. closes는 날짜 → 양수 종가(오름차순, 소급 구간 포함 그대로).

    발표일 전은 자르고, 그 뒤에 as_of 종가가 없으면 None(그 지수는 '기준일 종가 없는 지수'로 빠진다).
    """
    launch, as_of = pd.Timestamp(launch), pd.Timestamp(as_of)
    closes = closes.sort_index()
    post = closes[(closes.index >= launch) & (closes.index <= as_of)]
    if post.empty or post.index[-1] != as_of:
        return None
    today = float(post.iloc[-1])
    ten_years_back = as_of - pd.DateOffset(years=WINDOW_YEARS)
    start = max(launch, ten_years_back)
    window = post[post.index >= start]
    short = bool(start > as_of - pd.DateOffset(years=MIN_YEARS))

    mean = float(window.mean())
    stats = {
        "close": _round(today, 2),
        "window_start": start,
        "since_launch": bool(launch > ten_years_back),
        "cut": bool(((closes.index < launch) & (closes.index >= ten_years_back)).any()),
        "years": _round((as_of - start).days / 365.25, 1),
        "sessions": int(len(window)),
        "short": short,
        "pctile": None if short else percentile(window, today),
        "mean": None if short else _round(mean, 2),
        "median": None if short else _round(window.median(), 2),
        "p05": None if short else _round(np.percentile(window.to_numpy(), 5), 2),
        "vs_mean": None if short else _round(today / mean - 1, 6),
    }

    high_day, low_day = window.idxmax(), window.idxmin()
    stats.update(
        {
            "first": _round(window.iloc[0], 2),
            "first_date": window.index[0],
            "chg_window": _round(today / float(window.iloc[0]) - 1, 6),
            "high": _round(window.loc[high_day], 2),
            "high_date": high_day,
            "low": _round(window.loc[low_day], 2),
            "low_date": low_day,
            "from_high": _round(today / float(window.loc[high_day]) - 1, 6),
        }
    )

    target = as_of - pd.Timedelta(days=YEAR_AGO_DAYS)
    prior = post[post.index <= target] if target >= launch else post.iloc[0:0]
    year_ago_day = prior.index[-1] if len(prior) else None
    year_ago = float(prior.iloc[-1]) if len(prior) else None
    stats.update(
        {
            "year_ago_date": year_ago_day,
            "year_ago": _round(year_ago, 2),
            "chg_1y": None if year_ago is None else _round(today / year_ago - 1, 6),
        }
    )

    weeks_back = as_of - pd.Timedelta(weeks=RANGE_WEEKS)
    recent = post[post.index >= max(launch, weeks_back)]
    low, high = float(recent.min()), float(recent.max())
    stats.update(
        {
            "range52": _round((today - low) / (high - low), 6) if high > low else None,
            "range52_low": _round(low, 2),
            "range52_high": _round(high, 2),
            "range52_since_launch": bool(launch > weeks_back),
            "spark": month_end_spark(window),
        }
    )
    return stats


# ---------------------------------------------------------------- 문장 (§1.4)


def group_sentence(noun: str, rows: list):
    """묶음의 결론 문장. 표본이 충분한(위치가 있는) 지수만 센다. 묶음에 지수가 없으면 None.

    '상위 20%'는 화면의 '상위 n%'에서 n ≤ 20인 지수, '하위 20%'는 '하위 n%'에서 n ≤ 20인 지수다(같은 반올림).
    하위 지수는 위치가 낮은 순으로 이름을 세 개까지 쉼표로 적는다(이름 안에 '·'가 있다: '종이·목재').
    """
    if not rows:
        return None
    ranked = [row for row in rows if row["pctile"] is not None]
    if not ranked:
        if len(rows) == 1:
            return f"{noun} 1개는 표본이 {MIN_YEARS}년보다 짧아 10년 중 위치를 내지 않았습니다."
        return f"{noun} {len(rows)}개 모두 표본이 {MIN_YEARS}년보다 짧아 10년 중 위치를 내지 않았습니다."
    n = len(ranked)
    top = [row for row in ranked if is_top(row["pctile"])]
    bottom = sorted(
        (row for row in ranked if is_bottom(row["pctile"])),
        key=lambda row: (row["pctile"], row["code"]),
    )
    if n >= 2 and len(top) == n:
        return f"{noun} {n}개 모두 10년 범위 상위 {EDGE}%에 있습니다."
    if top:
        first = f"{noun} {n}개 중 {len(top)}개가 10년 범위 상위 {EDGE}%에 있습니다."
    else:
        first = f"{noun} {n}개 중 10년 범위 상위 {EDGE}%에 있는 지수는 없습니다."
    if not bottom:
        particle = "는" if top else "도"
        return f"{first} 하위 {EDGE}%에 있는 지수{particle} 없습니다."
    names = ", ".join(row["name"] for row in bottom[:NAMES_SHOWN])
    more = " 등" if len(bottom) > NAMES_SHOWN else ""
    return f"{first} 하위 {EDGE}%는 {names}{more} {len(bottom)}개입니다."


# ---------------------------------------------------------------- 보고서 조립


METHOD_NOTES = (
    f"창은 max(발표일, 기준일 − {WINDOW_YEARS}년)부터 기준일까지의 거래일입니다. 발표일 전 시세는 거래소가 나중에 정한 "
    "규칙으로 거슬러 계산한 값이라 어디에도 쓰지 않습니다.",
    "10년 중 위치는 창 안 거래일 가운데 종가가 오늘 종가와 같거나 낮았던 날의 비율입니다(오늘 포함). 50보다 크면 "
    "'상위 n%', 작으면 '하위 n%'로 씁니다.",
    "10년 평균·중앙값·하위 5% 선은 창 안 종가의 평균, 중앙값, 5번째 백분위수(선형 보간)입니다.",
    f"1년 전 대비는 기준일에서 {YEAR_AGO_DAYS}일 전과 같거나 그 전의 마지막 거래일 종가와 비교합니다. 그날이 발표일보다 "
    "앞이면 '—'입니다.",
    "고점 대비는 창 안 최고 종가와 비교합니다(0 이하). 최고·최저는 모두 종가로 잽니다.",
    f"52주 범위는 (오늘 종가 − {RANGE_WEEKS}주 최저) ÷ ({RANGE_WEEKS}주 최고 − {RANGE_WEEKS}주 최저)입니다. 발표 뒤 "
    f"{RANGE_WEEKS}주가 안 됐으면 발표 이후만 씁니다.",
    "추세는 창 안 월말 종가에 창의 최고·최저 종가 날을 끼워 이은 선이고, 마지막 점은 기준일 종가입니다. 두 점이 창의 "
    "최고·최저입니다.",
    f"창이 {MIN_YEARS}년보다 짧으면 '표본 부족'으로 두고 위치·평균·중앙값·하위 5% 선을 내지 않습니다. 1년 전 대비와 "
    "고점 대비는 냅니다.",
    "KRX 지수는 모두 가격 지수라 배당이 빠져 있습니다.",
    "이름에 '혼합'이 있는 지수, 구성 종목이 1개인 단일 종목 지수, 구성 종목이 0개인 산출 지수는 표에 넣지 않고 이유별로 "
    "셉니다. 기준일 종가가 없는 지수도 같은 방식으로 뺍니다.",
    f"묶음 문장은 표본이 {MIN_YEARS}년 이상인 지수만 셉니다. '상위 {EDGE}%'는 화면의 '상위 n%'에서 n이 {EDGE} 이하인 "
    "지수입니다.",
)


def _closes_by_code(prices: pd.DataFrame) -> tuple:
    """(index_code → 날짜 오름차순 양수 종가 Series, as_of, 종가가 비거나 0 이하라 뺀 행 수 by code)."""
    frame = prices[list(PRICE_COLUMNS)].copy()
    frame["date"] = _ns(frame["date"])
    frame["index_code"] = frame["index_code"].astype(str)
    if frame.duplicated(["date", "index_code"]).any():
        raise ValueError("지수 시세에 (date, index_code) 중복 행이 있습니다")
    valid = frame["close"].gt(0)
    invalid = frame.loc[~valid].groupby("index_code").size()
    frame = frame.loc[valid].sort_values(["index_code", "date"], kind="mergesort")
    if frame.empty:
        raise ValueError("양수 종가가 하나도 없습니다")
    as_of = frame["date"].max()
    series = {
        code: pd.Series(
            group["close"].to_numpy(dtype="float64"), index=pd.DatetimeIndex(group["date"])
        )
        for code, group in frame.groupby("index_code", sort=False)
    }
    return series, as_of, invalid


def _row_order(row: dict) -> tuple:
    pctile = row["pctile"]
    return (GROUP_IDS.index(row["group"]), pctile is None, -(pctile or 0.0), row["code"])


def build_report(master: pd.DataFrame, prices: pd.DataFrame) -> dict:
    """지수 마스터 한 스냅샷과 종가 → 보고서 JSON 트리(§1.6 화면의 모든 숫자와 문장).

    - master: krx_index_master [index_code, index_name, market_group, launch_date, n_constituents] (asof가 있으면
      커버리지에 적는다). index_code가 겹치면 ValueError.
    - prices: krx_index_prices [date, index_code, close]. (date, index_code)가 겹치면 ValueError.
    """
    snapshot = master[list(MASTER_COLUMNS)].copy()
    snapshot["index_code"] = snapshot["index_code"].astype(str)
    if snapshot["index_code"].duplicated().any():
        raise ValueError("지수 마스터에 index_code 중복 행이 있습니다")
    snapshot["launch_date"] = _ns(snapshot["launch_date"])
    master_asof = master["asof"].max() if "asof" in master.columns and len(master) else None
    series, as_of, invalid = _closes_by_code(prices)

    rows, excluded = [], []
    for item in snapshot.sort_values("index_code").itertuples(index=False):
        code, name, market = item.index_code, str(item.index_name), str(item.market_group)
        reason = exclusion(name, item.n_constituents)
        if reason is None and pd.isna(item.launch_date):
            reason = "no_launch"
        stats = None
        if reason is None:
            stats = index_stats(
                series.get(code, pd.Series(dtype="float64")), item.launch_date, as_of
            )
            if stats is None:
                reason = "no_price"
        if reason is not None:
            excluded.append({"code": code, "name": name, "market": market, "reason": reason})
            continue
        rows.append(
            {
                "code": code,
                "name": name,
                "display_name": display_name(name, market),
                "market": market,
                "group": classify(name, market),
                "launch": item.launch_date,
                **stats,
            }
        )
    rows.sort(key=_row_order)

    groups = []
    for group, label, noun, default in GROUPS:
        members = [row for row in rows if row["group"] == group]
        ranked = [row for row in members if row["pctile"] is not None]
        groups.append(
            {
                "id": group,
                "label": label,
                "noun": noun,
                "default": default,
                "rule": RULES[group],
                "count": len(members),
                "short": sum(row["short"] for row in members),
                "top": sum(is_top(row["pctile"]) for row in ranked),
                "bottom": sum(is_bottom(row["pctile"]) for row in ranked),
                "sentence": group_sentence(noun, members),
            }
        )

    shown = {row["code"] for row in rows}
    reasons = {reason: 0 for reason in EXCLUSION_IDS}
    for row in excluded:
        reasons[row["reason"]] += 1
    report = {
        "as_of": as_of,
        "data_state": {"status": "confirmed", "source": SOURCE, "cadence": CADENCE},
        "groups": groups,
        "rows": rows,
        "excluded": excluded,
        "coverage": {
            "master": int(len(snapshot)),
            "master_asof": master_asof,
            "shown": len(rows),
            "excluded": reasons,
            "short": sum(row["short"] for row in rows),
            "cut_before_launch": sum(row["cut"] for row in rows),
            "prices_without_master": len(set(series) - set(snapshot["index_code"])),
            "invalid_closes": int(invalid.reindex(sorted(shown)).fillna(0).sum()),
        },
        "method": {
            "window_years": WINDOW_YEARS,
            "min_years": MIN_YEARS,
            "year_ago_days": YEAR_AGO_DAYS,
            "range_weeks": RANGE_WEEKS,
            "edge": EDGE,
            "exclusions": [{"id": reason, "label": label} for reason, label in EXCLUSIONS],
            "notes": list(METHOD_NOTES),
        },
    }
    return _clean(report)


def report_json(report: dict) -> str:
    return json.dumps(report, ensure_ascii=False, allow_nan=False)
