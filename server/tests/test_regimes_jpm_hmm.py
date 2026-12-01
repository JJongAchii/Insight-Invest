"""jpm_hmm — J.P. Morgan (2017) 2상태 Gaussian HMM. EM·filter·smooth 순수 함수와 월말 확장창 재추정 모델
(실시간 filtered 판정·사후 smoothed 이력·체크포인트 이어받기·증분)."""

import json

import numpy as np
import pandas as pd
import pytest

from module.regimes import registry
from module.regimes.engine import (
    BudgetExceeded,
    ComputeContext,
    ModelOutput,
    RunOptions,
    run_engine,
    validate_indicators,
    validate_timeline,
    validate_variants,
)
from module.regimes.models import hmm
from module.regimes.models.hmm import (
    MIN_OBS,
    VAR_FLOOR,
    HmmParams,
    filter_prob_up,
    fit_gaussian_hmm,
    smooth_prob_up,
)
from module.regimes.pit.calendar import last_session_of_month
from module.regimes.pit.loaders import InputMissing
from module.regimes.spec import Cadence, Evidence, Kind
from module.regimes.store import INDICATOR_COLUMNS, TIMELINE_COLUMNS, RegimeStore
from module.regimes.testing import (
    SEED,
    as_market_series,
    run_model,
    synthetic_regime_prices,
    synthetic_two_state_returns,
)

# 재추정일은 거래소 달력으로 정한다 — exchange_calendars 내부의 numpy 경고는 이 파일의 검사 대상이 아니다
pytestmark = pytest.mark.filterwarnings(
    "ignore:.*generic. unit:DeprecationWarning:exchange_calendars"
)

# Nystrup et al. (2020) 표 1 — 강세(μ .0006·σ .0078)·약세(μ −.0008·σ .0174), 유지확률 0.9979·0.9880
NYSTRUP = {"mu": (0.0006, -0.0008), "sigma": (0.0078, 0.0174), "stay": (0.9979, 0.9880)}
_KEY = {"KR": "kospi_daily", "US": "spx_daily"}
_JPM_PDF = (
    "https://faculty.sites.uci.edu/pjorion/files/2018/05/JPM-2017-MachineLearningInvestments.pdf"
)


def _prices(start="2000-01-03", periods=1100):
    """국면이 갈리는 합성 영업일 종가 — 2000-01-03부터면 첫 재추정이 2002-11-29, 16번 재추정한다."""
    return synthetic_regime_prices(start, periods)


def _returns(prices):
    values = prices.to_numpy(dtype="float64")
    return np.log(values[1:] / values[:-1])


def _ctx(region="KR", prior=None, deadline=None, clock=lambda: 0.0):
    return ComputeContext(region=region, prior=prior, deadline=deadline, clock=clock)


def _compute(prices, region="KR", **ctx):
    """엔진처럼 ctx를 넘겨 한 번 계산하고 엔진 계약으로 검사한다."""
    model = registry.get_model("jpm_hmm")
    key = _KEY[region]
    out = model.compute({key: as_market_series(key, prices, region)}, _ctx(region, **ctx))
    assert out.complete
    validate_timeline(out.timeline, model.spec)
    validate_indicators(out.indicators, model.spec)
    validate_variants(out.variants, model.spec)
    return out


def _lane(out, mode):
    tl = out.timeline
    return tl[tl["mode"] == mode].reset_index(drop=True)


def _refit_of(flags):
    assert flags.startswith("refit=") and "," not in flags
    return flags[len("refit=") :]


def _json(params):
    """엔진·저장소를 거친 것처럼 JSON으로 왕복한다."""
    return json.loads(json.dumps(params))


def _empty(columns):
    return pd.DataFrame({c: [] for c in columns})


