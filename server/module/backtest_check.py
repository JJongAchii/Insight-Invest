"""백테스트 결과의 점검 (설계 2026-12-30-backtest-check-design.md).

이 실행의 시세와 비중만으로 계산한다. 일반론은 적지 않는다.
"""

from collections.abc import Callable

import numpy as np
import pandas as pd

from module import analytics
from module.backtest import US_RETURN_BASIS
from module.util import backtest_result

SEED = 20261230
DRAWS = 1000
CHUNK = 100  # 한 번에 섞는 벌 수 — 메모리를 묶어 둔다
CUTS = 5
HIGH_COST = 30.0
MIN_MONTHS = 60
MIN_REBALS = 30
SLACK_DAYS = 7

# 배당을 넣은 총수익으로 재는 비교 기준. KOSPI·KOSDAQ 는 배당을 뺀 지수다
DIVIDEND_BENCHMARKS = {"SPY", "60_40"}


# ---------- 미래 가격 ----------


def future_blind(
    simulate: Callable[[pd.DataFrame], pd.DataFrame], price: pd.DataFrame, weight: pd.DataFrame
) -> dict:
    """체결일 시세를 다른 값으로 바꾸고 그 뒤는 지워 비중을 다시 만든다. 그날까지의 비중이 바뀌면 미래를 본 것이다."""
    rng = np.random.default_rng(SEED)
    spots = np.linspace(0, len(weight) - 1, CUTS + 2).round().astype(int)[1:-1]
    cuts = list(dict.fromkeys(weight.index[spots]))
    compared = changed = 0
    for cut in cuts:
        other = price.loc[:cut].copy()
        other.loc[cut] *= np.exp(rng.normal(0, 0.2, other.shape[1]))
        again = simulate(other)
        want = weight.loc[:cut]
        got = again.reindex(index=want.index, columns=want.columns).fillna(0.0)
        extra = again.columns.difference(want.columns)
        moved = ~np.isclose(got, want.fillna(0.0), rtol=0, atol=1e-12).all(axis=1)
        moved |= again.reindex(index=want.index, columns=extra).fillna(0.0).ne(0).any(axis=1)
        compared += len(want)
        changed += int(moved.sum())
    return {"cuts": len(cuts), "compared": compared, "changed": changed}


# ---------- 벡터 계산 ----------


def interval_arrays(
    weight: pd.DataFrame, price: pd.DataFrame, end: pd.Timestamp
) -> tuple[np.ndarray, np.ndarray]:
    """리밸런싱 구간마다의 비중(T×N)과 후보 종목의 구간 수익 배수(T×N). 후보는 시세의 모든 종목이다."""
    weight = weight.loc[:end]
    bounds = [*weight.index[1:], end]
    px = price.ffill()
    ratio = px.loc[bounds].to_numpy() / px.loc[weight.index].to_numpy()
    return weight.reindex(columns=price.columns).fillna(0.0).to_numpy(float), ratio


def growth(w: np.ndarray, ratio: np.ndarray, cost_bps: float) -> tuple[np.ndarray, np.ndarray]:
    """비중 여러 벌(D×T×N)의 마지막 값(넣은 돈 = 1)과 회전 합계. 규칙은 calculate_nav 와 같다."""
    value = np.ones(len(w))
    turnover = np.zeros(len(w))
    drift = np.zeros((len(w), w.shape[2]))
    for t in range(w.shape[1]):
        target = w[:, t]
        traded = np.abs(target - drift).sum(axis=1)
        held = target * ratio[t]
        gross = held.sum(axis=1) + 1 - target.sum(axis=1)
        value *= (1 - traded * cost_bps / 10_000) * gross
        turnover += traded
        drift = held / gross[:, None]
    return value, turnover


def shuffled(w: np.ndarray, draws: int, rng: np.random.Generator) -> np.ndarray:
    """리밸런싱마다 같은 비중 묶음을 아무 종목에나 준 비중 `draws`벌."""
    return rng.permuted(np.broadcast_to(w, (draws, *w.shape)), axis=2)


# ---------- 기간 수익률 ----------


def period_table(nav: pd.Series, bm: pd.Series | None, freq: str) -> list[dict]:
    """기간마다 전략과 비교 기준의 수익률(%). 전략은 넣은 돈 1,000에서 잰다 — 첫날 값에는 첫 매수 비용이 빠져 있다.

    한쪽만 반쪽인 기간(비교 기준이 늦게 시작한 해)은 비교 기준을 비운다.
    """
    mine = analytics.period_returns(nav, freq, base=1000.0)
    theirs = analytics.period_returns(bm if bm is not None else pd.Series(dtype=float), freq)
    out = []
    for label, row in mine.iterrows():
        fair = label in theirs.index and theirs["partial"][label] == row.partial
        out.append(
            {
                "label": label,
                "strategy": round(float(row.ret) * 100, 2),
                "benchmark": round(float(theirs["ret"][label]) * 100, 2) if fair else None,
                "partial": bool(row.partial),
            }
        )
    return out


