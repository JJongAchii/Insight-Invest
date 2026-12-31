#!/usr/bin/env python
"""로컬 일일 파이프라인용 인사이트 사전계산 빌더.

Lambda가 아닌 로컬에서 실행한다 — qdata 레이크(QDATA_LAKE)를 읽어
APP_DATA(기본 s3://insight-invest-datalake/app) 아래 parquet로 결과를 쓴다.
krx_flows 전체 로드(수백 MB)는 로컬에서만 허용 — Lambda에서는 절대 금지.

빌더:
- asset_master: qdata KRX·ETF·Massive 참조축 → 앱 단일 종목 마스터.
- regime_asset_perf: 매크로 4국면 × 자산 월간수익 기술통계 (P3) + 자산마다 '아무 달' 기준선(phase="ALL").
- regime_base_rates: 조건부 기준률 — 코스피·S&P 500 오늘 상태 네 가지마다 과거 같은 상태였던 날의 1·3·6·12개월 뒤
  수익률을 아무 날과 견준 보고서 한 행(report_json, 계산: module/base_rates.py). 앱 화면만 읽는다.
- flows_summary: 시장(KOSPI/KOSDAQ/ALL) × 투자자별 일별 수급 합계 (전 기간).
- flows_top: 1d/5d/21d 창 × frgn/inst 순매수·순매도 상위 30.
- flows_by_ticker: 최근 3년 종목별 수급 피벗 — ticker 정렬 + row_group_size
  분할로 Lambda의 per-ticker 필터가 로우그룹 프루닝되게 한다.
- breadth_daily: 시장폭 (등락 종목수·52주 신고/신저·상하한·MA20 상회 비율, 스팩 제외).
- flows_signals: 종목×투자자 최신 스냅샷 — 연속 순매수/도 일수, 20일 강도,
  수급-가격 다이버전스 (스팩 제외).
- flows_brief: 투자자(외국인·기관·개인) × 시장 6행 수급 브리프 — 국면·지속 분포·정규화
  백분위·업종·연속 종목 수·종목 표·규칙 문장 (계산: module/flows_brief.py).
- etf_flows: 국내 ETF 주간 자금흐름 한 행 — 좌수 × NAV로 잰 설정·환매를 자산군·레버리지 묶음별로
  합하고, 백분위·연속·청산 진행도·만기 목록·규칙 문장을 낸다 (계산: module/etf_flows.py).
- index_position: 지수·업종 장기 위치 한 행 — KRX 지수마다 발표일에서 자른 10년 창 안 위치·평균·중앙값·
  1년 전 대비·고점 대비·52주 범위·월말 추세와 묶음별 결론 문장을 낸다 (계산: module/index_position.py).
- sector_earnings: 업종 주가 변화를 이익과 PER로 나눈 한 행 — KRX 지수 PER(최근 네 분기 이익 기준)로 3개월·1년·3년을
  나누고 이익과 주가가 엇갈린 업종을 문장으로 낸다 (계산: module/sector_earnings.py).
- stock_position: 종목 위치 카드·종목 수급 열 — 기준일에 시세가 있는 종목마다 한 행. 보통주의 주가(수정주가)·
  PER·PBR 10년 중 위치와 결론 문장, 모든 종목의 투자자별 1·5·20일 순매수·시총 대비·연속(flows_by_ticker에서)을
  낸다. 티커 순 64행 로우그룹이라 API가 한 종목만 읽는다 (계산: module/stock_position.py).
- spotlight: 오늘의 신호 종목 — 전시장 스캔 그룹 3종(신고가 유지·외인 연속매수
  10일+·매집형) × 상한 5. 웹 홈 레인·텔레그램 신호 섹션 공용.
- sector_index: 시장×업종 일별 시총가중 지수 (2016~, 시작 100 체인).
- sector_perf: 업종별 최신 성과 스냅샷 (1d/1w/1m/3m/YTD + 시총 비중).
- stock_disclosures: 종목별 DART 공시 목록 — 최근 1년 접수 공시의 제목, 종목마다 한 행. 지분공시는 최근 20건과 건수만
  싣는다 (계산: module/stock_disclosures.py, 원천: qdata dart_disclosures).
- value_chain: 반도체·2차전지·조선·방산 가치사슬 한 행 — 분류표(server/data/value_chains/v1.json) 종목을 체인·단계로
  묶어 1일·1주·1개월 시총가중·동일가중 수익률, 상승 비율, 외국인·기관 5일 순매수, 기여도와 규칙 문장을 낸다
  (계산: module/value_chain.py). 분류표가 없으면 실패한다.
- valuation_daily: 시장별 밸류에이션 집계 (시총가중 조화 PER·PBR, 배당수익률)
  — krx_fundamental 미수집 시 스킵.
- flow_signal_record: 화면의 수급 신호(연속·강도·엇갈림·금액) × 사는 쪽·파는 쪽 × 외국인·기관의 과거 성적 한 행 —
  비용을 빼고, 달력 분기를 묶어 다시 뽑은 95% 구간으로 판정한다 (계산: module/flow_signal_record.py).
- signal_study: 신호 13종 × 지평선 3개 전방 초과성과. 벤치마크는 유동성 유니버스
  동일가중 횡단면 평균이고, 조건 없는 baseline 행이 비교 기준으로 함께 들어간다.
- track_strategies: 저장된 전략의 실전(저장 후) NAV 추적 (P7)
  → {APP_DATA}/portfolio/live_nav.parquet [port_id, trade_date, value, as_of].
  같은 book(드리프트 보유 비중)을 함수 내부에서 직접
  {APP_DATA}/portfolio/live_weights.parquet [port_id, trade_date, ticker, weight,
  as_of]로도 기록한다.
- rebal_signals: active 전략의 리밸 전일 신호 — 다음 거래일이 새 주기면 목표 비중
  → {APP_DATA}/portfolio/rebal_signals.parquet.
- earnings_events: 주요 US 기업 50개 + 내 종목의 Finnhub 일정·실적 누적 이력.
- external_events: FRED·Federal Reserve 공식 일정과 추적 종목의 Finnhub/Massive
  Earnings·DART·SEC 실제 공시. 공급원별 실패는 상태표에 기록하고 마지막 정상
  행만 보존한다.
- regime_lab: 국면 모델 랩 한 회차(증분·재구축·skip). `--only regime_lab`으로 고를 때만 돈다 —
  --only 없는 기본 전체 실행에서는 빠진다. 증분은 오늘 날짜의 덧붙이기 전용 원장을 쓰고 APP_DATA
  기본값은 운영 S3이기 때문이다.

모든 테이블에 as_of(마지막 거래일 "YYYY-MM-DD") 컬럼 포함.

사용:
    APP_DATA=... QDATA_LAKE=... python scripts/build_insights.py
    ... python scripts/build_insights.py --only us_prices --require us_prices
    ... python scripts/build_insights.py --exclude us_prices
    ... python scripts/build_insights.py --only regime_lab --regime-mode incremental
"""

import argparse
import json
import os
import socket
import subprocess
import sys
import time
import traceback
import warnings
from datetime import timedelta

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "server"))

from datastore import (  # noqa: E402
    fx,
    holdings,
    meta,
    portfolio,
    portfolio_ledger,
    prices,
    storage,
    watchlist,
)
from module import (  # noqa: E402
    asset_master,
    base_rates,
    earnings,
    etf_flows,
    external_events,
    flow_signal_record,
    flows_brief,
    index_position,
    kr_universe,
    macro_event_results,
    regime,
    sector_earnings,
    spotlight,
    stock_disclosures,
    stock_position,
    value_chain,
)
from module.backtest import Backtest  # noqa: E402
from module.util import backtest_result  # noqa: E402
from qdata import api as qdata_api  # noqa: E402
from qdata import settings as qdata_settings  # noqa: E402

ETF_TICKERS = ["SPY", "QQQ", "TLT", "GLD", "DBC"]
WINDOWS = {"1d": 1, "1w": 5, "1m": 21}  # 거래일 수
MKTCAP_FLOOR = 1e10  # 시총 100억 미만 제외 (signals 노이즈 컷)

_cache: dict = {}


# ---------------------------------------------------------------- 공용 로더 (1회 로드 캐시)


def _flows() -> pd.DataFrame:
    """krx_flows 전체 (long). 로컬 전용 — 374MB 파일 통째 로드."""
    if "flows" not in _cache:
        _cache["flows"] = qdata_api.load_krx_flows()
    return _cache["flows"]


def _trade_dates() -> np.ndarray:
    """수급 기준 거래일 오름차순."""
    if "dates" not in _cache:
        _cache["dates"] = np.sort(_flows()["date"].unique())
    return _cache["dates"]


def _as_of() -> str:
    return pd.Timestamp(_trade_dates()[-1]).strftime("%Y-%m-%d")


def _latest_price_snapshot() -> pd.DataFrame:
    """마지막 거래일 종목 스냅샷 [market, close, chg_pct, mktcap] (index=ticker)."""
    if "snap" not in _cache:
        start = (pd.Timestamp.today() - pd.DateOffset(days=14)).strftime("%Y-%m-%d")
        px = qdata_api.load_krx_prices(
            start=start, columns=["market", "close", "chg_pct", "mktcap"]
        )
        last = px["date"].max()
        _cache["snap"] = px[px["date"] == last].set_index("ticker")[
            ["market", "close", "chg_pct", "mktcap"]
        ]
    return _cache["snap"]


def _name_map() -> dict:
    """최신 섹터 스냅샷 기준 ticker → 종목명."""
    if "names" not in _cache:
        sec = qdata_api.load_krx_sector()
        latest = sec[sec["date"] == sec["date"].max()]
        _cache["names"] = latest.set_index("ticker")["name"].to_dict()
    return _cache["names"]


# ---------------------------------------------------------------- 빌더


def build_asset_master() -> pd.DataFrame:
    """qdata만으로 KR 주식·KR ETF·US 주식/ETF 통합 마스터를 발행한다.

    asset_id_registry는 기존 관심종목·보유종목·저장 전략의 숫자 참조를 보존하는
    앱 내부 레지스트리다. 최초 전환 때 명시적으로 만들어야 하며, 과거 meta 덤프를
    자동 폴백으로 읽는 경로는 두지 않는다.
    """
    if not storage.exists("asset_id_registry.parquet"):
        raise FileNotFoundError(
            "asset_id_registry.parquet 없음 — 자산 ID 전환 레지스트리를 먼저 발행해야 한다"
        )

    kr = qdata_api.load_krx_stock_master()

    etf_start = (pd.Timestamp.today() - pd.Timedelta(days=31)).strftime("%Y-%m-%d")
    kr_etf = qdata_api.load_krx_etf_meta(start=etf_start)
    kr_etf_prices = qdata_api.load_krx_etf_prices(start=etf_start)

    us_tickers = qdata_api.load_us_tickers(active=True)
    try:
        us_details = qdata_api.load_us_ticker_details(
            tickers=sorted(us_tickers["ticker"].dropna().astype(str).unique())
        )
    except FileNotFoundError:
        us_details = pd.DataFrame()
    try:
        us_price_start = (pd.Timestamp.today() - pd.Timedelta(days=14)).strftime("%Y-%m-%d")
        us_prices = qdata_api.load_us_prices(start=us_price_start, columns=["close"])
    except FileNotFoundError:
        us_prices = pd.DataFrame()

    source = asset_master.compose_source_master(
        asset_master.kr_stock_rows(kr),
        asset_master.kr_etf_rows(kr_etf, kr_etf_prices),
        asset_master.us_rows(us_tickers, us_details, us_prices),
    )
    registry = storage.read_parquet("asset_id_registry.parquet")
    now = pd.Timestamp.now(tz="Asia/Seoul").isoformat()
    master, updated_registry, added = asset_master.reconcile_registry(source, registry, now)

    # KRX 현행 마스터와 앱 KR 주식의 조인 카디널리티는 정확히 같아야 한다.
    kr_master = master[master["iso_code"].eq("KR")]
    asset_master.assert_ticker_coverage(kr_master, "qdata_krx_stock_master", kr["ticker"])
    storage.write_parquet(updated_registry, "asset_id_registry.parquet")
    print(
        f"[asset_master] {len(master):,}종목, 신규 ID {added:,}, KR 주식 {len(kr):,}종목 100% 매칭"
    )
    return master


US_PRICE_FLOOR = "2008-01-02"  # 스펙 D4 — 배당 축 신뢰 구간 (ETF 분배금 2007 중반부터)


def build_us_prices():
    """US 가격 앱 추출 (P0) — massive 미러에서 meta US 티커의 총수익 계열 재생성.

    스펙 docs/superpowers/specs/2026-08-04-us-price-source-unification-design.md §3.
    미러 읽기 실패 시 None 반환 → 기존 us_prices.parquet 유지 (경고만 — 하류 빌더는
    어제 데이터로 진행). 연속성 가드 제외·배당락 소실은 반드시 경고 로그로 남긴다.

    전환 게이트: US_PRICES_CUTOVER=1 이 없으면 스킵(None) — 야간 배치가 git pull
    직후 바로 실행되므로, 머지만으로 오늘 밤 프로덕션 파일이 바뀌지 않게 막는다.
    가드 캘리브레이션·전수 스캔 검토·--app-file 대조를 사람이 통과시킨 뒤 EC2 환경에
    플래그를 심어 활성화한다.
    """
    if os.environ.get("US_PRICES_CUTOVER") != "1":
        print(
            "[skip] us_prices (전환 게이트 미통과 — EC2 에 US_PRICES_CUTOVER=1 설정 시 활성화)",
            file=sys.stderr,
        )
        return None

    from module import us_prices as uspx

    try:
        m = meta.meta_df()
        us = m[m["iso_code"] == "US"][["meta_id", "ticker"]].drop_duplicates("ticker")
        finals = set(us["ticker"])
        seg_src = {s for segs in uspx.TICKER_SEGMENTS.values() for s, _, _ in segs}

        # 실체 경계 (스펙 D6) — 벤더 개명 체인·상장일로 티커 재사용 실체의 행을 절단.
        # 로더·데이터가 없으면(구버전 qdata·미러 미발행) 절단 없이 진행하되 경고한다.
        windows = None
        if hasattr(qdata_api, "load_us_ticker_events") and hasattr(
            qdata_api, "load_us_ticker_details"
        ):
            try:
                ev = qdata_api.load_us_ticker_events(tickers=sorted(finals))
                dts = qdata_api.load_us_ticker_details(tickers=sorted(finals))
                windows = uspx.entity_windows(ev, dts, finals)
                windows, conflicted = uspx.drop_conflicting_windows(windows)
                if conflicted:
                    print(
                        f"[warn] us_prices: 실체 창 충돌 {len(conflicted)}종목 (클래스 분화 "
                        f"체인 겹침 — 무절단 폴백): {sorted(conflicted)[:10]}",
                        file=sys.stderr,
                    )
            except FileNotFoundError:
                print(
                    "[warn] us_prices: ticker events/details 미러 없음 — 실체 경계 절단 생략",
                    file=sys.stderr,
                )
        else:
            print(
                "[warn] us_prices: qdata 에 events/details 로더 없음 (구버전) — 실체 경계 절단 생략",
                file=sys.stderr,
            )
        verified_identities = (
            set(windows["final"]) if windows is not None and len(windows) else set()
        )
        chain_src = set(windows["src"]) - finals if windows is not None and len(windows) else set()
        want = sorted(finals | seg_src | chain_src)

        frames = []
        for y in range(int(US_PRICE_FLOOR[:4]), pd.Timestamp.today().year + 1):
            chunk = qdata_api.load_us_prices(
                start=max(f"{y}-01-01", US_PRICE_FLOOR),
                end=f"{y}-12-31",
                tickers=want,
                columns=["close", "adj_close"],
            )
            if not chunk.empty:
                frames.append(chunk)
        px = pd.concat(frames, ignore_index=True)
        px["date"] = pd.to_datetime(px["date"])
        div = qdata_api.load_us_dividends(start=US_PRICE_FLOOR, tickers=want)
        div["ex_date"] = pd.to_datetime(div["ex_date"])
        amb = uspx.ambiguous_srcs(windows, finals)
        if amb:
            print(
                f"[warn] us_prices: 티커 재사용 충돌 의심 {len(amb)}종목 (자기 창 없이 "
                f"타 체인 소스로 등장 — 미청구 행 보존): {sorted(amb)[:10]}",
                file=sys.stderr,
            )
        px, div = uspx.apply_entity_windows(px, div, windows, keep_unclaimed=amb)
        px, div = uspx.stitch_segments(px, div, uspx.TICKER_SEGMENTS)
    except Exception:
        print("[warn] us_prices: 미러 읽기 실패 — 기존 파일 유지", file=sys.stderr)
        traceback.print_exc()
        return None

    stale_days = (pd.Timestamp.today().normalize() - px["date"].max()).days
    if stale_days > 4:
        print(
            f"[warn] us_prices: 미러 최종일 {px['date'].max().date()} ({stale_days}일 경과) — "
            "리밸 신호는 is_new_period 가 자연 스킵",
            file=sys.stderr,
        )
    max_age = os.environ.get("US_PRICES_MAX_AGE_DAYS")
    if max_age is not None and stale_days > int(max_age):
        print(
            f"[error] us_prices: 필수 신선도 {max_age}일 초과 — 기존 앱 파일 유지",
            file=sys.stderr,
        )
        return None

    out, truncated, soft_warned, lost_div = [], [], [], 0.0
    for tk, g in px.groupby("ticker", sort=False):
        g = g.sort_values("date").set_index("date")
        identity_verified = tk in verified_identities
        issues = uspx.continuity_issues(g, allow_large_jumps=identity_verified)
        cutoff = None
        if issues:
            cutoff = uspx.continuity_cutoff(g, allow_large_jumps=identity_verified)
            if cutoff is None:
                raise RuntimeError(f"{tk}: 연속성 사유가 있지만 절단 기준일이 없습니다")
            original_start = g.index.min()
            g = g.loc[g.index >= cutoff]
            truncated.append(
                f"{tk}({original_start.date()}→{cutoff.date()}; {'; '.join(issues[:2])})"
            )
        warns = uspx.continuity_warnings(g, include_large=identity_verified)
        if warns:
            verified = "검증된 실체; " if identity_verified else ""
            soft_warned.append(f"{tk}({verified}{warns[0]})")
        dv = div[div["ticker"] == tk]
        if cutoff is not None:
            dv = dv[dv["ex_date"] >= cutoff]
        lost_div += float(dv.loc[~dv["ex_date"].isin(g.index), "cash_amount"].sum())
        res = uspx.compose_total_return(g, dv)
        # 절대 가격·가격 알림·평가손익은 raw close, 성과는 adj_close/TR을 쓴다.
        # 위험·상관은 배당 계약을 섞지 않도록 split_adj_close(분할만 조정)를 쓴다.
        # 세 계열을 같은 앱 파일에 보존하되 소비자가 목적에 맞는 열을 선택한다.
        res["close"] = g["close"].astype("float64")
        res["split_adj_close"] = g["adj_close"].astype("float64")
        res = res.reset_index().rename(columns={"date": "trade_date"})
        res["ticker"] = tk
        out.append(res)

    if truncated:
        print(
            f"[warn] us_prices: 연속성 가드 절단 {len(truncated)}종목 — {truncated[:20]}",
            file=sys.stderr,
        )
    if soft_warned:
        print(
            f"[warn] us_prices: 가격 점프 경고(검증된 실체는 100% 초과 포함) {len(soft_warned)}종목 — "
            f"제외 아님, 표본: {soft_warned[:10]}",
            file=sys.stderr,
        )
    if lost_div:
        print(f"[warn] us_prices: 비거래일 배당락 소실 합계 ${lost_div:.2f}", file=sys.stderr)
    if not out:
        print("[warn] us_prices: 합성 결과 0종목 — 기존 파일 유지", file=sys.stderr)
        return None

    df = pd.concat(out, ignore_index=True).merge(us, on="ticker", how="inner")
    missing = sorted(set(us["ticker"]) - set(df["ticker"]))
    if missing:
        print(
            f"[warn] us_prices: meta 등록 but 미수록 {len(missing)}종목 "
            "(플로어 이전 상폐·미러 부재)",
            file=sys.stderr,
        )
    df = df[
        [
            "meta_id",
            "trade_date",
            "ticker",
            "close",
            "split_adj_close",
            "adj_close",
            "gross_return",
        ]
    ]
    # 서빙 필터 키(meta_id) 정렬 — 로우그룹 프루닝 유지 (flows_by_ticker 관례와 동일).
    # server/datastore/prices.py._us_prices 는 ("meta_id","in",...) 필터로 읽는다 —
    # ticker 정렬로 쓰면 로우그룹당 meta_id 폭이 넓어져 프루닝이 무력화된다.
    df = df.sort_values(["meta_id", "trade_date"]).reset_index(drop=True)
    # 이 파일의 관측시점은 US 패널 자체의 최종 완결 세션이다. KR 수급 최종일을
    # 재사용하면 미국 가격이 멈춰도 신선해 보이는 잘못된 상태표시가 된다.
    df["as_of"] = pd.Timestamp(df["trade_date"].max()).strftime("%Y-%m-%d")
    return df


