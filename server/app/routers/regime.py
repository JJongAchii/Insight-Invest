import json
import math
import os
import sys
from typing import Optional

import pandas as pd
from fastapi import APIRouter

sys.path.insert(0, os.path.abspath(os.path.join(os.path.abspath(__file__), "../../../")))
import datastore
from datastore import storage
from module import policy_rate as policy_rate_mod
from module import regime as regime_mod

router = APIRouter(prefix="/regime", tags=["Regime"])


def _finite(x) -> Optional[float]:
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def _round2(obj):
    """응답 트리의 float를 2자리 반올림, NaN/inf → None (재귀)."""
    if isinstance(obj, dict):
        return {k: _round2(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_round2(v) for v in obj]
    if isinstance(obj, bool):
        return obj
    if isinstance(obj, (int, str)) or obj is None:
        return obj
    f = _finite(obj)
    return round(f, 2) if f is not None else None


@router.get("/info")
async def get_macro_info():
    return datastore.macro_df().to_dict(orient="records")


def _macro_data() -> pd.DataFrame:
    """매크로 시계열 [base_date, macro_id, fred, value].

    소스는 qdata FRED 단일 원천이다. 필요한 장기 구간은 qdata가 1980년부터
    직접 수집하므로 별도 DB 덤프나 아카이브 보강을 허용하지 않는다.
    """
    macro = datastore.macro_df()[["macro_id", "fred"]]
    from qdata import api as qdata_api

    live = qdata_api.load_fred(macro["fred"].tolist())
    live = live.stack().rename("value").reset_index()
    live.columns = ["base_date", "fred", "value"]
    live = live.merge(macro, on="fred", how="inner", validate="many_to_one")[
        ["base_date", "macro_id", "fred", "value"]
    ]
    live["base_date"] = pd.to_datetime(live["base_date"])
    live = live[live["base_date"] >= "1980-01-01"]
    return live.sort_values("base_date").reset_index(drop=True)


@router.get("/data")
async def get_macro_data():
    data = _macro_data()
    data.loc[data.fred == "CPIAUCSL", "value"] = data[data.fred == "CPIAUCSL"].value.pct_change(
        periods=12
    )
    return data.dropna().to_dict(orient="records")


@router.get("/phase")
async def get_phase():
    """성장(CLI) × 물가(CPI YoY) 4국면 — 현재 + 월간 히스토리 (1998~)."""
    hist = regime_mod.phase_history()
    history = [
        {
            "month": str(idx),
            "phase": row["phase"],
            "cli": _finite(row["cli"]),
            "cli_delta": _finite(row["cli_delta"]),
            "cpi_yoy": _finite(row["cpi_yoy"]),
            "cpi_yoy_delta": _finite(row["cpi_yoy_delta"]),
        }
        for idx, row in hist.iterrows()
    ]
    return _round2(
        {
            "current": regime_mod.current_phase(),
            "history": history,
            "methodology": {
                "release_lag": "CLI와 CPI 모두 참조월 다음 달부터 반영",
                "vintage": "latest",
                "warning": "역사 국면은 최신 빈티지 재구성이며 당시 실시간 판정의 복원값이 아님",
            },
        }
    )


def _gauge_payload(gauge: dict) -> dict:
    """응답 숫자는 2자리로 반올림한다. 다만 비율 단위(signal_unit 'pct') 신호값은 6자리로 둔다 — HY 상대수익 −0.003을
    2자리로 자르면 −0.0이 되어 화면이 "−0.3%"를 쓸 수 없다."""
    out = _round2(gauge)
    for raw, component in zip(gauge["components"], out["components"]):
        if raw.get("signal_unit") == "pct":
            value = _finite(raw.get("signal_value"))
            component["signal_value"] = None if value is None else round(value, 6)
    return out


@router.get("/gauge")
async def get_gauge():
    """위험 압력 점수 0~100 (높을수록 위험회피) + 하위 점수와 산식 공개 키.

    원천 다섯 개를 읽고(gauge_inputs) 값이 아예 없는 입력이 있으면 점수를 내지 않는다 — 오류가 아니라
    {"score": null, "missing": [...]}로 답한다. 아니면 risk_gauge_from의 결과다(점수 계산은 risk_gauge()와 같다).
    """
    inputs = regime_mod.gauge_inputs()
    missing = regime_mod.gauge_missing(**inputs)
    if missing:
        return regime_mod.gauge_unavailable(missing)
    return _gauge_payload(regime_mod.risk_gauge_from(**inputs))


@router.get("/policy-rate")
async def get_policy_rate():
    """미국 정책금리 — 연준 목표 범위·일간 실효금리(DFF)·실효금리 월평균(FEDFUNDS)과 5년 주간 이력.

    목표 범위는 연준의 결정이고 FEDFUNDS는 다음 달 초에 나오는 한 달 평균이라 결정이 한두 달 늦게 보인다. 원천이
    레이크에 없거나 읽지 못하면 그 부분만 null·[]이고 missing에 시리즈 id를 적는다 — 늘 200이다(module/policy_rate.py).
    """
    return _round2(policy_rate_mod.policy_rate())


@router.get("/kr")
async def get_kr_macro():
    """한국 매크로 시계열 (기준금리·국고채·환율·CPI YoY·CLI)."""
    return _round2(regime_mod.kr_macro())


PHASE_BASELINE = "ALL"  # build_insights.REGIME_BASELINE — 국면이 아니라 '아무 달' 기준선 행


@router.get("/phase/performance")
async def get_phase_performance():
    """국면별 자산 성과 — scripts/build_insights.py가 만든 사전계산 parquet.

    phase="ALL" 행은 국면이 아니라 '아무 달' 기준선이라 phases에 넣지 않고 baseline {ticker: {...}}으로 따로 낸다
    (국면 탭이 ALL을 국면으로 읽지 않게). 기준선 행이 없는 옛 파일이면 baseline은 {}다.
    """
    try:
        df = storage.read_parquet("insight", "regime_asset_perf.parquet")
    except FileNotFoundError:
        return {"phases": {}, "baseline": {}, "as_of": None}

    as_of = str(df["as_of"].iloc[0]) if "as_of" in df.columns and not df.empty else None
    phases: dict = {}
    baseline: dict = {}
    for row in df.itertuples():
        stats = {
            "ticker": row.ticker,
            "mean_monthly_ret": _finite(row.mean_monthly_ret),
            "ann_ret": _finite(row.ann_ret),
            "hit_rate": _finite(row.hit_rate),
            "n_months": int(row.n_months),
        }
        if row.phase == PHASE_BASELINE:
            baseline[row.ticker] = {key: value for key, value in stats.items() if key != "ticker"}
        else:
            phases.setdefault(row.phase, []).append(stats)
    return _round2({"phases": phases, "baseline": baseline, "as_of": as_of})


@router.get("/base-rates")
async def get_base_rates():
    """조건부 기준률 — scripts/build_insights.py(build_regime_base_rates)가 만든 report_json을 그대로 돌려준다.

    두 시장(kr 코스피·us S&P 500)이 함께 들어 있고 화면이 지역에 맞춰 고른다. 파일이 없으면 {"as_of": null}.
    """
    try:
        df = storage.read_parquet("insight", "regime_base_rates.parquet", columns=["report_json"])
    except FileNotFoundError:
        return {"as_of": None}
    if df.empty:
        return {"as_of": None}
    return json.loads(df["report_json"].iloc[0])