def yearly(nav: pd.Series, bm: pd.Series | None) -> dict:
    """연도별 표와, 다 찬 해 가운데 손실이 난 해·비교 기준보다 못한 해의 수."""
    rows = [
        r | {"gap": None if r["benchmark"] is None else round(r["strategy"] - r["benchmark"], 2)}
        for r in period_table(nav, bm, "Y")
    ]
    full = [r for r in rows if not r["partial"]]
    return {
        "rows": rows,
        "full": len(full),
        "lost": sum(r["strategy"] < 0 for r in full),
        "compared": sum(r["gap"] is not None for r in full),
        "behind": sum(r["gap"] is not None and r["gap"] < 0 for r in full),
    }


# ---------- 우연과 견주기 ----------


def _num(value: float, signed: bool = False) -> str:
    return f"{value:{'+' if signed else ''}.2f}".replace("-", "−")


def pick_text(draws, mine, low, high, beaten, verdict) -> str:
    band = (
        f"같은 날 같은 비중을 아무 종목에나 준 {draws:,}벌 가운데 95%가 "
        f"연 {_num(low)}%에서 {_num(high)}% 사이입니다. 이 전략은 연 {_num(mine)}%로 "
    )
    return band + {
        "inside": "그 안에 있어, 고르는 규칙 덕분이라고 말할 수 없습니다.",
        "above": f"그보다 높습니다. 아무렇게나 고른 것의 {beaten:g}%보다 나았습니다.",
        "below": "그보다 낮습니다. 아무렇게나 고르는 편이 나았습니다.",
    }[verdict]


def excess_text(months, mean, low, high, verdict) -> str:
    if verdict is None:
        return f"다 찬 달이 {months}개월뿐이라 구간을 내지 않았습니다. {MIN_MONTHS}개월부터 냅니다."
    side = f"비교 기준보다 한 해 평균 {_num(abs(mean))}%p {'더' if mean >= 0 else '덜'} "
    band = f"95% 구간이 {_num(low, True)}%p에서 {_num(high, True)}%p 사이로"
    return side + {
        "above": f"벌었고, {band} 모두 0보다 위에 있습니다.",
        "below": f"벌었고, {band} 모두 0보다 아래에 있습니다.",
        "inside": f"벌었지만, {band} 0을 품고 있어 우연과 가르기 어렵습니다.",
    }[verdict]


def _verdict(value: float, low: float, high: float) -> str:
    return "above" if value > high else "below" if value < low else "inside"


def random_pick(
    weight: pd.DataFrame,
    price: pd.DataFrame,
    end: pd.Timestamp,
    cost_bps: float,
    draws: int = DRAWS,
) -> dict:
    """같은 날 같은 비중을 아무 종목에나 주었을 때의 연환산 수익률. 후보를 다 담으면 고른 것이 없어 견주지 않는다."""
    w, ratio = interval_arrays(weight, price, end)
    n = w.shape[1]
    if ((w > 0).sum(axis=1) >= n).all():
        return {"verdict": None, "text": "후보를 모두 담아 고른 종목이 없으므로 견주지 않습니다."}
    years = len(price.loc[weight.index[0] : end]) / 252  # 화면의 연환산 수익률과 같은 셈
    rng = np.random.default_rng(SEED)
    sizes = [min(CHUNK, draws - i) for i in range(0, draws, CHUNK)]
    ends = np.concatenate([growth(shuffled(w, k, rng), ratio, cost_bps)[0] for k in sizes])
    band = (ends ** (1 / years) - 1) * 100
    mine = float((growth(w[None], ratio, cost_bps)[0][0] ** (1 / years) - 1) * 100)
    low, mid, high = (float(x) for x in np.percentile(band, [2.5, 50, 97.5]))
    beaten, verdict = round(float((band < mine).mean() * 100), 1), _verdict(mine, low, high)
    return {
        "candidates": n,
        "draws": draws,
        "strategy_pct": round(mine, 2),
        "low_pct": round(low, 2),
        "mid_pct": round(mid, 2),
        "high_pct": round(high, 2),
        "beaten_pct": beaten,
        "verdict": verdict,
        "text": pick_text(draws, mine, low, high, beaten, verdict),
    }