def _last_complete_month(days, region: str) -> pd.Period:
    """관측일의 마지막 완결 달. 마지막 관측이 그 달 마지막 거래 세션(지역 거래소) 전이면 그 달은 진행 중이라 전달이다
    — 국면 모델의 month_end_closes와 같은 규칙(달력이 그 해를 모르면 진행 중으로 본다)."""
    from module.regimes.pit.calendar import last_session_of_month

    last = pd.Timestamp(pd.DatetimeIndex(days).max())
    month = last.to_period("M")
    session = last_session_of_month(region, month)
    return month if session is not None and last >= session else month - 1


def _monthly_returns() -> pd.DataFrame:
    """자산별 월간 수익률(%) — 월말 종가 기준, 인덱스는 월간 Period.

    완결 달만 싣는다 — 미국 ETF(XNYS)와 KOSPI(XKRX)가 모두 그 달 마지막 거래 세션 종가까지 있는 달이다. 진행 중인
    달의 수익은 월간 수익이 아니고, 표의 as_of 하나가 모든 행에 맞아야 한다."""
    px = prices.us_adj_close_wide(ETF_TICKERS)
    rets = px.resample("ME").last().pct_change() * 100

    idx = qdata_api.load_krx_index()
    kospi = idx[idx["index"] == "KOSPI"].set_index("date")["close"].sort_index()
    rets["KOSPI"] = kospi.resample("ME").last().pct_change() * 100

    rets.index = pd.PeriodIndex(rets.index, freq="M")
    complete = min(_last_complete_month(px.index, "US"), _last_complete_month(kospi.index, "KR"))
    return rets[rets.index <= complete]


REGIME_BASELINE = "ALL"  # 국면과 무관한 '아무 달' 기준선 행의 phase 값 — API는 phases가 아니라 baseline으로 낸다


def _phase_perf_row(phase: str, ticker: str, ret: pd.Series) -> dict:
    mean_pct = ret.mean()
    return {
        "phase": phase,
        "ticker": ticker,
        "mean_monthly_ret": mean_pct,
        "ann_ret": ((1 + mean_pct / 100) ** 12 - 1) * 100,
        "hit_rate": (ret > 0).mean() * 100,
        "n_months": int(len(ret)),
    }


def build_regime_asset_perf() -> pd.DataFrame:
    """국면 × 자산 월수익 통계와 자산마다 phase="ALL" 기준선 행(국면 라벨이 붙은 같은 달 전체).

    기준선은 같은 long 프레임에서 센다 — 국면 행과 비교 대상 달이 같다(라벨 없는 달은 양쪽에서 모두 빠진다)."""
    phases = regime.phase_history()["phase"]
    rets = _monthly_returns()

    long = rets.stack().rename("ret").reset_index()
    long.columns = ["month", "ticker", "ret"]
    # 라벨 M은 M월 중순에야 알려진다 — 월 r의 수익은 r월 초에 알려져 있던 r-1 라벨에 귀속한다.
    known_next_month = pd.Series(phases.values, index=phases.index + 1)
    long["phase"] = long["month"].map(known_next_month)
    long = long.dropna(subset=["phase", "ret"])

    rows = [
        _phase_perf_row(phase, ticker, g["ret"])
        for (phase, ticker), g in long.groupby(["phase", "ticker"])
    ]
    rows += [_phase_perf_row(REGIME_BASELINE, ticker, g["ret"]) for ticker, g in long.groupby("ticker")]
    df = pd.DataFrame(rows).sort_values(["phase", "ticker"]).reset_index(drop=True)
    # 관측시점 = 귀속된 마지막 수익 달의 말일 (빌드일이 아니다).
    df["as_of"] = long["month"].max().to_timestamp(how="end").strftime("%Y-%m-%d")
    return df


def _kospi_close() -> pd.Series:
    """코스피(KRX 1001) 일별 종가 — 국면 모델 랩 pit/loaders.py와 같은 호출이다(마스터 launch_date 이전은 자른다)."""
    px = qdata_api.load_krx_index_prices(codes=["1001"])
    close = px.set_index(pd.to_datetime(px["date"]))["close"].sort_index().dropna()
    master = qdata_api.load_krx_index_master()
    launch = pd.to_datetime(
        master.loc[master["index_code"] == "1001", "launch_date"], errors="coerce"
    ).dropna()
    if not launch.empty:
        close = close[close.index >= launch.min()]
    if close.empty:
        raise RuntimeError("코스피(1001) 종가가 없다")
    return close


def _spx_close() -> pd.Series:
    """S&P 500(^GSPC) 일별 종가 — 국면 모델 랩과 같은 호출. 1927년부터 자르지 않는다(고른 기간이라는 의심을 피함)."""
    wide = qdata_api.load_prices(["^GSPC"], fields=("adj_close",))
    close = wide["adj_close"]["^GSPC"].dropna().sort_index()
    if close.empty:
        raise RuntimeError("S&P 500(^GSPC) 종가가 없다")
    return close


def build_regime_base_rates() -> pd.DataFrame:
    """조건부 기준률 한 행 — as_of(두 시장 기준일 중 늦은 날)·calculation_version·report_json (계산: module/base_rates.py).

    읽기만 한다. 코스피에 빠진 거래일은 같은 원천(krx_index_prices)의 다른 지수 코드 날짜 합집합과 견줘 찾고, 그날은
    건너뛴 채 계산한 뒤 커버리지에 적는다. 결과는 앱 화면만 읽는다 — 브리핑·외부로 내보내지 않는다(ADR-0042).
    """
    kospi = _kospi_close()
    every_index = qdata_api.load_krx_index_prices(start=kospi.index.min().strftime("%Y-%m-%d"))
    missing = base_rates.missing_trading_days(kospi.index, every_index["date"].unique())
    del every_index
    report = base_rates.build_report(kospi, _spx_close(), missing)

    def line(summary: dict) -> str:
        counts = base_rates.verdict_counts(summary)
        today = " · ".join(state["title"] or f"{state['name']} 판정 못함" for state in summary["states"])
        verdicts = " ".join(f"{base_rates.VERDICT_WORDS[k]} {v}" for k, v in counts.items())
        return f"{summary['name']} {summary['as_of']} [{today}] {verdicts}"

    markets = report["markets"]
    print(
        f"[regime_base_rates] {line(markets['kr'])} | {line(markets['us'])} | "
        f"코스피 빠진 거래일 {len(missing)}일{' (' + ', '.join(missing) + ')' if missing else ''}"
    )
    return pd.DataFrame(
        [
            {
                "as_of": report["as_of"],
                "calculation_version": base_rates.CALCULATION_VERSION,
                "report_json": json.dumps(report, ensure_ascii=False, allow_nan=False),
            }
        ]
    )


def build_flows_summary() -> pd.DataFrame:
    """시장 × 투자자별 일별 수급 합계 (전 기간) + market="ALL" 합산 행."""
    flows = _flows()
    cols = ["buy_value", "sell_value", "net_value"]
    per_mkt = flows.groupby(["date", "market", "investor"], as_index=False)[cols].sum()
    all_mkt = flows.groupby(["date", "investor"], as_index=False)[cols].sum()
    all_mkt["market"] = "ALL"
    df = pd.concat([per_mkt, all_mkt], ignore_index=True)
    df = (
        df[["date", "market", "investor", *cols]]
        .sort_values(["date", "market", "investor"])
        .reset_index(drop=True)
    )
    df["as_of"] = _as_of()
    return df


