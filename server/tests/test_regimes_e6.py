"""E6 재현 검증 — 원문 수치 대조(정량·정성), 누수 감사 관문, 표본 미보유 (ADR-0041 E6, R43).

명세의 fidelity_targets마다 REPRODUCERS가 원문 수치를 같은 규칙으로 다시 계산해 원문값 옆에 둔다. 합성 자료로만
시험한다(레이크·네트워크 없음) — 실제 수치는 누수 감사 뒤 EC2 재구축이 낸다.
"""

import dataclasses
import itertools
import json
import math
import re

import numpy as np
import pandas as pd
import pytest

from module import regime
from module.regimes import registry
from module.regimes.evaluate.gate import AuditRecord
from module.regimes.evaluate.reproduce import (
    GATE_NOTE,
    REPRODUCERS,
    ReproContext,
    compare_numeric,
    reproduce_targets,
)
from module.regimes.models.market import LT_FILTERS, lt_filter_path
from module.regimes.pit.calendar import MonthlyLag, fred_daily_available, us_close_available
from module.regimes.pit.loaders import market_series, monthly_series
from module.regimes.store import INDICATOR_COLUMNS, TIMELINE_COLUMNS
from module.regimes.testing import (
    as_market_series,
    monthly_to_daily,
    run_model,
    synthetic_daily_prices,
    synthetic_monthly,
)

P = lambda s: pd.Period(s, "M")  # noqa: E731
SPAN_NOTE = re.compile(r"^표본 미보유: \d{4}-\d{2}~\d{4}-\d{2} 필요$")
ORIGINAL_TIMING = "원문 방식(같은 종가 진입, 실행 불가)"  # 수익형 재현의 시점 문구(R45)
EMPTY = pd.DataFrame({column: [] for column in TIMELINE_COLUMNS})
# 미국 원문만 다루는 목표(모델, 목표)
US_ONLY = (
    ("lt_filter", "lt2002_table1"),
    ("dd_proietti", "proietti2024_sp500"),
    ("dm_bear", "cooper2004_down_months"),
    ("cgh_state", "cgh2004_down_months"),
    ("ghm_cycle", "ghm2023_shares"),
    ("ghm_cycle", "ghm2023_sharpe"),
    ("jpm_hmm", "jpm2017_risk"),
)


def _spec(model_id):
    return registry.get_model(model_id).spec


def _audit(model_id, version="1", verdict="pass"):
    return AuditRecord(model_id, version, verdict, "abc1234", "2026-12-01", "test")


def _ctx(model_id, region, inputs, out=None, audits=()):
    """inputs는 키 → PitSeries. out이 없으면 run_model로 모델을 한 번 계산한다."""
    if out is None:
        out = run_model(model_id, inputs, region)
    return ReproContext(
        spec=_spec(model_id),
        region=region,
        timeline=out.timeline,
        inputs=inputs,
        indicators=out.indicators,
        variants=out.variants,
        audits=tuple(audits),
    )


def _bare(model_id, region, inputs=None, timeline=EMPTY, audits=(), indicators=None):
    """모델을 돌리지 않은 문맥 — 입력만 읽는 목표와 손으로 만든 행을 시험한다."""
    return ReproContext(
        spec=_spec(model_id),
        region=region,
        timeline=timeline,
        inputs=inputs or {},
        indicators=indicators,
        audits=tuple(audits),
    )


def _spx(start, end, seed=11):
    close = synthetic_daily_prices(start, end, seed=seed, crash=None)
    return as_market_series("spx_daily", close, "US")


def _assert_plain(value):
    """JSON 기본형(dict·list·str·int·float·bool·None)만 — numpy 형·NaN·무한대가 없다."""
    json.dumps(value, allow_nan=False)
    if isinstance(value, dict):
        assert all(isinstance(key, str) for key in value)
        for item in value.values():
            _assert_plain(item)
    elif isinstance(value, list):
        for item in value:
            _assert_plain(item)
    else:
        assert value is None or type(value) in (str, int, float, bool), type(value)


def _assert_side_by_side(expected, computed):
    """원문값(expected)의 키는 모두 계산값(computed)에도 있다 — 화면이 키마다 나란히 둔다."""
    if isinstance(expected, dict):
        assert isinstance(computed, dict), computed
        for key, item in expected.items():
            assert key in computed, key
            _assert_side_by_side(item, computed[key])
    elif isinstance(expected, list):
        assert isinstance(computed, list) and len(computed) == len(expected)
        for item, other in zip(expected, computed):
            _assert_side_by_side(item, other)


def _check(result, target_id, status):
    assert set(result) == {"target_id", "status", "computed", "expected", "tolerance_ko", "note"}
    assert result["target_id"] == target_id
    assert result["status"] == status, result["note"]
    _assert_plain(result)
    if status in ("pass", "mismatch", "qualitative"):
        _assert_side_by_side(result["expected"], result["computed"])


def _tolerance(model_id, target_id):
    return next(t.tolerance_ko for t in _spec(model_id).fidelity_targets if t.id == target_id)


def _rows(refs, states, available, mode="realtime", flags=""):
    """timeline 행 — refs는 ref_period 문자열, available은 판정 시각."""
    return pd.DataFrame(
        {
            "decision_date": pd.DatetimeIndex(available),
            "ref_period": list(refs),
            "mode": mode,
            "state": list(states),
            "score": np.nan,
            "flags": flags,
            "vintage_quality": "market",
        }
    )[TIMELINE_COLUMNS]


def _monthly_rows(months, states):
    """월간 실시간 행 — 판정 시각은 그달 말일 다음 날(값은 쓰지 않는다)."""
    ends = pd.PeriodIndex(months, freq="M").to_timestamp(how="end").normalize()
    return _rows([str(m) for m in months], states, ends + pd.offsets.Day(1))


# ---- compare_numeric -----------------------------------------------------------------------------


def test_compare_numeric_tolerance_edges():
    # |차| = tol이면 pass — 이진 뺄셈의 반올림(1.1 − 0.6 = 0.5000000000000001)이 경계를 넘기지 않는다
    assert 1.1 - 0.6 > 0.5
    assert compare_numeric(1.1, 0.6, 0.5) == "pass"
    assert compare_numeric(0.4, 0.3, 0.1) == "pass"
    assert compare_numeric(0.1 + 0.2, 0.3, 0.0) == "pass"
    for expected in (31.66, 90.34, 80.91):
        assert compare_numeric(expected + 0.5, expected, 0.5) == "pass"
        assert compare_numeric(expected - 0.5, expected, 0.5) == "pass"
        # tol + 1e-9면 mismatch
        assert compare_numeric(expected + 0.5 + 1e-9, expected, 0.5) == "mismatch"
        assert compare_numeric(expected - 0.5 - 1e-9, expected, 0.5) == "mismatch"
    assert compare_numeric(np.float64(31.5), 31.66, 0.5) == "pass"
    assert compare_numeric(30, 31.66, 0.5) == "mismatch"


