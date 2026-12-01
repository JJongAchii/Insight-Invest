"""E2 국면별 이후 수익률 — 다음 세션 종가 진입·원형 블록 부트스트랩·에피소드 수 (ADR-0039 E2, R41)."""

import json
import math

import numpy as np
import pandas as pd
import pytest

from module.regimes.evaluate import forward
from module.regimes.evaluate.forward import forward_returns
from module.regimes.pit.series import PitSeries
from module.regimes.spec import Cadence
from module.regimes.store import TIMELINE_COLUMNS
from module.regimes.testing import SEED, as_market_series, synthetic_daily_prices


def _frame(decisions, refs, states, mode="realtime"):
    n = len(states)
    return pd.DataFrame(
        {
            "decision_date": pd.to_datetime(list(decisions)),
            "ref_period": list(refs),
            "mode": [mode] * n,
            "state": list(states),
            "score": [0.0] * n,
            "flags": [""] * n,
            "vintage_quality": ["market"] * n,
        }
    )[list(TIMELINE_COLUMNS)]


def _kr_prices(values, start="2001-01-01"):
    """start(2001-01-01 월요일)부터 영업일 종가 — kr_close(d 18:00 KST) 시장 PitSeries."""
    idx = pd.bdate_range(start, periods=len(values))
    return as_market_series("kospi_daily", pd.Series(values, index=idx, dtype="float64"), "KR")


def _us_prices(values, dates):
    """미국 거래일 종가 — us_close(d+1 07:00 KST) 시장 PitSeries."""
    close = pd.Series(values, index=pd.DatetimeIndex(dates), dtype="float64")
    return as_market_series("spx_daily", close, "US")


def _daily_states(px, states):
    """px의 앞 len(states)개 세션마다 그 종가 공표 시각(18:00) 판정."""
    days = pd.DatetimeIndex(px.obs["ref_period"][: len(states)])
    return _frame(days + pd.offsets.Hour(18), days.strftime("%Y-%m-%d"), states)


def _decisions(rows):
    """(판정 시각, 상태) 목록을 realtime 행으로 — ref_period는 판정 시각의 날짜(일간 형식)."""
    stamps = pd.DatetimeIndex(pd.to_datetime([ts for ts, _ in rows]))
    return _frame(stamps, stamps.strftime("%Y-%m-%d"), [state for _, state in rows])


def _month_ends(px):
    days = pd.DatetimeIndex(px.obs["ref_period"])
    return pd.Series(days, index=days.to_period("M")).groupby(level=0).max()


def _monthly_states(px, months, states):
    """months("YYYY-MM")마다 그 달 마지막 세션 종가의 공표 시각(18:00) 판정 — 월간 모델 행."""
    ends = _month_ends(px)
    days = pd.DatetimeIndex([ends[pd.Period(m, "M")] for m in months])
    return _frame(days + pd.offsets.Hour(18), list(months), states)


def _runs(lengths, labels=("bull", "bear")):
    return [labels[i % len(labels)] for i, n in enumerate(lengths) for _ in range(n)]


PX = as_market_series("kospi_daily", synthetic_daily_prices("2001-01-01", "2004-12-31"), "KR")
TL = _daily_states(PX, _runs([50] * 20))  # 세션 1,045개 중 앞 1,000개 판정, 강세·약세 50행씩 번갈아
HAND = [100, 101, 103, 102, 105, 106, 108]  # d0..d6
HAND_STATES = ["bull", "bull", "bear", "bear", "bull"]  # d0..d4 18:00 판정


def _reference_ci(values, block, n_boot, seed=SEED):
    """원형 블록 부트스트랩을 정의대로 적은 느린 판. 블록 시작점은 default_rng(seed).integers(0, n, (n_boot, k))이고
    k = ceil(n / block)개 블록을 이어 붙여 앞 n개를 쓴다."""
    n = len(values)
    k = math.ceil(n / block)
    starts = np.random.default_rng(seed).integers(0, n, size=(n_boot, k))
    means = [
        sum([values[(s + j) % n] for s in row for j in range(block)][:n]) / n for row in starts
    ]
    return [float(q) for q in np.percentile(means, [5, 95])]


def _leaves(node):
    if isinstance(node, dict):
        for key, value in node.items():
            yield key
            yield from _leaves(value)
    elif isinstance(node, list):
        for value in node:
            yield from _leaves(value)
    else:
        yield node


