"""종목 위치 카드·종목 수급 열 — /stock(국내 종목) 화면의 계산.

스펙: docs/superpowers/specs/2026-12-11-index-stock-position-design.md §2(종목 위치 카드)·§3(종목 수급 열).
scripts/build_insights.py의 build_stock_position이 레이크(krx_prices·krx_fundamental·krx_sector·krx_stock_master)와
같은 회차 KR 빌드가 먼저 쓴 insight/flows_by_ticker.parquet을 읽어 build_rows에 넘긴다. 외국인 지분율(§5)은 krx_foreign이다. 결과는
insight/stock_position.parquet(종목마다 한 행, 티커 순, 작은 로우그룹)으로 나가고, API는 티커 필터로 그 한 행만 읽는다.
이 모듈은 레이크를 읽지 않는다.

행: 기준일(as_of = 시세의 마지막 거래일)에 시세가 있는 KRX 종목 전부.
- kind = spac(오늘 이름에 '스팩'·'기업인수목적'), preferred(티커 끝자리가 '0'이 아님), common(그 밖의 보통주).
- 위치(price·per·pbr)는 common만 낸다. 우선주·스팩은 status='excluded'로 싣고 문장이 이유를 말한다.
- 수급(flows)은 모든 행에 싣는다. §3대로 스팩·우선주도 보이고 화면이 꼬리표(tag)를 붙인다.

주가 위치(§2.2가 §1.3 정의를 따른다):
- 수준은 수정주가(adj_close)다. adj_factor는 마지막 날 1.0이라 창 안 값이 오늘 원화 단위로 읽힌다. 배당을 더하지 않는
  가격 기준이다. 지금 가격만 종가(close)로 보인다.
- 자기 이력의 시작(origin) = 레이크의 첫 시세일(상장일). 시세가 30일 넘게 끊겼다가 다시 시작하면(상장폐지 뒤 재상장,
  코드 재사용) 마지막으로 다시 시작한 날이다. 거래정지 종목도 종가를 이어 싣기 때문에 그런 공백은 상장이 끊긴 것이다.
  스팩 합병으로 들어온 종목은 이름에 스팩 표시가 있던 마지막 업종 스냅샷 다음 스냅샷 날이다(그 뒤 스냅샷이 아직 없으면
  as_of). 스팩 시절 시세는 공모가 부근에 묶인 다른 회사의 가격이라 어디에도 쓰지 않는다. 10년 창이 다 차는
  종목(basis = ten_years)은 origin을 내지 않는다(null).
- 창 = max(origin, as_of − 10년) ~ as_of. 창 시작이 as_of − 3년보다 늦으면 표본 부족: 위치·중앙값·하위 5% 선을 내지 않고
  고점 대비·52주 범위·1년 전 대비는 낸다.
- 10년 중 위치 = 창 안 거래일 가운데 수정주가가 오늘 이하인 날의 비율(오늘 포함, 같은 값도 센다) × 100.
- 중앙값·하위 5% 선 = 창 안 수정주가의 중앙값·5번째 백분위수(선형 보간).
- 고점 대비 = 오늘 ÷ 창 안 최고 − 1. 52주 범위 = (오늘 − 52주 최저) ÷ (52주 최고 − 52주 최저). 52주 창도 origin에서 자른다.
- 1년 전 = as_of − 365일 이하의 마지막 거래일. 그날(as_of − 365일)이 origin보다 앞이면 null.

PER·PBR 위치(§2.2): KRX 발표값(후행 이익·순자산 기준). 레이크는 KRX가 '-'로 낸 값(적자 PER, 자본 0 이하 PBR, 결산 전
신규 상장)을 0으로 싣는다.
- 창은 주가와 같은 시작에서 발표값의 마지막 날까지다. 값이 0 이하인 날은 분포에서 뺀다(dropped로 센다).
- 오늘 값이 있으면(> 0) 'ok'(위치·중앙값·하위 5% 선). 주가 창이 표본 부족이거나 남은 날이 최근 3년 거래일 수보다 적으면
  'short'.
- 오늘 값이 0 이하: 다른 지표는 있으면 PER은 'loss'(적자라 PER 없음), PBR은 'no_book'(자본이 0 이하라 PBR 없음).
  둘 다 0 이하면 'unpublished'(KRX가 두 값을 내지 않음: 결산 전 신규 상장·자본잠식 등). '적자'라고 단정하지 않는다.
- 오늘 발표 행이 없으면 'missing'(리츠·인프라펀드·외국 기업처럼 KRX가 값을 내지 않는 종목).

수급 열(§3): 1단계 /insight 수급 표(module/flows_brief.py)와 같은 정의와 부품이다.
- 축은 flows_by_ticker에 실제로 있는 날짜(기록된 수급 세션)다. 수급이 통째로 빠진 거래일은 축에 없어 건너뛴다.
- 기록된 세션에 그 종목·투자자의 행이 없으면 0이다(fill_untraded. 그날 시총이 있을 때만이고 상장 전은 비운다).
- 1일 = 마지막 세션, 5일·20일 = 최근 5·20세션 합(값이 하나도 없으면 null), 20일 시총 대비 = 20일 합 ÷ 마지막 세션 시총,
  연속 = 최근 260세션에서 마지막 날과 같은 부호가 이어진 세션 수(latest_streak: + 순매수, − 순매도, 260에서 포화).

숫자는 화면이 쓰는 자릿수로, 정확한 십진 값의 half-up으로 반올림해 낸다(화면 Intl.NumberFormat과 같다. 파이썬 round()는
짝수 쪽으로 간다): 가격 원(100원 미만은 1자리), PER 1자리, PBR 2자리, 비율(분수) 6자리, 위치 1자리, 금액은 원 정수.
서버 문장의 숫자는 이 값을 화면과 같은 자릿수로 쓴다.
"""

import json
import math
from decimal import ROUND_HALF_UP, Decimal

import numpy as np
import pandas as pd

from module import flows_brief
from module.index_position import bottom_share, percentile, top_share

CALCULATION_VERSION = "kr_stock_position_v3"
SOURCE = "KRX"
CADENCE = "매일 21시"

