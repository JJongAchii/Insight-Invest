import pandas as pd

from module.regimes.reference import load_cycles, recession_spans


def test_nber_known_rows():
    us = load_cycles("US")
    row = lambda e, m: us[(us["event"] == e) & (us["month"] == pd.Period(m, "M"))].iloc[0]
    assert row("peak", "2020-02")["announced"] == pd.Timestamp("2020-06-08")
    assert row("trough", "2009-06")["announced"] == pd.Timestamp("2010-09-20")
    assert pd.isna(row("peak", "1973-11")["announced"])
    assert (us["event"] == "peak").sum() == 34  # 1857-06 ~ 2020-02
    assert (us["event"] == "trough").sum() == 35  # 1854-12 ~ 2020-04
    assert us["announced"].notna().sum() == 12
    assert us["source"].str.startswith("https://").all()


def test_realtime_spans_respect_announcement():
    spans = recession_spans("US", asof=pd.Timestamp("2008-11-30"))
    assert (pd.Period("2007-12", "M"), None) not in spans  # 2008-12-01 발표 전
    spans = recession_spans("US", asof=pd.Timestamp("2008-12-01"))
    assert (pd.Period("2007-12", "M"), None) in spans  # 저점 발표 전이라 열린 구간
    spans = recession_spans("US", asof=pd.Timestamp("2010-09-20"))
    assert (pd.Period("2007-12", "M"), pd.Period("2009-06", "M")) in spans


def test_hindsight_spans_are_complete():
    spans = recession_spans("US")
    assert len(spans) == 34
    assert spans[0] == (pd.Period("1857-06", "M"), pd.Period("1858-12", "M"))
    assert all(t is not None for _, t in spans)


def test_kr_cycle_known_rows():
    kr = load_cycles("KR")
    peak = kr[(kr["event"] == "peak") & (kr["month"] == pd.Period("2017-09", "M"))].iloc[0]
    trough = kr[(kr["event"] == "trough") & (kr["month"] == pd.Period("2020-05", "M"))].iloc[0]
    assert peak["announced"] == pd.Timestamp("2019-09-20")
    assert peak["status"] == "provisional"  # 2023-03-02 공식 표 각주
    assert (trough["status"], trough["announced"]) == ("provisional", pd.Timestamp("2023-03-02"))
    assert {pd.Period("2008-01", "M"), pd.Period("2009-02", "M")} <= set(kr["month"])
    assert kr["month"].iloc[0] == pd.Period("1972-03", "M")
    assert kr["event"].tolist()[::2] == ["trough"] * 12 and len(kr) == 23


def test_kr_realtime_drops_unannounced():
    assert recession_spans("KR", asof=pd.Timestamp("2018-01-01")) == []
    spans = recession_spans("KR", asof=pd.Timestamp("2019-09-20"))
    assert spans == [(pd.Period("2017-09", "M"), None)]
    spans = recession_spans("KR", asof=pd.Timestamp("2023-03-02"))
    assert spans == [(pd.Period("2017-09", "M"), pd.Period("2020-05", "M"))]