def build_flows_top() -> pd.DataFrame:
    """창(1d/1w/1m) × 투자자(frgn/inst) 순매수 상위 30(rank 1..30) · 순매도 상위 30(rank -1..-30)."""
    flows = _flows()
    dates = _trade_dates()
    snap = _latest_price_snapshot()
    names = _name_map()

    frames = []
    max_win = max(WINDOWS.values())
    recent = flows[(flows["date"] >= dates[-max_win]) & (flows["investor"].isin(["frgn", "inst"]))]
    for wname, n in WINDOWS.items():
        sub = recent[recent["date"] >= dates[-n]]
        agg = sub.groupby(["investor", "ticker", "market"], as_index=False)[
            ["net_value", "net_volume"]
        ].sum()
        for inv in ("frgn", "inst"):
            a = agg[agg["investor"] == inv]
            top = a.nlargest(30, "net_value").copy()
            top["rank"] = range(1, len(top) + 1)
            bot = a.nsmallest(30, "net_value").copy()
            bot["rank"] = range(-1, -len(bot) - 1, -1)
            part = pd.concat([top, bot], ignore_index=True)
            part["window"] = wname
            frames.append(part)

    df = pd.concat(frames, ignore_index=True)
    df["name"] = df["ticker"].map(names).fillna(df["ticker"])
    df = df.join(snap[["close", "chg_pct", "mktcap"]], on="ticker")
    df = df[
        [
            "window",
            "investor",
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
    ].reset_index(drop=True)
    df["as_of"] = _as_of()
    return df


def build_flows_by_ticker() -> pd.DataFrame:
    """최근 3년 종목별 수급 피벗 [ticker, date, frgn_net, inst_net, indiv_net].

    ticker→date 정렬 후 row_group_size=100_000으로 쓰기 —
    Lambda의 filters=[("ticker","==",…)] 읽기가 로우그룹 통계로 프루닝된다.
    """
    flows = _flows()
    cutoff = pd.Timestamp(_trade_dates()[-1]) - pd.DateOffset(years=3)
    sub = flows.loc[flows["date"] >= cutoff, ["date", "ticker", "investor", "net_value"]]
    wide = sub.pivot(index=["ticker", "date"], columns="investor", values="net_value")
    wide = wide.rename(
        columns={"frgn": "frgn_net", "inst": "inst_net", "indiv": "indiv_net"}
    ).reset_index()
    df = (
        wide[["ticker", "date", "frgn_net", "inst_net", "indiv_net"]]
        .sort_values(["ticker", "date"])
        .reset_index(drop=True)
    )
    df.columns.name = None
    df["as_of"] = _as_of()
    return df


def build_breadth_daily() -> pd.DataFrame:
    """시장폭 일별 지표 — 2016년부터 계산(252d 워밍업), 2017년부터 출력.

    스팩은 그날 이름 기준으로 모든 종목 수에서 뺀다 — 공모가 부근에 묶여 52주 신고가
    수를 부풀린다. 거래대금 합계(total_value)는 시장 전체라 스팩도 더한다.
    """
    px = qdata_api.load_krx_prices(
        start="2016-01-01", columns=["market", "close", "chg_pct", "value"]
    )
    close_w = px.pivot(index="date", columns="ticker", values="close").sort_index()
    # 업종표는 매월 첫 거래일 스냅샷이라 가격과 같은 날부터 읽어도 첫 거래일이 덮인다.
    # 롤링 패널보다 먼저 만들어 피벗·채우기의 임시 float 패널이 겹치지 않게 한다.
    spac = kr_universe.spac_panel(
        qdata_api.load_krx_sector(start="2016-01-01")[["date", "ticker", "name"]],
        close_w.index,
        close_w.columns,
    )
    roll_max = close_w.rolling(252, min_periods=252).max()
    roll_min = close_w.rolling(252, min_periods=252).min()
    ma20 = close_w.rolling(20, min_periods=20).mean()

    def _stack(mask: pd.DataFrame, name: str) -> pd.Series:
        s = mask.stack()
        s.name = name
        return s

    flags = pd.concat(
        [
            _stack(close_w == roll_max, "new_high_52w"),
            _stack(close_w == roll_min, "new_low_52w"),
            _stack(close_w > ma20, "above_ma20"),
            _stack(ma20.notna() & close_w.notna(), "ma20_valid"),
            _stack(spac, "is_spac"),
        ],
        axis=1,
    )
    long = px.join(flags, on=["date", "ticker"])
    long["advances"] = long["chg_pct"] > 0
    long["declines"] = long["chg_pct"] < 0
    long["unchanged"] = long["chg_pct"] == 0
    long["limit_up"] = long["chg_pct"] >= 29.5
    long["limit_down"] = long["chg_pct"] <= -29.5
    counted = [
        "advances",
        "declines",
        "unchanged",
        "new_high_52w",
        "new_low_52w",
        "limit_up",
        "limit_down",
        "above_ma20",
        "ma20_valid",
    ]
    # 스팩 종목-일은 어떤 수에도 넣지 않는다 (거래대금 합계에는 남는다)
    long.loc[long["is_spac"].eq(True), counted] = False

    g = long.groupby(["date", "market"])
    df = g[counted].sum()
    df["total_value"] = g["value"].sum()
    df["pct_above_ma20"] = np.where(
        df["ma20_valid"] > 0, df["above_ma20"] / df["ma20_valid"] * 100, np.nan
    )
    df = df.reset_index()
    df = df[df["date"] >= "2017-01-01"]
    count_cols = [
        "advances",
        "declines",
        "unchanged",
        "new_high_52w",
        "new_low_52w",
        "limit_up",
        "limit_down",
    ]
    df[count_cols] = df[count_cols].astype(int)
    df = (
        df[["date", "market", *count_cols, "pct_above_ma20", "total_value"]]
        .sort_values(["date", "market"])
        .reset_index(drop=True)
    )
    df["as_of"] = pd.Timestamp(px["date"].max()).strftime("%Y-%m-%d")
    return df


def build_flows_signals() -> pd.DataFrame:
    """종목 × 투자자(frgn/inst) 최신 수급 신호 스냅샷.

    streak: 마지막 거래일과 같은 부호의 연속 일수 (+매수 연속 / -매도 연속).
    intensity_20d: 20일 순매수 합 / 시총 (%). ret_20d: adj_close 20거래일 수익률(%).
    divergence: 가격↓+수급↑ = "bull", 가격↑+수급↓ = "bear".
    amount: 5일 순매수(net_5d)가 30억 원과 시총 0.2% 중 큰 값을 넘으면 "buy", 순매도가 넘으면 "sell".
    """
    flows = _flows()
    dates = _trade_dates()
    snap = _latest_price_snapshot()
    names = _name_map()

    # streak 탐색 창 — 260거래일이면 실무적으로 충분 (그 이상 연속은 260으로 포화)
    sub = flows[(flows["date"] >= dates[-260]) & (flows["investor"].isin(["frgn", "inst"]))]

    # 20거래일 가격수익률 (adj_close)
    adj = qdata_api.load_krx_prices(
        start=pd.Timestamp(dates[-30]).strftime("%Y-%m-%d"), columns=["adj_close"]
    )
    adates = np.sort(adj["date"].unique())
    a_now = adj[adj["date"] == adates[-1]].set_index("ticker")["adj_close"]
    a_prev = adj[adj["date"] == adates[-21]].set_index("ticker")["adj_close"]
    ret_20d = (a_now / a_prev - 1) * 100

    frames = []
    for inv in ("frgn", "inst"):
        w = (
            sub[sub["investor"] == inv]
            .pivot(index="date", columns="ticker", values="net_value")
            .sort_index()
        )
        streak = flows_brief.latest_streak(w)  # 수급 브리프와 같은 규칙 (NaN은 연속 단절)

        d = pd.DataFrame(
            {
                "ticker": w.columns,
                "streak": streak.astype(int),
                "net_1d": w.iloc[-1].to_numpy(),
                "net_20d": w.iloc[-20:].sum().to_numpy(),
                "net_5d": w.iloc[-5:].sum().to_numpy(),
            }
        )
        d["investor"] = inv
        frames.append(d)

    df = pd.concat(frames, ignore_index=True)
    df = df.join(snap, on="ticker")  # market, close, chg_pct, mktcap
    df = df[df["mktcap"] >= MKTCAP_FLOOR]
    df["name"] = df["ticker"].map(names).fillna(df["ticker"])
    df["intensity_20d"] = df["net_20d"] / df["mktcap"] * 100
    df["ret_20d"] = df["ticker"].map(ret_20d)
    # 5일 금액 신호 — 성적(module/flow_signal_record.py)과 같은 문턱. 최근 5거래일 중 수급이 통째로 없는
    # 날이 있으면 모르는 것이라 비운다.
    if not pd.DatetimeIndex(adates[-5:]).isin(w.index).all():
        df["net_5d"] = np.nan
    df["amount"] = flow_signal_record.amount_side(df["net_5d"], df["mktcap"])
    df["divergence"] = None
    df.loc[(df["ret_20d"] < 0) & (df["intensity_20d"] > 0.3), "divergence"] = "bull"
    df.loc[(df["ret_20d"] > 0) & (df["intensity_20d"] < -0.3), "divergence"] = "bear"
    # 스팩 제외 — 공모가 부근에 묶인 스팩이 연속일수 순위를 오염시킨다(2026-12-09 /insight
    # 연속일수 1위가 스팩, -78일). 오늘 스냅샷이라 현재 이름으로 거른다.
    spac = kr_universe.is_spac(df["name"])
    print(f"[flows_signals] 스팩 {df.loc[spac, 'ticker'].nunique()}종목 제외")
    df = df[~spac]
    df = df[
        [
            "ticker",
            "name",
            "market",
            "close",
            "chg_pct",
            "mktcap",
            "investor",
            "streak",
            "net_1d",
            "net_20d",
            "intensity_20d",
            "ret_20d",
            "divergence",
            "net_5d",
            "amount",
        ]
    ].reset_index(drop=True)
    df["as_of"] = _as_of()
    _cache["flows_signals"] = df  # build_spotlight가 재사용 (재계산 방지)
    return df


def build_flows_brief() -> pd.DataFrame:
    """투자자 수급 브리프 — 투자자 3 × 시장 2 = 6행의 brief_json (계산: module/flows_brief.py).

    창은 레이크 krx_flows 날짜(_trade_dates) 위에서 센다. 정규장 스냅샷이 없어 수급이 빈 날을 0으로 채우지
    않는다(모듈 머리말 참조). 이 빌더는 읽기만 한다. 종목 표의 시총 이력은 시장별 시총 상위 300(약 600종목)만
    읽고, 기대 거래일(최근 250 가격 세션)은 최근 400일 가격 날짜로 센다.
    """
    snap = _latest_price_snapshot()
    names = _name_map()
    as_of = _as_of()
    universes = flows_brief.stock_universes(snap, names)
    scope = sorted(set().union(*(members.index for members in universes.values())))
    mktcap = qdata_api.load_krx_prices(tickers=scope, columns=["mktcap"])
    start = (pd.Timestamp(as_of) - pd.DateOffset(days=400)).strftime("%Y-%m-%d")
    price_dates = qdata_api.load_krx_prices(start=start, end=as_of, columns=["close"])["date"]
    df = flows_brief.build_briefs(
        _flows(),
        _trade_dates(),
        snap,
        names,
        qdata_api.load_krx_sector(),
        mktcap,
        price_dates.unique(),
        universes,
        MKTCAP_FLOOR,
    )
    for row in df.itertuples():
        brief = json.loads(row.brief_json)
        regime_now, d5 = brief["regime"], brief["sums"]["d5"]["value"]
        print(
            f"[flows_brief] {row.investor}/{row.market}: {regime_now['direction']} "
            f"{regime_now['sessions']}세션째, 5일 {flows_brief.format_amount(d5 or 0)}, "
            f"표 {brief['stocks']['universe']}종목"
        )
    print(f"[flows_brief] 최근 1년 수집 상태: {brief['data_state']['sessions_1y']}")
    return df


def build_etf_flows() -> pd.DataFrame:
    """국내 ETF 주간 자금흐름 — 한 행 [as_of, calculation_version, report_json] (계산: module/etf_flows.py).

    2012-01-02부터 krx_etf_meta(좌수·이름·기초지수)와 krx_etf_prices(NAV)를 읽기만 한다. 순자산은 좌수 × NAV다
    (레이크 aum 열은 2026-07-29부터 0이다). 계산에 쓰지 않는 열은 읽은 즉시 버려 메모리를 줄인다.
    """
    meta = qdata_api.load_krx_etf_meta(start=etf_flows.START)[list(etf_flows.META_COLUMNS)]
    prices = qdata_api.load_krx_etf_prices(start=etf_flows.START)[list(etf_flows.PRICE_COLUMNS)]
    report = etf_flows.build_report(meta, prices)
    week, total, coverage = report["week"], report["total"], report["coverage"]
    print(
        f"[etf_flows] 보고 주 {week['start']}~{week['end']}({week['sessions']}거래일): "
        f"합계 {flows_brief.format_amount(total['w1'] or 0)}, 자산군 {len(report['buckets'])}개, "
        f"상장 {coverage['listed']:,}개(미분류 {coverage['unclassified']}), "
        f"신규 상장 {coverage['listings']:,}건·상장폐지 {coverage['delistings']:,}건, "
        f"분할 방어 {coverage['split_guard']}건, NAV 없는 날 {coverage['nav_missing']}건, "
        f"메타 없는 시세 {coverage['prices_without_meta']}건"
    )
    return pd.DataFrame(
        [
            {
                "as_of": report["as_of"],
                "calculation_version": etf_flows.CALCULATION_VERSION,
                "report_json": etf_flows.report_json(report),
            }
        ]
    )


# 기준일 지수 마스터 스냅샷이 없으면(수집 누락) 이만큼 앞까지 가장 가까운 스냅샷을 쓴다
INDEX_MASTER_LOOKBACK_DAYS = 14


def _index_master_snapshot(as_of: pd.Timestamp) -> pd.DataFrame:
    """기준일의 krx_index_master 스냅샷. 그날 스냅샷이 없으면(수집 누락) 하루씩 앞으로 가며 14일까지 찾는다."""
    for back in range(INDEX_MASTER_LOOKBACK_DAYS + 1):
        day = (as_of - pd.Timedelta(days=back)).strftime("%Y-%m-%d")
        master = qdata_api.load_krx_index_master(day)
        if not master.empty:
            return master
    raise RuntimeError(
        f"지수 마스터 스냅샷이 {as_of:%Y-%m-%d}부터 {INDEX_MASTER_LOOKBACK_DAYS}일 앞까지 없다"
    )


def build_index_position() -> pd.DataFrame:
    """지수·업종 장기 위치 — 한 행 [as_of, calculation_version, report_json] (계산: module/index_position.py).

    읽기만 한다. 코스피(1001) 시세로 레이크의 마지막 거래일을 찾고(벽시계를 쓰지 않는다), 그날 − 10년부터 모든 지수의
    종가를, 시세의 마지막 거래일 지수 마스터 스냅샷을 읽는다. 발표일 전 시세를 자르는 일은 모듈이 한다.
    """
    kospi = qdata_api.load_krx_index_prices(codes=["1001"])
    if kospi.empty:
        raise RuntimeError("코스피(1001) 시세가 없다")
    last = pd.Timestamp(pd.to_datetime(kospi["date"]).max())
    start = (last - pd.DateOffset(years=index_position.WINDOW_YEARS)).strftime("%Y-%m-%d")
    prices = qdata_api.load_krx_index_prices(start=start)[list(index_position.PRICE_COLUMNS)]
    master = _index_master_snapshot(pd.Timestamp(pd.to_datetime(prices["date"]).max()))
    report = index_position.build_report(master, prices)
    coverage = report["coverage"]
    words = dict(index_position.EXCLUSIONS)
    dropped = ", ".join(
        f"{words[reason]} {count}" for reason, count in coverage["excluded"].items() if count
    )
    print(
        f"[index_position] {report['as_of']} 지수 {coverage['master']}개 중 표시 {coverage['shown']}개, "
        f"뺀 {sum(coverage['excluded'].values())}개({dropped or '없음'}), 표본 부족 {coverage['short']}개, "
        f"발표 전 시세를 자른 지수 {coverage['cut_before_launch']}개, 마스터 {coverage['master_asof']}, "
        f"마스터에 없는 시세 {coverage['prices_without_master']}개"
    )
    return pd.DataFrame(
        [
            {
                "as_of": report["as_of"],
                "calculation_version": index_position.CALCULATION_VERSION,
                "report_json": index_position.report_json(report),
            }
        ]
    )



def build_sector_earnings() -> pd.DataFrame:
    """업종 이익·PER 분해 — 한 행 [as_of, calculation_version, report_json] (계산: module/sector_earnings.py).

    읽기만 한다. 코스피(1001) 행으로 레이크의 마지막 거래일을 찾고, 그날 − 10년 − 45일부터 모든 지수의 종가와 PER을
    읽는다.
    거래소는 당일 PER을 밤늦게 내므로 as_of는 두 시장의 PER이 모두 나온 마지막 날이다(대개 하루 전).
    """
    kospi = qdata_api.load_krx_index_fundamental(codes=["1001"])
    if kospi.empty:
        raise RuntimeError("코스피(1001) PER이 없다")
    last = pd.Timestamp(pd.to_datetime(kospi["date"]).max())
    start = last - pd.DateOffset(
        years=sector_earnings.WINDOW_YEARS, days=sector_earnings.LOAD_MARGIN_DAYS
    )
    values = qdata_api.load_krx_index_fundamental(start=start.strftime("%Y-%m-%d"))
    values = values[list(sector_earnings.VALUE_COLUMNS)]
    report = sector_earnings.build_report(_index_master_snapshot(last), values)
    year = [row["horizons"]["y1"]["state"] for row in report["rows"]]
    print(
        f"[sector_earnings] {report['as_of']} 지수 {len(report['rows'])}개, 1년 분해 {year.count('ok')}개, "
        f"PER 없음 {year.count('no_per')}개, 이익 아주 적음 {year.count('tiny')}개, "
        f"발표 1년 미만 {year.count('new')}개, 기준일 종가 없음 {len(report['missing'])}개"
    )
    return pd.DataFrame(
        [
            {
                "as_of": report["as_of"],
                "calculation_version": sector_earnings.CALCULATION_VERSION,
                "report_json": sector_earnings.report_json(report),
            }
        ]
    )


def build_stock_position() -> pd.DataFrame:
    """종목 위치 카드·종목 수급 열 — 기준일에 시세가 있는 종목마다 한 행 (계산: module/stock_position.py).

    읽기만 한다. 레이크에서 '오늘 − 10년 − 45일'부터 종목 시세 [market, close, adj_close, mktcap]와 KRX PER·PBR을,
    업종 스냅샷 전체의 이름(스팩 시절)과 기준일 종목 마스터의 이름을 읽는다. 기준일은 시세의 마지막 거래일이고 벽시계는
    읽기 시작점에만 쓴다. 1년 변화를 나누는 주당 이익은 최근 410일만 읽는다. 수급은 같은 회차 KR 빌드가 먼저 쓴 insight/flows_by_ticker.parquet(최근 3년)을 읽는다.
    """
    start = pd.Timestamp.today().normalize() - pd.DateOffset(
        years=stock_position.WINDOW_YEARS, days=stock_position.LOAD_MARGIN_DAYS
    )
    prices = qdata_api.load_krx_prices(
        start=start.strftime("%Y-%m-%d"), columns=list(stock_position.PRICE_COLUMNS)
    )
    as_of = pd.Timestamp(pd.to_datetime(prices["date"]).max())
    first = pd.Timestamp(pd.to_datetime(prices["date"]).min())
    if first > as_of - pd.DateOffset(years=stock_position.WINDOW_YEARS):
        # 레이크가 읽기 여유보다 오래 멈췄다 — 10년 창이 안 차는데 모두 '상장 이후'로 잘못 적지 않게 멈춘다
        raise RuntimeError(f"시세 기준일 {as_of:%Y-%m-%d}이 너무 오래돼 10년 창을 채울 수 없다")
    fundamentals = qdata_api.load_krx_fundamental(
        start=start.strftime("%Y-%m-%d"), columns=list(stock_position.RATIO_COLUMNS)
    )
    flows = storage.read_parquet(
        "insight", "flows_by_ticker.parquet", columns=list(stock_position.FLOW_COLUMNS)
    )
    sectors = qdata_api.load_krx_sector()[list(stock_position.SECTOR_COLUMNS)]
    # 이름은 기준일 종목 마스터(매일)가 먼저고, 마스터에 없으면 최신 업종 스냅샷(매월)이다
    master = qdata_api.load_krx_stock_master(as_of.strftime("%Y-%m-%d"))
    names = dict(_name_map())
    if not master.empty:
        names.update(master.dropna(subset=["name"]).set_index("ticker")["name"].to_dict())
    try:
        foreign = qdata_api.load_krx_foreign(
            start=start.strftime("%Y-%m-%d"), columns=["foreign_pct"]
        )
    except FileNotFoundError:  # 첫 수집 전 — 화면이 '수집 준비 중'이라고 밝힌다
        foreign = None
    year = as_of - pd.DateOffset(
        days=stock_position.YEAR_AGO_DAYS + stock_position.LOAD_MARGIN_DAYS
    )
    eps = qdata_api.load_krx_fundamental(start=year.strftime("%Y-%m-%d"), columns=["eps"])
    df = stock_position.build_rows(prices, fundamentals, flows, sectors, names, foreign, eps)
    common = json.loads(df["common_json"].iloc[0])
    coverage, state = common["coverage"], common["data_state"]
    per = ", ".join(f"{key} {count}" for key, count in coverage["per"].items() if count)
    pbr = ", ".join(f"{key} {count}" for key, count in coverage["pbr"].items() if count)
    holding = ", ".join(f"{key} {count}" for key, count in coverage["foreign"].items() if count)
    split = ", ".join(f"{key} {count}" for key, count in coverage["split"].items() if count)
    print(
        f"[stock_position] {common['as_of']} 종목 {coverage['listed']:,}개(보통주 {coverage['common']:,}, "
        f"우선주 {coverage['preferred']}, 스팩 {coverage['spac']}), 표본 부족 {coverage['short']}, "
        f"창 근거 10년 {coverage['ten_years']:,}·상장 이후 {coverage['listing']}·스팩 합병 이후 "
        f"{coverage['spac_merger']}, PER({per}), PBR({pbr}), 발표값 {state['fundamental_as_of']}, "
        f"외국인 보유 {state['foreign_as_of'] or '없음'}({holding}), 1년 변화 나누기({split}), "
        f"수급 {state['flows_as_of']}(빠진 날 {len(common['flows_missing'])}일)"
    )
    return df


def build_stock_disclosures() -> pd.DataFrame:
    """종목별 DART 공시 목록 — 공시가 있는 종목마다 한 행 (계산: module/stock_disclosures.py). 레이크를 읽기만 한다."""
    start = pd.Timestamp.today().normalize() - pd.DateOffset(years=1, days=14)
    filings = qdata_api.load_dart_disclosures(start=start.strftime("%Y-%m-%d"))
    # 날마다 거래된 종목 하나의 시세 날짜 = 거래일. 거래일에 공시가 없으면 받지 못한 날이다
    traded = qdata_api.load_krx_prices(start=start.strftime("%Y-%m-%d"), tickers=["005930"], columns=[])
    df = stock_disclosures.build_rows(
        filings[stock_disclosures.COLUMNS], pd.DatetimeIndex(traded["date"].unique())
    )
    common = json.loads(df["common_json"].iloc[0])
    print(
        f"[stock_disclosures] {common['period']} {common['as_of']}까지, 받은 공시 {len(filings):,}건, 종목 {len(df):,}개, "
        f"종목코드 없는 공시 {int(filings['ticker'].isna().sum()):,}건"
    )
    return df


MIN_SECTOR_STOCKS = 5  # 구성 종목 5개 미만 업종은 지수 제외 (노이즈 컷)


def _sector_index() -> pd.DataFrame:
    """시장×업종 일별 시총가중 지수 — sector_index/sector_perf 공용 (1회 계산 캐시).

    업종 분류는 월별 스냅샷 — 각 일자에 그 이전 최근 스냅샷을 merge_asof로 매핑.
    일별 업종 수익률 = 전일 시총 가중 평균 (adj_close pct_change), 시작 100 체인.
    """
    if "sector_index" in _cache:
        return _cache["sector_index"]

    px = qdata_api.load_krx_prices(start="2016-01-01", columns=["adj_close", "mktcap"])
    sec = qdata_api.load_krx_sector()[["date", "ticker", "market", "sector"]]

    merged = pd.merge_asof(
        px.sort_values("date"),
        sec.sort_values("date"),
        on="date",
        by="ticker",
        direction="backward",
    ).dropna(subset=["sector"])

    merged = merged.sort_values(["ticker", "date"])
    g = merged.groupby("ticker")
    merged["ret"] = g["adj_close"].pct_change()
    merged["w"] = g["mktcap"].shift(1)  # 전일 시총 가중 (look-ahead 방지)
    valid = merged.dropna(subset=["ret", "w"]).copy()
    valid["wret"] = valid["ret"] * valid["w"]

    agg = valid.groupby(["date", "market", "sector"], as_index=False).agg(
        wret=("wret", "sum"), w=("w", "sum"), n_stocks=("ret", "size")
    )
    agg = agg[(agg["n_stocks"] >= MIN_SECTOR_STOCKS) & (agg["w"] > 0)].copy()
    agg["ret_1d"] = agg["wret"] / agg["w"]

    agg = agg.sort_values(["market", "sector", "date"]).reset_index(drop=True)
    keys = [agg["market"], agg["sector"]]
    cum = (1.0 + agg["ret_1d"]).groupby(keys).cumprod()
    agg["index_value"] = 100.0 * cum / cum.groupby(keys).transform("first")
    agg["ret_1d"] = agg["ret_1d"] * 100  # 출력은 %
    agg["n_stocks"] = agg["n_stocks"].astype(int)

    df = agg[["date", "market", "sector", "index_value", "ret_1d", "n_stocks"]].copy()
    df["as_of"] = pd.Timestamp(px["date"].max()).strftime("%Y-%m-%d")
    _cache["sector_index"] = df
    return df


def build_sector_index() -> pd.DataFrame:
    return _sector_index()


def build_sector_perf() -> pd.DataFrame:
    """업종별 최신 성과 스냅샷 — sector_index 체인에서 1d/1w/1m/3m/YTD 수익률(%).

    mktcap_weight: 최신 업종 스냅샷 기준 해당 시장 시총 대비 업종 시총 비중(%).
    """
    si = _sector_index()
    as_of = si["as_of"].iloc[0]
    last_date = si["date"].max()
    year_start = pd.Timestamp(pd.Timestamp(last_date).year, 1, 1)

    # 시장별 업종 시총 비중 — 최신 가격 스냅샷 × 최신 업종 분류
    sec = qdata_api.load_krx_sector()
    latest_sec = sec[sec["date"] == sec["date"].max()][["ticker", "market", "sector"]]
    snap = _latest_price_snapshot()[["mktcap"]]
    cap = latest_sec.join(snap, on="ticker").dropna(subset=["mktcap"])
    sector_cap = cap.groupby(["market", "sector"])["mktcap"].sum()
    market_cap = cap.groupby("market")["mktcap"].sum()
    weight = (sector_cap / market_cap * 100).rename("mktcap_weight")

    rows = []
    for (market, sector), grp in si.groupby(["market", "sector"]):
        grp = grp.sort_values("date")
        if grp["date"].iloc[-1] != last_date:  # 최신일에 없는 업종(개편·소멸) 제외
            continue
        iv = grp["index_value"].to_numpy()
        last = iv[-1]

        def _ret(n: int):
            return (last / iv[-1 - n] - 1) * 100 if len(iv) > n else None

        ytd_base = grp[grp["date"] < year_start]
        ret_ytd = (
            (last / ytd_base["index_value"].iloc[-1] - 1) * 100 if not ytd_base.empty else None
        )
        rows.append(
            {
                "market": market,
                "sector": sector,
                "ret_1d": grp["ret_1d"].iloc[-1],
                "ret_1w": _ret(5),
                "ret_1m": _ret(21),
                "ret_3m": _ret(63),
                "ret_ytd": ret_ytd,
                "n_stocks": int(grp["n_stocks"].iloc[-1]),
                "mktcap_weight": weight.get((market, sector)),
            }
        )
    df = pd.DataFrame(rows).sort_values(["market", "sector"]).reset_index(drop=True)
    df["as_of"] = as_of
    return df


def build_value_baseline() -> pd.DataFrame:
    """EC2 일일 배치: 장중 시장 지도의 '평소 하루 거래대금' — 최근 20거래일 종목별 평균 (스펙 2026-11-27 §5).

    마지막 거래일까지 넣어 다음 거래일 장중에 쓴다. 장중 Lambda가 330MB 전 기간 시세를 읽지 않게 배치가 만든다.
    """
    from module import market_map

    daily = qdata_api.load_krx_prices(
        start=(pd.Timestamp.today() - pd.Timedelta(days=45)).strftime("%Y-%m-%d"), columns=["value"]
    )
    as_of = pd.Timestamp(daily["date"].max())
    out = market_map.value_baseline(daily, (as_of + pd.Timedelta(days=1)).strftime("%Y-%m-%d"))
    out["as_of"] = as_of.strftime("%Y-%m-%d")
    return out


def build_market_groups() -> pd.DataFrame:
    """EC2 일일 배치: 섹터·테마 요약/종목/추이를 같은 파일로 원자적 발행."""
    from module import market_groups

    recent = qdata_api.load_krx_prices(
        start=(pd.Timestamp.today() - pd.Timedelta(days=14)).strftime("%Y-%m-%d"),
        columns=["close"],
    )
    as_of = pd.Timestamp(recent["date"].max())
    start = (pd.Timestamp(as_of.year, 1, 1) - pd.Timedelta(days=120)).strftime("%Y-%m-%d")
    end = as_of.strftime("%Y-%m-%d")
    px = qdata_api.load_krx_prices(
        start=start, end=end,
        columns=["market", "close", "adj_close", "mktcap", "value"],
    )
    sec = qdata_api.load_krx_sector(
        start=(pd.Timestamp(start) - pd.Timedelta(days=45)).strftime("%Y-%m-%d"), end=end
    )
    current = qdata_api.load_krx_stock_master(asof=end)
    ids = meta.meta_df()
    ids = ids[ids["iso_code"].eq("KR") & ids["security_type"].str.upper().eq("STOCK")]
    current = current.merge(ids[["ticker", "meta_id"]], on="ticker", how="left", validate="one_to_one")
    flows = qdata_api.load_krx_flows(start=start, end=end)
    try:
        fund = qdata_api.load_krx_fundamental(
            start=(as_of - pd.Timedelta(days=31)).strftime("%Y-%m-%d"), end=end,
            columns=["per", "pbr", "div"],
        )
    except FileNotFoundError:
        fund = pd.DataFrame()
    indices = qdata_api.load_krx_index_prices(start=start, end=end, codes=["1001", "2001"])
    return market_groups.build_snapshots(px, sec, current, flows, fund, indices, market_groups.load_themes())


def build_value_chain() -> pd.DataFrame:
    """반도체·2차전지·조선·방산 가치사슬 — 한 행 [as_of, calculation_version, report_json] (계산: module/value_chain.py).

    읽기만 한다. 분류표(server/data/value_chains/v1.json)가 없거나 검사에 걸리면 레이크를 읽기 전에 멈춘다 — 빈 분류표로
    빈 보고서를 내지 않는다. 편입 종목의 시세 날짜로 레이크의 마지막 거래일을 찾고(벽시계를 쓰지 않는다), 그날 앞
    21거래일(1개월 수익률의 시작일)부터 편입 종목의 수정주가·시가총액·거래대금과 투자자별 수급을 읽는다.
    """
    classification = value_chain.load_classification()
    tickers = value_chain.member_tickers(classification)
    start = value_chain.load_start(qdata_api.load_krx_prices(tickers=tickers, columns=[])["date"])
    prices = qdata_api.load_krx_prices(
        start=start, tickers=tickers, columns=list(value_chain.PRICE_FIELDS)
    )
    flows = qdata_api.load_krx_flows(start=start, tickers=tickers)
    report = value_chain.build_report(classification, prices, flows)
    coverage, window = report["coverage"], report["flows"]
    missing = ", ".join(f"{row['name']}({row['ticker']})" for row in coverage["missing_members"])
    print(
        f"[value_chain] {report['as_of']} 분류표 {report['classification_version']}"
        f"({report['basis_period']}) 편입 {coverage['members']}종목: 집계 {coverage['aggregated']}, "
        f"거래 적음 {coverage['thin']}, 기준일 시세 없음 {coverage['missing']}"
        f"{f'({missing})' if missing else ''}; 수급 {window['start']}~{window['end']}"
        f"({window['sessions']}세션, 수급 빈 거래일 {len(window['missing_sessions'])}일)"
    )
    return pd.DataFrame(
        [
            {
                "as_of": report["as_of"],
                "calculation_version": value_chain.CALCULATION_VERSION,
                "report_json": value_chain.report_json(report),
            }
        ]
    )


def build_valuation_daily():
    """시장별 일별 밸류에이션과 산출 커버리지.

    가격 유니버스를 왼쪽 축으로 삼아 펀더멘털이 없는 종목을 조용히 삭제하지
    않는다. PER/PBR=0은 KRX의 산출불가 표기이므로 양수 종목만 조화평균에 쓰되,
    종목수·시총 기준 커버리지와 적자/0 이하 EPS 비중을 함께 발행한다.
    ``pct_rank_*``는 화면의 현재 위치 설명 전용이며 과거 시점 전략 입력으로
    사용하면 안 되는 full-history 통계다.
    """
    try:
        f = qdata_api.load_krx_fundamental(columns=["per", "pbr", "div", "eps", "bps", "dps"])
    except FileNotFoundError:
        print("[skip] valuation (fundamental 미수집)")
        return None

    start = pd.Timestamp(f["date"].min()).strftime("%Y-%m-%d")
    px = qdata_api.load_krx_prices(
        start=start,
        columns=["market", "close", "mktcap", "shares"],
    )
    f = f.drop_duplicates(["date", "ticker"], keep="last")
    px = px.drop_duplicates(["date", "ticker"], keep="last")
    m = px.merge(
        f,
        on=["date", "ticker"],
        how="left",
        validate="one_to_one",
        indicator=True,
    )
    m = m[m["mktcap"] > 0]

    def _agg(g: pd.DataFrame) -> pd.Series:
        pe = g[g["per"] > 0]
        pb = g[g["pbr"] > 0]
        dv = g.dropna(subset=["div"])
        earnings = g.dropna(subset=["eps", "shares"])
        earnings = earnings[earnings["shares"] > 0]
        total_cap = g["mktcap"].sum()

        def _coverage(part: pd.DataFrame) -> tuple[float, float]:
            return (
                len(part) / len(g) * 100.0 if len(g) else np.nan,
                part["mktcap"].sum() / total_cap * 100.0 if total_cap > 0 else np.nan,
            )

        per_names, per_cap = _coverage(pe)
        pbr_names, pbr_cap = _coverage(pb)
        div_names, div_cap = _coverage(dv)
        earnings_names, earnings_cap = _coverage(earnings)
        fund = g[g["_merge"] == "both"]
        fund_names, fund_cap = _coverage(fund)
        non_positive_eps = g[g["eps"].notna() & (g["eps"] <= 0)]
        return pd.Series(
            {
                "per": pe["mktcap"].sum() / (pe["mktcap"] / pe["per"]).sum() if len(pe) else np.nan,
                "pbr": pb["mktcap"].sum() / (pb["mktcap"] / pb["pbr"]).sum() if len(pb) else np.nan,
                "div": (dv["div"] * dv["mktcap"]).sum() / dv["mktcap"].sum() if len(dv) else np.nan,
                "n_stocks": int(len(g)),
                "fundamental_name_coverage_pct": fund_names,
                "fundamental_mktcap_coverage_pct": fund_cap,
                "per_name_coverage_pct": per_names,
                "per_mktcap_coverage_pct": per_cap,
                "pbr_name_coverage_pct": pbr_names,
                "pbr_mktcap_coverage_pct": pbr_cap,
                "dividend_name_coverage_pct": div_names,
                "dividend_mktcap_coverage_pct": div_cap,
                "earnings_name_coverage_pct": earnings_names,
                "earnings_mktcap_coverage_pct": earnings_cap,
                "non_positive_eps_name_pct": (
                    len(non_positive_eps) / len(g) * 100.0 if len(g) else np.nan
                ),
                "aggregate_earnings_yield_pct": (
                    (earnings["eps"] * earnings["shares"]).sum() / earnings["mktcap"].sum() * 100.0
                    if len(earnings) and earnings["mktcap"].sum() > 0
                    else np.nan
                ),
            }
        )

    df = m.groupby(["date", "market"]).apply(_agg, include_groups=False).reset_index()
    df = df.sort_values(["market", "date"]).reset_index(drop=True)
    for col in ("pbr", "per"):
        df[f"pct_rank_{col}"] = df.groupby("market")[col].rank(pct=True) * 100
    df["percentile_scope"] = "full_available_history_display_only"
    df["calculation_version"] = "kr_market_valuation_v2"
    df["as_of"] = pd.Timestamp(m["date"].max()).strftime("%Y-%m-%d")
    return df


MOMENTUM_WARMUP_DAYS = 400  # 모멘텀 12개월 룩백 + 여유 (저장 시점 이전 워밍업 데이터)


def _book_to_weights(
    book: pd.DataFrame,
    price: pd.DataFrame,
    port_id: int,
    nav_last,
    fallback_weights: "pd.Series | None" = None,
) -> pd.DataFrame:
    """엔진 book(index Date, columns ticker/weights)을 [port_id, trade_date, ticker,
    weight] long으로 정규화. weight는 투자 자산 내 비중(book 자체 관례 —
    현금 비반영, 합≈1.0, 현금 보유 여부와 무관)이다.

    calculate_nav는 매 리밸 구간의 마지막 날을 다음 구간의 리밸 행과 중복되지
    않도록 제외한다(iloc[:-1]) — 그런데 마지막 구간은 다음 구간이 없어 그 날
    (=nav 마지막 날)이 통째로 빠진다. book 마지막 행에 같은 구간의 가격 드리프트를
    적용해(book 자체의 투자자산-내 정규화 관례와 동치: w_i × price_rel_i, 합 1로
    재정규화) 그 하루를 채운다 — 그래야 live_weights의 마지막 날짜가 live_nav와
    맞는다.

    구간이 단 하루뿐이면(오늘 막 저장된 전략 — saved_at == nav_last) 위 iloc[:-1]이
    그 유일한 행마저 지워 book이 통째로 빈다 — 드리프트 기준행이 없어 가격 보정도
    불가능하다. 이때는 fallback_weights(리밸 스케줄의 마지막 행 — 저장 당일은
    드리프트 전이라 목표 비중 == 보유 비중)를 nav_last 날짜 행으로 쓰되, book과
    같은 관례로 투자자산 내 재정규화한다 — custom(FixedWeight 등, 현금 잔여를
    허용하는) 전략은 원시 목표 비중의 합이 1 미만일 수 있는데, 그대로 쓰면 다음날
    부터는 엔진 book(항상 재정규화, 합 1.0)이 이어받아 비율·합이 인위적으로
    점프한다. fallback도 없거나 합이 0 이하면 조용히 사라지는 대신 경고를 남기고
    빈 프레임을 반환한다.
    """
    if book.empty:
        seed = None
        if fallback_weights is not None and not fallback_weights.empty:
            seed = fallback_weights[fallback_weights != 0]
            s = float(seed.sum())
            seed = (
                seed / s if s > 0 else None
            )  # book 관례와 동일 — 투자자산 내 재정규화 (현금 잔여 무시)
        if seed is not None and not seed.empty:
            tail_row = seed.rename("weights").rename_axis("ticker").reset_index()
            tail_row.insert(0, "Date", nav_last)
            book = tail_row.set_index("Date")
        else:
            print(
                f"[warn] live_weights port_id={port_id}: book·fallback 모두 없음 — 빈 행",
                file=sys.stderr,
            )
    elif book.index.max() < nav_last:
        book_last = book.index.max()
        tail = book.loc[[book_last]].set_index("ticker")["weights"]
        tickers = tail.index.intersection(price.columns)
        rel = price.loc[nav_last, tickers] / price.loc[book_last, tickers]
        drifted = (tail.reindex(tickers) * rel).dropna()
        if drifted.sum() > 0:
            drifted = drifted / drifted.sum()
            tail_row = drifted.rename("weights").rename_axis("ticker").reset_index()
            tail_row.insert(0, "Date", nav_last)
            book = pd.concat([book, tail_row.set_index("Date")])

    if book.empty:
        bw = pd.DataFrame(columns=["trade_date", "ticker", "weight"])
    else:
        bw = book.reset_index()[["Date", "ticker", "weights"]]
        bw.columns = ["trade_date", "ticker", "weight"]
    bw.insert(0, "port_id", port_id)
    return bw


def _write_live_weights(df: pd.DataFrame) -> None:
    print(f"[live_weights] {len(df)}행")
    storage.write_parquet(df, "portfolio", "live_weights.parquet")


def build_track_strategies():
    """저장된 전략 실전 추적 (P7) — 저장 시점(created_at)부터 오늘까지
    POST /backtest와 동일한 엔진으로 NAV를 다시 굴린다.

    행: [port_id, trade_date, value, as_of]. NAV는 saved_at 기준 1000 시작.
    포트폴리오 단위 실패는 경고 후 스킵 (예: US 개별주 아카이브가 끝난 종목은
    가격이 있는 데까지만 커브가 나온다 — 엔진이 자동 처리).

    부산물: 같은 book(드리프트 보유 비중)을 portfolio/live_weights.parquet로
    이 함수가 직접 기록한다 — 반환값(DataFrame)은 BUILDERS 파이프라인이
    live_nav.parquet 쓰기에 이미 쓰고 있어(한 빌더 두 산출물), rebal_signals의
    빈-케이스 직접 기록과 같은 방식으로 여기서 바로 저장한다.
    """
    wcols = portfolio._EMPTY["live_weights.parquet"]
    ports = portfolio.records()
    if ports.empty:
        print("[skip] track_strategies (저장된 포트폴리오 없음)")
        _write_live_weights(pd.DataFrame(columns=wcols))
        return None

    st = meta.strategy_df().set_index("strategy_id")["strategy"]
    frames = []
    weight_frames = []
    for p in ports.itertuples():
        try:
            saved_at = pd.Timestamp(p.created_at)

            cfg = None
            raw = getattr(p, "config", None)
            if isinstance(raw, str) and raw.strip():
                cfg = json.loads(raw)
            if not cfg:  # P2 이전 행 — config 컬럼 부재/None
                cfg = {
                    "algorithm": st.get(p.strategy_id, "eq"),
                    "rebal_freq": "M",
                    "cost_bps": 10.0,
                    "params": {},
                }
            algorithm = cfg.get("algorithm") or "eq"
            freq = cfg.get("rebal_freq") or "M"
            cost_bps = float(cfg.get("cost_bps") or 10.0)
            params = cfg.get("params") or {}

            meta_ids = portfolio.universe(int(p.port_id))
            if not meta_ids:
                raise ValueError("유니버스가 비어 있음")

            bt = Backtest(strategy_name=p.port_name)
            warmup_start = (saved_at - pd.Timedelta(days=MOMENTUM_WARMUP_DAYS)).date()
            price = bt.data(meta_id=meta_ids, start_date=warmup_start, end_date=None)
            if price.empty:
                raise ValueError("가격 데이터 없음")
            if cfg.get("currency") == "KRW":
                mapping = meta.resolve(meta_ids=meta_ids)
                price = fx.to_krw(price, dict(zip(mapping["ticker"], mapping["iso_code"])))
            # 보유 자산의 시세 단절 처리는 엔진(calculate_nav)이 구간 단위로 한다 —
            # 패널 전체를 자르면 미보유 동결 자산 때문에 멀쩡한 커브까지 잘린다.

            weight = bt.rebalance(
                price=price,
                method=algorithm,
                freq=freq,
                custom_weight=params.get("weights"),
                params=params,
            )
            if weight is None or weight.empty:
                raise ValueError("리밸런스 비중 산출 실패")

            # 저장 시점의 목표 배분은 즉시 실행된 것으로 본다 — saved_at 이전
            # 마지막 리밸런스 행을 saved_at으로 재날짜해 시드로 쓰고, 이후 행과
            # 이어붙인다 (기간 중간 저장도 다음 리밸런스 전까지 커브가 나온다).
            weight = weight.sort_index()
            weight.index = pd.to_datetime(weight.index)
            saved_norm = saved_at.normalize()
            pre = weight.loc[:saved_norm]
            if pre.empty:
                raise ValueError("저장 시점 이전 리밸런스 비중 없음 (워밍업 부족)")
            seed = pre.iloc[[-1]].copy()
            seed.index = pd.DatetimeIndex([saved_norm])
            weight = pd.concat([seed, weight.loc[weight.index > saved_norm]])

            book, nav, _ = backtest_result(
                weight=weight, price=price, start_date=saved_at.date(), cost_bps=cost_bps
            )
            nav = nav.dropna()
            if nav.empty:
                raise ValueError("NAV 비어 있음")

            part = nav.reset_index()
            part.columns = ["trade_date", "value"]
            part.insert(0, "port_id", int(p.port_id))

            fallback = weight.iloc[-1].dropna()
            # nav-weights는 쌍으로 기록/스킵 — 한쪽만 남는 비대칭 금지
            bw = _book_to_weights(book, price, int(p.port_id), nav.index.max(), fallback)
            frames.append(part)
            weight_frames.append(bw)
        except Exception as e:
            print(
                f"[warn] track_strategies port_id={p.port_id}({p.port_name}) 실패: {e}",
                file=sys.stderr,
            )

    if not frames:
        print("[skip] track_strategies (추적 가능한 포트폴리오 없음)")
        _write_live_weights(pd.DataFrame(columns=wcols))
        return None

    df = pd.concat(frames, ignore_index=True)
    df["trade_date"] = pd.to_datetime(df["trade_date"])
    df = df.sort_values(["port_id", "trade_date"]).reset_index(drop=True)
    df["as_of"] = pd.Timestamp(df["trade_date"].max()).strftime("%Y-%m-%d")

    wdf = (
        pd.concat(weight_frames, ignore_index=True)
        if weight_frames
        else pd.DataFrame(columns=wcols[:-1])
    )
    wdf = wdf.sort_values(["port_id", "trade_date", "ticker"]).reset_index(drop=True)
    wdf["as_of"] = df["as_of"].iloc[0]
    _write_live_weights(wdf[wcols])

    return df


def build_rebal_signals():
    """active 전략의 리밸 전일 신호 — 다음 거래일이 새 주기면 목표 비중 산출.

    prev(직전 목표)는 저장 parquet이 아니라 엔진 재계산(bt.rebalance 마지막 행)
    에서 얻는다 — 저장본은 백테스트 시점 이후 갱신되지 않아 오래 운영된 전략에서
    낡는다. active 0개면 빈 파일을 직접 써서 잔존 신호를 지운다 (비활성화 직후
    어제 신호가 남는 것 방지 — main()의 write 경로는 빈 프레임을 다루지 못한다).
    """
    from module import rebal_signal

    ports = portfolio.records()
    active = ports[ports["status"] == "active"] if not ports.empty else ports
    sig_cols = portfolio._EMPTY["rebal_signals.parquet"]
    if active.empty:
        storage.write_parquet(pd.DataFrame(columns=sig_cols), "portfolio", "rebal_signals.parquet")
        print("[rebal_signals] active 전략 없음 — 빈 파일 기록")
        return None

    st = meta.strategy_df().set_index("strategy_id")["strategy"]
    names = meta.meta_df()[["ticker", "name"]].drop_duplicates("ticker").set_index("ticker")["name"]
    frames = []
    for p in active.itertuples():
        try:
            cfg = json.loads(p.config) if isinstance(p.config, str) and p.config.strip() else {}
            algorithm = cfg.get("algorithm") or st.get(p.strategy_id, "eq")
            freq = cfg.get("rebal_freq") or "M"
            params = cfg.get("params") or {}

            meta_ids = portfolio.universe(int(p.port_id))
            bt = Backtest(strategy_name=p.port_name)
            # Q/Y 리밸은 패널 안에 주기 시작 리밸일이 들어와야 prev(엔진 재계산)가
            # 나온다 — 12개월 룩백은 13개 월말을 요구하므로 주기만큼 창을 늘린다.
            extra = {"M": 0, "Q": 120, "Y": 420}.get(freq, 0)
            warmup = (pd.Timestamp.today() - pd.Timedelta(days=MOMENTUM_WARMUP_DAYS + extra)).date()
            price = bt.data(meta_id=meta_ids, start_date=warmup)
            if price.empty:
                raise ValueError("가격 데이터 없음")
            if cfg.get("currency") == "KRW":
                mapping = meta.resolve(meta_ids=meta_ids)
                price = fx.to_krw(price, dict(zip(mapping["ticker"], mapping["iso_code"])))
            # bt.rebalance는 내부에서 price.loc[start:end].dropna()를 적용한다 —
            # 여기서도 미리 dropna해 next_period_weights와 bt.rebalance가 같은
            # 패널을 보게 한다 (혼합 캘린더 NaN으로 두 계산이 갈리는 것 방지).
            price = price.dropna()

            as_of = price.index.max()
            nxt = rebal_signal.next_business_day(as_of)
            if not rebal_signal.is_new_period(as_of, nxt, freq):
                continue  # 이번 밤은 신호 없음

            target = rebal_signal.next_period_weights(price, algorithm, params)
            if not target:
                raise ValueError("목표 비중 산출 실패")
            w = bt.rebalance(
                price=price,
                method=algorithm,
                freq=freq,
                custom_weight=params.get("weights"),
                params=params,
            )
            if w is None or w.empty:
                raise ValueError("prev 산출 실패 — 워밍업 창 부족 (전량 '진입' 오표시 방지)")
            prev = w.iloc[-1].dropna().to_dict()

            rows = pd.DataFrame(rebal_signal.classify_actions(prev, target))
            rows.insert(0, "port_id", int(p.port_id))
            rows.insert(1, "port_name", p.port_name)
            rows.insert(2, "freq", freq)
            rows.insert(3, "as_of", as_of.strftime("%Y-%m-%d"))
            rows.insert(4, "next_rebal", nxt.strftime("%Y-%m-%d"))
            rows["name"] = rows["ticker"].map(names).fillna(rows["ticker"])
            frames.append(rows[sig_cols])
            print(f"[rebal_signals] {p.port_name}: {len(rows)}행 (next {nxt.date()})")
        except Exception as e:
            print(f"[warn] rebal_signals 스킵 ({p.port_name}): {e}", file=sys.stderr)

    if not frames:
        storage.write_parquet(pd.DataFrame(columns=sig_cols), "portfolio", "rebal_signals.parquet")
        print("[rebal_signals] 이번 밤 신호 없음 — 빈 파일 기록")
        return None
    df = pd.concat(frames, ignore_index=True)
    if df["as_of"].nunique() > 1:
        # 막지 않는다 — 전략별 유니버스가 다르면 as_of가 정당하게 갈릴 수 있고,
        # API 응답은 표시용으로 첫 행 as_of만 쓴다 (app/routers/backtest.py).
        print(
            f"[warn] rebal_signals: 전략별 as_of 불일치 {sorted(df['as_of'].unique())}",
            file=sys.stderr,
        )
    return df


# ---------------------------------------------------------------- Track B: 신호 이벤트 스터디 / 팩터 렌즈


SIGNAL_HORIZONS = (5, 20, 60)  # 이벤트 이후 성과 측정 거래일 수
SIGNAL_COOLDOWN = 20  # 종목별 이벤트 재발화 최소 간격(거래일) — 연속 참 구간 dedup
RETURN_CALCULATION_VERSION = "kr_price_return_v2"
NEXT_OPEN_EXECUTION_RULE = "signal_close_D__entry_open_D+1__exit_open_D+1+H"
FACTOR_EXECUTION_RULE = "signal_close_D__entry_open_D+1__exit_open_D+2"
PRICE_RETURN_BASIS = "split_adjusted_price_return_ex_cash_distributions"


def _signed_streak(F: pd.DataFrame) -> pd.DataFrame:
    """일자×종목 부호 연속일수 (매수 연속=양수, 매도 연속=음수, 0/미상장=0).

    각 일자에서 전일과 부호가 같으면 런 길이+1, 부호가 바뀌거나 NaN이면 리셋.
    """
    S = np.sign(F.to_numpy(dtype="float64"))  # NaN 보존 (미거래일 → 런 단절)
    n = S.shape[0]
    run = np.zeros_like(S)
    run[0] = np.where(np.isnan(S[0]), 0.0, 1.0)
    prev = S[0]
    for i in range(1, n):
        cur = S[i]
        same = (cur == prev) & ~np.isnan(cur)  # NaN==x → False (단절)
        run[i] = np.where(same, run[i - 1] + 1.0, np.where(np.isnan(cur), 0.0, 1.0))
        prev = cur
    return pd.DataFrame(run * np.nan_to_num(S), index=F.index, columns=F.columns)


def _event_cooldown(pos: np.ndarray, cooldown: int) -> np.ndarray:
    """crossing 발화 좌표 [(date_pos, ticker_pos), ...]에 종목별 쿨다운 적용.

    같은 종목에서 직전 채택 이벤트로부터 cooldown 거래일 미만이면 스킵.
    """
    if len(pos) == 0:
        return np.empty((0, 2), dtype=int)
    order = np.lexsort((pos[:, 0], pos[:, 1]))  # 1순위 ticker, 2순위 date
    p = pos[order]
    keep = []
    last_ticker, last_date = -1, -(10**9)
    for dpos, tpos in p:
        if tpos != last_ticker or dpos - last_date >= cooldown:
            keep.append((dpos, tpos))
            last_ticker, last_date = tpos, dpos
    return np.array(keep, dtype=int)


def _study_row(sig: str, h: int, excess: np.ndarray, fwd_ret: np.ndarray) -> dict:
    """signal_study 한 행. 표본이 비면 통계는 NaN — 행 자체는 남긴다."""
    return {
        "signal_type": sig,
        "horizon": h,
        "n_events": int(len(excess)),
        "mean_excess": float(np.mean(excess)) if len(excess) else np.nan,
        "median_excess": float(np.median(excess)) if len(excess) else np.nan,
        "hit_rate": float((excess > 0).mean() * 100) if len(excess) else np.nan,
        "avg_fwd_ret": float(np.mean(fwd_ret)) if len(fwd_ret) else np.nan,
    }


def _forward_open_returns(adj_open: pd.DataFrame, horizon: int) -> pd.DataFrame:
    """D 종가 확정 신호의 실행 가능 전방수익률(%).

    신호일 D의 종가·수급·밸류에이션은 장 마감 뒤에야 확정되므로 D 종가 체결을
    가정하지 않는다. 진입은 D+1 시가, 청산은 그로부터 ``horizon`` 거래일 뒤
    시가(D+1+H)다. 마지막 H+1개 신호일은 미래 청산가가 없어 NaN으로 남는다.
    """
    if horizon <= 0:
        raise ValueError("horizon은 양수여야 합니다")
    entry = adj_open.shift(-1)
    exit_ = adj_open.shift(-(horizon + 1))
    # KRX 원천에는 거래정지·구 이력 일부의 시가가 0으로 기록돼 있다. 0 시가를
    # 체결 가능 가격으로 취급하면 나눗셈 결과가 +/-inf가 되고, 한 행만으로도
    # 팩터 누적지수와 현재 요약 전체가 NaN이 된다. 양수·유한한 양쪽 시가가
    # 모두 있는 경우만 실행 가능한 수익률로 인정한다.
    valid = entry.gt(0) & exit_.gt(0) & np.isfinite(entry) & np.isfinite(exit_)
    return ((exit_ / entry - 1.0) * 100.0).where(valid)


def build_signal_study():
    """신호 이벤트 스터디 — 전 기간(2016~) 신호 발생 재구성 + 전방 초과성과.

    유동성 종목(시총≥100억, 스팩 제외, 당일 거래 존재)에 한해 13개 신호를
    정의하고, 각 이벤트를 다음 거래일 수정시가에 진입한 뒤 h∈{5,20,60}
    거래일 후 수정시가에 청산한 초과수익을
    집계한다. baseline을 포함한 모든 신호가 이 유니버스를 공유한다.

    벤치마크는 **유동성 유니버스 동일가중 횡단면 평균**이다. 시총가중 KOSPI를
    쓰면 (1) KOSDAQ 종목을 KOSPI 지수에 대고 재게 되고 (2) 지수를 소수 대형주가
    끌기 때문에 중앙값 종목이 구조적으로 지수를 못 따라가, 모든 신호가 음수로
    보여 "이 신호는 나쁘다"로 오독된다. baseline 행이 그 기준을 명시한다 —
    어떤 신호든 baseline과의 차이로만 판정해야 한다.

    n_events는 신호 간 비교 불가다. 상태형 신호에만 crossing+cooldown을
    적용하기 때문이다(아래 참조). 중앙값·승률만 비교한다.

    near_52w_high_entry도 상태형이라 "고점 근처에 머문 모든 날"이 아니라 "그
    구간에 처음 진입한 날"만 센다. 진입일의 성과는 우상향 꼬리를 띠어 중앙값은
    기준선보다 낮고 승률·평균은 기준선보다 높다 — 중앙값만 보고 역방향으로
    오독하지 않도록 주의. "고점 근처에 머문 모든 날"은 near_52w_high_hold
    (daily_conds, cooldown 없음)로 별도 집계한다 — 부호가 반대(중앙값 기준선
    대비 플러스)인 별개 집단이니 이름이 비슷하다고 섞어 읽지 말 것.

    최중량 빌더 — 실패해도 파이프라인 비중단(내부 try/except → None).
    """
    try:
        px = qdata_api.load_krx_prices(
            columns=["open", "adj_factor", "adj_close", "chg_pct", "mktcap", "volume"]
        )
        P = px.pivot(index="date", columns="ticker", values="adj_close").sort_index()
        adjusted_open = px.pivot(index="date", columns="ticker", values="open").reindex_like(
            P
        ) * px.pivot(index="date", columns="ticker", values="adj_factor").reindex_like(P)
        M = px.pivot(index="date", columns="ticker", values="mktcap").reindex_like(P)
        CH = px.pivot(index="date", columns="ticker", values="chg_pct").reindex_like(P)
        V = px.pivot(index="date", columns="ticker", values="volume").reindex_like(P)
        del px

        frgn = _flows()
        frgn = frgn[frgn["investor"] == "frgn"][["date", "ticker", "net_value"]]
        F = frgn.pivot(index="date", columns="ticker", values="net_value")
        del frgn
        F = F.reindex(index=P.index, columns=P.columns)

        ret_5d = (P / P.shift(5) - 1) * 100
        ret_20d = (P / P.shift(20) - 1) * 100
        hi_252 = P.rolling(252, min_periods=200).max()
        frgn_net_20d = F.rolling(20, min_periods=20).sum()
        intensity_20d = frgn_net_20d / M * 100
        streak = _signed_streak(F)

        # 스팩 제외 — 시점별 이름 기준. 스팩은 합병 시 같은 티커로 사명만 바뀌므로
        # '한 번이라도 스팩'이 아니라 '그 시점에 스팩'으로 걸러야 한다. 스팩은
        # 공모가 부근 고정이라 신고가류 신호 모집단을 오염시킨다(2026-07-31 실측:
        # 당일 근접 유지 후보의 절반 가까이가 스팩). 선정(module/spotlight)과
        # 통계가 같은 유니버스를 재야 실측치가 거짓말을 하지 않는다.
        S = kr_universe.spac_panel(
            qdata_api.load_krx_sector()[["date", "ticker", "name"]], P.index, P.columns
        )
        # 거래정지·무거래일 제외 — 그날 거래할 수 없었던 종목의 신호는 실행
        # 불가능하고, 정지 종목의 동결 가격은 신고가류 신호와 전방수익률을 함께
        # 오염시킨다 (2026-07-31 실측: 8거래일 거래량 0 종목이 유지 그룹 1위).
        # module/spotlight.active_tickers의 당일 거래량 기준과 동일하다.
        liquid = (M >= MKTCAP_FLOOR) & ~S & (V > 0)
        del S, V
        del frgn_net_20d, F

        # 상태형 — 한 번 참이 되면 며칠 유지된다. crossing으로 첫날만 잡고
        # cooldown으로 재발화를 걸러야 한 사건이 여러 번 세어지지 않는다.
        cond_52w = (P >= hi_252 * 0.98) & liquid  # entry(진입일)·hold(유지 전 일수)가 공유
        state_conds = {
            "bull_divergence": (ret_20d < -5) & (intensity_20d > 0.3) & liquid,
            "frgn_streak10": (streak >= 10) & liquid,
            "high_intensity": (intensity_20d >= 1.0) & liquid,
            "spike_5d_15": (ret_5d >= 15) & liquid,
            "spike_20d_20": (ret_20d >= 20) & liquid,
            "spike_20d_50": (ret_20d >= 50) & liquid,
            "near_52w_high_entry": cond_52w,
        }
        # 하루짜리 사건 — crossing은 거의 무의미하고(연속 급등일은 드물다),
        # cooldown은 서로 다른 진짜 급등을 임의로 버린다. 조건 그대로 쓴다.
        # spike_1d_5(≥5%)는 spike_1d_10(≥10%)의 상위집합이라 그대로 두면
        # "5~10%" 구간을 읽으려는 소비자가 10%+ 날짜까지 섞인 통계를 인용하게
        # 된다 — spike_1d_5_10으로 배타적 구간을 별도로 둔다.
        daily_conds = {
            "spike_1d_5": (CH >= 5) & liquid,
            "spike_1d_5_10": (CH >= 5) & (CH < 10) & liquid,
            "spike_1d_10": (CH >= 10) & liquid,
            "drop_1d_5": (CH <= -5) & liquid,
            # 유지형 신고가 — "고점 근처에 머문 모든 날"의 분포라 cooldown이 없다
            # (baseline과 같은 이유). 2026-07-27 사전 측정(§1.1)과 정확히 일치해야 한다.
            "near_52w_high_hold": cond_52w,
        }
        del ret_5d, ret_20d, hi_252, intensity_20d, streak, CH, M

        Lv = liquid.to_numpy()
        n_dates = len(P.index)
        as_of = _as_of()
        del P, liquid

        events = {}  # 지평선 루프에서 재사용 — 좌표 계산은 한 번이면 된다
        for sig, cond in state_conds.items():
            crossing = cond & ~cond.shift(1, fill_value=False)  # 조건이 처음 참이 되는 날
            events[sig] = _event_cooldown(np.argwhere(crossing.to_numpy()), SIGNAL_COOLDOWN)
        for sig, cond in daily_conds.items():
            events[sig] = np.argwhere(cond.to_numpy())
        del state_conds, daily_conds, cond_52w

        rows = []
        for h in SIGNAL_HORIZONS:
            fwd = _forward_open_returns(adjusted_open, h).to_numpy(dtype="float64")
            fwd = np.where(Lv, fwd, np.nan)  # 벤치마크·기준선 모두 유동성 유니버스
            with warnings.catch_warnings():  # 상장 전/상폐 후 전부-NaN 행 → 빈 평균
                warnings.simplefilter("ignore", RuntimeWarning)
                bench = np.nanmean(fwd, axis=1, keepdims=True)
            exc = fwd - bench

            # baseline — 이벤트가 아니라 유동성 전 종목-일. cooldown은 정의상 없다.
            ok = np.isfinite(exc)
            rows.append(_study_row("baseline", h, exc[ok], fwd[ok]))

            for sig, ev in events.items():
                dpos, tpos = ev[:, 0], ev[:, 1]
                keep = dpos + h + 1 < n_dates  # D+1 진입·D+1+H 청산이 모두 있어야 함
                dpos, tpos = dpos[keep], tpos[keep]
                e, f = exc[dpos, tpos], fwd[dpos, tpos]
                m = np.isfinite(e) & np.isfinite(f)  # 상폐 등 결측 제외
                rows.append(_study_row(sig, h, e[m], f[m]))
            del fwd, bench, exc, ok

        df = pd.DataFrame(rows)
        df["as_of"] = as_of
        df["return_basis"] = PRICE_RETURN_BASIS
        df["execution_rule"] = NEXT_OPEN_EXECUTION_RULE
        df["calculation_version"] = RETURN_CALCULATION_VERSION
        print("[signal_study]")
        print(df.to_string(index=False))
        return df
    except Exception:
        print("[warn] signal_study 실패 (비중단):", file=sys.stderr)
        traceback.print_exc()
        return None


def build_flow_signal_record() -> pd.DataFrame:
    """수급 신호 과거 성적 — 한 행 [as_of, calculation_version, report_json] (계산: module/flow_signal_record.py).

    읽기만 한다. 신호일은 2016년부터 세고, 그 앞 반년은 20일 창을 채우는 데만 쓴다. 매일 모두 다시 계산한다
    (수정주가는 새 분할·증자가 있으면 과거까지 바뀐다).
    """
    # 해마다 나눠 읽어 바로 넓은 표로 바꾼다 — 한 번에 읽으면 서버 메모리(7.6GB)의 절반을 넘는다.
    names = ("adj_close", "adj_open", "mktcap", "volume")
    investors = [investor for investor, _ in flow_signal_record.INVESTORS]
    parts = {name: [] for name in (*names, *investors)}
    since = pd.Timestamp(flow_signal_record.LOAD_FROM)
    for year in range(since.year, pd.Timestamp.today().year + 1):
        span = {
            "start": max(since, pd.Timestamp(year, 1, 1)).strftime("%Y-%m-%d"),
            "end": f"{year}-12-31",
        }
        px = qdata_api.load_krx_prices(
            **span, columns=["open", "adj_factor", "adj_close", "mktcap", "volume"]
        )
        px["adj_open"] = px["open"] * px["adj_factor"]
        for name in names:
            parts[name].append(px.pivot(index="date", columns="ticker", values=name))
        del px
        raw = qdata_api.load_krx_flows(**span)
        for investor in investors:
            mine = raw[raw["investor"] == investor]
            parts[investor].append(mine.pivot(index="date", columns="ticker", values="net_value"))
        del raw
    wide = {name: pd.concat(parts.pop(name)).sort_index().astype("float64") for name in list(parts)}
    close = wide["adj_close"].sort_index(axis=1)
    wide = {name: wide[name].reindex(index=close.index, columns=close.columns) for name in wide}
    open_, mktcap, volume = (wide[name] for name in names[1:])
    flows = {investor: wide[investor] for investor in investors}
    del wide
    spac = kr_universe.spac_panel(
        qdata_api.load_krx_sector()[["date", "ticker", "name"]], close.index, close.columns
    )
    report = flow_signal_record.build_report(close, open_, mktcap, volume, spac, flows)
    cells = report["cells"]
    print(
        f"[flow_signal_record] {report['start']}~{report['as_of']} {cells['total']}칸 중 판정 {cells['judged']}칸, "
        f"구간이 0을 벗어남 {cells['outside']}칸. {report['headline']}"
    )
    return pd.DataFrame(
        [
            {
                "as_of": report["as_of"],
                "calculation_version": flow_signal_record.CALCULATION_VERSION,
                "report_json": flow_signal_record.report_json(report),
            }
        ]
    )


FACTOR_NAMES = ("momentum", "value", "size", "lowvol")


def _factor_scores(P: pd.DataFrame, M: pd.DataFrame, PER: pd.DataFrame) -> dict:
    """일자×종목 팩터 점수 (점수 높을수록 팩터 롱 방향).

    momentum: 12-1개월 수익(252d 전→21d 전) 고→저.  value: 이익수익률 1/PER(>0) 고→저.
    size: −시총 (소형−대형).  lowvol: −(60일 실현변동성) (저변동−고변동).
    """
    returns = P.pct_change(fill_method=None)
    return {
        "momentum": P.shift(21) / P.shift(252) - 1,
        "value": (1.0 / PER).where(PER > 0),
        "size": -M,
        "lowvol": -(returns.rolling(60, min_periods=40).std()),
    }


def _factor_returns_df():
    """일별 롱숏 5분위 스프레드 (KOSPI+KOSDAQ 유동성 유니버스) — 1회 계산 캐시.

    각 일자 D 마감 데이터로 횡단면을 팩터별 5분위 랭크하고 D+1 시가 진입,
    D+2 시가 청산 수익의 상위20% 평균 − 하위20% 평균을 계산한다. 종가 확정
    신호를 같은 날 종가에 체결하는 가정은 쓰지 않는다. cum_index는 시작 100 체인.
    """
    if "factor_returns" in _cache:
        return _cache["factor_returns"]

    px = qdata_api.load_krx_prices(columns=["open", "adj_factor", "adj_close", "mktcap"])
    P = px.pivot(index="date", columns="ticker", values="adj_close").sort_index()
    adjusted_open = px.pivot(index="date", columns="ticker", values="open").reindex_like(
        P
    ) * px.pivot(index="date", columns="ticker", values="adj_factor").reindex_like(P)
    M = px.pivot(index="date", columns="ticker", values="mktcap").sort_index()
    del px

    fund = qdata_api.load_krx_fundamental(columns=["per"])  # 미수집 시 FileNotFoundError
    PER = (
        fund.pivot(index="date", columns="ticker", values="per")
        .sort_index()
        .reindex(index=P.index, columns=P.columns)
    )
    del fund

    liquid = M >= MKTCAP_FLOOR
    fwd_1d = _forward_open_returns(adjusted_open, 1) / 100.0
    scores = _factor_scores(P, M, PER)
    del PER

    frames = []
    for factor in FACTOR_NAMES:
        valid = liquid & scores[factor].notna() & fwd_1d.notna()
        ranks = scores[factor].where(valid).rank(axis=1, pct=True)  # 횡단면 백분위
        top = fwd_1d.where(ranks > 0.8).mean(axis=1)  # 상위 5분위 등가중
        bot = fwd_1d.where(ranks <= 0.2).mean(axis=1)  # 하위 5분위 등가중
        spread = ((top - bot) * 100).dropna()
        norm = (1 + spread / 100).cumprod()
        cum_index = 100.0 * norm / norm.iloc[0]  # 시작 100 재기준화 (sector_index 관례)
        if not np.isfinite(spread).all() or not np.isfinite(cum_index).all():
            raise ValueError(f"{factor}: 팩터 수익률 산출물에 비유한값이 있습니다")
        frames.append(
            pd.DataFrame(
                {
                    "date": spread.index,
                    "entry_date": pd.Series(P.index, index=P.index)
                    .shift(-1)
                    .reindex(spread.index)
                    .to_numpy(),
                    "exit_date": pd.Series(P.index, index=P.index)
                    .shift(-2)
                    .reindex(spread.index)
                    .to_numpy(),
                    "factor": factor,
                    "spread": spread.to_numpy(),
                    "cum_index": cum_index.to_numpy(),
                }
            )
        )
    df = pd.concat(frames, ignore_index=True).sort_values(["factor", "date"]).reset_index(drop=True)
    df["as_of"] = pd.Timestamp(P.index[-1]).strftime("%Y-%m-%d")
    df["return_basis"] = PRICE_RETURN_BASIS
    df["execution_rule"] = FACTOR_EXECUTION_RULE
    df["calculation_version"] = RETURN_CALCULATION_VERSION
    _cache["factor_returns"] = df
    return df


def build_factor_returns():
    """팩터 일별 스프레드·누적지수 전 기간 [date, factor, spread, cum_index]."""
    try:
        df = _factor_returns_df()
        print("[factor_returns]")
        print(
            df.groupby("factor")
            .agg(
                n=("spread", "size"), spread_mean=("spread", "mean"), cum_last=("cum_index", "last")
            )
            .to_string()
        )
        return df
    except FileNotFoundError:
        print("[skip] factor_returns (fundamental 미수집)")
        return None
    except Exception:
        print("[warn] factor_returns 실패 (비중단):", file=sys.stderr)
        traceback.print_exc()
        return None


def build_factor_current():
    """팩터 현재 스냅샷 [factor, ret_1d, ret_1w, ret_1m, ret_ytd] — cum_index 파생."""
    try:
        fr = _factor_returns_df()
    except FileNotFoundError:
        print("[skip] factor_current (fundamental 미수집)")
        return None
    except Exception:
        print("[warn] factor_current 실패 (비중단):", file=sys.stderr)
        traceback.print_exc()
        return None
    if fr is None or fr.empty:
        return None

    last_date = fr["date"].max()
    year_start = pd.Timestamp(pd.Timestamp(last_date).year, 1, 1)
    rows = []
    for factor, g in fr.groupby("factor"):
        cum = g.sort_values("date").set_index("date")["cum_index"]

        def _ret(n: int):
            return (cum.iloc[-1] / cum.iloc[-1 - n] - 1) * 100 if len(cum) > n else None

        ytd_base = cum[cum.index < year_start]
        ret_ytd = (cum.iloc[-1] / ytd_base.iloc[-1] - 1) * 100 if not ytd_base.empty else None
        rows.append(
            {
                "factor": factor,
                "ret_1d": _ret(1),
                "ret_1w": _ret(5),
                "ret_1m": _ret(21),
                "ret_ytd": ret_ytd,
            }
        )
    df = pd.DataFrame(rows)
    df["as_of"] = fr["as_of"].iloc[0]
    df["return_basis"] = PRICE_RETURN_BASIS
    df["execution_rule"] = FACTOR_EXECUTION_RULE
    df["calculation_version"] = RETURN_CALCULATION_VERSION
    print("[factor_current]")
    print(df.to_string(index=False))
    return df


def build_factor_pct_ticker():
    """종목별 팩터 백분위 (0-100) 스냅샷 [ticker, momentum, value, size, lowvol].

    백분위 高 = 팩터 롱 방향(고모멘텀/저평가/소형/저변동). 유동성 유니버스 내 순위.
    _factor_scores와 같은 정의를 쓰되 최신 거래일 단면만 취한다.
    브리프 재료이자, Lambda /factor-exposure의 520일 로드를 대체한다.
    """
    try:
        start = (pd.Timestamp.today() - pd.Timedelta(days=520)).strftime("%Y-%m-%d")
        px = qdata_api.load_krx_prices(start=start, columns=["adj_close", "mktcap"])
        P = px.pivot(index="date", columns="ticker", values="adj_close").sort_index()
        M = px.pivot(index="date", columns="ticker", values="mktcap").sort_index()
        del px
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
        df = pd.DataFrame({f: (scores[f].where(liquid).rank(pct=True) * 100) for f in FACTOR_NAMES})
        df = df.dropna(how="all").reset_index().rename(columns={"index": "ticker"})
        df.columns.name = None
        df["as_of"] = pd.Timestamp(last).strftime("%Y-%m-%d")
        print(f"[factor_pct_ticker] {len(df)} 종목, as_of={df['as_of'].iloc[0]}")
        return df
    except Exception:
        print("[warn] factor_pct_ticker 실패 (비중단):", file=sys.stderr)
        traceback.print_exc()
        return None


def build_spotlight():
    """오늘의 신호 종목 — 전시장 스캔 그룹 3종 (선정 로직: module/spotlight.py).

    수급·가격 필드는 flows_signals 스냅샷(유동성 유니버스, 스팩 제외)을 쓰고, 52주 신고가
    근접 상태만 최근 800일(달력) adj_close 패널로 별도 계산한다 — hold_days는
    창 길이에서 포화되므로 표시는 "N일+"로 읽는다. 실측치(기준선 대비)는 넣지
    않는다 — 그 뺄셈은 서빙 시점에 signal_stats가 signal_study와 조인해서 한다.
    """
    try:
        flows_sig = _cache.get("flows_signals")
        if flows_sig is None:
            flows_sig = build_flows_signals()
        frgn = flows_sig[flows_sig["investor"] == "frgn"]

        start = (pd.Timestamp.today() - pd.Timedelta(days=800)).strftime("%Y-%m-%d")
        px = qdata_api.load_krx_prices(start=start, columns=["adj_close", "volume"])
        P = px.pivot(index="date", columns="ticker", values="adj_close").sort_index()
        V = px.pivot(index="date", columns="ticker", values="volume").reindex_like(P)
        del px

        near = spotlight.near_high_state(P)
        del P
        # 거래정지·무거래 제외 — build_signal_study의 당일 거래량 조건과 동일 기준
        active = spotlight.active_tickers(V)
        del V
        n_halted = int((~frgn["ticker"].isin(active)).sum())
        if n_halted:
            print(f"[spotlight] 거래정지·무거래 {n_halted}종목 제외 (당일 거래량 0)")
        frgn = frgn[frgn["ticker"].isin(active)]
        df, dropped = spotlight.select_spotlight(frgn, near)
        for g, n in dropped.items():  # 조용한 절삭 금지
            print(f"[spotlight] {g}: 상한 {spotlight.CAP_PER_GROUP} 적용, {n}종목 잘림")
        if df.empty:
            print("[spotlight] 후보 0 — 저장 생략 (전일 파일 유지)", file=sys.stderr)
            return None
        df["as_of"] = _as_of()
        print(f"[spotlight] {len(df)} rows, as_of={df['as_of'].iloc[0]}")
        return df
    except Exception:
        print("[warn] spotlight 실패 (비중단):", file=sys.stderr)
        traceback.print_exc()
        return None


def build_asset_coverage() -> pd.DataFrame:
    """검색·TOP·사용자 상태가 단일 마스터에 완전히 연결되는지 발행 전 검사한다."""
    master = storage.read_parquet("asset_master.parquet")
    as_of = pd.Timestamp.now(tz="Asia/Seoul").isoformat()
    reports = []

    kr = qdata_api.load_krx_stock_master()
    kr_master = master[master["iso_code"].eq("KR")]
    reports.append(
        asset_master.assert_ticker_coverage(kr_master, "qdata_krx_stock_master", kr["ticker"])
    )
    for label, parts in (
        ("flows_top", ("insight", "flows_top.parquet")),
        ("flows_signals", ("insight", "flows_signals.parquet")),
        ("spotlight", ("insight", "spotlight.parquet")),
        ("intraday", ("kr_intraday_latest.parquet",)),
        ("intraday_etf", ("kr_intraday_etf_latest.parquet",)),
    ):
        if storage.exists(*parts):
            df = storage.read_parquet(*parts, columns=["ticker"])
            reports.append(asset_master.assert_ticker_coverage(kr_master, label, df["ticker"]))

    available_ids = set(master["meta_id"].astype(int))
    for label, parts in (
        ("holdings", ("holdings.parquet",)),
        ("watchlist", ("watchlist.parquet",)),
        ("portfolio_universe", ("portfolio", "universe.parquet")),
    ):
        if not storage.exists(*parts):
            continue
        df = storage.read_parquet(*parts, columns=["meta_id"])
        requested = {int(value) for value in df["meta_id"].dropna()}
        missing = sorted(requested - available_ids)
        if missing:
            raise ValueError(
                f"{label} meta_id가 자산 마스터에 없음: {len(missing)}/{len(requested)} "
                f"{missing[:30]}"
            )
        reports.append({"dataset": label, "requested": len(requested), "missing": 0})

    out = pd.DataFrame(reports)
    out["as_of"] = as_of
    return out


def _tracked_assets() -> pd.DataFrame:
    """보유·관심 종목을 통합 마스터에 연결한다.

    두 목록에 모두 있는 종목은 portfolio scope를 우선한다.
    """
    scopes: dict[int, str] = {}
    held = (
        portfolio_ledger.current_positions()
        if portfolio_ledger.has_events()
        else holdings.list_items()
    )
    for value in held.get("meta_id", pd.Series(dtype="int64")).dropna():
        scopes[int(value)] = "portfolio"
    watched = watchlist.list_items()
    for value in watched.get("meta_id", pd.Series(dtype="int64")).dropna():
        scopes.setdefault(int(value), "watchlist")

    columns = ["meta_id", "ticker", "name", "iso_code", "scope"]
    if not scopes:
        return pd.DataFrame(columns=columns)
    master = meta.meta_df()[["meta_id", "ticker", "name", "iso_code"]].drop_duplicates(
        "meta_id"
    )
    master = master[master["meta_id"].isin(scopes)].copy()
    master["scope"] = master["meta_id"].map(scopes)
    missing = sorted(set(scopes) - set(master["meta_id"].astype(int)))
    if missing:
        raise ValueError(
            f"external_events 추적 meta_id가 통합 종목 마스터에 없음: {missing[:30]}"
        )
    return master.reindex(columns=columns)


def _previous_external_events() -> pd.DataFrame:
    try:
        return storage.read_parquet("insight", "external_events.parquet")
    except (FileNotFoundError, OSError):
        return external_events.empty_events()


def _read_or_empty(parts: tuple[str, ...], columns: list[str]) -> pd.DataFrame:
    try:
        return storage.read_parquet(*parts)
    except (FileNotFoundError, OSError):
        return pd.DataFrame(columns=columns)


def build_earnings_hub() -> pd.DataFrame | None:
    """주요 기업 + 내 종목 Earnings 일정·실적을 누적 발행한다.

    유니버스는 통합 앱 마스터의 현재 시총과 qdata 활성 US 보통주·ADR 참조축을
    정확히 조인한다. 공급원 실패 시 현재 유니버스·상태표는 갱신하지만 마지막
    정상 이벤트 파일은 보존한다.
    """
    now = pd.Timestamp.now(tz="Asia/Seoul")
    available_at = now.isoformat()
    today = now.date()
    qdata_settings.lake_root()

    universe, universe_coverage = earnings.build_universe(
        meta.meta_df(),
        qdata_api.load_us_tickers(active=True),
        _tracked_assets(),
        leader_count=50,
    )
    storage.write_parquet(universe, "insight", "earnings_universe.parquet")

    history_path = ("insight", "earnings_universe_history.parquet")
    universe_history = _read_or_empty(history_path, earnings.UNIVERSE_COLUMNS)
    snapshot = universe.copy()
    snapshot["snapshot_date"] = today.isoformat()
    snapshot["snapshot_at"] = available_at
    if not universe_history.empty and "snapshot_date" not in universe_history.columns:
        universe_history["snapshot_date"] = None
        universe_history["snapshot_at"] = None
    universe_history = (
        snapshot.copy()
        if universe_history.empty
        else pd.concat([universe_history, snapshot], ignore_index=True)
    )
    universe_history = universe_history.drop_duplicates(
        ["snapshot_date", "meta_id"], keep="last"
    ).sort_values(["snapshot_date", "marketcap_rank"])
    storage.write_parquet(
        universe_history, "insight", "earnings_universe_history.parquet"
    )

    previous = _read_or_empty(
        ("insight", "earnings_events.parquet"), earnings.EVENT_COLUMNS
    )
    previous_revisions = _read_or_empty(
        ("insight", "earnings_revisions.parquet"), earnings.REVISION_COLUMNS
    )
    source_path = ("insight", "earnings_source.parquet")

    def write_source(status: str, message: str, fetch_coverage: dict | None = None):
        row = {
            "provider": "finnhub",
            "label": "Finnhub Earnings + SEC Results",
            "official_provider": "sec",
            "status": status,
            "data_as_of": today.isoformat() if status == "ok" else None,
            "available_at": available_at,
            "coverage": json.dumps(
                {"universe": universe_coverage, "fetch": fetch_coverage or {}},
                ensure_ascii=False,
                sort_keys=True,
            ),
            "message": message,
            "universe_total": universe_coverage["universe_total"],
            "market_leaders": universe_coverage["market_leaders"],
            "tracked_us": universe_coverage["requested_tracked_us"],
            "matched_tracked_us": universe_coverage["matched_tracked_us"],
            "reference_match_pct": universe_coverage["reference_match_pct"],
            "cik_coverage_pct": universe_coverage["cik_coverage_pct"],
        }
        storage.write_parquet(pd.DataFrame([row]), *source_path)

    api_key = os.environ.get("FINNHUB_API_KEY", "").strip()
    if not api_key:
        write_source(
            "configuration_required",
            "FINNHUB_API_KEY가 없어 마지막 정상 Earnings 데이터를 보존했습니다.",
        )
        return None
    try:
        current, finnhub_coverage = earnings.fetch_finnhub_calendar(
            api_key,
            universe,
            today - timedelta(days=31),
            today + timedelta(days=180),
            available_at,
        )
        merged, revisions = earnings.merge_history(
            previous,
            current,
            previous_revisions,
            available_at=available_at,
        )
        try:
            merged, sec_coverage = earnings.enrich_sec_result_filings(
                merged,
                qdata_settings.contact_email(),
                today - timedelta(days=31),
                today,
                available_at,
            )
            sec_message = (
                f" · SEC 공식 결과 {sec_coverage['events_enriched']}건 연결"
                f" · 공식 수치 {sec_coverage.get('official_actuals_extracted', 0)}건"
            )
        except (external_events.ProviderUnavailable, RuntimeError) as exc:
            sec_coverage = {
                "status": "unavailable",
                "error": f"{type(exc).__name__}: {exc}",
            }
            sec_message = " · SEC 공식 결과 확인 실패(기존 링크 보존)"
        storage.write_parquet(revisions, "insight", "earnings_revisions.parquet")
        write_source(
            "ok",
            (
                f"주요 기업·내 종목 {len(universe)}개 중 현재 창 이벤트 "
                f"{len(current)}건{sec_message}"
            ),
            {"finnhub": finnhub_coverage, "sec_results": sec_coverage},
        )
        return merged
    except external_events.ProviderUnavailable as exc:
        write_source(
            "preserved" if not previous.empty else "unavailable",
            f"{exc} — 마지막 정상 Earnings 데이터를 보존했습니다.",
        )
        print(f"[warn] earnings_events: {exc}", file=sys.stderr)
        return None
    except Exception as exc:  # noqa: BLE001
        write_source(
            "preserved" if not previous.empty else "unavailable",
            f"{type(exc).__name__}: 갱신 실패 — 마지막 정상 Earnings 데이터를 보존했습니다.",
        )
        print("[warn] earnings_events: unexpected failure", file=sys.stderr)
        traceback.print_exc()
        return None


def _earnings_hub_action_events(
    assets: pd.DataFrame, start, end
) -> external_events.ProviderResult | None:
    """정상 발행된 Hub를 Action Center의 내 종목 이벤트로 투영한다."""
    try:
        source = storage.read_parquet("insight", "earnings_source.parquet")
        hub = storage.read_parquet("insight", "earnings_events.parquet")
    except (FileNotFoundError, OSError):
        return None
    if source.empty or str(source.iloc[-1].get("status")) != "ok":
        return None

    tracked_ids = set(
        assets.loc[assets["iso_code"].eq("US"), "meta_id"].dropna().astype(int)
    )
    data_as_of = str(source.iloc[-1].get("data_as_of"))
    if not tracked_ids:
        return external_events.ProviderResult(
            external_events.empty_events(), "0 tracked US assets", data_as_of
        )
    if hub.empty:
        return external_events.ProviderResult(
            external_events.empty_events(),
            f"{len(tracked_ids)} tracked US assets",
            data_as_of,
            "Finnhub 공식 API · 현재 창 이벤트 0건",
        )

    selected = hub[hub["meta_id"].isin(tracked_ids)].copy()
    dates = pd.to_datetime(selected["release_date"], errors="coerce").dt.date
    selected = selected[dates.between(start, end, inclusive="both")]
    # Keep Action Center's official fallback/basis identical to Earnings Hub.
    from app.routers.earnings import _resolve_actuals

    selected = _resolve_actuals(selected)
    known_on = (
        pd.to_datetime(selected["available_at"], utc=True).dt.tz_convert("America/New_York").dt.date
    )
    future = pd.to_datetime(selected["release_date"]).dt.date > known_on
    selected.loc[
        future, ["eps_actual", "eps_surprise_pct", "revenue_actual", "revenue_surprise_pct"]
    ] = None
    selected.loc[future, "lifecycle"] = "scheduled"
    rows = []
    upcoming = reported = 0
    timing_labels = {
        "bmo": "미국장 개장 전",
        "amc": "미국장 마감 후",
        "dmh": "미국장 거래 중",
        "tbd": "발표 시각 미정",
    }
    for row in selected.itertuples(index=False):
        is_reported = row.lifecycle == "reported"
        reported += int(is_reported)
        upcoming += int(not is_reported)
        period = " ".join(
            part
            for part in (
                str(int(row.fiscal_year)) if pd.notna(row.fiscal_year) else "",
                f"Q{int(row.fiscal_quarter)}" if pd.notna(row.fiscal_quarter) else "",
            )
            if part
        )
        detail = [f"{period} 실적" if period else "실적"]
        if pd.notna(row.eps_actual):
            eps = f"EPS actual {float(row.eps_actual):g}"
            if pd.notna(row.eps_estimate):
                eps += f" / estimate {float(row.eps_estimate):g}"
                if pd.notna(row.eps_surprise_pct):
                    eps += f" ({float(row.eps_surprise_pct):+.1f}%)"
            detail.append(eps)
        elif pd.notna(row.eps_estimate):
            detail.append(f"EPS estimate {float(row.eps_estimate):g}")
        actual_money = external_events._money(row.revenue_actual)
        estimate_money = external_events._money(row.revenue_estimate)
        if actual_money:
            revenue = f"Revenue actual {actual_money}"
            if estimate_money:
                revenue += f" / estimate {estimate_money}"
            detail.append(revenue)
        elif estimate_money:
            detail.append(f"Revenue estimate {estimate_money}")
        detail.append(timing_labels.get(str(row.release_timing), "발표 시각 미정"))
        if not is_reported:
            detail.append("공급자가 회사 확정 여부를 구분하지 않아 Projected로 표시")
        rows.append(
            {
                "event_key": f"finnhub:earnings:{row.ticker}:{row.release_date}",
                "kind": "event",
                "category": "earnings",
                "market": "US",
                "scope": row.scope,
                "severity": "high" if row.scope == "portfolio" else "medium",
                "title": f"{row.name or row.ticker} Earnings",
                "detail": " · ".join(detail),
                "link": row.stock_link,
                "meta_id": int(row.meta_id),
                "ticker": row.ticker,
                "name": row.name,
                "occurred_at": row.release_date,
                "available_at": row.available_at,
                "data_as_of": row.data_as_of,
                "scheduled_for": row.release_date,
                "source": "finnhub_earnings",
                "event_status": "observed" if is_reported else "projected",
                "result_summary": external_events.earnings_result_summary(
                    {**row._asdict(), "period": period},
                    source=(
                        "Finnhub · SEC"
                        if row.actual_reconciliation_status == "official_only"
                        else "Finnhub"
                    ),
                ),
            }
        )
    events = pd.DataFrame(rows).reindex(columns=external_events.EVENT_COLUMNS)
    return external_events.ProviderResult(
        events,
        f"{len(tracked_ids)} tracked US assets",
        data_as_of,
        f"Finnhub 공식 API · 예정 {upcoming}건 / 발표 {reported}건",
    )


def build_external_events() -> pd.DataFrame:
    """외부 일정·실제 공시를 공급원별 fail-soft 계약으로 발행한다.

    FRED와 FOMC는 공식 게시 일정만 미래 이벤트로 허용한다. DART와 SEC는 실제
    접수일 이후의 observed 이벤트만 만든다. Earnings는 Finnhub 공식 API를 우선하고,
    키가 없을 때만 기존 Massive 권한을 확인한다. 둘 다 사용할 수 없으면 상태를
    명시하고 Earnings 날짜를 추정하지 않는다.
    """
    now = pd.Timestamp.now(tz="Asia/Seoul")
    available_at = now.isoformat()
    today = now.date()
    macro_end = today + timedelta(days=180)
    filing_start, filing_end = external_events.recent_window(today)
    assets = _tracked_assets()
    previous = _previous_external_events()

    # qdata settings가 현재 작업 디렉터리의 quant-data/.env도 읽게 한다.
    qdata_settings.lake_root()

    def fred():
        key = qdata_settings.fred_api_key()
        result = external_events.fetch_fred_events(
            key, today - timedelta(days=7), macro_end, available_at
        )
        result.events = macro_event_results.enrich_fred_results(result.events, key, available_at)
        return result

    def fomc():
        return external_events.fetch_fomc_events(today, macro_end, available_at)

    def earnings():
        if assets[assets["iso_code"].eq("US")].empty:
            return external_events.ProviderResult(
                external_events.empty_events(), "0 tracked US assets", today.isoformat()
            )
        hub_result = _earnings_hub_action_events(assets, filing_start, macro_end)
        if hub_result is not None:
            return hub_result
        finnhub_key = os.environ.get("FINNHUB_API_KEY", "").strip()
        if finnhub_key:
            return external_events.fetch_finnhub_earnings(
                finnhub_key, assets, filing_start, macro_end, available_at
            )
        try:
            return external_events.fetch_massive_earnings(
                qdata_settings.massive_api_key(),
                assets,
                filing_start,
                macro_end,
                available_at,
            )
        except external_events.EntitlementRequired as exc:
            raise external_events.ConfigurationRequired(
                "FINNHUB_API_KEY를 등록하거나 Massive Benzinga Earnings 권한이 필요합니다"
            ) from exc

    def dart():
        if assets[assets["iso_code"].eq("KR")].empty:
            return external_events.ProviderResult(
                external_events.empty_events(), "0 tracked KR assets", today.isoformat()
            )
        key = os.environ.get("DART_API_KEY", "")
        if not key:
            raise external_events.ProviderUnavailable("DART_API_KEY가 없습니다")
        return external_events.fetch_dart_filings(
            key, assets, filing_start, filing_end, available_at
        )

    def sec():
        if assets[assets["iso_code"].eq("US")].empty:
            return external_events.ProviderResult(
                external_events.empty_events(), "0 tracked US assets", today.isoformat()
            )
        return external_events.fetch_sec_filings(
            qdata_settings.contact_email(),
            assets,
            qdata_api.load_us_tickers(active=True),
            filing_start,
            filing_end,
            available_at,
        )

    specs = [
        ("fred", "FRED Macro", {"fred"}, fred),
        ("federal_reserve", "Federal Reserve", {"federal_reserve"}, fomc),
        (
            "us_earnings",
            "US Earnings",
            {"finnhub_earnings", "massive_earnings"},
            earnings,
        ),
        ("dart", "DART Filings", {"dart"}, dart),
        ("sec", "SEC Filings", {"sec"}, sec),
    ]
    frames = []
    statuses = []

    def preserve(source_names: set[str]) -> pd.DataFrame:
        if previous.empty or "source" not in previous.columns:
            return external_events.empty_events()
        kept = previous[previous["source"].isin(source_names)].copy()
        if kept.empty or not {"scheduled_for", "occurred_at"}.issubset(kept.columns):
            return external_events.empty_events()
        dates = pd.to_datetime(
            kept["scheduled_for"].fillna(kept["occurred_at"]), errors="coerce"
        ).dt.date
        kept = kept[dates.between(filing_start, macro_end, inclusive="both")]
        if not kept.empty:
            frames.append(kept.reindex(columns=external_events.EVENT_COLUMNS))
        return kept

    for provider, label, source_names, collect in specs:
        try:
            result = collect()
            frames.append(result.events)
            statuses.append(
                {
                    "provider": provider,
                    "label": label,
                    "status": "ok",
                    "data_as_of": result.data_as_of,
                    "available_at": available_at,
                    "coverage": result.coverage,
                    "message": result.message,
                }
            )
        except external_events.ProviderUnavailable as exc:
            preserved = preserve(source_names)
            status = (
                "configuration_required"
                if isinstance(exc, external_events.ConfigurationRequired)
                else "upgrade_required"
                if isinstance(exc, external_events.EntitlementRequired)
                else "preserved"
                if not preserved.empty
                else "unavailable"
            )
            statuses.append(
                {
                    "provider": provider,
                    "label": label,
                    "status": status,
                    "data_as_of": (
                        str(preserved.get("as_of", pd.Series([None])).iloc[0])
                        if not preserved.empty
                        else None
                    ),
                    "available_at": available_at,
                    "coverage": f"이전 {len(preserved)}건 보존" if len(preserved) else None,
                    "message": str(exc),
                }
            )
            print(f"[warn] external_events {provider}: {exc}", file=sys.stderr)
        # 공급원 하나의 예상 밖 장애가 전체 캘린더를 지우면 안 된다.
        except Exception as exc:  # noqa: BLE001
            preserved = preserve(source_names)
            statuses.append(
                {
                    "provider": provider,
                    "label": label,
                    "status": "preserved" if not preserved.empty else "unavailable",
                    "data_as_of": (
                        str(preserved.get("as_of", pd.Series([None])).iloc[0])
                        if not preserved.empty
                        else None
                    ),
                    "available_at": available_at,
                    "coverage": f"이전 {len(preserved)}건 보존" if len(preserved) else None,
                    "message": f"{type(exc).__name__}: 갱신 실패",
                }
            )
            print(f"[warn] external_events {provider}: unexpected failure", file=sys.stderr)
            traceback.print_exc()

    status_frame = pd.DataFrame(statuses)
    storage.write_parquet(status_frame, "insight", "external_event_sources.parquet")
    nonempty = [frame for frame in frames if not frame.empty]
    if nonempty:
        out = pd.concat(nonempty, ignore_index=True).reindex(
            columns=external_events.EVENT_COLUMNS
        )
        out = out.drop_duplicates("event_key", keep="last")
        out = out.sort_values(["scheduled_for", "severity", "event_key"]).reset_index(
            drop=True
        )
    else:
        out = external_events.empty_events()
    out["as_of"] = today.isoformat()
    return out


# ---------------------------------------------------------------- 실행


def build_ipo_signals():
    """공모주 t01 신호·보유 (계약 ipo-live-ops) — 다음 거래일 상장 공모주의 매수/패스·지정가와
    보유의 2번째 거래일 종가 매도 예정. 결정은 quant-lab 결정 경로 사본(module.ipo_t01)이 한다."""
    from module import ipo_signals

    return ipo_signals.build(qdata_api)


_REGIME_OPTIONS = None  # main()이 CLI 옵션으로 채운다. 빌더는 인자를 받지 않으므로 전역으로 넘긴다.


def _regime_run_engine(*args, **kwargs):
    """엔진 진입점 별칭(테스트가 바꿔 끼운다). import는 호출 시점에 한다."""
    from module.regimes import engine

    return engine.run_engine(*args, **kwargs)


def _regime_evaluate(*args, **kwargs):
    """평가 실행기 진입점 별칭(테스트가 바꿔 끼운다). import는 호출 시점에 한다."""
    from module.regimes.evaluate import runner

    return runner.evaluate_all(*args, **kwargs)


# 엔진·평가가 쓰지 않고 남기는 예비 시간(R7) — 종합·원장 쓰기 몫. 둘 다 예산 − max(20초, 예산의 10%)에서 멈춘다
_REGIME_RESERVE_MIN_S = 20.0
_REGIME_RESERVE_SHARE = 0.10


def _regime_reserve(budget_s: float) -> float:
    return max(_REGIME_RESERVE_MIN_S, _REGIME_RESERVE_SHARE * budget_s)


def _regime_now(now) -> pd.Timestamp:
    """회차 시각(KST tz-aware). None이면 지금, naive면 KST로 본다. 엔진의 입력 상한(R36)·평가 computed_at·보드 built_at·
    원장 날짜가 모두 이 시각 하나를 쓴다."""
    stamp = pd.Timestamp.now(tz="Asia/Seoul") if now is None else pd.Timestamp(now)
    if stamp.tzinfo is None:
        return stamp.tz_localize("Asia/Seoul")
    return stamp.tz_convert("Asia/Seoul")


def _one_line(message) -> str:
    return " ".join(str(message).splitlines())


def _git_head() -> str | None:
    """레포 루트의 git HEAD. 어떤 이유로든 알 수 없으면 None."""
    try:
        root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=5,
        )
        sha = out.stdout.strip()
        return sha if out.returncode == 0 and sha else None
    except Exception:
        return None