@pytest.mark.parametrize(
    "args", [(math.nan, 31.66, 0.5), (31.66, math.inf, 0.5), (31.66, 31.66, -0.1), (None, 1.0, 0.5)]
)
def test_compare_numeric_rejects_undefined_values(args):
    with pytest.raises((ValueError, TypeError)):
        compare_numeric(*args)


# ---- 등록·관문·지역 ------------------------------------------------------------------------------


def test_every_registered_target_has_a_reproducer():
    registered = {t.id for model in registry.all_models() for t in model.spec.fidelity_targets}
    assert registered - set(REPRODUCERS) == set(), "재현 함수가 없는 목표"
    assert set(REPRODUCERS) - registered == set(), "명세에 없는 목표의 재현 함수"


@pytest.mark.parametrize(
    "model_id,target_id", [("jpm_hmm", "jpm2017_risk"), ("ghm_cycle", "ghm2023_sharpe")]
)
def test_performance_target_unmeasured_without_audit(model_id, target_id):
    target = next(t for t in _spec(model_id).fidelity_targets if t.id == target_id)
    assert target.kind == "performance"
    # 관문은 자료를 읽기 전에 본다 — 입력·행이 없어도 감사 전이면 leak_audit_pending이다
    ctx = _bare(model_id, "US")
    for audits in (
        (),
        (_audit(model_id, version="0"),),  # 다른 버전의 pass
        (_audit(model_id, verdict="fail"),),
        (_audit(model_id), _audit(model_id, verdict="unverified")),  # 같은 날 뒤쪽 기록이 이긴다
        (_audit("dm_bear"),),  # 다른 모델의 pass
    ):
        result = REPRODUCERS[target_id](dataclasses.replace(ctx, audits=audits))
        _check(result, target_id, "unmeasured")
        assert result["note"] == GATE_NOTE == "leak_audit_pending"
        assert result["computed"] is None and result["expected"] is not None
    # 감사를 통과하면 자료를 읽는다 — 여기서는 자료가 없어 표본 미보유다(관문 문구와 다르다)
    passed = REPRODUCERS[target_id](dataclasses.replace(ctx, audits=(_audit(model_id),)))
    _check(passed, target_id, "unmeasured")
    assert SPAN_NOTE.match(passed["note"])


@pytest.mark.parametrize("model_id,target_id", US_ONLY)
def test_us_original_targets_are_no_target_on_kr_units(model_id, target_id):
    result = REPRODUCERS[target_id](_bare(model_id, "KR", audits=(_audit(model_id),)))
    _check(result, target_id, "no_target")
    assert result["computed"] is None and result["expected"] is None
    assert result["tolerance_ko"] == _tolerance(model_id, target_id)
    assert "US" in result["note"]


def test_model_without_targets_reports_no_target():
    assert _spec("tsmom").fidelity_targets == ()
    results = reproduce_targets(_bare("tsmom", "US"))
    assert len(results) == 1
    _check(results[0], None, "no_target")
    assert results[0]["tolerance_ko"] is None and results[0]["note"]


def test_reproduce_targets_runs_every_target_in_spec_order():
    ctx = _bare("ghm_cycle", "US")
    results = reproduce_targets(ctx)
    assert [r["target_id"] for r in results] == ["ghm2023_shares", "ghm2023_sharpe"]
    # 감사 전: 기술 목표는 자료를 보고(여기서는 표본 미보유), 수익형 목표는 관문에서 멈춘다
    assert [r["note"] for r in results] == ["표본 미보유: 1969-01~2018-12 필요", GATE_NOTE]


def test_reproducer_rejects_a_spec_without_that_target():
    with pytest.raises(ValueError, match="lt2002_table1"):
        REPRODUCERS["lt2002_table1"](_bare("dm_bear", "US"))


# ---- R43: 입력이 원문 표본을 덮지 못하면 unmeasured ---------------------------------------------------


@pytest.mark.parametrize(
    "model_id,target_id,span",
    [
        ("lt_filter", "lt2002_table1", "1928-01~1997-12"),
        ("ps_dating", "ps_edwards2003", "1975-12~2001-01"),
        ("dd_proietti", "proietti2024_sp500", "2000-01~2023-08"),
        ("dm_bear", "cooper2004_down_months", "1929-01~1995-06"),
        ("cgh_state", "cgh2004_down_months", "1929-01~1995-06"),
        ("ghm_cycle", "ghm2023_shares", "1969-01~2018-12"),
        ("ghm_cycle", "ghm2023_sharpe", "1969-01~2018-12"),
        ("jpm_hmm", "jpm2017_risk", "1975-01~2017-04"),
    ],
)
def test_target_without_sample_coverage_is_unmeasured(model_id, target_id, span):
    note = f"표본 미보유: {span} 필요"
    audits = (_audit(model_id),)
    # 레이크에 ^GSPC가 아예 없을 때와 2006년부터만 있을 때(P0a 장기 이력 반영 전)
    for inputs in ({}, {"spx_daily": _spx("2006-01-02", "2024-12-31")}):
        result = REPRODUCERS[target_id](_bare(model_id, "US", inputs, audits=audits))
        _check(result, target_id, "unmeasured")
        assert result["note"] == note and SPAN_NOTE.match(result["note"])
        assert result["computed"] is None and result["expected"] is not None


@pytest.mark.parametrize(
    "model_id,target_id,state,span",
    [
        ("dm_bear", "cooper2004_down_months", "bear", "1929-01~1995-06"),
        ("cgh_state", "cgh2004_down_months", "down", "1929-01~1995-06"),
        ("ghm_cycle", "ghm2023_shares", "bear_phase", "1969-01~2018-12"),
    ],
)
def test_lane_without_rows_in_the_window_is_unmeasured(model_id, target_id, state, span):
    # 입력은 원문 표본을 덮지만 판정 행이 모두 창 뒤(2020년~)에만 있다
    months = pd.period_range("2020-01", "2021-12", freq="M")
    rows = _monthly_rows(months, [state] * len(months))
    ctx = dataclasses.replace(
        _bare(model_id, "US", {"spx_daily": _spx("1927-12-30", "2021-12-31")}, timeline=rows),
        variants={"12": rows},
    )
    result = REPRODUCERS[target_id](ctx)
    _check(result, target_id, "unmeasured")
    assert result["note"] == f"표본 미보유: {span} 필요"


