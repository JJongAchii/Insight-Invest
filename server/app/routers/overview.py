"""홈 의사결정 요약 — 레짐·시장폭·수급·배치 신선도를 한 계약으로 묶는다.

각 수치는 기존의 원천 API/사전계산 parquet에서 읽고, 매수·매도 처방 대신 서로
독립적인 관측이 같은 방향인지 또는 충돌하는지를 표시한다.
"""

import json
import math
import os
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
from fastapi import APIRouter, HTTPException

sys.path.insert(0, os.path.abspath(os.path.join(os.path.abspath(__file__), "../../../")))

from datastore import lake_status as lake_status_store, storage
from module import regime as regime_mod

router = APIRouter(prefix="/overview", tags=["Overview"])

# 앱이 읽는 사전계산 산출물 전체의 신선도 계약. 키는 scripts/build_insights.py BUILDERS의 파일 이름과 같아야
# 한다(테스트가 맞춰 본다): 새 빌더가 계약 없이 들어오거나, 빠진 빌더의 행이 '정상'으로 남지 않게 한다.
# 핵심(core) 6개는 홈 요약과 검토할 일에도 쓰고, 나머지는 /data-trust의 전체 표에만 나온다.
# - basis: 기준일을 세는 달력. kr = 한국 평일, us = 18:00 ET 정산일, month = 월말 기준 월간 자료(일수로 셈)
# - hours: 그 산출물을 다시 만드는 평일 예약 회차 시작 시각(KST). 기본은 21:00 full 회차
# - lag: 허용 경과(kr·us는 평일 수, month는 일수)
# - quiet_preserve: 빌더가 새로 낼 것이 없을 때 이전 파일을 두는 것이 정상인 산출물
APP_DATASETS: dict[str, dict] = {
    "us_prices": {"label": "미국 종가", "core": True, "basis": "us", "hours": (9, 21), "lag": 1},
    "breadth_daily": {"label": "KR 시장폭", "core": True},
    "flows_summary": {"label": "KR 수급", "core": True},
    "factor_current": {"label": "KR 팩터", "core": True},
    "valuation_daily": {"label": "KR 밸류에이션", "core": True},
    "regime_lab": {"label": "국면 모델", "core": True},
    "asset_master": {"label": "자산 목록"},
    "asset_coverage": {"label": "자산 연결 점검"},
    "flows_top": {"label": "KR 수급 상위 종목"},
    "flows_by_ticker": {"label": "KR 종목별 수급"},
    "flows_signals": {"label": "KR 수급 신호"},
    "flows_brief": {"label": "KR 수급 브리프"},
    "etf_flows": {"label": "국내 ETF 자금흐름"},
    "index_position": {"label": "지수·업종 장기 위치"},
    "sector_earnings": {"label": "업종 이익·PER 분해"},
    "stock_position": {"label": "종목 위치·수급"},
    "stock_disclosures": {"label": "종목 공시 목록"},
    "sector_index": {"label": "KR 업종 지수"},
    "sector_perf": {"label": "KR 업종 성과"},
    "market_groups": {"label": "KR 섹터·테마 지도"},
    "value_chain": {"label": "가치사슬"},
    "kr_value_baseline": {"label": "장중 거래대금 기준선"},
    "signal_study": {"label": "KR 신호 과거 성적"},
    "flow_signal_record": {"label": "KR 수급 신호 과거 성적"},
    "factor_returns": {"label": "KR 팩터 수익률"},
    "factor_pct_ticker": {"label": "KR 종목 팩터 백분위"},
    "spotlight": {"label": "오늘의 신호 후보"},
    "earnings_events": {"label": "미국 실적 일정"},
    "external_events": {"label": "외부 이벤트 일정"},
    "ipo_signals": {"label": "공모주 신호"},
    "live_nav": {"label": "전략 실전 추적", "basis": "us", "lag": 1},
    "rebal_signals": {"label": "리밸런싱 신호", "quiet_preserve": True},
    "regime_asset_perf": {"label": "국면별 자산 성과", "basis": "month", "lag": 62},
    "regime_base_rates": {"label": "조건부 기준률"},
}
_SPEC_DEFAULTS = {"core": False, "basis": "kr", "hours": (21,), "lag": 2, "quiet_preserve": False}


