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


def _prices(start="1990-01-03", periods=1100):
    """국면이 갈리는 합성 영업일 종가 — KOSPI 표본 시작 1990-01-03부터 1,100영업일(~1994-03-22)이면 첫 재추정이
    1992-11-30이고 1994-02-28까지 16번 재추정한다. 합성 자료는 평일뿐이라 1998년까지 XKRX의 토요일 월말
    거래일(1993-01-30·02-27·07-31·10-30 등)에는 종가가 없다(R29)."""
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


class _Loader:
    """엔진에 넘기는 사전 로더 — 없는 키는 InputMissing."""

    def __init__(self, series):
        self.series = series

    def load(self, key):
        if key not in self.series:
            raise InputMissing(f"{key} 없음")
        return self.series[key]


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
    first = _first_month_end_on_or_after("KR", day_of_756th)  # 재추정일 s
    due = prices.index[prices.index >= first][0]  # s가 지났음을 아는 첫 관측 — 재추정이 시행되는 날
    assert first == due == pd.Timestamp("1992-11-30")
    assert realtime["ref_period"].iloc[0] == "1992-11-30"
    assert realtime["decision_date"].iloc[0] == due + pd.offsets.Hour(18)
    assert realtime["decision_date"].iloc[0] > day_of_756th
    assert min(out.params) == "1992-11-30"
    n_obs = out.params["1992-11-30"]["n_obs"]  # s 이하 수익률 수
    assert n_obs == int((prices.index[1:] <= first).sum()) >= MIN_OBS


def test_jpm_hmm_rows_use_params_fitted_on_or_before_decision():
    prices = _prices()
    out = run_model("jpm_hmm", {"kospi_daily": prices}, "KR")
    realtime = _lane(out, "realtime")
    refits = sorted(out.params)
    for ref, flags in zip(realtime["ref_period"], realtime["flags"]):
        refit = _refit_of(flags)
        assert refit <= ref
        assert refit == max(r for r in refits if r <= ref)  # 그날 쓸 수 있는 가장 늦은 재추정
    # 1992-11-30 … 1994-02-28 달마다 하나(1994-03-31은 아직 지나지 않았다)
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


@pytest.mark.parametrize(
    "region,start",
    [("US", "2000-01-03"), ("US", "1971-04-12"), ("KR", "1990-01-15"), ("KR", "2000-01-03")],
)
def test_jpm_hmm_truncated_history_is_input_missing(region, start):
    # 입력 첫 관측이 표본 시작(US 1971-04-01, KR 1990-01-03)보다 10일 넘게 늦으면 계산하지 않는다(R30) — 모수와
    # 실시간 행을 저장해 이어 가는 추정형이라 잘린 표본으로 시작하면 되돌릴 수 없다
    prices = synthetic_regime_prices(start, periods=300)
    with pytest.raises(InputMissing, match=f"첫 관측 {start}.*10일"):
        run_model("jpm_hmm", {_KEY[region]: prices}, region)


def test_jpm_hmm_accepts_a_first_observation_within_ten_days_of_the_sample_start():
    for region, start in (("KR", "1990-01-12"), ("US", "1971-04-09")):  # 9일·8일 뒤
        out = run_model("jpm_hmm", {_KEY[region]: synthetic_regime_prices(start, 300)}, region)
        assert out.params == {} and out.timeline.empty  # 관측 756개 전이라 아직 행이 없다


def test_jpm_hmm_engine_leaves_a_truncated_us_history_input_missing(tmp_path, monkeypatch):
    # P0a 전 레이크의 ^GSPC는 2006년부터다 — US 단위는 계산하지 않고 input_missing으로 남는다
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    spx = as_market_series("spx_daily", synthetic_regime_prices("2006-01-03", 300), "US")
    options = RunOptions(mode="rebuild", now=pd.Timestamp("2026-12-01 21:30"))
    results = run_engine(
        [registry.get_model("jpm_hmm")], _Loader({"spx_daily": spx}), RegimeStore(), options
    )
    us = {r.region: r for r in results}["US"]
    assert us.status == "input_missing" and "첫 관측 2006-01-03" in us.message