def test_e2_entry_is_next_session_and_hand_means():
    px = _kr_prices(HAND)
    tl = _daily_states(px, HAND_STATES)
    r = forward_returns(tl, px, horizons=(1,), n_boot=200)
    assert round(r["bull"][1]["mean"], 4) == 0.9654  # (103/101, 102/103, 108/106) − 1 평균
    assert round(r["bear"][1]["mean"], 4) == 1.9468  # (105/102, 106/105) − 1 평균
    assert r["bull"][1]["n_episodes"] == 2 and r["bull"][1]["insufficient"] is True


def test_e2_us_decision_waits_for_us_session():
    # 미국 d 종가 판정은 d+1 07:00 KST → 진입은 d 다음 미국 세션 종가
    px = _us_prices([100, 110, 121], ["2008-10-30", "2008-10-31", "2008-11-03"])
    tl = _decisions([("2008-10-31 07:00", "bull")])  # d0 = 10-30 종가 판정
    r = forward_returns(tl, px, horizons=(1,), n_boot=50)
    assert round(r["bull"][1]["mean"], 4) == 10.0  # 진입 10-31(110) → 청산 11-03(121)


def test_e2_bootstrap_is_deterministic():
    a = forward_returns(TL, PX, horizons=(21,), n_boot=300)
    b = forward_returns(TL, PX, horizons=(21,), n_boot=300)
    assert a["bull"][21]["ci90"] == b["bull"][21]["ci90"]
    lo, hi = a["bull"][21]["ci90"]
    assert lo < a["bull"][21]["mean"] < hi


def test_e2_hand_statistics_and_unconditional():
    px = _kr_prices(HAND)
    r = forward_returns(_daily_states(px, HAND_STATES), px, horizons=(1,), n_boot=200)
    bull, bear, every = r["bull"][1], r["bear"][1], r["all"][1]
    assert round(bull["median"], 4) == 1.8868  # 108/106 − 1
    assert round(bull["hit_rate"], 4) == 66.6667  # 세 진입 중 둘이 r > 0
    assert round(bull["std"], 4) == 1.6775  # ddof=1
    assert round(every["mean"], 4) == 1.3579  # 다섯 진입 전체(무조건)
    assert round(bull["diff_vs_all"], 4) == -0.3926
    assert round(bear["diff_vs_all"], 4) == 0.5888
    assert every["diff_vs_all"] is None
    assert (bear["n_obs"], bear["n_episodes"], bear["hit_rate"]) == (2, 1, 100.0)
    assert (every["n_obs"], every["n_episodes"], every["insufficient"]) == (5, 3, False)
    assert (r["entry_rule"], r["price_kind"], r["note"]) == (
        "next_session_close",
        "price_index",
        None,
    )


def test_e2_single_state_diff_is_null():
    px = _kr_prices(HAND)
    r = forward_returns(_daily_states(px, ["bull"] * 5), px, horizons=(1,), n_boot=100)
    assert r["note"] == "single_state"
    assert r["bull"][1]["diff_vs_all"] is None
    assert r["all"][1] == r["bull"][1]  # 무조건 = 그 상태 하나(같은 진입·같은 시드)
    # 두 상태가 있어도 그 기간에 유효한 진입이 있는 상태가 하나면 차이는 null이다
    r2 = forward_returns(_daily_states(px, ["bull"] * 4 + ["bear"]), px, horizons=(2,), n_boot=100)
    assert r2["note"] is None
    assert r2["bear"][2]["n_obs"] == 0 and r2["bear"][2]["mean"] is None
    assert r2["bull"][2]["n_obs"] == 4 and r2["bull"][2]["diff_vs_all"] is None
    json.dumps(r, allow_nan=False)
    json.dumps(r2, allow_nan=False)