def test_window_starting_before_first_observation_is_unmeasured():
    # 원문 표본 첫날(2000-01-03) 하루 뒤부터 있는 입력도 표본을 덮지 못한다
    late = _spx("2000-01-04", "2024-06-28")
    result = REPRODUCERS["proietti2024_sp500"](_bare("dd_proietti", "US", {"spx_daily": late}))
    _check(result, "proietti2024_sp500", "unmeasured")
    assert result["note"] == "표본 미보유: 2000-01~2023-08 필요"
    # 끝(2023-08-30)이 모자라도 같다
    short = _spx("1999-06-01", "2023-08-29")
    result = REPRODUCERS["proietti2024_sp500"](_bare("dd_proietti", "US", {"spx_daily": short}))
    assert result["status"] == "unmeasured"
    # 한국 연표 목표는 레이크 범위(1990-01~2001-01)를 덮어야 한다
    kospi = as_market_series(
        "kospi_daily", synthetic_daily_prices("1992-01-02", "2003-12-31"), "KR"
    )
    result = REPRODUCERS["ps_edwards2003"](_bare("ps_dating", "KR", {"kospi_daily": kospi}))
    _check(result, "ps_edwards2003", "unmeasured")
    assert result["note"] == "표본 미보유: 1990-01~2001-01 필요"


# ---- proietti2024_sp500: WP 표본만으로 τ65·k22 연표 → 약세 비중·조건부 확률, ±0.5%p ----------------------

PROIETTI_DAYS = ("2000-01-03", "2023-08-30")  # WP 본문·표 1·표 3의 표본(그림 1만 08-31) — R46
PROIETTI_KEYS = ("bear_share_pct", "p_drawup_given_bear_pct", "p_drawdown_given_bull_pct")
TAU = 65


@pytest.fixture(scope="module")
def proietti_close():
    return synthetic_daily_prices(*PROIETTI_DAYS, seed=41, drift=0.0002, vol=0.012)


@pytest.fixture(scope="module")
def proietti(proietti_close):
    spx = as_market_series("spx_daily", proietti_close, "US")
    ctx = _ctx("dd_proietti", "US", {"spx_daily": spx})
    return ctx, REPRODUCERS["proietti2024_sp500"](ctx)


def test_proietti_target_computes_three_shares_on_synthetic(proietti):
    _, result = proietti
    assert result["status"] in ("pass", "mismatch")
    _check(result, "proietti2024_sp500", result["status"])
    for key in PROIETTI_KEYS:
        assert key in result["computed"] and key in result["expected"]
        assert 0.0 <= result["computed"][key] <= 100.0
    assert [result["expected"][key] for key in PROIETTI_KEYS] == [31.66, 90.34, 80.91]
    assert result["tolerance_ko"] == _tolerance("dd_proietti", "proietti2024_sp500")
    assert "2000-01-03~2023-08-30" in result["computed"]["sample"]
    assert "2000-01-03~2023-08-30" in result["expected"]["sample"]
    # 판정: 세 값이 모두 ±0.5%p 안이면 pass
    statuses = [
        compare_numeric(result["computed"][key], result["expected"][key], 0.5)
        for key in PROIETTI_KEYS
    ]
    assert result["status"] == ("pass" if statuses == ["pass"] * 3 else "mismatch")


def test_proietti_follows_wp_definitions_and_model_revised_lane(proietti, proietti_close):
    ctx, result = proietti
    computed = result["computed"]
    # 입력이 곧 WP 표본이라 모델의 사후 이력(τ번째 거래일 뒤부터)과 같은 날·같은 국면이다
    revised = ctx.timeline[ctx.timeline["mode"] == "revised"].reset_index(drop=True)
    n = len(proietti_close)
    assert computed["days"] == n - TAU == len(revised)
    bear = (revised["state"] == "bear").to_numpy()
    assert computed["bear_days"] == int(bear.sum()) > 0
    assert computed["bear_share_pct"] == pytest.approx(100.0 * bear.mean())
    # WP 정의 1·2: D_t = max{P_t…P_{t−τ}} − P_t, U_t = P_t − min{P_t…P_{t−τ}} (t = τ…n)
    x = np.log(proietti_close)
    drawdown = (x.rolling(TAU + 1).max() - x).to_numpy()[TAU:]
    drawup = (x - x.rolling(TAU + 1).min()).to_numpy()[TAU:]
    assert computed["p_drawup_given_bear_pct"] == pytest.approx(100.0 * (drawup[bear] > 0).mean())
    assert computed["p_drawdown_given_bull_pct"] == pytest.approx(
        100.0 * (drawdown[~bear] > 0).mean()
    )
    flags = revised["flags"].str.split(",")
    assert computed["turning_points"] == int(
        flags.map(lambda f: "peak" in f or "trough" in f).sum()
    )


def test_proietti_runs_on_the_wp_sample_alone(proietti, proietti_close):
    _, inside = proietti
    # 표본 밖 자료(앞 5년, 뒤는 2023-08-31부터 10개월)를 붙여도 결과가 같다 — 전 표본 사후 이력을 자른 것이 아니고,
    # 표본 끝은 2023-08-31이 아니라 2023-08-30이다(R46)
    before = synthetic_daily_prices("1995-01-02", "1999-12-31", seed=42, crash=None)
    after = synthetic_daily_prices("2023-08-31", "2024-06-28", seed=43, crash=None)
    longer = as_market_series("spx_daily", pd.concat([before, proietti_close, after]), "US")
    outside = REPRODUCERS["proietti2024_sp500"](_bare("dd_proietti", "US", {"spx_daily": longer}))
    assert outside == inside


def test_proietti_denominator_is_nyse_sessions_from_tau():
    # NYSE 거래일 2000-01-03~2023-08-30은 5,953일 — t = τ부터 세면 분모 5,888일이고 WP의 약세 1,864일(§4)이
    # 31.66%가 된다(R46). 입력에 08-31이 있어도 표본은 08-30에서 끝난다
    import exchange_calendars as xcals

    sessions = xcals.get_calendar("XNYS", start="1999-01-04", end="2024-12-31").sessions_in_range(
        "2000-01-03", "2023-08-31"
    )
    days = pd.DatetimeIndex(sessions).tz_localize(None)
    close = pd.Series(
        100.0 * np.exp(np.cumsum(np.random.default_rng(44).normal(0.0002, 0.012, len(days)))),
        index=days,
    )
    spx = as_market_series("spx_daily", close, "US")
    result = REPRODUCERS["proietti2024_sp500"](_bare("dd_proietti", "US", {"spx_daily": spx}))
    assert len(days) == 5_954 and result["computed"]["days"] == 5_953 - TAU == 5_888
    assert round(100.0 * 1_864 / result["computed"]["days"], 2) == 31.66


