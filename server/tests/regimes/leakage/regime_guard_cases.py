"""누수 가드 케이스 — 등록된 모델마다 하나씩 둔다(등록 관문).

모델을 등록하는 커밋에 그 모델의 케이스를 같이 넣는다. 빠지면 test_regimes_leakage.py가 수집 단계에서
KeyError로 멈추고 test_regimes_guard_registration.py가 실패한다.
"""

from dataclasses import dataclass
from typing import Callable

from module.regimes.pit.calendar import MonthlyLag, fred_daily_available
from module.regimes.pit.loaders import market_series, monthly_series
from module.regimes.pit.series import PitSeries
from module.regimes.testing import (
    as_market_series,
    synthetic_daily_prices,
    synthetic_monthly,
    synthetic_regime_prices,
)

_REGIONS = {"KR", "US"}
_MARKET_KEYS = {"KR": "kospi_daily", "US": "spx_daily"}
# 무위험 금리 키와 공표 규칙(로더와 같다): KR CD 91일 다음 달 15일, US TB3MS 다음 달 5일
_RATE_KEYS = {
    "KR": ("cd91_monthly", MonthlyLag(15)),
    "US": ("tb3ms_monthly", MonthlyLag(5)),
}


@dataclass(frozen=True)
class GuardCase:
    # 지역 → 모델 inputs(region) 키별 합성 입력(레이크·네트워크 없이 결정적)
    build_inputs: Callable[[str], dict[str, PitSeries]]
    regions: tuple[str, ...]
    # 워밍업 길이 — 입력 관측 수가 아니라 실시간 판정 행 수로 센다. decision_cuts가 그 안(warmup_rows // 2)과
    # 경계(warmup_rows, warmup_rows + 1)에 절단점을 두므로 합성 입력의 실시간 판정이 warmup_rows + 2개 이상이어야 한다
    warmup_rows: int
    # 명세 지역 가운데 일부만 시험할 때의 사유(예: 추정형이라 무겁다). None이면 명세의 모든 지역을 시험한다
    skip_regions_reason: str | None = None

    def __post_init__(self) -> None:
        # 지역이 비면 가드가 한 번도 돌지 않는데 등록 관문은 통과한다 — 그 구멍을 막는다
        if not self.regions or not set(self.regions) <= _REGIONS:
            raise ValueError(f"regions는 KR·US 중 하나 이상이어야 한다: {self.regions!r}")


def _market_close(region: str) -> dict[str, PitSeries]:
    """지역 지수 종가 하나(KR kospi_daily, US spx_daily) — 합성 2000~2010 영업일, 2008 급락 포함."""
    key = _MARKET_KEYS[region]
    return {key: as_market_series(key, synthetic_daily_prices(), region)}


def _market_close_and_rate(region: str) -> dict[str, PitSeries]:
    """지역 지수 종가와 무위험 금리(연 %, 합성 2000-01~2010-12 월간, quality market — R38). 금리는 수준 입력이라
    가드가 두 번(교란·반전) 바꾼다."""
    key, lag = _RATE_KEYS[region]
    rate = synthetic_monthly("2000-01-01", "2010-12-01", level=4.0, vol=0.2)
    return {**_market_close(region), key: monthly_series(key, rate, lag, "market")}


def _cli_and_cpi(region: str) -> dict[str, PitSeries]:
    """미국 OECD CLI·CPI(합성 2000-01~2010-12 월간, 공표 다음 달 20일, quality lag_rule) — 둘 다 수준 입력이라
    가드가 두 번(교란·반전) 바꾼다. 같은 시작이면 CPI YoY 변화가 2001-04부터라 실시간 행이 117개다."""
    cli = synthetic_monthly("2000-01-01", "2010-12-01", seed=31, level=100.0, vol=0.6)
    cpi = synthetic_monthly("2000-01-01", "2010-12-01", seed=32, level=100.0, vol=0.4)
    return {
        "cli_usa_monthly": monthly_series("cli_usa_monthly", cli, MonthlyLag(20)),
        "cpi_us_monthly": monthly_series("cpi_us_monthly", cpi, MonthlyLag(20)),
    }


def _regime_switching_close(region: str) -> dict[str, PitSeries]:
    """국면이 갈리는 합성 지수 종가(2상태 전환 수익률) 1,600영업일, KOSPI 표본 시작 1990-01-03부터 — 추정형(HMM)
    입력. 독립 수익률이면 두 상태가 갈리지 않아 EM이 느리게 맴돈다. jpm_hmm은 표본 시작보다 늦게 시작하는 입력을
    input_missing으로 두므로 시작일이 표본 시작이어야 한다."""
    key = _MARKET_KEYS[region]
    return {key: as_market_series(key, synthetic_regime_prices("1990-01-03", 1600), region)}


