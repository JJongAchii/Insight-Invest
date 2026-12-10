"""국내 ETF 주간 자금흐름 — /insight 'ETF 자금흐름' 절의 계산.

스펙: docs/superpowers/specs/2026-12-10-kr-etf-weekly-flows-design.md §3·§4·§5·§7.
scripts/build_insights.py의 build_etf_flows가 레이크 두 원천(krx_etf_meta의 좌수·이름·기초지수, krx_etf_prices의
NAV)을 읽어 build_report에 넘기고, 결과는 insight/etf_flows.parquet 한 행(report_json)으로 나간다. API는 그 JSON을
그대로 돌려준다. 이 모듈은 레이크를 읽지 않는다.

정의(§4):
- 순자산 = 상장좌수 × NAV. 레이크의 순자산총액(aum)은 2026-07-29부터 0이라 쓰지 않는다. adj_factor도 쓰지 않는다
  (ETF에서 그 값이 바뀐 날은 분배금 날이고, 그것으로 좌수를 보정하면 가짜 흐름이 생긴다).
- 일별 순유입 = (좌수_t − 좌수_{t−1}) × NAV_t. 신규 상장 첫날은 좌수 × NAV 전체가 설정(유입)이다. 패널 첫날에
  이미 있던 ETF는 상장이 아니다. 상장폐지·만기는 마지막 순자산을 다음 거래일의 환매(유출)로 센다.
- 분할 방어: 하루에 좌수 ×1.8 이상과 NAV ×0.6 이하가 같이 오면(또는 그 반대) 그날 흐름은 0이고 건수만 센다.
- NAV가 없거나 0 이하인 행은 빼고 건수를 커버리지에 적는다. 그다음 행의 흐름은 직전에 남은 행과 비교한다.
- 주는 월~금(W-FRI)이고, 거래일이 하나라도 있는 주만 센다. 보고 주는 마지막으로 끝난 주다(as_of가 금요일이면
  그 주, 아니면 그 전 주). 진행 중인 주는 차트의 잠정 막대와 '이번 주 진행분' 한 줄에만 나온다.
- 자산군과 레버리지·인버스 묶음은 각 ETF의 최신 이름·기초지수로 전체 이력을 나눈다.

null이 되는 경우(화면은 '—'):
- ratio: 그 전 주말(창 직전 주말) 순자산이 0이거나 없을 때.
- pctile: 표본(그 전 주말 순자산 1,000억 이상인 지난 주들, 보고 주 제외)이 52주 미만이거나, 보고 주의 그 전 주말
  순자산이 1,000억 미만일 때. sample은 그때도 낸다.
- total.aum_1y·price_effect: 보고 주 앞에 52주가 없을 때.
- top 행의 ratio: 그 ETF가 그 전 주말에 없었을 때(보고 주 신규 상장).
- leverage 행의 peak_change·peak_date: 최근 52주에 그 묶음 좌수가 한 번도 없을 때.
- sentences.leverage: 순자산 1,000억 이상인 묶음이 없을 때. partial: as_of가 금요일일 때.
"""

import json
import math
import re

import numpy as np
import pandas as pd

from module.flows_brief import format_amount, latest_streak

CALCULATION_VERSION = "kr_etf_flows_v1"
START = "2012-01-02"
SOURCE = "KRX"
CADENCE = "매일 21시"
META_COLUMNS = ("date", "ticker", "name", "index_name", "shares", "is_leveraged", "is_inverse")
PRICE_COLUMNS = ("date", "ticker", "nav")

WEEK = "W-FRI"  # 토~금 주기 — 거래일만 보면 월~금
MIN_BASE = (
    1e11  # 백분위 표본은 그 전 주말 순자산 1,000억 이상인 주만(작은 바탕의 수백 % 잡음을 막는다)
)
MIN_SAMPLE = 52  # 백분위를 내는 최소 표본(주)
SUM_WINDOWS = {"w1": 1, "w4": 4, "w13": 13, "w52": 52}
RANKED_WINDOWS = ("w1", "w4", "w13")  # KPI가 백분위를 쓰는 창
SPARK_WEEKS = 13
CHART_WEEKS = 52
STREAK_NOTE = 4  # 유입·유출 1위의 연속이 4주 이상이면 문장으로 쓴다
REVERSAL_MIN = 4  # 직전까지 4주 이상 같은 방향이던 자산군만 '반전'으로 본다
REVERSAL_MAX = 2
NEAR_PEAK = -0.05  # 고점 대비 −5%보다 덜 줄었으면 '고점 근처'
LEVERAGE_MIN_AUM = 1e11  # 청산 진행도 문장은 순자산 1,000억 이상인 묶음만 센다
UNITS_WINDOW = pd.DateOffset(weeks=52)
TOP_N = 10
EXAMPLES = 2  # 레버리지 표 행 둘째 줄의 대표 ETF 수
SPLIT_SHARES = 1.8
SPLIT_NAV = 0.6

