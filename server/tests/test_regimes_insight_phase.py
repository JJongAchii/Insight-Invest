"""insight_phase — 현행 성장×물가 4국면(module.regime)을 엔진 모델로. 화면 계약(phase_history)은 그대로다."""

import pandas as pd
import pytest

from module import regime
from module.regimes import registry
from module.regimes.spec import Evidence
from module.regimes.testing import run_model, synthetic_monthly

CLI = synthetic_monthly("1990-01-01", "2012-12-01", seed=11, level=100.0, vol=0.6)
# CPI는 CLI보다 늦게 시작한다
CPI = synthetic_monthly("1992-03-01", "2012-12-01", seed=12, level=100.0, vol=0.3)


def _old_phase_history(cli_raw: pd.Series, cpi_raw: pd.Series) -> pd.DataFrame:
    """리팩터링 전 phase_history 구현(원문 그대로) — 입력만 인자로 받는다."""
    cli = cli_raw.copy()
    cli.index = pd.PeriodIndex(cli.index, freq="M") + 1  # 발표 시차 1개월
    cli_delta = cli.diff(3)

    cpi = cpi_raw
    cpi = cpi.set_axis(pd.PeriodIndex(cpi.index, freq="M") + 1)  # 발표 시차 1개월
    cpi_yoy = cpi.pct_change(12) * 100
    cpi_yoy_delta = cpi_yoy.diff(3)

    df = pd.DataFrame(
        {
            "cli": cli,
            "cli_delta": cli_delta,
            "cpi_yoy": cpi_yoy,
            "cpi_yoy_delta": cpi_yoy_delta,
        }
    ).dropna()
    df = df.loc[pd.Period(regime.PHASE_START, freq="M") :]
    df["growth_up"] = df["cli_delta"] > 0
    df["inflation_up"] = df["cpi_yoy_delta"] > 0
    df["phase"] = [regime._PHASES[(g, i)] for g, i in zip(df["growth_up"], df["inflation_up"])]
    return df


@pytest.mark.parametrize("gap", [False, True])
def test_phase_history_unchanged_by_refactor(monkeypatch, gap):
    cli, cpi = CLI, CPI
    if gap:  # 빠진 달이 있어도 위치 기준 diff·pct_change 의미가 같아야 한다
        cli = cli.drop(cli.index[100])
        cpi = cpi.drop(cpi.index[150])
    monkeypatch.setattr(regime, "_cli", lambda country="USA": cli)
    monkeypatch.setattr(regime, "_cpi", lambda: cpi)
    pd.testing.assert_frame_equal(regime.phase_history(), _old_phase_history(cli, cpi))


def test_phase_frame_is_reference_month_and_unshifted():
    frame = regime.phase_frame(CLI, CPI)
    # 첫 행: CPI 시작(1992-03) 뒤 YoY 12개월 + 변화 3개월 = 15개월째
    assert frame.index[0] == pd.Period("1993-06", freq="M")
    assert frame.index[-1] == pd.Period("2012-12", freq="M")
    assert not frame.isna().any().any()


def test_insight_phase_matches_current_screen():
    out = run_model("insight_phase", {"cli_usa_monthly": CLI, "cpi_us_monthly": CPI}, "US")
    ours = out.timeline.set_index("ref_period")["state"]
    theirs = regime.phase_frame(CLI, CPI)["phase"].str.lower()
    assert len(ours) == len(theirs)
    assert (ours == theirs.rename(index=str).reindex(ours.index)).all()
    assert out.timeline["decision_date"].iloc[0].day == 20


def test_insight_phase_matches_with_missing_months():
    cli, cpi = CLI.drop(CLI.index[100]), CPI.drop(CPI.index[150])
    out = run_model("insight_phase", {"cli_usa_monthly": cli, "cpi_us_monthly": cpi}, "US")
    ours = out.timeline.set_index("ref_period")["state"]
    theirs = regime.phase_frame(cli, cpi)["phase"].str.lower().rename(index=str)
    assert list(ours.index) == list(theirs.index)
    assert (ours == theirs).all()


def test_insight_phase_row_contract():
    out = run_model("insight_phase", {"cli_usa_monthly": CLI, "cpi_us_monthly": CPI}, "US")
    t = out.timeline
    assert set(t["mode"]) == {"realtime"}
    assert set(t["vintage_quality"]) == {"lag_rule"}
    assert set(t["flags"]) == {""}
    assert t["score"].isna().all()
    # 판정일 = 참조월 다음 달 20일
    ref = pd.PeriodIndex(t["ref_period"], freq="M")
    assert (t["decision_date"] == ref.to_timestamp() + pd.DateOffset(months=1, days=19)).all()
    ind = out.indicators
    assert set(ind["indicator"]) == {"cli_delta", "cpi_yoy_delta"}
    frame = regime.phase_frame(CLI, CPI)
    one = ind[ind["indicator"] == "cli_delta"].set_index("date")["value"]
    assert (one.index == frame.index.to_timestamp()).all()
    assert one.to_numpy() == pytest.approx(frame["cli_delta"].to_numpy())


def test_insight_phase_spec():
    spec = registry.get_model("insight_phase").spec
    assert spec.regions == ("US",)
    assert spec.revised_policy == "same"
    assert {s.code for s in spec.states} == {
        "goldilocks",
        "reflation",
        "stagflation",
        "deflation",
    }
    # F5 자체 규칙: 출처는 규칙 자체이고 증거가 미확인으로 읽히면 안 된다(입력 자료 출처는 InputSpec에 둔다)
    assert [(r.url, r.evidence) for r in spec.sources] == [
        ("server/module/regime.py#phase_frame", Evidence.ORIGINAL)
    ]
    assert {i.id for i in spec.inputs} == {"cli_usa_monthly", "cpi_us_monthly"}
    # R58 — 정부 셧다운 지연은 어떤 고정 공표 규칙도 넘는다(lag_rule 모델의 한계)
    limitations = " ".join(spec.limitations_ko)
    assert "셧다운" in limitations and "2013" in limitations and "2025" in limitations
