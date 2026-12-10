"""조건부 기준률 — 오늘 종가로 본 시장 상태와 같은 상태였던 날, 그 뒤 1·3·6·12개월 수익률은 아무 날과 달랐나.

설계: docs/superpowers/specs/2026-12-10-regime-base-rates-design.md §4.

순수 계산 모듈이다. 입력은 거래일 종가 판다스 시리즈이고 레이크를 읽지 않는다 — 빌더(build_regime_base_rates)가
코스피(KRX 1001)와 S&P 500(^GSPC)을 읽어 넘긴다. 결과는 앱 화면만 읽는다. 텔레그램 브리핑·ai-company·뉴스레터·매매
신호로 내보내지 않는다(ADR-0042와 같은 원칙).

상태(그날 종가까지의 자료만 쓴다 — 미래 정보 없음):
- drawdown(고점 대비): 종가 ÷ 최근 250거래일 최고 종가 − 1. 다섯 구간(−30% 이하 … −5% 이내, 경계는 아래 구간에 포함).
- trend(200일선): 종가 ≥ 200거래일 단순이동평균이면 위, 아니면 아래.
- volatility(20일 변동성): 20일 로그수익률 표준편차 × √250. 그날까지의 이력만으로 낸 백분위(최소 500관측)로 네 구간.
- return20(20일 수익률): 종가 ÷ 20거래일 전 종가 − 1. 같은 방식의 백분위로 다섯 구간.
백분위를 전체 이력으로 내면 과거 날에 미래 정보가 섞이므로 확장창(expanding)으로 낸다.

통계:
- 앞날 수익률 r_h(t) = 종가(t+h) ÷ 종가(t) − 1, h = 20·60·120·250거래일(1·3·6·12개월). 끝의 h일은 값이 없어 뺀다.
- 조건 표본은 오늘과 같은 구간이었던 날 가운데 r_h가 있는 날, 아무 날은 r_h가 있는 모든 날이다.
- 구간 수: 같은 상태의 날을 묶는다. 두 날 사이가 60거래일보다 멀면 새 구간이다. 붙은 날들은 앞날 기간이 겹쳐 독립이
  아니므로 날 수보다 구간 수가 실제 표본 크기에 가깝다. 조건 날이 전체 날의 30% 이상이면 구간 수 대신 비율을 쓴다.
- 판정: 원형 블록 부트스트랩(덩어리 L = max(h, 20), 500회, 시드 고정)으로 중앙값(조건) − 중앙값(전체)의 90% 구간을 낸다.
  0보다 위면 높음, 아래면 낮음, 0을 포함하면 구별 안 됨. 다시 뽑은 이력에 조건 날이 30일 미만인 회차가 10%를 넘으면
  표본 부족이다.
- 빠진 거래일(그 지수에만 없는 날)은 건너뛴 채 거래일 순서로 센다. 무엇이 빠졌는지는 빌더가 찾아 커버리지에 적는다.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

CALCULATION_VERSION = "regime_base_rates_v1"

HORIZONS: tuple[tuple[int, str], ...] = ((20, "1개월"), (60, "3개월"), (120, "6개월"), (250, "12개월"))

HIGH_WINDOW = 250  # 고점 대비의 최고 종가 창(거래일)
TREND_WINDOW = 200  # 200일 단순이동평균
VOL_WINDOW = 20  # 20일 로그수익률 표준편차
ANNUALIZE = 250  # 변동성 연율화(√250)
RETURN_WINDOW = 20  # 20일 수익률
MIN_HISTORY = 500  # 확장 백분위를 내는 최소 관측 수

EPISODE_GAP = 60  # 같은 상태의 두 날 사이가 이 거래일보다 멀면 새 구간
SHARE_CUTOFF = 0.30  # 조건 날이 전체 날의 30% 이상이면 구간 수 대신 비율을 쓴다
EPISODE_LIST_MAX = 15  # 구간이 이 수 이하일 때만 구간 목록을 낸다

BOOTSTRAP_N = 500
BOOTSTRAP_SEED = 11  # 고정 — 같은 자료면 같은 구간이 나온다(재현 가능)
BLOCK_MIN = 20  # 덩어리 길이 L = max(h, 20)
MIN_RESAMPLED_DAYS = 30  # 다시 뽑은 이력의 조건 날이 이보다 적으면 그 회차는 판정에 쓰지 않는다
INSUFFICIENT_SHARE = 0.10  # 그런 회차가 10%를 넘으면 표본 부족
CI_LEVEL = 0.90

STATE_KEYS = ("drawdown", "trend", "volatility", "return20")
STATE_NAMES = {"drawdown": "고점 대비", "trend": "200일선", "volatility": "20일 변동성", "return20": "20일 수익률"}
# 오늘 값의 열 이름 — 200일선 타일은 거리(종가 ÷ 200일 평균 − 1)를 쓴다(설계 §4.6, API trend_gap).
VALUE_KEYS = {"drawdown": "drawdown", "trend": "trend_gap", "volatility": "volatility", "return20": "return20"}

# 구간 정의 — (key, 이름). 순서는 낮은 값에서 높은 값으로.
BINS: dict[str, tuple[tuple[str, str], ...]] = {
    "drawdown": (
        ("le30", "−30% 이하"),
        ("30to20", "−30~−20%"),
        ("20to10", "−20~−10%"),
        ("10to5", "−10~−5%"),
        ("within5", "−5% 이내"),
    ),
    "trend": (("below", "아래"), ("above", "위")),
    "volatility": (
        ("low50", "하위 50%"),
        ("50to80", "백분위 50~80%"),
        ("80to95", "백분위 80~95%"),
        ("top5", "상위 5%"),
    ),
    "return20": (
        ("bottom5", "하위 5%"),
        ("5to20", "백분위 5~20%"),
        ("20to80", "백분위 20~80%"),
        ("80to95", "백분위 80~95%"),
        ("top5", "상위 5%"),
    ),
}
_DRAWDOWN_EDGES = (-0.30, -0.20, -0.10, -0.05)  # 각 경계는 아래 구간에 포함(−30%는 '−30% 이하')
_VOL_EDGES = (0.50, 0.80, 0.95)  # 백분위(0~1) 상한, 경계 포함
_RETURN_EDGES = (0.05, 0.20, 0.80, 0.95)

VERDICT_WORDS = {"higher": "높음", "lower": "낮음", "indistinct": "구별 안 됨", "insufficient": "표본 부족"}
TAIL = "과거 기준률이며 예측이나 매매 신호가 아닙니다."

MARKETS = {
    "kr": {"name": "코스피", "topic": "코스피는", "source": "KRX"},
    "us": {"name": "S&P 500", "topic": "S&P 500은", "source": "S&P 500"},
}


# ---------------------------------------------------------------- 상태


def _binned(values: pd.Series, edges: tuple[float, ...], keys: tuple[str, ...]) -> pd.Series:
    """값을 구간 key로 — 각 경계는 아래 구간에 포함한다(value ≤ edge). 빈 값은 None."""
    out = np.full(len(values), None, dtype=object)
    v = values.to_numpy(dtype=float)
    known = ~np.isnan(v)
    position = np.searchsorted(np.asarray(edges, dtype=float), v[known], side="left")
    out[known] = np.asarray(keys, dtype=object)[position]
    return pd.Series(out, index=values.index, dtype=object)


def states(close: pd.Series) -> pd.DataFrame:
    """날마다 그날 종가까지의 자료로 낸 네 상태의 값·백분위(0~1)·구간 key. 창이 덜 찬 날의 구간은 None이다.

    열: close, high250, drawdown, ma200, trend_gap, volatility, volatility_pct, return20, return20_pct,
    drawdown_bin, trend_bin, volatility_bin, return20_bin.
    """
    close = close.astype(float)
    high = close.rolling(HIGH_WINDOW, min_periods=HIGH_WINDOW).max()
    drawdown = close / high - 1
    ma = close.rolling(TREND_WINDOW, min_periods=TREND_WINDOW).mean()
    log_ret = np.log(close).diff()
    vol = log_ret.rolling(VOL_WINDOW, min_periods=VOL_WINDOW).std() * math.sqrt(ANNUALIZE)
    ret20 = close / close.shift(RETURN_WINDOW) - 1
    out = pd.DataFrame(
        {
            "close": close,
            "high250": high,
            "drawdown": drawdown,
            "ma200": ma,
            "trend_gap": close / ma - 1,
            "volatility": vol,
            # 확장창 백분위 — 그날까지 관측된 값 가운데 순위(같은 값은 평균 순위)
            "volatility_pct": vol.expanding(MIN_HISTORY).rank(pct=True),
            "return20": ret20,
            "return20_pct": ret20.expanding(MIN_HISTORY).rank(pct=True),
        }
    )
    # 소수 계산 오차로 −20%가 −0.19999…가 되어 위 구간으로 새지 않게 경계를 가르기 전에 10자리로 맞춘다
    dd_keys = tuple(key for key, _ in BINS["drawdown"])
    out["drawdown_bin"] = _binned(drawdown.round(10), _DRAWDOWN_EDGES, dd_keys)
    trend = np.where(close >= ma, "above", "below").astype(object)
    trend[ma.isna().to_numpy()] = None
    out["trend_bin"] = pd.Series(trend, index=close.index, dtype=object)
    out["volatility_bin"] = _binned(
        out["volatility_pct"], _VOL_EDGES, tuple(key for key, _ in BINS["volatility"])
    )
    out["return20_bin"] = _binned(
        out["return20_pct"], _RETURN_EDGES, tuple(key for key, _ in BINS["return20"])
    )
    return out


def forward_returns(close: pd.Series, h: int) -> pd.Series:
    """r_h(t) = 종가(t+h) ÷ 종가(t) − 1 — 거래일 위치로 센다. 끝의 h일은 빈 값이다."""
    close = close.astype(float)
    return close.shift(-h) / close - 1


def episodes(mask, gap: int = EPISODE_GAP) -> list[tuple[int, int]]:
    """같은 상태였던 날(mask가 참)을 묶은 구간의 (첫 위치, 끝 위치) 목록. 두 날의 위치 차가 gap보다 크면 새 구간이다."""
    idx = np.flatnonzero(np.asarray(mask, dtype=bool))
    if idx.size == 0:
        return []
    cuts = np.flatnonzero(np.diff(idx) > gap)
    starts = np.r_[idx[0], idx[cuts + 1]]
    ends = np.r_[idx[cuts], idx[-1]]
    return [(int(s), int(e)) for s, e in zip(starts, ends)]


def block_bootstrap_diff(f, mask, h: int, n: int = BOOTSTRAP_N, seed: int = BOOTSTRAP_SEED) -> np.ndarray:
    """원형 블록 부트스트랩으로 낸 중앙값(조건) − 중앙값(전체) n개.

    f는 앞날 수익률이 있는 날의 r_h, mask는 같은 날들의 조건 여부다. 매회 길이 len(f)의 가짜 이력을 덩어리
    L = max(h, 20) 단위로 원형으로 다시 뽑는다. 그 이력의 조건 날이 30일 미만이면 그 회차는 NaN이다.
    """
    f = np.asarray(f, dtype=float)
    mask = np.asarray(mask, dtype=bool)
    out = np.full(n, np.nan)
    size = len(f)
    if size == 0:
        return out
    length = max(h, BLOCK_MIN)
    blocks = int(np.ceil(size / length))
    offsets = np.arange(length)
    rng = np.random.default_rng(seed)
    for b in range(n):
        idx = ((rng.integers(0, size, blocks)[:, None] + offsets[None, :]) % size).ravel()[:size]
        picked = mask[idx]
        if picked.sum() >= MIN_RESAMPLED_DAYS:
            sample = f[idx]
            out[b] = np.median(sample[picked]) - np.median(sample)
    return out


def verdict(lo: float | None, hi: float | None, nan_share: float) -> str:
    """90% 구간 [lo, hi]와 쓸 수 없던 회차 비율로 낸 판정 key: higher·lower·indistinct·insufficient."""
    if nan_share > INSUFFICIENT_SHARE or lo is None or hi is None or np.isnan(lo) or np.isnan(hi):
        return "insufficient"
    if lo > 0:
        return "higher"
    if hi < 0:
        return "lower"
    return "indistinct"


def missing_trading_days(dates, reference) -> list[str]:
    """reference(같은 원천의 다른 지수 코드 날짜 합집합)에는 있는데 dates에는 없는 날 — dates의 첫날~마지막 날 사이만 본다.

    마지막 날 뒤의 날은 '건너뛴 날'이 아니라 아직 들어오지 않은 날이라 세지 않는다(그건 기준일이 보여 준다).
    """
    have = pd.DatetimeIndex(pd.to_datetime(dates)).normalize()
    if have.empty:
        return []
    ref = pd.DatetimeIndex(pd.to_datetime(reference)).normalize().unique().sort_values()
    gaps = ref[(ref >= have.min()) & (ref <= have.max()) & ~ref.isin(have)]
    return [day.strftime("%Y-%m-%d") for day in gaps]


# ---------------------------------------------------------------- 요약


def _num(value, digits: int = 6):
    """JSON용 숫자 — 유한하지 않으면 None, 아니면 반올림."""
    if value is None:
        return None
    value = float(value)
    return round(value, digits) if math.isfinite(value) else None


def _summary(values: np.ndarray) -> dict:
    """중앙값·오른 비율(r_h > 0)·하위 10%·상위 10%·수. 값이 없으면 숫자는 None."""
    if values.size == 0:
        return {"median": None, "up": None, "p10": None, "p90": None, "n": 0}
    return {
        "median": _num(np.median(values)),
        "up": _num((values > 0).mean(), 4),
        "p10": _num(np.quantile(values, 0.10)),
        "p90": _num(np.quantile(values, 0.90)),
        "n": int(values.size),
    }


def _last_pctile(values: pd.Series) -> float | None:
    """오늘 값의 백분위(0~100) — 오늘까지의 이력 전체에서의 순위(같은 값은 평균 순위). 확장 백분위의 마지막 날과 같다."""
    known = values.dropna()
    if known.empty or pd.isna(values.iloc[-1]):
        return None
    return _num(known.rank(pct=True).iloc[-1] * 100, 2)


def _iso(day) -> str:
    return pd.Timestamp(day).strftime("%Y-%m-%d")


def _state_title(key: str, bin_key: str) -> str:
    label = dict(BINS[key])[bin_key]
    return f"200일선 {label}" if key == "trend" else f"{STATE_NAMES[key]} {label}"


def _horizon_block(f: np.ndarray, in_state: np.ndarray, h: int, label: str) -> dict:
    cond = f[in_state]
    boots = block_bootstrap_diff(f, in_state, h)
    nan_share = float(np.isnan(boots).mean())
    if np.isnan(boots).all():
        lo = hi = None
    else:
        lo, hi = (float(q) for q in np.nanquantile(boots, [(1 - CI_LEVEL) / 2, (1 + CI_LEVEL) / 2]))
    cond_summary, all_summary = _summary(cond), _summary(f)
    diff = (
        None
        if cond_summary["median"] is None
        else _num(np.median(cond) - np.median(f))
    )
    return {
        "h": h,
        "label": label,
        "n": int(in_state.sum()),
        "episodes": len(episodes(in_state)),
        "share": _num(in_state.sum() / len(f), 4) if len(f) else None,
        "cond": cond_summary,
        "all": all_summary,
        "diff": diff,
        "ci": [_num(lo), _num(hi)],
        "insufficient_share": _num(nan_share, 4),
        "verdict": verdict(lo, hi, nan_share),
    }


def _state_block(key: str, frame: pd.DataFrame, forwards: dict[int, np.ndarray]) -> dict:
    bins = frame[f"{key}_bin"]
    value = frame[VALUE_KEYS[key]]
    today_bin = bins.iloc[-1]
    known = bins.notna().to_numpy()
    since = value.first_valid_index()
    block = {
        "key": key,
        "name": STATE_NAMES[key],
        "value_key": VALUE_KEYS[key],
        "value": _num(value.iloc[-1]),
        "pctile": _last_pctile(value),
        "since": None if since is None else _iso(since),
        "bin": today_bin,
        "label": None if today_bin is None else dict(BINS[key])[today_bin],
        "title": None if today_bin is None else _state_title(key, today_bin),
        "bins": [
            {
                "bin": bin_key,
                "label": bin_label,
                "days": int((bins == bin_key).sum()),
                "share": _num((bins == bin_key).sum() / known.sum(), 4) if known.any() else None,
            }
            for bin_key, bin_label in BINS[key]
        ],
    }
    if today_bin is None:  # 이력이 짧아 오늘 상태를 정할 수 없다
        return {**block, "available": False, "days": 0, "share": None, "horizons": [], "episode_count": 0,
                "episode_list": None}

    in_state = (bins == today_bin).to_numpy()
    horizons = []
    for h, label in HORIZONS:
        fwd = forwards[h]
        ok = ~np.isnan(fwd)
        horizons.append(_horizon_block(fwd[ok], in_state[ok], h, label))

    # 구간 목록 — 오늘까지 같은 상태였던 모든 날을 묶는다(진행 중인 구간 포함). 12개월 뒤 수익률은 그 구간 날 가운데
    # 값이 있는 날만으로 낸다(아직 12개월이 지나지 않은 날은 빠진다).
    spans = episodes(in_state)
    share = in_state.sum() / len(in_state)  # 전체 날 대비(기간별 share와 같은 분모 꼴)
    year = forwards[HORIZONS[-1][0]]
    listed = None
    if len(spans) <= EPISODE_LIST_MAX and share < SHARE_CUTOFF:
        listed = []
        last = len(in_state) - 1
        for start, end in spans:
            inside = in_state[start : end + 1]
            later = year[start : end + 1][inside]
            later = later[~np.isnan(later)]
            listed.append(
                {
                    "start": _iso(frame.index[start]),
                    "end": _iso(frame.index[end]),
                    "days": int(inside.sum()),
                    "median_12m": _num(np.median(later)) if later.size else None,
                    "n_12m": int(later.size),
                    "ongoing": end == last,
                }
            )
    return {
        **block,
        "available": True,
        "days": int(in_state.sum()),
        "share": _num(share, 4),
        "horizons": horizons,
        "episode_count": len(spans),
        "episode_list": listed,
    }


def summarize(close: pd.Series, market: str, missing_days=(), missing_checked: bool = True) -> dict:
    """한 시장의 기준률 — 오늘 상태 네 가지마다 1·3·6·12개월 뒤 수익률을 아무 날과 견준다(문장은 sentences가 붙인다).

    missing_days는 빌더가 찾은 빠진 거래일(ISO 날짜)이다. 종가에 그날이 없으므로 계산은 이미 그날을 건너뛴다.
    missing_checked=False면 대조할 기준이 없어 빠진 거래일을 점검하지 않았다는 뜻이다.
    """
    close = close.dropna().astype(float).sort_index()
    close = close[~close.index.duplicated(keep="last")]
    frame = states(close)
    forwards = {h: forward_returns(close, h).to_numpy() for h, _ in HORIZONS}
    info = MARKETS[market]
    return {
        "market": market,
        "name": info["name"],
        "source": info["source"],
        "as_of": _iso(close.index[-1]),
        "start": _iso(close.index[0]),
        "n_days": int(len(close)),
        "missing_days": list(missing_days),
        "missing_checked": bool(missing_checked),
        "today": {
            "close": _num(close.iloc[-1], 4),
            "high250": _num(frame["high250"].iloc[-1], 4),
            "ma200": _num(frame["ma200"].iloc[-1], 4),
            **{column: _num(frame[column].iloc[-1]) for column in VALUE_KEYS.values()},
        },
        "states": [_state_block(key, frame, forwards) for key in STATE_KEYS],
    }


# ---------------------------------------------------------------- 문장


def _pct(value: float, signed: bool = True) -> str:
    """비율 → 소수 첫째 자리 퍼센트. 음수는 '−'(U+2212)를 쓴다: −0.0214 → '−2.1%'."""
    text = f"{abs(value) * 100:.1f}"
    if not signed or float(text) == 0:
        return f"{text}%"
    return f"{'+' if value > 0 else '−'}{text}%"


def _round_half_up(value: float) -> int:
    """화면의 Math.round와 같은 반올림(0.5는 올림) — 파이썬 round는 짝수 쪽으로 보내 2.5가 2가 된다."""
    return math.floor(value + 0.5)


def _position(pctile: float) -> str:
    """백분위(0~100) → '상위 n%'·'하위 n%'·'중간'(화면 percentileText와 같은 규칙, 0%는 쓰지 않는다)."""
    if pctile < 50:
        return f"하위 {max(1, _round_half_up(pctile))}%"
    if pctile > 50:
        return f"상위 {max(1, _round_half_up(100 - pctile))}%"
    return "중간"


def _ieotdeon(text: str) -> str:
    """'…이었던'/'…였던' — 끝 글자에 받침이 있으면 '이었던'. 끝이 '%'(퍼센트)나 받침 없는 글자면 '였던'."""
    last = text[-1]
    if "가" <= last <= "힣" and (ord(last) - ord("가")) % 28:
        return f"{text}이었던"
    return f"{text}였던"


def _sample(horizon: dict) -> str:
    n = f"{horizon['n']:,}일"
    share = horizon["share"]
    if share is not None and share >= SHARE_CUTOFF:
        return f"{n}·전체 날의 {_round_half_up(share * 100)}%"
    return f"{n}·{horizon['episodes']}개 구간"


def _verdict_sentence(state: dict, horizon: dict) -> str:
    cond, every = horizon["cond"], horizon["all"]
    word = "높았" if horizon["verdict"] == "higher" else "낮았"
    return (
        f"{_ieotdeon(state['title'])} 날 {horizon['label']} 뒤 중앙값은 {_pct(cond['median'])}로 "
        f"아무 날({_pct(every['median'])})보다 {word}습니다({_sample(horizon)}). "
        f"다만 하위 10%는 {_pct(cond['p10'])}였습니다."
    )


def sentences(report: dict) -> list[str]:
    """한 시장 보고(summarize 결과)의 결정적 템플릿 문장(모델 없음) — 상태 문장, 높음·낮음 칸의 판정 문장(최대 두 개),
    나머지 문장.

    판정 문장은 상태 순서(고점 대비 → 200일선 → 변동성 → 20일 수익률), 기간이 긴 순서로 고른다. 높음·낮음 칸이 두 개를
    넘으면 남은 칸 수를 한 줄로 알린다(표에만 있고 문장에서 사라지지 않게). 원인 해석이나 권유는 쓰지 않는다. 고정
    꼬리(TAIL)는 따로 둔다.
    """
    by_key = {state["key"]: state for state in report["states"]}
    lines = []

    drawdown, trend, vol = by_key["drawdown"], by_key["trend"], by_key["volatility"]
    topic = MARKETS[report["market"]]["topic"]
    if drawdown["value"] is not None and trend["bin"] is not None:
        gap = abs(drawdown["value"]) * 100
        high = "250일 고점에 있고" if f"{gap:.1f}" == "0.0" else f"250일 고점보다 {gap:.1f}% 낮고"
        side = "위" if trend["bin"] == "above" else "아래"
        line = f"{topic} {high} 200일선 {side}입니다."
        if vol["value"] is not None and vol["pctile"] is not None and vol["since"]:
            line += (
                f" 20일 변동성은 {vol['value'] * 100:.1f}%로 {vol['since'][:4]}년 이후 "
                f"{_position(vol['pctile'])}입니다."
            )
        lines.append(line)

    decided = [
        (state, horizon)
        for state in report["states"]
        for horizon in sorted(state["horizons"], key=lambda item: -item["h"])
        if horizon["verdict"] in ("higher", "lower")
    ]
    insufficient = any(
        horizon["verdict"] == "insufficient" for state in report["states"] for horizon in state["horizons"]
    )
    written = decided[:2]
    lines += [_verdict_sentence(state, horizon) for state, horizon in written]
    if not decided:
        tail = "구별되지 않았거나 표본이 부족했습니다" if insufficient else "구별되지 않았습니다"
        lines.append(f"네 상태 모두 1·3·6·12개월 뒤 수익률이 아무 날과 {tail}.")
        return lines
    if len(decided) > len(written):
        lines.append(f"이 밖에 높음·낮음으로 판정된 칸 {len(decided) - len(written)}개는 아래 상태별 표에 있습니다.")
    mentioned = {state["key"] for state, _ in written}
    rest = [state for state in report["states"] if state["key"] not in mentioned]
    if rest and not any(h["verdict"] in ("higher", "lower") for state in rest for h in state["horizons"]):
        rest_insufficient = any(h["verdict"] == "insufficient" for state in rest for h in state["horizons"])
        tail = "구별되지 않았거나 표본이 부족했습니다" if rest_insufficient else "구별되지 않았습니다"
        lines.append(f"나머지 상태는 아무 날과 {tail}.")
    return lines


# ---------------------------------------------------------------- 보고서


def build_report(kospi: pd.Series, spx: pd.Series, missing_days=()) -> dict:
    """두 시장의 기준률 보고서(report_json의 내용). as_of는 두 시장 기준일 중 늦은 날이고 시장별 기준일은 안에 둔다.

    missing_days는 코스피에 빠진 거래일이다. S&P 500은 대조할 같은 원천의 다른 지수가 없어 점검하지 않는다.
    """
    markets = {
        "kr": summarize(kospi, "kr", missing_days=missing_days, missing_checked=True),
        "us": summarize(spx, "us", missing_checked=False),
    }
    for summary in markets.values():
        summary["sentences"] = sentences(summary)
        summary["tail"] = TAIL
    return {
        "as_of": max(summary["as_of"] for summary in markets.values()),
        "calculation_version": CALCULATION_VERSION,
        "horizons": [{"h": h, "label": label} for h, label in HORIZONS],
        "method": {
            "bootstrap_n": BOOTSTRAP_N,
            "seed": BOOTSTRAP_SEED,
            "level": CI_LEVEL,
            "block_min": BLOCK_MIN,
            "min_resampled_days": MIN_RESAMPLED_DAYS,
            "insufficient_share": INSUFFICIENT_SHARE,
            "episode_gap": EPISODE_GAP,
            "episode_list_max": EPISODE_LIST_MAX,
            "share_cutoff": SHARE_CUTOFF,
            "min_history": MIN_HISTORY,
        },
        "markets": markets,
    }


def verdict_counts(summary: dict) -> dict[str, int]:
    """판정별 칸 수(로그용)."""
    counts = {key: 0 for key in VERDICT_WORDS}
    for state in summary["states"]:
        for horizon in state["horizons"]:
            counts[horizon["verdict"]] += 1
    return counts