WINDOW_YEARS = 10
# 창이 이보다 짧으면 표본 부족. PER·PBR은 남은 날이 최근 3년 거래일 수보다 적어도 표본 부족이다
MIN_YEARS = 3
YEAR_AGO_DAYS = 365
RANGE_WEEKS = 52
# 빌더가 '오늘 − 10년'보다 이만큼 앞부터 읽는다 — 기준일이 벽시계보다 늦어도 10년 창이 찬다
LOAD_MARGIN_DAYS = 45
# 시세가 이보다 오래 끊기면 상장이 끊긴 것으로 본다(가장 긴 휴장은 열흘 남짓이고 거래정지 종목도 종가가 이어진다)
RELIST_GAP_DAYS = 30

# '에스케이증권제14호기업인수목적'처럼 '스팩'이 없는 스팩 이름이 있다
SPAC_MARKS = ("스팩", "기업인수목적")
KINDS = ("common", "preferred", "spac")
KIND_TAGS = {"common": None, "preferred": "우선주", "spac": "스팩"}

PRICE_COLUMNS = ("market", "close", "adj_close", "mktcap")
RATIO_COLUMNS = ("per", "pbr")
FLOW_COLUMNS = ("ticker", "date", "frgn_net", "inst_net", "indiv_net")
SECTOR_COLUMNS = ("date", "ticker", "name")

RATIOS = ("per", "pbr")
RATIO_NAMES = {"per": "PER", "pbr": "PBR"}
RATIO_DIGITS = {"per": 1, "pbr": 2}
RATIO_STATES = ("ok", "short", "loss", "no_book", "unpublished", "missing")
FOREIGN_STATES = ("ok", "short", "collecting", "rebased", "awaiting", "missing")
FOREIGN_DIGITS = 2  # KRX가 지분율을 내는 자릿수
# KRX 지분율은 하루만 어긋나는 날이 있다(10년 649만 행에서 3%p 넘게 튀었다 돌아온 날이 42번). 그중 12번은 주식 병합
# 첫날로, 옛 보유 수량이 남아 부풀거나 0주로 나온다. 지난 날은 앞뒤를 보고 빼고, 오늘은 기준가와 주식 수로 알아챈다.
FOREIGN_SPIKE_PP, FOREIGN_BACK_PP = 3.0, 0.5
FOREIGN_REBASE_RATIO, FOREIGN_REBASE_PP = 1.2, 1.0
BASES = ("ten_years", "listing", "spac_merger")

# 1년 변화를 이익과 PER로 나누기 (2026-12-30-sector-earnings-design.md §6)
SPLIT_STATES = ("ok", "tiny", "loss", "unpublished", "rebased", "new", "awaiting")
SPLIT_PER_MAX = 200  # 업종 분해와 같다
SPLIT_EPS_MIN = 50  # KRX는 주당 이익을 1원 단위로 낸다. 50원이면 반올림이 1%다
SPLIT_FACTOR_STEP = 0.0005  # 이보다 작은 수정계수 차이는 계산 오차다
SPLIT_RESET_GAP = 0.01  # 기준가와 주당 이익이 이만큼 다르게 바뀌면 이익을 고치지 않은 것으로 본다

INVESTORS = flows_brief.INVESTORS
INVESTOR_NAMES = flows_brief.INVESTOR_NAMES
FLOW_WINDOWS = {"d1": 1, "d5": 5, "d20": 20}
STREAK_SESSIONS = flows_brief.STREAK_SESSIONS
STREAK_MIN = flows_brief.STREAK_MIN  # 문장이 연속을 말하는 최소 세션 수

METHOD_NOTES = (
    "주가 위치는 수정주가로 잽니다. 액면분할·무상증자 같은 주식 수 변화를 오늘 원화 단위로 맞춘 값이고, 배당은 더하지 "
    "않습니다. 지금 가격만 종가입니다.",
    "창은 상장일(스팩 합병 종목은 합병 뒤)과 10년 전 가운데 늦은 날부터 기준일까지입니다. 창이 3년보다 짧으면 위치·"
    "중앙값·하위 5% 선을 내지 않고 고점 대비·52주 범위·1년 전 대비만 냅니다.",
    "10년 중 위치는 창 안 거래일 가운데 값이 오늘 이하인 날의 비율입니다. 1년 전 대비는 365일 전 그날, 거래가 없었으면 "
    "그 전 마지막 거래일 종가와 비교합니다.",
    "PER·PBR은 KRX가 매일 내는 값으로, 지난 결산 이익·순자산 기준입니다. 컨센서스 선행 이익은 쓰지 않습니다. 적자로 PER이 "
    "없던 날과 자본이 0 이하로 PBR이 없던 날은 분포에서 뺍니다. 남은 날이 최근 3년 거래일 수보다 적으면 위치를 내지 "
    "않습니다.",
    "외국인 지분율은 KRX가 거래일마다 내는 값(외국인 보유 수량 ÷ 상장주식수, 소수 둘째 자리)입니다. 1년 전 대비는 두 "
    "지분율의 차이(%p)입니다. 창 안의 모든 거래일을 받기 전에는 위치·중앙값·하위 5% 선을 내지 않습니다. 하루만 3%p 넘게 "
    "튀었다가 돌아온 값은 비교에서 뺍니다. 주식 분할·병합 첫날 지분율도 1%p 넘게 움직였으면 그날은 "
    "지분율을 내지 않습니다. 보유 수량이 아직 새 주식 수에 맞춰지지 않은 값이 나오는 일이 있기 때문입니다.",
    "수급은 한국 시장 투자자 수급 탭의 표와 같은 정의입니다. 수급이 기록된 날만 세고, 기록이 통째로 "
    "빠진 날은 건너뜁니다. 기록된 날 그 종목·투자자의 행이 없으면 0으로 셉니다. 20일 시총 대비는 20일 "
    "합을 마지막 기록일 시총으로 나눈 값입니다. 연속은 같은 방향이 이어진 기록일 수이고 260일에서 "
    "멈춥니다.",
    "1년 전 대비를 이익과 PER로 나눈 값은 (1 + 주가) = (1 + 주당 이익) × (1 + PER)로 셉니다. 이익은 KRX가 PER에 쓰는 지난 "
    "사업연도 주당 이익이라 대부분 5월 첫 거래일에 한 번 바뀝니다. 한쪽이라도 PER이 없거나 200을 넘거나 주당 이익이 50원보다 "
    "적으면 나누지 않습니다. 권리락·분할로 기준가가 바뀐 날 KRX가 주당 이익을 같은 비율로 고치지 않은 종목도 나누지 않습니다. "
    "없던 이익 변화가 생기기 때문입니다.",
    "우선주와 스팩은 위치를 내지 않습니다. 수급은 '우선주'·'스팩' 꼬리표를 붙여 보입니다.",
)


