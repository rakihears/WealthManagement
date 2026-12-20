"""
Plug-and-play FastAPI APIRouter for AZQScreener Watchlist & Wealth Evaluations.

Can be mounted directly in WealthMgmt (`app.include_router(kite_router, prefix="/api/kite-watchlist")`)
or served standalone via `AZQScreener.app.server`.
"""

from __future__ import annotations

import asyncio
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from AZQScreener.lib.chart_workspace import ChartWorkspaceStore
from AZQScreener.lib.indicator_studio import IndicatorStore, evaluate_indicator_script
from AZQScreener.lib.market_client import MarketClient
from AZQScreener.lib.watchlist_store import WatchlistStore

router = APIRouter(tags=["AZQScreener Watchlist"])

_store = WatchlistStore()
_market = MarketClient()
_indicators = IndicatorStore()
_workspace = ChartWorkspaceStore()



class WatchlistCreate(BaseModel):
    name: str
    username: str = "person1"


class SymbolPayload(BaseModel):
    symbol: str
    username: str = "person1"


class SectionPayload(BaseModel):
    title: str
    after_index: Optional[int] = None
    username: str = "person1"


class ReorderPayload(BaseModel):
    items: List[Dict[str, Any]]
    username: str = "person1"


class TradePlanNote(BaseModel):
    signal: Optional[str] = None
    entry_price: Optional[float] = None
    avg_price: Optional[float] = None
    stop_loss: Optional[float] = None
    averaging_plan: Optional[str] = None
    averaging_time: Optional[str] = None
    holding_time: Optional[str] = None
    target_date: Optional[str] = None
    tp1_price_range: Optional[str] = None
    tp1_date_range: Optional[str] = None
    tp2_price_range: Optional[str] = None
    tp2_date_range: Optional[str] = None
    tp3_price_range: Optional[str] = None
    tp3_date_range: Optional[str] = None
    cycle_sector: Optional[str] = None
    cycle_phase: Optional[str] = None
    cycle_start_est: Optional[str] = None
    cycle_end_est: Optional[str] = None
    exit_plan: Optional[str] = None
    tech_notes: Optional[str] = None
    fund_notes: Optional[str] = None
    custom_tags: Optional[List[str]] = None


class EvaluateRequest(BaseModel):
    symbols: List[str]
    notes_by_symbol: Optional[Dict[str, Dict[str, Any]]] = None
    force_refresh: bool = False


@router.get("/health")
async def kite_watchlist_health():
    wls = _store.list_watchlists()
    return {
        "status": "ok",
        "mode": "strict_read_only",
        "watchlists_count": len(wls),
        "total_symbols": sum(len(w.get("symbols", [])) for w in wls),
    }


@router.get("/watchlists")
async def get_watchlists(username: Optional[str] = Query("ALL")):
    return _store.list_watchlists(username=username)


@router.post("/watchlists")
async def create_watchlist(payload: WatchlistCreate):
    wl = _store.create_watchlist(payload.username, payload.name)
    return {"status": "success", "watchlist": wl}


@router.delete("/watchlists/{name}")
async def delete_watchlist(name: str, username: str = Query("person1")):
    ok = _store.delete_watchlist(username, name)
    if not ok:
        raise HTTPException(status_code=404, detail="Watchlist not found")
    return {"status": "success"}


@router.post("/watchlists/{name}/symbols")
async def add_symbol(name: str, payload: SymbolPayload):
    ok = _store.add_symbol(payload.username, name, payload.symbol)
    if not ok:
        raise HTTPException(status_code=404, detail="Watchlist not found or invalid symbol")
    return {"status": "success"}


@router.delete("/watchlists/{name}/symbols/{symbol}")
async def remove_symbol(name: str, symbol: str, username: str = Query("person1")):
    ok = _store.remove_symbol(username, name, symbol)
    if not ok:
        raise HTTPException(status_code=404, detail="Watchlist not found")
    return {"status": "success"}


@router.post("/watchlists/{name}/sections")
async def add_section(name: str, payload: SectionPayload):
    sec = _store.add_section(payload.username, name, payload.title, payload.after_index)
    if not sec:
        raise HTTPException(status_code=404, detail="Watchlist not found")
    return {"status": "success", "section": sec}