# 화면 행 순서(§6 ②) — 매주 같은 자리에서 읽게 고정한다. 이름은 §4 분류표의 화면 이름이다.
BUCKETS = (
    ("equity_kr_broad", "국내 주식 · 시장 대표"),
    ("equity_kr_theme", "국내 주식 · 업종·테마"),
    ("equity_foreign", "해외 주식"),
    ("bond_kr", "국내 채권"),
    ("bond_foreign", "해외 채권"),
    ("money", "금리·단기자금"),
    ("mixed", "혼합·자산배분"),
    ("commodity", "원자재"),
    ("reit", "리츠·부동산"),
    ("currency", "통화"),
    ("leverage", "레버리지"),
    ("inverse", "인버스"),
)
BUCKET_IDS = tuple(bucket for bucket, _ in BUCKETS)
GROUPS = (
    ("k200_lev", "코스피200 레버리지"),
    ("kq150_lev", "코스닥150 레버리지"),
    ("single_lev", "단일종목 레버리지"),
    ("other_lev", "업종·해외 레버리지"),
    ("k200_inv", "코스피200 인버스"),
    ("k200_inv2x", "코스피200 인버스2X"),
    ("kq150_inv", "코스닥150 인버스"),
    ("other_inv", "그 밖의 인버스(채권·달러·원유·해외·단일종목)"),
)
GROUP_IDS = tuple(group for group, _ in GROUPS)

# ---------------------------------------------------------------- 분류 낱말 (§4 분류표의 전체 목록)
# '이름 | 기초지수' 문자열에 낱말이 들어 있는지 본다. 위 규칙부터 처음 맞는 것을 쓴다.

MONEY = (
    "CD금리", "CD1년", "CD+", "양도성", "전단채", "금리플러스", "KOFR", "SOFR", "머니마켓", "단기자금",
    "초단기", "단기채", "단기통안", "단기특수", "단기국공채", "단기금융", "콜금리", "금리액티브", "금리투자",
)  # fmt: skip
MIXED = ("TDF", "TRF", "TIF", "자산배분", "혼합", "밸런스", "멀티에셋")
BOND = (
    "국고채", "국채", "회사채", "은행채", "금융채", "특수채", "크레딧", "채권", "국공채", "통안", "하이일드",
    "TIPS", "Treasury", "BOND", "Bond", "물가채", "장기채", "중기채", "MBS", "공사채", "지방채",
)  # fmt: skip
# 'Silver'(은 현물)와 'GSCI'(S&P 원자재 지수군 — 콩·곡물 선물)는 해외 낱말보다 먼저 원자재로 잡는다.
COMMODITY = (
    "금현물", "골드", "금선물", "Gold", "GOLD", "은선물", "실버", "Silver", "원유", "WTI", "브렌트", "구리",
    "농산물", "원자재", "천연가스", "팔라듐", "Commodity", "금속", "GSCI",
)  # fmt: skip
CURRENCY = ("달러선물", "엔선물", "엔화선물", "위안선물", "유로선물")
REIT = ("리츠", "REIT", "부동산")  # '인프라'는 넣지 않는다 — 'AI전력인프라'는 리츠가 아니다
FOREIGN = (
    "미국", "나스닥", "NASDAQ", "Nasdaq", "S&P", "다우", "Dow", "필라델피아", "PHLX", "글로벌", "Global",
    "GLOBAL", "차이나", "중국", "China", "CSI", "ChiNext", "항셍", "Hang Seng", "HSCEI", "일본", "니케이",
    "Nikkei", "TOPIX", "인도", "Nifty", "니프티", "베트남", "VN30", "유럽", "Euro", "EURO", "STOXX", "독일",
    "DAX", "대만", "Taiwan", "선진국", "MSCI World", "ACWI", "신흥국", "이머징", "Emerging", "브라질", "멕시코",
    "인도네시아", "라틴", "캐나다", "호주", "영국", "프랑스", "스위스", "싱가포르", "아시아", "Asia", "러시아",
    "Russia", "World", "WORLD", "International", "Solactive", "NYSE", "Bloomberg", "Indxx", "ICE", "BlueStar",
    "Morningstar", "Russell", "러셀", "엔비디아", "테슬라", "애플", "마이크로소프트", "아마존", "구글", "알파벳",
    "메타", "팔란티어", "브로드컴", "TSMC",
)  # fmt: skip
# 해외 낱말을 품고 있지만 해외가 아닌 표기. 해외 낱말을 보기 전에 지운다.
# NICE(국내 지수 회사, ICE를 품음) · 커뮤니케이션(니케이) · 메타버스(메타) · KRX/S&P(국내 공동 지수) ·
# 'Solactive K-'(국내 종목 지수).
FOREIGN_FALSE_FRIENDS = ("NICE", "커뮤니케이션", "메타버스", "KRX/S&P", "Solactive K-")
# 시장 대표: 기초지수가 이 가운데 하나와 정확히 같을 때. 또는 코스피 200·코스닥 150 커버드콜.
BROAD_INDEX = frozenset(
    {
        "코스피 200", "코스피200", "코스피 200 TR", "코스피200 TR", "코스닥 150", "코스닥150", "코스피",
        "코스닥", "코스피 100", "코스피 50", "KRX 300", "KRX 100", "KTOP 30", "MSCI Korea TR Index",
        "MSCI Korea Index",
    }
)  # fmt: skip
BROAD_COVERED_CALL = re.compile(
    r"^(코스피 ?200|코스닥 ?150)( 타겟 \d+%)?( 위클리)?( 고정 \d+%)?( ATM)? ?커버드콜"
)
# 만기형 채권 ETF의 만기 'YY-MM'(앞뒤가 숫자가 아님). '12월자동연장' 같은 표기는 잡지 않는다.
MATURITY = re.compile(r"(?<!\d)(\d{2})-(\d{2})(?!\d)")