def _spec(dataset: str) -> dict:
    return {**_SPEC_DEFAULTS, **APP_DATASETS.get(dataset, {})}


CORE_DATASETS = {name: spec["label"] for name, spec in APP_DATASETS.items() if spec.get("core")}
EXPECTED_LAG_SESSIONS = {name: _spec(name)["lag"] for name in CORE_DATASETS}


@router.get("/lake-status")
def get_lake_status(group: str | None = None) -> dict:
    if group is not None and group not in (*lake_status_store.GROUPS, "radar"):
        raise HTTPException(status_code=422, detail="알 수 없는 데이터 그룹입니다.")
    try:
        return lake_status_store.snapshot(group)
    except lake_status_store.READ_ERRORS as exc:
        raise HTTPException(status_code=503, detail="Quant Data 목록을 불러오지 못했습니다.") from exc


def _calculation_contracts() -> list[dict]:
    """판단 화면의 핵심 계산 의미. 파일 신선도와 별개로 항상 노출한다."""
    return [
        {
            "key": "kr_stock_returns",
            "label": "KR Stock Returns",
            "version": "kr_price_return_v1",
            "basis": "Split-adjusted price return",
            "execution": None,
            "coverage": "자본행동 포함 · 현금배당 제외",
            "detail": "KRX 기준가 변화를 이용해 분할 등 가격 연속성을 조정합니다.",
        },
        {
            "key": "kr_etf_returns",
            "label": "KR ETF Returns",
            "version": "kr_etf_reference_price_v1",
            "basis": "KRX reference-price adjusted return",
            "execution": None,
            "coverage": "분배락 기준가격 반영 · 현금 이벤트 직접 합성 아님",
            "detail": "KRX 공식 등락률로 가격 단절을 조정하지만, 정확한 현금 이벤트가 없어 Total Return으로 표시하지 않습니다.",
        },
        {
            "key": "kr_cash_distributions",
            "label": "KR Cash Distributions",
            "version": "kr_cash_events_gated_v1",
            "basis": "Unavailable",
            "execution": None,
            "coverage": "공식 현금 이벤트 소스 계약 미확정",
            "detail": "금액·분배락일·정정·상폐 이력을 함께 보장하는 공식 계약이 확인될 때까지 가격이나 NAV로 추정하지 않습니다.",
        },
        {
            "key": "us_returns",
            "label": "US Returns",
            "version": "us_total_return_v1",
            "basis": "Split-adjusted total return",
            "execution": None,
            "coverage": "분할·현금배당 포함",
            "detail": "Massive 가격·배당 이벤트를 결합한 총수익 계열입니다.",
        },
        {
            "key": "factor_signal_returns",
            "label": "Factor & Signal Returns",
            "version": "kr_price_return_v2",
            "basis": "Split-adjusted price return",
            "execution": "D close signal → D+1 open entry",
            "coverage": "현금배당 제외",
            "detail": "신호 확정 전에 체결했다고 가정하지 않으며, 다음 거래일 시가부터 성과를 잽니다.",
        },
        {
            "key": "backtest_returns",
            "label": "Backtest Returns",
            "version": "backtest_close_execution_v3",
            "basis": "Explicit single return basis per run",
            "execution": "Momentum: prior close signal → rebalance close fill",
            "coverage": "서로 다른 수익률 기준 혼합 시 실행 중단",
            "detail": "현재 일반 엔진은 종가 체결 계약입니다. 모멘텀은 직전 세션까지의 데이터만 사용하며, KR 가격수익률과 US Total Return을 한 실행에 섞지 않습니다.",
        },
        {
            "key": "kr_market_valuation",
            "label": "KR Market Valuation",
            "version": "kr_market_valuation_v2",
            "basis": "Cap-weighted harmonic PER/PBR",
            "execution": None,
            "coverage": "양수 비율 종목만 집계 · 커버리지 별도 표시",
            "detail": "가격 유니버스를 기준으로 결측 종목을 삭제하지 않고 포함률을 함께 공개합니다.",
        },
        {
            "key": "us_valuation",
            "label": "US Valuation",
            "version": "sec_annual_facts_v1",
            "basis": "Annual SEC facts only",
            "execution": None,
            "coverage": "PER/PBR 미산출",
            "detail": "현재 SEC filed 기준 연간 사실만 표시합니다. 검증된 4분기 TTM 체인과 동일 기준일 시총이 준비되기 전에는 PER/PBR로 재표시하지 않습니다.",
        },
    ]