def excess(nav: pd.Series, bm: pd.Series) -> dict:
    """비교 기준보다 한 해에 얼마나 더 벌었나 — 다 찬 달의 월 수익률 차이 × 12, 분기 단위로 다시 뽑은 95% 구간."""
    a, b = analytics.period_returns(nav, "M"), analytics.period_returns(bm, "M")
    full = a[~a["partial"]].index.intersection(b[~b["partial"]].index)
    gap = (a.loc[full, "ret"] - b.loc[full, "ret"]).astype(float) * 1200
    n = len(gap)
    mean = float(gap.mean()) if n else None
    out = {
        "months": n,
        "mean_pct": round(mean, 2) if n else None,
        "low_pct": None,
        "high_pct": None,
        "verdict": None,
        "text": excess_text(n, mean, None, None, None),
    }
    if n < MIN_MONTHS:
        return out
    by_quarter = gap.groupby(pd.PeriodIndex(gap.index, freq="M").asfreq("Q"))
    total, count = by_quarter.sum().to_numpy(), by_quarter.size().to_numpy()
    pick = np.random.default_rng(SEED).integers(0, len(total), (DRAWS, len(total)))
    means = total[pick].sum(axis=1) / count[pick].sum(axis=1)
    low, high = (float(x) for x in np.percentile(means, [2.5, 97.5]))
    verdict = _verdict(0.0, -high, -low)
    return out | {
        "low_pct": round(low, 2),
        "high_pct": round(high, 2),
        "verdict": verdict,
        "text": excess_text(n, mean, low, high, verdict),
    }


# ---------- 비용 ----------


def cost_levels(cost_bps: float) -> list[float]:
    levels = {0.0, float(cost_bps), HIGH_COST}
    return sorted(levels if len(levels) == 3 else levels | {10.0})


def cost_cases(
    weight: pd.DataFrame, price: pd.DataFrame, end, cost_bps: float, bm: pd.Series | None
) -> list[dict]:
    """같은 비중을 비용만 바꿔 다시 굴린다."""
    out = []
    for level in cost_levels(cost_bps):
        _, nav, m = backtest_result(
            weight=weight.copy(), price=price, end_date=end, cost_bps=level
        )
        out.append(
            {
                "cost_bps": level,
                "final": round(float(nav.iloc[-1]), 2),
                "ann_ret": float(m["ann_returns"]),
                "ann_vol": float(m["ann_volatilities"]),
                "sharpe": float(m["sharpe_ratios"]),
                "mdd": float(m["max_drawdowns"]),
                "yearly": yearly(nav, bm),
            }
        )
    return out


# ---------- 점검표 ----------


def _day(ts) -> str:
    ts = pd.Timestamp(ts)
    return f"{ts.year}년 {ts.month}월 {ts.day}일"


def _future_row(simulate, price, weight) -> tuple[str, str]:
    if simulate is None:
        return "na", "정해 둔 비중으로 나눠 담는 전략이라 시세를 보고 고르지 않습니다."
    r = future_blind(simulate, price, weight)
    if r["changed"]:
        return "caution", (
            f"뒤의 시세를 바꾸자 이미 지난 날의 비중 {r['changed']}건이 달라졌습니다. "
            "그때는 알 수 없던 시세를 썼다는 뜻이라 성적을 믿을 수 없습니다."
        )
    return "ok", (
        f"{r['cuts']}개 시점에서 그날 시세를 다른 값으로 바꾸고 그 뒤를 지운 채 다시 계산했습니다. "
        f"그날까지의 비중 {r['compared']:,}건이 모두 그대로입니다."
    )


def _period_row(price, weight, nav, lookback_months, start, end) -> tuple[str, str]:
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    slack = pd.Timedelta(days=SLACK_DAYS)
    window = price.loc[start:end]
    first, last = weight.index[0], nav.index[-1]
    why = []
    if first - start > slack:
        begins = window.apply(pd.Series.first_valid_index)
        latest = begins.max()
        if latest - start > slack:
            why.append(f"{begins.idxmax()}의 시세가 {_day(latest)}에 시작합니다.")
        if lookback_months and first - latest > slack:
            why.append(f"첫 신호를 만드는 데 앞의 {lookback_months}개월을 썼습니다.")
    if end - last > slack:
        why.append(f"{window.apply(pd.Series.last_valid_index).idxmin()}의 시세가 {_day(last)}에 끝납니다.")
    span = f"{_day(first)}에 처음 사서 {_day(last)}까지입니다."
    if first - start > slack or end - last > slack:
        return "caution", " ".join([f"{_day(start)}부터 {_day(end)}까지를 골랐지만, {span}", *why])
    return "ok", span


