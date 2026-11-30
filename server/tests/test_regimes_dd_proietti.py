"""dd_proietti — Proietti (CEIS WP 576, 2024 · IJF 2026) 낙폭 기반 강세·약세 연표.

전환점은 τ-최고가·τ-최저가 뒤 경과일 사슬 S⁺·S⁻로 고른다(원문 정의 1·2, §4 두 단계). 실시간 이력은
전환점 후보를 확정일(후보일 + k거래일)부터 반영하고, 사후 이력은 전 표본 전환점으로 전환일 다음 날부터 소급한다.
"""

import numpy as np
import pandas as pd
import pytest

from module.regimes import registry
from module.regimes.models.chronology import proietti_turning_points
from module.regimes.pit.series import PitSeries
from module.regimes.store import TIMELINE_COLUMNS
from module.regimes.testing import as_market_series, run_model, synthetic_daily_prices


def _zigzag():
    # 0~10일 상승, 11~20일 하락, 21~30일 상승 (일 1%) — 원문 WP §2 정의의 최소 예
    r = [0.0] + [0.01] * 10 + [-0.01] * 10 + [0.01] * 10
    lp = pd.Series(np.cumsum(r), index=pd.bdate_range("2001-01-01", periods=31))
    return lp


def test_proietti_confirms_after_k_days():
    tps = proietti_turning_points(_zigzag(), tau=5, k=2)
    days = _zigzag().index
    assert tps == [("peak", days[10], days[12]), ("trough", days[20], days[22])]


def test_dd_proietti_realtime_is_confirmation_date():
    px = np.exp(_zigzag()) * 100
    out = run_model("dd_proietti", {"kospi_daily": px}, "KR").variants["5-2"]  # 비기본 변형(τ5·k2)
    rt = out.set_index("ref_period")["state"]
    days = px.index.strftime("%Y-%m-%d")
    assert days[11] not in rt.index  # 확정(12번째 날) 전에는 행이 없다
    assert rt[days[12]] == "bear" and rt[days[21]] == "bear" and rt[days[22]] == "bull"


# ---- 손으로 만든 경로 — 정수 수준 × 0.01이라 같은 수준은 정확히 같은 값이다(동점을 그대로 만든다) ------------


def _log_prices(levels, start="2001-01-01"):
    values = 0.01 * np.asarray(levels, dtype="float64")
    return pd.Series(values, index=pd.bdate_range(start, periods=len(values)))


def _run(a, b, step=1):
    """a에서 b까지 step씩(양 끝 포함)."""
    return list(range(a, b + (step if b >= a else -step), step if b >= a else -step))


# 0~10일 0 → 10, 눌림 9·8, 13~16일 → 12, 17~30일 → −2, 31~40일 → 8. 눌림 바닥 8(12일째)은 창 안에 7(7일째)이
# 있어 τ-최저가가 아니다 — 정점 후보 10일째(10)와 16일째(12) 사이에 저점 후보가 없다
HIGHER_SECOND = _run(0, 10) + [9, 8] + _run(9, 12) + _run(11, -2) + _run(-1, 8)
# 0~10일 0 → 100(10씩), 11일째 80으로 급락, 12~17일 81 → 86, 18~43일 → 60, 44~53일 → 70. 급락한 80은 창 안에
# 60·70이 있어 τ-최저가가 아니다 — 정점 후보 10일째(100)와 17일째(86) 사이에 저점 후보가 없다
HIGHER_FIRST = _run(0, 100, 10) + [80] + _run(81, 86) + _run(85, 60) + _run(61, 70)


