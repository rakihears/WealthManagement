"""
Vercel Serverless Entrypoint for AnalyticsZoneQ (AZQ / AZQInsights).
Serves full AZQ UI (PE-CE Difference, Option Chain, Chart Studio, Strategy Builder,
Simulator, Options Lab, Future Lab, Analyse, Portfolio & Orders, AI Analyst,
API Monitor, and Integrated Stock Screener).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault("AZQ_DB_BACKEND", "duckdb")

from fastapi import FastAPI  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import FileResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402

from AZQInsights.app.router import router as kotak_neo_router  # noqa: E402
from CommonChartKit.ip_observability import ip_observability_middleware  # noqa: E402

ASSETS_DIR = Path(__file__).resolve().parent / "_assets"
UI_DIR = ASSETS_DIR if (ASSETS_DIR / "suite.html").exists() else (BASE_DIR / "AZQInsights" / "app" / "ui")
KITE_UI_DIR = BASE_DIR / "AZQScreener" / "app" / "ui"

app = FastAPI(
    title="AZQ Insights — AnalyticsZoneQ",
    description="Strict View-Only Realtime Options, Futures, Chart Studio & Screener Suite",
    version="1.5.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(kotak_neo_router, prefix="/api/v1/azq")
@app.get("/static/common/azq_chart_widget.js")
async def azq_common_chart_widget_js():
    return FileResponse(str(BASE_DIR / "CommonChartKit" / "ui" / "azq_chart_widget.js"))


@app.get("/static/common/azq_nav_shell.js")
async def azq_common_nav_shell_js():
    return FileResponse(str(BASE_DIR / "CommonChartKit" / "ui" / "azq_nav_shell.js"))


app.middleware("http")(ip_observability_middleware)


@app.get("/static/screener.js")
async def azq_screener_js():
    return FileResponse(str(KITE_UI_DIR / "screener.js"))


app.mount("/static", StaticFiles(directory=str(UI_DIR)), name="azq_static")


@app.middleware("http")
async def add_no_cache_headers(request, call_next):
    response = await call_next(request)
    if request.url.path in ("/", "/suite", "/screener") or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return response


@app.get("/")
@app.get("/suite")
async def azq_suite_page():
    return FileResponse(str(UI_DIR / "suite.html"))


@app.get("/oi-tracker")
async def oi_tracker_page():
    return FileResponse(str(UI_DIR / "index.html"))


@app.get("/banknifty-spread")
async def banknifty_spread_page():
    return FileResponse(str(UI_DIR / "banknifty_spread.html"))


@app.get("/screener")
async def azq_screener_page():
    return FileResponse(str(KITE_UI_DIR / "screener.html"))


@app.get("/health")
async def health_check():
    return {"status": "ok", "service": "AnalyticsZoneQ (AZQ)"}


@app.get("/api/info")
async def api_info():
    return {
        "service": "AnalyticsZoneQ (AZQ)",
        "mode": "strict_read_only",
        "vercel": bool(os.environ.get("VERCEL")),
    }