# ---------------------------------------------------------------- 작은 도구


def _ns(values):
    """날짜를 datetime64[ns]로 맞춘다 — 레이크(ms)와 합성 입력(ns)이 섞여도 같은 날로 맞물린다."""
    if isinstance(values, pd.Series):
        return pd.to_datetime(values).astype("datetime64[ns]")
    return pd.DatetimeIndex(pd.to_datetime(values)).astype("datetime64[ns]")


def _text(value) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return ""
    return str(value)


def _round(value, digits: int):
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return round(value, digits) if math.isfinite(value) else None


def _won(value):
    """원 금액 → 정수. 결측은 None (단위 환산은 화면 몫)."""
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return int(round(value)) if math.isfinite(value) else None


def _day(value, as_of: pd.Timestamp) -> str:
    """'12월 4일' — as_of와 해가 다르면 '2025년 12월 19일'."""
    day = pd.Timestamp(value)
    prefix = f"{day.year}년 " if day.year != as_of.year else ""
    return f"{prefix}{day.month}월 {day.day}일"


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


# ---------------------------------------------------------------- 분류


def _has(text: str, words) -> bool:
    return any(word in text for word in words)


def _foreign(text: str) -> bool:
    for word in FOREIGN_FALSE_FRIENDS:
        text = text.replace(word, " ")
    return _has(text, FOREIGN)


def classify(name, index_name, is_leveraged, is_inverse) -> str:
    """§4 자산군 — 위에서부터 처음 맞는 규칙. 나머지는 국내 주식 · 업종·테마다(코스피 200 업종 지수 포함)."""
    if is_leveraged and not is_inverse:
        return "leverage"
    if is_inverse:
        return "inverse"
    index = _text(index_name)
    text = f"{_text(name)} | {index}"
    if _has(text, MONEY):
        return "money"
    if _has(text, MIXED):
        return "mixed"
    if _has(text, BOND):
        return "bond_foreign" if _foreign(text) else "bond_kr"
    if _has(text, COMMODITY):
        return "commodity"
    if _has(text, CURRENCY):
        return "currency"
    if _has(text, REIT):
        return "reit"
    if _foreign(text):
        return "equity_foreign"
    index = index.strip()
    if index in BROAD_INDEX or BROAD_COVERED_CALL.match(index):
        return "equity_kr_broad"
    return "equity_kr_theme"


def _index_key(index_name) -> str:
    """레버리지 묶음 비교용 기초지수 — 공백·'F-'·'선물'·'지수'를 지운다('F-코스닥150 지수' → '코스닥150')."""
    key = _text(index_name)
    for part in (" ", "F-", "선물", "지수"):
        key = key.replace(part, "")
    return key


def lev_group(name, index_name, is_leveraged, is_inverse):
    """§4 레버리지·인버스 묶음. 둘 다 아니면 None."""
    if not (is_leveraged or is_inverse):
        return None
    key = _index_key(index_name)
    if not is_inverse:
        if key == "코스피200":
            return "k200_lev"
        if key == "코스닥150":
            return "kq150_lev"
        if "단일종목" in _text(name):
            return "single_lev"
        return "other_lev"
    if key == "코스피200":
        return "k200_inv2x" if is_leveraged else "k200_inv"
    if key == "코스닥150":
        return "kq150_inv"
    return "other_inv"


# ---------------------------------------------------------------- 흐름


def daily_flows(panel: pd.DataFrame, sessions, initial, last_seen: pd.Series) -> tuple:
    """일별 순유입 [date, ticker, flow](원)과 건수 {listings, delistings, split_guard}.

    - panel: NAV가 있는 행 [date, ticker, shares, nav]. sessions: 패널 전체 거래일 — 마지막이 as_of다.
    - initial: 패널 첫날에 이미 있던 티커(그 첫 행은 상장이 아니라 흐름 0이다).
    - last_seen: 티커 → 메타에 마지막으로 나온 날. as_of 전이면 상장폐지이고, 마지막으로 남은 순자산(좌수 × NAV)을
      다음 거래일의 유출로 센다.
    """
    sessions = _ns(sessions).unique().sort_values()
    frame = panel.assign(date=_ns(panel["date"])).sort_values(["ticker", "date"], kind="mergesort")
    frame = frame.reset_index(drop=True)
    shares = frame["shares"].astype("float64")
    nav = frame["nav"].astype("float64")
    by = frame.groupby("ticker", sort=False)
    prev_shares = by["shares"].shift().astype("float64")
    prev_nav = by["nav"].shift().astype("float64")
    share_ratio = shares / prev_shares
    nav_ratio = nav / prev_nav
    split = ((share_ratio >= SPLIT_SHARES) & (nav_ratio <= SPLIT_NAV)) | (
        (share_ratio <= 1 / SPLIT_SHARES) & (nav_ratio >= 1 / SPLIT_NAV)
    )
    listing = prev_shares.isna() & ~frame["ticker"].isin(pd.Index(initial))
    flow = ((shares - prev_shares) * nav).mask(split, 0.0).mask(listing, shares * nav).fillna(0.0)
    daily = pd.DataFrame({"date": frame["date"], "ticker": frame["ticker"], "flow": flow})

    last_seen = _ns(last_seen)
    gone = last_seen[last_seen < sessions[-1]]
    last_rows = frame.groupby("ticker", sort=False).tail(1).set_index("ticker")
    left = (
        (last_rows["shares"].astype("float64") * last_rows["nav"]).reindex(gone.index).fillna(0.0)
    )
    exits = pd.DataFrame(
        {
            "date": sessions[sessions.searchsorted(gone.to_numpy(), side="right")],
            "ticker": gone.index.to_numpy(),
            "flow": -left.to_numpy(),
        }
    )
    counts = {
        "listings": int(listing.sum()),
        "delistings": int(len(gone)),
        "split_guard": int(split.sum()),
    }
    if exits.empty:
        return daily, counts
    return pd.concat([daily, exits], ignore_index=True), counts