def test_proietti_status_is_pass_only_when_all_three_are_within_half_a_point(proietti, monkeypatch):
    ctx, result = proietti
    from module.regimes.evaluate import reproduce

    original = reproduce.PROIETTI_EXPECTED["US"]
    computed = result["computed"]
    # 원문값을 계산값 ± 0.5%p로 바꾸면 pass, 하나라도 0.5%p를 넘으면 mismatch
    near = {**original, **{key: computed[key] + 0.5 for key in PROIETTI_KEYS}}
    monkeypatch.setitem(reproduce.PROIETTI_EXPECTED, "US", near)
    assert REPRODUCERS["proietti2024_sp500"](ctx)["status"] == "pass"
    far = {**near, "p_drawdown_given_bull_pct": computed["p_drawdown_given_bull_pct"] - 0.51}
    monkeypatch.setitem(reproduce.PROIETTI_EXPECTED, "US", far)
    assert REPRODUCERS["proietti2024_sp500"](ctx)["status"] == "mismatch"


# ---- lt2002_table1: ^GSPC 1928~1997, 네 필터의 구간 수·평균 지속(주) ---------------------------------


@pytest.fixture(scope="module")
def lt_close():
    return synthetic_daily_prices("1928-01-02", "1997-12-31", seed=21, drift=0.0002, vol=0.011)


def _spells(states):
    runs = [(state, len(list(group))) for state, group in itertools.groupby(states)]
    return [n for s, n in runs if s == "bull"], [n for s, n in runs if s == "bear"]


def test_lt2002_table1_counts_spells_and_weeks_on_the_window(lt_close):
    spx = as_market_series("spx_daily", lt_close, "US")
    ctx = _ctx("lt_filter", "US", {"spx_daily": spx})
    result = REPRODUCERS["lt2002_table1"](ctx)
    _check(result, "lt2002_table1", "qualitative")
    filters = result["computed"]["filters"]
    assert list(filters) == list(LT_FILTERS)
    # 기본 변형(20-15)은 모델 사후 이력의 구간과 같다(입력이 곧 1928~1997 창이다)
    revised = ctx.timeline.loc[ctx.timeline["mode"] == "revised", "state"].tolist()
    bull, bear = _spells(revised)
    assert (filters["20-15"]["spells"], filters["20-15"]["bear_spells"]) == (len(bull), len(bear))
    assert filters["20-15"]["mean_bull_weeks"] == pytest.approx(np.mean(bull) / 5)
    assert filters["20-15"]["mean_bear_weeks"] == pytest.approx(np.mean(bear) / 5)
    # 네 필터 모두 lt_filter_path 사후 열의 구간 — 표본 끝에서 잘린 마지막 구간도 센다(원문 표 1처럼)
    for name, (rise, fall) in LT_FILTERS.items():
        states = [s for s in lt_filter_path(lt_close, rise, fall)["revised"] if s is not None]
        bull, bear = _spells(states)
        assert filters[name] == {
            "spells": len(bull),
            "bear_spells": len(bear),
            "mean_bull_weeks": pytest.approx(np.mean(bull) / 5),
            "mean_bear_weeks": pytest.approx(np.mean(bear) / 5),
        }
        assert len(bull) > 3 and len(bear) > 3
    # 원문값은 설계 §10.1 그대로
    expected = result["expected"]["filters"]
    assert expected["20-15"] == {"spells": 38, "mean_bull_weeks": 119.8, "mean_bear_weeks": 42.63}
    assert {name: f["spells"] for name, f in expected.items()} == {
        "20-15": 38,
        "20-10": 66,
        "15-15": 48,
        "15-10": 86,
    }
    assert "1928-01-02~1997-12-31" in result["computed"]["sample"]


def test_lt2002_table1_ignores_data_outside_1928_1997(lt_close):
    inside = REPRODUCERS["lt2002_table1"](
        _bare("lt_filter", "US", {"spx_daily": as_market_series("spx_daily", lt_close, "US")})
    )
    before = synthetic_daily_prices("1927-12-01", "1927-12-30", seed=22, crash=None)
    after = synthetic_daily_prices("1998-01-02", "1999-12-31", seed=23, crash=None)
    longer = as_market_series("spx_daily", pd.concat([before, lt_close, after]), "US")
    assert REPRODUCERS["lt2002_table1"](_bare("lt_filter", "US", {"spx_daily": longer})) == inside


# ---- ps_edwards2003: KOSPI 사후 전환점·완결 국면 평균 지속 -----------------------------------------------

# 로그 수준 꼭짓점 — 원문 목록의 다섯 전환점(P 1991-07 … P 1999-12)과 창 밖 저점(2001-09)
KR_KNOTS = [
    ("1990-01", 0.0),
    ("1991-07", 0.5),
    ("1992-07", 0.1),
    ("1994-10", 0.7),
    ("1998-09", -0.2),
    ("1999-12", 0.6),
    ("2001-09", 0.0),
    ("2003-12", 0.4),
]


def _knot_close(knots):
    months = pd.period_range(knots[0][0], knots[-1][0], freq="M")
    where = [months.get_loc(P(month)) for month, _ in knots]
    levels = np.interp(np.arange(len(months)), where, [level for _, level in knots])
    return monthly_to_daily(pd.Series(levels, index=months))


def _ps_result(knots, region="KR"):
    key = "kospi_daily" if region == "KR" else "spx_daily"
    series = as_market_series(key, _knot_close(knots), region)
    return REPRODUCERS["ps_edwards2003"](_bare("ps_dating", region, {key: series}))


