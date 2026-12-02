"""2상태 Gaussian HMM 시장 국면 — J.P. Morgan (2017) "Use of Hidden Markov Models in Factor Timing"(jpm_hmm).

- EM 수학(순수 함수): fit_gaussian_hmm(Baum–Welch EM), filter_prob_up(scaled forward — 그날까지의 관측만),
  smooth_prob_up(forward–backward — 사후 이력 전용). 상태가 둘이라 재귀를 스칼라 실수 루프로 푼다 — numpy 원소
  접근보다 훨씬 빠르고, 같은 입력이면 비트까지 같은 값을 낸다(절단·이어받기 불변).
- 모델 JpmHmm: 달마다 거래소 달력의 마지막 거래일 s에 표본 시작부터 s까지(확장창) 다시 적합하고, 다음 재추정이
  시행되기 전까지 그 모수의 filtered P(Up) > 0.5로 일간 상태를 정한다. 재추정 모수는 재추정일별 params로 저장해
  증분·체크포인트가 이어받는다.

원문: J.P. Morgan, "Big Data and AI Strategies" (Kolanovic & Krishnamachari, 2017) pp.90–92. 원문이 정하지 않은
값(시작값, 분산 하한, 수렴 판정, 최대 반복, KR 첫 적합)은 계획의 설계 판단이다(명세 limitations_ko).
"""

from __future__ import annotations

import dataclasses
import math
from dataclasses import dataclass
from typing import Mapping

import numpy as np
import pandas as pd

from module.regimes import registry
from module.regimes.engine import BudgetExceeded, ComputeContext, ModelOutput
from module.regimes.pit.calendar import month_last_sessions
from module.regimes.pit.loaders import InputMissing
from module.regimes.pit.series import PitSeries, single_vintage_obs
from module.regimes.spec import (
    Cadence,
    Evidence,
    Fidelity,
    FidelityTarget,
    Horizon,
    InputSpec,
    Kind,
    ModelSpec,
    Question,
    ScoreDef,
    SourceRef,
    StateDef,
)
from module.regimes.store import INDICATOR_COLUMNS, TIMELINE_COLUMNS

MIN_OBS = 756  # 첫 적합 최소 관측 수(설계 판단, 약 3년)
VAR_FLOOR = 1e-10  # 상태 분산 하한(설계 판단)
MAX_ITER = 500  # EM 최대 갱신 횟수(설계 판단 — mhsmm hmmfit 기본은 1,000)
TOL = 1e-8  # 수렴: |로그우도 변화| < TOL(mhsmm hmmfit과 같은 절대 기준·같은 값)
RV_WINDOW = 21  # 첫 적합 시작값의 실현변동성 창(거래일)
START_P_UU, START_P_DD, START_PI_UP = 0.98, 0.95, 0.5  # 첫 적합 시작 전이·첫 Up 확률(설계 판단)
# 표본 시작 — 이날부터의 일간 로그 수익률(US는 원문 1971년 4월, KR은 KOSPI 1990-01-03부터)
SAMPLE_START = {"US": pd.Timestamp("1971-04-01"), "KR": pd.Timestamp("1990-01-03")}
# 입력 첫 관측이 이보다 늦으면 표본이 잘린 것이라 계산하지 않는다(input_missing, R30) — 표본 시작 + 10일
LATEST_FIRST_OBS = {region: start + pd.offsets.Day(10) for region, start in SAMPLE_START.items()}
FIRST_REFIT_MONTH = {"US": pd.Period("1975-01", freq="M")}  # 원문: 1975년 1월부터 추정
_INPUT = {"KR": "kospi_daily", "US": "spx_daily"}
_LOG_SQRT_2PI = 0.5 * math.log(2.0 * math.pi)
_COUNTS = frozenset({"iterations", "n_obs"})
_JPM_PDF = (
    "https://faculty.sites.uci.edu/pjorion/files/2018/05/JPM-2017-MachineLearningInvestments.pdf"
)


@dataclass(frozen=True)
class HmmParams:
    """2상태 Gaussian HMM 모수. Up은 평균이 큰 상태(같으면 표준편차가 작은 상태)다.

    p_uu·p_dd는 유지확률, pi_up은 첫 관측의 Up 확률이다. loglik(이 모수의 로그우도)·iterations(EM 갱신 횟수 —
    max_iter면 수렴 전에 멈춘 것)·n_obs(적합 관측 수)는 적합 기록이고, 다음 적합의 시작값으로는 앞의 일곱 값만
    쓴다. 실수는 파이썬 float라 JSON으로 비트까지 왕복한다(to_json·from_json) — 이어받은 실행이 한 번에 돈
    실행과 같은 시작값을 쓴다.
    """

    mu_up: float
    mu_down: float
    sigma_up: float
    sigma_down: float
    p_uu: float
    p_dd: float
    pi_up: float
    loglik: float
    iterations: int
    n_obs: int

    def to_json(self) -> dict:
        return dataclasses.asdict(self)

    @classmethod
    def from_json(cls, body: Mapping) -> HmmParams:
        """저장된 본문(to_json)을 읽는다. 키가 다르거나 값이 수가 아니면 ValueError."""
        names = [field.name for field in dataclasses.fields(cls)]
        if not isinstance(body, Mapping) or sorted(body) != sorted(names):
            got = sorted(body) if isinstance(body, Mapping) else type(body).__name__
            raise ValueError(f"jpm_hmm: 모수 본문의 키가 {names}와 다르다 — {got}")
        values = {}
        for name in names:
            value = body[name]
            kinds = (int,) if name in _COUNTS else (int, float)
            if isinstance(value, bool) or not isinstance(value, kinds):
                raise ValueError(f"jpm_hmm: 모수 {name}의 값 {value!r}의 형이 맞지 않다")
            values[name] = value if name in _COUNTS else float(value)
        return cls(**values)