def _assert_same(a: ModelOutput, b: ModelOutput, check_dtype=True):
    """timeline·indicators·params가 같다 — 점수·값·실수 모수는 rtol 1e-12, 나머지는 정확히."""
    for name, value in (("timeline", "score"), ("indicators", "value")):
        left = getattr(a, name).reset_index(drop=True)
        right = getattr(b, name).reset_index(drop=True)
        pd.testing.assert_frame_equal(
            left.drop(columns=value), right.drop(columns=value), check_dtype=check_dtype
        )
        np.testing.assert_allclose(
            left[value].to_numpy(dtype="float64"),
            right[value].to_numpy(dtype="float64"),
            rtol=1e-12,
            atol=0.0,
        )
    assert list(a.params) == list(b.params)
    for refit, body in a.params.items():
        other = b.params[refit]
        assert body.keys() == other.keys()
        for field, value in body.items():
            if isinstance(value, float):
                np.testing.assert_allclose(value, other[field], rtol=1e-12, atol=0.0)
            else:
                assert value == other[field], (refit, field)


def _params(**overrides):
    base = dict(
        mu_up=0.0006,
        mu_down=-0.0008,
        sigma_up=0.0078,
        sigma_down=0.0174,
        p_uu=0.9979,
        p_dd=0.9880,
        pi_up=0.5,
        loglik=0.0,
        iterations=0,
        n_obs=0,
    )
    return HmmParams(**{**base, **overrides})


# ---- EM·filter·smooth -----------------------------------------------------------------------------


def test_fit_recovers_two_regimes():
    x, states = synthetic_two_state_returns(4000, seed=SEED, **NYSTRUP)
    theta = fit_gaussian_hmm(x, None)
    assert theta.mu_up > theta.mu_down
    assert theta.sigma_down > theta.sigma_up
    accuracy = np.mean((filter_prob_up(x, theta) > 0.5) == (states == 0))  # 상태 0 = 강세(Up)
    assert accuracy >= 0.85
    assert theta.n_obs == 4000 and 0 < theta.iterations < 500
    assert np.isfinite(theta.loglik)


def test_filter_ignores_future():
    x, _ = synthetic_two_state_returns(2000, seed=SEED, **NYSTRUP)
    theta = fit_gaussian_hmm(x[:1500], None)
    full = filter_prob_up(x, theta)
    for t in (1, 2, 21, 500, 1499, 1999):
        np.testing.assert_allclose(filter_prob_up(x[:t], theta), full[:t], rtol=1e-12, atol=0.0)


def test_smooth_uses_the_whole_sample_and_ends_at_the_filter():
    x, _ = synthetic_two_state_returns(1200, seed=SEED, **NYSTRUP)
    theta = fit_gaussian_hmm(x, None)
    smoothed, filtered = smooth_prob_up(x, theta), filter_prob_up(x, theta)
    assert smoothed.shape == filtered.shape == x.shape
    assert ((smoothed >= 0.0) & (smoothed <= 1.0)).all()
    np.testing.assert_allclose(smoothed[-1], filtered[-1], rtol=1e-12)  # 마지막 관측은 같다
    assert not np.allclose(smoothed[:-1], filtered[:-1])  # 그 앞은 뒤의 관측을 쓴다


def test_fit_orders_states_whatever_the_start():
    # 레이블 뒤바뀜: Up·Down 시작값을 바꿔 줘도 결과는 평균이 큰 상태가 Up이다
    x, _ = synthetic_two_state_returns(4000, seed=SEED, **NYSTRUP)
    plain = fit_gaussian_hmm(x, _params())
    start = _params(
        mu_up=-0.0008, mu_down=0.0006, sigma_up=0.0174, sigma_down=0.0078, p_uu=0.9880, p_dd=0.9979
    )
    swapped = fit_gaussian_hmm(x, start)
    assert swapped.mu_up > swapped.mu_down and plain.mu_up > plain.mu_down
    for field in ("mu_up", "mu_down", "sigma_up", "sigma_down", "p_uu", "p_dd"):
        assert getattr(swapped, field) == pytest.approx(getattr(plain, field), rel=1e-4)