def _benchmark_row(weight, benchmark_start) -> tuple[str, str]:
    first = weight.index[0]
    if benchmark_start is None:
        return "caution", "비교 기준의 시세가 없어 견주지 못했습니다."
    if benchmark_start - first > pd.Timedelta(days=SLACK_DAYS):
        return "caution", (
            f"비교 기준은 {_day(benchmark_start)}부터 있습니다. 위의 성적 비교는 두 기간이 달라 맞지 않습니다. "
            "연도별 표에서 둘 다 있는 해끼리 견주세요."
        )
    return "ok", "전략과 같은 날부터 견줍니다."


def _gap_row(price, weight, nav) -> tuple[str, str]:
    held = [c for c in weight.columns if weight[c].fillna(0).ne(0).any()]
    window = price.loc[weight.index[0] : nav.index[-1], held]
    blank = window.isna() & window.ffill().notna() & window.bfill().notna()
    days = int(blank.any(axis=1).sum())
    if not days:
        return "ok", "담은 종목의 시세가 빠진 날이 없습니다."
    names = blank.columns[blank.any()]
    more = f" 외 {len(names) - 1}종목" if len(names) > 1 else ""
    return "caution", f"{names[0]}{more}의 시세가 {days}일 없어 앞날 값으로 이었습니다."


def _dividend_row(return_basis, benchmark) -> tuple[str, str]:
    mine, theirs = return_basis == US_RETURN_BASIS, benchmark in DIVIDEND_BENCHMARKS
    if mine == theirs:
        return "ok", f"전략과 비교 기준 모두 배당을 {'넣었습니다' if mine else '뺐습니다'}."
    if mine:
        return "caution", "전략에는 배당이 들어 있고 비교 기준에는 없습니다. 그만큼 전략에 유리합니다."
    return "caution", "비교 기준에는 배당이 들어 있고 전략에는 없습니다. 그만큼 전략에 불리합니다."


def checks(
    *,
    simulate: Callable[[pd.DataFrame], pd.DataFrame] | None,
    price: pd.DataFrame,
    weight: pd.DataFrame,
    nav: pd.Series,
    algorithm: str,
    lookback_months: int | None,
    start,
    end,
    cost_bps: float,
    return_basis: str,
    benchmark: str,
    benchmark_start: pd.Timestamp | None,
) -> list[dict]:
    """점검표 — 줄마다 key, label, status(ok·caution·na), text."""
    looks = simulate is not None
    w, ratio = interval_arrays(weight, price, nav.index[-1])
    years = max((nav.index[-1] - weight.index[0]).days / 365.25, 1 / 12)
    per_year = float(growth(w[None], ratio, 0.0)[1][0]) / years
    traded = f"한 해 평균 자산의 {per_year:.1f}배를 사고팔았습니다."
    months = int((~analytics.period_returns(nav, "M")["partial"]).sum())
    enough = months >= MIN_MONTHS and len(weight) >= MIN_REBALS
    chosen = "비중도 지금 정한 것입니다. " if algorithm == "custom" else ""
    rows = [
        ("future", "미래 시세를 봤는가", *_future_row(simulate, price, weight)),
        (
            "universe",
            "종목을 언제 골랐는가",
            "caution",
            f"후보 {price.shape[1]}종목은 지금 거래되는 목록에서 고른 것입니다. {chosen}"
            "그사이 사라진 종목이 빠져 있어 성적이 실제보다 좋게 나오기 쉽습니다.",
        ),
        (
            "period",
            "고른 기간을 다 썼는가",
            *_period_row(price, weight, nav, lookback_months if looks else None, start, end),
        ),
        ("benchmark", "비교 기준의 기간", *_benchmark_row(weight, benchmark_start)),
        ("gaps", "시세가 빠진 날", *_gap_row(price, weight, nav)),
        (
            "cost",
            "거래비용",
            *(
                ("ok", f"사고팔 때마다 {cost_bps:g}bp를 뺐습니다. {traded}")
                if cost_bps
                else ("caution", f"비용을 빼지 않았습니다. {traded}")
            ),
        ),
        ("dividends", "배당", *_dividend_row(return_basis, benchmark)),
        (
            "sample",
            "기록의 길이",
            "ok" if enough else "caution",
            f"다 찬 달 {months}개월, 비중을 맞춘 횟수 {len(weight)}번입니다."
            + ("" if enough else " 우연과 가르기에는 짧습니다."),
        ),
    ]
    return [dict(zip(("key", "label", "status", "text"), row)) for row in rows]
