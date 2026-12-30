"""KR 인사이트 API — scripts/build_insights.py가 만든 사전계산 parquet의 얇은 리더.

{APP_DATA}/insight/*.parquet을 pyarrow filters 푸시다운으로 읽기만 한다 —
무거운 집계는 전부 로컬 빌더 몫. 파일이 없으면 빈 payload (regime 패턴).
금액 단위는 원 그대로 반환 — 억 단위 환산은 클라이언트 책임.
"""

import json
import logging
import math
import os
import sys
from datetime import datetime
from functools import lru_cache
from typing import List, Literal, Optional

import pandas as pd
from fastapi import APIRouter, Path, Query
from pydantic import BaseModel, Field

sys.path.insert(0, os.path.abspath(os.path.join(os.path.abspath(__file__), "../../../")))
from datastore import holdings as holdings_store
from datastore import meta as meta_store
from datastore import storage
from datastore import watchlist as watchlist_store
from module import signal_stats
from module import spotlight as spotlight_mod
from module import stock_disclosures, stock_news, value_chain_news
from module import stock_position as stock_position_mod
from module.kr_intraday import KST

router = APIRouter(prefix="/insight", tags=["Insight"])
logger = logging.getLogger(__name__)

MKTCAP_FLOOR = 1e10  # 유동성 컷 — build_insights의 팩터/신호 유니버스와 동일
FACTOR_NAMES = ("momentum", "value", "size", "lowvol")
# 팩터별 (고백분위 라벨, 저백분위 라벨) — factor-exposure tilt 요약용
TILT_LABELS = {
    "momentum": ("고모멘텀", "저모멘텀"),
    "value": ("저평가", "고평가"),
    "size": ("소형", "대형"),
    "lowvol": ("저변동성", "고변동성"),
}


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


def _read(name: str, columns=None, filters=None) -> Optional[pd.DataFrame]:
    try:
        return storage.read_parquet("insight", name, columns=columns, filters=filters)
    except FileNotFoundError:
        return None


def _as_of(df: pd.DataFrame) -> Optional[str]:
    return str(df["as_of"].iloc[0]) if "as_of" in df.columns and not df.empty else None