def _finite(value):
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def _required_batch_start(dataset: str, now: pd.Timestamp) -> pd.Timestamp:
    """평일 예약 회차 중 완료 기한(기동 후 100분)이 지난 마지막 시작 시각.

    휴장일에도 수집기는 확인·빌드를 실행한다. 거래일을 추정하는 대신 built_at으로
    그 확인이 실제 수행됐는지 본다. 09:00 US / 21:00 full, 10:40·22:40 failsafe와 일치.
    토 10:00 재구축은 평일 회차가 아니므로 여기 넣지 않는다.
    """
    hours = _spec(dataset)["hours"]
    starts = (
        day + pd.Timedelta(hours=hour)
        for day in pd.bdate_range(end=now.normalize(), periods=2)
        for hour in hours
    )
    return max(start for start in starts if start + pd.Timedelta(minutes=100) <= now)


def _status_clock() -> tuple[pd.Timestamp, pd.Timestamp, pd.Timestamp]:
    now = pd.Timestamp(datetime.now(ZoneInfo("Asia/Seoul")))
    today = now.tz_localize(None).normalize()
    # 수집기와 같은 18:00 ET 정산 경계. 한국의 자정·미국 장중을 미수집일로 세지 않는다.
    now_et = now.tz_convert("America/New_York")
    settled_us_day = now_et.tz_localize(None).normalize()
    if now_et.hour < 18:
        settled_us_day -= pd.Timedelta(days=1)
    return now, today, settled_us_day