def test_ps_edwards2003_reports_kospi_turns_and_complete_phase_durations():
    result = _ps_result(KR_KNOTS)
    _check(result, "ps_edwards2003", "qualitative")
    computed = result["computed"]
    # 원문 표본 끝(2001-01)까지만 — 레이크는 1990-01부터라 겹치는 구간이다. 창 밖 저점 2001-09는 없다
    assert computed["window"] == "1990-01~2001-01"
    assert [
        (p["kind"], p["month"], p["nearest"], p["diff_months"]) for p in computed["turning_points"]
    ] == [
        ("peak", "1991-07", "1991-07", 0),
        ("trough", "1992-07", "1992-07", 0),
        ("peak", "1994-10", "1994-10", 0),
        ("trough", "1998-09", "1998-09", 0),
        ("peak", "1999-12", "1999-12", 0),
    ]
    assert computed["turns"] == [
        {"kind": k, "month": m}
        for k, m in (
            ("peak", "1991-07"),
            ("trough", "1992-07"),
            ("peak", "1994-10"),
            ("trough", "1998-09"),
            ("peak", "1999-12"),
        )
    ]
    # 완결 국면만 센다: 강세 1992-07→1994-10 27·1998-09→1999-12 15개월, 약세 1991-07→1992-07 12·1994-10→1998-09
    # 47개월. 처음(1990-01~1991-07 상승)과 끝(1999-12 뒤 하락)의 미완 국면은 빠진다
    assert (computed["n_bull"], computed["n_bear"]) == (2, 2)
    assert (computed["mean_bull_months"], computed["mean_bear_months"]) == (21.0, 29.5)
    expected = result["expected"]
    assert (expected["mean_bull_months"], expected["mean_bear_months"]) == (18.4, 18.1)
    assert [(p["kind"], p["month"]) for p in expected["turning_points"]] == [
        ("peak", "1991-07"),
        ("trough", "1992-07"),
        ("peak", "1994-10"),
        ("trough", "1998-09"),
        ("peak", "1999-12"),
    ]


def test_ps_edwards2003_reports_month_difference_without_assuming_exact_month():
    knots = [(m, v) if m != "1994-10" else ("1994-12", v) for m, v in KR_KNOTS]
    points = {(p["kind"], p["month"]): p for p in _ps_result(knots)["computed"]["turning_points"]}
    assert (points[("peak", "1994-10")]["nearest"], points[("peak", "1994-10")]["diff_months"]) == (
        "1994-12",
        2,
    )
    assert points[("peak", "1991-07")]["diff_months"] == 0
    # 같은 종류의 계산 전환점이 없으면 nearest·diff_months는 None이다
    flat = [("1990-01", 0.0), ("2003-12", 1.0)]
    for point in _ps_result(flat)["computed"]["turning_points"]:
        assert point["nearest"] is None and point["diff_months"] is None


def test_ps_edwards2003_nearest_turn_tie_takes_the_earlier_month():
    # 원문 P 1994-10 자리에 같은 높이의 정점 둘(1993-10·1995-10)과 그 사이 저점 — 둘 다 12개월 떨어져 앞의 것을 적는다
    knots = []
    for month, level in KR_KNOTS:
        knots += (
            [("1993-10", 0.7), ("1994-10", 0.3), ("1995-10", 0.7)]
            if month == "1994-10"
            else [(month, level)]
        )
    result = _ps_result(knots)
    peaks = [t["month"] for t in result["computed"]["turns"] if t["kind"] == "peak"]
    assert peaks == ["1991-07", "1993-10", "1995-10", "1999-12"]
    point = next(p for p in result["computed"]["turning_points"] if p["month"] == "1994-10")
    assert (point["nearest"], point["diff_months"]) == ("1993-10", -12)


def test_results_are_plain_json_even_from_numpy_and_nan():
    from module.regimes.evaluate import reproduce

    raw = {
        "nan": np.float64("nan"),
        "inf": math.inf,
        "pair": (np.int64(3), np.bool_(True), np.float32(0.5)),
        1: [None, "x"],
    }
    assert reproduce._plain(raw) == {
        "nan": None,
        "inf": None,
        "pair": [3, True, 0.5],
        "1": [None, "x"],
    }
    _assert_plain(reproduce._plain(raw))
    with pytest.raises(TypeError):
        reproduce._plain({"month": P("2001-01")})  # 재현 함수가 문자열로 바꿔 넣는다


def test_ps_edwards2003_us_uses_the_edwards_sample():
    # 미국 원문 표본 1975-12~2001-01 — 꼭짓점을 그 안에 둔다(강세 30개월, 약세 10개월)
    knots = [
        ("1975-01", 0.0),
        ("1980-06", 0.6),
        ("1981-04", 0.2),
        ("1983-10", 0.9),
        ("1984-08", 0.5),
        ("2003-12", 1.5),
    ]
    result = _ps_result(knots, region="US")
    _check(result, "ps_edwards2003", "qualitative")
    computed = result["computed"]
    assert computed["window"] == "1975-12~2001-01" and "turning_points" not in computed
    assert computed["turns"] == [
        {"kind": "peak", "month": "1980-06"},
        {"kind": "trough", "month": "1981-04"},
        {"kind": "peak", "month": "1983-10"},
        {"kind": "trough", "month": "1984-08"},
    ]
    assert (computed["mean_bull_months"], computed["mean_bear_months"]) == (30.0, 10.0)
    assert (result["expected"]["mean_bull_months"], result["expected"]["mean_bear_months"]) == (
        31.9,
        8.7,
    )
    # 미국 수치는 Edwards et al.이 Pagan–Sossounov 원문의 미국 전환점으로 계산한 것이다(USD S&P/IFC 지수가 아니다)
    assert "Pagan–Sossounov" in result["expected"]["sample"]
    assert "IFC" not in result["expected"]["sample"]
    assert "미국 수치(1975~2000)는 Pagan–Sossounov" in result["note"]


# ---- cooper2004_down_months·cgh2004_down_months: 모델 m월 행 = 원문 m+1월 상태 --------------------------


def test_cooper2004_counts_paper_months_with_one_month_shift():
    months = pd.period_range("1929-12", "1995-12", freq="M")
    bear = {"1929-12", "1950-03", "1995-05", "1995-06"}
    states = ["bear" if str(m) in bear else "normal" for m in months]
    spx = _spx("1927-12-30", "1996-12-31")
    result = REPRODUCERS["cooper2004_down_months"](
        _bare("dm_bear", "US", {"spx_daily": spx}, timeline=_monthly_rows(months, states))
    )
    _check(result, "cooper2004_down_months", "qualitative")
    computed = result["computed"]
    # 1929-12 행 → 원문 1930-01(창 안), 1995-05 → 1995-06(창 안), 1995-06 → 1995-07(창 밖)
    assert computed["window"] == "1930-01~1995-06" and computed["months"] == 786
    assert (computed["down"], computed["up"]) == (3, 783)
    assert (result["expected"]["down"], result["expected"]["up"]) == (131, 667)
    assert result["expected"]["months"] == 798