# ---------------------------------------------------------------- 작은 도구


def _ns(values):
    """날짜를 datetime64[ns]로 맞춘다 — 레이크(ms)와 합성 입력(ns)이 섞여도 같은 날로 맞물린다."""
    if isinstance(values, pd.Series):
        return pd.to_datetime(values).astype("datetime64[ns]")
    return pd.DatetimeIndex(pd.to_datetime(values)).astype("datetime64[ns]")


def _finite(value) -> float | None:
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def _decimal(value: float, digits: int) -> Decimal:
    """정확한 십진 값의 half-up — 화면 Intl.NumberFormat(halfExpand)과 같은 반올림."""
    return Decimal(value).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)


def _half_up(value, digits: int):
    """반올림한 숫자(digits=0이면 int). 결측·무한은 None."""
    value = _finite(value)
    if value is None:
        return None
    rounded = _decimal(value, digits)
    return int(rounded) if digits == 0 else float(rounded)


def _price(value):
    """원 단위 가격 수준 — 100원 이상은 정수, 그 아래는 소수 한 자리."""
    value = _finite(value)
    if value is None:
        return None
    return _half_up(value, 0 if abs(value) >= 100 else 1)


def _won(value):
    """원 금액 → 정수(flows_brief와 같다). 결측은 None."""
    value = _finite(value)
    return None if value is None else int(round(value))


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


def _dumps(value) -> str:
    return json.dumps(_clean(value), ensure_ascii=False, allow_nan=False)


# ---------------------------------------------------------------- 문장 속 숫자 (화면 format.ts와 글자까지 같다)


def fixed(value: float, digits: int) -> str:
    """부호 없는 고정 소수 + 천 단위 쉼표: fixed(7561.04, 1) → '7,561.0'."""
    return format(_decimal(abs(value), digits), ",f")


def signed_pct(fraction: float, digits: int = 1) -> str:
    """분수 → 부호 있는 %(화면 fmtSignedRatio): −0.1234 → '−12.3%'. 반올림해 0이면 부호가 없다."""
    value = fraction * 100
    text = fixed(value, digits)
    if Decimal(text.replace(",", "")) == 0:
        return f"{text}%"
    return f"{'+' if value > 0 else '−'}{text}%"


def percentile_words(pctile: float) -> str:
    """0~100 위치 → '하위 n%'·'상위 n%'·'중간'(화면 percentileText와 같다)."""
    if pctile < 50:
        return f"하위 {bottom_share(pctile)}%"
    if pctile > 50:
        return f"상위 {top_share(pctile)}%"
    return "중간"


# ---------------------------------------------------------------- 종목 구분


def is_spac_name(name) -> bool:
    return isinstance(name, str) and any(mark in name for mark in SPAC_MARKS)


def kind_of(ticker: str, name) -> str:
    """오늘 이름에 스팩 표시가 있으면 spac, 티커 끝자리가 '0'이 아니면 preferred, 그 밖은 common."""
    if is_spac_name(name):
        return "spac"
    if not str(ticker).endswith("0"):
        return "preferred"
    return "common"


def spac_ends(sectors: pd.DataFrame, names_today: dict, as_of) -> dict:
    """스팩으로 상장해 합병한 종목의 자기 이력 시작일 {ticker: Timestamp}.

    sectors는 업종 스냅샷 [date, ticker, name]. 이름에 스팩 표시가 있던 마지막 스냅샷 다음 스냅샷 날을 돌려준다. 마지막
    스냅샷까지 스팩이었는데 오늘 이름이 스팩이 아니면(그 뒤에 합병) as_of다. 오늘도 스팩인 종목은 넣지 않는다.
    """
    snaps = sectors.loc[sectors["name"].notna(), list(SECTOR_COLUMNS)]
    if snaps.empty:
        return {}
    snaps = snaps.assign(date=_ns(snaps["date"]))
    pattern = "|".join(SPAC_MARKS)
    marked = snaps["name"].astype(str).str.contains(pattern, regex=True)
    last_spac = snaps[marked].groupby("ticker")["date"].max().rename("last")
    if last_spac.empty:
        return {}
    later = snaps.merge(last_spac, left_on="ticker", right_index=True)
    first_after = later[later["date"] > later["last"]].groupby("ticker")["date"].min()
    as_of = pd.Timestamp(as_of)
    return {
        ticker: pd.Timestamp(first_after.get(ticker, as_of))
        for ticker in last_spac.index
        if not is_spac_name(names_today.get(ticker))
    }


# ---------------------------------------------------------------- 주가 위치


def own_history_start(dates) -> pd.Timestamp:
    """시세가 있는 날들(오름차순) → 마지막 연속 구간의 첫날. RELIST_GAP_DAYS보다 긴 공백이 구간을 나눈다."""
    dates = pd.DatetimeIndex(dates)
    gaps = np.flatnonzero(np.diff(dates.to_numpy()) > np.timedelta64(RELIST_GAP_DAYS, "D"))
    return dates[gaps[-1] + 1] if len(gaps) else dates[0]


