"""수급 신호 16개의 과거 성적 (설계: docs/superpowers/specs/2026-12-30-flow-signal-record-design.md).

정의, 비용, 판정 기준은 결과를 보기 전에 설계 문서에 고정했다. 여기서 숫자를 바꾸면 그 문서의 규칙대로 까닭을 남긴다.

모든 조건은 그날 장이 끝난 뒤 알 수 있는 값만 읽는다. 다음 거래일 시가에 사서 h거래일 뒤 시가에 판다. 같은 때 나온
신호는 서로 닮았으므로, 우연인지는 건수가 아니라 달력 분기를 한 덩어리로 다시 뽑아 잰다.
"""

import json
import warnings

import numpy as np
import pandas as pd

CALCULATION_VERSION = "kr_flow_signal_record_v1"
INVESTORS = (("frgn", "외국인"), ("inst", "기관"))
SIGNALS = (("streak", "연속"), ("strength", "강도"), ("divergence", "엇갈림"), ("amount", "금액"))
SIDES = (("buy", "사는 쪽"), ("sell", "파는 쪽"))
HORIZONS = (5, 20, 60)
START = pd.Timestamp("2016-01-01")  # 신호일의 시작. 그 전 자료는 창을 채우는 데만 쓴다
LOAD_FROM = "2015-07-01"
PERIODS = (
    ("p1", "2016–2019", 2016, 2019),
    ("p2", "2020–2022", 2020, 2022),
    ("p3", "2023–지금", 2023, 9999),
)

MKTCAP_FLOOR = 1e10
STREAK_DAYS = 10
STRENGTH_PCT = 1.0
DIVERGENCE_PCT = 0.3  # 화면 목록(build_flows_signals)과 같은 조건
AMOUNT_WON = 3e9
AMOUNT_SHARE = 0.002
COOLDOWN = 20

COST = {
    "tax": 0.20,
    "fee": 0.03,
    "slippage": 0.20,
}  # 왕복 %. 2026년 세율, 한쪽 0.015%, 한쪽 0.10% 가정
ROUND_TRIP = round(sum(COST.values()), 2)
BOOTSTRAP_N = 1000
BOOTSTRAP_SEED = 20261230
SOURCE = "KRX"
CADENCE = "매일 21시"
MIN_EVENTS = 100
MIN_QUARTERS = 20


# ---------------------------------------------------------------- 신호


def signed_streak(flow: pd.DataFrame) -> pd.DataFrame:
    """일자×종목 부호 연속일수 (매수 연속=양수, 매도 연속=음수, 0/미상장=0).

    각 일자에서 전일과 부호가 같으면 런 길이+1, 부호가 바뀌거나 NaN이면 리셋.
    """
    sign = np.sign(flow.to_numpy(dtype="float64"))  # NaN 보존 (미거래일 → 런 단절)
    run = np.zeros_like(sign)
    run[0] = np.where(np.isnan(sign[0]), 0.0, 1.0)
    for i in range(1, len(sign)):
        now = sign[i]
        same = (now == sign[i - 1]) & ~np.isnan(now)  # NaN==x → False (단절)
        run[i] = np.where(same, run[i - 1] + 1.0, np.where(np.isnan(now), 0.0, 1.0))
    return pd.DataFrame(run * np.nan_to_num(sign), index=flow.index, columns=flow.columns)


def event_cooldown(pos: np.ndarray, cooldown: int) -> np.ndarray:
    """발화 좌표 [(날짜, 종목), ...]에서 같은 종목의 직전 채택 뒤 cooldown 거래일 미만인 것을 뺀다."""
    if len(pos) == 0:
        return np.empty((0, 2), dtype=int)
    order = np.lexsort((pos[:, 0], pos[:, 1]))  # 1순위 종목, 2순위 날짜
    keep = []
    last_ticker, last_date = -1, -(10**9)
    for day, ticker in pos[order]:
        if ticker != last_ticker or day - last_date >= cooldown:
            keep.append((day, ticker))
            last_ticker, last_date = ticker, day
    return np.array(keep, dtype=int)


def universe(mktcap: pd.DataFrame, volume: pd.DataFrame, spac: pd.DataFrame) -> pd.DataFrame:
    """그날 시가총액 100억 이상, 그날 이름이 스팩이 아님, 그날 거래 있음."""
    return (mktcap >= MKTCAP_FLOOR) & ~spac & (volume > 0)


