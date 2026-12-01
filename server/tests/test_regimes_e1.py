import json

import pandas as pd

from module.regimes.evaluate.stats import state_stats
from module.regimes.store import TIMELINE_COLUMNS


def _frame(periods, states):
    n = len(periods)
    return pd.DataFrame(
        {
            "decision_date": list(periods),
            "ref_period": list(periods),
            "mode": ["realtime"] * n,
            "state": list(states),
            "score": [0.0] * n,
            "flags": [""] * n,
            "vintage_quality": ["market"] * n,
        }
    )[list(TIMELINE_COLUMNS)]


def _monthly_states(states, start="2020-01"):
    periods = [str(p) for p in pd.period_range(start, periods=len(states), freq="M")]
    return _frame(periods, states)


def test_e1_hand_monthly():
    tl = _monthly_states(["bull", "bull", "bear", "bear", "bear", "bull"])
    s = state_stats(tl, "monthly")
    assert s["time_share"] == {"bull": 50.0, "bear": 50.0}
    assert s["mean_duration"] == {"bull": 1.5, "bear": 3.0}
    assert s["duration_unit"] == "months"
    assert s["transitions_per_year"] == 4.0
    assert s["transition_matrix"]["bull"] == {"bull": 0.5, "bear": 0.5}
    assert round(s["transition_matrix"]["bear"]["bear"], 4) == 0.6667
    assert s["n"] == 6
    assert (s["start"], s["end"]) == ("2020-01", "2020-06")
    json.dumps(s)


def test_rcm_bounds():
    two = _monthly_states(["bull"] * 2)
    assert state_stats(two, "monthly", prob=pd.Series([0.5, 0.5]))["rcm"] == 100.0
    assert state_stats(two, "monthly", prob=pd.Series([1.0, 0.0]))["rcm"] == 0.0
    assert state_stats(two, "monthly")["rcm"] is None


def test_e1_single_state_no_division():
    s = state_stats(_monthly_states(["bull"] * 3), "monthly")
    assert s["note"] == "single_state"
    assert s["transitions_per_year"] == 0.0
    assert s["mean_duration"] == {"bull": 3.0}
    assert s["transition_matrix"] == {"bull": {"bull": 1.0}}
    one = state_stats(_monthly_states(["bull"]), "monthly")
    assert one["transition_matrix"] == {"bull": {"bull": None}}
    assert one["transitions_per_year"] == 0.0
    json.dumps(one)


def test_e1_empty():
    s = state_stats(_monthly_states([]), "monthly")
    assert s["n"] == 0
    assert s["time_share"] is None and s["rcm"] is None and s["start"] is None


def test_e1_monthly_gap_breaks_spell_and_transition():
    # 2020-01 b, 02 b, (03 missing), 04 r, 05 r : gap contributes no transition
    tl = _frame(["2020-01", "2020-02", "2020-04", "2020-05"], ["b", "b", "r", "r"])
    s = state_stats(tl, "monthly")
    assert s["mean_duration"] == {"b": 2.0, "r": 2.0}
    assert s["transitions_per_year"] == 0.0
    assert s["transition_matrix"]["b"] == {"b": 1.0, "r": 0.0}
    assert s["transition_matrix"]["r"] == {"b": 0.0, "r": 1.0}


def test_e1_daily_lane():
    days = ["2020-01-01", "2020-01-02", "2020-01-03", "2020-01-06"]
    tl = _frame(days, ["a", "a", "b", "b"])
    s = state_stats(tl, "daily")
    assert s["duration_unit"] == "days"
    assert s["mean_duration"] == {"a": 2.0, "b": 2.0}
    assert s["time_share"] == {"a": 50.0, "b": 50.0}
    assert abs(s["transitions_per_year"] - 1 / (6 / 365.25)) < 1e-9
    assert s["transition_matrix"]["a"] == {"a": 0.5, "b": 0.5}
    assert (s["start"], s["end"]) == ("2020-01-01", "2020-01-06")
    json.dumps(s)


def test_e1_listed_unobserved_states_are_null():
    s = state_stats(_monthly_states(["bull"] * 3), "monthly", states=("bull", "bear"))
    assert s["note"] == "single_state"
    assert s["time_share"] == {"bull": 100.0, "bear": 0.0}
    assert s["mean_duration"] == {"bull": 3.0, "bear": None}
    assert s["transition_matrix"] == {
        "bull": {"bull": 1.0, "bear": None},
        "bear": {"bull": None, "bear": None},
    }
    json.dumps(s)


def test_e1_four_state_model_with_one_missing():
    tl = _monthly_states(["a", "b", "b", "c"])
    s = state_stats(tl, "monthly", states=("a", "b", "c", "d"))
    assert list(s["time_share"]) == ["a", "b", "c", "d"]
    assert s["time_share"]["d"] == 0.0
    assert s["mean_duration"]["d"] is None
    assert s["note"] is None
    assert s["transition_matrix"]["a"] == {"a": 0.0, "b": 1.0, "c": 0.0, "d": None}
    assert s["transition_matrix"]["d"] == {"a": None, "b": None, "c": None, "d": None}


def test_e1_empty_frame_with_prob_has_no_rcm():
    s = state_stats(_monthly_states([]), "monthly", prob=pd.Series([0.5, 0.5]))
    assert s["n"] == 0 and s["rcm"] is None