def _risk_gauge_inputs(region: str) -> dict[str, PitSeries]:
    """미국 리스크오프 게이지 입력 다섯 개(합성 2000~2003 영업일, 실업률은 1998-01~2003-11 월간).
    - HYG·IEF: 종가, 공표 다음 날 07:00 — 가격 입력이라 로그 교란 한 번
    - T10Y2Y·VIX: FRED 일간 수준, 미국 날짜 + 2일 07:00
    - 실업률: 다음 달 10일, lag_rule
    금리차·VIX·실업률은 수준 입력이라 가드가 두 번(교란·반전) 바꾼다."""
    days = ("2000-01-03", "2003-12-31")
    hyg = synthetic_daily_prices(*days, seed=51)
    ief = synthetic_daily_prices(*days, seed=52, drift=0.0001, vol=0.004, crash=None)
    # 수준 입력: 금리차는 1%p 근처, VIX는 20 근처
    curve = synthetic_daily_prices(*days, seed=53, drift=0.0, vol=0.01, crash=None) / 50.0 - 1.0
    vix = synthetic_daily_prices(*days, seed=54, drift=0.0, vol=0.03, crash=None) / 5.0
    unrate = synthetic_monthly("1998-01-01", "2003-11-01", seed=55, level=5.0, vol=0.15)
    return {
        "t10y2y_daily": market_series("t10y2y_daily", curve, fred_daily_available),
        "hyg_daily": as_market_series("hyg_daily", hyg, region),
        "ief_daily": as_market_series("ief_daily", ief, region),
        "vix_daily": market_series("vix_daily", vix, fred_daily_available),
        "unrate_monthly": monthly_series("unrate_monthly", unrate, MonthlyLag(12)),
    }


GUARD_CASES: dict[str, GuardCase] = {
    "dm_bear": GuardCase(build_inputs=_market_close, regions=("KR", "US"), warmup_rows=24),
    # 일간 필터 — 합성 2000~2010이면 첫 판정 뒤 실시간 행이 2,000개를 넘는다(warmup_rows + 2 이상)
    "lt_filter": GuardCase(build_inputs=_market_close, regions=("KR", "US"), warmup_rows=60),
    # 월간 연표 — 실시간 행은 매달 말 그달까지의 자료로 규칙을 다시 돌린 결과다. 합성 2000~2010(132개월)은
    # 2007-04 정점이 8개월 뒤(2007-12)에 처음 보여 실시간 행이 33개다(warmup_rows + 2 이상)
    "ps_dating": GuardCase(build_inputs=_market_close, regions=("KR", "US"), warmup_rows=24),
    # 일간 연표 — 실시간 행은 전환점 후보가 확정일(후보일 + k거래일)부터 보인다. 합성 2000~2010(2,870거래일)은
    # 기본 τ65·k22의 첫 후보가 확정되는 2000-06-06부터 실시간 행이 2,759개다(warmup_rows + 2 이상)
    "dd_proietti": GuardCase(build_inputs=_market_close, regions=("KR", "US"), warmup_rows=130),
    # 월간 초과수익 규칙 — 같은 기간의 지수와 금리면 초과수익이 2000-02부터라 12개월 창의 실시간 행이
    # 2001-01부터 120개다(warmup_rows + 2 이상)
    "tsmom": GuardCase(build_inputs=_market_close_and_rate, regions=("KR", "US"), warmup_rows=36),
    "ghm_cycle": GuardCase(
        build_inputs=_market_close_and_rate, regions=("KR", "US"), warmup_rows=36
    ),
    # 월간 가격수익 규칙 — 36개월 창의 실시간 행은 2003-01부터 96개(변형 12는 2001-01부터 120개)
    "cgh_state": GuardCase(build_inputs=_market_close, regions=("KR", "US"), warmup_rows=36),
    # 추정형 — 월말 확장창 재추정(EM)이 무거워 합성 KR 하나만 본다(R6). 첫 재추정(관측 756개 뒤 첫 월말)이
    # 1992-11-30이라 실시간 행이 그날부터 1996-02-20까지 842개다(재추정 39번). 1998년까지 XKRX의 토요일 월말 거래일은 합성
    # 영업일 자료에 없어 다음 월요일에 재추정이 시행된다(R29). warmup_rows는 재추정 한 달치(21행)다
    "jpm_hmm": GuardCase(
        build_inputs=_regime_switching_close,
        regions=("KR",),
        warmup_rows=21,
        skip_regions_reason="추정형이라 합성 KR 하나로 가드",
    ),
    # 월간 성장×물가 국면 — 두 월간 입력 모두 있는 달마다 한 행. 합성 2000-01~2010-12면 CPI YoY 3개월 변화가
    # 2001-04부터라 실시간 행이 117개다(warmup_rows + 2 이상)
    "insight_phase": GuardCase(build_inputs=_cli_and_cpi, regions=("US",), warmup_rows=6),
    # 일간 게이지 — 구성요소 하나라도 새 값이 생긴 07:00마다 한 행(KST 화~일 + 실업률 공표일). 합성 2000~2003은
    # HYG−IEF 상대수익이 252개 쌓이는 2001-06-14부터 실시간 행이 806개다(warmup_rows + 2 이상)
    "insight_gauge": GuardCase(build_inputs=_risk_gauge_inputs, regions=("US",), warmup_rows=300),
}
