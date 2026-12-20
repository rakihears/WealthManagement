"""
Standalone FastAPI server for AZQInsights (REST API + MCP Bridge).

Run from workspace root (`d:\\Data\\WealthManagement`):
    WealthMgmt\\wealth_tracker\\venv\\Scripts\\python.exe -m AZQInsights.app.server
"""

from __future__ import annotations

import sys
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from AZQInsights.app.router import router as kotak_neo_router  # noqa: E402
from CommonChartKit.ip_observability import ip_observability_middleware  # noqa: E402

UI_DIR = Path(__file__).resolve().parent / "ui"

app = FastAPI(
    title="AZQInsights — REST & MCP Integration",
    description="Strict read-only Kotak Neo Trade API v2 REST & MCP bridge + Live CE/PE OI Dashboard",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.middleware("http")(ip_observability_middleware)
app.middleware("http")(ip_observability_middleware)
app.include_router(kotak_neo_router, prefix="/api/v1/azq")
app.include_router(kotak_neo_router, prefix="/api/kotak-neo")


@app.get("/static/common/azq_chart_widget.js")
async def azq_common_chart_widget_js():
    return FileResponse(str(ROOT_DIR / "CommonChartKit" / "ui" / "azq_chart_widget.js"))


@app.get("/static/common/azq_nav_shell.js")
async def azq_common_nav_shell_js():
    return FileResponse(str(ROOT_DIR / "CommonChartKit" / "ui" / "azq_nav_shell.js"))


@app.get("/static/screener.js")
async def azq_screener_js():
    return FileResponse(str(ROOT_DIR / "AZQScreener" / "app" / "ui" / "screener.js"))


app.mount("/static", StaticFiles(directory=str(UI_DIR)), name="kotak_ui_static")


@app.middleware("http")
async def add_no_cache_headers(request, call_next):
    response = await call_next(request)
    if request.url.path in ("/", "/suite", "/screener") or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return response


@app.get("/")
async def root():
    return FileResponse(str(UI_DIR / "suite.html"))


@app.get("/oi-tracker")
async def oi_tracker_page():
    return FileResponse(str(UI_DIR / "index.html"))


@app.get("/banknifty-spread")
async def banknifty_spread_page():
    return FileResponse(str(UI_DIR / "banknifty_spread.html"))


@app.get("/suite")
async def azq_suite_page():
    return FileResponse(str(UI_DIR / "suite.html"))


@app.get("/screener")
async def azq_screener_page():
    return FileResponse(str(ROOT_DIR / "AZQScreener" / "app" / "ui" / "screener.html"))


@app.get("/api/info")
async def api_info():
    return {
        "service": "AZQInsights",
        "mode": "strict_read_only",
        "docs": "/docs",
        "health": "/api/kotak-neo/health",
        "mcp_config": "/api/kotak-neo/mcp/config",
        "mcp_tools": "/api/kotak-neo/mcp/tools",
        "option_chain": "/api/kotak-neo/option-chain/snapshot",
    }


@app.on_event("startup")
async def _startup_restore():
    from CommonChartKit.backup_manager import restore_if_empty_or_merge

    restore_if_empty_or_merge()


@app.on_event("shutdown")
async def _shutdown_dump():
    from CommonChartKit.backup_manager import dump_all

    dump_all()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8011)
