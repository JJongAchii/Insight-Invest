"""KR 투자자 수급 브리프 — /insight 투자자 수급 카드의 계산.

스펙: docs/superpowers/specs/2026-12-10-insight-flows-eight-devices-design.md §4·§5.
scripts/build_insights.py의 build_flows_brief가 레이크를 읽어 이 모듈의 순수 함수에 넘기고, 결과는 투자자 3 ×
시장 2 = 6행의 insight/flows_brief.parquet(brief_json)로 나간다. API는 그 한 행을 투영만 한다.

창 규칙: 모든 창(5일·20일 합, 국면, 연속 일수, 20년 위치, 20일 추이)은 레이크 krx_flows에 실제로 있는 날짜,
곧 관측된 수급 세션 위에서 센다. 가격 거래일로 창을 만들지 않고, 빠진 날을 0으로 채우지 않는다.
2026-09-14 시간외 거래(16:00–20:00)가 생긴 뒤 quant-data는 15:40 정규장 스냅샷에서만 종목별 수급을 저장한다.
그 스냅샷이 없는 날(2026-10-13·10-14·11-19)은 정규장 값을 구할 수 없어 레이크가 비워 둔다. 설계대로다
(quant-data docs/requests/2026-10-13-krx-regular-session.md). 그런 날은
data_state.sessions_1y.missing으로만 드러낸다.

기록된 세션에 한 종목·투자자의 행이 없는 날도 0으로 채우지 않는다. 거래정지 종목이 그렇고,
2026-09-14부터는 그날 매수·매도가 모두 0인 종목·투자자 행도 스냅샷에 없다(그 전에는 0으로 실렸다. 기관에서
가장 많다). 연속 일수는 거기서 끊기고(0이어도 끊기므로 결과가 같다), 20일 추이에는 null이 들어가고, 20년
위치는 20세션이 다 찬 창만 센다. 종목의 5일·20일 합은 기록된 날만 더한다.

null이 되는 경우(화면은 '—'):
- regime.direction·start·sessions: 국면이 한 번도 확정되지 않았을 때(5일 합이 같은 부호로 3세션 이어진 적이
  없을 때. 수급 이력이 7세션 미만이면 그렇다). 이때 첫 문장은 내지 않는다.
- regime.pending_flip: 전환 대기가 없을 때. regime.history의 분포 값: 끝난 국면이 없을 때.
- regime.survival.p: 같은 방향으로 오늘 이상 지속한 끝난 국면이 20개 미만일 때. n은 그대로 낸다.
- sums.d5·d20.value: 최근 5·20세션에 그 시장·투자자 수급이 빈 세션이 있을 때(이력이 그보다 짧을 때 포함).
- sums.*.ratio·pctile: value가 null이거나, 같은 창의 3주체 매수대금 합이 없거나 0일 때.
- sums.*.vs_typical: ratio가 null이거나, 직전 250세션 정규화 합에 빈 값이 있거나, 그 중앙값이 0일 때.
- sectors.counter: 반대 방향으로 움직인 업종이 없을 때. lead가 비면 둘째 문장을 내지 않는다.
- stocks.cap_share: 최신 가격 스냅샷에 그 시장 시총이 없거나 0일 때.
- stocks.rows[].d5·d20: 최근 5·20세션에 그 종목·투자자 행이 하나도 없을 때.
- stocks.rows[].pctile20: 오늘 20세션 창에 빈 날이 있거나, 오늘 시총이 없거나, 오늘 스팩이거나, 다 찬 창이
  250개 미만일 때.
- stocks.rows[].spark의 점: 그 세션에 행이 없을 때. cumulative_1y의 점: 그 시장 수급이 빈 세션일 때.
"""

import json
import math

import numpy as np
import pandas as pd

CALCULATION_VERSION = "kr_flows_brief_v1"

INVESTORS = ("frgn", "inst", "indiv")
MARKETS = ("KOSPI", "KOSDAQ")
INVESTOR_NAMES = {"frgn": "외국인", "inst": "기관", "indiv": "개인"}
MARKET_NAMES = {"KOSPI": "코스피", "KOSDAQ": "코스닥"}
DIRECTIONS = {1: "buy", -1: "sell"}
DIRECTION_WORDS = {1: "순매수", -1: "순매도"}