def price_stats(adj: pd.Series, close_today, origin, as_of, merged: bool = False) -> dict:
    """한 종목의 주가 위치. adj는 날짜 → 수정주가(as_of 값이 있어야 한다). origin 전 시세는 쓰지 않는다.

    merged는 origin이 스팩 합병일인지다(창 근거 basis를 가른다).
    """
    as_of, origin = pd.Timestamp(as_of), pd.Timestamp(origin)
    adj = adj.dropna().sort_index()
    post = adj[(adj.index >= origin) & (adj.index <= as_of)]
    if post.empty or post.index[-1] != as_of:
        raise ValueError("기준일 수정주가가 없다")
    today = float(post.iloc[-1])
    ten_years_back = as_of - pd.DateOffset(years=WINDOW_YEARS)
    start = max(origin, ten_years_back)
    window = post[post.index >= start]
    short = bool(start > as_of - pd.DateOffset(years=MIN_YEARS))
    if origin <= ten_years_back:
        basis = "ten_years"
    else:
        basis = "spac_merger" if merged else "listing"

    high_day = window.idxmax()
    high = float(window.loc[high_day])
    stats = {
        "close": _price(close_today),
        "basis": basis,
        "origin": None if basis == "ten_years" else post.index[0],
        "window_start": window.index[0],
        "years": round((as_of - start).days / 365.25, 1),
        "sessions": int(len(window)),
        "short": short,
        "pctile": None if short else percentile(window, today),
        "median": None if short else _price(window.median()),
        "p05": None if short else _price(np.percentile(window.to_numpy(), 5)),
        "high": _price(high),
        "high_date": high_day,
        "from_high": _half_up(today / high - 1, 6),
    }

    weeks_back = as_of - pd.DateOffset(weeks=RANGE_WEEKS)
    recent = post[post.index >= max(origin, weeks_back)]
    low52, high52 = float(recent.min()), float(recent.max())
    stats.update(
        {
            "range52": _half_up((today - low52) / (high52 - low52), 6) if high52 > low52 else None,
            "range52_low": _price(low52),
            "range52_high": _price(high52),
            "range52_since_origin": bool(origin > weeks_back),
        }
    )

    target = as_of - pd.DateOffset(days=YEAR_AGO_DAYS)
    prior = post[post.index <= target] if target >= origin else post.iloc[0:0]
    year_ago = float(prior.iloc[-1]) if len(prior) else None
    stats.update(
        {
            "year_ago_date": prior.index[-1] if len(prior) else None,
            "year_ago": _price(year_ago),
            "chg_1y": None if year_ago is None else _half_up(today / year_ago - 1, 6),
        }
    )
    return stats


# ---------------------------------------------------------------- PER·PBR 위치


def ratio_stats(
    metric: str, values: pd.Series, today, other_today, start, end, min_days: int, price_short: bool
) -> dict:
    """PER 또는 PBR 위치. values는 날짜 → KRX 발표값(0 이하 포함). today·other_today는 마지막 발표일의 두 지표 값.

    start는 주가 창의 시작이고 end는 발표값의 마지막 날이다. min_days는 최근 3년의 거래일 수다.
    """
    digits = RATIO_DIGITS[metric]
    today, other_today = _finite(today), _finite(other_today)
    empty = {
        "value": None,
        "pctile": None,
        "median": None,
        "p05": None,
        "days": None,
        "dropped": None,
    }
    if today is None:
        return {"state": "missing", **empty, "short_reason": None}
    if today <= 0:
        if other_today is not None and other_today > 0:
            state = "loss" if metric == "per" else "no_book"
        else:
            state = "unpublished"
        return {"state": state, **empty, "short_reason": None}

    values = values.dropna().sort_index()
    window = values[(values.index >= pd.Timestamp(start)) & (values.index <= pd.Timestamp(end))]
    positive = window[window > 0]
    out = {
        "state": "ok",
        "value": _half_up(today, digits),
        "pctile": None,
        "median": None,
        "p05": None,
        "days": int(len(positive)),
        "dropped": int((window <= 0).sum()),
        "short_reason": None,
    }
    if price_short or len(positive) < min_days:
        out["state"] = "short"
        out["short_reason"] = "listing" if price_short else "days"
        return out
    out.update(
        {
            "pctile": percentile(positive, today),
            "median": _half_up(positive.median(), digits),
            "p05": _half_up(np.percentile(positive.to_numpy(), 5), digits),
        }
    )
    return out


# ---------------------------------------------------------------- 1년 변화를 이익과 PER로 나누기


def eps_resets(factor: pd.DataFrame, eps: pd.DataFrame) -> pd.DataFrame:
    """날짜 × 종목 → 그날 기준가는 바뀌었는데 주당 이익은 같은 비율로 고쳐지지 않았는지.

    factor는 수정주가 ÷ 종가다. KRX는 대개 분할·권리락 날 주당 이익도 같은 비율로 고치지만, 2016~2026년에 기준가가 1% 넘게
    바뀐 1,351번 가운데 205번은 그러지 않았다.
    """
    eps = eps.reindex(index=factor.index, columns=factor.columns)
    step = factor / factor.shift(1)
    with np.errstate(divide="ignore", invalid="ignore"):
        gap = np.log(step * eps / eps.shift(1)).abs()
    return (step - 1).abs().gt(SPLIT_FACTOR_STEP) & ~gap.le(SPLIT_RESET_GAP)


def split_sentence(price: float, eps: float, per: float) -> str:
    """나눈 결과 한 문장. 화면에 보이는 자릿수(0.1%)로 부호를 정한다."""
    price, eps, per = (_half_up(value * 100, 1) for value in (price, eps, per))
    if eps == 0:
        return (
            "주가도 이익도 거의 그대로입니다."
            if per == 0
            else "이익이 그대로라 주가 변화가 모두 PER 변화입니다."
        )
    if per == 0:
        return "주가가 이익만큼 움직였습니다."
    if price == 0:
        return f"이익이 {'늘었' if eps > 0 else '줄었'}지만 주가는 그대로입니다."
    if eps > 0:
        if per > 0:
            return "이익이 늘었고 주가는 그보다 더 올랐습니다."
        if price > 0:
            return "주가가 이익이 는 만큼은 오르지 않았습니다."
        return "이익은 늘었는데 주가는 내렸습니다."
    if per < 0:
        return "이익이 줄었고 주가는 그보다 더 내렸습니다."
    if price < 0:
        return "주가가 이익이 준 만큼은 내리지 않았습니다."
    return "이익은 줄었는데 주가는 올랐습니다."