def _regime_options(mode: str, budget_s: int, reason: str | None):
    from module.regimes.engine import RunOptions

    return RunOptions(
        mode=mode,
        budget_s=budget_s,
        reason=reason,
        now=None,
        host=socket.gethostname(),
        commit=_git_head(),
    )


_REGIME_RESULT_COLUMNS = [
    "model_id",
    "region",
    "model_version",
    "cadence",
    "status",
    "message",
    "last_decision_date",
    "last_ref_period",
    "history_changed_rows",
    "inputs_as_of",
]


def _regime_as_of(rows: list[dict]) -> str | None:
    """Data Trust as_of. 일간 단위 중 ok인 것의 last_ref_period 최솟값, 없으면 ok 전체의 최댓값."""
    ok = [r for r in rows if r.get("status") == "ok" and r.get("last_ref_period")]
    daily = [r["last_ref_period"] for r in ok if r.get("cadence") == "daily"]
    if daily:
        return min(daily)
    if ok:
        return max(r["last_ref_period"] for r in ok)
    return None


# 요약 줄의 칸 → 그 칸에 세는 단위 상태 (skip 회차의 단위는 "skipped")
_REGIME_SUMMARY = (
    ("ok", ("ok",)),
    ("pending", ("rebuild_pending", "checkpoint")),
    ("failed", ("failed",)),
    ("input_missing", ("input_missing",)),
    ("skipped", ("skipped_budget", "skipped")),
)


