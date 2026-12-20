"""
Standalone FastAPI server for AZQScreener Watchlist Intelligence UX.

Run from workspace root (`d:\\Data\\WealthManagement`):
    WealthMgmt\\wealth_tracker\\venv\\Scripts\\python.exe -m AZQScreener.app.server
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

from AZQScreener.app.router import router as kite_watchlist_router  # noqa: E402
from CommonChartKit.ip_observability import ip_observability_middleware  # noqa: E402

UI_DIR = Path(__file__).resolve().parent / "ui"

app = FastAPI(
    title="AZQScreener Watchlist Intelligence",
    description="Standalone, strict read-only AZQScreener watchlist, trade-plan, and wealth evaluation UX",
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
app.include_router(kite_watchlist_router, prefix="/api/v1/azq")
app.include_router(kite_watchlist_router, prefix="/api/kite-watchlist")


@app.get("/static/common/azq_chart_widget.js")
async def azq_common_chart_widget_js():
    return FileResponse(str(ROOT_DIR / "CommonChartKit" / "ui" / "azq_chart_widget.js"))


@app.get("/static/common/azq_nav_shell.js")
async def azq_common_nav_shell_js():
    return FileResponse(str(ROOT_DIR / "CommonChartKit" / "ui" / "azq_nav_shell.js"))


app.mount("/static", StaticFiles(directory=str(UI_DIR)), name="kite_ui_static")


@app.middleware("http")
async def add_no_cache_headers(request, call_next):
    response = await call_next(request)
    if request.url.path in ("/", "/screener") or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return response


@app.get("/")
async def serve_ux():
    return FileResponse(str(UI_DIR / "index.html"))


@app.get("/screener")
async def serve_screener():
    return FileResponse(str(UI_DIR / "screener.html"))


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

    uvicorn.run(app, host="127.0.0.1", port=8010)