def test_e2_partial_horizon_is_excluded():
    px = _kr_prices(HAND)
    r = forward_returns(_daily_states(px, HAND_STATES), px, horizons=(2, 6), n_boot=100)
    # h=2: d4 판정은 진입 d5에서 두 세션 뒤(d7)가 없어 빠지고, 두 번째 강세 에피소드는 진입이 없다
    assert (r["bull"][2]["n_obs"], r["bull"][2]["n_episodes"]) == (2, 1)
    assert round(r["bull"][2]["mean"], 4) == 1.4659  # (102/101, 105/103) − 1 평균
    assert round(r["bear"][2]["mean"], 4) == 3.3894  # (106/102, 108/105) − 1 평균
    assert r["all"][2]["n_obs"] == 4
    # h=6: 어느 판정도 진입 뒤 여섯 세션이 없다
    for key in ("bull", "bear", "all"):
        cell = r[key][6]
        assert (cell["n_obs"], cell["n_episodes"], cell["insufficient"]) == (0, 0, True)
        for field in ("mean", "median", "hit_rate", "std", "diff_vs_all", "ci90"):
            assert cell[field] is None
    json.dumps(r, allow_nan=False)


def test_e2_decision_before_price_history_has_no_entry():
    # 가격 이력 시작(2001-01-01 종가, 18:00 공표) 전 판정은 다음 세션을 알 수 없다 — 평가 표본 밖(E0.3)
    px = _kr_prices([100, 101, 103, 102])
    tl = _decisions([("2000-12-29 18:00", "bull"), ("2001-01-01 18:00", "bull")])
    r = forward_returns(tl, px, horizons=(1,), n_boot=10)
    assert r["bull"][1]["n_obs"] == 1
    assert r["bull"][1]["mean"] == pytest.approx((103 / 101 - 1) * 100)


@pytest.mark.parametrize("i", [0, 1, 2, 10, 250, 900])
def test_e2_closes_known_at_decision_never_enter(i):
    """판정 시각까지 공표된 종가(판정 세션 종가 포함)를 뒤집고 키워도 그 판정의 이후 수익률은 같다."""
    tl = TL.iloc[[i]]
    state = tl["state"].iloc[0]
    base = forward_returns(tl, PX, horizons=(21,), n_boot=10)[state][21]["mean"]
    obs = PX.obs.copy()
    known = (obs["available_at"] <= tl["decision_date"].iloc[0]).to_numpy()
    assert known.sum() == i + 1
    values = obs["value"].to_numpy(copy=True)
    values[known] = values[known][::-1] * 5.0 + 1000.0
    moved = forward_returns(tl, PitSeries(PX.series_id, obs.assign(value=values)), horizons=(21,))
    assert moved[state][21]["mean"] == base
    # 대조: 진입 세션(판정 다음 세션) 종가를 바꾸면 수익률이 바뀐다
    values[i + 1] *= 1.1
    entry = forward_returns(tl, PitSeries(PX.series_id, obs.assign(value=values)), horizons=(21,))
    assert entry[state][21]["mean"] != base


def test_e2_monthly_gap_breaks_episodes():
    px = _kr_prices(np.linspace(100.0, 150.0, 300), start="2020-01-01")
    gap = _monthly_states(px, ["2020-01", "2020-02", "2020-04", "2020-05"], ["bull"] * 4)
    run = _monthly_states(px, ["2020-01", "2020-02", "2020-03", "2020-04"], ["bull"] * 4)
    assert forward_returns(gap, px, horizons=(21,), n_boot=50)["bull"][21]["n_episodes"] == 2
    assert forward_returns(run, px, horizons=(21,), n_boot=50)["bull"][21]["n_episodes"] == 1


def test_e2_daily_bootstrap_matches_reference():
    # 일간 블록 = h관측, 판정일 순 진입 수익률
    close = PX.obs["value"].to_numpy()
    states = TL["state"].to_numpy()
    bull = [(close[i + 22] / close[i + 1] - 1) * 100 for i in range(len(TL)) if states[i] == "bull"]
    r = forward_returns(TL, PX, horizons=(21,), n_boot=300)
    assert r["bull"][21]["n_obs"] == len(bull) == 500
    assert r["bull"][21]["ci90"] == pytest.approx(_reference_ci(bull, 21, 300), rel=1e-9)