def complete_week(sessions) -> tuple:
    """(보고 주, 진행 중인 주 또는 None). 주는 W-FRI 기간이다.

    as_of(마지막 거래일)가 금요일이면 그 주가 보고 주이고 진행 중인 주는 없다. 아니면 그 전에 거래일이 있던 마지막
    주가 보고 주이고 as_of의 주가 진행 중이다 — 금요일이 휴장인 주는 다음 주 첫 거래일 자료가 들어와야 끝난다.
    """
    sessions = _ns(sessions).unique().sort_values()
    as_of = sessions[-1]
    current = as_of.to_period(WEEK)
    if as_of.dayofweek == 4:
        return current, None
    weeks = sessions.to_period(WEEK)
    done = weeks[weeks < current]
    if not len(done):
        raise ValueError("끝난 주가 아직 없습니다")
    return done.max(), current


def weekly_table(daily: pd.DataFrame, key: str, weeks, columns=None) -> pd.DataFrame:
    """일별 흐름(week 열 포함) → 주 × key 순유입 합(원). 흐름이 없는 칸은 0이다."""
    table = daily.groupby(["week", key], sort=False)["flow"].sum().unstack(fill_value=0.0)
    return table.reindex(index=weeks, columns=columns, fill_value=0.0)


def percentile(history, value, min_sample: int = MIN_SAMPLE) -> tuple:
    """(value 이하인 표본 비율 0~100, 표본 수). 표본이 min_sample 미만이거나 value가 없으면 (None, n)."""
    sample = pd.Series(history, dtype="float64").dropna()
    n = int(len(sample))
    if value is None or not math.isfinite(float(value)) or n < min_sample:
        return None, n
    return _round(100 * float((sample <= float(value)).mean()), 1), n


def streak(values) -> int:
    """마지막 값과 같은 부호가 거꾸로 이어진 개수(+유입, −유출). 0이나 빈 값에서 끊긴다."""
    series = pd.Series(values, dtype="float64")
    if series.empty:
        return 0
    return int(latest_streak(series.to_frame())[0])


def ranked_ratio(flows: pd.Series, aum_end: pd.Series, window: int) -> dict:
    """마지막 창(보고 주까지 window주) 순유입 ÷ 창 직전 주말 순자산과 그 백분위.

    분포는 지난 창들(보고 주 창 제외) 가운데 직전 주말 순자산이 1,000억 이상인 것만 센다. 보고 주 창의 직전 주말
    순자산이 1,000억 미만이면 비율만 내고 백분위는 null이다.
    """
    total = flows.rolling(window, min_periods=window).sum()
    base = aum_end.shift(window)
    ratio = total / base.where(base > 0)
    history = ratio.where(base >= MIN_BASE).iloc[:-1]
    today = float(ratio.iloc[-1]) if len(ratio) else math.nan
    eligible = len(base) and float(base.iloc[-1]) >= MIN_BASE
    pctile, sample = percentile(history, today if eligible else None)
    return {"ratio": _round(today, 6), "pctile": pctile, "sample": sample}


def units_index(
    panel: pd.DataFrame, group_of: pd.Series, nav_now: pd.Series, start
) -> pd.DataFrame:
    """묶음별 '오늘 NAV로 환산한 좌수 규모' U_t = Σ_i 좌수_{i,t} × NAV_{i,T} (거래일 × 묶음, 원).

    가격 효과를 뺀 설정·환매만의 크기다. nav_now는 티커 → 오늘(T = as_of) NAV이고, T 전에 상장폐지된 ETF는 마지막
    NAV를 쓴다. start 이후 행만 쓴다.
    """
    rows = panel[(panel["date"] >= start) & panel["ticker"].isin(group_of.index)]
    value = rows["shares"].astype("float64") * rows["ticker"].map(nav_now)
    return value.groupby([rows["date"], rows["ticker"].map(group_of)]).sum().unstack(fill_value=0.0)


def peak_change(units: pd.Series) -> tuple:
    """(U_T ÷ max(U) − 1, 고점 날짜). 창에 좌수가 한 번도 없으면 (None, None)."""
    if units.empty or not float(units.max()) > 0:
        return None, None
    return _round(float(units.iloc[-1]) / float(units.max()) - 1, 3), units.idxmax()