def _log_regime_units(mode: str, rows: list[dict], started: float) -> None:
    """파이프라인 로그에 단위마다 한 줄, 끝에 요약 한 줄. flush해서 회차가 끊겨도 앞줄이 남는다."""
    for r in rows:
        message = " ".join(str(r.get("message")).splitlines())  # 여러 줄 메시지도 한 줄로
        print(
            f"regime_lab {mode} {r.get('model_id')}/{r.get('region')} {r.get('status')} "
            f"last_ref={r.get('last_ref_period')} msg={message}",
            flush=True,
        )
    counts = " · ".join(
        f"{label} {sum(1 for r in rows if r.get('status') in statuses)}"
        for label, statuses in _REGIME_SUMMARY
    )
    print(f"regime_lab {mode}: {counts} · elapsed {time.monotonic() - started:.1f}s", flush=True)


def _regime_skipped_rows(models, run: dict | None, reason: str | None) -> list[dict]:
    """skip 회차의 단위별 로그 행 — 등록된 모델·지역마다 하나.

    last_ref는 엔진이 보존하는 run.json 단위 기록의 값이다."""
    units = (run or {}).get("units") or {}
    return [
        {
            "model_id": model.spec.id,
            "region": region,
            "status": "skipped",
            "message": reason,
            "last_ref_period": (units.get(f"{model.spec.id}/{region}") or {}).get(
                "last_ref_period"
            ),
        }
        for model in sorted(models, key=lambda m: m.spec.id)
        for region in sorted(set(model.spec.regions))
    ]