def test_state_order_tie_prefers_the_smaller_sigma():
    # 평균이 같으면 표준편차가 작은 상태가 Up이다 — 유지확률·첫 확률도 같이 바꾼다
    tied = hmm._ordered(_params(mu_up=0.001, mu_down=0.001, sigma_up=0.02, sigma_down=0.01))
    assert (tied.sigma_up, tied.sigma_down) == (0.01, 0.02)
    assert (tied.p_uu, tied.p_dd, tied.pi_up) == (0.9880, 0.9979, 0.5)
    lower = hmm._ordered(_params(mu_up=-0.001, mu_down=0.002, pi_up=0.25))
    assert (lower.mu_up, lower.mu_down, lower.pi_up) == (0.002, -0.001, 0.75)
    same = _params()
    assert hmm._ordered(same) == same


def test_fit_floors_a_collapsed_variance():
    # 수익률이 정확히 0인 구간을 한 상태가 차지하면 그 분산은 0으로 무너진다 — 하한 1e-10에서 멈춘다
    noise, _ = synthetic_two_state_returns(800, seed=SEED, **NYSTRUP)
    x = np.concatenate([np.zeros(400), noise])
    theta = fit_gaussian_hmm(x, _params(mu_up=0.0, sigma_up=0.001, mu_down=0.0, sigma_down=0.01))
    assert min(theta.sigma_up, theta.sigma_down) == pytest.approx(np.sqrt(VAR_FLOOR), rel=1e-12)
    assert np.isfinite(theta.loglik)
    assert np.isfinite(filter_prob_up(x, theta)).all()


def test_fit_returns_the_last_iterate_at_max_iter():
    # 수렴하지 않으면 max_iter번째 갱신의 모수를 돌려준다(iterations = max_iter). EM은 우도를 낮추지 않는다
    x, _ = synthetic_two_state_returns(3000, seed=SEED, **NYSTRUP)
    start = _params(p_uu=0.9, p_dd=0.9)
    one, two = fit_gaussian_hmm(x, start, max_iter=1), fit_gaussian_hmm(x, start, max_iter=2)
    assert (one.iterations, two.iterations) == (1, 2)
    assert two.loglik >= one.loglik
    assert one.mu_up != two.mu_up
    converged = fit_gaussian_hmm(x, start)
    assert converged.iterations < 500 and converged.loglik >= two.loglik


def test_hmm_params_json_round_trip_is_exact():
    x, _ = synthetic_two_state_returns(1500, seed=SEED, **NYSTRUP)
    theta = fit_gaussian_hmm(x, None)
    body = theta.to_json()
    assert list(body) == [
        "mu_up",
        "mu_down",
        "sigma_up",
        "sigma_down",
        "p_uu",
        "p_dd",
        "pi_up",
        "loglik",
        "iterations",
        "n_obs",
    ]
    assert HmmParams.from_json(_json(body)) == theta  # 실수가 비트까지 같다
    with pytest.raises(ValueError, match="jpm_hmm"):
        HmmParams.from_json({**body, "extra": 1})
    with pytest.raises(ValueError, match="jpm_hmm"):
        HmmParams.from_json({k: v for k, v in body.items() if k != "p_dd"})
    with pytest.raises(ValueError, match="jpm_hmm"):
        HmmParams.from_json({**body, "sigma_up": "0.01"})


def test_fit_rejects_too_short_or_bad_input():
    with pytest.raises(ValueError, match="관측"):
        fit_gaussian_hmm(np.zeros(10), None)
    with pytest.raises(ValueError, match="유한"):
        fit_gaussian_hmm(np.array([0.01, np.nan] * 50), _params())


# ---- jpm_hmm 모델: 재추정 일정 ---------------------------------------------------------------------


def _first_month_end_on_or_after(region, day):
    month = pd.Period(day, freq="M")
    while True:
        session = last_session_of_month(region, month)
        if session is not None and session >= day:
            return session
        month += 1


def test_jpm_hmm_no_rows_before_min_obs():
    prices = _prices()
    out = run_model("jpm_hmm", {"kospi_daily": prices}, "KR")
    realtime = _lane(out, "realtime")
    day_of_756th = prices.index[MIN_OBS]  # 수익률 r_i는 i번째 종가의 날 — 756번째 수익률의 날
    first = _first_month_end_on_or_after("KR", day_of_756th)
    assert realtime["ref_period"].iloc[0] == first.strftime("%Y-%m-%d") == "2002-11-29"
    assert realtime["decision_date"].iloc[0] == first + pd.offsets.Hour(18)
    assert realtime["decision_date"].iloc[0] > day_of_756th
    assert min(out.params) == "2002-11-29" and out.params["2002-11-29"]["n_obs"] >= MIN_OBS