def maturity_month(name):
    """이름의 'YY-MM' → 'YYYY-MM'. 월이 1~12가 아니거나 표기가 없으면 None."""
    for year, month in MATURITY.findall(_text(name)):
        if 1 <= int(month) <= 12:
            return f"20{year}-{month}"
    return None


def maturing(alive: pd.DataFrame, as_of: pd.Timestamp) -> list:
    """상장 중인 ETF 가운데 만기 'YY-MM'이 이번 달이나 다음 달인 것. alive는 [name, aum](index=ticker)."""
    month = pd.Timestamp(as_of).to_period("M")
    months = {str(month), str(month + 1)}
    rows = []
    for ticker, row in alive.iterrows():
        due = maturity_month(row["name"])
        if due in months:
            rows.append(
                {"ticker": ticker, "name": row["name"], "month": due, "aum": _won(row["aum"])}
            )
    rows.sort(key=lambda r: (r["month"], -(r["aum"] or 0), r["ticker"]))
    return rows


# ---------------------------------------------------------------- 문장


_LATIN_TAIL = {"X": "스"}  # '인버스2X'는 '투엑스'로 읽는다


def _josa(word: str, closed: str, open_: str) -> str:
    """받침이 있으면 closed('은'·'이'), 없으면 open_('는'·'가'). 끝의 괄호 설명은 건너뛴다.

    '그 밖의 인버스(채권·…)는'처럼 조사는 괄호 앞 낱말을 따른다. 한글로 끝나지 않으면 '이(가)'처럼 둘 다 쓴다.
    """
    base = re.sub(r"\s*\([^()]*\)$", "", word)
    last = _LATIN_TAIL.get(base[-1:], base[-1:])
    if "가" <= last <= "힣":
        return closed if (ord(last) - 0xAC00) % 28 else open_
    return f"{closed}({open_})"


def week_span(start, end, as_of: pd.Timestamp) -> str:
    """'12월 1일~5일', '11월 30일~12월 4일', 해가 바뀌면 '2025년 12월 29일~1월 2일'."""
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    if (start.year, start.month) == (end.year, end.month):
        return f"{_day(start, as_of)}~{end.day}일"
    return f"{_day(start, as_of)}~{_day(end, as_of)}"


def _pct(change: float, signed: bool = False) -> str:
    text = f"{abs(change) * 100:.1f}%"
    if not signed or float(text[:-1]) == 0:
        return text
    return f"{'+' if change > 0 else '−'}{text}"


def _signed_eok(won) -> int:
    """문장 속 금액이 가리키는 부호 — 반올림해 0억이면 0이다(format_amount와 같은 반올림)."""
    eok = math.floor(abs(won) / 1e8 + 0.5)
    return 0 if eok == 0 else (1 if won > 0 else -1)


def headline(week: dict, total_w1, rows: list, as_of: pd.Timestamp) -> str:
    """§5 문장 1 — 보고 주 합계와 유입·유출 1위 자산군."""
    span = week_span(week["start"], week["end"], as_of)
    if _signed_eok(total_w1) < 0:
        text = f"{week['word']}({span}) 국내 ETF에서 {format_amount(total_w1)} 순유출."
    else:
        text = f"{week['word']}({span}) 국내 ETF에 {format_amount(total_w1)} 순유입."
    leaders = _leaders(rows)
    parts = [f"{row['label']} {format_amount(row['w1'])}" for row in leaders if row is not None]
    return f"{text} {', '.join(parts)}." if parts else text


def _leaders(rows: list) -> tuple:
    """(유입 1위, 유출 1위) 자산군 행. 그쪽으로 움직인 자산군이 없으면 None."""
    inflow = [row for row in rows if (row["w1"] or 0) > 0]
    outflow = [row for row in rows if (row["w1"] or 0) < 0]
    top_in = max(inflow, key=lambda row: row["w1"]) if inflow else None
    top_out = min(outflow, key=lambda row: row["w1"]) if outflow else None
    return top_in, top_out


def streak_sentences(rows: list) -> list:
    """§5 문장 2 — 유입 1위·유출 1위의 연속이 4주 이상이면 '{자산군}은 {N}주 연속 유입입니다.'"""
    out = []
    for row in _leaders(rows):
        if row is not None and abs(row["streak"]) >= STREAK_NOTE:
            side = "유입" if row["streak"] > 0 else "유출"
            label = row["label"]
            out.append(
                f"{label}{_josa(label, '은', '는')} {abs(row['streak'])}주 연속 {side}입니다."
            )
    return out


def reversal_sentences(rows: list, before: dict) -> list:
    """§5 문장 3 — 직전까지 4주 이상 같은 방향이던 자산군이 보고 주에 부호가 바뀌었을 때(긴 순서로 최대 2개).

    before는 자산군 → 보고 주 직전 주까지의 연속(부호 = 방향)이다. 보고 주 흐름이 0이면 반전이 아니다.
    """
    found = []
    for order, row in enumerate(rows):
        prior = before.get(row["id"], 0)
        now = np.sign(row["w1"] or 0)
        if abs(prior) >= REVERSAL_MIN and now != 0 and now == -np.sign(prior):
            found.append((-abs(prior), order, row, prior))
    out = []
    for _, _, row, prior in sorted(found, key=lambda item: item[:2])[:REVERSAL_MAX]:
        was, now = ("유입", "유출로") if prior > 0 else ("유출", "유입으로")
        label = row["label"]
        out.append(
            f"{label}{_josa(label, '이', '가')} {abs(prior)}주 연속 {was} 뒤 {now} 돌았습니다."
        )
    return out


