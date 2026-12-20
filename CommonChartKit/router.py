"""
Reusable FastAPI Charting, Indicator Studio & Drawing Workspace Router
for both AZQScreener and AZQInsights.
"""

from __future__ import annotations

from typing import Any, Awaitable, Callable, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from CommonChartKit.chart_workspace import ChartWorkspaceStore
from CommonChartKit.indicator_studio import IndicatorStore, SecurityError, evaluate_indicator_script
from CommonChartKit.ohlc_provider import compute_pivot_points, to_heikin_ashi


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
    timeframe: str = "5m"
    code: str


class DrawingCreateRequest(BaseModel):
    id: Optional[str] = None
    type: str  # "hline" | "trendline" | "fib" | "box"
    price: Optional[float] = None
    price2: Optional[float] = None
    time1: Optional[int] = None
    time2: Optional[int] = None
    label: Optional[str] = None
    color: Optional[str] = None


class LayoutSaveRequest(BaseModel):
    name: str
    drawings: List[Dict[str, Any]] = []
    indicators: List[str] = []


def create_chart_router(
    workspace: ChartWorkspaceStore,
    indicators: IndicatorStore,
    candle_fetcher: Callable[..., Awaitable[Dict[str, Any]]],
) -> APIRouter:
    """Create a plug-and-play chart/indicator/drawing FastAPI router."""
    r = APIRouter(tags=["CommonChartKit"])

    @r.get("/chart/candles")
    async def get_candles(
        symbol: str = Query("BANKNIFTY"),
        timeframe: str = Query("5m"),
        bars: int = Query(365, ge=20, le=2000),
        style: str = Query("candlestick"),
        source: Optional[str] = Query(None),
    ) -> Dict[str, Any]:
        try:
            res = await candle_fetcher(symbol, timeframe, bars, source)
        except TypeError:
            res = await candle_fetcher(symbol, timeframe, bars)
        candles = res.get("candles", [])
        display_candles = to_heikin_ashi(candles) if style == "heikin_ashi" else candles
        pivots = (
            compute_pivot_points(
                max(c["high"] for c in candles[-24:]),
                min(c["low"] for c in candles[-24:]),
                candles[-1]["close"],
            )
            if candles
            else {}
        )
        return {
            "symbol": symbol.upper(),
            "timeframe": timeframe,
            "style": style,
            "source": res.get("source", "simulated_demo"),
            "chart_data_source": res.get("chart_data_source", "kotak_neo"),
            "spot_price": res.get("spot_price"),
            "candles": display_candles,
            "pivots": pivots,
        }

    @r.get("/chart/tick")
    async def get_latest_tick(
        symbol: str = Query("BANKNIFTY"),
        timeframe: str = Query("5m"),
        style: str = Query("candlestick"),
        source: Optional[str] = Query(None),
    ) -> Dict[str, Any]:
        try:
            res = await candle_fetcher(symbol, timeframe, 20, source)
        except TypeError:
            res = await candle_fetcher(symbol, timeframe, 20)
        candles = res.get("candles", [])
        display_candles = to_heikin_ashi(candles) if style == "heikin_ashi" else candles
        latest = display_candles[-1] if display_candles else None
        return {
            "symbol": symbol.upper(),
            "timeframe": timeframe,
            "source": res.get("source", "simulated_demo"),
            "spot_price": res.get("spot_price"),
            "bar": latest,
        }

    @r.get("/chart/indicators")
    async def list_indicators() -> List[Dict[str, Any]]:
        return indicators.list_indicators()

    @r.post("/chart/indicators")
    async def save_indicator(payload: IndicatorSaveRequest) -> Dict[str, Any]:
        ind = indicators.upsert_indicator(
            ind_id=payload.id,
            name=payload.name,
            code=payload.code,
            enabled=payload.enabled,
            favorite=payload.favorite,
            category=payload.category,
            kind=payload.kind,
        )
        return {"status": "success", "indicator": ind}

    @r.delete("/chart/indicators/{ind_id}")
    async def delete_indicator(ind_id: str) -> Dict[str, Any]:
        if not indicators.delete_indicator(ind_id):
            raise HTTPException(status_code=404, detail="Indicator not found")
        return {"status": "deleted", "id": ind_id}

    @r.post("/chart/indicators/run")
    async def run_indicator(payload: IndicatorRunRequest) -> Dict[str, Any]:
        res = await candle_fetcher(payload.symbol, payload.timeframe, 180)
        candles = res.get("candles", [])
        if not candles:
            return {"plots": [], "hlines": [], "error": "No OHLC data"}
        opens = [c["open"] for c in candles]
        highs = [c["high"] for c in candles]
        lows = [c["low"] for c in candles]
        closes = [c["close"] for c in candles]
        volumes = [c["volume"] for c in candles]
        try:
            out = evaluate_indicator_script(payload.code, opens, highs, lows, closes, volumes)
            return {**out, "times": [c["time"] for c in candles]}
        except SecurityError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Indicator script error: {exc}") from exc

    @r.get("/chart/defaults")
    async def get_defaults() -> Dict[str, Any]:
        return workspace.get_defaults()

    @r.put("/chart/defaults")
    async def update_defaults(patch: Dict[str, Any]) -> Dict[str, Any]:
        return workspace.update_defaults(patch)

    @r.get("/chart/drawings/{symbol}")
    async def list_drawings(symbol: str) -> List[Dict[str, Any]]:
        return workspace.list_drawings(symbol)

    @r.post("/chart/drawings/{symbol}")
    async def add_drawing(symbol: str, payload: DrawingCreateRequest) -> Dict[str, Any]:
        return workspace.add_drawing(symbol, payload.model_dump(exclude_none=True))

    @r.delete("/chart/drawings/{symbol}/{drawing_id}")
    async def delete_drawing(symbol: str, drawing_id: str) -> Dict[str, Any]:
        if not workspace.delete_drawing(symbol, drawing_id):
            raise HTTPException(status_code=404, detail="Drawing not found")
        return {"status": "deleted", "id": drawing_id}

    @r.delete("/chart/drawings/{symbol}")
    async def clear_drawings(symbol: str) -> Dict[str, Any]:
        workspace.clear_drawings(symbol)
        return {"status": "cleared"}

    @r.get("/chart/layouts/{symbol}")
    async def list_layouts(symbol: str) -> List[Dict[str, Any]]:
        return workspace.list_symbol_layouts(symbol)

    @r.post("/chart/layouts/{symbol}")
    async def save_layout(symbol: str, payload: LayoutSaveRequest) -> Dict[str, Any]:
        return workspace.save_symbol_layout(symbol, payload.name, payload.drawings, payload.indicators)

    @r.get("/db/status")
    async def db_status() -> Dict[str, Any]:
        from CommonChartKit.ts_store import get_ts_store, load_db_config

        return {**get_ts_store().stats(), "config": load_db_config()}

    @r.post("/db/switch")
    async def db_switch(payload: Dict[str, str]) -> Dict[str, Any]:
        from CommonChartKit.ts_store import switch_ts_backend

        backend = (payload.get("backend") or "sqlite").strip().lower()
        try:
            return switch_ts_backend(backend)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @r.post("/db/backup")
    async def db_backup() -> Dict[str, Any]:
        from CommonChartKit.backup_manager import dump_all

        return dump_all()

    @r.post("/db/restore")
    async def db_restore() -> Dict[str, Any]:
        from CommonChartKit.backup_manager import restore_if_empty_or_merge

        return restore_if_empty_or_merge()

    @r.get("/observability/ips")
    async def observability_ips() -> Dict[str, Any]:
        from CommonChartKit.ip_observability import get_ip_observability_snapshot

        return get_ip_observability_snapshot()

    @r.post("/observability/rate-limit")
    async def observability_rate_limit(payload: Dict[str, Any]) -> Dict[str, Any]:
        from CommonChartKit.ip_observability import update_rate_limit_config

        return update_rate_limit_config(
            enabled=payload.get("enabled"),
            max_requests=payload.get("max_requests"),
            window_seconds=payload.get("window_seconds"),
        )

    @r.post("/observability/reset")
    async def observability_reset() -> Dict[str, Any]:
        from CommonChartKit.ip_observability import reset_ip_observability

        reset_ip_observability()
        return {"status": "reset"}

    return r