@pytest.mark.parametrize("sign", [1, -1])
def test_proietti_alternation_keeps_higher_peak(sign):
    # 원문 §4 2단계: 저점 없이 이어진 정점 후보는 로그 가격이 높은 쪽만 남는다. 부호를 뒤집으면(sign = −1)
    # 같은 경로가 정점 없이 이어진 저점 후보가 되고 낮은 쪽만 남는다
    first, second = ("peak", "trough") if sign == 1 else ("trough", "peak")
    later = _log_prices([sign * v for v in HIGHER_SECOND])
    days = later.index
    assert proietti_turning_points(later, tau=5, k=2) == [
        (first, days[16], days[18]),  # 10일째 후보는 지워진다
        (second, days[30], days[32]),
    ]
    earlier = _log_prices([sign * v for v in HIGHER_FIRST])
    days = earlier.index
    assert proietti_turning_points(earlier, tau=5, k=2) == [
        (first, days[10], days[12]),  # 17일째 후보는 지워진다
        (second, days[43], days[45]),
    ]


@pytest.mark.parametrize("sign", [1, -1])
def test_proietti_alternation_keeps_the_later_of_two_equal_peaks(sign):
    # 0 → 10(10일째) → 8 → 10(14일째) → −2 → 8. 두 정점 후보의 로그 가격이 같다 — 원문은 동점을 정하지 않아,
    # 사슬이 같은 극값의 가장 최근 날을 0으로 세듯 교대도 뒤의 후보를 남긴다(설계 판단). 부호를 뒤집으면 저점이다
    first, second = ("peak", "trough") if sign == 1 else ("trough", "peak")
    lp = _log_prices([sign * v for v in _run(0, 10) + [9, 8, 9, 10] + _run(9, -2) + _run(-1, 8)])
    days = lp.index
    assert proietti_turning_points(lp, tau=5, k=2) == [
        (first, days[14], days[16]),
        (second, days[26], days[28]),
    ]


def test_proietti_flat_top_and_bottom_date_to_their_last_day():
    # 원문은 연속 분포를 가정해 동점을 다루지 않는다. 창 안 같은 최고가(최저가)는 가장 최근 날로 센다(설계
    # 판단) — 그래서 "다음 k개 종가보다 높다"(원문 설명)가 엄격 비교가 되고, 평탄한 꼭대기 10(10~12일째)과
    # 바닥 0(22~23일째)은 마지막 날이 전환일이다
    lp = _log_prices(_run(0, 10) + [10, 10] + _run(9, 0) + [0] + _run(1, 9))
    days = lp.index
    assert proietti_turning_points(lp, tau=5, k=2) == [
        ("peak", days[12], days[14]),
        ("trough", days[23], days[25]),
    ]


def test_proietti_needs_tau_plus_2k_plus_1_days():
    # 후보 t는 앞 k일의 사슬(τ + k ≤ t)과 확정할 다음 k일(t + k ≤ 마지막 날)이 있어야 본다 — τ5·k2면 t는
    # 7일째(0부터) 이후·마지막 날 2일 전 이전이고, 자료가 τ + 2k + 1 = 10일보다 짧으면 전환점이 없다
    tent = _log_prices(_run(0, 7) + [6, 5])  # 10일 — 7일째 정점이 마지막 날 확정된다
    assert proietti_turning_points(tent, tau=5, k=2) == [("peak", tent.index[7], tent.index[9])]
    assert proietti_turning_points(tent.iloc[:9], tau=5, k=2) == []  # 확정할 다음 k일이 모자란다
    early = _log_prices(_run(1, 7) + _run(6, 0))  # 14일이지만 정점이 6일째 — 앞 사슬이 모자란다
    assert proietti_turning_points(early, tau=5, k=2) == []
    assert proietti_turning_points(_log_prices([]), tau=5, k=2) == []