def leverage_sentence(groups: list, as_of: pd.Timestamp):
    """§5 문장 4 — 순자산 1,000억 이상인 묶음 가운데 청산 진행도가 가장 큰 묶음과 가장 작은 묶음.

    스펙 템플릿은 '가장 큰 쪽은 많이 줄고 가장 작은 쪽은 고점 근처'인 경우다. 둘 다 많이 줄었거나, 모두 고점
    근처이거나, 해당 묶음이 하나뿐인 경우도 같은 말투로 쓴다. 해당 묶음이 없으면 None.
    """
    eligible = [
        (order, group)
        for order, group in enumerate(groups)
        if (group["aum"] or 0) >= LEVERAGE_MIN_AUM and group["peak_change"] is not None
    ]
    if not eligible:
        return None
    _, most = min(eligible, key=lambda item: (item[1]["peak_change"], item[0]))
    _, least = max(eligible, key=lambda item: (item[1]["peak_change"], -item[0]))

    def near(group) -> bool:
        return group["peak_change"] > NEAR_PEAK

    def subject(group) -> str:
        return f"{group['label']}{_josa(group['label'], '은', '는')}"

    def below(group) -> str:
        return f"고점({_day(group['peak_date'], as_of)})보다 {_pct(group['peak_change'])} 적"

    def close(group) -> str:
        return f"고점 근처({_pct(group['peak_change'], signed=True)})"

    if least is most:
        if near(most):
            return f"{subject(most)} 좌수가 52주 {close(most)}입니다."
        return f"{subject(most)} 좌수가 52주 {below(most)}습니다."
    if near(most):
        return (
            f"순자산 1,000억 이상인 묶음 {len(eligible)}개 모두 좌수가 52주 고점 근처입니다"
            f"(가장 많이 줄어든 {most['label']} {_pct(most['peak_change'], signed=True)})."
        )
    head = f"{subject(most)} 좌수가 52주 {below(most)}고, "
    if near(least):
        return f"{head}{subject(least)} {close(least)}입니다."
    return f"{head}가장 덜 줄어든 {least['label']}도 {below(least)}습니다."


def sentences(
    week: dict, total_w1, rows: list, before: dict, groups: list, as_of: pd.Timestamp
) -> dict:
    """§5 결정적 템플릿 문장 — 모두 계산 사실이고 숫자는 표·KPI와 같은 값이다. 해석 문장은 쓰지 않는다."""
    return {
        "headline": headline(week, total_w1, rows, as_of),
        "streaks": streak_sentences(rows),
        "reversals": reversal_sentences(rows, before),
        "leverage": leverage_sentence(groups, as_of),
    }


# ---------------------------------------------------------------- 보고서 조립


def _week_frames(sessions: pd.DatetimeIndex) -> pd.DataFrame:
    """주 → [first, last, sessions] (거래일이 있는 주만, 오름차순)."""
    days = pd.Series(sessions, index=sessions.to_period(WEEK))
    return pd.DataFrame(
        {
            "first": days.groupby(level=0).min(),
            "last": days.groupby(level=0).max(),
            "sessions": days.groupby(level=0).size(),
        }
    )


def _week_end_aum(
    panel: pd.DataFrame, key_of: pd.Series, weeks: pd.DataFrame, columns
) -> pd.DataFrame:
    """주 × key 주말(그 주 마지막 거래일) 순자산 합(원)."""
    ends = panel[panel["date"].isin(weeks["last"])]
    aum = ends["shares"].astype("float64") * ends["nav"]
    week = ends["date"].dt.to_period(WEEK)
    table = aum.groupby([week, ends["ticker"].map(key_of)]).sum().unstack(fill_value=0.0)
    return table.reindex(index=weeks.index, columns=columns, fill_value=0.0)


def _aum_on(panel: pd.DataFrame, day) -> pd.Series:
    """티커 → 그날 순자산(좌수 × NAV, 원). 그날 NAV가 있는 행만."""
    rows = panel[panel["date"] == day]
    return (rows["shares"].astype("float64") * rows["nav"]).set_axis(rows["ticker"])


def _sums(flows: pd.Series) -> dict:
    return {key: _won(flows.iloc[-window:].sum()) for key, window in SUM_WINDOWS.items()}