def _judge(dataset: str, label: str, hit: pd.DataFrame, clock) -> dict:
    """상태표 한 행을 화면의 신선도 판정으로 바꾼다. 행이 없으면 '상태표 미발행'."""
    now, today, settled_us_day = clock
    spec = _spec(dataset)
    lag_unit = "days" if spec["basis"] == "month" else "sessions"
    base = {
        "dataset": dataset,
        "label": label,
        "core": bool(spec["core"]),
        "expected_lag_sessions": spec["lag"],
        "lag_unit": lag_unit,
    }
    if hit.empty:
        return {
            **base,
            "level": "unknown",
            "as_of": None,
            "age_days": None,
            "market_sessions_old": None,
            "detail": "상태표 미발행",
            "built_at": None,
            "row_count": None,
            "message": None,
            "build_version": None,
        }
    row = hit.iloc[-1]
    raw_status = str(row.get("status", "unknown"))
    as_of = None if pd.isna(row.get("as_of")) else str(row.get("as_of"))[:10]
    required_start = _required_batch_start(dataset, now)
    built_at = pd.to_datetime(row.get("built_at"), utc=True, errors="coerce")
    age = None
    session_age = None
    if as_of:
        try:
            age = max(0, int((today - pd.Timestamp(as_of)).days))
            if spec["basis"] != "month":
                age_end = settled_us_day if spec["basis"] == "us" else today
                session_age = len(
                    pd.bdate_range(pd.Timestamp(as_of) + pd.Timedelta(days=1), age_end)
                )
        except (TypeError, ValueError):
            pass
    elapsed = age if spec["basis"] == "month" else session_age
    if raw_status == "error":
        level, detail = "error", "최근 빌드 실패"
    elif raw_status == "preserved" and not spec["quiet_preserve"]:
        level, detail = "warn", "이전 파일 보존"
    elif pd.isna(built_at):
        level, detail = "unknown", "갱신 시각 미확인"
    elif built_at < required_start:
        level, detail = "warn", f"예약 갱신 미확인 ({required_start:%m-%d %H:%M} 회차)"
    elif raw_status == "preserved":
        level, detail = "ok", "새로 낼 신호 없음 · 이전 파일 유지"
    elif elapsed is None:
        level, detail = "unknown", "데이터 기준일 미확인"
    elif elapsed > spec["lag"]:
        unit = "일" if spec["basis"] == "month" else "일(평일)"
        level, detail = "warn", f"기준일 {elapsed}{unit} 경과"
    else:
        level, detail = "ok", "정상"
    # factor_current는 4행뿐이라 구성 팩터 결측을 별도로 확인한다. sidecar의
    # 파일 생성 성공이 내용의 완전성을 뜻하지는 않는다.
    if dataset == "factor_current" and level == "ok":
        try:
            factor = storage.read_parquet("insight", "factor_current.parquet")
            metrics = ["ret_1d", "ret_1w", "ret_1m", "ret_ytd"]
            broken = factor[factor[metrics].isna().all(axis=1)]["factor"].astype(str).tolist()
            if broken:
                level, detail = "warn", f"부분 결측: {', '.join(broken)}"
        except Exception:
            pass
    # 가치사슬 빌더는 기준일 시세에서 사라진 분류표 종목을 빼지 않고 '기준일 시세 없음'으로 둔다. 파일이
    # 새로 나왔어도 분류표를 고칠 때까지 여기서 경고한다(스펙 §1.3).
    if dataset == "value_chain" and level == "ok":
        try:
            report = storage.read_parquet("insight", "value_chain.parquet", columns=["report_json"])
            missing = json.loads(report["report_json"].iloc[0])["coverage"]["missing_members"]
            if missing:
                names = ", ".join(f"{row['name']}({row['ticker']})" for row in missing[:3])
                more = f" 외 {len(missing) - 3}개" if len(missing) > 3 else ""
                level = "warn"
                detail = f"기준일 시세 없는 편입 종목 {len(missing)}개: {names}{more}"
        except Exception:
            pass
    return {
        **base,
        "level": level,
        "as_of": as_of,
        "age_days": age,
        "market_sessions_old": session_age,
        "detail": detail,
        "built_at": None if pd.isna(row.get("built_at")) else str(row.get("built_at")),
        "row_count": None if pd.isna(row.get("row_count")) else int(row.get("row_count")),
        "message": None if pd.isna(row.get("message")) else str(row.get("message")),
        "build_version": (
            None if pd.isna(row.get("build_version")) else str(row.get("build_version"))
        ),
    }


def _read_status_table() -> pd.DataFrame | None:
    try:
        return storage.read_parquet("data_status.parquet")
    except (FileNotFoundError, OSError):
        return None


def _data_status() -> list[dict]:
    """배치가 발행한 sidecar를 홈에서 읽기 쉬운 신선도 상태로 변환한다(핵심 6개)."""
    df = _read_status_table()
    if df is None:
        return []
    clock = _status_clock()
    return [
        _judge(dataset, label, df[df["dataset"] == dataset], clock)
        for dataset, label in CORE_DATASETS.items()
    ]


@router.get("/data-status")
def get_data_status() -> dict:
    """앱 산출물 전체의 신선도. 핵심 6개 밖에서 멈춘 산출물도 숨기지 않는다.

    `orphans`는 상태표에는 있지만 더 이상 어떤 빌더도 만들지 않는 행이다. 마지막 판이 '정상'으로
    남아 있어도 다시 갱신되지 않는다.
    """
    df = _read_status_table()
    if df is None:
        return {"rows": [], "orphans": []}
    clock = _status_clock()
    rows = [
        _judge(dataset, spec["label"], df[df["dataset"] == dataset], clock)
        for dataset, spec in APP_DATASETS.items()
    ]
    rows.sort(key=lambda row: (not row["core"],))
    orphans = []
    for dataset in sorted(set(df["dataset"].astype(str)) - set(APP_DATASETS)):
        row = df[df["dataset"] == dataset].iloc[-1]
        orphans.append(
            {
                "dataset": dataset,
                "as_of": None if pd.isna(row.get("as_of")) else str(row.get("as_of"))[:10],
                "built_at": None if pd.isna(row.get("built_at")) else str(row.get("built_at")),
                "detail": "빌더 목록에 없음 · 더 이상 갱신되지 않습니다",
            }
        )
    return {"rows": rows, "orphans": orphans}