def known_flow(flow: pd.DataFrame) -> pd.DataFrame:
    """행이 없는 칸은 거래가 없던 것이라 0원. 모든 종목의 수급이 없는 날은 모르는 날이라 비워 둔다."""
    return flow.fillna(0.0).where(flow.notna().any(axis=1), np.nan)


def amount_need(mktcap):
    """5일 순매수가 넘어야 하는 금액 — 30억 원과 시가총액의 0.2% 중 큰 값."""
    return (mktcap * AMOUNT_SHARE).clip(lower=AMOUNT_WON)


def amount_side(five: pd.Series, mktcap: pd.Series) -> pd.Series:
    """종목별 5일 순매수 → 'buy'·'sell'·None. 화면의 오늘 목록이 성적과 같은 문턱을 쓰게 한다."""
    need = amount_need(mktcap)
    side = pd.Series(None, index=five.index, dtype=object)
    side[five >= need] = "buy"
    side[five <= -need] = "sell"
    return side


def conditions(close, mktcap, flow, liquid) -> dict:
    """{(신호, 방향): 일자×종목 bool}. 모든 창이 그날에서 끝난다."""
    flow = known_flow(flow)
    streak = signed_streak(flow)
    strength = flow.rolling(20, min_periods=20).sum() / mktcap * 100
    ret20 = (close / close.shift(20) - 1) * 100
    five = flow.rolling(5, min_periods=5).sum()
    need = amount_need(mktcap)
    found = {
        ("streak", "buy"): streak >= STREAK_DAYS,
        ("streak", "sell"): streak <= -STREAK_DAYS,
        ("strength", "buy"): strength >= STRENGTH_PCT,
        ("strength", "sell"): strength <= -STRENGTH_PCT,
        ("divergence", "buy"): (ret20 < 0) & (strength > DIVERGENCE_PCT),
        ("divergence", "sell"): (ret20 > 0) & (strength < -DIVERGENCE_PCT),
        ("amount", "buy"): five >= need,
        ("amount", "sell"): five <= -need,
    }
    return {key: cond & liquid for key, cond in found.items()}


def first_days(cond: pd.DataFrame) -> np.ndarray:
    """조건이 처음 참이 된 날만, 같은 종목은 COOLDOWN 거래일을 띄워서."""
    crossing = cond & ~cond.shift(1, fill_value=False)
    return event_cooldown(np.argwhere(crossing.to_numpy()), COOLDOWN)


# ---------------------------------------------------------------- 성적


def forward_returns(open_: pd.DataFrame, horizon: int) -> pd.DataFrame:
    """D 신호 → D+1 시가 매수 → D+1+horizon 시가 매도(%). 시가가 없거나 0이면 체결할 수 없다."""
    entry, exit_ = open_.shift(-1), open_.shift(-(horizon + 1))
    ok = entry.gt(0) & exit_.gt(0) & np.isfinite(entry) & np.isfinite(exit_)
    return ((exit_ / entry - 1.0) * 100.0).where(ok)


def interval(values: np.ndarray, quarters: np.ndarray) -> tuple:
    """평균의 95% 구간 — 달력 분기를 통째로 다시 뽑는다."""
    _, which = np.unique(quarters, return_inverse=True)
    total, count = np.bincount(which, weights=values), np.bincount(which)
    draw = np.random.default_rng(BOOTSTRAP_SEED).integers(0, len(count), (BOOTSTRAP_N, len(count)))
    means = total[draw].sum(axis=1) / count[draw].sum(axis=1)
    low, high = np.percentile(means, [2.5, 97.5])
    return float(low), float(high)


def verdict(side, n, quarters, low, high, periods) -> str:
    """설계 §4의 판정. low·high·periods는 비용을 빼기 전 평균 초과수익의 구간과 세 기간 평균이다."""
    if n < MIN_EVENTS or quarters < MIN_QUARTERS:
        return "short"
    above = lambda bar: low > bar and all(p is not None and p > bar for p in periods)  # noqa: E731
    below = high < 0 and all(p is not None and p < 0 for p in periods)
    if side == "buy":
        return "edge" if above(ROUND_TRIP) else "reverse" if below else "unclear"
    return "edge" if below else "reverse" if above(0) else "unclear"