def _regime_evaluation(models, loader, store, deadline: float, now) -> list[str]:
    """재구축 회차의 평가(엔진 뒤·종합 앞). 단위마다 한 줄과 요약 한 줄을 남긴다.

    단위 실패·예산 소진은 실행기가 단위마다 격리하고 이전 evaluation.json을 남긴다. 실행기 자체가 예외를 내면(감사
    파일을 읽지 못하는 등) 그 사유를 돌려준다 — 종합은 그래도 이전 평가로 이어서 한다."""
    from module.regimes.evaluate.gate import load_audits

    began = time.monotonic()
    try:
        audits = load_audits()
        rows = _regime_evaluate(models, loader, store, audits, deadline, time.monotonic, now=now)
    except Exception as exc:
        traceback.print_exc()
        message = f"{type(exc).__name__}: {exc}"
        print(f"regime_lab evaluate failed msg={_one_line(message)}", flush=True)
        return [f"평가 실패 — {message}"]
    for r in rows:
        print(
            f"regime_lab evaluate {r['model_id']}/{r['region']} {r['status']} "
            f"guard={r['guard']} msg={_one_line(r['message'])}",
            flush=True,
        )
    counts = " · ".join(
        f"{label} {sum(1 for r in rows if r['status'] == status)}"
        for label, status in (("ok", "ok"), ("failed", "failed"), ("skipped", "skipped_budget"))
    )
    print(f"regime_lab evaluate: {counts} · elapsed {time.monotonic() - began:.1f}s", flush=True)
    return []


