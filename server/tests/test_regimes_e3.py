"""E3 신호 성적 — PS 사후 약세장 기준 포착·오경보·지연 (ADR-0041 E3, R37)."""

import json

import numpy as np
import pandas as pd
import pytest

from module.regimes.evaluate import signals
from module.regimes.evaluate.signals import badge_text, q4_events, score_signals, signal_episodes
from module.regimes.testing import as_market_series, monthly_to_daily

P = lambda s: pd.Period(s, "M")  # noqa: E731


def _levels(knots, start="2000-01"):
    m = np.arange(knots[-1][0] + 1)
    y = np.interp(m, [k for k, _ in knots], [v for _, v in knots])
    return pd.Series(y, index=pd.period_range(start, periods=len(m), freq="M"))


def _rows(refs, states):
    return pd.DataFrame({"ref_period": list(refs), "state": list(states)})


def test_score_signals_catch_lead_and_false_alarm():
    events = [(P("2002-07"), P("2003-10"))]
    eps = [(P("2002-05"), P("2002-12")), (P("2004-08"), P("2004-09"))]
    r = score_signals(eps, events, pre_months=3)
    assert (r["caught"], r["missed"], r["false_alarms"], r["delays"]) == (1, 0, 1, [-2])
    assert badge_text(r) == "약세장 1/1 포착 · 오경보 1 · 평균 지연 -2.0개월"
    json.dumps(r)


def test_score_signals_window_edges():
    events = [(P("2002-07"), P("2003-10"))]
    r = score_signals([(P("2002-04"), P("2002-04"))], events, 3)
    assert (r["caught"], r["false_alarms"], r["delays"]) == (1, 0, [-3])
    r = score_signals([(P("2002-03"), P("2002-09"))], events, 3)  # 창 앞에서 시작해 이어짐
    assert (r["caught"], r["missed"], r["false_alarms"]) == (0, 1, 1)
    r = score_signals([(P("2003-10"), P("2003-10")), (P("2003-11"), P("2003-11"))], events, 3)
    assert (r["caught"], r["false_alarms"], r["delays"]) == (1, 1, [15])


def test_score_signals_extra_signal_and_missed():
    events = [(P("2002-07"), P("2003-10")), (P("2008-01"), P("2008-12"))]
    eps = [(P("2002-08"), P("2002-09")), (P("2003-01"), P("2003-02"))]
    r = score_signals(eps, events, 3)
    assert (r["caught"], r["missed"], r["false_alarms"], r["extra_signals"]) == (1, 1, 0, 1)
    assert r["delays"] == [1] and r["mean_delay"] == 1.0 and r["median_delay"] == 1.0
    assert r["per_event"][1] == {
        "peak": "2008-01",
        "trough": "2008-12",
        "caught": False,
        "first_signal": None,
        "delay": None,
    }


def test_score_signals_overlapping_windows_count_for_earlier_event():
    events = [(P("2002-07"), P("2003-10")), (P("2003-01"), P("2004-06"))]  # 창이 겹친다
    r = score_signals([(P("2002-12"), P("2003-01"))], events, 3)
    assert [e["caught"] for e in r["per_event"]] == [True, False]
    assert r["false_alarms"] == 0


def test_score_signals_open_event_uses_sample_end():
    events = [(P("2020-01"), None)]
    with pytest.raises(ValueError):
        score_signals([], events, 3)
    r = score_signals([(P("2020-06"), P("2020-07"))], events, 3, sample_end=P("2020-09"))
    assert (r["caught"], r["delays"]) == (1, [5])
    assert r["per_event"][0]["trough"] is None
    r = score_signals([(P("2020-10"), P("2020-10"))], events, 3, sample_end=P("2020-09"))
    assert (r["caught"], r["false_alarms"]) == (0, 1)


def test_badge_when_nothing_caught_has_no_nan():
    r = score_signals([], [(P("2002-07"), P("2003-10"))], 3)
    assert r["mean_delay"] is None and r["median_delay"] is None
    assert "nan" not in badge_text(r).lower()
    json.dumps(r)


def test_signal_episodes_gap_month_breaks_and_any_row_counts():
    rt = _rows(
        ["2020-01", "2020-02", "2020-04", "2020-05", "2020-06"],
        ["bear", "bear", "bear", "bull", "bear"],
    )
    assert signal_episodes(rt, "bear", lambda s: s) == [
        (P("2020-01"), P("2020-02")),
        (P("2020-04"), P("2020-04")),
        (P("2020-06"), P("2020-06")),
    ]


def test_signal_episodes_daily_lane_aggregates_to_months():
    refs = ["2020-01-30", "2020-01-31", "2020-02-03", "2020-02-04", "2020-03-02"]
    states = ["bull", "bear", "bull", "bull", "bear"]  # 1월 한 행이라도 bear면 risk-off
    rt = _rows(refs, states)
    out = signal_episodes(rt, "bear", lambda s: {"bear": "bear"}.get(s, "bull"))
    assert out == [(P("2020-01"), P("2020-01")), (P("2020-03"), P("2020-03"))]
    assert signal_episodes(rt.iloc[0:0], "bear", lambda s: s) == []


def test_signal_episodes_maps_states_through_scale():
    rt = _rows(["2020-01", "2020-02", "2020-03"], ["correction", "rebound", "expansion"])
    scale = {"correction": "bear", "rebound": "uncertain", "expansion": "bull"}
    assert signal_episodes(rt, "bear", scale.__getitem__) == [(P("2020-01"), P("2020-01"))]


def test_q4_events_from_price():
    lv = _levels([(0, 0.0), (30, 0.60), (45, 0.15), (70, 0.65)])
    px = as_market_series("kospi_daily", monthly_to_daily(lv), "KR")
    assert q4_events(px, "KR") == [(P("2002-07"), P("2003-10"))]


def test_e3_single_state_no_events():
    lv = _levels([(0, 0.0), (70, 0.7)])  # 단조 상승 — 약세장 없음
    px = as_market_series("kospi_daily", monthly_to_daily(lv), "KR")
    events = q4_events(px, "KR")
    assert events == []
    eps = signal_episodes(_rows(["2002-01", "2002-02"], ["bull", "bull"]), "bear", lambda s: s)
    r = score_signals(eps, events, 3)
    assert r["n_events"] == 0 and r["mean_delay"] is None
    assert badge_text(r) == "실시간 기록 없음"
    json.dumps(r)


def test_q4_events_collapse_adjacent_same_kind_and_open_event(monkeypatch):
    turns = [
        ("trough", P("2001-01")),
        ("peak", P("2002-01")),
        ("peak", P("2002-06")),
        ("trough", P("2003-01")),
        ("trough", P("2003-05")),
        ("peak", P("2004-01")),
    ]
    monkeypatch.setattr(signals, "ps_turning_points", lambda lv: turns)
    lv = _levels([(0, 0.0), (70, 0.7)])
    px = as_market_series("kospi_daily", monthly_to_daily(lv), "KR")
    assert q4_events(px, "KR") == [(P("2002-01"), P("2003-01")), (P("2004-01"), None)]