def build_report(meta: pd.DataFrame, prices: pd.DataFrame) -> dict:
    """레이크 두 원천 → 보고서 JSON 트리(§6이 그리는 모든 숫자와 문장).

    - meta: krx_etf_meta [date, ticker, name, index_name, shares, is_leveraged, is_inverse] (상장폐지 포함)
    - prices: krx_etf_prices [date, ticker, nav]. 같은 날짜·티커로 meta와 1:1로 맞물린다.
    """
    meta = meta[list(META_COLUMNS)].reset_index(drop=True)
    meta["date"] = _ns(meta["date"])
    prices = prices[list(PRICE_COLUMNS)].reset_index(drop=True)
    prices["date"] = _ns(prices["date"])
    sessions = pd.DatetimeIndex(meta["date"].unique()).sort_values()
    as_of = sessions[-1]

    latest = meta.loc[meta.groupby("ticker")["date"].idxmax()].set_index("ticker")
    first_seen = meta.groupby("ticker")["date"].min()
    last_seen = latest["date"]
    initial = first_seen.index[first_seen == sessions[0]]
    exposure = list(
        latest[["name", "index_name", "is_leveraged", "is_inverse"]].itertuples(index=False)
    )
    bucket_of = pd.Series([classify(*values) for values in exposure], index=latest.index)
    group_of = pd.Series([lev_group(*values) for values in exposure], index=latest.index).dropna()

    panel = meta[["date", "ticker", "shares"]].merge(
        prices, on=["date", "ticker"], how="left", validate="one_to_one", indicator=True
    )
    prices_without_meta = int(len(prices) - (panel["_merge"] == "both").sum())
    valid = panel["nav"].gt(0)
    nav_missing = int((~valid).sum())
    panel = panel.loc[valid, ["date", "ticker", "shares", "nav"]]
    panel = panel.sort_values(["ticker", "date"], kind="mergesort").reset_index(drop=True)
    del meta, prices

    daily, counts = daily_flows(panel, sessions, initial, last_seen)
    report_week, partial_week = complete_week(sessions)
    weeks = _week_frames(sessions)
    complete = weeks.loc[weeks.index <= report_week]
    daily["week"] = daily["date"].dt.to_period(WEEK)
    daily["bucket"] = daily["ticker"].map(bucket_of)

    # 자산군 — 표의 순자산·ETF 수는 보고 주 마지막 거래일 기준이다(흐름·KPI와 같은 날).
    flows = weekly_table(daily, "bucket", complete.index, BUCKET_IDS)
    aum_end = _week_end_aum(panel, bucket_of, complete, BUCKET_IDS)
    alive = last_seen.index[last_seen == as_of]
    aum_today = _aum_on(panel, as_of).reindex(alive)
    aum_week = _aum_on(panel, complete["last"].iloc[-1])
    labels = dict(BUCKETS)
    rows, before = [], {}
    for bucket in BUCKET_IDS:
        series = flows[bucket]
        rows.append(
            {
                "id": bucket,
                "label": labels[bucket],
                "etfs": int((bucket_of.reindex(aum_week.index) == bucket).sum()),
                "aum": _won(aum_end[bucket].iloc[-1]),
                **_sums(series),
                **ranked_ratio(series, aum_end[bucket], 1),
                "streak": streak(series),
                "spark": [_won(value) for value in series.iloc[-SPARK_WEEKS:]],
            }
        )
        before[bucket] = streak(series.iloc[:-1])

    # 합계
    total_flows = flows.sum(axis=1)
    total_aum = aum_end.sum(axis=1)
    ranks = {key: ranked_ratio(total_flows, total_aum, SUM_WINDOWS[key]) for key in RANKED_WINDOWS}
    year_ago = len(total_aum) > CHART_WEEKS
    aum_1y = total_aum.iloc[-(CHART_WEEKS + 1)] if year_ago else math.nan
    w52 = total_flows.iloc[-CHART_WEEKS:].sum()
    total = {
        **_sums(total_flows),
        "ratio": {key: ranks[key]["ratio"] for key in RANKED_WINDOWS},
        "pctile": {key: ranks[key]["pctile"] for key in RANKED_WINDOWS},
        "sample": {key: ranks[key]["sample"] for key in RANKED_WINDOWS},
        "streak": streak(total_flows),
        "aum": _won(total_aum.iloc[-1]),
        "aum_1y": _won(aum_1y),
        "aum_1y_date": complete["last"].iloc[-(CHART_WEEKS + 1)] if year_ago else None,
        "price_effect": _won(total_aum.iloc[-1] - aum_1y - w52),
    }

    week_row = complete.iloc[-1]
    week = {
        "start": week_row["first"],
        "end": week_row["last"],
        "sessions": int(week_row["sessions"]),
        # 금요일 장 마감 뒤에는 막 끝난 그 주가 보고 주다 — '지난주'가 아니라 '이번 주'로 쓴다.
        "word": "이번 주" if partial_week is None else "지난주",
    }
    chart = [
        {
            "start": complete.at[period, "first"],
            "end": complete.at[period, "last"],
            "sessions": int(complete.at[period, "sessions"]),
            "flow": _won(total_flows[period]),
            "provisional": False,
        }
        for period in complete.index[-CHART_WEEKS:]
    ]
    partial = None
    if partial_week is not None:
        span = weeks.loc[partial_week]
        partial = {
            "start": span["first"],
            "end": span["last"],
            "sessions": int(span["sessions"]),
            "flow": _won(daily.loc[daily["week"] == partial_week, "flow"].sum()),
        }
        chart.append({**partial, "provisional": True})

    top = _top_etfs(
        daily, panel, latest, bucket_of, complete, initial, first_seen, last_seen, sessions
    )
    groups = _leverage_groups(daily, panel, latest, group_of, complete, aum_week, as_of)
    names = latest["name"].reindex(alive)
    report = {
        "as_of": as_of,
        "week": week,
        "partial": partial,
        "data_state": {"status": "confirmed", "source": SOURCE, "cadence": CADENCE},
        "total": total,
        "weekly": chart,
        "buckets": rows,
        "top": top,
        "leverage": groups,
        "maturing": maturing(pd.DataFrame({"name": names, "aum": aum_today}), as_of),
        "sentences": sentences(week, total["w1"], rows, before, groups, as_of),
        "coverage": {
            "since": sessions[0],
            "listed": int(len(alive)),
            "unclassified": int((~bucket_of.reindex(alive).isin(BUCKET_IDS)).sum()),
            **counts,
            "nav_missing": nav_missing,
            "prices_without_meta": prices_without_meta,
        },
    }
    return _clean(report)