def _literal_turning_points(lp, tau, k):
    """원문 정의 1·2와 §4 두 단계를 하루씩 그대로 옮긴 참조 구현(같은 극값은 두 단계 모두 가장 최근 날)."""
    x = lp.to_numpy()

    def lead(t, sign):  # 창 {x_t … x_{t−τ}}의 최대(sign 1)·최소(sign −1)가 몇 거래일 전인가
        window = [sign * x[t - i] for i in range(tau + 1)]
        return window.index(max(window))  # 같은 값이면 가장 작은 i(가장 최근 날)

    s_plus = {t: lead(t, 1) for t in range(tau, len(x))}
    s_minus = {t: lead(t, -1) for t in range(tau, len(x))}
    candidates = []
    for t in range(tau + k, len(x) - k):
        steps = range(1, k + 1)
        if s_plus[t] == 0 and all(s_minus[t - j] > 0 and s_plus[t + j] == j for j in steps):
            candidates.append((t, "peak", 1))
        if s_minus[t] == 0 and all(s_plus[t - j] > 0 and s_minus[t + j] == j for j in steps):
            candidates.append((t, "trough", -1))
    turns = []
    for t, kind, sign in candidates:
        if not turns or turns[-1][1] != kind:
            turns.append((t, kind))
        elif sign * x[t] >= sign * x[turns[-1][0]]:
            turns[-1] = (t, kind)
    return [(kind, lp.index[t], lp.index[t + k]) for t, kind in turns]


def test_proietti_matches_a_literal_reading_of_the_definitions():
    rng = np.random.default_rng(20261130)
    found = 0
    for trial in range(24):
        n = int(rng.integers(10, 220))
        if trial % 2:  # 정수 걸음 — 평탄한 날과 같은 수준(동점)이 자주 나온다
            lp = _log_prices(np.cumsum(rng.integers(-2, 3, size=n)))
        else:
            lp = pd.Series(
                np.cumsum(0.01 * rng.standard_normal(n)),
                index=pd.bdate_range("2001-01-01", periods=n),
            )
        for tau, k in [(5, 2), (10, 3), (15, 5)]:
            expected = _literal_turning_points(lp, tau, k)
            assert proietti_turning_points(lp, tau, k) == expected, (trial, tau, k)
            found += len(expected)
    assert found > 100  # 전환점이 충분히 나오는 자료로 비교했다


def test_proietti_turning_points_rejects_bad_input():
    lp = _zigzag()
    with pytest.raises(ValueError, match="DatetimeIndex"):
        proietti_turning_points(pd.Series(lp.to_numpy()), tau=5, k=2)
    with pytest.raises(ValueError, match="오름차순"):
        proietti_turning_points(lp.iloc[::-1], tau=5, k=2)
    with pytest.raises(ValueError, match="NaN"):
        proietti_turning_points(lp.where(lp.index != lp.index[3]), tau=5, k=2)
    for tau, k in [(5, 6), (5, 0), (0, 0)]:  # 원문: τ ≥ 1, k ≤ τ인 양의 정수
        with pytest.raises(ValueError, match="1 ≤ k ≤ τ"):
            proietti_turning_points(lp, tau=tau, k=k)


# ---- 모델(실시간·사후 이력, 변형, 지표) ----------------------------------------------------------------


def test_dd_proietti_realtime_keeps_the_phase_when_a_higher_peak_replaces_the_last_one():
    # 10일째 정점이 12일째 확정되면 약세. 저점 없이 더 높은 16일째 정점이 18일째 확정되면 교대가 전환일을 옮기지만
    # 국면은 약세 그대로다. 30일째 저점이 32일째 확정되면 강세다
    px = np.exp(_log_prices(HIGHER_SECOND)) * 100
    rt = run_model("dd_proietti", {"kospi_daily": px}, "KR").variants["5-2"]
    days = px.index.strftime("%Y-%m-%d").tolist()
    assert rt["ref_period"].tolist() == days[12:]  # 확정 뒤로는 빠지는 날이 없다
    assert rt["state"].tolist() == ["bear"] * 20 + ["bull"] * 9  # 12~31일 약세, 32~40일 강세