def test_jpm_hmm_rows_use_params_fitted_on_or_before_decision():
    prices = _prices()
    out = run_model("jpm_hmm", {"kospi_daily": prices}, "KR")
    realtime = _lane(out, "realtime")
    refits = sorted(out.params)
    for ref, flags in zip(realtime["ref_period"], realtime["flags"]):
        refit = _refit_of(flags)
        assert refit <= ref
        assert refit == max(r for r in refits if r <= ref)  # 그날 쓸 수 있는 가장 늦은 재추정
    assert len(refits) == 16 and set(map(_refit_of, realtime["flags"])) == set(refits)


def test_jpm_hmm_us_first_refit_is_the_last_trading_day_of_january_1975():
    # 원문: 1971년 4월부터의 일간 수익률, 1975년 1월부터 추정(R26). 관측이 756개를 넘은 1974년에는 적합하지
    # 않는다. 표본은 1971-04-01 수익률(1971-03-31 종가 대비)부터다
    prices = synthetic_regime_prices("1970-06-01", periods=1300)  # ~1975-05
    out = run_model("jpm_hmm", {"spx_daily": prices}, "US")
    realtime, revised = _lane(out, "realtime"), _lane(out, "revised")
    assert min(out.params) == "1975-01-31"
    assert realtime["ref_period"].iloc[0] == "1975-01-31"
    assert realtime["flags"].iloc[0] == "refit=1975-01-31"
    assert realtime["decision_date"].iloc[0] == pd.Timestamp("1975-02-01 07:00")
    assert revised["ref_period"].iloc[0] == "1971-04-01"
    in_sample = (prices.index >= "1971-04-01") & (prices.index <= "1975-01-31")
    assert out.params["1975-01-31"]["n_obs"] == int(in_sample.sum()) > MIN_OBS


def test_jpm_hmm_us_short_history_waits_for_min_obs():
    # 장기 이력이 없는(1971-04보다 늦게 시작하는) 미국 자료는 KR과 같은 756개 하한으로 첫 적합을 정한다
    prices = _prices()
    out = run_model("jpm_hmm", {"spx_daily": prices}, "US")
    first = _first_month_end_on_or_after("US", prices.index[MIN_OBS])
    assert min(out.params) == first.strftime("%Y-%m-%d")
    assert _lane(out, "realtime")["ref_period"].iloc[0] == first.strftime("%Y-%m-%d")


def test_jpm_hmm_refits_on_the_exchange_calendar_last_session():
    # 재추정일은 거래소 달력의 그달 마지막 거래일이다 — 판정 때 알 수 있는 날. XKRX는 2000-12-26이 12월 마지막
    # 거래일이고(연말 휴장) 합성 영업일 자료에는 12-27~29가 있다. 그 사흘은 12-26 모수를 쓴다
    prices = synthetic_regime_prices("1997-06-02", periods=1000)  # ~2001-03
    out = _compute(prices)
    assert "2000-12-26" in out.params
    assert not {"2000-12-27", "2000-12-28", "2000-12-29"} & set(out.params)
    realtime = _lane(out, "realtime").set_index("ref_period")
    for day in ("2000-12-26", "2000-12-27", "2000-12-28", "2000-12-29"):
        assert realtime.loc[day, "flags"] == "refit=2000-12-26"
    assert realtime.loc["2000-12-22", "flags"] == "refit=2000-11-30"


def test_jpm_hmm_month_without_observations_skips_its_refit():
    # 한 달 내내 자료가 없으면 그달은 재추정하지 않고 직전 모수를 다음 재추정일 전까지 쓴다
    prices = _prices()
    gapped = prices[(prices.index < "2003-05-01") | (prices.index > "2003-05-31")]
    out = _compute(gapped)
    assert not any(r.startswith("2003-05") for r in out.params)
    assert {"2003-04-30", "2003-06-30"} <= set(out.params)
    realtime = _lane(out, "realtime").set_index("ref_period")
    assert realtime.loc["2003-06-02", "flags"] == "refit=2003-04-30"
    assert realtime.loc["2003-06-30", "flags"] == "refit=2003-06-30"