def _phase_evidence() -> tuple[dict | None, int, int]:
    try:
        hist = regime_mod.phase_history()
        cur = hist.iloc[-1]
        previous = hist.iloc[-2] if len(hist) > 1 else None
        changed = previous is not None and previous["phase"] != cur["phase"]
        phase = str(cur["phase"])
        defensive = phase in {"Stagflation", "Deflation"}
        tone = "negative" if defensive else "positive"
        growth = "상승" if cur["growth_up"] else "하락"
        inflation = "상승" if cur["inflation_up"] else "하락"
        detail = f"성장 {growth} · 물가 {inflation}"
        if changed:
            detail = f"{previous['phase']} → {phase} 전환 · {detail}"
        item = {
            "key": "phase",
            "tone": tone,
            "title": f"매크로 국면 {phase}",
            "detail": detail,
            "as_of": str(cur.name),
            "link": "/regime",
            "changed": changed,
        }
        return item, int(tone == "positive"), int(tone == "negative")
    except Exception:
        return None, 0, 0


def _gauge_evidence() -> tuple[dict | None, int, int]:
    try:
        gauge = regime_mod.risk_gauge()
        score = float(gauge["score"])
        # 구간과 이름은 /regime 화면과 같은 한 곳(regime.gauge_label)을 쓴다.
        label = regime_mod.gauge_label(score)
        tone, pos, neg = {
            "높음": ("negative", 0, 1),
            "낮음": ("positive", 1, 0),
        }.get(label, ("neutral", 0, 0))
        return (
            {
                "key": "gauge",
                "tone": tone,
                "title": f"위험 압력 {score:.0f}/100 {label}",
                "detail": "미국 금리곡선·크레딧·VIX·실업률 상승폭의 동일가중 0~100",
                "as_of": gauge.get("as_of"),
                "link": "/regime",
                "changed": False,
            },
            pos,
            neg,
        )
    except Exception:
        return None, 0, 0


def _valuation_evidence() -> tuple[dict | None, int, int]:
    """구조적 가격 수준. 백분위는 '하위 N%'가 아니라 비싼 쪽 위치로 표현한다."""
    try:
        df = storage.read_parquet("insight", "valuation_daily.parquet")
        if df.empty:
            return None, 0, 0
        latest_date = pd.to_datetime(df["date"]).max()
        latest = df[pd.to_datetime(df["date"]) == latest_date]
        kospi = latest[latest["market"] == "KOSPI"]
        row = kospi.iloc[-1] if not kospi.empty else latest.iloc[-1]
        ranks = [_finite(row.get("pct_rank_per")), _finite(row.get("pct_rank_pbr"))]
        ranks = [value for value in ranks if value is not None]
        if not ranks:
            return None, 0, 0
        rank = float(sum(ranks) / len(ranks))
        if rank >= 80:
            tone, label, pos, neg = "negative", f"역사적 상위 {100 - rank:.1f}%의 높은 가격", 0, 1
        elif rank <= 20:
            tone, label, pos, neg = "positive", f"역사적 하위 {rank:.1f}%의 낮은 가격", 1, 0
        else:
            tone, label, pos, neg = "neutral", "역사적 중립 가격대", 0, 0
        return (
            {
                "key": "valuation",
                "tone": tone,
                "title": f"KOSPI 밸류에이션 · {label}",
                "detail": "PER·PBR의 전체 가용 역사 내 백분위 평균",
                "as_of": pd.Timestamp(latest_date).strftime("%Y-%m-%d"),
                "link": "/insight",
                "changed": False,
            },
            pos,
            neg,
        )
    except Exception:
        return None, 0, 0