def test_dd_proietti_decision_dates_follow_the_close_publication():
    px = np.exp(_zigzag()) * 100
    kr = run_model("dd_proietti", {"kospi_daily": px}, "KR").variants["5-2"]
    us = run_model("dd_proietti", {"spx_daily": px}, "US").variants["5-2"]
    # 12번째 날(확정일) 종가의 공표 시각 — 미국 종가는 KST 다음 날 07:00
    assert kr["decision_date"].iloc[0] == pd.Timestamp("2001-01-17 18:00")
    assert us["decision_date"].iloc[0] == pd.Timestamp("2001-01-18 07:00")
    assert kr["score"].isna().all() and (kr["flags"] == "").all()  # 점수·실시간 flags 없음
    assert set(kr["mode"]) == {"realtime"} and set(kr["vintage_quality"]) == {"market"}


def test_dd_proietti_emits_every_variant_before_the_first_turn():
    flat = pd.Series(100.0, index=pd.bdate_range("2001-01-01", periods=30))
    out = run_model("dd_proietti", {"kospi_daily": flat}, "KR")
    assert out.timeline.empty and out.indicators.empty  # 기본 τ = 65 창도 아직 차지 않았다
    assert sorted(out.variants) == ["10-3", "15-5", "22-7", "5-2"]  # 기본 65-22는 timeline에 있다
    for frame in out.variants.values():
        assert frame.empty and list(frame.columns) == TIMELINE_COLUMNS


def test_dd_proietti_revised_backdates_to_day_after_turning_point():
    px = synthetic_daily_prices()  # 2000~2010 영업일, 2008 급락
    tl = run_model("dd_proietti", {"kospi_daily": px}, "KR").timeline  # 기본 변형 τ65·k22
    rv = tl[tl["mode"] == "revised"].set_index("ref_period")
    days = px.index.strftime("%Y-%m-%d").tolist()
    turns = proietti_turning_points(np.log(px), tau=65, k=22)
    assert {kind for kind, _, _ in turns} == {"peak", "trough"} and len(turns) >= 4
    assert rv.index.tolist() == days[65:]  # 창이 차는 τ번째 거래일 뒤부터 끝까지
    at = {day: i for i, day in enumerate(px.index)}
    positions = [(at[day], kind) for kind, day, _ in turns]
    expected = []
    for s in range(65, len(px)):
        earlier = [kind for p, kind in positions if p < s]  # 전환일 다음 날부터 새 국면
        last = earlier[-1] if earlier else ("trough" if positions[0][1] == "peak" else "peak")
        expected.append("bear" if last == "peak" else "bull")
    assert rv["state"].tolist() == expected
    # 전환일 행은 peak·trough, 마지막 k = 22거래일은 unconfirmed, 나머지는 빈 flags
    marked = {days[p]: kind for p, kind in positions}
    assert {ref: rv.loc[ref, "flags"] for ref in marked} == marked
    assert rv.index[-22] == days[-22] and set(rv["flags"].iloc[-22:]) == {"unconfirmed"}
    assert set(rv["flags"].drop(list(marked)).iloc[:-22]) == {""}
    # 사후 행의 판정 시각은 그날 종가의 공표 시각(시간축 위치)이다. 점수는 없다
    assert (rv["decision_date"] == pd.to_datetime(rv.index) + pd.offsets.Hour(18)).all()
    assert rv["score"].isna().all() and set(rv["vintage_quality"]) == {"market"}


@pytest.mark.parametrize("name, tau, k", [("65-22", 65, 22), ("10-3", 10, 3)])
def test_dd_proietti_realtime_is_the_rule_rerun_on_data_through_each_day(name, tau, k):
    px = synthetic_daily_prices(end="2002-12-31")
    out = run_model("dd_proietti", {"kospi_daily": px}, "KR")
    tl = out.timeline
    rt = tl[tl["mode"] == "realtime"] if name == "65-22" else out.variants[name]
    lp = np.log(px)
    expected = {}
    for d in range(len(lp)):
        turns = proietti_turning_points(lp.iloc[: d + 1], tau, k)  # 그날까지의 자료만
        if turns:
            expected[lp.index[d].strftime("%Y-%m-%d")] = (
                "bear" if turns[-1][0] == "peak" else "bull"
            )
    assert dict(zip(rt["ref_period"], rt["state"])) == expected
    assert set(expected.values()) == {"bull", "bear"}