# ---- 실시간·사후 이력과 지표(R27) -------------------------------------------------------------------


def test_jpm_hmm_realtime_rows_are_filtered_with_the_refit_in_force():
    prices = _prices()
    x = _returns(prices)
    out = _compute(prices)
    realtime = _lane(out, "realtime")
    position = {day: i for i, day in enumerate(prices.index[1:].strftime("%Y-%m-%d"))}
    for row in realtime.itertuples():
        theta = HmmParams.from_json(out.params[_refit_of(row.flags)])
        i = position[row.ref_period]
        expected = filter_prob_up(x[: i + 1], theta)[-1]  # 표본 시작부터 그날까지만
        assert row.score == pytest.approx(expected, rel=1e-12, abs=0.0)
        assert row.state == ("up" if expected > 0.5 else "down")
    closes = pd.DatetimeIndex(pd.to_datetime(realtime["ref_period"]))
    assert (realtime["decision_date"] == closes + pd.offsets.Hour(18)).all()  # KR 종가 공표 18:00
    assert set(realtime["vintage_quality"]) == {"market"}
    # 지표 p_up = 실시간 filtered P(Up), 날짜는 그 행의 거래일
    ind = out.indicators
    assert set(ind["indicator"]) == {"p_up"} and set(ind["mode"]) == {"realtime"}
    assert ind["date"].dt.strftime("%Y-%m-%d").tolist() == realtime["ref_period"].tolist()
    np.testing.assert_array_equal(ind["value"].to_numpy(), realtime["score"].to_numpy())


def test_jpm_hmm_revised_lane_smooths_every_return_with_the_latest_refit():
    prices = _prices()
    out = _compute(prices)
    revised = _lane(out, "revised")
    latest = HmmParams.from_json(out.params[max(out.params)])
    smoothed = smooth_prob_up(_returns(prices), latest)
    np.testing.assert_allclose(revised["score"].to_numpy(), smoothed, rtol=1e-12, atol=0.0)
    assert revised["ref_period"].tolist() == prices.index[1:].strftime("%Y-%m-%d").tolist()
    # 사후 행의 판정 시각은 그날 종가의 공표 시각(시간축 위치, R14)
    assert (revised["decision_date"] == prices.index[1:] + pd.offsets.Hour(18)).all()
    assert revised["state"].tolist() == np.where(smoothed > 0.5, "up", "down").tolist()
    assert set(revised["flags"]) == {""} and set(revised["vintage_quality"]) == {"market"}


def test_jpm_hmm_has_no_rows_before_its_first_refit():
    out = run_model("jpm_hmm", {"kospi_daily": _prices(periods=700)}, "KR")
    assert out.timeline.empty and out.indicators.empty and out.params == {}


def test_jpm_hmm_rejects_non_positive_prices():
    prices = _prices(periods=60)
    prices.iloc[10] = 0.0
    with pytest.raises(ValueError, match="양수"):
        run_model("jpm_hmm", {"kospi_daily": prices}, "KR")


# ---- 체크포인트·증분(R5) --------------------------------------------------------------------------


class _Ticks:
    """compute 안에서 부를 때마다 1씩 느는 가짜 clock — 새 재추정 앞에서만 부른다."""

    def __init__(self, start=0.0):
        self.t = start - 1.0

    def __call__(self):
        self.t += 1.0
        return self.t


def test_jpm_hmm_checkpoint_then_resume_equals_single_run():
    prices = _prices()
    single = _compute(prices)
    with pytest.raises(BudgetExceeded) as stopped:
        _compute(prices, deadline=3.0, clock=_Ticks())  # 넷째 재추정 앞에서 clock = 3 ≥ 3
    partial = stopped.value.partial
    assert sorted(partial.params) == sorted(single.params)[:3]
    assert str(stopped.value) == f"3/{len(single.params)} 재추정"
    prior = ModelOutput(
        _empty(TIMELINE_COLUMNS),
        _empty(INDICATOR_COLUMNS),
        params=_json(partial.params),
        complete=False,
    )
    resumed = _compute(prices, prior=prior)
    _assert_same(resumed, single)