# ---------------------------------------------------------------- 문장


def outcome(side: str, verdict_: str) -> str:
    """판정을 '그 뒤 주가가 어느 쪽이었나'로 바꾼다: more, less, unclear, short."""
    if verdict_ in ("unclear", "short"):
        return verdict_
    return "more" if (side == "buy") == (verdict_ == "edge") else "less"


def _pp(value: float) -> str:
    return f"{value:+.2f}%p".replace("-", "−")


def side_text(side: str, rows: list) -> str:
    """한 신호·투자자·방향의 세 기간을 한두 문장으로."""
    who = "산 종목은" if side == "buy" else "판 종목은"
    groups = {}
    for row in sorted(rows, key=lambda r: r["horizon"]):
        groups.setdefault(outcome(side, row["verdict"]), []).append(row)
    days = {key: "·".join(str(r["horizon"]) for r in found) for key, found in groups.items()}
    if set(groups) == {"unclear"}:
        return f"{who} {days['unclear']}일 뒤 모두 평균과 차이를 가르기 어렵습니다."
    if set(groups) == {"short"}:
        return f"{who} 표본이 적어 판단하지 않습니다."
    parts = []
    for key, words in (
        ("more", "비용을 빼고도 평균보다 더" if side == "buy" else "오히려 평균보다 더"),
        ("less", "평균보다 덜"),
    ):
        if key in groups:
            last = groups[key][-1]
            net = key == "more" and side == "buy"
            number = f"비용 빼고 {_pp(last['net'])}" if net else _pp(last["mean"])
            parts.append(f"{days[key]}일 뒤 {words} 올랐습니다({last['horizon']}일 뒤 {number}).")
    text = f"{who} " + " ".join(parts)
    if "unclear" in groups:
        text += f" {days['unclear']}일은 가르기 어렵습니다."
    if "short" in groups:
        text += f" {days['short']}일은 표본이 적습니다."
    return text


def both_sides_note(rows: list) -> str | None:
    """같은 기간에 산 쪽도 판 쪽도 덜 올랐으면, 방향의 힘이라고 읽지 않게 알린다."""
    less = {
        side: {
            r["horizon"]
            for r in rows
            if r["side"] == side and outcome(side, r["verdict"]) == "less"
        }
        for side, _ in SIDES
    }
    shared = sorted(less["buy"] & less["sell"])
    if not shared:
        return None
    days = "·".join(map(str, shared))
    return (
        f"{days}일 뒤에는 산 종목도 판 종목도 평균보다 덜 올랐습니다. "
        "방향보다 수급이 몰린 종목의 특징일 수 있습니다."
    )


def headline(rows: list) -> str:
    """모든 칸을 세어 두 문장으로. 기대와 반대로 나온 칸도 반드시 함께 센다."""
    sentences = []
    for side, who, wanted, other in (("buy", "산", "more", "less"), ("sell", "판", "less", "more")):
        mine = [outcome(side, r["verdict"]) for r in rows if r["side"] == side]
        hit, against = mine.count(wanted), mine.count(other)
        what = "비용을 빼고도 평균보다 더" if side == "buy" else "평균보다 덜"
        back = "덜" if side == "buy" else "오히려 더"
        text = f"{who} 종목은 {len(mine)}칸 가운데 "
        if hit and against:
            text += f"{hit}칸에서 {what} 올랐고, {against}칸에서는 {back} 올랐습니다."
        elif hit:
            text += f"{hit}칸에서 {what} 올랐습니다."
        elif against:
            text += f"{what} 오른 칸이 없고, {against}칸에서는 {back} 올랐습니다."
        else:
            text += f"{what} 오른 칸이 없습니다."
        sentences.append(text)
    return " ".join(sentences)


def condition_texts() -> dict:
    """성적이 센 조건. 화면은 이 문장을 그대로 쓴다."""
    amount = f"{AMOUNT_WON / 1e8:.0f}억 원과 시가총액의 {AMOUNT_SHARE * 100:g}% 중 큰 금액"
    return {
        "streak": f"{STREAK_DAYS}거래일 이상 이어서 사거나 판 종목",
        "strength": f"20거래일 동안 시가총액의 {STRENGTH_PCT:g}% 이상 사거나 판 종목",
        "divergence": (
            f"20거래일 동안 주가가 내렸는데 시가총액의 {DIVERGENCE_PCT:g}% 넘게 샀거나, "
            "주가가 올랐는데 그만큼 판 종목"
        ),
        "amount": f"5거래일 동안 {amount} 이상 사거나 판 종목",
    }