def test_cooper2004_on_dm_bear_lane_starts_after_24_months_of_gspc():
    spx = _spx("1927-12-30", "1996-12-31", seed=12)
    ctx = _ctx("dm_bear", "US", {"spx_daily": spx})
    computed = REPRODUCERS["cooper2004_down_months"](ctx)["computed"]
    # ^GSPC 첫 월말(1927-12)에서 24개월 뒤 첫 행 1929-12 → 원문 1930-01부터 겹친다
    assert computed["window"] == "1930-01~1995-06" and computed["months"] == 786
    lane = ctx.timeline[ctx.timeline["mode"] == "realtime"]
    paper = pd.PeriodIndex(lane["ref_period"], freq="M") + 1
    inside = lane[(paper >= P("1929-01")) & (paper <= P("1995-06"))]
    assert computed["down"] == int((inside["state"] == "bear").sum())
    assert computed["down"] + computed["up"] == 786


def test_cgh2004_counts_both_lanes_on_the_overlap_window():
    spx = _spx("1927-12-30", "1996-12-31", seed=13)
    ctx = _ctx("cgh_state", "US", {"spx_daily": spx})
    result = REPRODUCERS["cgh2004_down_months"](ctx)
    _check(result, "cgh2004_down_months", "qualitative")
    computed = result["computed"]
    # 36개월 창의 첫 행 1930-12 → 원문 1931-01, 12개월 창의 첫 행 1928-12 → 원문 1929-01(원문 창 전체)
    assert (computed["36"]["window"], computed["36"]["months"]) == ("1931-01~1995-06", 774)
    assert (computed["12"]["window"], computed["12"]["months"]) == ("1929-01~1995-06", 798)
    for name, lane in (("36", ctx.timeline), ("12", ctx.variants["12"])):
        lane = lane[lane["mode"] == "realtime"]
        paper = pd.PeriodIndex(lane["ref_period"], freq="M") + 1
        inside = lane[(paper >= P("1929-01")) & (paper <= P("1995-06"))]
        down = int((inside["state"] == "down").sum())
        assert (computed[name]["down"], computed[name]["up"]) == (down, len(inside) - down)
        assert computed[name]["down_pct"] == pytest.approx(100.0 * down / len(inside))
    expected = result["expected"]
    assert (expected["36"]["down"], expected["36"]["months"]) == (124, 798)
    assert (expected["12"]["down"], expected["12"]["down_pct"]) == (219, 27)


# ---- ghm2023_shares·ghm2023_sharpe: 실시간 국면의 시간 비중·다음 달 유지, MED 전략 Sharpe ------------------

GHM_CYCLE = [
    "bull_phase",
    "bull_phase",
    "correction",
    "bull_phase",
    "bear_phase",
    "bear_phase",
    "rebound",
]


def _ghm_lane():
    """1968-06~2019-06 실시간 국면(7개월 순환) — 1990-05는 빠진 달(R19: 다음 달 쌍을 끊는다)."""
    months = pd.period_range("1968-06", "2019-06", freq="M")
    states = [GHM_CYCLE[i % len(GHM_CYCLE)] for i in range(len(months))]
    keep = months != P("1990-05")
    return months[keep], [s for s, k in zip(states, keep) if k]


def _ghm_spx():
    return _spx("1968-01-02", "2019-06-28", seed=14)


def test_ghm2023_shares_time_shares_and_next_month_persistence():
    months, states = _ghm_lane()
    ctx = _bare(
        "ghm_cycle", "US", {"spx_daily": _ghm_spx()}, timeline=_monthly_rows(months, states)
    )
    result = REPRODUCERS["ghm2023_shares"](ctx)
    _check(result, "ghm2023_shares", "qualitative")
    computed = result["computed"]
    by_month = dict(zip(months, states))
    inside = [m for m in months if P("1969-01") <= m <= P("2018-12")]
    assert computed["window"] == "1969-01~2018-12" and computed["months"] == len(inside) == 599
    share = (
        lambda names: 100.0 * sum(by_month[m] in names for m in inside) / len(inside)
    )  # noqa: E731
    assert computed["bull_pct"] == pytest.approx(share({"bull_phase"}))
    assert computed["bear_pct"] == pytest.approx(share({"bear_phase"}))
    assert computed["correction_rebound_pct"] == pytest.approx(share({"correction", "rebound"}))
    pairs = [
        (by_month[m], by_month[m + 1])
        for m in inside
        if m + 1 in by_month and m + 1 <= P("2018-12")
    ]
    stay = (
        lambda s: 100.0 * sum(b == s for a, b in pairs if a == s) / sum(a == s for a, _ in pairs)
    )  # noqa: E731
    assert computed["bull_to_bull_pct"] == pytest.approx(stay("bull_phase"))
    assert computed["bear_to_bear_pct"] == pytest.approx(stay("bear_phase"))
    # 빠진 달 1990-05의 앞뒤 쌍은 세지 않는다
    assert len(pairs) == 599 - 1 - 1
    expected = result["expected"]
    assert [expected[k] for k in ("bull_pct", "bear_pct", "correction_rebound_pct")] == [
        48.3,
        16.7,
        35.0,
    ]
    assert (expected["bull_to_bull_pct"], expected["bear_to_bear_pct"]) == (63.0, 55.0)


def test_ghm2023_sharpe_med_strategy_after_audit():
    months, states = _ghm_lane()
    rng = np.random.default_rng(5)
    fast = rng.normal(0.5, 4.0, len(months))  # 월 초과수익 %
    ends = pd.PeriodIndex(months, freq="M").to_timestamp(how="end").normalize()
    indicators = pd.concat(
        [
            pd.DataFrame(
                {"date": ends, "mode": "realtime", "indicator": "fast_excess_1m", "value": fast}
            ),
            pd.DataFrame(
                {
                    "date": ends,
                    "mode": "realtime",
                    "indicator": "slow_mean_excess_12m",
                    "value": 99.0,
                }
            ),
        ],
        ignore_index=True,
    )[INDICATOR_COLUMNS]
    ctx = _bare(
        "ghm_cycle",
        "US",
        {"spx_daily": _ghm_spx()},
        timeline=_monthly_rows(months, states),
        audits=(_audit("ghm_cycle"),),
        indicators=indicators,
    )
    result = REPRODUCERS["ghm2023_sharpe"](ctx)
    _check(result, "ghm2023_sharpe", "qualitative")
    # MED(원문 §2.3 식 13) = ½ SLOW + ½ FAST: 강세 +1, 약세 −1, 조정·반등 0 — 달 t의 국면으로 t+1월 초과수익을 받는다
    weight = {"bull_phase": 1.0, "bear_phase": -1.0, "correction": 0.0, "rebound": 0.0}
    state, ret = dict(zip(months, states)), dict(zip(months, fast))
    held = [m for m in months if P("1969-01") <= m <= P("2018-12") and m - 1 in state]
    med = np.array([weight[state[m - 1]] * ret[m] for m in held])
    market = np.array([ret[m] for m in held])
    sharpe = lambda r: r.mean() / r.std(ddof=1) * math.sqrt(12)  # noqa: E731
    computed = result["computed"]
    assert computed["window"] == "1969-01~2018-12" and computed["months"] == len(held) == 598
    assert computed["med_sharpe"] == pytest.approx(sharpe(med))
    assert computed["market_sharpe"] == pytest.approx(sharpe(market))
    assert (result["expected"]["market_sharpe"], result["expected"]["med_sharpe"]) == (0.38, 0.51)
    # 수익형 재현은 원문의 백테스트 시점(t월 말 종가 진입)이고 실행 가능한 시점이 아님을 적는다(R45)
    assert ORIGINAL_TIMING in result["note"]