def year_split(
    adj: pd.Series,
    factor: pd.Series,
    eps: pd.Series,
    per: pd.Series,
    pbr: pd.Series,
    resets: pd.Series,
    then,
    as_of,
) -> dict:
    """한 종목의 1년 전 대비를 주당 이익 변화와 PER 변화로 나눈다. 모두 날짜 → 값이다.

    then은 주가 줄이 1년 전으로 쓴 날(상장 1년 미만이면 None)이다. 주당 이익은 오늘 주식 수 단위로 맞춰(× factor) 견준다.
    PER 변화는 종가 ÷ 주당 이익으로 재고(발표 PER은 소수 둘째 자리에서 반올림돼 있다), 보이는 PER은 발표값이다.
    """
    out = {
        "state": "ok",
        "end": None,
        "base_date": then,
        "eps_chg": None,
        "per_chg": None,
        "per_now": None,
        "per_then": None,
        "sentence": None,
    }
    if then is None:
        return {**out, "state": "new"}
    ends = {"now": pd.Timestamp(as_of), "then": pd.Timestamp(then)}
    earned = {end: _finite(eps.get(day)) for end, day in ends.items()}
    absent = [end for end, value in earned.items() if value is None or value <= 0]
    if absent:
        lost = [
            end
            for end in absent
            if earned[end] is not None and (_finite(pbr.get(ends[end])) or 0) > 0
        ]
        named = lost or absent
        return {
            **out,
            "state": "loss" if lost else "unpublished",
            "end": "both" if len(named) == 2 else named[0],
        }
    close = {end: float(adj[day] / factor[day]) for end, day in ends.items()}
    paid = {end: close[end] / earned[end] for end in ends}
    if max(paid.values()) > SPLIT_PER_MAX or min(earned.values()) < SPLIT_EPS_MIN:
        return {**out, "state": "tiny"}
    if resets[(resets.index > ends["then"]) & (resets.index <= ends["now"])].any():
        return {**out, "state": "rebased"}
    price_chg = float(adj[ends["now"]] / adj[ends["then"]]) - 1
    per_chg = paid["now"] / paid["then"] - 1
    eps_chg = (1 + price_chg) / (1 + per_chg) - 1
    return {
        **out,
        "eps_chg": _half_up(eps_chg, 6),
        "per_chg": _half_up(per_chg, 6),
        "per_now": _half_up(_finite(per.get(ends["now"])), 1),
        "per_then": _half_up(_finite(per.get(ends["then"])), 1),
        "sentence": split_sentence(price_chg, eps_chg, per_chg),
    }


# ---------------------------------------------------------------- 외국인 지분율 (§5)


def without_spikes(values: pd.Series) -> pd.Series:
    """값이 있는 날만 남기고, 하루만 튀었다가 제자리로 돌아온 날을 뺀다. 마지막 날은 돌아왔는지 모르므로 둔다."""
    known = values.dropna()
    before, after = known.shift(1), known.shift(-1)
    spike = (
        (known - before).abs().gt(FOREIGN_SPIKE_PP)
        & (known - after).abs().gt(FOREIGN_SPIKE_PP)
        & (before - after).abs().lt(FOREIGN_BACK_PP)
    )
    return known[~spike]


def rebased_today(prices: pd.DataFrame, foreign_wide: pd.DataFrame, tickers) -> pd.Series:
    """종목 → 보유 표의 마지막 날이 분할·병합 첫날이고 지분율도 1%p 넘게 움직였는지.

    바로 앞 거래일과 견줘 기준가(수정주가 ÷ 종가)와 상장주식수(시총 ÷ 종가)가 둘 다 20% 넘게 바뀐 날이다. 권리락은
    기준가만, 새 주식 상장은 주식 수만 바뀐다.
    """
    days = foreign_wide.index[-2:]
    if len(days) < 2:
        return pd.Series(False, index=tickers)
    recent = prices[prices["date"].isin(days) & prices["close"].gt(0)]
    moved = (foreign_wide.loc[days[1]] - foreign_wide.loc[days[0]]).abs()
    out = moved.gt(FOREIGN_REBASE_PP)
    for field in ("adj_close", "mktcap"):
        per_won = _wide(recent.assign(ratio=recent[field] / recent["close"]), "ratio", tickers)
        per_won = per_won.reindex(days)
        change = np.log(per_won.iloc[1] / per_won.iloc[0]).abs()
        out &= change.gt(math.log(FOREIGN_REBASE_RATIO))
    return out


def foreign_stats(
    values: pd.Series, origin, as_of, price_days, have_days, short: bool, rebased: bool = False
) -> dict:
    """외국인 지분율 위치. values는 날짜 → KRX 발표 지분율(%), have_days는 보유 표를 받은 거래일 전부다(오름차순).

    기준일은 받은 마지막 날이다. 창(max(origin, as_of − 10년)부터)의 거래일을 하나라도 받지 못했으면 'collecting'이다 —
    일부 해만으로 '10년 중'이라 말하지 않는다. short는 주가 창이 표본 부족인지, rebased는 rebased_today의 답이다.
    1년 전 그날 쓸 값이 없으면 바로 앞 거래일까지만 물러난다.
    """
    out = dict.fromkeys(
        ("value", "pctile", "median", "p05", "days", "year_ago_date", "year_ago", "chg_1y")
    )
    if not len(have_days):
        return {"state": "awaiting", **out}
    end = have_days[-1]
    today = _finite(values.get(end))
    if today is None:
        return {"state": "missing", **out}
    if rebased:
        return {"state": "rebased", **out}
    out["value"] = _half_up(today, FOREIGN_DIGITS)
    values = without_spikes(values)

    target = end - pd.DateOffset(days=YEAR_AGO_DAYS)
    before = price_days[(price_days >= origin) & (price_days <= target)][-2:]
    before = before[before.isin(values.index)]
    if len(before):
        year_ago = float(values[before[-1]])
        change = _decimal(today, FOREIGN_DIGITS) - _decimal(year_ago, FOREIGN_DIGITS)
        out.update(
            year_ago_date=before[-1],
            year_ago=_half_up(year_ago, FOREIGN_DIGITS),
            chg_1y=float(change),
        )
    if short:
        return {"state": "short", **out}
    start = max(origin, as_of - pd.DateOffset(years=WINDOW_YEARS))
    needed = price_days[(price_days >= start) & (price_days <= end)]
    if not needed.isin(have_days).all():
        return {"state": "collecting", **out}
    window = values[(values.index >= start) & (values.index <= end)]
    out.update(
        pctile=percentile(window, today),
        median=_half_up(window.median(), FOREIGN_DIGITS),
        p05=_half_up(np.percentile(window.to_numpy(), 5), FOREIGN_DIGITS),
        days=int(len(window)),
    )
    return {"state": "ok", **out}