def _notes(rows: list, cells: dict) -> list:
    days = "·".join(map(str, HORIZONS))
    longest = HORIZONS[-1]
    lost = sum(r["no_exit"] for r in rows if r["horizon"] == longest)
    return [
        f"신호가 처음 나온 날만 세고, 같은 종목은 {COOLDOWN}거래일 안에 다시 세지 않습니다. 수급은 장이 끝난 "
        f"뒤 나오므로 다음 거래일 시가에 사서 {days}거래일 뒤 시가에 판 것으로 잽니다.",
        f"평균은 같은 날 거래된 시가총액 {MKTCAP_FLOOR / 1e8:.0f}억 원 이상 종목(스팩 제외)을 똑같은 금액씩 산 "
        "결과입니다. 그 뒤 상장폐지된 종목도 들어 있습니다.",
        f"비용은 왕복 {ROUND_TRIP:.2f}%입니다: 세금 {COST['tax']:.2f}%, 수수료 {COST['fee']:.2f}%, 호가 차이와 "
        f"충격 {COST['slippage']:.2f}%(가정). 지난 기간에도 지금 비용을 적용합니다. 판 종목은 공매도 수익이 "
        "아니라 그 뒤 주가만 보므로 비용을 빼지 않습니다.",
        f"95% 구간은 같은 분기에 나온 신호를 한 덩어리로 묶어 {BOOTSTRAP_N:,}번 다시 뽑아 냈습니다. 구간이 0을 "
        "벗어나고 세 기간의 방향이 모두 같을 때만 더 올랐다, 덜 올랐다고 적습니다. 산 종목이 더 올랐다고 "
        f"하려면 비용까지 넘어야 합니다. {longest}일 결과는 이웃한 분기와 겹쳐 구간이 실제보다 조금 좁을 수 있습니다.",
        f"모두 {cells['total']}칸을 함께 쟀고 {cells['outside']}칸의 구간이 0을 벗어났습니다. 아무 차이가 없어도 "
        f"{cells['by_chance']:g}칸쯤은 우연히 벗어납니다. 조건과 판정 기준은 결과를 보기 전에 정했습니다.",
        "평균은 크게 오른 몇 종목에 끌립니다. 중앙값 차이는 신호 종목의 가운데 값과 전체 종목의 가운데 값을 "
        "견준 것이고, 판정에는 쓰지 않습니다.",
        f"거래가 멈추거나 상장폐지돼 팔 시가가 없던 신호는 뺐습니다({longest}일 기준 {lost:,}건). 그런 종목의 "
        "손실은 이 숫자에 들어 있지 않습니다.",
    ]


def _texts(rows: list) -> list:
    found = []
    for signal, _ in SIGNALS:
        for investor, _ in INVESTORS:
            mine = [r for r in rows if r["signal"] == signal and r["investor"] == investor]
            sides = {
                side: side_text(side, [r for r in mine if r["side"] == side]) for side, _ in SIDES
            }
            found.append(
                dict(signal=signal, investor=investor, **sides, note=both_sides_note(mine))
            )
    return found


# ---------------------------------------------------------------- 보고서


def _round(value, digits=2):
    return None if value is None or not np.isfinite(value) else round(float(value), digits)


def _cell(side, excess, days, base_median) -> dict:
    """한 칸의 통계. excess는 청산까지 된 신호의 초과수익(%), days는 신호일."""
    n = len(excess)
    if n == 0:
        return dict(quarters=0, mean=None, low=None, high=None, net=None, median=None,
                    median_vs_all=None, win=None, periods=[dict(id=p, n=0, mean=None) for p, *_ in PERIODS],
                    verdict="short")  # fmt: skip
    quarter = days.year.to_numpy() * 4 + days.quarter.to_numpy()
    mean, (low, high) = float(excess.mean()), interval(excess, quarter)
    parts = []
    for key, _, first, last in PERIODS:
        inside = (days.year >= first) & (days.year <= last)
        parts.append(
            (key, int(inside.sum()), float(excess[inside].mean()) if inside.any() else None)
        )
    count = len(np.unique(quarter))
    return {
        "quarters": count,
        "mean": _round(mean),
        "low": _round(low),
        "high": _round(high),
        "outside": low > 0 or high < 0,  # 반올림하기 전 값으로
        "net": _round(mean - ROUND_TRIP) if side == "buy" else None,
        "median_vs_all": _round(float(np.median(excess)) - base_median),
        "periods": [dict(id=key, n=size, mean=_round(value)) for key, size, value in parts],
        "verdict": verdict(side, n, count, low, high, [value for _, _, value in parts]),
    }