def test_jpm_hmm_refit_is_the_exchange_calendar_last_session():
    # 재추정일은 거래소 달력의 달마다 마지막 거래일 s다 — 판정 때 알 수 있는 날(R29). XKRX는 1993-12-28이 12월
    # 마지막 거래일이고(연말 휴장) 합성 영업일 자료에는 12-29~31이 있다. 그 사흘은 12-28 모수를 쓴다
    prices = _prices()
    out = _compute(prices)
    assert "1993-12-28" in out.params
    assert not {"1993-12-29", "1993-12-30", "1993-12-31"} & set(out.params)
    realtime = _lane(out, "realtime").set_index("ref_period")
    for day in ("1993-12-28", "1993-12-29", "1993-12-30", "1993-12-31"):
        assert realtime.loc[day, "flags"] == "refit=1993-12-28"
    assert realtime.loc["1993-12-27", "flags"] == "refit=1993-11-30"
    # s의 종가가 없어도 그 달은 s로 재추정한다 — s 이하 관측(12-27까지)으로 적합하고, s가 지났음을 아는 다음
    # 관측(12-29)에 시행한다. 라벨이 12-29가 되거나 12-29 관측까지 적합하지 않는다
    gapped = _compute(prices.drop(pd.Timestamp("1993-12-28")))
    assert "1993-12-28" in gapped.params and "1993-12-29" not in gapped.params
    assert gapped.params["1993-12-28"]["n_obs"] == out.params["1993-12-28"]["n_obs"] - 1
    rows = _lane(gapped, "realtime").set_index("ref_period")
    assert rows.loc["1993-12-27", "flags"] == "refit=1993-11-30"
    assert rows.loc["1993-12-29", "flags"] == "refit=1993-12-28"


def test_jpm_hmm_saturday_session_missing_from_the_data_still_refits():
    # XKRX의 1995년 9월 마지막 거래일은 토요일 1995-09-30이다. 토요일 종가가 없는 자료(합성 영업일 — 레이크에
    # 토요일이 빠졌을 때와 같다)에서도 그 달은 1995-09-30으로 재추정한다: 그날 이하 관측(09-29 금요일까지)으로
    # 적합하고, 그날이 지났음을 아는 10-02(월)에 시행한다. 09-29의 행은 아직 8월 모수를 쓴다
    prices = synthetic_regime_prices("1990-01-03", periods=1520)  # ~1995-10
    out = _compute(prices)
    returns_on = prices.index[1:]
    assert "1995-09-30" not in returns_on.strftime("%Y-%m-%d")
    assert out.params["1995-09-30"]["n_obs"] == int((returns_on <= "1995-09-30").sum())
    assert out.params["1995-09-30"]["n_obs"] == int((returns_on <= "1995-09-29").sum())
    realtime = _lane(out, "realtime").set_index("ref_period")
    assert realtime.loc["1995-09-29", "flags"] == "refit=1995-08-31"
    assert realtime.loc["1995-10-02", "flags"] == "refit=1995-09-30"


