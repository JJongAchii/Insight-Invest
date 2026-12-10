"""위험 압력 점수의 공개 키·구간·결측 규칙 — 설계 2026-12-10 regime base rates §3.3~§3.5·§7.

점수 계산은 그대로다(test_regime_gauge_pin이 기존 키를 고정한다). 여기서는 더한 키와 라우터의 '점수 없음' 응답만 본다.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers import regime as regime_router
from module import regime

KST = ZoneInfo("Asia/Seoul")

# 일간 원천은 test_regime_gauge_pin과 같은 식이다(난수 없음).
DAYS = pd.bdate_range("2014-01-01", "2020-12-31")
_I = np.arange(len(DAYS))
CURVE = pd.Series(np.round(1.0 + 0.8 * np.sin(_I / 50.0), 2), index=DAYS)
CURVE.iloc[::17] = np.nan
VIX = pd.Series(np.round(20 + 6 * np.sin(_I / 40.0), 2), index=DAYS)
OAS = pd.Series(np.round(4.0 + np.sin(_I / 60.0), 2), index=DAYS).loc[:"2020-12-24"]
WIDE = pd.DataFrame(
    {"HYG": 100 * (1 + 0.0002 * _I + 0.01 * np.sin(_I / 30.0)), "IEF": 100 * (1 + 0.0001 * _I)},
    index=DAYS,
)
# 실업률 상승폭에 동률을 만든다: 4.0이 이어지다 여섯 달만 4.5. 12개월 최저 대비 상승폭(12번째 달부터 13개)은 0이 7개,
# 0.5가 6개이고 마지막 달(2020-11)은 0이다 — 지금 값과 같은 관측이 절반을 넘어도 백분위(<)와 하위 점수는 0이다.
MONTHS = pd.date_range("2018-12-01", "2020-11-01", freq="MS")
UNRATE = pd.Series([4.5 if 12 <= i < 18 else 4.0 for i in range(len(MONTHS))], index=MONTHS)


class _Clock:
    """module.regime.datetime 대신 — now(tz)만 고정한다."""

    def __init__(self, when: str):
        self.when = pd.Timestamp(when, tz=KST).to_pydatetime()

    def now(self, tz=None):
        return self.when if tz is None else self.when.astimezone(tz)


def _gauge(monkeypatch, when="2021-01-02 10:00", unrate=UNRATE):
    monkeypatch.setattr(regime, "datetime", _Clock(when))
    return regime.risk_gauge_from(CURVE, WIDE, VIX, unrate, OAS)


@pytest.mark.parametrize(
    ("score", "label"),
    [(0.0, "낮음"), (34.9, "낮음"), (35.0, "중립"), (55.9, "중립"), (65.0, "중립"), (65.1, "높음"), (100.0, "높음")],
)
def test_gauge_label_bands_are_35_and_65_with_neutral_inclusive(score, label):
    assert regime.GAUGE_BANDS == (35, 65)
    assert regime.gauge_label(score) == label


def test_components_disclose_key_cadence_unit_history_and_contribution(monkeypatch):
    out = _gauge(monkeypatch)
    comps = out["components"]
    assert [c["key"] for c in comps] == ["yield_curve", "hy_credit", "vix", "unemployment"]
    assert [c["cadence"] for c in comps] == ["daily", "daily", "daily", "monthly"]
    assert [c["signal_unit"] for c in comps] == ["%p", "pct", "pt", "%p"]

    curve = CURVE.dropna()
    px = WIDE.dropna()
    rel = ((px["HYG"] / px["HYG"].shift(126) - 1) - (px["IEF"] / px["IEF"].shift(126) - 1)).dropna()
    expected = [
        (curve.index[0], len(curve), int((curve == curve.iloc[-1]).sum())),
        (rel.index[0], len(rel), 1),
        (VIX.index[0], len(VIX), int((VIX == VIX.iloc[-1]).sum())),
        (pd.Timestamp("2019-11-01"), 13, 7),  # 상승폭은 12번째 달부터 — 0이 7개(앞 1 + 뒤 6)
    ]
    for c, (start, n_obs, n_equal) in zip(comps, expected):
        assert c["history_start"] == start.strftime("%Y-%m-%d")
        assert c["n_obs"] == n_obs
        assert c["n_equal"] == n_equal
        assert c["contribution"] == c["score"] * c["weight"]
    # 동률은 '지금보다 낮음'에 세지 않는다 — 0이 이력의 대부분이어도 백분위·하위 점수는 0이다
    unemployment = comps[3]
    assert unemployment["value"] == 0.0 and unemployment["percentile"] == 0.0 and unemployment["score"] == 0.0
    assert sum(c["contribution"] for c in comps) == out["score"]


def test_top_level_discloses_label_bands_missing_and_stale_count(monkeypatch):
    out = _gauge(monkeypatch)
    assert out["label"] == regime.gauge_label(out["score"])
    assert out["bands"] == [35, 65]
    assert out["missing"] == []
    assert out["calculated_at"] == "2021-01-02T10:00:00+09:00"
    # 2021-01-02 계산: 금리차·VIX는 12-31(2일 전), HY는 OAS가 12-24에 끝나 9일 전 → 지연, 실업률 11월분은 두 달 전
    assert [c["stale"] for c in out["components"]] == [False, True, False, False]
    assert [c["stale_by"] for c in out["components"]] == [None, 9, None, None]
    assert out["stale_count"] == 1


def test_monthly_input_is_stale_three_months_after_its_reference_month(monkeypatch):
    out = _gauge(monkeypatch, when="2021-02-01 09:00")
    unemployment = out["components"][3]
    assert unemployment["as_of"] == "2020-11-01"
    assert (unemployment["stale"], unemployment["stale_by"]) == (True, 3)
    assert out["stale_count"] == 4  # 일간 셋도 한 달 넘게 지났다


@pytest.mark.parametrize(
    ("as_of", "cadence", "now", "expected"),
    [
        ("2026-12-02", "daily", "2026-12-10 00:30", (True, 8)),
        ("2026-12-03", "daily", "2026-12-10 23:59", (False, 7)),
        ("2026-09-01", "monthly", "2026-12-01 09:00", (True, 3)),  # 12월에 9월분이 최신이면 지연
        ("2026-10-01", "monthly", "2026-12-31 23:00", (False, 2)),
        ("2026-11-01", "monthly", "2026-12-10 09:00", (False, 1)),
    ],
)
def test_staleness_rule(as_of, cadence, now, expected):
    assert regime._staleness(as_of, cadence, pd.Timestamp(now, tz=KST).to_pydatetime()) == expected


def test_staleness_counts_days_in_kst_not_utc():
    # UTC 12-09 16:00 = KST 12-10 01:00 — 계산일은 12-10이다
    utc = datetime(2026, 12, 9, 16, 0, tzinfo=ZoneInfo("UTC"))
    assert regime._staleness("2026-12-02", "daily", utc) == (True, 8)


def test_gauge_missing_matches_where_risk_gauge_from_gets_no_value():
    full = {"curve": CURVE, "hyg_ief": WIDE, "vix": VIX, "unrate": UNRATE, "hy_oas": OAS}
    assert regime.gauge_missing(**full) == []
    assert regime.gauge_missing(**{**full, "curve": CURVE * float("nan")}) == ["yield_curve"]
    assert regime.gauge_missing(**{**full, "vix": VIX.iloc[:0]}) == ["vix"]
    # HY: 두 종가가 함께 있는 날이 126일 이하면 126거래일 상대수익이 없다
    assert regime.gauge_missing(**{**full, "hyg_ief": WIDE.iloc[:126]}) == ["hy_credit"]
    assert regime.gauge_missing(**{**full, "hyg_ief": WIDE.iloc[:127]}) == []
    regime.risk_gauge_from(CURVE, WIDE.iloc[:127], VIX, UNRATE)  # 127일이면 점수가 난다
    assert regime.gauge_missing(**{**full, "hyg_ief": pd.DataFrame()}) == ["hy_credit"]
    # 실업률: 12개월 최저가 있으려면 12개월이 필요하다
    assert regime.gauge_missing(**{**full, "unrate": UNRATE.iloc[:11]}) == ["unemployment"]
    assert regime.gauge_missing(**{**full, "unrate": UNRATE.iloc[:12]}) == []
    both = {**full, "vix": VIX.iloc[:0], "unrate": UNRATE.iloc[:0]}
    assert regime.gauge_missing(**both) == ["vix", "unemployment"]
    # 표시용 OAS는 점수와 무관하다
    assert regime.gauge_missing(**{**full, "hy_oas": None}) == []


# ---------------------------------------------------------------- API


def _client(monkeypatch, fred: dict, wide=WIDE):
    def load(series: str) -> pd.Series:
        if series not in fred:
            raise KeyError(f"레이크에 없는 FRED 시리즈: {series}")
        return fred[series]

    monkeypatch.setattr(regime, "_fred", load)
    monkeypatch.setattr(regime, "_hyg_ief", lambda: wide)
    app = FastAPI()
    app.include_router(regime_router.router)
    return TestClient(app)


FRED = {"T10Y2Y": CURVE, "VIXCLS": VIX, "UNRATE": UNRATE, "BAMLH0A0HYM2": OAS}


def test_api_answers_score_null_with_the_missing_inputs(monkeypatch):
    client = _client(monkeypatch, {k: v for k, v in FRED.items() if k != "VIXCLS"})
    body = client.get("/regime/gauge").json()
    assert body["score"] is None and body["label"] is None
    assert body["missing"] == ["vix"]
    assert body["bands"] == [35, 65]
    assert body["components"] == []


def test_api_answers_missing_when_a_source_is_empty(monkeypatch):
    client = _client(monkeypatch, {**FRED, "UNRATE": UNRATE.iloc[:0]}, wide=pd.DataFrame())
    assert client.get("/regime/gauge").json()["missing"] == ["hy_credit", "unemployment"]


def test_api_keeps_existing_keys_and_adds_disclosure(monkeypatch):
    client = _client(monkeypatch, FRED)
    body = client.get("/regime/gauge").json()
    expected = regime.risk_gauge_from(CURVE, WIDE, VIX, UNRATE, OAS)
    assert body["score"] == round(expected["score"], 2)
    assert body["label"] == expected["label"] and body["missing"] == []
    for key in ("as_of", "complete_as_of", "bands", "stale_count"):
        assert body[key] == expected[key]
    for got, want in zip(body["components"], expected["components"]):
        assert set(got) == set(want)
        for key in ("name", "value_label", "unit", "signal", "as_of", "key", "cadence", "signal_unit", "history_start"):
            assert got[key] == want[key]
        for key in ("n_obs", "n_equal", "stale", "stale_by"):
            assert got[key] == want[key]
        assert got["contribution"] == round(want["contribution"], 2)
    # 비율 신호(HY 상대수익)는 2자리로 자르지 않는다 — 화면이 "−0.3%"처럼 쓸 수 있게
    hy = body["components"][1]
    assert hy["signal_unit"] == "pct"
    assert hy["signal_value"] == round(expected["components"][1]["signal_value"], 6) != 0.0