def test_jpm_hmm_deadline_after_the_last_refit_still_completes():
    prices = _prices()
    single = _compute(prices)
    # 마지막 재추정 앞의 clock = 15 < 16 — 재추정을 모두 마치면 남은 계산(filter·smooth)은 끊지 않는다
    done = _compute(prices, deadline=float(len(single.params)), clock=_Ticks())
    _assert_same(done, single)


def test_jpm_hmm_incremental_without_new_refits_ignores_a_passed_deadline():
    prices = _prices()
    single = _compute(prices)
    prior = ModelOutput(single.timeline.copy(), _empty(INDICATOR_COLUMNS), _json(single.params))
    again = _compute(prices, prior=prior, deadline=0.0, clock=_Ticks(start=100.0))
    _assert_same(again, single)


def _count_fits(monkeypatch):
    calls = []
    real = hmm.fit_gaussian_hmm

    def counting(x, init, *args, **kwargs):
        calls.append(len(x))
        return real(x, init, *args, **kwargs)

    monkeypatch.setattr(hmm, "fit_gaussian_hmm", counting)
    return calls


@pytest.mark.parametrize(
    "first_end,second_end,new_fits",
    [
        ("2003-06-17", "2003-06-20", 0),  # 월말이 아닌 날 → 새 날만 filter
        (
            "2003-06-27",
            "2003-07-03",
            1,
        ),  # 6월 마지막 거래일(06-30)을 지나친 뒤 → 그날까지로 1회 적합
        ("2003-06-20", "2003-06-20", 0),  # 새 자료가 없다
        ("2003-01-28", "2003-04-03", 3),  # 놓친 월말 셋
    ],
)
def test_jpm_hmm_incremental_matches_rebuild(monkeypatch, first_end, second_end, new_fits):
    prices = _prices()
    earlier = _compute(prices[:first_end])
    prior = ModelOutput(earlier.timeline.copy(), _empty(INDICATOR_COLUMNS), _json(earlier.params))
    fits = _count_fits(monkeypatch)
    incremental = _compute(prices[:second_end], prior=prior)
    assert len(fits) == new_fits  # prior.params에 있는 재추정일은 다시 적합하지 않는다
    rebuild = _compute(prices[:second_end])
    _assert_same(incremental, rebuild)


def test_jpm_hmm_incremental_keeps_prior_realtime_rows():
    # 증분은 이미 낸 실시간 행(마지막 판정까지)을 다시 계산하지 않고 그대로 둔다 — 지표 p_up도 그 행에서 온다
    prices = _prices()
    earlier = _compute(prices[:"2003-06-20"])
    timeline = earlier.timeline.copy()
    first = timeline.index[timeline["mode"] == "realtime"][0]
    timeline.loc[first, ["score", "state"]] = [0.123456, "down"]
    prior = ModelOutput(timeline, _empty(INDICATOR_COLUMNS), _json(earlier.params))
    later = _compute(prices[:"2003-07-03"], prior=prior)
    realtime = _lane(later, "realtime")
    assert (realtime["score"].iloc[0], realtime["state"].iloc[0]) == (0.123456, "down")
    assert later.indicators["value"].iloc[0] == 0.123456
    assert realtime["ref_period"].iloc[-1] == "2003-07-03"


def test_jpm_hmm_incremental_uses_stored_params_without_refitting():
    # 저장된 재추정 모수를 그대로 쓴다 — 바꿔 둔 모수로 새 날을 filter한다
    prices = _prices()
    earlier = _compute(prices[:"2003-06-20"])
    stored = _json(earlier.params)
    last = max(stored)
    stored[last] = {**stored[last], "mu_up": 0.05, "mu_down": -0.05}
    prior = ModelOutput(earlier.timeline.copy(), _empty(INDICATOR_COLUMNS), stored)
    later = _compute(prices[:"2003-06-27"], prior=prior)
    x = _returns(prices[:"2003-06-27"])
    expected = filter_prob_up(x, HmmParams.from_json(stored[last]))[-1]
    assert _lane(later, "realtime")["score"].iloc[-1] == pytest.approx(expected, rel=1e-12)
    assert later.params[last] == stored[last]