def test_jpm_hmm_month_without_observations_still_refits_at_its_session():
    # 한 달 내내 자료가 없어도 그 달의 마지막 거래일 s(1993-05-31)로 재추정한다(R29) — s 이하 관측은 직전 재추정과
    # 같고, s가 지났음을 아는 다음 관측(6월 첫 거래일 06-01)에 시행한다
    prices = _prices()
    gapped = prices[(prices.index < "1993-05-01") | (prices.index > "1993-05-31")]
    out = _compute(gapped)
    assert {"1993-04-30", "1993-05-31", "1993-06-30"} <= set(out.params)
    assert out.params["1993-05-31"]["n_obs"] == out.params["1993-04-30"]["n_obs"]
    realtime = _lane(out, "realtime").set_index("ref_period")
    assert realtime.loc["1993-04-30", "flags"] == "refit=1993-04-30"
    assert realtime.loc["1993-06-01", "flags"] == "refit=1993-05-31"
    assert realtime.loc["1993-06-29", "flags"] == "refit=1993-05-31"
    assert realtime.loc["1993-06-30", "flags"] == "refit=1993-06-30"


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
        # 월말이 아닌 날 → 새 날만 filter
        ("1993-06-15", "1993-06-18", 0),
        # 6월 마지막 거래일(06-30)을 지나친 뒤 → 그날까지로 1회 적합
        ("1993-06-25", "1993-07-02", 1),
        # 새 자료가 없다
        ("1993-06-18", "1993-06-18", 0),
        # 놓친 월말 셋(1·2월은 토요일 거래일 01-30·02-27, 3월은 03-31)
        ("1993-01-27", "1993-04-02", 3),
        # 7월 마지막 거래일은 토요일 07-31 — 금요일 07-30까지는 기다리고 08-02(월)에 시행한다(R29)
        ("1993-07-30", "1993-08-02", 1),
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
    earlier = _compute(prices[:"1993-06-18"])
    timeline = earlier.timeline.copy()
    first = timeline.index[timeline["mode"] == "realtime"][0]
    timeline.loc[first, ["score", "state"]] = [0.123456, "down"]
    prior = ModelOutput(timeline, _empty(INDICATOR_COLUMNS), _json(earlier.params))
    later = _compute(prices[:"1993-07-02"], prior=prior)
    realtime = _lane(later, "realtime")
    assert (realtime["score"].iloc[0], realtime["state"].iloc[0]) == (0.123456, "down")
    assert later.indicators["value"].iloc[0] == 0.123456
    assert realtime["ref_period"].iloc[-1] == "1993-07-02"


def test_jpm_hmm_incremental_uses_stored_params_without_refitting():
    # 저장된 재추정 모수를 그대로 쓴다 — 바꿔 둔 모수로 새 날을 filter한다
    prices = _prices()
    earlier = _compute(prices[:"1993-06-18"])
    stored = _json(earlier.params)
    last = max(stored)
    stored[last] = {**stored[last], "mu_up": 0.05, "mu_down": -0.05}
    prior = ModelOutput(earlier.timeline.copy(), _empty(INDICATOR_COLUMNS), stored)
    later = _compute(prices[:"1993-06-25"], prior=prior)
    x = _returns(prices[:"1993-06-25"])
    expected = filter_prob_up(x, HmmParams.from_json(stored[last]))[-1]
    assert _lane(later, "realtime")["score"].iloc[-1] == pytest.approx(expected, rel=1e-12)
    assert later.params[last] == stored[last]


@pytest.mark.parametrize("complete", [True, False])  # 증분 / 체크포인트 이어받기
def test_jpm_hmm_stored_refit_on_a_different_sample_needs_a_version_bump(complete):
    # 저장된 재추정의 n_obs가 지금 자료의 그날 이하 관측 수와 다르면(레이크가 저장된 구간 안에 과거 종가를 더하거나
    # 빼면 — 여기서는 빠졌던 1991-03-05 종가가 돌아온다) 다른 표본의 모수를 섞어 이어 가지 않는다(R30) — 엔진은
    # 저장된 재추정일을 다시 쓰지 않으므로 버전을 올려야 한다. 관측 수만 견주므로 값만 고친 수정은 알아채지 못한다
    prices = _prices()
    earlier = _compute(prices[:"1993-06-18"].drop(pd.Timestamp("1991-03-05")))
    timeline = earlier.timeline.copy() if complete else _empty(TIMELINE_COLUMNS)
    prior = ModelOutput(
        timeline, _empty(INDICATOR_COLUMNS), params=_json(earlier.params), complete=complete
    )
    with pytest.raises(ValueError, match=r"저장된 재추정 1992-11-30의 .*모델 버전을 올려"):
        _compute(prices[:"1993-06-25"], prior=prior)