def test_ghm2023_sharpe_without_the_fast_indicator_raises():
    # R59 — 입력이 원문 표본을 덮는데 지표 fast_excess_1m의 실시간 행이 없으면 배선 결함이다. cgh2004_down_months의
    # 변형 "12"처럼 오류를 내고(실행기가 그 단위를 failed로 남긴다) 표본 미보유(unmeasured)로 읽히지 않는다
    months, states = _ghm_lane()
    ends = pd.PeriodIndex(months, freq="M").to_timestamp(how="end").normalize()
    slow_only = pd.DataFrame(
        {"date": ends, "mode": "realtime", "indicator": "slow_mean_excess_12m", "value": 0.5}
    )[INDICATOR_COLUMNS]
    revised_only = pd.DataFrame(
        {"date": ends, "mode": "revised", "indicator": "fast_excess_1m", "value": 0.5}
    )[INDICATOR_COLUMNS]
    empty = pd.DataFrame({column: [] for column in INDICATOR_COLUMNS})
    for indicators in (None, empty, slow_only, revised_only):
        ctx = _bare(
            "ghm_cycle",
            "US",
            {"spx_daily": _ghm_spx()},
            timeline=_monthly_rows(months, states),
            audits=(_audit("ghm_cycle"),),
            indicators=indicators,
        )
        with pytest.raises(ValueError, match="fast_excess_1m"):
            REPRODUCERS["ghm2023_sharpe"](ctx)


# ---- jpm2017_risk: 월말 판정(refit 행)으로 한 달 보유 — 매수 보유 대비 변동성·최대낙폭 ----------------------


def _jpm_up(month):
    return month.month % 4 != 0


def test_jpm2017_risk_monthly_timing_strategy_after_audit():
    closes = synthetic_daily_prices("1975-01-02", "2017-06-30", seed=61, drift=0.0003, vol=0.011)
    days = closes.index
    month_end = pd.Series(days, index=days).groupby(days.to_period("M")).max()
    # 월말 s에 refit=s 행(재추정이 처음 쓰인 판정)과 다음 영업일 같은 refit의 반대 상태 행
    refs, states, flags = [], [], []
    for month, s in month_end.items():
        if month > P("2017-05"):
            continue
        following = days[days.get_loc(s) + 1]
        up = _jpm_up(month)
        for day, state in ((s, up), (following, not up)):
            refs.append(day)
            states.append("up" if state else "down")
            flags.append(f"refit={s:%Y-%m-%d}")
    refs = pd.DatetimeIndex(refs)
    timeline = _rows(refs.strftime("%Y-%m-%d"), states, us_close_available(refs))
    timeline["flags"] = flags
    spx = as_market_series("spx_daily", closes, "US")
    ctx = _bare("jpm_hmm", "US", {"spx_daily": spx}, timeline=timeline, audits=(_audit("jpm_hmm"),))
    result = REPRODUCERS["jpm2017_risk"](ctx)
    _check(result, "jpm2017_risk", "qualitative")

    # 판정 1975-01 … 2017-04 월말. 원문 방식(R45): 판정일(그달 마지막 거래일 s) 종가에 들어가 다음 판정일 종가까지
    # 보유한다 — 다음 영업일의 반대 상태 행은 쓰지 않는다. Down이면 수익 0
    decisions = [(m, s) for m, s in month_end.items() if P("1975-01") <= m <= P("2017-04")]
    entries = [days.get_loc(s) for _, s in decisions]
    px = closes.to_numpy()
    ret = px[1:] / px[:-1] - 1.0
    spans = list(zip(entries[:-1], entries[1:]))
    long_only = np.concatenate([ret[lo:hi] for lo, hi in spans])
    timing = np.concatenate(
        [ret[lo:hi] * (1.0 if _jpm_up(m) else 0.0) for (lo, hi), (m, _) in zip(spans, decisions)]
    )

    def risk(r):
        wealth = np.concatenate(([1.0], np.cumprod(1.0 + r)))
        drawdown = 1.0 - wealth / np.maximum.accumulate(wealth)
        return {
            "volatility_pct": pytest.approx(r.std(ddof=1) * math.sqrt(252) * 100.0),
            "max_drawdown_pct": pytest.approx(drawdown.max() * 100.0),
        }

    computed = result["computed"]
    assert computed["long_only"] == risk(long_only)
    assert computed["timing"] == risk(timing)
    assert computed["months"] == len(spans) == 507
    assert computed["up_months"] == sum(_jpm_up(m) for m, _ in decisions[:-1])
    assert computed["window"] == "1975-01-31~2017-04-28"
    assert computed["window"] == f"{days[entries[0]]:%Y-%m-%d}~{days[entries[-1]]:%Y-%m-%d}"
    assert result["expected"]["long_only"] == {"volatility_pct": 16.8, "max_drawdown_pct": 56.8}
    assert result["expected"]["timing"] == {"volatility_pct": 11, "max_drawdown_pct": 38.4}
    assert ORIGINAL_TIMING in result["note"]


def test_jpm2017_risk_rejects_a_decision_day_without_a_close():
    # 판정 행의 날짜에 종가가 없으면 입력과 timeline이 어긋난 것이다 — 조용히 다른 날로 옮기지 않는다
    closes = synthetic_daily_prices("1975-01-02", "2017-06-30", seed=62, crash=None)
    days = closes.index
    month_end = pd.Series(days, index=days).groupby(days.to_period("M")).max()
    refs = pd.DatetimeIndex([s for m, s in month_end.items() if m <= P("2017-05")])
    timeline = _rows(refs.strftime("%Y-%m-%d"), ["up"] * len(refs), us_close_available(refs))
    timeline["flags"] = [f"refit={s:%Y-%m-%d}" for s in refs]
    spx = as_market_series("spx_daily", closes.drop(month_end[P("1990-06")]), "US")
    ctx = _bare("jpm_hmm", "US", {"spx_daily": spx}, timeline=timeline, audits=(_audit("jpm_hmm"),))
    with pytest.raises(ValueError, match="1990-06-29"):
        REPRODUCERS["jpm2017_risk"](ctx)


