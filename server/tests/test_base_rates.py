"""조건부 기준률(module/base_rates.py) — 상태 구간·미래 정보 없음·앞날 수익률·구간 수·부트스트랩·판정·문장, 빌더와 API.

설계: docs/superpowers/specs/2026-12-10-regime-base-rates-design.md §4·§7.
"""

import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers import overview
from app.routers import regime as regime_router
from datastore import storage
from module import base_rates as br

_SCRIPTS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "scripts"))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

import build_insights as bi  # noqa: E402


def _walk(n: int, seed: int = 3, start: str = "2000-01-03") -> pd.Series:
    """거래일 n개의 무작위 걸음 종가(양수)."""
    rng = np.random.default_rng(seed)
    close = 100 * np.exp(np.cumsum(rng.normal(0.0003, 0.012, n)))
    return pd.Series(close, index=pd.bdate_range(start, periods=n))


# ---------------------------------------------------------------- 상태


def test_drawdown_bins_put_each_boundary_in_the_deeper_bin():
    # 250일 동안 100 → 최근 250일 최고 종가는 100이다. 그 뒤 날마다 경계값과 경계 바로 옆 값
    tail = [70.0, 70.01, 80.0, 80.01, 90.0, 90.01, 95.0, 95.01, 100.0]
    close = pd.Series([100.0] * 250 + tail, index=pd.bdate_range("2020-01-01", periods=250 + len(tail)))

    frame = br.states(close)

    assert frame["drawdown_bin"].iloc[:249].isna().all()  # 250일 창이 덜 찬 날은 구간이 없다
    assert frame["drawdown_bin"].iloc[249] == "within5"
    assert list(frame["drawdown_bin"].iloc[250:]) == [
        "le30",  # −30%는 '−30% 이하'
        "30to20",
        "30to20",  # −20%는 '−30~−20%'
        "20to10",
        "20to10",  # −10%는 '−20~−10%'
        "10to5",
        "10to5",  # −5%는 '−10~−5%'
        "within5",
        "within5",
    ]
    assert frame["drawdown"].iloc[250] == pytest.approx(-0.30)


def test_trend_is_above_when_the_close_equals_the_200_day_average():
    close = pd.Series([100.0] * 200 + [99.0, 120.0], index=pd.bdate_range("2020-01-01", periods=202))
    frame = br.states(close)
    assert frame["trend_bin"].iloc[:199].isna().all()
    assert frame["trend_bin"].iloc[199] == "above"  # 종가 = 200일 평균 → 위(≥)
    assert frame["trend_bin"].iloc[200] == "below"
    assert frame["trend_bin"].iloc[201] == "above"
    assert frame["trend_gap"].iloc[201] == pytest.approx(120.0 / np.mean([100.0] * 198 + [99.0, 120.0]) - 1)


def test_percentile_bins_wait_for_500_observations():
    frame = br.states(_walk(700))
    vol_first = frame["volatility"].first_valid_index()
    ret_first = frame["return20"].first_valid_index()
    assert frame.index.get_loc(vol_first) == 20  # 로그수익률 20개
    assert frame.index.get_loc(ret_first) == 20
    # 백분위는 관측 500개부터 — 그 전 날의 구간은 비어 있다
    assert frame["volatility_bin"].iloc[: 20 + 499].isna().all()
    assert frame["volatility_bin"].iloc[20 + 499 :].notna().all()
    assert frame["return20_bin"].iloc[: 20 + 499].isna().all()
    assert set(frame["return20_bin"].dropna()) <= {key for key, _ in br.BINS["return20"]}


def test_expanding_percentiles_carry_no_future_information():
    close = _walk(900)
    shocked = close.copy()
    shocked.iloc[-1] *= 1.6  # 마지막 날만 크게 바꾼다

    before, after = br.states(close), br.states(shocked)

    for column in ("volatility_pct", "return20_pct", "volatility_bin", "return20_bin", "drawdown_bin", "trend_bin"):
        pd.testing.assert_series_equal(before[column].iloc[:-1], after[column].iloc[:-1], check_names=False)
    assert after["return20_pct"].iloc[-1] != before["return20_pct"].iloc[-1]


def test_forward_returns_leave_the_last_h_days_empty():
    close = pd.Series(np.arange(1.0, 31.0), index=pd.bdate_range("2024-01-01", periods=30))
    fwd = br.forward_returns(close, 20)
    assert fwd.iloc[:10].notna().all()
    assert fwd.iloc[10:].isna().all()
    assert fwd.iloc[0] == pytest.approx(21.0 / 1.0 - 1)
    assert fwd.iloc[9] == pytest.approx(30.0 / 10.0 - 1)