def test_e2_monthly_block_is_ceil_h_over_21():
    # 월간 블록 = ceil(42/21) = 2관측 — 일간 규칙(42관측)이면 진입 21개를 한 블록이 덮어 구간이 없다
    months = [str(p) for p in pd.period_range("2001-01", "2004-06", freq="M")]
    states = _runs([3] * 14)
    tl = _monthly_states(PX, months, states)
    close = PX.obs["value"].to_numpy()
    at = {day: n for n, day in enumerate(pd.DatetimeIndex(PX.obs["ref_period"]))}
    ends = _month_ends(PX)
    bull = []
    for month, state in zip(months, states):
        entry = at[ends[pd.Period(month, "M")]] + 1
        if state == "bull":
            bull.append((close[entry + 42] / close[entry] - 1) * 100)
    r = forward_returns(tl, PX, horizons=(42,), n_boot=300)
    assert r["bull"][42]["n_obs"] == len(bull) == 21
    assert r["bull"][42]["ci90"] == pytest.approx(_reference_ci(bull, 2, 300), rel=1e-9)
    # 실행기는 명세의 cadence(enum)를 그대로 넘길 수 있다
    assert forward_returns(tl, PX, horizons=(42,), n_boot=300, cadence=Cadence.MONTHLY) == r


def test_e2_chunked_draws_match_single_draw(monkeypatch):
    # 블록 시작점을 여러 번에 나눠 뽑아도(메모리 상한) 같은 시드면 같은 구간이다
    whole = forward_returns(TL, PX, horizons=(21,), n_boot=300)
    monkeypatch.setattr(
        forward, "_MAX_DRAWS", 1000
    )  # 진입 500개·블록 21 → 24블록, 41회씩 나눠 뽑는다
    assert forward_returns(TL, PX, horizons=(21,), n_boot=300) == whole


def test_e2_hit_rate_counts_gains_only():
    px = _kr_prices([100, 100, 100, 110])
    r = forward_returns(_daily_states(px, ["bull", "bull"]), px, horizons=(1,), n_boot=10)
    assert r["bull"][1]["hit_rate"] == 50.0  # 0%(100 → 100)는 상승이 아니다, 10%(100 → 110)만 r > 0


def test_e2_ci_is_null_when_one_block_spans_all_entries():
    px = _kr_prices(HAND)
    r = forward_returns(_daily_states(px, HAND_STATES), px, horizons=(2,), n_boot=100)
    # 상태마다 진입 2개 ≤ 블록 2관측 → 모든 재표집이 같은 진입의 회전이라 구간을 내지 않는다
    assert r["bull"][2]["ci90"] is None and r["bear"][2]["ci90"] is None
    lo, hi = r["all"][2]["ci90"]  # 진입 4개 > 블록 2관측
    assert lo < hi


def test_e2_output_is_plain_json():
    r = forward_returns(TL, PX, n_boot=200)  # 기본 기간 21·63·126·252
    assert list(r) == ["bull", "bear", "all", "entry_rule", "price_kind", "note"]
    assert list(r["bull"]) == [21, 63, 126, 252]
    assert r["bull"][252]["n_obs"] > 252 and r["bull"][252]["ci90"] is not None
    assert {type(v) for v in _leaves(r)} <= {str, int, float, bool, type(None)}
    json.dumps(r, allow_nan=False)


def test_e2_empty_lane():
    r = forward_returns(TL.iloc[0:0], PX, horizons=(21,), n_boot=10)
    assert list(r) == ["all", "entry_rule", "price_kind", "note"]
    assert r["all"][21]["n_obs"] == 0 and r["all"][21]["mean"] is None
    json.dumps(r, allow_nan=False)


def test_e2_reads_realtime_rows_only():
    px = _kr_prices(HAND)
    days = pd.DatetimeIndex(px.obs["ref_period"][:2])
    revised = _frame(days + pd.offsets.Hour(18), days.strftime("%Y-%m-%d"), ["bull"] * 2, "revised")
    with pytest.raises(ValueError, match="realtime"):
        forward_returns(revised, px, horizons=(1,), n_boot=10)


def test_e2_cadence_must_match_ref_period():
    px = _kr_prices(HAND)
    tl = _daily_states(px, HAND_STATES)
    inferred = forward_returns(tl, px, horizons=(1,), n_boot=50)
    assert forward_returns(tl, px, horizons=(1,), n_boot=50, cadence="daily") == inferred
    with pytest.raises(ValueError, match="monthly"):
        forward_returns(tl, px, horizons=(1,), n_boot=50, cadence="monthly")
    with pytest.raises(ValueError, match="cadence"):
        forward_returns(tl, px, horizons=(1,), n_boot=50, cadence="weekly")