def build_report(close, open_, mktcap, volume, spac, flows, shift: int = 0) -> dict:
    """일자×종목 패널들 → 48칸 보고서. 모든 패널의 색인과 열이 같아야 한다.

    close·open_은 수정주가, mktcap·volume은 그날 값, flows는 {투자자: 순매수 금액}. shift는 점검용이다:
    신호를 그만큼 늦춰(1이면 하루) 결과가 급히 무너지는지 본다.
    """
    for name, frame in (("open_", open_), ("mktcap", mktcap), ("volume", volume), ("spac", spac)):
        if not (frame.index.equals(close.index) and frame.columns.equals(close.columns)):
            raise ValueError(f"{name}의 날짜나 종목이 종가와 다릅니다")
    dates, last = close.index, len(close.index)
    first = int(dates.searchsorted(START))
    liquid = universe(mktcap, volume, spac)
    events = {}
    for investor, _ in INVESTORS:
        found = conditions(close, mktcap, flows[investor], liquid)
        for key, cond in found.items():
            pos = first_days(cond)
            pos = pos[pos[:, 0] >= first]
            events[(*key, investor)] = pos + np.array([shift, 0])
    entered = (open_.shift(-1) > 0).to_numpy()
    rows = []
    for horizon in HORIZONS:
        forward = forward_returns(open_, horizon).to_numpy(dtype="float64")
        pool = np.where(liquid.to_numpy(), forward, np.nan)
        with warnings.catch_warnings():  # 아직 청산일이 오지 않은 마지막 날들은 전부 빈 행이다
            warnings.simplefilter("ignore", RuntimeWarning)
            market = np.nanmean(pool, axis=1)
        base = pool - market[:, None]
        base = base[first:]
        base_median = float(np.median(base[np.isfinite(base)]))
        for (signal, side, investor), pos in events.items():
            due = pos[pos[:, 0] + horizon + 1 < last]  # 청산일이 이미 지난 신호만
            day, ticker = due[:, 0], due[:, 1]
            excess = forward[day, ticker] - market[day]
            closed = np.isfinite(excess)
            could_buy = entered[day, ticker]
            rows.append(
                {
                    "signal": signal,
                    "side": side,
                    "investor": investor,
                    "horizon": horizon,
                    "events": int(len(due)),
                    "closed": int(closed.sum()),
                    "no_entry": int((~could_buy).sum()),
                    "no_exit": int((could_buy & ~closed).sum()),
                    **_cell(side, excess[closed], dates[day[closed]], base_median),
                }
            )
    judged = [row for row in rows if row["verdict"] != "short"]
    outside = [row for row in judged if row["outside"]]
    cells = {
        "total": len(rows),
        "judged": len(judged),
        "outside": len(outside),
        "by_chance": round(0.05 * len(judged), 1),
    }
    return {
        "as_of": dates[-1].date().isoformat(),
        "data_state": {"status": "confirmed", "source": SOURCE, "cadence": CADENCE},
        "start": dates[first].date().isoformat(),
        "labels": {
            "signals": dict(SIGNALS),
            "sides": dict(SIDES),
            "investors": dict(INVESTORS),
            "periods": {key: label for key, label, *_ in PERIODS},
            "conditions": condition_texts(),
        },
        "cost": {**COST, "round_trip": ROUND_TRIP},
        "cells": cells,
        "headline": headline(rows),
        "texts": _texts(rows),
        "rows": [{**row, "outcome": outcome(row["side"], row["verdict"])} for row in rows],
        "method": {"notes": _notes(rows, cells)},
    }


def report_json(report: dict) -> str:
    return json.dumps(report, ensure_ascii=False, allow_nan=False)