# ---------------------------------------------------------------- 문장 (결론형 제목)


_SINCE = {"listing": "상장", "spac_merger": "스팩 합병"}


def _price_clause(price: dict) -> str:
    words = percentile_words(price["pctile"])
    if price["basis"] == "ten_years":
        return f"주가는 10년 중 {words}"
    year = pd.Timestamp(price["origin"]).year
    return f"주가는 {year}년 {_SINCE[price['basis']]} 이후 {words}"


def _ratio_clause(metric: str, ratio: dict, basis: str) -> str:
    """'PER은 10년 중앙값 11.2배보다 낮은 하위 18%'. 비교는 화면에 보이는 반올림 값끼리 한다."""
    digits = RATIO_DIGITS[metric]
    name = RATIO_NAMES[metric]
    span = "10년" if basis == "ten_years" else f"{_SINCE[basis]} 이후"
    median = fixed(ratio["median"], digits)
    words = percentile_words(ratio["pctile"])
    if words == "중간":
        return f"{name}은 {span} 중앙값 {median}배 부근"
    gap = _decimal(ratio["value"], digits) - _decimal(ratio["median"], digits)
    relation = "보다 낮은" if gap < 0 else "보다 높은" if gap > 0 else " 부근인"
    return f"{name}은 {span} 중앙값 {median}배{relation} {words}"


def _ratio_reason(metric: str, ratio: dict) -> str:
    """위치를 내지 않는 PER·PBR의 이유(마침표 없는 한 문장)."""
    name = RATIO_NAMES[metric]
    state = ratio["state"]
    if state == "loss":
        return "적자라 PER은 없습니다"
    if state == "no_book":
        return "자본이 0 이하라 PBR은 없습니다"
    if state == "unpublished":
        return "KRX가 오늘 PER·PBR을 내지 않았습니다"
    if state == "missing":
        return "KRX가 이 종목의 PER·PBR을 내지 않습니다"
    return f"{name}이 있던 날이 3년치가 안 돼 {name} 위치는 내지 않습니다"


def position_sentence(kind: str, price: dict | None, per: dict | None, pbr: dict | None) -> str:
    """카드 결론 문장(서버 규칙).

    - 스팩·우선주: 위치를 내지 않는 이유.
    - 주가 표본 부족: 그 이유와 고점 대비·1년 전 대비.
    - 그 밖: 주가 위치 + PER 위치. PER이 없으면 PBR 위치와 PER이 없는 이유, 둘 다 없으면 주가 위치와 이유.
    """
    if kind == "spac":
        return "스팩은 합병 전까지 공모가 부근에 묶여 있어 위치를 내지 않습니다."
    if kind == "preferred":
        return "우선주라 위치를 내지 않습니다. 이 카드는 국내 보통주만 계산합니다."
    if price["short"]:
        since = _SINCE[price["basis"]]
        lead = "상장한 지" if price["basis"] == "listing" else f"{since} 뒤"
        head = f"{lead} 3년이 안 돼 10년 중 위치를 내지 않습니다."
        high = signed_pct(price["from_high"])
        at_high = high == f"{fixed(0, 1)}%"
        facts = [f"{since} 이후 고점과 같은 수준" if at_high else f"{since} 이후 고점 대비 {high}"]
        if price["chg_1y"] is not None:
            facts.append(f"1년 전 대비 {signed_pct(price['chg_1y'])}")
        return f"{head} {', '.join(facts)}입니다."

    clause = _price_clause(price)
    if per["state"] == "ok":
        return f"{clause}, {_ratio_clause('per', per, price['basis'])}입니다."
    if per["state"] == "short" and pbr["state"] == "short":
        reasons = ["PER·PBR이 있던 날이 3년치가 안 돼 두 위치는 내지 않습니다"]
    else:
        reasons = [_ratio_reason("per", per)]
        if pbr["state"] not in ("ok", "unpublished", "missing"):
            reasons.append(_ratio_reason("pbr", pbr))
    why = ". ".join(reasons)
    if pbr["state"] == "ok":
        return f"{clause}, {_ratio_clause('pbr', pbr, price['basis'])}입니다. {why}."
    return f"{clause}입니다. {why}."


# ---------------------------------------------------------------- 수급 열 (§3)


def flow_panels(flows: pd.DataFrame, sessions, tickers) -> dict:
    """flows_by_ticker long → {investor: (세션 × 종목) 순매수 패널}. 행이 없는 칸은 NaN이다(채우기는 flow_blocks가)."""
    sessions = _ns(sessions)
    sub = flows.loc[_ns(flows["date"]).isin(sessions)]
    sub = sub.assign(date=_ns(sub["date"]))
    columns = pd.Index(tickers, name="ticker")
    out = {}
    for investor in INVESTORS:
        wide = sub.pivot(index="date", columns="ticker", values=f"{investor}_net")
        out[investor] = wide.reindex(index=sessions, columns=columns).astype("float64")
    return out


def flow_blocks(panels: dict, cap: pd.DataFrame) -> dict:
    """{ticker: {observed, rows}} — rows는 투자자 3행 [d1, d5, d20, pct20, streak].

    panels·cap은 같은 축(최근 STREAK_SESSIONS 기록 세션 × 종목)이다. cap은 그날 시총(상장 전·결측은 NaN).
    """
    cap = cap.astype("float64")
    last_cap = cap.iloc[-1].where(cap.iloc[-1] > 0)
    # 시총이 처음 나온 날부터 상장으로 센다 — 상장 뒤 시총이 하루 빠져도 '상장 뒤 19거래일'이 되지 않게
    observed = cap.notna().cummax().iloc[-FLOW_WINDOWS["d20"] :].sum()
    numbers = {}
    for investor in INVESTORS:
        net = flows_brief.fill_untraded(panels[investor], cap)
        sums = {key: net.iloc[-n:].sum(min_count=1) for key, n in FLOW_WINDOWS.items()}
        numbers[investor] = {
            **sums,
            "pct20": sums["d20"] / last_cap,
            "streak": pd.Series(flows_brief.latest_streak(net), index=net.columns),
        }
    blocks = {}
    for ticker in cap.columns:
        rows = []
        for investor in INVESTORS:
            mine = numbers[investor]
            rows.append(
                {
                    "investor": investor,
                    "name": INVESTOR_NAMES[investor],
                    "d1": _won(mine["d1"][ticker]),
                    "d5": _won(mine["d5"][ticker]),
                    "d20": _won(mine["d20"][ticker]),
                    "pct20": _half_up(mine["pct20"][ticker], 6),
                    "streak": int(mine["streak"][ticker]),
                }
            )
        blocks[ticker] = {"observed": int(observed[ticker]), "rows": rows}
    return blocks