def _intraday_evidence() -> tuple[dict | None, int, int]:
    """실제 장중 스냅샷이 활성일 때만 당일 환경을 방향성 근거로 사용한다."""
    try:
        from app.routers.intraday import _build

        market = _build()
        if not market.get("active"):
            return (
                {
                    "key": "intraday",
                    "tone": "neutral",
                    "title": "장중 세션 비활성",
                    "detail": "개장 중에는 상승·하락 종목 비중으로 당일 참여 폭을 표시합니다.",
                    "as_of": None,
                    "link": "/insight?tab=intraday",
                    "changed": False,
                },
                0,
                0,
            )
        breadth = market.get("breadth") or {}
        adv = int(breadth.get("advancers") or 0)
        dec = int(breadth.get("decliners") or 0)
        ratio = adv / (adv + dec) * 100 if adv + dec else 50.0
        if ratio >= 55:
            tone, label, pos, neg = "positive", "상승 참여 우세", 1, 0
        elif ratio <= 45:
            tone, label, pos, neg = "negative", "하락 참여 우세", 0, 1
        else:
            tone, label, pos, neg = "neutral", "상승·하락 균형", 0, 0
        return (
            {
                "key": "intraday",
                "tone": tone,
                "title": f"장중 상승 종목 비율 {ratio:.0f}% · {label}",
                "detail": f"상승 {adv:,} · 하락 {dec:,} 종목",
                "as_of": market.get("as_of"),
                "link": "/insight?tab=intraday",
                "changed": ratio >= 60 or ratio <= 40,
            },
            pos,
            neg,
        )
    except Exception:
        return None, 0, 0


def _horizon(key: str, label: str, window: str, items: list[dict]) -> dict:
    directional = [item["tone"] for item in items if item["tone"] != "neutral"]
    if directional and all(tone == "positive" for tone in directional):
        tone, summary = "positive", "우호적 근거 우세"
    elif directional and all(tone == "negative" for tone in directional):
        tone, summary = "negative", "경계 근거 우세"
    elif directional:
        tone, summary = "neutral", "내부 근거 엇갈림"
    else:
        tone, summary = "neutral", "방향 판단 보류"
    return {
        "key": key,
        "label": label,
        "window": window,
        "tone": tone,
        "summary": summary,
        "evidence": items,
    }


def _breadth_evidence() -> tuple[dict | None, int, int, float | None]:
    try:
        df = storage.read_parquet(
            "insight", "breadth_daily.parquet", columns=["date", "market", "pct_above_ma20"]
        ).dropna(subset=["pct_above_ma20"])
        dates = sorted(pd.to_datetime(df["date"]).unique())
        if not dates:
            return None, 0, 0, None
        latest = dates[-1]
        previous = dates[-6] if len(dates) >= 6 else dates[0]
        now = float(df[pd.to_datetime(df["date"]) == latest]["pct_above_ma20"].mean())
        before = float(df[pd.to_datetime(df["date"]) == previous]["pct_above_ma20"].mean())
        delta = now - before
        if now >= 55:
            tone, label, pos, neg = "positive", "참여 확산", 1, 0
        elif now <= 45:
            tone, label, pos, neg = "negative", "참여 위축", 0, 1
        else:
            tone, label, pos, neg = "neutral", "중립", 0, 0
        item = {
            "key": "breadth",
            "tone": tone,
            "title": f"KR 20일선 위 종목 비중 {now:.0f}% · {label}",
            "detail": f"KOSPI·KOSDAQ MA20 상회 비중 평균, 5거래일 대비 {delta:+.1f}%p",
            "as_of": pd.Timestamp(latest).strftime("%Y-%m-%d"),
            "link": "/insight",
            "changed": abs(delta) >= 5,
        }
        return item, pos, neg, delta
    except Exception:
        return None, 0, 0, None


