"""
Insight-Invest FastAPI Application

데이터는 qdata S3 미러(KR 전 종목·US ETF·FRED)와 app/ parquet 계층
(meta·US 아카이브·포트폴리오)에서 읽는다 — DB·ETL 없음 (재구조 2026-07).

- 로컬 실행: uvicorn app.main:app --reload  (QDATA_LAKE·APP_DATA를 로컬 경로로 주면 오프라인 동작)
- Lambda 실행: handler = Mangum(app) — Function URL 뒤에서 서빙
- 인증: API_TOKEN 환경변수 설정 시 X-API-Key 헤더 필수 (공개 Function URL 보호)
"""

import hmac
import os

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .access import valid_site_access
from .routers import (
    actions,
    attention,
    backtest,
    earnings,
    holdings,
    insight,
    institutions,
    intraday,
    ipo,
    journal,
    market_desk,
    meta,
    notifications,
    optimization,
    overview,
    portfolio_ledger,
    price,
    regime,
    regimes,
    research,
    tech_feed,
    watchlist,
)

app = FastAPI(
    title="Insight-Invest API",
    description="Investment analysis and backtesting API",
    version="3.0.0",
)

origins = [
    "http://localhost:3000",  # Local development
    "http://localhost:3001",  # Alternate local frontend
    "http://127.0.0.1:3000",
    "http://127.0.0.1:3001",
    "https://insight-invest-ten.vercel.app",  # Production frontend
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_origin_regex=r"https://insight-invest(?:-[a-zA-Z0-9]+)*\.vercel\.app",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def require_api_token(request: Request, call_next):
    token = os.environ.get("API_TOKEN", "")
    open_paths = {"/", "/health"}
    if token and request.url.path not in open_paths and request.method != "OPTIONS":
        api_key_valid = hmac.compare_digest(request.headers.get("x-api-key", ""), token)
        site_access_valid = valid_site_access(request.headers.get("x-site-access"))
        if not api_key_valid or not site_access_valid:
            return JSONResponse(
                status_code=401,
                content={"detail": "invalid or missing access credentials"},
            )
    return await call_next(request)


app.include_router(meta.router)
app.include_router(price.router)
app.include_router(backtest.router)
app.include_router(earnings.router)
app.include_router(regime.router)
app.include_router(regimes.router)
app.include_router(insight.router)
app.include_router(optimization.router)
app.include_router(watchlist.router)
app.include_router(holdings.router)
app.include_router(attention.router)
app.include_router(actions.router)
app.include_router(notifications.router)
app.include_router(research.router)
app.include_router(institutions.router)
app.include_router(overview.router)
app.include_router(price.stock_router)
app.include_router(intraday.router)
app.include_router(journal.router)
app.include_router(portfolio_ledger.router)
app.include_router(ipo.router)
app.include_router(market_desk.router)
app.include_router(tech_feed.router)


@app.get("/")
async def root():
    """Root endpoint - API health check."""
    return {"status": "healthy", "service": "insight-invest-api", "version": "3.0.0"}


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy"}


try:  # Lambda 전용 — 로컬 uvicorn 실행에는 mangum이 없어도 된다
    from mangum import Mangum

    handler = Mangum(app)
except ImportError:
    handler = None