def format_change(won) -> str:
    """원 금액 → 문장 속 부호 있는 금액. 화면 fmtKrwChange(lib/money.mjs)와 글자까지 같다.

    작은 금액이 '0억'으로 사라지지 않게 크기에 맞춰 단위를 고른다(설계 층 2 §2): 조 한 자리(1조부터), 억 정수(100억부터),
    억 한 자리(1억부터), 만 정수(100만부터), 그 아래는 원. 반올림해 0원이면 '0원'이다. 각 단계는 아래 단계가 보일
    반올림으로 고른다(99.96억은 '100억').
    """
    value = float(won)
    size = abs(value)
    eok = math.floor(size / 1e8 + 0.5)
    tenths = math.floor(size / 1e7 + 0.5) / 10
    man = math.floor(size / 1e4 + 0.5)
    if eok >= 10_000:
        text = f"{math.floor(size / 1e11 + 0.5) / 10:,.1f}조"
    elif tenths >= 100:
        text = f"{eok:,}억"
    elif tenths >= 1:
        text = f"{tenths:,.1f}억"
    elif man >= 100:
        text = f"{man:,}만"
    elif math.floor(size + 0.5) >= 1:
        text = f"{math.floor(size + 0.5):,}원"
    else:
        return "0원"
    return f"{'+' if value > 0 else '−'}{text}"


def flows_sentence(rows: list, observed: int) -> str | None:
    """수급 결론 문장 — 20일 최대 순매수·순매도 주체(금액과 시총 대비), 3세션 이상 가장 긴 연속.

    20일 합이 모두 없으면(기록 전) None. 금액은 format_change(화면 fmtKrwChange와 같은 글자)로 쓴다.
    """
    known = [row for row in rows if row["d20"] is not None]
    if not known:
        return None
    span = "최근 20거래일" if observed >= FLOW_WINDOWS["d20"] else f"상장 뒤 {observed}거래일"

    def part(row: dict, word: str) -> str:
        subject = f"{row['name']}{flows_brief._josa(row['name'], '이', '가')}"
        share = ""
        if row["pct20"] is not None:
            digits = fixed(row["pct20"] * 100, 2)
            share = "(시총의 0.01% 미만)" if Decimal(digits) == 0 else f"(시총의 {digits}%)"
        return f"{subject} {format_change(row['d20'])}{share} {word}"

    buyer = max(known, key=lambda row: row["d20"])
    seller = min(known, key=lambda row: row["d20"])
    parts = []
    # 원 단위 합이라 0이 아니면 '0원'으로 사라지지 않지만, 그래도 0원이면 순매수·순매도로 부르지 않는다
    if buyer["d20"] > 0 and format_change(buyer["d20"]) != "0원":
        parts.append(part(buyer, "순매수"))
    if seller["d20"] < 0 and format_change(seller["d20"]) != "0원":
        parts.append(part(seller, "순매도"))
    if parts:
        text = f"{span} {', '.join(parts)}했습니다."
    else:
        text = f"{span} 세 주체 모두 순매수가 0원입니다."

    longest = max(rows, key=lambda row: abs(row["streak"]))
    if abs(longest["streak"]) >= STREAK_MIN:
        word = "순매수" if longest["streak"] > 0 else "순매도"
        topic = f"{longest['name']}{flows_brief._josa(longest['name'], '은', '는')}"
        text += f" {topic} {abs(longest['streak'])}거래일째 {word} 중입니다."
    return text


# ---------------------------------------------------------------- 전체


def _wide(frame: pd.DataFrame, value: str, tickers) -> pd.DataFrame:
    wide = frame.pivot(index="date", columns="ticker", values=value).sort_index()
    return wide.reindex(columns=pd.Index(tickers, name="ticker")).astype("float64")