def test_all_days_sample_is_every_day_with_a_forward_return():
    close = _walk(800)
    summary = br.summarize(close, "us")
    for state in summary["states"]:
        for horizon in state["horizons"]:
            assert horizon["all"]["n"] == len(close) - horizon["h"]
            assert horizon["n"] == horizon["cond"]["n"] <= horizon["all"]["n"]


# ---------------------------------------------------------------- 구간·부트스트랩·판정


def test_episodes_split_only_when_two_state_days_are_more_than_60_days_apart():
    mask = np.zeros(400, dtype=bool)
    mask[[0, 1, 2, 62, 63, 124, 300]] = True  # 2→62는 60, 63→124는 61, 124→300은 176
    assert br.episodes(mask) == [(0, 63), (124, 124), (300, 300)]
    assert br.episodes(mask, gap=61) == [(0, 124), (300, 300)]
    assert br.episodes(np.zeros(10, dtype=bool)) == []


def test_bootstrap_is_reproducible_with_its_fixed_seed():
    rng = np.random.default_rng(0)
    f = rng.normal(0.01, 0.05, 1500)
    mask = np.zeros(1500, dtype=bool)
    mask[200:500] = True

    first = br.block_bootstrap_diff(f, mask, 60)
    again = br.block_bootstrap_diff(f, mask, 60)
    other = br.block_bootstrap_diff(f, mask, 60, seed=12)

    assert first.shape == (br.BOOTSTRAP_N,)
    np.testing.assert_array_equal(first, again)
    assert not np.array_equal(first, other)
    assert br.BOOTSTRAP_SEED == 11


def test_bootstrap_marks_draws_with_fewer_than_30_condition_days():
    f = np.linspace(-0.1, 0.1, 1000)
    mask = np.zeros(1000, dtype=bool)
    mask[:10] = True  # 다시 뽑아도 조건 날이 30일에 못 미친다
    assert np.isnan(br.block_bootstrap_diff(f, mask, 20, n=50)).all()


@pytest.mark.parametrize(
    "lo,hi,nan_share,expected",
    [
        (0.01, 0.05, 0.0, "higher"),
        (-0.05, -0.01, 0.0, "lower"),
        (-0.01, 0.02, 0.0, "indistinct"),
        (0.0, 0.02, 0.0, "indistinct"),  # 0을 포함하면 구별 안 됨
        (0.01, 0.05, 0.10, "higher"),  # 10%까지는 판정한다
        (0.01, 0.05, 0.11, "insufficient"),  # 10%를 넘으면 표본 부족
        (None, None, 1.0, "insufficient"),
    ],
)
def test_verdict(lo, hi, nan_share, expected):
    assert br.verdict(lo, hi, nan_share) == expected


def _block(shift: float, cond_days: int):
    rng = np.random.default_rng(5)
    f = rng.normal(0.0, 0.01, 1200)
    mask = np.zeros(1200, dtype=bool)
    mask[100 : 100 + cond_days] = True
    f[mask] += shift
    return br._horizon_block(f, mask, 20, "1개월")


def test_horizon_block_reaches_each_verdict():
    higher, lower, flat = _block(0.05, 300), _block(-0.05, 300), _block(0.0, 300)
    assert higher["verdict"] == "higher" and higher["ci"][0] > 0
    assert lower["verdict"] == "lower" and lower["ci"][1] < 0
    assert flat["verdict"] == "indistinct" and flat["ci"][0] < 0 < flat["ci"][1]
    thin = _block(0.05, 25)
    assert thin["verdict"] == "insufficient"
    assert thin["insufficient_share"] > br.INSUFFICIENT_SHARE
    assert thin["cond"]["median"] is not None  # 중앙값은 내고(화면이 회색으로 둔다) 판정만 하지 않는다
    assert higher["n"] == 300 and higher["episodes"] == 1 and higher["share"] == 0.25


# ---------------------------------------------------------------- 문장