# ---- EM 수학 -----------------------------------------------------------------------------------------


def fit_gaussian_hmm(
    x: np.ndarray, init: HmmParams | None, max_iter: int = MAX_ITER, tol: float = TOL
) -> HmmParams:
    """일간 수익률 x에 2상태 Gaussian HMM을 EM(Baum–Welch)으로 적합한다.

    init이 None이면 실현변동성 시작값(_initial_params), 아니면 init의 일곱 모수에서 시작한다(warm start). 한 번의
    갱신은 M단계(평균·분산·전이·첫 확률의 최대우도 갱신, 분산 하한 VAR_FLOOR) 뒤 E단계로 새 로그우도를 잰다.
    |로그우도 변화| < tol이면 멈추고(mhsmm hmmfit의 판정), max_iter번 갱신해도 아니면 마지막 갱신의 모수를
    돌려준다(iterations = max_iter). 결과의 Up은 평균이 큰 상태다(_ordered).
    """
    x = _checked(x)
    if max_iter < 1:
        raise ValueError(f"jpm_hmm: max_iter는 1 이상이어야 한다: {max_iter!r}")
    if init is None:
        init = _initial_params(x)
    elif len(x) < 2:
        raise ValueError("jpm_hmm: 적합에는 관측이 2개 이상 필요하다")
    current = dataclasses.replace(init, loglik=math.nan, iterations=0, n_obs=len(x))
    expectation = _expect(x, current)
    iterations = 0
    for iterations in range(1, max_iter + 1):
        updated = _maximize(x, expectation)
        renewed = _expect(x, updated)
        gain = renewed.loglik - expectation.loglik
        current, expectation = updated, renewed
        if abs(gain) < tol:
            break
    return _ordered(
        dataclasses.replace(current, loglik=expectation.loglik, iterations=iterations, n_obs=len(x))
    )


def filter_prob_up(x: np.ndarray, params: HmmParams) -> np.ndarray:
    """filtered P(Up | x_0 … x_t) — scaled forward만 쓴다. t의 값은 x_0 … x_t로만 정해진다(뒤의 행을 읽지
    않는다). 첫 관측의 예측 확률은 params.pi_up이다."""
    x = _checked(x)
    if len(x) == 0:
        return np.empty(0)
    b_up, b_down, _ = _emissions(x, params)
    filtered, _ = _forward(b_up.tolist(), b_down.tolist(), params)
    return np.array(filtered)


def smooth_prob_up(x: np.ndarray, params: HmmParams) -> np.ndarray:
    """smoothed P(Up | x_0 … x_{n−1}) — forward–backward. 표본 전체(뒤의 관측 포함)를 쓰므로 사후 이력 전용이다."""
    x = _checked(x)
    if len(x) == 0:
        return np.empty(0)
    return _expect(x, params).up


def _checked(x: np.ndarray) -> np.ndarray:
    x = np.asarray(x, dtype="float64")
    if x.ndim != 1:
        raise ValueError("jpm_hmm: 수익률은 1차원 배열이어야 한다")
    if not np.isfinite(x).all():
        raise ValueError("jpm_hmm: 수익률은 유한해야 한다(NaN·무한대 불가)")
    return x