def build_rows(
    prices: pd.DataFrame,
    fundamentals: pd.DataFrame,
    flows: pd.DataFrame,
    sectors: pd.DataFrame,
    names: dict,
    foreign: pd.DataFrame | None,
    eps: pd.DataFrame,
) -> pd.DataFrame:
    """[ticker, as_of, calculation_version, report_json, common_json] — 티커 오름차순, 기준일에 시세가 있는 종목마다 한 행.

    - prices: krx_prices long [date, ticker, market, close, adj_close, mktcap]. as_of − 10년 이전부터 as_of까지(빌더 몫).
    - fundamentals: krx_fundamental long [date, ticker, per, pbr], 같은 기간.
    - flows: flows_by_ticker [ticker, date, frgn_net, inst_net, indiv_net](최근 3년).
    - sectors: 업종 스냅샷 [date, ticker, name] 전체(스팩 이력).
    - names: ticker → 오늘 이름(기준일 종목 마스터, 없으면 최신 업종 스냅샷).
    - foreign: krx_foreign long [date, ticker, foreign_pct], 시세와 같은 기간. 아직 모으지 않았으면 None.
    - eps: krx_fundamental long [date, ticker, eps](KRX가 PER에 쓰는 주당 이익, 원), 1년 전 비교일부터 as_of까지.

    report_json은 종목마다 다르고, common_json(기준일·데이터 상태·커버리지·방법 각주)은 모든 행이 같다. API가 둘을 합친다.
    """
    prices = prices.assign(date=_ns(prices["date"]))
    as_of = prices["date"].max()
    today = prices[prices["date"] == as_of].set_index("ticker").sort_index()
    tickers = today.index.astype(str).tolist()
    price_dates = pd.DatetimeIndex(np.sort(prices["date"].unique()))
    min_days = int((price_dates > as_of - pd.DateOffset(years=MIN_YEARS)).sum())

    adj = _wide(prices, "adj_close", tickers)
    first_day = {ticker: own_history_start(adj[ticker].dropna().index) for ticker in tickers}

    fundamentals = fundamentals.assign(date=_ns(fundamentals["date"]))
    fund_as_of = fundamentals["date"].max() if not fundamentals.empty else None
    ratio_wide = {metric: _wide(fundamentals, metric, tickers) for metric in RATIOS}
    ratio_today = {
        metric: (
            ratio_wide[metric].loc[fund_as_of]
            if fund_as_of is not None
            else pd.Series(np.nan, index=tickers)
        )
        for metric in RATIOS
    }

    if foreign is None:
        foreign = pd.DataFrame({"date": pd.DatetimeIndex([]), "ticker": [], "foreign_pct": []})
    foreign = foreign.assign(date=_ns(foreign["date"]))
    foreign_wide = _wide(foreign[foreign["date"] <= as_of], "foreign_pct", tickers)
    foreign_days = pd.DatetimeIndex(foreign_wide.index)
    rebased = rebased_today(prices, foreign_wide, tickers)

    eps = eps.assign(date=_ns(eps["date"]))
    eps_wide = _wide(eps[eps["date"] <= as_of], "eps", tickers).astype(float)
    eps_ready = as_of in eps_wide.index
    recent = prices[prices["date"] >= eps["date"].min()]
    factor_wide = _wide(
        recent.assign(factor=recent["adj_close"] / recent["close"]), "factor", tickers
    )
    resets = eps_resets(factor_wide, eps_wide)

    flow_sessions = pd.DatetimeIndex(np.sort(_ns(flows["date"]).unique()))
    if flow_sessions.empty:
        raise ValueError("flows_by_ticker에 수급 기록이 없다")
    axis = flow_sessions[-STREAK_SESSIONS:]
    cap = _wide(prices[prices["date"] >= axis[0]], "mktcap", tickers).reindex(axis)
    blocks = flow_blocks(flow_panels(flows, axis, tickers), cap)
    span20 = axis[-FLOW_WINDOWS["d20"] :]
    flows_missing = price_dates[(price_dates >= span20[0]) & (price_dates <= axis[-1])].difference(
        flow_sessions
    )

    merged_from = spac_ends(sectors, names, as_of)

    counts = {
        "listed": len(tickers),
        **{kind: 0 for kind in KINDS},
        "short": 0,
        **{basis: 0 for basis in BASES},
        **{metric: {state: 0 for state in RATIO_STATES} for metric in RATIOS},
        "foreign": {state: 0 for state in FOREIGN_STATES},
        "split": {state: 0 for state in SPLIT_STATES},
    }
    rows = []
    for ticker in tickers:
        name = names.get(ticker) or ticker
        kind = kind_of(ticker, name)
        counts[kind] += 1
        price = per = pbr = holding = split = None
        if kind == "common":
            origin = first_day[ticker]
            merged = ticker in merged_from and merged_from[ticker] > origin
            if merged:
                origin = merged_from[ticker]
            price = price_stats(adj[ticker], today.at[ticker, "close"], origin, as_of, merged)
            counts["short"] += price["short"]
            counts[price["basis"]] += 1
            start = max(pd.Timestamp(origin), as_of - pd.DateOffset(years=WINDOW_YEARS))
            ratios = {}
            for metric in RATIOS:
                other = "pbr" if metric == "per" else "per"
                ratios[metric] = ratio_stats(
                    metric,
                    ratio_wide[metric][ticker],
                    ratio_today[metric].get(ticker),
                    ratio_today[other].get(ticker),
                    start,
                    fund_as_of if fund_as_of is not None else as_of,
                    min_days,
                    price["short"],
                )
                counts[metric][ratios[metric]["state"]] += 1
            per, pbr = ratios["per"], ratios["pbr"]
            holding = foreign_stats(
                foreign_wide[ticker],
                pd.Timestamp(origin),
                as_of,
                price_dates,
                foreign_days,
                price["short"],
                bool(rebased[ticker]),
            )
            counts["foreign"][holding["state"]] += 1
            split = year_split(
                adj[ticker],
                factor_wide[ticker],
                eps_wide[ticker],
                ratio_wide["per"][ticker],
                ratio_wide["pbr"][ticker],
                resets[ticker],
                price["year_ago_date"],
                as_of,
            )
            if not eps_ready and split["state"] != "new":
                split = {**split, "state": "awaiting", "end": None}
            counts["split"][split["state"]] += 1
        block = blocks[ticker]
        flows_block = {
            "as_of": axis[-1],
            **block,
            "sentence": flows_sentence(block["rows"], block["observed"]),
        }
        report = {
            "ticker": ticker,
            "name": name,
            "market": today.at[ticker, "market"],
            "kind": kind,
            "tag": KIND_TAGS[kind],
            "status": "ok" if kind == "common" else "excluded",
            "sentence": position_sentence(kind, price, per, pbr),
            "price": price,
            "split": split,
            "per": per,
            "pbr": pbr,
            "foreign": holding,
            "flows": flows_block,
        }
        rows.append({"ticker": ticker, "report_json": _dumps(report)})

    common = {
        "as_of": as_of,
        "calculation_version": CALCULATION_VERSION,
        "data_state": {
            "status": "confirmed",
            "source": SOURCE,
            "cadence": CADENCE,
            "fundamental_as_of": fund_as_of,
            "foreign_as_of": foreign_days[-1] if len(foreign_days) else None,
            "flows_as_of": axis[-1],
            "flows_source": flows_brief.SOURCE,
        },
        "flows_missing": list(flows_missing),
        "coverage": counts,
        "method": {"notes": list(METHOD_NOTES)},
    }
    out = pd.DataFrame(rows)
    out.insert(1, "as_of", _iso(as_of))
    out.insert(2, "calculation_version", CALCULATION_VERSION)
    out["common_json"] = _dumps(common)
    return out.sort_values("ticker").reset_index(drop=True)


def merge(report_json: str, common_json: str) -> dict:
    """API가 돌려줄 한 종목의 답 — 공통 부분 위에 종목 부분을 얹는다."""
    return {**json.loads(common_json), **json.loads(report_json)}