def _regime_badge_audits() -> tuple[list | None, list[str]]:
    """보드 배지가 볼 누수 감사 기록(E0.6 표시, R59 — 평가 뒤에 들어온 fail 기록도 그날 보드·원장에 반영한다).

    (기록, 실패 사유 목록)을 돌려준다. 읽지 못하면 (None, [사유]) — 종합은 측정 배지를 하나도 내지 않고(관문은 닫힌
    쪽으로 실패한다) 이어 가며, 회차는 모든 단계 뒤에 실패로 낸다. 원장은 그 보드로 쓴다."""
    from module.regimes.evaluate.gate import load_audits

    try:
        return load_audits(), []
    except Exception as exc:
        traceback.print_exc()
        message = f"{type(exc).__name__}: {exc}"
        print(f"regime_lab audits failed msg={_one_line(message)}", flush=True)
        return None, [f"감사 기록 실패 — {message}"]


def _regime_synthesis(models, loader, store, now, audits=()) -> tuple[dict | None, list[str]]:
    """지역마다 보드·일간 상태·국면 지도·지수 종가를 쓴다(증분·재구축 모두, R7·R8).

    ({지역: 보드} 또는 None, 실패 사유 목록)을 돌려준다. run.json이 없으면 보일 단위 기록이 없어 건너뛴다(None).
    한 지역이 실패해도 다른 지역은 쓴다 — 실패한 지역은 이전 파일이 그대로 남는다. audits는 보드 배지의 감사 기록이다."""
    run = store.read_run()
    if run is None:
        print("regime_lab synthesis skipped — run.json 없음", flush=True)
        return None, []
    specs = [model.spec for model in models]
    boards, problems = {}, []
    for region in sorted({region for spec in specs for region in spec.regions}):
        try:
            boards[region] = _regime_synthesize_region(
                region, specs, run, loader, store, now, audits
            )
        except Exception as exc:
            traceback.print_exc()
            message = f"{type(exc).__name__}: {exc}"
            print(f"regime_lab synthesis {region} failed msg={_one_line(message)}", flush=True)
            problems.append(f"종합 {region} 실패 — {message}")
    return boards, problems