# ---- current_regime_phase: 같은 입력의 phase_frame과 월별 국면이 모두 같으면 pass ------------------------


def _phase_inputs():
    cli = synthetic_monthly("2000-01-01", "2010-12-01", seed=31, level=100.0, vol=0.6)
    cpi = synthetic_monthly("2000-01-01", "2010-12-01", seed=32, level=100.0, vol=0.4)
    return {
        "cli_usa_monthly": monthly_series("cli_usa_monthly", cli, MonthlyLag(20)),
        "cpi_us_monthly": monthly_series("cpi_us_monthly", cpi, MonthlyLag(20)),
    }


def test_current_regime_phase_pass_and_mismatch():
    inputs = _phase_inputs()
    ctx = _ctx("insight_phase", "US", inputs)
    result = REPRODUCERS["current_regime_phase"](ctx)
    _check(result, "current_regime_phase", "pass")
    months = len(
        regime.phase_frame(inputs["cli_usa_monthly"].latest(), inputs["cpi_us_monthly"].latest())
    )
    assert result["computed"]["months"] == result["expected"]["months"] == months == 117
    assert (result["computed"]["mismatches"], result["computed"]["first_mismatch"]) == (0, None)
    # 한 달 국면을 바꾸면 mismatch이고 그 달을 적는다
    timeline = ctx.timeline.copy()
    i = 40
    flipped = "deflation" if timeline.loc[i, "state"] != "deflation" else "goldilocks"
    screen = timeline.loc[i, "state"]
    timeline.loc[i, "state"] = flipped
    tampered = REPRODUCERS["current_regime_phase"](dataclasses.replace(ctx, timeline=timeline))
    _check(tampered, "current_regime_phase", "mismatch")
    assert tampered["computed"]["mismatches"] == 1
    assert tampered["computed"]["first_mismatch"] == {
        "month": timeline.loc[i, "ref_period"],
        "model": flipped,
        "screen": screen,
    }
    # 행이 빠진 달도 불일치다
    missing = REPRODUCERS["current_regime_phase"](
        dataclasses.replace(ctx, timeline=ctx.timeline.drop(index=[5]).reset_index(drop=True))
    )
    assert missing["status"] == "mismatch" and missing["computed"]["mismatches"] == 1
    assert missing["computed"]["first_mismatch"]["model"] is None


# ---- current_risk_gauge: 같은 입력의 현행 risk_gauge와 상대오차 1e-9 -----------------------------------


def _gauge_inputs():
    days = ("2000-01-03", "2003-12-31")
    hyg = synthetic_daily_prices(*days, seed=51)
    ief = synthetic_daily_prices(*days, seed=52, drift=0.0001, vol=0.004, crash=None)
    curve = synthetic_daily_prices(*days, seed=53, drift=0.0, vol=0.01, crash=None) / 50.0 - 1.0
    vix = synthetic_daily_prices(*days, seed=54, drift=0.0, vol=0.03, crash=None) / 5.0
    unrate = synthetic_monthly("1998-01-01", "2003-11-01", seed=55, level=5.0, vol=0.15).round(1)
    return {
        "t10y2y_daily": market_series("t10y2y_daily", curve.round(2), fred_daily_available),
        "hyg_daily": as_market_series("hyg_daily", hyg, "US"),
        "ief_daily": as_market_series("ief_daily", ief, "US"),
        "vix_daily": market_series("vix_daily", vix.round(2), fred_daily_available),
        "unrate_monthly": monthly_series("unrate_monthly", unrate, MonthlyLag(12)),
    }


def test_current_risk_gauge_pass_and_mismatch_through_the_pure_screen_function(monkeypatch):
    ctx = _ctx("insight_gauge", "US", _gauge_inputs())

    # 현행 화면의 원천 읽기(_fred·_hyg_ief)와 risk_gauge()는 부르지도 바꾸지도 않는다 — 같은 입력을 순수 함수
    # risk_gauge_from에 넘긴다(R44)
    def forbidden(*args, **kwargs):
        raise AssertionError("E6는 현행 화면의 원천을 읽지 않는다")

    for name in ("_fred", "_hyg_ief", "risk_gauge"):
        monkeypatch.setattr(regime, name, forbidden)
    pure, calls = regime.risk_gauge_from, []
    monkeypatch.setattr(
        regime,
        "risk_gauge_from",
        lambda *args, **kwargs: calls.append(args) or pure(*args, **kwargs),
    )
    loaders = (regime._fred, regime._hyg_ief)
    result = REPRODUCERS["current_risk_gauge"](ctx)
    _check(result, "current_risk_gauge", "pass")
    assert (regime._fred, regime._hyg_ief) == loaders
    # 마지막 사후 점수 한 번 + 대조한 실시간 행마다 한 번
    assert len(calls) == 1 + result["computed"]["realtime_checked"]
    revised = ctx.timeline[ctx.timeline["mode"] == "revised"]
    assert result["computed"]["last_score"] == revised["score"].iloc[-1]
    assert result["expected"]["last_score"] == pytest.approx(revised["score"].iloc[-1], rel=1e-9)
    assert result["computed"]["realtime_checked"] >= 10
    assert (
        result["computed"]["realtime_mismatches"] == result["expected"]["realtime_mismatches"] == 0
    )
    # 마지막 사후 점수를 1e-6만큼 바꾸면 mismatch
    timeline = ctx.timeline.copy()
    last = timeline.index[timeline["mode"] == "revised"][-1]
    timeline.loc[last, "score"] *= 1.0 + 1e-6
    tampered = REPRODUCERS["current_risk_gauge"](dataclasses.replace(ctx, timeline=timeline))
    _check(tampered, "current_risk_gauge", "mismatch")
    # 실시간 행 하나(대조하는 첫 행)를 바꿔도 mismatch
    timeline = ctx.timeline.copy()
    first = timeline.index[timeline["mode"] == "realtime"][0]
    timeline.loc[first, "score"] += 1.0
    tampered = REPRODUCERS["current_risk_gauge"](dataclasses.replace(ctx, timeline=timeline))
    assert tampered["status"] == "mismatch" and tampered["computed"]["realtime_mismatches"] == 1