# ---- 엔진 끝까지: 체크포인트 → 이어받기 → 증분, params 색인 --------------------------------------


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
    early, late = prices[:"1993-12-22"], prices[:"1994-01-05"]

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
    third = run("incremental", late)  # 12월 마지막 거래일(12-28) 1회 적합 + 새 날
    assert third["KR"].status == "ok" and now[0] - before == 10.0
    assert third["KR"].history_changed_rows == 0
    index = json.loads(index_path.read_text())
    assert list(index) == sorted(single.params) + ["1993-12-28"]
    stored = ModelOutput(
        store.read_timeline("jpm_hmm", "KR"),
        pd.read_parquet(tmp_path / "regimes/v1/models/jpm_hmm/KR/indicators.parquet"),
        {k: v["params"] for k, v in index.items()},
    )
    _assert_same(stored, _compute(late), check_dtype=False)


def test_jpm_hmm_engine_run_time_cap_keeps_prior_rows_and_stored_refits(tmp_path, monkeypatch):
    # R36·R53 — 레이크에 회차 시각 뒤 종가가 있어도 엔진은 회차 시각까지 잘라 계산하고 그 뒤 판정 행을 내지 않는다.
    # 증분이 이어받는 실시간 행(R5)과 저장된 재추정의 n_obs 검사(R30b)는 잘린 자료의 재추정일(≤ 회차 시각)이라 그대로
    # 맞는다 — 결과가 그 시각까지 자른 자료로 한 번에 계산한 것과 같다
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    store, model = RegimeStore(), registry.get_model("jpm_hmm")
    prices = _prices()  # ~1994-03-22까지 — 두 회차 시각 뒤 종가도 레이크에 있다
    loader = _Loader({"kospi_daily": as_market_series("kospi_daily", prices, "KR")})
    index_path = tmp_path / "regimes/v1/models/jpm_hmm/KR/params/_all.json"

    def run(mode, now):
        options = RunOptions(mode=mode, now=pd.Timestamp(now))
        return {r.region: r for r in run_engine([model], loader, store, options)}["KR"]

    def stored():
        index = json.loads(index_path.read_text())
        return ModelOutput(
            store.read_timeline("jpm_hmm", "KR"),
            store.read_indicators("jpm_hmm", "KR"),
            {refit: body["params"] for refit, body in index.items()},
        )

    first = run("rebuild", "1993-12-22 20:00")  # KRX 12/22 종가(18:00)까지
    assert (first.status, first.last_ref_period) == ("ok", "1993-12-22")
    _assert_same(stored(), _compute(prices[:"1993-12-22"]), check_dtype=False)

    second = run("incremental", "1994-01-05 20:00")  # 12월 마지막 거래일 1회 적합 + 새 날
    assert (second.status, second.last_ref_period) == ("ok", "1994-01-05")
    assert second.history_changed_rows == 0  # 이어받은 실시간 행은 그대로다(R5)
    _assert_same(stored(), _compute(prices[:"1994-01-05"]), check_dtype=False)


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
    assert "input_missing" in text and "모델 버전을 올려" in text  # R30: 잘린 표본·바뀐 표본
    # n_obs 검사는 관측 수만 견준다 — 종가를 더하거나 빼면 멈추고, 값만 고친 수정은 알아채지 못한다
    assert "더하거나 빼면" in text and "값만 고친" in text and "고치거나 빼면" not in text
    assert "변동성이 낮은" in text and "원문의 설명과 어긋난다" in text  # R31: Up 레이블 규칙
    assert "토요일" in text  # R29: s의 종가가 없어도 s로 재추정한다