# ---- 엔진 끝까지: 체크포인트 → 이어받기 → 증분, params 색인 --------------------------------------


class _Loader:
    def __init__(self, series):
        self.series = series

    def load(self, key):
        if key not in self.series:
            raise InputMissing(f"{key} 없음")
        return self.series[key]


def test_jpm_hmm_engine_checkpoint_resume_then_incremental(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    store, model = RegimeStore(), registry.get_model("jpm_hmm")
    now = [0.0]
    real_fit = hmm.fit_gaussian_hmm

    def slow_fit(*args, **kwargs):  # 적합 한 번에 10초
        now[0] += 10.0
        return real_fit(*args, **kwargs)

    monkeypatch.setattr(hmm, "fit_gaussian_hmm", slow_fit)
    prices = _prices()
    early, late = prices[:"2003-12-23"], prices[:"2004-01-06"]

    def run(mode, series, budget_s=10_000.0):
        loader = _Loader({"kospi_daily": as_market_series("kospi_daily", series, "KR")})
        options = RunOptions(mode=mode, budget_s=budget_s, now=pd.Timestamp("2026-12-01 21:30"))
        results = run_engine([model], loader, store, options, clock=lambda: now[0])
        return {r.region: r for r in results}

    first = run("rebuild", early, budget_s=25.0)
    assert first["KR"].status == "checkpoint"  # 적합 셋 뒤 예산 소진(US는 시작하지 않는다)
    index_path = tmp_path / "regimes/v1/models/jpm_hmm/KR/params/_all.json"
    assert len(json.loads(index_path.read_text())) == 3
    assert store.read_timeline("jpm_hmm", "KR") is None

    second = run("rebuild", early)
    assert second["KR"].status == "ok"
    single = _compute(early)
    stored = ModelOutput(
        store.read_timeline("jpm_hmm", "KR"),
        pd.read_parquet(tmp_path / "regimes/v1/models/jpm_hmm/KR/indicators.parquet"),
        {k: v["params"] for k, v in json.loads(index_path.read_text()).items()},
    )
    _assert_same(stored, single, check_dtype=False)

    before = now[0]
    third = run("incremental", late)  # 12월 마지막 거래일(12-30) 1회 적합 + 새 날
    assert third["KR"].status == "ok" and now[0] - before == 10.0
    assert third["KR"].history_changed_rows == 0
    index = json.loads(index_path.read_text())
    assert list(index) == sorted(single.params) + ["2003-12-30"]
    stored = ModelOutput(
        store.read_timeline("jpm_hmm", "KR"),
        pd.read_parquet(tmp_path / "regimes/v1/models/jpm_hmm/KR/indicators.parquet"),
        {k: v["params"] for k, v in index.items()},
    )
    _assert_same(stored, _compute(late), check_dtype=False)


# ---- 명세 ------------------------------------------------------------------------------------------


def test_jpm_hmm_spec():
    spec = registry.get_model("jpm_hmm").spec
    assert spec.kind is Kind.ESTIMATED and spec.cadence is Cadence.DAILY
    assert spec.revised_policy == "separate" and spec.regions == ("KR", "US")
    assert {s.code: s.scale_value for s in spec.states} == {"up": "bull", "down": "bear"}
    assert spec.score.decimals == 3 and spec.score.thresholds == (("기준", 0.5),)
    [target] = spec.fidelity_targets
    assert (target.id, target.kind) == ("jpm2017_risk", "performance")
    assert "16.8%" in target.description_ko and "38.4%" in target.description_ko
    [source] = spec.sources
    assert source.url == _JPM_PDF and source.evidence is Evidence.ORIGINAL_COPY
    assert {i.id: i.availability for i in spec.inputs} == {
        "kospi_daily": "kr_close",
        "spx_daily": "us_close",
    }
    text = " ".join(spec.limitations_ko)
    for phrase in ("1975", "756", "추론", "mhsmm", "1e-10", "21"):
        assert phrase in text