def _initial_params(x: np.ndarray) -> HmmParams:
    """첫 적합 시작값(설계 판단). 날마다 그날까지 21개 수익률의 제곱평균제곱근(평균을 빼지 않은 21일 실현변동성)을
    재고, 그 순으로(같으면 앞선 날 먼저) 하위 절반의 수익률 평균·표준편차를 Up, 나머지 절반을 Down의 시작 μ·σ로
    쓴다. 전이는 [[0.98, 0.02], [0.05, 0.95]], 첫 Up 확률은 0.5다. 첫 20일은 창이 차지 않아 나누는 데 쓰지 않는다."""
    if len(x) < RV_WINDOW + 1:
        raise ValueError(f"jpm_hmm: 시작값에는 관측이 {RV_WINDOW + 1}개 이상 필요하다: {len(x)}개")
    windows = np.lib.stride_tricks.sliding_window_view(np.square(x), RV_WINDOW)
    volatility = np.sqrt(windows.mean(axis=1))
    days = x[RV_WINDOW - 1 :]
    order = np.argsort(volatility, kind="stable")
    calm, wild = days[order[: len(order) // 2]], days[order[len(order) // 2 :]]
    return HmmParams(
        mu_up=float(calm.mean()),
        mu_down=float(wild.mean()),
        sigma_up=_std(calm),
        sigma_down=_std(wild),
        p_uu=START_P_UU,
        p_dd=START_P_DD,
        pi_up=START_PI_UP,
        loglik=math.nan,
        iterations=0,
        n_obs=len(x),
    )


def _std(values: np.ndarray) -> float:
    centered = values - values.mean()
    return math.sqrt(max(float(np.mean(centered * centered)), VAR_FLOOR))


def _ordered(params: HmmParams) -> HmmParams:
    """Up = 평균이 큰 상태(같으면 표준편차가 작은 상태). 바꿔야 하면 두 상태의 평균·표준편차·유지확률을 맞바꾸고
    첫 Up 확률은 1 − pi_up으로 둔다."""
    p = params
    if p.mu_up > p.mu_down or (p.mu_up == p.mu_down and p.sigma_up <= p.sigma_down):
        return p
    return dataclasses.replace(
        p,
        mu_up=p.mu_down,
        mu_down=p.mu_up,
        sigma_up=p.sigma_down,
        sigma_down=p.sigma_up,
        p_uu=p.p_dd,
        p_dd=p.p_uu,
        pi_up=1.0 - p.pi_up,
    )


def _emissions(x: np.ndarray, p: HmmParams) -> tuple[np.ndarray, np.ndarray, float]:
    """시점마다 두 상태의 정규 밀도를 큰 쪽이 1이 되게 나눈 값(Up, Down)과 나눈 로그 밀도의 합 — 밀도가 아주
    작아도(꼬리·분산 하한) 정규화 상수가 0이 되지 않는다. 로그우도 = Σ log c_t + 그 합이다."""
    log_up = -0.5 * np.square((x - p.mu_up) / p.sigma_up) - math.log(p.sigma_up)
    log_down = -0.5 * np.square((x - p.mu_down) / p.sigma_down) - math.log(p.sigma_down)
    top = np.maximum(log_up, log_down)
    shift = float(np.sum(top)) - len(x) * _LOG_SQRT_2PI
    return np.exp(log_up - top), np.exp(log_down - top), shift


def _forward(
    b_up: list[float], b_down: list[float], p: HmmParams
) -> tuple[list[float], list[float]]:
    """scaled forward — 시점마다 filtered P(Up)과 정규화 상수 c_t(예측 분포 아래 그 관측의 정규화 밀도).

    예측 P(Up)은 첫 관측이 pi_up, 그 뒤로 f·p_uu + (1 − f)·(1 − p_dd)다. 두 상태 모두 밀도가 0인 관측이면
    ValueError(모수 퇴화)."""
    enter = 1.0 - p.p_dd  # Down → Up
    slope = p.p_uu - enter
    predicted = p.pi_up
    filtered: list[float] = []
    scale: list[float] = []
    keep_filtered, keep_scale = filtered.append, scale.append
    try:
        for up, down in zip(b_up, b_down):
            joint = predicted * up
            total = joint + (1.0 - predicted) * down
            now = joint / total
            keep_filtered(now)
            keep_scale(total)
            predicted = enter + now * slope
    except ZeroDivisionError:
        raise ValueError(
            f"jpm_hmm: 위치 {len(filtered)}(0부터)의 관측 우도가 두 상태 모두 0이다 — 모수가 퇴화했다"
        ) from None
    return filtered, scale


def _backward(
    b_up: list[float], b_down: list[float], scale: list[float], p: HmmParams
) -> tuple[list[float], list[float]]:
    """scaled backward β̂_t(Up)·β̂_t(Down) — β̂_{n−1} = 1, β̂_t(i) = Σ_j A_ij b_{t+1}(j) β̂_{t+1}(j) / c_{t+1}."""
    n = len(scale)
    p_uu, p_dd = p.p_uu, p.p_dd
    p_ud, p_du = 1.0 - p_uu, 1.0 - p_dd
    beta_up = [1.0] * n
    beta_down = [1.0] * n
    ahead_up = ahead_down = 1.0
    for t in range(n - 1, 0, -1):
        c = scale[t]
        up = b_up[t] * ahead_up / c
        down = b_down[t] * ahead_down / c
        ahead_up = p_uu * up + p_ud * down
        ahead_down = p_du * up + p_dd * down
        beta_up[t - 1] = ahead_up
        beta_down[t - 1] = ahead_down
    return beta_up, beta_down


@dataclass(frozen=True)
class _Expectation:
    """E단계 — 로그우도, smoothed 상태 확률 γ(Up·Down), 전이 기대 횟수 Σξ(uu, ud, du, dd)."""

    loglik: float
    up: np.ndarray
    down: np.ndarray
    transitions: tuple[float, float, float, float]


def _expect(x: np.ndarray, p: HmmParams) -> _Expectation:
    b_up, b_down, shift = _emissions(x, p)
    up_list, down_list = b_up.tolist(), b_down.tolist()  # 루프는 파이썬 실수 목록이 빠르다
    filtered, scale = _forward(up_list, down_list, p)
    beta_up, beta_down = _backward(up_list, down_list, scale, p)
    f, c = np.array(filtered), np.array(scale)
    loglik = float(np.sum(np.log(c))) + shift
    if not math.isfinite(loglik):
        raise ValueError("jpm_hmm: 로그우도가 유한하지 않다 — 모수가 퇴화했다")
    beta_up_arr, beta_down_arr = np.array(beta_up), np.array(beta_down)
    up, down = f * beta_up_arr, (1.0 - f) * beta_down_arr
    total = up + down
    # ξ_t(i, j) = α̂_t(i)·A_ij·b_{t+1}(j)·β̂_{t+1}(j) / c_{t+1} — 합은 차례가 정해진 np.sum(쌍별 합)으로 낸다
    ahead_up = b_up[1:] * beta_up_arr[1:] / c[1:]
    ahead_down = b_down[1:] * beta_down_arr[1:] / c[1:]
    now_up, now_down = f[:-1], 1.0 - f[:-1]
    transitions = (
        p.p_uu * float(np.sum(now_up * ahead_up)),
        (1.0 - p.p_uu) * float(np.sum(now_up * ahead_down)),
        (1.0 - p.p_dd) * float(np.sum(now_down * ahead_up)),
        p.p_dd * float(np.sum(now_down * ahead_down)),
    )
    return _Expectation(loglik, up / total, down / total, transitions)


def _maximize(x: np.ndarray, e: _Expectation) -> HmmParams:
    """M단계 — 상태별 가중 평균·가중 분산(최대우도, Σγ로 나눈다, 하한 VAR_FLOOR), 전이 = 기대 전이 횟수의 행 비율,
    첫 Up 확률 = γ_0(Up)."""
    weight_up, weight_down = float(np.sum(e.up)), float(np.sum(e.down))
    uu, ud, du, dd = e.transitions
    if not (weight_up > 0.0 and weight_down > 0.0 and uu + ud > 0.0 and du + dd > 0.0):
        raise ValueError("jpm_hmm: 한 상태의 기대 관측·전이 수가 0이다 — 모수가 퇴화했다")
    mu_up = float(np.sum(e.up * x)) / weight_up
    mu_down = float(np.sum(e.down * x)) / weight_down
    var_up = float(np.sum(e.up * np.square(x - mu_up))) / weight_up
    var_down = float(np.sum(e.down * np.square(x - mu_down))) / weight_down
    return HmmParams(
        mu_up=mu_up,
        mu_down=mu_down,
        sigma_up=math.sqrt(max(var_up, VAR_FLOOR)),
        sigma_down=math.sqrt(max(var_down, VAR_FLOOR)),
        p_uu=uu / (uu + ud),
        p_dd=dd / (du + dd),
        pi_up=float(e.up[0]),
        loglik=math.nan,
        iterations=0,
        n_obs=len(x),
    )


# ---- jpm_hmm 모델 ------------------------------------------------------------------------------------

JPM_SPEC = ModelSpec(
    id="jpm_hmm",
    version="1",
    question=Question.MARKET,
    regions=("KR", "US"),
    horizon=Horizon.MARKET,
    cadence=Cadence.DAILY,
    kind=Kind.ESTIMATED,
    name_ko="2상태 Gaussian HMM (월말 재추정)",
    name_en="Two-state Gaussian HMM (month-end re-estimation)",
    institution="J.P. Morgan Global Quantitative & Derivatives Strategy (2017)",
    authors="Marko Kolanovic, Rajesh T. Krishnamachari",
    year=2017,
    sources=(
        SourceRef(
            "Big Data and AI Strategies: Machine Learning and Alternative Data Approach to Investing — "
            "'Use of Hidden Markov Models in Factor Timing' pp.90–92 (2017-05-18, 제3자 게시 사본)",
            _JPM_PDF,
            Evidence.ORIGINAL_COPY,
        ),
    ),
    fidelity=Fidelity.F1,
    substitutions=(
        "미국: 원문과 같은 S&P 500 일간 수익률 — ^GSPC 가격지수 종가의 로그 수익률(원문은 수익률 정의를 적지 "
        "않았다)",
        "한국: KOSPI 가격지수(배당 미포함) 일간 로그 수익률(원문은 미국 S&P 500만 쓴다)",
    ),
    states=(
        StateDef(
            "up",
            "상승 상태",
            "Up",
            "bull",
            "filtered P(Up) > 0.5. Up은 재추정마다 평균 수익이 큰 상태(같으면 변동성이 작은 상태)다",
        ),
        StateDef(
            "down",
            "하락 상태",
            "Down",
            "bear",
            "filtered P(Up) ≤ 0.5. Down은 재추정마다 평균 수익이 작은 상태다",
        ),
    ),
    score=ScoreDef("상승 상태 확률 P(Up) (0~1)", "", 3, (("기준", 0.5),)),
    inputs=(
        InputSpec(
            "kospi_daily",
            "KOSPI 일간 종가",
            "kr_close",
            "일간 로그 수익률 ln(P_t / P_{t−1}), 1990-01-03부터",
        ),
        InputSpec(
            "spx_daily",
            "S&P 500 일간 종가",
            "us_close",
            "일간 로그 수익률 ln(P_t / P_{t−1}), 1971-04-01 수익률부터",
        ),
    ),
    rule_ko=(
        "일간 로그 수익률에 2상태 Gaussian HMM(상태는 마르코프 연쇄, 상태마다 수익률이 정규분포 N(μ, σ²))을 "
        "EM(Baum–Welch)으로 적합한다. 달마다 거래소 달력의 마지막 거래일 s에, 표본 시작(US 1971-04-01, KR "
        "1990-01-03)부터 s까지의 수익률 전부로 다시 적합하고(확장창), 평균이 큰 상태(같으면 변동성이 작은 상태)를 "
        "Up, 다른 상태를 Down으로 둔다. 첫 적합은 US 1975-01 마지막 거래일, KR 관측 756개 이상이 된 첫 월말이다. "
        "재추정은 s가 지났음을 아는 첫 관측(보통 s 자체, s의 종가가 없으면 다음 관측일)에 시행된다. 실시간 이력: "
        "재추정이 시행된 날부터 다음 재추정이 시행되기 전날까지 매일, 그 재추정 모수로 표본 시작부터 그날까지 돌린 "
        "filtered P(Up)(그날까지의 수익률만 쓴 Up 확률)이 0.5보다 크면 Up, 아니면 Down이다. 행의 flags에 쓴 모수의 "
        "재추정일 s(refit=YYYY-MM-DD)를 적고 점수는 그 P(Up)이다. 사후 이력: 마지막 재추정 모수로 표본 전체를 "
        "forward–backward한 smoothed P(Up) > 0.5. 원문(pp.90–92): S&P 500 일간 수익률(1971년 4월부터)에 R "
        "패키지 mhsmm으로 EM 적합, 1975년 1월부터 추정, 매달 마지막 거래일 재추정, Up 확률이 50%보다 크면 Up."
    ),
    limitations_ko=(
        "첫 적합: US는 원문대로 1975-01 마지막 거래일부터 재추정한다(1971-04-01부터 거래일 969개). 원문은 "
        "'1975년 1월부터 추정'이라고만 적어, 표본 시작부터 늘려 가는 확장창인지 고정 길이 창인지는 조사 노트의 "
        "추론(확장창)이다. KR은 원문이 없어 관측 756개(약 3년) 이상이 된 첫 월말부터 재추정한다(설계 판단). 756개 "
        "하한은 US에도 두지만, 입력이 1971-04부터 있어야 하므로(아래 표본 길이) 1975-01에는 늘 이미 넘는다.",
        "표본 길이(설계 판단): 입력 첫 관측이 표본 시작(US 1971-04-01, KR 1990-01-03)보다 10일 넘게 늦으면 계산하지 "
        "않고 input_missing으로 둔다. 재추정 모수와 실시간 행을 저장해 이어 가는 추정형이라, 잘린 표본으로 시작하면 "
        "모델 버전을 올려 처음부터 다시 적합하기 전에는 바로잡을 수 없다. 그래서 레이크의 ^GSPC가 2006년부터인 "
        "동안(P0a 장기 이력 반영 전) US의 첫 회차는 input_missing이고, 1927년 이후 ^GSPC가 들어온 뒤의 재구축에서 "
        "처음 계산한다.",
        "시작값(설계 판단): 첫 적합은 그날까지 21개 수익률의 제곱평균제곱근(21일 실현변동성) 순으로 날을 하위·상위 "
        "절반으로 나눠 각 절반의 수익률 평균·표준편차를 Up·Down의 시작 μ·σ로, 전이 [[0.98, 0.02], [0.05, 0.95]]와 "
        "첫 Up 확률 0.5를 시작값으로 쓴다. 다음 재추정부터는 직전 재추정 모수에서 시작한다. 원문은 mhsmm에 넘긴 "
        "시작값을 적지 않았다.",
        "EM 설정(설계 판단): 수렴은 원문이 쓴 R 패키지 mhsmm의 hmmfit과 같은 |로그우도 변화| < 1e-8(절대값)이고 "
        "최대 500회 갱신한다(mhsmm 기본은 1,000회, 원문은 설정을 적지 않았다). 500회 안에 수렴하지 않으면 마지막 "
        "갱신의 모수를 쓴다(모수 iterations = 500). 분산 하한은 1e-10이다. 분산 갱신은 최대우도(Σγ(x − μ)² ÷ Σγ)다 "
        "— mhsmm의 mstep.norm은 cov.wt의 불편 가중(1 − Σw²로 나눈다)이라 관측이 수천 개면 분산이 약 1/유효 관측 수만큼 "
        "다르다.",
        "일간 판정(설계 판단): 원문 전략은 매달 마지막 거래일의 모수로 시장 상태를 정해 한 달을 보유하는 월간 "
        "전략이다(그림 74 'HMM monthly timing strategy'). 여기서는 재추정일 사이의 날도 그 달 모수의 filtered "
        "P(Up)로 매일 판정한다 — 각 재추정이 처음 쓰인 행(보통 flags의 refit 날짜 = 그 행의 날짜)이 원문의 월말 "
        "판정이다(마지막 관측에서는 filtered와 smoothed가 같다).",
        "재추정일(설계 판단): 거래소 달력(exchange_calendars XNYS·XKRX)의 달마다 마지막 거래일 s다 — 판정 때 알 수 "
        "있는 날이다. s까지의 관측 전부로 적합하고, s가 지났음을 아는 첫 관측부터 그 모수를 쓴다. s의 종가가 자료에 "
        "없으면(예: 레이크에 1998년까지의 KRX 토요일 거래가 빠져 있으면) 다음 관측일에 s까지의 자료로 재추정하고, "
        "한 달 내내 관측이 없던 달도 그 달의 s로 재추정한다(직전 재추정과 같은 관측이라 모수는 거의 같다). flags의 "
        "refit 날짜는 늘 s다.",
        "레이블(설계 판단): 재추정마다 평균이 큰 상태를 Up으로 다시 정한다(같으면 표준편차가 작은 상태). 원문은 Up을 "
        "'수익이 양이고 변동성이 낮은 시기'로 설명하므로, 평균이 큰 상태의 표준편차가 더 크면 이 규칙의 Up(평균 우선)은 "
        "원문의 설명과 어긋난다. 두 상태의 성격이 재추정 사이에 바뀌면 같은 날의 확률이 재추정에 따라 크게 달라질 수 "
        "있다 — 실시간 행은 판정 때 쓴 모수(refit)로 남는다.",
        "사후 이력(설계 판단): 원문은 사후 이력을 따로 만들지 않는다. 마지막 재추정 모수로 표본 시작부터 마지막 "
        "관측까지 forward–backward smoothing한 P(Up)이다. 재추정 사이의 새 관측으로는 다시 적합하지 않으므로 "
        "'전 표본 적합'은 마지막 재추정일까지의 적합이다. 회차마다 다시 계산한다. 사후 행의 판정 시각은 그날 "
        "종가의 공표 시각(시간축 위치)이지 사후 판정이 알려진 때가 아니다.",
        "증분(설계 판단): 야간 증분은 저장된 재추정일의 모수를 다시 적합하지 않고, 이미 낸 실시간 행을 그대로 둔 채 "
        "새 날의 행만 계산한다. 저장된 재추정의 적합 관측 수가 지금 자료의 그날 이하 관측 수와 다르면(레이크가 저장된 "
        "구간 안에 과거 종가를 더하거나 빼면) 다른 표본의 모수를 섞지 않도록 계산을 멈추고 실패로 둔다 — 모델 버전을 "
        "올려 다시 적합한다. 관측 수만 견주므로 값만 고친 수정(종가 개정)은 알아채지 못한다.",
        "^GSPC·KOSPI는 배당 미포함 가격지수다. 원문의 S&P 500 일간 수익률이 배당을 포함하는지는 적혀 있지 않다. "
        "원문 그림 74는 표본 끝·거래비용·현금 수익을 적지 않아 정성 비교만 한다.",
    ),
    fidelity_targets=(
        FidelityTarget(
            "jpm2017_risk",
            "J.P. Morgan (2017) 그림 74, S&P 500 매수 보유 대 HMM 월간 시점 전략: 변동성 16.8% → 11%, 최대낙폭 "
            "56.8% → 38.4% (CAGR 8.2% → 6.1%, 정보비율 0.49 → 0.56)",
            "정성 일치(표본 끝 미기재)",
            "performance",
        ),
    ),
    revised_policy="separate",
)


@dataclass(frozen=True)
class _Sample:
    """표본 — 시작일 이후 일간 로그 수익률과 그 거래일·종가 공표 시각(같은 위치)."""

    x: np.ndarray
    days: pd.DatetimeIndex
    available: np.ndarray


def _sample(series: PitSeries, region: str) -> _Sample:
    """수익률 r_t = ln(P_t / P_{t−1}) 가운데 t가 표본 시작일 이후인 것. 직전 종가는 시작일 전이어도 쓴다(US
    1971-04-01 수익률은 1971-03-31 종가 대비).

    입력 첫 관측이 표본 시작 + 10일보다 늦으면 InputMissing이다(R30) — 모수와 실시간 행을 저장해 이어 가는
    추정형이라 잘린 표본으로 시작하면 나중에 되돌릴 수 없다(엔진은 input_missing으로 둔다)."""
    obs = single_vintage_obs(series)
    if obs.empty:
        raise InputMissing(f"jpm_hmm/{region}: {series.series_id} 관측이 없다")
    first = pd.Timestamp(obs["ref_period"].iloc[0])
    if first > LATEST_FIRST_OBS[region]:
        raise InputMissing(
            f"jpm_hmm/{region}: {series.series_id} 첫 관측 {first.date()}이 표본 시작 "
            f"{SAMPLE_START[region].date()}보다 10일 넘게 늦다 — 표본이 잘린 입력으로는 계산하지 않는다"
        )
    price = obs["value"].to_numpy(dtype="float64")
    if not (np.isfinite(price) & (price > 0)).all():
        raise ValueError("jpm_hmm: 종가는 양수여야 한다(로그 수익률을 쓴다)")
    days = pd.DatetimeIndex(obs["ref_period"])[1:]
    keep = np.asarray(days >= SAMPLE_START[region])
    return _Sample(
        x=np.log(price[1:] / price[:-1])[keep],
        days=days[keep],
        available=obs["available_at"].to_numpy(dtype="datetime64[ns]")[1:][keep],
    )


@dataclass(frozen=True)
class _Refits:
    """재추정 일정(시간순) — 재추정일 s의 라벨("YYYY-MM-DD"), 적합 끝(s 이하 관측 수 — x[:end]로 적합한다),
    시행 위치(s 이후 첫 관측 — 그날부터 그 모수를 쓴다)."""

    labels: list[str]
    ends: np.ndarray
    dues: np.ndarray


def _refit_schedule(days: pd.DatetimeIndex, region: str) -> _Refits:
    """재추정일은 거래소 달력에서 달마다 마지막 거래일 s다(R29). 관측이 있는 달이 아니라 달력의 달을 돈다.

    s의 재추정은 s 이하의 관측 전부로 적합하고, s 이후 첫 관측(보통 s 자체)에서 시행된다 — s의 종가가 자료에
    없어도 다음 관측이 s가 지났음을 보여 주면 재추정한다. 한 달 내내 관측이 없던 달도 그 달의 s로 재추정한다(직전
    재추정과 같은 관측). s 이후 관측이 아직 없으면 그 달부터는 기다린다. 첫 재추정은 s 이하 관측이 MIN_OBS개
    이상이고, US는 1975-01 이후다(원문)."""
    labels: list[str] = []
    ends: list[int] = []
    dues: list[int] = []
    if len(days):
        first_year, last_year = days[0].year, days[-1].year
        try:
            sessions = month_last_sessions(region, first_year, last_year)
        except ValueError as exc:
            raise ValueError(
                f"jpm_hmm: 거래소 달력이 {first_year}~{last_year}년을 지원하지 않아 재추정일(그달 마지막 "
                "거래일)을 정할 수 없다"
            ) from exc
        first_month = FIRST_REFIT_MONTH.get(region)
        for month in sorted(sessions):
            session = sessions[month]
            due = int(days.searchsorted(session, side="left"))
            if due == len(days):
                break  # 이 달의 마지막 거래일이 지났다는 관측이 아직 없다(뒤의 달도 마찬가지)
            end = int(days.searchsorted(session, side="right"))
            if end < MIN_OBS or (first_month is not None and month < first_month):
                continue
            labels.append(session.strftime("%Y-%m-%d"))
            ends.append(end)
            dues.append(due)
    return _Refits(labels, np.asarray(ends, dtype=np.int64), np.asarray(dues, dtype=np.int64))


def _stored(prior: ModelOutput | None, days: pd.DatetimeIndex) -> dict[str, HmmParams]:
    """prior.params(현재 버전 모수, 재추정일 → 본문)를 읽는다. 저장된 재추정마다 적합 관측 수(n_obs)가 지금 자료의
    그날 이하 관측 수와 같아야 한다(R30) — 다르면 표본이 바뀐 것이고, 엔진은 저장된 재추정일을 다시 쓰지 않으므로
    그대로 이어 쓰면 다른 표본의 모수가 섞인다. 첫 불일치 재추정일을 적어 ValueError를 낸다."""
    if prior is None:
        return {}
    stored = {refit: HmmParams.from_json(body) for refit, body in prior.params.items()}
    for refit in sorted(stored):
        current = int(days.searchsorted(pd.Timestamp(refit), side="right"))
        if stored[refit].n_obs != current:
            raise ValueError(
                f"jpm_hmm: 저장된 재추정 {refit}의 적합 관측 수 {stored[refit].n_obs}개가 지금 자료의 {refit} "
                f"이하 관측 수 {current}개와 다르다 — 표본이 바뀌었다. 저장된 재추정은 다시 적합하지 않으므로 "
                "모델 버전을 올려 다시 적합해야 한다"
            )
    return stored


def _fit_refits(
    x: np.ndarray, days: pd.DatetimeIndex, refits: _Refits, ctx: ComputeContext
) -> dict[str, HmmParams]:
    """재추정일마다 모수. prior.params에 있는 재추정일은 그대로 쓰고, 나머지는 시간순으로 표본 시작부터 그 재추정일
    이하 관측까지 적합한다(직전 재추정 모수에서 시작, 첫 적합은 실현변동성 시작값). 새 적합 앞에서 ctx.deadline에
    닿았으면 처리한 재추정일까지의 모수로 BudgetExceeded를 낸다."""
    stored = _stored(ctx.prior, days)
    fitted: dict[str, HmmParams] = {}
    previous = None
    for label, end in zip(refits.labels, refits.ends):
        theta = stored.get(label)
        if theta is None:
            if ctx.deadline is not None and ctx.clock() >= ctx.deadline:
                partial = ModelOutput(
                    _empty(TIMELINE_COLUMNS),
                    _empty(INDICATOR_COLUMNS),
                    params={refit: done.to_json() for refit, done in fitted.items()},
                    complete=False,
                )
                raise BudgetExceeded(partial, f"{len(fitted)}/{len(refits.labels)} 재추정")
            theta = fit_gaussian_hmm(x[:end], previous)
        fitted[label] = theta
        previous = theta
    return fitted


def _filtered(
    x: np.ndarray, dues: np.ndarray, thetas: list[HmmParams], positions: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """positions(오름차순, 첫 재추정 시행 이후)의 filtered P(Up)과 그 행이 쓴 재추정 번호. 행은 그날까지 시행된
    마지막 재추정(시행 위치 ≤ 행)의 모수를 쓰고, filter는 표본 시작부터 그 재추정이 맡은 마지막 행까지만 돌린다."""
    which = np.searchsorted(dues, positions, side="right") - 1
    probs = np.empty(len(positions))
    for k in np.unique(which):
        rows = np.flatnonzero(which == k)
        end = int(positions[rows[-1]]) + 1
        probs[rows] = filter_prob_up(x[:end], thetas[k])[positions[rows]]
    return probs, which


def _rows(
    sample: _Sample, positions: np.ndarray, mode: str, probs: np.ndarray, flags: np.ndarray
) -> pd.DataFrame:
    """판정 행 — 판정 시각은 그날 종가의 공표 시각, 상태는 P(Up) > 0.5면 up, 점수는 P(Up)이다."""
    return pd.DataFrame(
        {
            "decision_date": sample.available[positions],
            "ref_period": sample.days[positions].strftime("%Y-%m-%d").to_numpy(dtype=object),
            "mode": np.full(len(positions), mode, dtype=object),
            "state": np.where(probs > 0.5, "up", "down").astype(object),
            "score": np.asarray(probs, dtype="float64"),
            "flags": flags,
            "vintage_quality": np.full(len(positions), "market", dtype=object),
        }
    )[TIMELINE_COLUMNS]


def _empty(columns: list[str]) -> pd.DataFrame:
    return pd.DataFrame({column: [] for column in columns})


def _stack(frames: list[pd.DataFrame], columns: list[str]) -> pd.DataFrame:
    """빈 표를 빼고 잇는다(빈 표를 섞어 이으면 pandas가 열 형 추론을 경고한다)."""
    filled = [frame for frame in frames if len(frame)]
    if not filled:
        return _empty(columns)
    return pd.concat(filled, ignore_index=True)[columns]


def _kept_realtime(prior: ModelOutput) -> pd.DataFrame:
    """증분의 prior timeline에서 이미 낸 실시간 행 — 다시 계산하지 않고 그대로 둔다(R5)."""
    rows = prior.timeline.loc[prior.timeline["mode"] == "realtime", TIMELINE_COLUMNS]
    decision = pd.to_datetime(rows["decision_date"]).astype("datetime64[ns]")
    return rows.assign(decision_date=decision).reset_index(drop=True)


class JpmHmm:
    spec = JPM_SPEC

    def inputs(self, region: str) -> tuple[str, ...]:
        return (_INPUT[region],)

    def compute(self, data: Mapping[str, PitSeries], ctx: ComputeContext) -> ModelOutput:
        sample = _sample(data[_INPUT[ctx.region]], ctx.region)
        refits = _refit_schedule(sample.days, ctx.region)
        fitted = _fit_refits(sample.x, sample.days, refits, ctx)
        thetas = [fitted[label] for label in refits.labels]
        # 증분(prior가 완결 산출물)은 이미 낸 실시간 행을 두고 마지막 판정 뒤의 날만 계산한다. 재구축은 전부 계산한다
        incremental = ctx.prior is not None and ctx.prior.complete
        kept = _kept_realtime(ctx.prior) if incremental else _empty(TIMELINE_COLUMNS)
        frames = [kept]
        revised = _empty(TIMELINE_COLUMNS)
        if refits.labels:
            first = int(refits.dues[0])
            if len(kept):
                last = kept["decision_date"].max().to_datetime64()
                first = max(first, int(np.searchsorted(sample.available, last, side="right")))
            positions = np.arange(first, len(sample.x))
            probs, which = _filtered(sample.x, refits.dues, thetas, positions)
            tokens = np.array([f"refit={label}" for label in refits.labels], dtype=object)
            frames.append(_rows(sample, positions, "realtime", probs, tokens[which]))
            every = np.arange(len(sample.x))
            smoothed = smooth_prob_up(sample.x, thetas[-1])
            revised = _rows(
                sample, every, "revised", smoothed, np.full(len(every), "", dtype=object)
            )
        realtime = _stack(frames, TIMELINE_COLUMNS)
        indicators = pd.DataFrame(
            {
                "date": pd.to_datetime(realtime["ref_period"].to_numpy(), format="%Y-%m-%d"),
                "mode": np.full(len(realtime), "realtime", dtype=object),
                "indicator": np.full(len(realtime), "p_up", dtype=object),
                "value": realtime["score"].to_numpy(dtype="float64"),
            }
        )[INDICATOR_COLUMNS]
        return ModelOutput(
            timeline=_stack([realtime, revised], TIMELINE_COLUMNS),
            indicators=indicators,
            params={label: theta.to_json() for label, theta in fitted.items()},
        )


JPM_HMM = registry.register(JpmHmm())