def _fake_report(decided: dict | None = None, insufficient: set | None = None, market: str = "kr") -> dict:
    """문장 시험용 보고 — decided {(state, h): 'higher'|'lower'}, 나머지 칸은 구별 안 됨(또는 표본 부족)."""
    decided, insufficient = decided or {}, insufficient or set()
    states = []
    for key in br.STATE_KEYS:
        bin_key = {"drawdown": "le30", "trend": "below", "volatility": "top5", "return20": "20to80"}[key]
        horizons = []
        for h, label in br.HORIZONS:
            verdict = decided.get((key, h), "insufficient" if (key, h) in insufficient else "indistinct")
            horizons.append(
                {
                    "h": h,
                    "label": label,
                    "n": 869 if key == "drawdown" else 7872,
                    "episodes": 8,
                    "share": 0.0937 if key == "drawdown" else 0.3194,
                    "cond": {"median": 0.345876, "up": 0.77, "p10": -0.220379, "p90": 1.48, "n": 869},
                    "all": {"median": 0.040089, "up": 0.6, "p10": -0.2, "p90": 0.4, "n": 9000},
                    "verdict": verdict,
                }
            )
        states.append(
            {
                "key": key,
                "name": br.STATE_NAMES[key],
                "bin": bin_key,
                "title": br._state_title(key, bin_key),
                "value": {"drawdown": -0.422804, "trend": -0.19244, "volatility": 0.567144, "return20": -0.02}[key],
                "pctile": {"drawdown": 3.72, "trend": 5.03, "volatility": 96.92, "return20": 32.68}[key],
                "since": "1990-01-29",
                "horizons": horizons,
            }
        )
    return {"market": market, "states": states}


FORBIDDEN = ("때문", "매수", "매도", "추천", "전망", "예상", "기회", "하세요")


def test_sentences_without_any_higher_or_lower_cell():
    lines = br.sentences(_fake_report())
    assert lines == [
        "코스피는 250일 고점보다 42.3% 낮고 200일선 아래입니다. 20일 변동성은 56.7%로 1990년 이후 상위 3%입니다.",
        "네 상태 모두 1·3·6·12개월 뒤 수익률이 아무 날과 구별되지 않았습니다.",
    ]
    with_thin = br.sentences(_fake_report(insufficient={("volatility", 250)}))
    assert with_thin[-1] == "네 상태 모두 1·3·6·12개월 뒤 수익률이 아무 날과 구별되지 않았거나 표본이 부족했습니다."


def test_sentences_with_one_verdict_cell():
    lines = br.sentences(_fake_report({("drawdown", 250): "higher"}))
    assert lines[1:] == [
        "고점 대비 −30% 이하였던 날 12개월 뒤 중앙값은 +34.6%로 아무 날(+4.0%)보다 높았습니다(869일·8개 구간). "
        "다만 하위 10%는 −22.0%였습니다.",
        "나머지 상태는 아무 날과 구별되지 않았습니다.",
    ]


def test_sentences_write_at_most_two_verdicts_in_state_then_longest_horizon_order():
    decided = {
        ("return20", 250): "higher",
        ("trend", 20): "lower",
        ("trend", 60): "lower",
        ("trend", 120): "lower",
    }
    lines = br.sentences(_fake_report(decided, market="us"))
    assert lines[0].startswith("S&P 500은 250일 고점보다 42.3% 낮고 200일선 아래입니다.")
    verdicts = [line for line in lines if "중앙값은" in line]
    assert len(verdicts) == 2
    assert verdicts[0].startswith("200일선 아래였던 날 6개월 뒤 중앙값은 +34.6%로 아무 날(+4.0%)보다 낮았습니다")
    assert "(7,872일·전체 날의 32%)" in verdicts[0]  # 조건 날이 30% 이상이면 구간 수 대신 비율
    assert verdicts[1].startswith("200일선 아래였던 날 3개월 뒤")
    assert lines[-1] == "이 밖에 높음·낮음으로 판정된 칸 2개는 아래 상태별 표에 있습니다."
    for line in lines:
        assert not any(word in line for word in FORBIDDEN), line


def test_state_sentence_rounds_like_the_screen():
    report = _fake_report()
    report["states"][2]["pctile"] = 97.5  # 화면 Math.round(2.5) = 3 — 파이썬 round(2.5) = 2와 다르다
    assert br.sentences(report)[0].endswith("1990년 이후 상위 3%입니다.")
    report["states"][0]["value"] = 0.0
    assert br.sentences(report)[0].startswith("코스피는 250일 고점에 있고 200일선 아래입니다.")


# ---------------------------------------------------------------- 빠진 거래일·보고서


def test_missing_trading_days_are_the_union_dates_inside_the_series():
    dates = pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-05"])
    reference = pd.to_datetime(
        ["2023-12-29", "2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-08"]
    )
    # 12-29는 시작 전, 01-08은 마지막 날 뒤(아직 안 들어온 날)라 빠진 날이 아니다
    assert br.missing_trading_days(dates, reference) == ["2024-01-04"]
    assert br.missing_trading_days(dates, dates) == []