def _regime_synthesize_region(region: str, specs, run: dict, loader, store, now, audits=()) -> dict:
    """한 지역의 종합 산출물을 모두 만든 뒤 쓴다(지수 종가 → 일간 상태 → 지도 → 보드). 보드를 돌려준다.

    지역 지수는 엔진과 같은 시점 상한 로더로 읽는다(R8·R36). 없으면(InputMissing) 종가 파일을 쓰지 않고 약세장 음영도
    없다 — 지도 음영의 bear_markets_available이 False라 "판정 못함"이 남는다(R57, 이전 회차 종가 파일과 무관).
    약세장 연표 계산(q4_events·음영 조립)이 실패해도 음영만 그렇게 두고 추적을 남긴 뒤 지역 종합은 이어 간다 — 음영
    하나로 보드·일간 상태·지도·원장을 잃지 않는다(회차 실패가 아니다)."""
    from module.regimes import reference, synthesis
    from module.regimes.evaluate.runner import ASSETS
    from module.regimes.evaluate.signals import q4_events
    from module.regimes.pit.loaders import InputMissing

    timelines, evaluations = {}, {}
    for spec in specs:
        if region not in spec.regions:
            continue
        timeline = store.read_timeline(spec.id, region)
        if timeline is not None:
            timelines[spec.id] = timeline
        evaluation = store.read_evaluation(spec.id, region)
        if evaluation is not None:
            evaluations[spec.id] = evaluation
    try:
        price = loader.load(ASSETS[region])
    except InputMissing:
        price = None
    recessions, cycles = reference.recession_spans(region), reference.load_cycles(region)
    official = None
    if price is not None:
        try:
            official = synthesis.official_spans(recessions, cycles, q4_events(price, region))
        except Exception as exc:
            traceback.print_exc()
            message = _one_line(f"{type(exc).__name__}: {exc}")
            print(f"regime_lab synthesis {region} bear_markets failed msg={message}", flush=True)
    if official is None:  # 지수가 없거나 약세장 연표를 정하지 못했다 — 판정 못함(R57)
        official = synthesis.official_spans(recessions, cycles, None)
    board = synthesis.build_board(
        region, specs, run, timelines, evaluations, built_at=now.isoformat(), audits=audits
    )
    states = synthesis.build_states_daily(region, specs, timelines, as_of=now, run=run)
    maps = synthesis.build_map(region, states, specs, official, as_of=now)
    prices = synthesis.build_prices(price) if price is not None else None
    if prices is not None:
        store.write_prices(region, prices)
    store.write_states_daily(region, states)
    store.write_map(region, maps)
    store.write_board(region, board)
    summaries = board["summaries"].values()
    print(
        f"regime_lab synthesis {region} rows={len(board['rows'])} "
        f"counted={sum(s['n_models'] for s in summaries)} "
        f"excluded={sum(len(s['excluded']) for s in summaries)} states={len(states)} "
        f"prices={'input_missing' if prices is None else len(prices)}",
        flush=True,
    )
    return board


def _regime_ledger(store, boards: dict | None, complete: bool, now, options) -> list[str]:
    """증분 회차의 원장 = 방금 만든 보드의 그날 스냅샷(schema board-v1, R9). 같은 날 파일이 있으면 덮어쓰지 않는다.

    보드가 없거나(run.json 없음) 종합하지 못한 지역이 있으면 쓰지 않는다 — 원장은 그날 한 번만 쓰므로 일부 지역만
    남기지 않고, 고친 뒤 같은 날 다시 돌리면 쓴다."""
    from module.regimes import synthesis

    day = now.date()
    if boards is None:
        return []
    if not complete:
        print(f"regime_lab ledger {day} not written — 종합하지 못한 지역이 있다", flush=True)
        return []
    snapshot = synthesis.ledger_snapshot(
        boards,
        day=day,
        recorded_at=pd.Timestamp.now(tz="Asia/Seoul").isoformat(),
        host=options.host,
        commit=options.commit,
    )
    try:
        written = store.write_ledger(day, snapshot)
    except Exception as exc:
        traceback.print_exc()
        message = f"{type(exc).__name__}: {exc}"
        print(f"regime_lab ledger {day} failed msg={_one_line(message)}", flush=True)
        return [f"원장 실패 — {message}"]
    outcome = "written" if written else "exists — 그날 원장은 덮어쓰지 않는다"
    print(f"regime_lab ledger {day} {outcome}", flush=True)
    return []


def build_regime_lab() -> pd.DataFrame | None:
    """국면 모델 랩 한 회차. 단위별 결과표(model_id·region·status·...·as_of)를 돌려준다.

    순서(설계 §8.5~8.7, R7): 엔진(write_ledger=False) → 재구축이면 평가 → 종합 → 증분이면 원장. 산출물 본체는
    APP_DATA/regimes/v1/에 직접 쓴다 — 엔진이 timeline·run.json을, 평가 실행기가 evaluation.json을, 종합이 지역마다
    board·states_daily·map·prices를 쓰고, 원장은 방금 만든 보드의 그날 스냅샷이다. 이 함수의 반환값은 data_status 행과
    운영 상태표를 위한 것이다.

    - 회차 시각 now 하나(None이면 지금)를 모두가 쓴다. 입력은 available_at ≤ now까지 자른 같은 로더(CappedLoader)로
      읽는다(R36).
    - 예산: 엔진과 평가는 시작 + 예산 − max(20초, 예산의 10%)에서 멈춘다(평가는 엔진이 남긴 시간을 쓴다). 남은 예비는
      종합·원장 쓰기 몫이다(R7).
    - 재구축에 대기 단위가 없어 엔진이 []를 돌려줘도 평가와 종합은 돈다(R7).
    - 평가 실행기·종합·원장 쓰기가 실패하면 나머지 단계를 마친 뒤 RuntimeError(main이 error로 기록하고 종료
      코드 1). 종합은 지역마다 따로라, 실패한 지역은 이전 파일이 남고 그날 원장은 쓰지 않는다.
    - 보드 배지는 종합 때 읽은 누수 감사 기록으로 관문을 다시 본다(R59). 그 기록을 읽지 못하면 측정 배지 없이
      종합·원장을 마친 뒤 RuntimeError다.

    as_of는 설계 §8.6의 "가장 느린 입력" 문구를 좁힌 것이다: 일간 명세 단위 중 ok인 것의
    last_ref_period 최솟값(일간이 없으면 ok 전체의 최댓값, 그것도 없으면 None). 월간 입력의
    기준월(예: 2026-10)을 섞으면 Data Trust의 세션 경과 판정이 상시 경고가 되기 때문이다.
    월간 입력의 기준월은 run.json·API가 단위별로 보인다.

    - 정상(ok) 단위가 하나도 없으면: 실패(failed)가 없으면 None(preserved), 있으면 RuntimeError
      (main이 error로 기록하고 종료 코드 1). 일부만 실패해도 ok가 있으면 정상 표를 돌려준다.
    - skip: 엔진만 호출(사유를 run.json에 남김)하고 None → data_status는 preserved.
    - rebuild인데 대기 단위가 없어 엔진이 []를 돌려주면 이전 run.json 단위 기록으로 같은 모양의
      표를 만들어 ok·as_of를 유지한다(토요일 회차가 "이전 파일 보존" 경고를 남기지 않게). 로그에
      `regime_lab rebuild: nothing pending — statuses carried from run.json`을 먼저 남긴다.
      이전 run.json이 없으면 None.
    - 어느 모드든 파이프라인 로그에 단위마다 `regime_lab {mode} {id}/{region} {status} last_ref=…
      msg=…` 한 줄과 요약 `regime_lab {mode}: ok n · pending n · failed n · input_missing n ·
      skipped n · elapsed …s`를 남긴다(None·RuntimeError로 끝나는 경로 포함). 이어서 평가 단위
      `regime_lab evaluate {id}/{region} {status} guard=… msg=…`와 요약, 지역마다 `regime_lab synthesis
      {지역} rows=… counted=… excluded=… states=… prices=…`, 증분이면 `regime_lab ledger {날짜} …`를 남긴다.
    """
    from dataclasses import replace

    from module.regimes.pit.loaders import CappedLoader, QdataLoader
    from module.regimes.registry import all_models
    from module.regimes.store import RegimeStore

    started = time.monotonic()
    options = _REGIME_OPTIONS or _regime_options("incremental", 240, None)
    store = RegimeStore()
    models = all_models()
    if options.mode == "skip":
        # 로그의 last_ref는 엔진이 보존하는 단위 기록이다. 엔진보다 먼저 읽는다 — 엔진도 같은
        # 파일을 먼저 읽어 실패 조건이 같다. 엔진 뒤에 다시 읽으면 skip을 기록하고도 로그용 읽기
        # 하나 때문에 error가 될 수 있다
        rows = _regime_skipped_rows(models, store.read_run(), options.reason)
        _regime_run_engine(models, QdataLoader(), store, options)
        _log_regime_units(options.mode, rows, started)
        return None
    now = _regime_now(options.now)
    loader = CappedLoader(QdataLoader(), now)  # 엔진·평가·종합이 같은 시점 보기를 쓴다(R36)
    deadline = started + max(0.0, options.budget_s - _regime_reserve(options.budget_s))
    engine_options = replace(
        options, now=now, write_ledger=False, budget_s=max(0.0, deadline - time.monotonic())
    )
    results = _regime_run_engine(models, loader, store, engine_options)
    rows = [{c: getattr(r, c) for c in _REGIME_RESULT_COLUMNS} for r in results]
    if not rows and options.mode == "rebuild":
        print(
            f"regime_lab {options.mode}: nothing pending — statuses carried from run.json",
            flush=True,
        )
        run = store.read_run() or {}
        rows = [
            {c: rec.get(c) for c in _REGIME_RESULT_COLUMNS}
            for _, rec in sorted((run.get("units") or {}).items())
        ]
    _log_regime_units(options.mode, rows, started)
    problems = []
    if options.mode == "rebuild":  # 보드 배지가 방금 계산한 평가를 읽게 종합 앞에 둔다
        problems += _regime_evaluation(models, loader, store, deadline, now)
    audits, audit_problems = _regime_badge_audits()
    problems += audit_problems
    boards, failures = _regime_synthesis(models, loader, store, now, audits or ())
    problems += failures
    if options.mode == "incremental":
        problems += _regime_ledger(store, boards, not failures, now, options)
    if problems:
        raise RuntimeError(f"regime_lab: {' · '.join(problems)}")
    if not any(r.get("status") == "ok" for r in rows):
        failed = sum(1 for r in rows if r.get("status") == "failed")
        if failed:
            raise RuntimeError(f"regime_lab: 정상 단위 없음 — 실패 {failed}개")
        return None  # 정상 단위가 없으면 data_status를 ok로 만들지 않고 이전 파일을 보존한다
    df = pd.DataFrame(rows, columns=_REGIME_RESULT_COLUMNS)
    df["inputs_as_of"] = df["inputs_as_of"].map(lambda d: json.dumps(d or {}, sort_keys=True))
    df["as_of"] = _regime_as_of(rows)
    return df


BUILDERS = [
    ("asset_master.parquet", build_asset_master, {}),  # qdata 유일 원천 + 안정 ID
    ("us_prices.parquet", build_us_prices, {"row_group_size": 100_000}),  # P0: US 가격 앱 추출
    ("insight/regime_asset_perf.parquet", build_regime_asset_perf, {}),
    ("insight/regime_base_rates.parquet", build_regime_base_rates, {}),  # 조건부 기준률 (앱 화면 전용)
    ("insight/flows_summary.parquet", build_flows_summary, {}),
    ("insight/flows_top.parquet", build_flows_top, {}),
    ("insight/flows_by_ticker.parquet", build_flows_by_ticker, {"row_group_size": 100_000}),
    ("insight/breadth_daily.parquet", build_breadth_daily, {}),
    ("insight/flows_signals.parquet", build_flows_signals, {}),
    ("insight/flows_brief.parquet", build_flows_brief, {"row_group_size": 1}),  # 투자자 수급 브리프
    ("insight/etf_flows.parquet", build_etf_flows, {}),  # 국내 ETF 주간 자금흐름
    ("insight/index_position.parquet", build_index_position, {}),  # 지수·업종 장기 위치
    ("insight/sector_earnings.parquet", build_sector_earnings, {}),  # 업종 이익·PER 분해
    # 종목 위치·수급 (/stock) — 티커 순 64행 로우그룹: API의 티커 필터가 한 그룹만 읽는다
    ("insight/stock_position.parquet", build_stock_position, {"row_group_size": 64}),
    ("insight/stock_disclosures.parquet", build_stock_disclosures, {"row_group_size": 64}),
    ("insight/sector_index.parquet", build_sector_index, {}),
    ("insight/sector_perf.parquet", build_sector_perf, {}),
    ("insight/market_groups.parquet", build_market_groups, {"row_group_size": 1}),
    ("insight/value_chain.parquet", build_value_chain, {}),  # 반도체·2차전지·조선·방산 가치사슬
    ("insight/kr_value_baseline.parquet", build_value_baseline, {}),  # 장중 지도 거래대금 기준선
    ("insight/valuation_daily.parquet", build_valuation_daily, {}),
    ("insight/signal_study.parquet", build_signal_study, {}),  # Track B: 신호 이벤트 스터디
    ("insight/flow_signal_record.parquet", build_flow_signal_record, {}),  # 수급 신호 과거 성적
    ("insight/factor_returns.parquet", build_factor_returns, {}),  # Track B: 팩터 렌즈
    ("insight/factor_current.parquet", build_factor_current, {}),  # (factor_returns 캐시 파생)
    (
        "insight/factor_pct_ticker.parquet",
        build_factor_pct_ticker,
        {},
    ),  # 브리프 재료 + Lambda 부담 경감
    ("insight/spotlight.parquet", build_spotlight, {}),  # 오늘의 신호 종목 (전시장 스캔)
    ("insight/earnings_events.parquet", build_earnings_hub, {}),  # US Earnings Hub
    ("insight/external_events.parquet", build_external_events, {}),  # 외부 이벤트 Calendar
    ("portfolio/live_nav.parquet", build_track_strategies, {}),  # 전략 실전 추적 (P7)
    ("portfolio/rebal_signals.parquet", build_rebal_signals, {}),  # active 전략 리밸 전일 신호
    ("asset_coverage.parquet", build_asset_coverage, {}),  # 모든 링크·사용자 상태 무결성
    ("ipo/ipo_signals.parquet", build_ipo_signals, {}),  # 공모주 t01 신호·보유 (ipo-live-ops)
    ("regimes/v1/regime_lab.parquet", build_regime_lab, {}),  # 국면 모델 랩 (엔진·평가·종합이 씀)
]


def _builder_name(relpath: str) -> str:
    return relpath.rsplit("/", 1)[-1].removesuffix(".parquet")


# --only로 직접 고를 때만 도는 빌더. --only 없는 기본 전체 실행(--exclude만 준 실행 포함)에서는
# 빠진다. regime_lab 증분은 오늘 날짜의 덧붙이기 전용 원장을 쓰고 APP_DATA 기본값은 운영 S3라,
# 맥북에서 무심코 돌린 전체 실행이 운영 원장(같은 날 다시 쓰지 않는다)을 먼저 써 버리면 안 된다.
_EXPLICIT_ONLY = frozenset({"regime_lab"})


def _selected_builders(only: set[str], excluded: set[str]) -> list:
    """실행할 BUILDERS 항목.

    --only가 있으면 그 이름만 고른다. 없으면 _EXPLICIT_ONLY를 뺀 전체에서 excluded를 뺀다."""
    selected = []
    for item in BUILDERS:
        name = _builder_name(item[0])
        chosen = name in only if only else name not in _EXPLICIT_ONLY
        if chosen and name not in excluded:
            selected.append(item)
    return selected


# 더는 어떤 빌더도 만들지 않는 옛 산출물의 상태 행. 상태표를 쓸 때 지워 /data-trust 고아 목록에서 뺀다.
# kr_etf_meta는 2026-08-19에 asset_master로 대체된 옛 빌더의 마지막 판이다. 그 parquet 파일은 지우지 않는다
# (읽는 코드는 없지만 운영 데이터 삭제는 따로 승인을 받는다).
RETIRED_DATASETS = frozenset({"kr_etf_meta"})


def _read_status() -> pd.DataFrame:
    columns = ["dataset", "status", "as_of", "built_at", "row_count", "message"]
    try:
        df = storage.read_parquet("data_status.parquet")
        return df.reindex(columns=columns)
    except (FileNotFoundError, OSError):
        return pd.DataFrame(columns=columns)


def _write_status(updates: list[dict]) -> None:
    """빌더 결과의 작은 운영 상태표를 원자적으로 갱신한다.

    큰 산출물에서 매 API 요청마다 MAX(date)를 읽지 않도록 배치가 as_of/행 수를
    sidecar로 발행한다. 일부 빌더만 실행해도 다른 행은 보존한다. RETIRED_DATASETS 행은 지운다.
    """
    if not updates:
        return
    old = _read_status()
    changed = {row["dataset"] for row in updates}
    if not old.empty:
        old = old[~old["dataset"].isin(changed | RETIRED_DATASETS)]
    out = pd.concat([old, pd.DataFrame(updates)], ignore_index=True)
    out = out.sort_values("dataset").reset_index(drop=True)
    storage.write_parquet(out, "data_status.parquet")


def _non_negative_int(value: str) -> int:
    n = int(value)
    if n < 0:
        raise argparse.ArgumentTypeError(f"0 이상이어야 합니다: {value}")
    return n


def _parse_args(argv=None):
    choices = [_builder_name(path) for path, _, _ in BUILDERS]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--only",
        action="append",
        choices=choices,
        default=[],
        help="지정 빌더만 실행 (여러 번 지정 가능). regime_lab은 이렇게 지정할 때만 돈다",
    )
    parser.add_argument(
        "--exclude",
        action="append",
        choices=choices,
        default=[],
        help="지정 빌더 제외 (여러 번 지정 가능)",
    )
    parser.add_argument(
        "--require",
        action="append",
        choices=choices,
        default=[],
        help="None/예외를 허용하지 않을 필수 빌더 (여러 번 지정 가능)",
    )
    parser.add_argument(
        "--regime-mode",
        choices=["incremental", "rebuild", "skip"],
        default="incremental",
        help="regime_lab 실행 모드",
    )
    parser.add_argument(
        "--regime-budget-seconds",
        type=_non_negative_int,
        default=240,
        help="regime_lab 시간 예산(초). 끝나면 새 단위를 시작하지 않는다",
    )
    parser.add_argument("--regime-reason", default=None, help="regime_lab skip 사유")
    return parser.parse_args(argv)


def main(argv=None):
    global _REGIME_OPTIONS
    args = _parse_args(argv)
    only = set(args.only)
    excluded = set(args.exclude)
    required = set(args.require)
    if only and excluded:
        raise SystemExit("--only와 --exclude는 함께 사용할 수 없습니다")
    selected = _selected_builders(only, excluded)
    not_selected_required = required - {_builder_name(x[0]) for x in selected}
    if not_selected_required:
        raise SystemExit(f"필수 빌더가 실행 대상이 아님: {sorted(not_selected_required)}")

    if any(_builder_name(item[0]) == "regime_lab" for item in selected):
        _REGIME_OPTIONS = _regime_options(
            args.regime_mode, args.regime_budget_seconds, args.regime_reason
        )

    failed = []
    status_updates = []
    built_at = pd.Timestamp.now(tz="Asia/Seoul").isoformat()
    for relpath, builder, write_kwargs in selected:
        name = _builder_name(relpath)
        try:
            df = builder()
            if df is None:  # 소스 미수집 등으로 빌더가 스스로 스킵
                status_updates.append(
                    {
                        "dataset": name,
                        "status": "error" if name in required else "preserved",
                        "as_of": None,
                        "built_at": built_at,
                        "row_count": None,
                        "message": "빌더가 데이터를 만들지 못해 이전 파일을 보존함",
                    }
                )
                if name in required:
                    failed.append(name)
                continue
            target = storage.write_parquet(df, *relpath.split("/"), **write_kwargs)
            as_of = str(df["as_of"].iloc[0]) if "as_of" in df.columns and not df.empty else None
            print(f"{name} → {target} ({len(df)} rows, as_of={as_of})")
            status_updates.append(
                {
                    "dataset": name,
                    "status": "ok",
                    "as_of": as_of,
                    "built_at": built_at,
                    "row_count": int(len(df)),
                    "message": None,
                }
            )
        except Exception as exc:
            failed.append(name)
            status_updates.append(
                {
                    "dataset": name,
                    "status": "error",
                    "as_of": None,
                    "built_at": built_at,
                    "row_count": None,
                    "message": f"{type(exc).__name__}: {exc}",
                }
            )
            print(f"{name} FAILED:", file=sys.stderr)
            traceback.print_exc()
    try:
        _write_status(status_updates)
    except Exception:
        failed.append("data_status")
        print("data_status FAILED:", file=sys.stderr)
        traceback.print_exc()
    if failed:
        print(f"실패한 빌더: {sorted(set(failed))}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