REGIME_WINDOW = 5  # 국면은 5거래일 순매수 합의 부호로 판정한다
REGIME_CONFIRM = 3  # 같은 부호가 3거래일 이어지면 그 방향 국면으로 바뀐다
SURVIVAL_EXTRA = 3  # '국면이 3거래일 더 갈 확률'
MIN_SAMPLE = 20  # 조건부 확률을 내는 최소 표본(끝난 국면 수). 미만이면 p=null
SUM_WINDOWS = {"d5": 5, "d20": 20}
TYPICAL_SESSIONS = 250  # '평소' = 직전 250거래일 |정규화 합|의 중앙값
SECTOR_SESSIONS = 5
SECTOR_LEAD = 3
STREAK_MIN = 3
STREAK_SESSIONS = 260  # 연속 일수 탐색 창 — build_flows_signals와 같다(그 이상은 260에서 포화)
STOCK_UNIVERSE = 300
STOCK_HISTORY_MIN = 250  # 20년 위치를 내는 최소 이력(다 찬 20세션 창 수)
SPARK_SESSIONS = 20
SOURCE = "KRX 투자자별 거래실적"
CADENCE = "매일 21시"
SPAC_MARK = "스팩"
_LEFT_DAYS = {1: "하루", 2: "이틀"}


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


def _won(value):
    """원 금액 → 정수. 결측은 None (반올림·단위 환산은 화면 몫)."""
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return int(round(value)) if math.isfinite(value) else None


def _clean(value):
    """JSON으로 내보낼 트리 — numpy 값을 파이썬 값으로, NaN을 None으로."""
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
        return pd.Timestamp(value).strftime("%Y-%m-%d")
    return value


def _is_spac(names: pd.Series) -> pd.Series:
    """종목명에 '스팩'이 들어가면 True. 결측·문자열이 아닌 값은 False이고 index는 그대로다.

    TODO(signal-hygiene): module/kr_universe.is_spac가 main에 들어오면 그것으로 바꾼다.
    """
    return names.astype(str).str.contains(SPAC_MARK, regex=False, na=False).astype(bool)


def _spac_history(sectors: pd.DataFrame, index: pd.Index, columns: pd.Index) -> pd.DataFrame:
    """일자×종목 '그날 스팩이었나' 패널 — 과거 날짜는 그 시점 이름으로 판정한다.

    스팩은 합병하면 같은 티커로 사명만 바뀐다. 업종표([date, ticker, name] 스냅샷)를 피벗해 index·columns에
    맞추고 앞값으로 채운다. 첫 스냅샷 전 날짜와 스냅샷에 없는 종목은 False다.
    TODO(signal-hygiene): module/kr_universe.spac_panel이 main에 들어오면 그것으로 바꾼다(같은 규칙).
    """
    if sectors.empty:
        return pd.DataFrame(False, index=index, columns=columns)
    flags = sectors[["date", "ticker"]].assign(
        date=_ns(sectors["date"]), is_spac=_is_spac(sectors["name"]).astype("float64")
    )
    return (
        flags.pivot_table(index="date", columns="ticker", values="is_spac", aggfunc="last")
        .reindex(index=index, columns=columns)
        .ffill()
        .fillna(0.0)
        .astype(bool)
    )


def _names_for(tickers, names: dict) -> pd.Series:
    """ticker → 오늘 이름. names에 없으면 티커 그대로다(build_flows_signals와 같다)."""
    index = pd.Index(tickers)
    own = pd.Series(index, index=index)
    return own.map(names).fillna(own)


# ---------------------------------------------------------------- 시장 단위 (국면·합계·누적)