def _date_str(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
    return df


@router.get("/flows/top")
async def get_flows_top(window: str = "1w", investor: str = "frgn"):
    """투자자별 순매수/순매도 상위 30 — window ∈ 1d/1w/1m, investor ∈ frgn/inst."""
    df = _read(
        "flows_top.parquet",
        filters=[("window", "==", window), ("investor", "==", investor)],
    )
    if df is None or df.empty:
        return {"window": window, "investor": investor, "as_of": None, "buys": [], "sells": []}

    cols = [
        "rank",
        "ticker",
        "name",
        "market",
        "net_value",
        "net_volume",
        "close",
        "chg_pct",
        "mktcap",
    ]
    buys = df[df["rank"] > 0].sort_values("rank")[cols]
    sells = df[df["rank"] < 0].sort_values("rank", ascending=False)[cols].copy()
    sells["rank"] = -sells["rank"]  # 순매도 목록은 양수 rank 1..30으로 제공
    return _round2(
        {
            "window": window,
            "investor": investor,
            "as_of": _as_of(df),
            "buys": buys.to_dict(orient="records"),
            "sells": sells.to_dict(orient="records"),
        }
    )


@router.get("/flows/market")
async def get_flows_market(days: int = 365):
    """시장(KOSPI/KOSDAQ/ALL) × 투자자별 일별 순매수 — 최근 N일."""
    df = _read(
        "flows_summary.parquet",
        columns=["date", "market", "investor", "net_value", "as_of"],
    )
    if df is None or df.empty:
        return {"as_of": None, "rows": []}
    cutoff = df["date"].max() - pd.Timedelta(days=days)
    df = _date_str(df[df["date"] >= cutoff])
    return _round2(
        {
            "as_of": _as_of(df),
            "rows": df[["date", "market", "investor", "net_value"]].to_dict(orient="records"),
        }
    )


@router.get("/flows/brief")
async def get_flows_brief(
    investor: Literal["frgn", "inst", "indiv"] = "frgn",
    market: Literal["KOSPI", "KOSDAQ"] = "KOSPI",
):
    """투자자 수급 브리프 한 칸 — flows_brief.parquet에서 (investor, market) 한 행만 읽어 투영한다.

    국면·분포·백분위·문장은 전부 배치(build_flows_brief)가 계산했다. 파일이 없으면 {"as_of": null}.
    """
    df = _read(
        "flows_brief.parquet",
        columns=["brief_json"],
        filters=[("investor", "==", investor), ("market", "==", market)],
    )
    if df is None or df.empty:
        return {"as_of": None}
    brief = json.loads(df["brief_json"].iloc[0])
    return {"as_of": brief.pop("as_of", None), "investor": investor, "market": market, **brief}


@router.get("/etf-flows")
async def get_etf_flows():
    """국내 ETF 주간 자금흐름 — etf_flows.parquet 한 행의 report_json을 그대로 돌려준다.

    자산군·백분위·연속·청산 진행도·문장은 전부 배치(build_etf_flows)가 계산했다. 파일이 없으면 {"as_of": null}.
    """
    df = _read("etf_flows.parquet", columns=["report_json"])
    if df is None or df.empty:
        return {"as_of": None}
    return json.loads(df["report_json"].iloc[0])


@router.get("/index-position")
async def get_index_position():
    """지수·업종 장기 위치 — index_position.parquet 한 행의 report_json을 그대로 돌려준다.

    발표일 컷·10년 창 통계·묶음·문장은 전부 배치(build_index_position)가 계산했다. 파일이 없으면 {"as_of": null}.
    """
    df = _read("index_position.parquet", columns=["report_json"])
    if df is None or df.empty:
        return {"as_of": None}
    return json.loads(df["report_json"].iloc[0])


@router.get("/sector-earnings")
async def get_sector_earnings():
    """업종 주가를 이익과 PER로 나눈 보고서 — sector_earnings.parquet 한 행의 report_json을 그대로 돌려준다.

    분해·위치·문장은 전부 배치(build_sector_earnings)가 계산했다. 파일이 없으면 {"as_of": null}.
    """
    df = _read("sector_earnings.parquet", columns=["report_json"])
    if df is None or df.empty:
        return {"as_of": None}
    return json.loads(df["report_json"].iloc[0])


@router.get("/stock-position/{ticker}")
async def get_stock_position(ticker: str = Path(..., pattern=r"^[0-9A-Z]{6}$")):
    """종목 위치 카드·종목 수급 열 — stock_position.parquet에서 그 종목 한 행만 읽어 돌려준다.

    10년 창·PER·PBR 상태·수급 합·결론 문장은 전부 배치(build_stock_position)가 계산했다. 티커 순 작은 로우그룹이라
    필터가 한 그룹만 읽는다. 파일이 없으면(첫 빌드 전) {"as_of": null}. 기준일에 시세가 없는 종목(상장폐지·ETF·미국 종목
    등)은 status='unknown'으로 답하고, 그때 as_of는 상태표의 stock_position 기준일이다.
    """
    df = _read(
        "stock_position.parquet",
        columns=["ticker", "report_json", "common_json"],
        filters=[("ticker", "==", ticker)],
    )
    if df is None:
        return {"as_of": None}
    if df.empty:
        return {"as_of": _dataset_as_of("stock_position"), "ticker": ticker, "status": "unknown"}
    row = df.iloc[0]
    return stock_position_mod.merge(row["report_json"], row["common_json"])


@router.get("/stock-feed/{ticker}")
async def get_stock_feed(ticker: str = Path(..., pattern=r"^[0-9A-Z]{6}$")):
    """한 국내 종목의 뉴스·장중 노트(최근 30일, 알림 폴러가 모음)와 DART 공시(최근 1년, 저녁 배치). 우선주는 보통주 것을 본다.

    둘은 따로 온다. 한쪽을 읽지 못해도 다른 쪽은 보인다.
    """
    wanted = stock_news.common_ticker(ticker)
    try:
        news = stock_news.view(storage.read_json("market_desk", "stock_news.json"), wanted, datetime.now(KST))
    except FileNotFoundError:
        news = stock_news.view(None, wanted, datetime.now(KST))
    except Exception:
        logger.exception("종목 뉴스 보관본 조회 실패")
        news = {"state": "unavailable", "since": None, "checked_at": None, "days": stock_news.KEEP_DAYS, "items": []}
    return {"ticker": ticker, "news": news, "filings": _stock_filings(wanted)}


def _stock_filings(ticker: str) -> dict:
    name = "stock_disclosures.parquet"
    try:
        df = _read(name, columns=["ticker", "report_json", "common_json"], filters=[("ticker", "==", ticker)])
        if df is None:
            return {"state": "awaiting"}
        if df.empty:
            return stock_disclosures.none(ticker, _read(name, columns=["common_json"])["common_json"].iloc[0])
    except Exception:
        logger.exception("종목 공시 목록 조회 실패")
        return {"state": "unavailable"}
    return stock_disclosures.merge(df["report_json"].iloc[0], df["common_json"].iloc[0])


def _dataset_as_of(dataset: str) -> Optional[str]:
    """상태표(data_status)에 적힌 그 산출물의 기준일. 모르면 None."""
    try:
        status = storage.read_parquet("data_status.parquet", columns=["dataset", "as_of"])
    except (FileNotFoundError, OSError):
        return None
    days = status.loc[status["dataset"] == dataset, "as_of"].dropna()
    return str(days.iloc[-1])[:10] if not days.empty else None


@router.get("/flows/ticker/{ticker}")
async def get_flows_ticker(ticker: str, months: int = 12):
    """종목별 투자자 순매수 시계열 — ticker 필터 푸시다운 (로우그룹 프루닝)."""
    df = _read("flows_by_ticker.parquet", filters=[("ticker", "==", ticker)])
    if df is None or df.empty:
        return {"ticker": ticker, "as_of": None, "rows": []}
    cutoff = df["date"].max() - pd.DateOffset(months=months)
    df = _date_str(df[df["date"] >= cutoff].sort_values("date"))
    return _round2(
        {
            "ticker": ticker,
            "as_of": _as_of(df),
            "rows": df[["date", "frgn_net", "inst_net", "indiv_net"]].to_dict(orient="records"),
        }
    )


@router.get("/breadth")
async def get_breadth(days: int = 365, market: Optional[str] = None):
    """시장폭 일별 지표 — 최근 N일, market(KOSPI/KOSDAQ) 미지정 시 전체."""
    filters = [("market", "==", market)] if market else None
    df = _read("breadth_daily.parquet", filters=filters)
    if df is None or df.empty:
        return {"as_of": None, "rows": []}
    cutoff = df["date"].max() - pd.Timedelta(days=days)
    df = _date_str(df[df["date"] >= cutoff].sort_values(["date", "market"]))
    rows = df.drop(columns=["as_of"]).to_dict(orient="records")
    return _round2({"as_of": _as_of(df), "rows": rows})


@router.get("/flows/signals")
async def get_flows_signals(
    signal_type: str = Query("streak", alias="type"), investor: str = "frgn"
):
    """수급 신호 스냅샷 — type ∈ streak(연속일수)/intensity(20일 강도)/divergence/amount(5일 금액)."""
    df = _read("flows_signals.parquet", filters=[("investor", "==", investor)])
    if df is None or df.empty:
        return {"as_of": None, "rows": []}

    if signal_type == "streak":
        df = df.reindex(df["streak"].abs().sort_values(ascending=False).index).head(50)
    elif signal_type == "intensity":
        df = df.reindex(df["intensity_20d"].abs().sort_values(ascending=False).index).head(50)
    elif signal_type == "divergence":
        df = df[df["divergence"].notna()]
        df = df.reindex(df["intensity_20d"].abs().sort_values(ascending=False).index)
    elif signal_type == "amount":
        if "amount" not in df:  # 이 열이 생기기 전에 만든 파일
            return {"as_of": _as_of(df), "rows": []}
        df = df[df["amount"].notna()]
        df = df.reindex(df["net_5d"].abs().sort_values(ascending=False).index).head(50)
    if df.empty:
        return {"as_of": None, "rows": []}
    rows = df.drop(columns=["as_of"]).to_dict(orient="records")
    return _round2({"as_of": _as_of(df), "rows": rows})


@router.get("/sector/heatmap")
async def get_sector_heatmap():
    """업종별 최신 성과 스냅샷 (1d/1w/1m/3m/YTD %, 구성 종목수, 시총 비중)."""
    df = _read("sector_perf.parquet")
    if df is None or df.empty:
        return {"as_of": None, "rows": []}
    rows = df.drop(columns=["as_of"]).to_dict(orient="records")
    return _round2({"as_of": _as_of(df), "rows": rows})


@router.get("/groups")
async def get_market_groups(
    kind: Literal["sector", "theme"] = "sector",
    market: Literal["KOSPI", "KOSDAQ", "ALL"] = "KOSPI",
    period: Literal["1d", "1w", "1m", "3m", "ytd"] = "1m",
):
    """Small summary projection; detail JSON is not loaded for the overview.

    `market_as_of`는 다른 KR 정산 산출물에 반영된 최신 거래일이다. 섹터·테마 판이 그보다 늦으면
    `stale`로 알려 화면이 옛 판을 오늘 것처럼 보이지 않게 한다(2026-09-07 판이 석 달간 그대로 나왔다).
    """
    df = _read(
        "market_groups.parquet",
        columns=["as_of", "summary_json"],
        filters=[("kind", "==", kind), ("market", "==", market), ("period", "==", period)],
    )
    market_as_of = _market_as_of()
    if df is None or df.empty:
        return {"as_of": None, "market_as_of": market_as_of, "stale": False, "rows": []}
    as_of = _as_of(df)
    stale = bool(as_of and market_as_of and as_of[:10] < market_as_of)
    return {
        "as_of": as_of,
        "market_as_of": market_as_of,
        "stale": stale,
        "rows": [json.loads(s) for s in df["summary_json"]],
    }


def _market_as_of() -> Optional[str]:
    """KR 정산 가격이 반영된 최신 거래일(업종 성과·시장폭 상태표 기준). 모르면 None."""
    try:
        status = storage.read_parquet("data_status.parquet", columns=["dataset", "as_of"])
    except (FileNotFoundError, OSError):
        return None
    days = status[status["dataset"].isin(["sector_perf", "breadth_daily"])]["as_of"].dropna()
    return max(str(day)[:10] for day in days) if not days.empty else None


@router.get("/groups/detail")
async def get_market_group_detail(
    group: str = Query(..., min_length=1, max_length=120),
    kind: Literal["sector", "theme"] = "sector",
    market: Literal["KOSPI", "KOSDAQ", "ALL"] = "KOSPI",
    period: Literal["1d", "1w", "1m", "3m", "ytd"] = "1m",
):
    df = _read(
        "market_groups.parquet",
        columns=["detail_json"],
        filters=[
            ("kind", "==", kind),
            ("market", "==", market),
            ("period", "==", period),
            ("group_id", "==", group),
        ],
    )
    if df is None or df.empty:
        return {"summary": None, "members": [], "history": []}
    return json.loads(df["detail_json"].iloc[0])


@router.get("/value-chain")
async def get_value_chain():
    """반도체·2차전지·조선·방산 가치사슬 — value_chain.parquet 한 행의 report_json을 그대로 돌려준다.

    단계·체인 수익률, 수급, 기여도, 문장은 전부 배치(build_value_chain)가 계산했다. 파일이 없으면 {"as_of": null}.
    """
    df = _read("value_chain.parquet", columns=["report_json"])
    if df is None or df.empty:
        return {"as_of": None}
    return json.loads(df["report_json"].iloc[0])


@router.get("/value-chain/news")
async def get_value_chain_news():
    """가치사슬 단계마다 그 기간에 종목이 나온 원문 기사 — 저녁 보고서와 30일 뉴스 보관본을 요청 때 잇는다.

    뉴스를 읽지 못해도 노선도는 그대로 보인다: state='unavailable'. 보고서가 없으면 {"as_of": null}.
    """
    report = await get_value_chain()
    if report["as_of"] is None:
        return report
    now = datetime.now(KST)
    try:
        return value_chain_news.pick(report, storage.read_json("market_desk", "stock_news.json"), now)
    except FileNotFoundError:
        return value_chain_news.pick(report, None, now)
    except Exception:
        logger.exception("가치사슬 보도 조회 실패")
        return {**value_chain_news.pick(report, None, now), "state": "unavailable"}


@router.get("/sector/rotation")
async def get_sector_rotation(months: int = 12):
    """업종 지수 체인 — 최근 N개월, 주간 마지막 값으로 다운샘플."""
    df = _read("sector_index.parquet", columns=["date", "market", "sector", "index_value", "as_of"])
    if df is None or df.empty:
        return {"as_of": None, "rows": []}
    cutoff = df["date"].max() - pd.DateOffset(months=months)
    df = df[df["date"] >= cutoff].sort_values("date").copy()
    df["week"] = df["date"].dt.to_period("W").astype(str)
    df = df.groupby(["market", "sector", "week"], as_index=False).last()
    df = _date_str(df.sort_values(["market", "sector", "date"]))
    return _round2(
        {
            "as_of": _as_of(df),
            "rows": df[["date", "market", "sector", "index_value"]].to_dict(orient="records"),
        }
    )


@router.get("/valuation")
async def get_valuation(market: str = "KOSPI"):
    """시장 밸류에이션 — 주간 다운샘플 전 기간 + 현재값·역사적 백분위."""
    df = _read("valuation_daily.parquet", filters=[("market", "==", market)])
    if df is None or df.empty:
        return {"market": market, "as_of": None, "rows": [], "current": None}
    df = df.sort_values("date")
    last = df.iloc[-1]
    current = {
        "per": last["per"],
        "pbr": last["pbr"],
        "div": last["div"],
        "pct_rank_per": last["pct_rank_per"],
        "pct_rank_pbr": last["pct_rank_pbr"],
        "n_stocks": last.get("n_stocks"),
        "fundamental_name_coverage_pct": last.get("fundamental_name_coverage_pct"),
        "fundamental_mktcap_coverage_pct": last.get("fundamental_mktcap_coverage_pct"),
        "per_name_coverage_pct": last.get("per_name_coverage_pct"),
        "per_mktcap_coverage_pct": last.get("per_mktcap_coverage_pct"),
        "pbr_name_coverage_pct": last.get("pbr_name_coverage_pct"),
        "pbr_mktcap_coverage_pct": last.get("pbr_mktcap_coverage_pct"),
        "earnings_name_coverage_pct": last.get("earnings_name_coverage_pct"),
        "earnings_mktcap_coverage_pct": last.get("earnings_mktcap_coverage_pct"),
        "non_positive_eps_name_pct": last.get("non_positive_eps_name_pct"),
        "aggregate_earnings_yield_pct": last.get("aggregate_earnings_yield_pct"),
    }
    wk = df.copy()
    wk["week"] = wk["date"].dt.to_period("W").astype(str)
    wk = _date_str(wk.groupby("week", as_index=False).last())
    return _round2(
        {
            "market": market,
            "as_of": _as_of(df),
            "rows": wk[["date", "per", "pbr", "div"]].to_dict(orient="records"),
            "current": current,
            "calculation_version": last.get("calculation_version"),
            "percentile_scope": last.get("percentile_scope"),
        }
    )


@router.get("/signals/record")
async def get_flow_signal_record():
    """화면의 수급 신호가 과거에 어땠나 — flow_signal_record.parquet 한 행의 report_json을 그대로 돌려준다.

    통계·판정·문장은 전부 배치(build_flow_signal_record)가 계산했다. 파일이 없으면 {"as_of": null}.
    """
    df = _read("flow_signal_record.parquet", columns=["report_json"])
    if df is None or df.empty:
        return {"as_of": None}
    return json.loads(df["report_json"].iloc[0])


@router.get("/signals/study")
async def get_signals_study():
    """신호 이벤트 스터디 — 신호×지평선별 전방 초과성과 집계 (signal_study.parquet)."""
    df = signal_stats.load_study()
    if df is None or df.empty:
        return {
            "as_of": None,
            "rows": [],
            "return_basis": None,
            "execution_rule": None,
            "calculation_version": signal_stats.REQUIRED_CALCULATION_VERSION,
            "status": "rebuild_required_or_unavailable",
        }
    cols = [
        "signal_type",
        "horizon",
        "n_events",
        "mean_excess",
        "median_excess",
        "hit_rate",
        "avg_fwd_ret",
    ]
    return _round2(
        {
            "as_of": _as_of(df),
            "rows": df[cols].to_dict(orient="records"),
            "return_basis": df.iloc[-1].get("return_basis"),
            "execution_rule": df.iloc[-1].get("execution_rule"),
            "calculation_version": df.iloc[-1].get("calculation_version"),
        }
    )


@router.get("/spotlight")
async def get_spotlight():
    """오늘의 신호 종목 — 전시장 스캔 (spotlight.parquet의 얇은 리더).

    그룹 순서는 서빙 시점 signal_study의 20일 기준선 대비 중앙값 내림차순 —
    우위가 있는 신호가 먼저 보인다. edge는 그 중앙값이 0보다 큰가(실측 없으면
    null)이고, false인 그룹은 클라이언트가 후보에서 빼 관찰로 내린다. parquet
    부재 시 빈 그룹 (500 금지, attention과 같은 계약). 보유·관심 마킹 실패는
    마킹 없이 진행한다.
    """
    df = _read("spotlight.parquet")
    if df is None or df.empty:
        return {"as_of": None, "groups": []}

    study = signal_stats.load_study()

    holding_ids, watch_ids = set(), set()
    try:
        hd = holdings_store.list_items()
        holding_ids = {int(x) for x in hd["meta_id"]} if not hd.empty else set()
        wl = watchlist_store.list_items()
        watch_ids = {int(x) for x in wl["meta_id"]} if not wl.empty else set()
    except Exception:
        pass

    md = meta_store.meta_df()
    kr = md[md["iso_code"] == "KR"]
    tk2meta = {r.ticker: int(r.meta_id) for r in kr.itertuples()}

    groups = []
    for sig in df["signal_type"].unique():
        sub = df[df["signal_type"] == sig].sort_values("rank")
        items = []
        for r in sub.itertuples():
            mid = tk2meta.get(r.ticker)
            mine = "holding" if mid in holding_ids else "watchlist" if mid in watch_ids else None
            items.append(
                {
                    "ticker": r.ticker,
                    "name": r.name,
                    "market": r.market,
                    "close": r.close,
                    "chg_pct": r.chg_pct,
                    "streak": int(r.streak) if pd.notna(r.streak) else None,
                    "intensity_20d": r.intensity_20d,
                    "ret_20d": r.ret_20d,
                    "hold_days": int(r.hold_days) if pd.notna(r.hold_days) else None,
                    "dist_pct": r.dist_pct,
                    "also_in": json.loads(r.also_in) if isinstance(r.also_in, str) else [],
                    "meta_id": mid,
                    "link": f"/stock/{mid}" if mid is not None else None,
                    "mine": mine,
                }
            )
        stats = signal_stats.edge_stats(study, sig)
        groups.append(
            {
                "signal_type": sig,
                "title": spotlight_mod.GROUP_TITLES.get(sig, sig),
                "evidence": signal_stats.evidence_phrase(sig, 20, df=study),
                "edge": signal_stats.has_edge(stats),
                "stats": stats,
                "_delta": stats["median_delta_pp"] if stats else None,
                "items": items,
            }
        )
    groups.sort(key=lambda g: (g["_delta"] is None, -(g["_delta"] or 0)))
    for g in groups:
        g.pop("_delta")
    return _round2({"as_of": _as_of(df), "groups": groups})


@router.get("/factors")
async def get_factors():
    """팩터 렌즈 — 현재 스냅샷 + 누적지수 이력(최근 ~3년, 주간 다운샘플)."""
    cur = _read("factor_current.parquet")
    hist = _read("factor_returns.parquet")

    if not signal_stats.is_current_artifact(cur) or not signal_stats.is_current_artifact(hist):
        return {
            "as_of": None,
            "current": [],
            "history": [],
            "return_basis": None,
            "execution_rule": None,
            "calculation_version": signal_stats.REQUIRED_CALCULATION_VERSION,
            "status": "rebuild_required_or_unavailable",
        }

    current = []
    if cur is not None and not cur.empty:
        current = cur[["factor", "ret_1d", "ret_1w", "ret_1m", "ret_ytd"]].to_dict(orient="records")

    history, as_of = [], None
    if hist is not None and not hist.empty:
        as_of = _as_of(hist)
        cutoff = hist["date"].max() - pd.DateOffset(years=3)
        h = hist[hist["date"] >= cutoff].copy()
        h["week"] = h["date"].dt.to_period("W").astype(str)
        h = h.groupby(["factor", "week"], as_index=False).last()
        h = _date_str(h.sort_values(["factor", "date"]))
        history = h[["date", "factor", "cum_index"]].to_dict(orient="records")
    if as_of is None and cur is not None and not cur.empty:
        as_of = _as_of(cur)

    return _round2(
        {
            "as_of": as_of,
            "current": current,
            "history": history,
            "return_basis": (
                hist.iloc[-1].get("return_basis") if hist is not None and not hist.empty else None
            ),
            "execution_rule": (
                hist.iloc[-1].get("execution_rule") if hist is not None and not hist.empty else None
            ),
            "calculation_version": (
                hist.iloc[-1].get("calculation_version")
                if hist is not None and not hist.empty
                else None
            ),
        }
    )


@lru_cache(maxsize=1)
def _universe_factor_pct():
    """현재 유동성 유니버스의 팩터별 종목 백분위(0-100) — 최신 거래일 기준.

    반환 (dict[factor -> Series(ticker->percentile)], as_of). 백분위 高 = 팩터 롱 방향
    (고모멘텀/저평가/소형/저변동). build_insights의 팩터 정의와 동일. 프로세스 내 캐시.
    """
    # 빌더가 떨어뜨린 스냅샷이 있으면 그걸 쓴다 — 520일 전종목 로드 회피.
    if storage.exists("insight/factor_pct_ticker.parquet"):
        df = storage.read_parquet("insight/factor_pct_ticker.parquet")
        pct = {f: df.set_index("ticker")[f].dropna() for f in FACTOR_NAMES}
        return pct, str(df["as_of"].iloc[0])

    from qdata import api as qdata_api

    start = (pd.Timestamp.today() - pd.Timedelta(days=520)).strftime("%Y-%m-%d")
    px = qdata_api.load_krx_prices(start=start, columns=["adj_close", "mktcap"])
    P = px.pivot(index="date", columns="ticker", values="adj_close").sort_index()
    M = px.pivot(index="date", columns="ticker", values="mktcap").sort_index()
    try:
        fund = qdata_api.load_krx_fundamental(start=start, columns=["per"])
        PER = (
            fund.pivot(index="date", columns="ticker", values="per")
            .sort_index()
            .reindex(index=P.index, columns=P.columns)
        )
    except FileNotFoundError:
        PER = pd.DataFrame(index=P.index, columns=P.columns, dtype="float64")

    last = P.index[-1]
    returns = P.pct_change(fill_method=None)
    scores = {
        "momentum": (P.shift(21) / P.shift(252) - 1).loc[last],
        "value": (1.0 / PER).where(PER > 0).loc[last],
        "size": (-M).loc[last],
        "lowvol": (-(returns.rolling(60, min_periods=40).std())).loc[last],
    }
    liquid = M.loc[last] >= MKTCAP_FLOOR
    pct = {f: (scores[f].where(liquid).rank(pct=True) * 100).dropna() for f in FACTOR_NAMES}
    return pct, pd.Timestamp(last).strftime("%Y-%m-%d")


class FactorExposureRequest(BaseModel):
    meta_id: List[int] = Field(..., min_length=1, max_length=50)


@router.post("/factor-exposure")
async def post_factor_exposure(req: FactorExposureRequest):
    """주어진 종목(KR)의 팩터 노출 — 현재 유니버스 내 백분위 평균(0-100) + 편향 요약.

    US 종목은 스킵(KR 팩터 유니버스). 전부 스킵되면 note로 알린다.
    """
    mapping = meta_store.resolve(meta_ids=req.meta_id)
    kr = mapping[mapping["iso_code"] == "KR"]
    n_us = len(mapping) - len(kr)
    if kr.empty:
        return {"as_of": None, "exposures": [], "tilt": "", "note": "KR 종목 없음 — 전부 스킵됨"}

    pct, as_of = _universe_factor_pct()
    tickers = kr["ticker"].tolist()
    exposures, strengths = [], []
    for f in FACTOR_NAMES:
        vals = pct[f].reindex(tickers).dropna()
        p = float(vals.mean()) if not vals.empty else None
        exposures.append({"factor": f, "percentile": p})
        if p is not None:
            strengths.append((f, p))

    # tilt: 50에서 가장 먼 1-2 팩터를 방향 라벨로 (유의미한 편향만)
    strengths.sort(key=lambda fp: abs(fp[1] - 50), reverse=True)
    labels = [
        (TILT_LABELS[f][0] if p >= 50 else TILT_LABELS[f][1])
        for f, p in strengths[:2]
        if abs(p - 50) >= 5
    ]
    tilt = "·".join(labels) + " 편향" if labels else "뚜렷한 편향 없음"

    resp = {"as_of": as_of, "exposures": exposures, "tilt": tilt}
    if n_us:
        resp["note"] = f"US {n_us}개 종목 스킵됨 (KR만 계산)"
    return _round2(resp)


@router.get("/index")
async def get_index(days: int = 365):
    """KOSPI/KOSDAQ 지수 종가 — 앱 데이터가 아닌 qdata 레이크 직접 읽기."""
    start = (pd.Timestamp.today() - pd.Timedelta(days=days)).strftime("%Y-%m-%d")
    try:
        from qdata import api as qdata_api

        idx = qdata_api.load_krx_index(start=start)
    except (FileNotFoundError, ImportError):
        return {"rows": []}
    idx = _date_str(idx)
    return _round2({"rows": idx[["date", "index", "close"]].to_dict(orient="records")})