@router.delete("/watchlists/{name}/sections/{section_id}")
async def delete_section(name: str, section_id: str, username: str = Query("person1")):
    ok = _store.delete_section(username, name, section_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Section or Watchlist not found")
    return {"status": "success"}


@router.put("/watchlists/{name}/reorder")
async def reorder_watchlist(name: str, payload: ReorderPayload):
    ok = _store.reorder_items(payload.username, name, payload.items)
    if not ok:
        raise HTTPException(status_code=404, detail="Watchlist not found")
    return {"status": "success"}


@router.put("/watchlists/{name}/symbols/{symbol}/notes")
async def update_symbol_note(
    name: str,
    symbol: str,
    payload: TradePlanNote,
    username: str = Query("person1"),
):
    ok = _store.update_symbol_note(username, name, symbol, payload.model_dump())
    if not ok:
        raise HTTPException(status_code=404, detail="Watchlist not found")
    return {"status": "success"}


@router.post("/evaluate")
async def evaluate_symbols(payload: EvaluateRequest):
    return await asyncio.to_thread(
        _market.fetch_batch,
        payload.symbols,
        payload.notes_by_symbol,
        payload.force_refresh,
    )


@router.get("/history/{symbol}")
async def get_symbol_history(
    symbol: str,
    period: str = Query("1y"),
    interval: str = Query("1d"),
):
    return await asyncio.to_thread(_market.fetch_history_series, symbol, period, interval)


class IndicatorSaveRequest(BaseModel):
    id: str
    name: str
    code: str
    enabled: bool = True
    favorite: Optional[bool] = None
    category: Optional[str] = None
    kind: Optional[str] = None


class IndicatorRunRequest(BaseModel):
    symbol: str
    period: str = "1y"
    interval: str = "1d"
    code: str


class DrawingCreateRequest(BaseModel):
    type: str  # "hline" | "vline" | "trendline" | "ray" | "channel" | "fib" | "box" | "rr_long" | "callout"
    label: Optional[str] = None
    text: Optional[str] = None
    color: Optional[str] = None
    style: Optional[str] = "solid"  # "solid" | "dashed" | "dotted"
    opacity: Optional[float] = 0.9
    locked: Optional[bool] = False
    z_index: Optional[int] = 10
    p1: Optional[Dict[str, Any]] = None  # {"date": ..., "price": ...}
    p2: Optional[Dict[str, Any]] = None  # {"date": ..., "price": ...}
    price: Optional[float] = None
    date: Optional[str] = None


class SymbolLayoutSaveRequest(BaseModel):
    name: str
    drawings: List[Dict[str, Any]] = []
    indicators: List[str] = []


class ChartDefaultsPatch(BaseModel):
    chart_engine: Optional[str] = None
    chart_style: Optional[str] = None
    period: Optional[str] = None
    interval: Optional[str] = None
    scale_mode: Optional[str] = None
    default_panes: Optional[int] = None
    show_subpanes: Optional[bool] = None
    up_color: Optional[str] = None
    down_color: Optional[str] = None
    default_overlays: Optional[Dict[str, bool]] = None
    drawing_defaults: Optional[Dict[str, str]] = None


@router.get("/indicators")
async def list_indicators():
    return _indicators.list_indicators()


@router.post("/indicators")
async def save_indicator(payload: IndicatorSaveRequest):
    ind = _indicators.upsert_indicator(
        payload.id,
        payload.name,
        payload.code,
        payload.enabled,
        favorite=payload.favorite,
        category=payload.category,
        kind=payload.kind,
    )
    return {"status": "success", "indicator": ind}


@router.delete("/indicators/{ind_id}")
async def delete_indicator(ind_id: str):
    ok = _indicators.delete_indicator(ind_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Indicator not found")
    return {"status": "success"}


@router.post("/indicators/run")
async def run_indicator(payload: IndicatorRunRequest):
    hist = await asyncio.to_thread(_market.fetch_history_series, payload.symbol, payload.period, payload.interval)
    ohlc = hist.get("ohlc") or []
    if not ohlc:
        return {"plots": [], "hlines": [], "error": "No OHLC data"}
    opens = [c[0] for c in ohlc]
    closes = [c[1] for c in ohlc]
    lows = [c[2] for c in ohlc]
    highs = [c[3] for c in ohlc]
    volumes = hist.get("volumes") or [0] * len(ohlc)
    try:
        res = evaluate_indicator_script(payload.code, opens, highs, lows, closes, volumes)
        return res
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Indicator script error: {exc}") from exc


@router.get("/chart-defaults")
async def get_chart_defaults():
    return _workspace.get_defaults()


@router.put("/chart-defaults")
async def update_chart_defaults(payload: ChartDefaultsPatch):
    return _workspace.update_defaults(payload.model_dump(exclude_none=True))


@router.get("/drawings/{symbol}")
async def list_drawings(symbol: str):
    return _workspace.list_drawings(symbol)


@router.post("/drawings/{symbol}")
async def add_drawing(symbol: str, payload: DrawingCreateRequest):
    return _workspace.add_drawing(symbol, payload.model_dump(exclude_none=True))


@router.put("/drawings/{symbol}/{drawing_id}")
async def update_drawing(symbol: str, drawing_id: str, payload: DrawingCreateRequest):
    updated = _workspace.update_drawing(symbol, drawing_id, payload.model_dump(exclude_none=True))
    if not updated:
        raise HTTPException(status_code=404, detail="Drawing not found")
    return updated


@router.delete("/drawings/{symbol}/{drawing_id}")
async def delete_drawing(symbol: str, drawing_id: str):
    ok = _workspace.delete_drawing(symbol, drawing_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Drawing not found")
    return {"status": "success"}


@router.delete("/drawings/{symbol}")
async def clear_drawings(symbol: str):
    _workspace.clear_drawings(symbol)
    return {"status": "success"}


@router.get("/layouts/{symbol}")
async def list_symbol_layouts(symbol: str):
    return _workspace.list_symbol_layouts(symbol)


@router.post("/layouts/{symbol}")
async def save_symbol_layout(symbol: str, payload: SymbolLayoutSaveRequest):
    return _workspace.save_symbol_layout(symbol, payload.name, payload.drawings, payload.indicators)


@router.delete("/layouts/{symbol}/{name}")
async def delete_symbol_layout(symbol: str, name: str):
    ok = _workspace.delete_symbol_layout(symbol, name)
    if not ok:
        raise HTTPException(status_code=404, detail="Layout not found")
    return {"status": "success"}


# ---------- Breakout & EMA Screener (Screened Stocks List) ----------

from AZQScreener.lib.screener_engine import (  # noqa: E402
    compute_bullish_sectors,
    get_technical_deep_dive,
    load_signal_history,
    load_universe,
    run_screener_scan,
    save_universe,
)


class UniverseStockRequest(BaseModel):
    name: str
    ticker: str
    sector: str = ""


class UniverseIndexRequest(BaseModel):
    tv_symbol: str
    gf_symbol: str
    name: str


@router.get("/screener/scan")
async def screener_scan(
    scope: str = Query("stocks"),
    timeframe: str = Query("DAILY"),
    limit: Optional[int] = Query(None, ge=1, le=500),
    refresh: bool = Query(False),
):
    return run_screener_scan(scope=scope, timeframe=timeframe, limit=limit, force_refresh=refresh)


@router.get("/screener/technical")
async def screener_technical(
    ticker: str = Query("RELIANCE"),
    asset_type: str = Query("Stocks"),
    timeframe: str = Query("DAILY"),
):
    return get_technical_deep_dive(ticker=ticker, asset_type=asset_type, timeframe=timeframe)


@router.get("/screener/history")
async def screener_history():
    return load_signal_history()


@router.get("/screener/bullish-sectors")
async def screener_bullish_sectors(
    timeframe: str = Query("DAILY"),
    market: str = Query("IN"),
    refresh: bool = Query(False),
):
    return compute_bullish_sectors(timeframe=timeframe, market=market, force_refresh=refresh)


@router.get("/observability/ips")
async def screener_observability_ips() -> Dict[str, Any]:
    from CommonChartKit.ip_observability import get_ip_observability_snapshot

    return get_ip_observability_snapshot()


@router.post("/observability/rate-limit")
async def screener_observability_rate_limit(payload: Dict[str, Any]) -> Dict[str, Any]:
    from CommonChartKit.ip_observability import update_rate_limit_config

    return update_rate_limit_config(
        enabled=payload.get("enabled"),
        max_requests=payload.get("max_requests"),
        window_seconds=payload.get("window_seconds"),
    )


@router.post("/observability/reset")
async def screener_observability_reset() -> Dict[str, Any]:
    from CommonChartKit.ip_observability import reset_ip_observability

    reset_ip_observability()
    return {"status": "reset"}


@router.get("/screener/universe")
async def screener_universe():
    return load_universe()


@router.post("/screener/universe/stocks")
async def add_universe_stock(payload: UniverseStockRequest):
    u = load_universe()
    tkr = payload.ticker.upper().strip()
    if not tkr:
        raise HTTPException(status_code=400, detail="Ticker is required")
    u["stocks"] = [s for s in u.get("stocks", []) if s["ticker"].upper() != tkr]
    u["stocks"].append({"name": payload.name.strip() or tkr, "ticker": tkr, "sector": payload.sector.strip()})
    save_universe(u)
    return {"status": "added", "count": len(u["stocks"])}


@router.delete("/screener/universe/stocks/{ticker}")
async def remove_universe_stock(ticker: str):
    u = load_universe()
    tkr = ticker.upper().strip()
    u["stocks"] = [s for s in u.get("stocks", []) if s["ticker"].upper() != tkr]
    save_universe(u)
    return {"status": "removed", "count": len(u["stocks"])}


@router.post("/screener/universe/indices")
async def add_universe_index(payload: UniverseIndexRequest):
    u = load_universe()
    tv = payload.tv_symbol.upper().strip()
    u["indices"] = [ix for ix in u.get("indices", []) if ix["tv_symbol"].upper() != tv]
    u["indices"].append({"tv_symbol": tv, "gf_symbol": payload.gf_symbol.strip(), "name": payload.name.strip() or tv})
    save_universe(u)
    return {"status": "added", "count": len(u["indices"])}


@router.delete("/screener/universe/indices/{tv_symbol}")
async def remove_universe_index(tv_symbol: str):
    u = load_universe()
    tv = tv_symbol.upper().strip()
    u["indices"] = [ix for ix in u.get("indices", []) if ix["tv_symbol"].upper() != tv]
    save_universe(u)
    return {"status": "removed", "count": len(u["indices"])}


@router.post("/screener/universe/us-stocks")
async def add_universe_us_stock(payload: UniverseStockRequest):
    u = load_universe()
    tkr = payload.ticker.upper().strip()
    if not tkr:
        raise HTTPException(status_code=400, detail="Ticker is required")
    u["us_stocks"] = [s for s in u.get("us_stocks", []) if s["ticker"].upper() != tkr]
    u["us_stocks"].append({"name": payload.name.strip() or tkr, "ticker": tkr, "sector": payload.sector.strip()})
    save_universe(u)
    return {"status": "added", "count": len(u["us_stocks"])}


@router.delete("/screener/universe/us-stocks/{ticker}")
async def remove_universe_us_stock(ticker: str):
    u = load_universe()
    tkr = ticker.upper().strip()
    u["us_stocks"] = [s for s in u.get("us_stocks", []) if s["ticker"].upper() != tkr]
    save_universe(u)
    return {"status": "removed", "count": len(u["us_stocks"])}


@router.post("/screener/universe/us-indices")
async def add_universe_us_index(payload: UniverseIndexRequest):
    u = load_universe()
    tv = payload.tv_symbol.upper().strip()
    u["us_indices"] = [ix for ix in u.get("us_indices", []) if ix["tv_symbol"].upper() != tv]
    u["us_indices"].append({"tv_symbol": tv, "gf_symbol": payload.gf_symbol.strip(), "name": payload.name.strip() or tv})
    save_universe(u)
    return {"status": "added", "count": len(u["us_indices"])}


@router.delete("/screener/universe/us-indices/{tv_symbol}")
async def remove_universe_us_index(tv_symbol: str):
    u = load_universe()
    tv = tv_symbol.upper().strip()
    u["us_indices"] = [ix for ix in u.get("us_indices", []) if ix["tv_symbol"].upper() != tv]
    save_universe(u)
    return {"status": "removed", "count": len(u["us_indices"])}