def market_daily(flows: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """시장 × 투자자 일별 순매수 합과 정규화 분모. flows_summary와 같은 원천을 같은 방식으로 합한다.

    반환 (net, denom). net은 date × (market, investor) 순매수 합(원)이고, denom은 date × market의 같은 날
    3주체(외국인·기관·개인) 매수대금 합이다. 세 주체가 다 있는 날만 분모가 있다. 수급이 없는 날은 행이 없다.
    """
    grouped = flows.groupby(["date", "market", "investor"], sort=True)[
        ["net_value", "buy_value"]
    ].sum()
    columns = pd.MultiIndex.from_product([MARKETS, INVESTORS], names=["market", "investor"])
    net = grouped["net_value"].unstack(["market", "investor"]).reindex(columns=columns)
    buy = grouped["buy_value"].unstack(["market", "investor"]).reindex(columns=columns)
    denom = pd.DataFrame(
        {market: buy[market].sum(axis=1, min_count=len(INVESTORS)) for market in MARKETS}
    )
    net.index = denom.index = _ns(net.index)
    return net, denom


def _window_signs(net: pd.Series) -> np.ndarray:
    """5거래일 순매수 합의 부호(+1/−1). 창이 덜 찼거나 합이 0이면 0."""
    total = net.astype("float64").rolling(REGIME_WINDOW, min_periods=REGIME_WINDOW).sum()
    return np.nan_to_num(np.sign(total.to_numpy()), nan=0.0).astype(int)


def _periods_from_signs(signs: np.ndarray, index: pd.Index) -> pd.DataFrame:
    starts, directions = [], []
    current = run_sign = run_len = 0
    for i, sign in enumerate(signs):
        if sign == 0:
            run_sign = run_len = 0
            continue
        run_len = run_len + 1 if sign == run_sign else 1
        run_sign = sign
        if run_len >= REGIME_CONFIRM and sign != current:
            current = sign
            starts.append(i - REGIME_CONFIRM + 1)
            directions.append(int(sign))
    ends = starts[1:] + [len(signs)]
    return pd.DataFrame(
        {
            "direction": pd.Series(directions, dtype="int64"),
            "start": pd.Series([index[i] for i in starts], dtype="datetime64[ns]"),
            "sessions": pd.Series([end - start for start, end in zip(starts, ends)], dtype="int64"),
            "completed": pd.Series([i < len(starts) - 1 for i in range(len(starts))], dtype=bool),
        }
    )


def regime_periods(net: pd.Series) -> pd.DataFrame:
    """일별 순매수(관측 세션 순) → 국면 구간표 [direction(+1/−1), start, sessions, completed].

    - 5거래일 합의 부호가 같은 방향으로 3거래일 이어지면 그 방향의 국면으로 바뀐다. 시작일은 그 3일 중 첫날이다.
    - 지속(sessions)은 시작일부터 다음 국면 시작일 전날까지의 거래일 수다. 진행 중인 마지막 국면은 오늘까지다
      (양 끝 포함). 국면은 바뀔 때만 생기므로 방향이 번갈아 나온다.
    - 창이 덜 찼거나 합이 0인 날은 어느 쪽 연속도 잇지 않는다.
    """
    return _periods_from_signs(_window_signs(net), _ns(net.index))


def _pending_flip(signs: np.ndarray, direction: int):
    """현재 국면과 반대 부호의 5일 합이 1~2일 이어지는 중이면 전환 대기를 낸다."""
    days = 0
    for sign in signs[::-1]:
        if sign != -direction:
            break
        days += 1
    if 0 < days < REGIME_CONFIRM:
        return {"direction": DIRECTIONS[-direction], "days": days, "needed": REGIME_CONFIRM}
    return None


def duration_history(periods: pd.DataFrame) -> dict:
    """2006년 이후 끝난 국면(두 방향 모두)의 지속 분포와 오늘 지속의 백분위.

    pctile은 끝난 국면 가운데 지속이 오늘 이하인 비율(0~100)이다. 진행 중인 국면은 분포에 넣지 않는다.
    """
    done = periods.loc[periods["completed"], "sessions"].to_numpy(dtype="float64")
    if periods.empty or not len(done):
        empty = dict.fromkeys(("median", "p75", "p90", "max", "pctile"))
        return {"n": int(len(done)), **empty}
    today = float(periods["sessions"].iloc[-1])
    return {
        "n": int(len(done)),
        "median": _round(np.median(done), 1),
        "p75": _round(np.percentile(done, 75), 1),
        "p90": _round(np.percentile(done, 90), 1),
        "max": int(done.max()),
        "pctile": _round(100 * np.mean(done <= today), 1),
    }


def survival(periods: pd.DataFrame, extra: int = SURVIVAL_EXTRA) -> dict:
    """'국면이 extra거래일 더 갈 확률' — 같은 방향으로 지속이 오늘 이상이었던 끝난 국면 가운데 지속이
    오늘+extra 이상인 비율. 그런 국면이 MIN_SAMPLE개 미만이면 p는 null('표본 부족')이고 n은 그대로 낸다.
    """
    if periods.empty:
        return {"extra": extra, "p": None, "n": 0}
    current = periods.iloc[-1]
    same = periods[periods["completed"] & periods["direction"].eq(current["direction"])]
    eligible = same.loc[same["sessions"] >= current["sessions"], "sessions"]
    n = int(len(eligible))
    p = float((eligible >= current["sessions"] + extra).mean()) if n >= MIN_SAMPLE else None
    return {"extra": extra, "p": _round(p, 3), "n": n}


def regime_block(net: pd.Series) -> dict:
    """§5.2 regime — 현재 국면, 전환 대기, 지속의 과거 분포, 조건부 확률."""
    signs = _window_signs(net)
    periods = _periods_from_signs(signs, _ns(net.index))
    if periods.empty:
        return {
            **dict.fromkeys(("direction", "start", "sessions", "pending_flip")),
            "history": duration_history(periods),
            "survival": survival(periods),
        }
    current = periods.iloc[-1]
    direction = int(current["direction"])
    return {
        "direction": DIRECTIONS[direction],
        "start": pd.Timestamp(current["start"]).strftime("%Y-%m-%d"),
        "sessions": int(current["sessions"]),
        "pending_flip": _pending_flip(signs, direction),
        "history": duration_history(periods),
        "survival": survival(periods),
    }


def window_sums(net: pd.Series, denom: pd.Series) -> dict:
    """§5.2 sums — 5일·20일 순매수 합과 그 기준값.

    - value: 최근 n세션 순매수 합(원)
    - ratio: 같은 n세션의 순매수 합 ÷ 같은 날들의 3주체 매수대금 합(정규화 합)
    - pctile: 2006년 이후 같은 시장·투자자의 정규화 n일 합 분포에서 오늘 값 이하인 비율(부호 포함, 0~100)
    - vs_typical: |오늘 정규화 합| ÷ 직전 250세션 |정규화 합|의 중앙값('평소의 몇 배')

    원화 금액으로 백분위를 재지 않는다. 2026년 거래대금이 2025년의 약 세 배라 최근 값이 모두 역대급으로 나온다.
    """
    net = net.astype("float64")
    denom = denom.astype("float64").reindex(net.index)
    out = {}
    for key, window in SUM_WINDOWS.items():
        total = net.rolling(window, min_periods=window).sum()
        ratio = total / denom.rolling(window, min_periods=window).sum()
        ratio = ratio.where(np.isfinite(ratio))
        today = float(ratio.iloc[-1]) if len(ratio) else math.nan
        history = ratio.dropna()
        prior = ratio.iloc[-(TYPICAL_SESSIONS + 1) : -1].abs().dropna()
        typical = float(prior.median()) if len(prior) == TYPICAL_SESSIONS else math.nan
        known = math.isfinite(today)
        out[key] = {
            "value": _won(total.iloc[-1]) if len(total) else None,
            "ratio": _round(today, 6),
            "pctile": _round(100 * (history <= today).mean(), 1) if known else None,
            "vs_typical": _round(abs(today) / typical, 2) if known and typical > 0 else None,
        }
    return out


def one_year_start(sessions: pd.Index, as_of: pd.Timestamp) -> pd.Timestamp:
    """1년 창의 시작 세션 — as_of 1년 전 그날, 그날 수급이 없으면 그 전 마지막 세션(그것도 없으면 첫 세션).

    누적 차트(cumulative_1y)와 수집 상태(sessions_1y)가 같은 창을 쓴다. 그래서 차트의 점 수가 collected와 같다.
    """
    before = sessions[sessions <= as_of - pd.DateOffset(years=1)]
    return before[-1] if len(before) else sessions[0]


def cumulative_1y(net: pd.DataFrame, investor: str, as_of: pd.Timestamp) -> list:
    """그 투자자의 코스피·코스닥 1년 누적 순매수(원). 시장 선택과 무관하게 두 선을 함께 낸다.

    시작점은 as_of 1년 전 그날(없으면 그 전 마지막 세션)이고 값은 0이다. 누적은 그다음 세션부터 더한다.
    수급이 없는 날은 점이 없다.
    """
    series = pd.DataFrame({market: net[(market, investor)] for market in MARKETS})
    start = one_year_start(series.index, as_of)
    window = series.loc[start:as_of]
    cumulative = window.cumsum() - window.iloc[0]
    return [
        {"date": day.strftime("%Y-%m-%d"), **{m: _won(cumulative.at[day, m]) for m in MARKETS}}
        for day in cumulative.index
    ]


def sessions_1y(price_dates, sessions, as_of: pd.Timestamp) -> dict:
    """최근 1년 수집 상태. 기대 거래일은 누적 차트와 같은 창(one_year_start부터 as_of까지)의 KRX 가격 거래일이고,
    missing은 그중 수급이 없는 날이다(정규장 스냅샷이 없는 날은 quant-data가 수급을 저장하지 않는다).
    collected는 누적 차트의 점 수와 같다."""
    sessions = _ns(pd.Index(sessions)).unique().sort_values()
    prices = _ns(pd.Index(price_dates).unique()).sort_values()
    expected = prices[(prices >= one_year_start(sessions, as_of)) & (prices <= as_of)]
    missing = expected.difference(sessions)
    return {
        "expected": int(len(expected)),
        "collected": int(len(expected) - len(missing)),
        "missing": [day.strftime("%Y-%m-%d") for day in missing],
    }


# ---------------------------------------------------------------- 종목 단위 (업종·연속·표)


def latest_streak(net: pd.DataFrame) -> np.ndarray:
    """일자×종목 순매수 → 마지막 날과 같은 부호가 이어진 일수(+매수 연속, −매도 연속).

    build_flows_signals와 브리프가 함께 쓴다. 행이 없는 날(NaN)은 연속을 끊고, 마지막 날이 NaN이거나 0이면
    0이다. 창 길이에서 포화한다.
    """
    sign = np.sign(net.to_numpy(dtype="float64"))  # NaN 보존
    last_sign = sign[-1]
    match = sign == last_sign[None, :]  # NaN 비교 → False (streak 단절)
    streak_len = np.cumprod(match[::-1], axis=0).sum(axis=0)
    return streak_len * np.nan_to_num(last_sign)


def sector_sums(flows5: pd.DataFrame, classification: pd.DataFrame, market: str) -> pd.Series:
    """한 투자자의 최근 5세션 종목별 순매수를 최신 KRX 업종으로 합한다.

    같은 업종 이름이 두 시장에 있으므로 그 시장 안에서만 합한다 — 수급 행의 시장과 분류의 시장이 모두
    market인 종목만 센다. 분류에 없는 종목(최신 분류 뒤 상장)은 빠진다.
    flows5는 [ticker, market, net_value], classification은 최신 분류 [ticker, market, sector]다.
    """
    by_ticker = flows5.loc[flows5["market"] == market].groupby("ticker")["net_value"].sum()
    sector_of = classification.loc[classification["market"] == market].set_index("ticker")["sector"]
    return by_ticker.groupby(sector_of.reindex(by_ticker.index)).sum()


def sector_leaders(sums: pd.Series, direction: int) -> dict:
    """direction 쪽으로 가장 큰 업종 3개(lead)와 반대쪽으로 가장 큰 업종 1개(counter)."""
    signed = (sums * direction).sort_index()
    lead = signed[signed > 0].sort_values(ascending=False, kind="stable").head(SECTOR_LEAD)
    counter = signed[signed < 0].sort_values(kind="stable").head(1)
    return {
        "lead": [{"sector": sector, "d5": _won(sums[sector])} for sector in lead.index],
        "counter": (
            {"sector": counter.index[0], "d5": _won(sums[counter.index[0]])}
            if len(counter)
            else None
        ),
    }


def streak_counts(
    streak: pd.Series, snapshot: pd.DataFrame, names: dict, market: str, floor: float
) -> dict:
    """연속 3거래일 이상 순매수·순매도한 종목 수와 모집단 수.

    모집단은 그 시장의 시총 floor 이상 종목에서 스팩을 뺀 것이다(오늘 이름으로 판정). 수급 행이 없는 종목은
    연속 0일로 센다.
    """
    snap = snapshot[(snapshot["market"] == market) & (snapshot["mktcap"] >= floor)]
    snap = snap[~_is_spac(_names_for(snap.index, names)).to_numpy()]
    days = streak.reindex(snap.index).fillna(0)
    return {
        "buy_3plus": int((days >= STREAK_MIN).sum()),
        "sell_3plus": int((days <= -STREAK_MIN).sum()),
        "universe": int(len(snap)),
    }


def stock_universes(snapshot: pd.DataFrame, names: dict, size: int = STOCK_UNIVERSE) -> dict:
    """시장별 종목 표 모집단 — 보통주(티커 끝자리 '0')이고 스팩이 아닌 종목 가운데 시총 상위 size종목.

    snapshot은 최신 가격 스냅샷(index=ticker, market·mktcap), names는 ticker → 오늘 이름이다.
    반환 {market: DataFrame[name, mktcap](index=ticker, 시총 내림차순)}.
    """
    snap = snapshot.loc[snapshot["mktcap"].gt(0), ["market", "mktcap"]].copy()
    snap["name"] = _names_for(snap.index, names)
    common = np.asarray(snap.index.astype(str).str.endswith("0"), dtype=bool)
    snap = snap[common & ~_is_spac(snap["name"]).to_numpy()]
    out = {}
    for market in MARKETS:
        mine = snap[snap["market"] == market]
        order = np.lexsort((mine.index.to_numpy(dtype=str), -mine["mktcap"].to_numpy(dtype=float)))
        out[market] = mine.iloc[order[:size]][["name", "mktcap"]]
    return out


def fill_untraded(panel: pd.DataFrame, cap: pd.DataFrame) -> pd.DataFrame:
    """수급이 기록된 세션 안에서 행이 없는 종목-일을 0으로 채운다 — 그 주체가 그 종목을 거래하지 않은 날이다.

    2026-09-14부터 정규장 스냅샷은 매수·매도가 모두 0인 종목·투자자 행을 싣지 않는다(기관은 하루 약 400행).
    quant-data quality/krx.py `_flow_coverage`의 규약(미등장 = 그 주체가 거래하지 않음 = 순매수 0)과 같다.
    그 종목에 시총이 없는 날(상장 전·폐지 뒤)은 비워 둔다. 수급 자체가 빠진 거래일(2026-10-13 등)은 세션 축에
    없으므로 여기서 채워지지 않는다. panel·cap은 같은 축(세션 × 종목)이다.
    """
    return panel.where(panel.notna() | cap.isna(), 0.0)


def stock_rows(
    net: pd.DataFrame, mktcap: pd.DataFrame, spac: pd.DataFrame, streak: pd.Series, names: dict
) -> list:
    """종목 표 행. 입력은 같은 축(관측 세션 × 종목)의 순매수·그날 시총·그날 스팩 여부다.

    - d5·d20: 최근 5·20세션 순매수 합(원). 그 창에 값이 하나도 없으면(상장 전) null
    - streak: 연속 일수(부호 = 방향)
    - pctile20: 그 종목의 (20세션 순매수 합 ÷ 그날 시총) 이력에서 오늘 값 이하인 비율(0~100). 20세션이 다 찬
      창만 세고, 스팩이던 날(그 시점 이름)은 이력에서 뺀다. 이력이 250개 미만이거나 오늘 창이 덜 찼으면 null
    - spark: 최근 20세션 일별 순매수(원). 시총이 없는 날(상장 전)은 null

    net은 fill_untraded()를 거친 값이다 — 수급이 기록된 날 행이 없으면 이미 0이다.

    5일 순매수 오름차순(가장 많이 판 종목부터)으로 낸다.
    """
    d5 = net.iloc[-SUM_WINDOWS["d5"] :].sum(min_count=1)
    d20 = net.iloc[-SUM_WINDOWS["d20"] :].sum(min_count=1)
    window = SUM_WINDOWS["d20"]
    intensity = net.rolling(window, min_periods=window).sum() / mktcap.where(mktcap > 0)
    intensity = intensity.where(~spac)
    today = intensity.iloc[-1]
    counts = intensity.notna().sum()
    below = intensity.le(today, axis="columns").sum()
    pctile = (100 * below / counts).where((counts >= STOCK_HISTORY_MIN) & today.notna())
    spark = net.iloc[-SPARK_SESSIONS:]
    rows = [
        {
            "ticker": ticker,
            "name": names.get(ticker, ticker),
            "d5": _won(d5[ticker]),
            "d20": _won(d20[ticker]),
            "streak": int(streak.get(ticker, 0)),
            "pctile20": _round(pctile[ticker], 1),
            "spark": [_won(value) for value in spark[ticker]],
        }
        for ticker in net.columns
    ]
    rows.sort(key=lambda row: (row["d5"] is None, row["d5"] or 0))
    return rows


# ---------------------------------------------------------------- 문장


def format_amount(won) -> str:
    """원 금액 → 문장 속 금액. 화면(components/info/format.ts)과 글자까지 같아야 한다.

    절댓값을 half-up으로 반올림한다. 파이썬 round()와 '.1f'는 짝수 쪽·이진 근삿값을 따라 1.15조가 '1.1조'가 된다.
    1조(1만억) 이상은 '조' 소수 한 자리, 그 밖은 '억' 천 단위 쉼표다. 양수는 '+', 음수는 '−'(U+2212, 하이픈이
    아니다)이고, 반올림해 0억이면 부호 없이 '0억'이다. 문장 속 부호 있는 숫자는 모두 이 함수로 쓴다.
    """
    eok = math.floor(abs(won) / 1e8 + 0.5)
    if eok == 0:
        return "0억"
    sign = "+" if won > 0 else "−"
    if eok >= 10_000:
        return f"{sign}{math.floor(abs(won) / 1e11 + 0.5) / 10:.1f}조"
    return f"{sign}{eok:,}억"


def _josa(word: str, closed: str, open_: str) -> str:
    """받침이 있으면 closed('은'·'이'), 없으면 open_('는'·'가'). 한글로 끝나지 않으면 '이(가)'처럼 둘 다."""
    last = word[-1:]
    if "가" <= last <= "힣":
        return closed if (ord(last) - 0xAC00) % 28 else open_
    return f"{closed}({open_})"


def _day(text: str, as_of: pd.Timestamp) -> str:
    day = pd.Timestamp(text)
    prefix = f"{day.year}년 " if day.year != as_of.year else ""
    return f"{prefix}{day.month}월 {day.day}일"


def lead_direction(sums: dict, regime: dict) -> int:
    """업종·연속 문장이 '이끄는 쪽'으로 쓰는 방향 — 최근 5세션 순매수 합의 부호.

    국면 방향과는 전환 대기 중(5일 합이 1~2일 반대로 돈 동안)에만 다르다. 그때도 문장은 이번 5거래일에
    실제로 일어난 쪽을 말한다(스펙 §5.2 예: 순매수 국면 8일째, 5일 합 −2.7조 → 순매도를 이끈 업종).
    5일 합이 없거나 0이면 국면 방향을 쓴다.
    """
    value = sums["d5"]["value"]
    if value:
        return 1 if value > 0 else -1
    return -1 if regime["direction"] == "sell" else 1


def sentences(
    investor: str,
    market: str,
    as_of: pd.Timestamp,
    regime: dict,
    direction: int,
    sectors: dict,
    streaks: dict,
    floor: float,
) -> list:
    """§4.6 규칙 문장 — 결정적 템플릿이고 모두 계산 사실이다. 숫자는 KPI·표와 같은 값을 쓴다."""
    out = []
    who = INVESTOR_NAMES[investor]
    if regime["direction"] is not None:
        side = 1 if regime["direction"] == "buy" else -1
        text = (
            f"{who}{_josa(who, '은', '는')} {MARKET_NAMES[market]}에서 "
            f"{_day(regime['start'], as_of)}부터 {regime['sessions']}거래일째 "
            f"{DIRECTION_WORDS[side]} 국면입니다."
        )
        flip = regime["pending_flip"]
        if flip:
            other = DIRECTION_WORDS[-side]
            text += (
                f" 다만 최근 {flip['days']}거래일 5일 합이 {other}로 돌아, "
                f"{_LEFT_DAYS[flip['needed'] - flip['days']]} 더 이어지면 {other} 국면으로 바뀝니다."
            )
        out.append(text)
    if sectors["lead"]:
        top = sectors["lead"][0]
        text = (
            f"이번 5거래일 {DIRECTION_WORDS[direction]}는 {top['sector']}"
            f"{_josa(top['sector'], '이', '가')} 이끕니다({format_amount(top['d5'])})."
        )
        counter = sectors["counter"]
        if counter:
            text += (
                f" 반대로 {DIRECTION_WORDS[-direction]}가 가장 큰 업종은 {counter['sector']}입니다"
                f"({format_amount(counter['d5'])})."
            )
        out.append(text)
    first, second = ("buy_3plus", "sell_3plus") if direction > 0 else ("sell_3plus", "buy_3plus")
    out.append(
        f"{STREAK_MIN}거래일 이상 연속 {DIRECTION_WORDS[direction]}한 종목이 {streaks[first]:,}개, "
        f"연속 {DIRECTION_WORDS[-direction]}는 {streaks[second]:,}개입니다"
        f"(시총 {floor / 1e8:,.0f}억 이상 {streaks['universe']:,}종목 중)."
    )
    return out


# ---------------------------------------------------------------- 6행 조립


def build_briefs(
    flows: pd.DataFrame,
    sessions,
    snapshot: pd.DataFrame,
    names: dict,
    sectors: pd.DataFrame,
    mktcap: pd.DataFrame,
    price_dates,
    universes: dict,
    floor: float,
) -> pd.DataFrame:
    """투자자 3 × 시장 2 = 6행 [investor, market, as_of, brief_json, calculation_version].

    - flows: krx_flows long 전체(2006~). sessions: 그 날짜들 — 모든 창의 축이다.
    - snapshot: 최신 가격 스냅샷(index=ticker, market·mktcap). names: ticker → 오늘 이름.
    - sectors: load_krx_sector() 전체. 마지막 날짜의 분류로 업종을 합하고, 이름 이력으로 스팩이던 날을 가린다.
    - mktcap: 종목 표 대상 종목의 일별 시총 long [date, ticker, mktcap]. price_dates: KRX 가격 거래일.
    - universes: stock_universes()의 결과. floor: 연속 종목 수 모집단의 시총 하한.

    무거운 것은 flows 하나다. 종목 이력은 표 대상(시장별 상위 300, 약 600종목)만 투자자별로 펼친다.
    """
    sessions = _ns(sessions).unique().sort_values()
    as_of = sessions[-1]
    as_of_text = as_of.strftime("%Y-%m-%d")
    net_daily, denom = market_daily(flows)
    net_daily, denom = net_daily.reindex(sessions), denom.reindex(sessions)
    data_state = {
        "status": "confirmed",
        "source": SOURCE,
        "cadence": CADENCE,
        "sessions_1y": sessions_1y(price_dates, sessions, as_of),
    }

    streak_axis = sessions[-STREAK_SESSIONS:]
    recent = flows.loc[
        flows["date"] >= streak_axis[0], ["date", "ticker", "market", "investor", "net_value"]
    ]
    recent = recent.assign(date=_ns(recent["date"]))
    scope = pd.Index(sorted(set().union(*(u.index for u in universes.values()))), name="ticker")
    history = flows.loc[flows["ticker"].isin(scope), ["date", "ticker", "investor", "net_value"]]
    history = history.assign(date=_ns(history["date"]))
    cap = (
        mktcap.assign(date=_ns(mktcap["date"]))
        .pivot(index="date", columns="ticker", values="mktcap")
        .reindex(index=sessions, columns=scope)
    )
    spac = _spac_history(sectors[sectors["ticker"].isin(scope)], sessions, scope)
    latest = sectors.loc[sectors["date"] == sectors["date"].max(), ["ticker", "market", "sector"]]
    market_cap = snapshot.groupby("market")["mktcap"].sum()

    rows = []
    for investor in INVESTORS:
        mine = recent[recent["investor"] == investor]
        wide = mine.pivot(index="date", columns="ticker", values="net_value").reindex(streak_axis)
        streak = pd.Series(latest_streak(wide), index=wide.columns)
        panel = (
            history[history["investor"] == investor]
            .pivot(index="date", columns="ticker", values="net_value")
            .reindex(index=sessions, columns=scope)
        )
        panel = fill_untraded(panel, cap)
        cumulative = cumulative_1y(net_daily, investor, as_of)
        last5 = mine[mine["date"].isin(sessions[-SECTOR_SESSIONS:])]
        for market in MARKETS:
            net = net_daily[(market, investor)]
            regime = regime_block(net)
            sums = window_sums(net, denom[market])
            direction = lead_direction(sums, regime)
            sector = sector_leaders(sector_sums(last5, latest, market), direction)
            streaks = streak_counts(streak, snapshot, names, market, floor)
            members = universes[market].index
            brief = {
                "as_of": as_of_text,
                "regime": regime,
                "sums": sums,
                "sectors": sector,
                "streaks": streaks,
                "data_state": data_state,
                "cumulative_1y": cumulative,
                "stocks": {
                    "universe": int(len(members)),
                    "cap_share": _round(
                        universes[market]["mktcap"].sum() / market_cap.get(market, math.nan), 4
                    ),
                    "rows": stock_rows(panel[members], cap[members], spac[members], streak, names),
                },
                "sentences": sentences(
                    investor, market, as_of, regime, direction, sector, streaks, floor
                ),
            }
            rows.append(
                {
                    "investor": investor,
                    "market": market,
                    "as_of": as_of_text,
                    "brief_json": json.dumps(_clean(brief), ensure_ascii=False, allow_nan=False),
                    "calculation_version": CALCULATION_VERSION,
                }
            )
    return pd.DataFrame(rows)