def test_build_report_shape_and_json():
    kospi, spx = _walk(900, seed=1), _walk(1000, seed=2, start="1999-06-01")
    kospi = kospi.drop(kospi.index[400])  # 하루 빠진 이력

    report = br.build_report(kospi, spx, ["2001-07-20"])

    assert report["as_of"] == max(report["markets"]["kr"]["as_of"], report["markets"]["us"]["as_of"])
    assert report["calculation_version"] == "regime_base_rates_v1"
    assert [h["label"] for h in report["horizons"]] == ["1개월", "3개월", "6개월", "12개월"]
    assert report["method"]["seed"] == 11 and report["method"]["bootstrap_n"] == 500
    kr, us = report["markets"]["kr"], report["markets"]["us"]
    assert (kr["name"], us["name"]) == ("코스피", "S&P 500")
    assert kr["missing_days"] == ["2001-07-20"] and kr["missing_checked"] is True
    assert us["missing_days"] == [] and us["missing_checked"] is False
    assert kr["n_days"] == 899
    assert [state["key"] for state in kr["states"]] == list(br.STATE_KEYS)
    for summary in (kr, us):
        assert summary["sentences"] and summary["tail"] == "과거 기준률이며 예측이나 매매 신호가 아닙니다."
        # 구간 분포 표는 구간이 정해진 날을 빠짐없이 센다 — 창이 덜 찬 첫 날들만 빠진다
        warmup = {"drawdown": 249, "trend": 199, "volatility": 519, "return20": 519}
        for state in summary["states"]:
            assert state["available"] is True
            assert [h["h"] for h in state["horizons"]] == [20, 60, 120, 250]
            assert sum(row["days"] for row in state["bins"]) == summary["n_days"] - warmup[state["key"]]
    json.dumps(report, allow_nan=False)  # NaN·inf 없이 직렬화된다


def test_episode_list_flags_the_ongoing_episode_and_reads_12m_medians():
    # 고점 대비 −30% 이하 구간을 세 번 만든다: 두 번은 지나갔고 마지막은 오늘까지 이어진다.
    # 급락 뒤에는 곧바로 새 고점으로 돌아와 구간이 급락한 날들로만 이뤄진다
    pieces = [
        np.linspace(100, 160, 300),
        np.full(30, 100.0),  # −37.5%
        np.linspace(165, 200, 300),
        np.full(30, 120.0),  # −40%
        np.linspace(205, 240, 300),
        np.full(40, 140.0),  # −41.7%, 오늘까지
    ]
    values = np.concatenate(pieces)
    close = pd.Series(values, index=pd.bdate_range("2010-01-01", periods=len(values)))
    summary = br.summarize(close, "kr")
    drawdown = summary["states"][0]
    assert drawdown["bin"] == "le30"
    listed = drawdown["episode_list"]
    assert [row["ongoing"] for row in listed] == [False, False, True]
    assert [row["days"] for row in listed] == [30, 30, 40]
    assert listed[0]["median_12m"] is not None and listed[0]["n_12m"] == 30
    assert listed[-1]["median_12m"] is None and listed[-1]["n_12m"] == 0  # 아직 12개월이 지나지 않았다
    assert drawdown["episode_count"] == 3


def test_episode_list_is_left_out_when_the_state_covers_30_percent_of_days():
    close = pd.Series(np.linspace(100, 300, 900), index=pd.bdate_range("2010-01-01", periods=900))
    trend = br.summarize(close, "us")["states"][1]
    assert trend["bin"] == "above" and trend["share"] >= br.SHARE_CUTOFF
    assert trend["episode_list"] is None


# ---------------------------------------------------------------- 빌더