def _flow_evidence() -> tuple[dict | None, int, int, float | None]:
    try:
        df = storage.read_parquet(
            "insight",
            "flows_summary.parquet",
            columns=["date", "market", "investor", "net_value"],
            filters=[("market", "==", "ALL"), ("investor", "==", "frgn")],
        ).sort_values("date")
        if df.empty:
            return None, 0, 0, None
        daily = df.groupby("date")["net_value"].sum().tail(10)
        current = daily.tail(5)
        total = float(current.sum())
        previous = float(daily.iloc[:-5].sum()) if len(daily) >= 10 else None
        eok = total / 1e8
        tone = "positive" if total > 0 else "negative" if total < 0 else "neutral"
        item = {
            "key": "flow",
            "tone": tone,
            "title": f"외국인 5일 {'순매수' if total >= 0 else '순매도'} {abs(eok):,.0f}억",
            "detail": (
                f"KOSPI·KOSDAQ 합산 · 직전 5일 대비 {(total - previous) / 1e8:+,.0f}억"
                if previous is not None
                else "KOSPI·KOSDAQ 합산 순매수대금"
            ),
            "as_of": pd.Timestamp(current.index[-1]).strftime("%Y-%m-%d"),
            "link": "/insight",
            "changed": previous is not None and (total >= 0) != (previous >= 0),
        }
        return item, int(total > 0), int(total < 0), total
    except Exception:
        return None, 0, 0, None


@router.get("")
def get_overview():
    """현재 톤, 무엇이 변했는지, 관측 간 충돌, 데이터 신선도를 반환한다."""
    evidence = []

    phase, _, _ = _phase_evidence()
    valuation, _, _ = _valuation_evidence()
    structural_items = [item for item in (phase, valuation) if item]
    evidence.extend(structural_items)

    gauge, _, _ = _gauge_evidence()
    tactical_items = [item for item in (gauge,) if item]
    evidence.extend(tactical_items)

    breadth, pos, neg, breadth_delta = _breadth_evidence()
    if breadth:
        evidence.append(breadth)
    if breadth:
        tactical_items.append(breadth)

    flow, pos, neg, flow_value = _flow_evidence()
    if flow:
        evidence.append(flow)
    if flow:
        tactical_items.append(flow)

    intraday, _, _ = _intraday_evidence()
    intraday_items = [intraday] if intraday else []
    evidence.extend(intraday_items)

    horizons = [
        _horizon("intraday", "장중", "당일", intraday_items),
        _horizon("tactical", "전술", "1~4주", tactical_items),
        _horizon("structural", "구조적", "3~12개월", structural_items),
    ]
    horizon_tones = [h["tone"] for h in horizons]
    if horizon_tones and all(item == "positive" for item in horizon_tones):
        tone, label = "risk_on", "모든 시간축 우호"
    elif horizon_tones and all(item == "negative" for item in horizon_tones):
        tone, label = "risk_off", "모든 시간축 경계"
    else:
        tone, label = "mixed", "시간축별 혼조"

    conflicts = []
    tones = {item["key"]: item["tone"] for item in evidence}
    if (
        tones.get("gauge") in {"positive", "negative"}
        and tones.get("breadth")
        in {
            "positive",
            "negative",
        }
        and tones["gauge"] != tones["breadth"]
    ):
        conflicts.append("미국 위험 압력과 국내 시장 참여 폭이 반대 방향입니다.")
    if breadth_delta is not None and flow_value is not None:
        if (breadth_delta > 0 and flow_value < 0) or (breadth_delta < 0 and flow_value > 0):
            conflicts.append("KR 20일선 위 종목 비중 변화와 외국인 5일 수급 방향이 엇갈립니다.")

    return {
        "generated_at": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(),
        "tone": tone,
        "tone_label": label,
        "horizons": horizons,
        "evidence": evidence,
        "conflicts": conflicts,
        "data_status": _data_status(),
        "calculation_contracts": _calculation_contracts(),
        "method": "장중·전술(1~4주)·구조적(3~12개월) 근거를 분리하며, 전 시간축이 일치할 때만 전체 방향을 표시",
    }