def test_dd_proietti_indicators_are_the_lead_times_of_the_default_variant():
    px = synthetic_daily_prices(end="2001-12-31")
    ind = run_model("dd_proietti", {"kospi_daily": px}, "KR").indicators
    assert set(ind["mode"]) == {"realtime"} and set(ind["indicator"]) == {"s_plus", "s_minus"}
    wide = ind.pivot(index="date", columns="indicator", values="value")
    # 사슬이 정의되는 τ번째 거래일 뒤부터 매일, date는 종가일
    assert wide.index.tolist() == px.index[65:].tolist()
    x = np.log(px.to_numpy())
    for t in (65, 66, 150, len(px) - 1):
        window = x[t - 65 : t + 1]  # {x_{t−65} … x_t}
        top = max(i for i in range(66) if window[i] == window.max())  # 같은 값이면 가장 최근 날
        bottom = max(i for i in range(66) if window[i] == window.min())
        assert wide.loc[px.index[t], "s_plus"] == 65 - top
        assert wide.loc[px.index[t], "s_minus"] == 65 - bottom
    assert wide.to_numpy().min() >= 0 and wide.to_numpy().max() <= 65


def test_dd_proietti_rejects_revised_closes_and_non_positive_prices():
    px = np.exp(_zigzag()) * 100
    s = as_market_series("kospi_daily", px, "KR")
    # 같은 종가일의 늦은 빈티지(정정) — 마지막 것을 고르면 판정 뒤에 나온 값을 쓰게 된다
    late = s.obs.iloc[[3]].assign(available_at=s.obs["available_at"].iloc[3] + pd.offsets.Day(2))
    revised = PitSeries("kospi_daily", pd.concat([s.obs, late], ignore_index=True))
    with pytest.raises(ValueError, match="빈티지 하나"):
        run_model("dd_proietti", {"kospi_daily": revised}, "KR")
    with pytest.raises(ValueError, match="양수"):
        run_model("dd_proietti", {"kospi_daily": px.where(px.index != px.index[4], 0.0)}, "KR")


def test_dd_proietti_spec():
    spec = registry.get_model("dd_proietti").spec
    assert spec.variants == ("65-22", "5-2", "10-3", "15-5", "22-7")  # 원문 τ65·k22가 기본
    for name in spec.variants[1:]:  # 원문 지평 τ = 5·10·15·22에 k = round(τ/3)(설계 판단)
        tau, k = map(int, name.split("-"))
        assert k == round(tau / 3)
    assert spec.revised_policy == "separate"
    assert (spec.cadence.value, spec.kind.value, spec.question.value) == ("daily", "rule", "market")
    assert spec.regions == ("KR", "US") and spec.score is None  # 점수 없음
    assert {s.code: s.scale_value for s in spec.states} == {"bull": "bull", "bear": "bear"}
    assert [(i.id, i.availability) for i in spec.inputs] == [
        ("kospi_daily", "kr_close"),
        ("spx_daily", "us_close"),
    ]
    assert [(t.id, t.kind) for t in spec.fidelity_targets] == [
        ("proietti2024_sp500", "descriptive")
    ]
    evidence = {s.url: s.evidence.value for s in spec.sources}
    # 조사 노트 카드의 태그 그대로: 작업 논문판(RP 576)은 읽은 원문(WP판), 게재본은 서지 기록만 — 2차
    assert evidence == {
        "https://ceistorvergata.it/RePEc/rpaper/RP576.pdf": "원문(사본)",
        "https://doi.org/10.1016/j.ijforecast.2025.07.008": "2차",
    }
    limitations = " ".join(spec.limitations_ko)
    assert "설계 판단" in limitations and "round(τ/3)" in limitations
    assert "unconfirmed" in limitations and "가장 최근" in limitations and "확정일" in limitations