def _lake(monkeypatch):
    days = pd.bdate_range("2015-01-01", periods=900)
    kospi_days = days.delete(500)  # 1001에만 없는 날
    rng = np.random.default_rng(9)
    kospi = pd.DataFrame(
        {"date": kospi_days, "index_code": "1001", "close": 1000 * np.exp(np.cumsum(rng.normal(0, 0.01, len(kospi_days))))}
    )
    other = pd.DataFrame({"date": days, "index_code": "1028", "close": 1.0})

    def load_krx_index_prices(start=None, end=None, codes=None):
        frame = pd.concat([kospi, other], ignore_index=True)
        if codes is not None:
            frame = frame[frame["index_code"].isin(codes)]
        if start is not None:
            frame = frame[frame["date"] >= pd.Timestamp(start)]
        return frame.reset_index(drop=True)

    master = pd.DataFrame({"index_code": ["1001", "1028"], "launch_date": ["2015-02-02", "2015-01-01"]})
    us_days = pd.bdate_range("2014-06-02", periods=950)
    spx = pd.DataFrame({("adj_close", "^GSPC"): 2000 * np.exp(np.cumsum(rng.normal(0, 0.01, 950)))}, index=us_days)
    spx.columns = pd.MultiIndex.from_tuples(spx.columns)

    monkeypatch.setattr(bi.qdata_api, "load_krx_index_prices", load_krx_index_prices)
    monkeypatch.setattr(bi.qdata_api, "load_krx_index_master", lambda asof=None: master)
    monkeypatch.setattr(bi.qdata_api, "load_prices", lambda tickers, fields=("adj_close",), **kw: spx)
    return days, us_days


def test_builder_writes_one_row_with_the_later_as_of(monkeypatch, capsys):
    days, us_days = _lake(monkeypatch)

    df = bi.build_regime_base_rates()

    assert len(df) == 1 and list(df.columns) == ["as_of", "calculation_version", "report_json"]
    report = json.loads(df["report_json"].iloc[0])
    kr, us = report["markets"]["kr"], report["markets"]["us"]
    assert kr["start"] == "2015-02-02"  # 마스터 launch_date 이전은 자른다
    assert kr["missing_days"] == [days[500].strftime("%Y-%m-%d")]
    assert us["start"] == us_days[0].strftime("%Y-%m-%d")  # S&P 500은 자르지 않는다
    assert df["as_of"].iloc[0] == report["as_of"] == max(kr["as_of"], us["as_of"])
    assert df["calculation_version"].iloc[0] == "regime_base_rates_v1"
    log = capsys.readouterr().out
    assert "[regime_base_rates] 코스피" in log and "빠진 거래일 1일" in log


def test_builder_is_registered_and_listed_on_data_trust():
    assert ("insight/regime_base_rates.parquet", bi.build_regime_base_rates, {}) in bi.BUILDERS
    assert overview.APP_DATASETS["regime_base_rates"]["label"] == "조건부 기준률"


def test_data_trust_lists_regime_base_rates(monkeypatch):
    class Clock:
        @staticmethod
        def now(tz):
            return pd.Timestamp("2026-12-10 22:30", tz=tz).to_pydatetime()

    monkeypatch.setattr(overview, "datetime", Clock)
    sidecar = pd.DataFrame(
        [{"dataset": "regime_base_rates", "status": "ok", "as_of": "2026-12-10", "built_at": "2026-12-10T21:31:02+09:00"}]
    )
    monkeypatch.setattr(overview.storage, "read_parquet", lambda *a, **kw: sidecar)

    rows = {row["dataset"]: row for row in overview.get_data_status()["rows"]}

    assert rows["regime_base_rates"]["label"] == "조건부 기준률"
    assert rows["regime_base_rates"]["level"] == "ok"


def test_base_rates_stay_out_of_the_telegram_briefing():
    source = (Path(_SCRIPTS_DIR) / "send_briefing.py").read_text(encoding="utf-8")
    for needle in ("base_rates", "base-rates", "기준률"):
        assert needle not in source


# ---------------------------------------------------------------- API


def _api(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_DATA", str(tmp_path))
    app = FastAPI()
    app.include_router(regime_router.router)
    return TestClient(app)


def test_api_without_a_file(monkeypatch, tmp_path):
    client = _api(monkeypatch, tmp_path)
    assert client.get("/regime/base-rates").json() == {"as_of": None}


def test_api_returns_the_report_as_built(monkeypatch, tmp_path):
    client = _api(monkeypatch, tmp_path)
    report = br.build_report(_walk(800, seed=4), _walk(800, seed=6))
    storage.write_parquet(
        pd.DataFrame(
            [
                {
                    "as_of": report["as_of"],
                    "calculation_version": br.CALCULATION_VERSION,
                    "report_json": json.dumps(report, ensure_ascii=False, allow_nan=False),
                }
            ]
        ),
        "insight",
        "regime_base_rates.parquet",
    )

    body = client.get("/regime/base-rates").json()

    assert body == json.loads(json.dumps(report))
    assert body["markets"]["kr"]["sentences"] == report["markets"]["kr"]["sentences"]