def _top_etfs(
    daily, panel, latest, bucket_of, complete, initial, first_seen, last_seen, sessions
) -> dict:
    """보고 주 순유입 상위·하위 ETF 각 10개 [ticker, name, bucket, w1, ratio, w4, streak, event]."""
    report_week = complete.index[-1]
    this_week = daily[daily["week"] == report_week].groupby("ticker")["flow"].sum()
    inflow = (
        this_week[this_week > 0]
        .sort_index()
        .sort_values(ascending=False, kind="stable")
        .head(TOP_N)
    )
    outflow = this_week[this_week < 0].sort_index().sort_values(kind="stable").head(TOP_N)
    chosen = inflow.index.union(outflow.index)
    if not len(chosen):
        return {"inflow": [], "outflow": []}
    history = weekly_table(daily[daily["ticker"].isin(chosen)], "ticker", complete.index, chosen)
    runs = pd.Series(latest_streak(history), index=history.columns)
    base = pd.Series(dtype="float64")
    if len(complete) > 1:
        ends = panel[(panel["date"] == complete["last"].iloc[-2]) & panel["ticker"].isin(chosen)]
        base = (ends["shares"].astype("float64") * ends["nav"]).set_axis(ends["ticker"])
    start, end = complete["first"].iloc[-1], complete["last"].iloc[-1]
    exit_day = pd.Series(
        sessions[
            np.minimum(sessions.searchsorted(last_seen.to_numpy(), side="right"), len(sessions) - 1)
        ],
        index=last_seen.index,
    )

    def event(ticker):
        if ticker not in initial and start <= first_seen[ticker] <= end:
            return "listing"
        if last_seen[ticker] < sessions[-1] and start <= exit_day[ticker] <= end:
            return "delisting"
        return None

    def row(ticker, flow):
        prior = base.get(ticker, math.nan)
        return {
            "ticker": ticker,
            "name": latest.at[ticker, "name"],
            "bucket": bucket_of[ticker],
            "w1": _won(flow),
            "ratio": _round(flow / prior, 6) if prior > 0 else None,
            "w4": _won(history[ticker].iloc[-4:].sum()),
            "streak": int(runs[ticker]),
            "event": event(ticker),
        }

    return {
        "inflow": [row(ticker, flow) for ticker, flow in inflow.items()],
        "outflow": [row(ticker, flow) for ticker, flow in outflow.items()],
    }


def _leverage_groups(daily, panel, latest, group_of, complete, aum_week, as_of) -> list:
    """§6 ④ 묶음 행 [id, label, etfs, aum, w1, w4, w13, streak, peak_change, peak_date, examples].

    순자산·ETF 수·대표 ETF는 보고 주 마지막 거래일 기준이고(aum_week: 티커 → 그날 순자산), 청산 진행도는 §4대로
    as_of의 NAV로 환산한 좌수 규모다. panel은 티커·날짜 순으로 정렬돼 있다.
    """
    daily = daily.assign(group=daily["ticker"].map(group_of))
    flows = weekly_table(daily[daily["group"].notna()], "group", complete.index, GROUP_IDS)
    nav_now = panel.groupby("ticker")["nav"].last()
    start = as_of - UNITS_WINDOW
    units = units_index(panel, group_of, nav_now, start)
    window = pd.DatetimeIndex(panel.loc[panel["date"] >= start, "date"].unique()).sort_values()
    units = units.reindex(index=window, columns=GROUP_IDS, fill_value=0.0)
    members = group_of.reindex(aum_week.index).dropna()
    out = []
    for group, label in GROUPS:
        mine = members.index[members == group]
        sizes = aum_week.reindex(mine).sort_values(ascending=False, kind="stable")
        change, peak_day = peak_change(units[group])
        series = flows[group]
        out.append(
            {
                "id": group,
                "label": label,
                "etfs": int(len(mine)),
                "aum": _won(sizes.sum()),
                "w1": _won(series.iloc[-1]),
                "w4": _won(series.iloc[-4:].sum()),
                "w13": _won(series.iloc[-13:].sum()),
                "streak": streak(series),
                "peak_change": change,
                "peak_date": peak_day,
                "examples": [latest.at[ticker, "name"] for ticker in sizes.index[:EXAMPLES]],
            }
        )
    return out


def report_json(report: dict) -> str:
    return json.dumps(report, ensure_ascii=False, allow_nan=False)
