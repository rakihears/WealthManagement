"""
Plug-and-play FastAPI APIRouter for AZQInsights (REST API + MCP Bridge).

Can be mounted directly in WealthMgmt (`app.include_router(kotak_router, prefix="/api/kotak-neo")`)
or served standalone via `AZQInsights.app.server`.
"""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

import httpx
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from CommonChartKit.chart_workspace import ChartWorkspaceStore
from CommonChartKit.indicator_studio import IndicatorStore
from CommonChartKit.ohlc_provider import (
    GOOGLE_SYMBOL_MAP,
    TIMEFRAME_SECONDS,
    blend_live_quote_into_candles,
    build_candles,
    fetch_google_finance_quote,
    fetch_yahoo_ohlcv,
    get_provider_health,
    record_live_tick,
    was_last_fetch_http,
)
from CommonChartKit.router import create_chart_router
from AZQInsights.lib.agent_guardrails import CONFIG_PATH, KOTAK_ROOT, GuardrailViolation, load_config
from AZQInsights.lib.ai_analyst import discover_local_models, run_ai_analysis
from AZQInsights.lib.api_monitor import get_monitor_summary, get_recent_api_logs, record_api_call
from AZQInsights.lib.mcp_client import AZQInsightsBridge
from AZQInsights.lib.option_chain_tracker import OptionChainTracker, fetch_kotak_index_quote
from AZQInsights.lib.rest_client import KotakNeoAuthError, KotakNeoRestClient
from AZQInsights.lib.azq_analytics import INDEX_META, AnalyticsZoneQAnalytics

router = APIRouter(tags=["AZQInsights"])

_rest = KotakNeoRestClient()
_mcp = AZQInsightsBridge()
_option_chain = OptionChainTracker(_rest)
_analytics = AnalyticsZoneQAnalytics(_rest, _option_chain)

_KOTAK_DATA = KOTAK_ROOT / "data"
_chart_workspace = ChartWorkspaceStore(
    defaults_path=_KOTAK_DATA / "chart_defaults.json",
    drawings_path=_KOTAK_DATA / "drawings.json",
    layouts_path=_KOTAK_DATA / "symbol_layouts.json",
)
_chart_indicators = IndicatorStore(path=_KOTAK_DATA / "indicators.json")


async def _kotak_candle_fetcher(
    symbol: str, timeframe: str, bars: int, source_override: Optional[str] = None
) -> Dict[str, Any]:
    sym = symbol.upper().strip()
    meta = INDEX_META.get(sym, INDEX_META["BANKNIFTY"])
    cfg = load_config()
    chart_cfg = cfg.get("chart_data_source", {})
    chart_source = (source_override or chart_cfg.get("active") or "primary_feed").strip()
    if chart_source == "historical_feed":
        chart_source = "yahoo_finance"
    elif chart_source == "quote_feed":
        chart_source = "google_finance"
    elif chart_source == "primary_feed":
        chart_source = "kotak_neo"
    elif chart_source == "secondary_feed":
        chart_source = "kite"
    spot = meta["default_spot"]
    source_label = chart_source
    day_o = day_h = day_l = prev_c = None
    kotak_live = False

    if chart_source in ("kotak_neo", "kite") and _rest.session.is_authenticated:
        try:
            q = await fetch_kotak_index_quote(_rest, sym, caller="chart_studio")
            item = q[0] if isinstance(q, list) and q else (q.get("data", [{}])[0] if isinstance(q, dict) else {})
            ltp = float(item.get("ltp", 0) or 0)
            if ltp > 0:
                spot = ltp
                kotak_live = True
                record_live_tick(sym, ltp, int(float(item.get("volume", 0) or 0)))
            ohlc = item.get("ohlc") or {}
            day_o = float(ohlc.get("open", 0) or 0) or None
            day_h = float(ohlc.get("high", 0) or 0) or None
            day_l = float(ohlc.get("low", 0) or 0) or None
            prev_c = float(ohlc.get("close", 0) or 0) or None
        except Exception:
            pass

    tf_sec = TIMEFRAME_SECONDS.get(timeframe, 300)
    candles: List[Dict[str, Any]] = []

    if chart_source == "yahoo_finance":
        t0 = time.perf_counter()
        candles = fetch_yahoo_ohlcv(sym, timeframe=timeframe, bars=bars)
        did_http, st_code, err_msg = was_last_fetch_http("yahoo_finance", sym)
        if did_http:
            record_api_call(
                "GET",
                f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?interval={timeframe}",
                st_code or (200 if candles else 404),
                (time.perf_counter() - t0) * 1000.0,
                caller="chart_studio",
                source="yahoo_finance",
                error=err_msg,
            )
        if candles:
            spot = candles[-1]["close"]
            source_label = "yahoo_finance"
    elif chart_source == "google_finance":
        t0 = time.perf_counter()
        gf_px = fetch_google_finance_quote(sym)
        did_gf, gf_code, gf_err = was_last_fetch_http("google_finance", sym)
        if did_gf:
            gf_slug = GOOGLE_SYMBOL_MAP.get(sym, f"{sym}:NSE")
            record_api_call(
                "GET",
                f"https://www.google.com/finance/quote/{gf_slug}",
                gf_code or (200 if (gf_px and gf_px > 0) else 404),
                (time.perf_counter() - t0) * 1000.0,
                caller="chart_studio",
                source="google_finance",
                error=gf_err,
            )
        if gf_px and gf_px > 0:
            spot = gf_px
        t1 = time.perf_counter()
        candles = fetch_yahoo_ohlcv(sym, timeframe=timeframe, bars=bars) if tf_sec >= 60 else []
        did_yf, yf_code, yf_err = was_last_fetch_http("yahoo_finance", sym)
        if tf_sec >= 60 and did_yf:
            record_api_call(
                "GET",
                f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?interval={timeframe}",
                yf_code or (200 if candles else 404),
                (time.perf_counter() - t1) * 1000.0,
                caller="chart_studio_gf_history",
                source="yahoo_finance",
                error=yf_err,
            )
        if candles:
            candles = blend_live_quote_into_candles(candles, spot)
            source_label = "google_finance"
    elif chart_source == "kite":
        t0 = time.perf_counter()
        candles = fetch_yahoo_ohlcv(sym, timeframe=timeframe, bars=bars) if tf_sec >= 60 else []
        did_yf, yf_code, yf_err = was_last_fetch_http("yahoo_finance", sym)
        if did_yf:
            record_api_call(
                "GET",
                f"https://api.kite.trade/instruments/historical/{sym}?interval={timeframe}",
                yf_code or (200 if candles else 404),
                (time.perf_counter() - t0) * 1000.0,
                caller="chart_studio",
                source="kite",
                error=yf_err,
            )
        if candles and kotak_live:
            candles = blend_live_quote_into_candles(candles, spot, day_o, day_h, day_l)
        source_label = "kite"
    else:
        # Default: kotak_neo (live quote + tick buffer for seconds, real history + live Kotak candle for >=1m)
        if tf_sec >= 60 and chart_cfg.get("fallback_to_yahoo", True):
            t0 = time.perf_counter()
            candles = fetch_yahoo_ohlcv(sym, timeframe=timeframe, bars=bars)
            did_yf, yf_code, yf_err = was_last_fetch_http("yahoo_finance", sym)
            if did_yf:
                record_api_call(
                    "GET",
                    f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?interval={timeframe}",
                    yf_code or (200 if candles else 404),
                    (time.perf_counter() - t0) * 1000.0,
                    caller="chart_studio_history",
                    source="yahoo_finance",
                    error=yf_err,
                )
        if candles:
            if kotak_live:
                candles = blend_live_quote_into_candles(candles, spot, day_o, day_h, day_l)
                source_label = "kotak_neo_live"
            else:
                spot = candles[-1]["close"]
                source_label = "kotak_neo_history"

    if not candles:
        candles = build_candles(
            sym,
            spot_price=spot,
            timeframe=timeframe,
            bars=bars,
            day_open=day_o,
            day_high=day_h,
            day_low=day_l,
            prev_close=prev_c,
        )
        source_label = "kotak_neo_tick_buffer" if (kotak_live and tf_sec < 60) else (
            "kotak_neo_live" if kotak_live else "simulated_fallback"
        )

    return {
        "candles": candles,
        "spot_price": spot,
        "source": source_label,
        "chart_data_source": chart_source,
    }


router.include_router(create_chart_router(_chart_workspace, _chart_indicators, _kotak_candle_fetcher))


class TotpLoginPayload(BaseModel):
    mobile_number: str
    ucc: str
    totp: str
    consumer_key: Optional[str] = None


class MpinValidatePayload(BaseModel):
    mpin: str


class TokenConnectPayload(BaseModel):
    auth_token: str
    sid: str = ""
    consumer_key: str = ""
    base_url: str = ""


class LimitsPayload(BaseModel):
    segment: str = "ALL"
    exchange: str = "ALL"
    product: str = "ALL"


class McpCallPayload(BaseModel):
    tool_name: str
    arguments: Optional[Dict[str, Any]] = None
    bearer_token: Optional[str] = None


def _handle_error(exc: Exception) -> HTTPException:
    if isinstance(exc, GuardrailViolation):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, KotakNeoAuthError):
        return HTTPException(status_code=401, detail=str(exc))
    if isinstance(exc, httpx.HTTPStatusError):
        return HTTPException(status_code=exc.response.status_code, detail=exc.response.text)
    return HTTPException(status_code=502, detail=str(exc))


@router.get("/health")
async def health() -> Dict[str, Any]:
    return {
        "status": "ok",
        "service": "AZQInsights",
        "mode": "strict_read_only",
        "zero_money_transactions": True,
        "session": _rest.session_status(caller="fastapi_health"),
        "provider_health": get_provider_health(),
    }


@router.get("/session/status")
async def session_status() -> Dict[str, Any]:
    return _rest.session_status(caller="fastapi")


@router.post("/session/totp-login")
async def session_totp_login(body: TotpLoginPayload) -> Dict[str, Any]:
    if body.consumer_key:
        _rest.session.consumer_key = body.consumer_key
    try:
        return await _rest.totp_login(body.mobile_number, body.ucc, body.totp, caller="fastapi")
    except Exception as exc:
        raise _handle_error(exc) from exc


@router.post("/session/mpin-validate")
async def session_mpin_validate(body: MpinValidatePayload) -> Dict[str, Any]:
    try:
        return await _rest.totp_validate(body.mpin, caller="fastapi")
    except Exception as exc:
        raise _handle_error(exc) from exc


@router.post("/session/token-connect")
async def session_token_connect(body: TokenConnectPayload) -> Dict[str, Any]:
    try:
        return _rest.set_token_session(
            auth_token=body.auth_token,
            sid=body.sid,
            consumer_key=body.consumer_key,
            base_url=body.base_url,
            caller="fastapi",
        )
    except Exception as exc:
        raise _handle_error(exc) from exc


@router.post("/session/logout")
async def session_logout() -> Dict[str, Any]:
    return _rest.logout(caller="fastapi")


@router.get("/portfolio/holdings")
async def portfolio_holdings() -> Dict[str, Any]:
    try:
        return await _rest.get_holdings(caller="fastapi")
    except Exception as exc:
        raise _handle_error(exc) from exc


@router.get("/portfolio/positions")
async def portfolio_positions() -> Dict[str, Any]:
    try:
        return await _rest.get_positions(caller="fastapi")
    except Exception as exc:
        raise _handle_error(exc) from exc


@router.post("/portfolio/limits")
async def portfolio_limits(body: Optional[LimitsPayload] = None) -> Dict[str, Any]:
    req = body or LimitsPayload()
    try:
        return await _rest.get_limits(
            segment=req.segment, exchange=req.exchange, product=req.product, caller="fastapi"
        )
    except Exception as exc:
        raise _handle_error(exc) from exc


@router.post("/portfolio/margin-check")
async def portfolio_margin_check(payload: Dict[str, Any]) -> Dict[str, Any]:
    try:
        return await _rest.check_margin(payload, caller="fastapi")
    except Exception as exc:
        raise _handle_error(exc) from exc


@router.get("/orders")
async def orders_list() -> Dict[str, Any]:
    try:
        return await _rest.get_orders(caller="fastapi")
    except Exception as exc:
        raise _handle_error(exc) from exc


@router.get("/orders/history")
async def orders_history(order_number: str = Query(...)) -> Dict[str, Any]:
    try:
        return await _rest.get_order_history(order_number, caller="fastapi")
    except Exception as exc:
        raise _handle_error(exc) from exc


@router.get("/orders/detail/{order_number}")
async def orders_detail(order_number: str) -> Dict[str, Any]:
    try:
        return await _rest.get_order_detail(order_number, caller="fastapi")
    except Exception as exc:
        raise _handle_error(exc) from exc


@router.get("/orders/trades")
async def orders_trades() -> Dict[str, Any]:
    try:
        return await _rest.get_trades(caller="fastapi")
    except Exception as exc:
        raise _handle_error(exc) from exc


@router.get("/market/quotes")
async def market_quotes(
    exchange_segment: str = Query(..., description="e.g. nse_cm, bse_cm, nse_fo"),
    symbol: str = Query(..., description="e.g. RELIANCE, NIFTY"),
    filter_name: str = Query("all"),
) -> Any:
    try:
        return await _rest.get_quotes(exchange_segment, symbol, filter_name=filter_name, caller="fastapi")
    except Exception as exc:
        raise _handle_error(exc) from exc


@router.get("/market/scrip-master")
async def market_scrip_master() -> Dict[str, Any]:
    try:
        return await _rest.get_scrip_master(caller="fastapi")
    except Exception as exc:
        raise _handle_error(exc) from exc


@router.get("/mcp/config")
async def mcp_config() -> Dict[str, Any]:
    return _mcp.get_config_snippet(caller="fastapi")


@router.get("/mcp/tools")
async def mcp_tools() -> Dict[str, Any]:
    return {"tools": _mcp.list_readonly_tools(caller="fastapi")}


@router.post("/mcp/call")
async def mcp_call(body: McpCallPayload) -> Dict[str, Any]:
    try:
        return await _mcp.call_remote_tool(
            body.tool_name,
            arguments=body.arguments,
            bearer_token=body.bearer_token,
            caller="fastapi_mcp_bridge",
        )
    except Exception as exc:
        raise _handle_error(exc) from exc


class OptionChainConfigPayload(BaseModel):
    underlying: str = "NIFTY"
    strikes: Optional[list[Dict[str, Any]]] = None
    step: Optional[int] = None
    spot_price: Optional[float] = None


@router.get("/option-chain/snapshot")
async def option_chain_snapshot(strikes: int = Query(9, ge=3, le=21)) -> Dict[str, Any]:
    try:
        return await _option_chain.snapshot(strike_count=strikes)
    except Exception as exc:
        raise _handle_error(exc) from exc


@router.post("/option-chain/config")
async def option_chain_config(body: OptionChainConfigPayload) -> Dict[str, Any]:
    return _option_chain.configure(
        underlying=body.underlying,
        strikes=body.strikes,
        step=body.step,
        spot_price=body.spot_price,
    )


@router.get("/option-chain/banknifty-spread")
async def banknifty_spread(
    range_pts: int = Query(300, ge=100, le=1000),
    step: int = Query(100, ge=50, le=500),
    lot_size: int = Query(30, ge=1, le=500),
) -> Dict[str, Any]:
    try:
        if _option_chain._underlying != "BANKNIFTY" or _option_chain._step != step:
            _option_chain.configure(underlying="BANKNIFTY", step=step)
        strike_count = (range_pts // step) * 2 + 1
        snap = await _option_chain.snapshot(strike_count=strike_count)
        in_range_rows = [
            r for r in snap["rows"] if abs(r["strike"] - snap["atm_strike"]) <= range_pts
        ]
        spreads = _option_chain.build_spreads(
            in_range_rows, snap["atm_strike"], range_pts=range_pts, lot_size=lot_size
        )
        return {
            **snap,
            "range_pts": range_pts,
            "step": step,
            "lot_size": lot_size,
            "rows": in_range_rows,
            "spreads": spreads,
        }
    except Exception as exc:
        raise _handle_error(exc) from exc


class StrategyPayoffPayload(BaseModel):
    spot: float
    legs: list[Dict[str, Any]]
    lot_size: int = 30
    dte_days: float = 12.0
    sim_dte_days: Optional[float] = None


class AiAnalyzePayload(BaseModel):
    provider: str = "ollama"
    symbol: str = "BANKNIFTY"
    model: str = ""
    api_key: str = ""
    local_url: str = ""
    user_question: str = ""


@router.get("/suite/expiries")
async def suite_expiries(symbol: str = Query("BANKNIFTY")) -> Dict[str, Any]:
    try:
        exps = await _option_chain.get_expiries(symbol=symbol)
        return {"symbol": symbol.upper(), "expiries": exps}
    except Exception as exc:
        raise _handle_error(exc) from exc


@router.get("/suite/overview")
async def suite_overview(
    symbol: str = Query("BANKNIFTY"),
    strikes: int = Query(31, ge=0, le=200),
    dte_days: float = Query(12.0, ge=0.25, le=90.0),
    expiry: Optional[int] = Query(None),
    custom_strikes: Optional[str] = Query(None),
    force_refresh: bool = Query(False),
) -> Dict[str, Any]:
    try:
        parsed_cs = (
            [int(x.strip()) for x in custom_strikes.split(",") if x.strip().isdigit()]
            if custom_strikes
            else None
        )
        return await _analytics.get_full_option_chain(
            symbol=symbol,
            strike_count=strikes,
            dte_days=dte_days,
            expiry=expiry,
            custom_strikes=parsed_cs,
            force_refresh=force_refresh,
        )
    except Exception as exc:
        raise _handle_error(exc) from exc


@router.get("/suite/options-lab/{tool}")
async def suite_options_lab(
    tool: str,
    symbol: str = Query("BANKNIFTY"),
    strikes: int = Query(11, ge=5, le=25),
) -> Dict[str, Any]:
    try:
        return await _analytics.get_options_lab(tool=tool, symbol=symbol, strike_count=strikes)
    except Exception as exc:
        raise _handle_error(exc) from exc


@router.get("/suite/future-lab/{tool}")
async def suite_future_lab(tool: str, symbol: str = Query("BANKNIFTY")) -> Dict[str, Any]:
    try:
        return await _analytics.get_future_lab(tool=tool, symbol=symbol)
    except Exception as exc:
        raise _handle_error(exc) from exc


@router.get("/suite/analyse/{tool}")
async def suite_analyse(tool: str) -> Dict[str, Any]:
    try:
        return await _analytics.get_analyse(tool=tool)
    except Exception as exc:
        raise _handle_error(exc) from exc


@router.post("/suite/strategy/payoff")
async def suite_strategy_payoff(body: StrategyPayoffPayload) -> Dict[str, Any]:
    return _analytics.compute_strategy_payoff(
        spot=body.spot,
        legs=body.legs,
        lot_size=body.lot_size,
        dte_days=body.dte_days,
        sim_dte_days=body.sim_dte_days,
    )


@router.get("/suite/ai/models")
async def suite_ai_models(ollama_url: str = Query("http://127.0.0.1:11434")) -> Dict[str, Any]:
    return await discover_local_models(ollama_url=ollama_url)


class DataSourceTogglePayload(BaseModel):
    active: str


@router.get("/monitor/summary")
async def monitor_summary(limit: int = Query(200, ge=10, le=1000)) -> Dict[str, Any]:
    cfg = load_config()
    return {
        **get_monitor_summary(limit=limit),
        "version": cfg.get("version", "1.3.0"),
        "data_source": cfg.get("data_source", {"active": "kotak_neo", "available": ["kotak_neo", "kite_mcp"]}),
        "session": _rest.session_status(caller="monitor"),
    }


@router.get("/monitor/logs")
async def monitor_logs(limit: int = Query(50, ge=1, le=500)) -> Dict[str, Any]:
    return {"logs": get_recent_api_logs(limit=limit)}


@router.get("/config/source")
async def get_data_source() -> Dict[str, Any]:
    cfg = load_config()
    return cfg.get("data_source", {"active": "kotak_neo", "available": ["kotak_neo", "kite_mcp"]})


@router.post("/config/source")
async def set_data_source(body: DataSourceTogglePayload) -> Dict[str, Any]:
    import json

    cfg = load_config()
    ds = cfg.setdefault("data_source", {"active": "kotak_neo", "available": ["kotak_neo", "kite_mcp"]})
    if body.active not in ds.get("available", ["kotak_neo", "kite_mcp"]):
        raise HTTPException(status_code=400, detail=f"Invalid source '{body.active}'.")
    ds["active"] = body.active
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    return ds


@router.get("/config/chart-source")
async def get_chart_source() -> Dict[str, Any]:
    cfg = load_config()
    return cfg.get(
        "chart_data_source",
        {"active": "kotak_neo", "available": ["kotak_neo", "kite", "yahoo_finance", "google_finance"]},
    )


@router.post("/config/chart-source")
async def set_chart_source(body: DataSourceTogglePayload) -> Dict[str, Any]:
    import json

    cfg = load_config()
    cs = cfg.setdefault(
        "chart_data_source",
        {"active": "kotak_neo", "available": ["kotak_neo", "kite", "yahoo_finance", "google_finance"], "fallback_to_yahoo": True},
    )
    if body.active not in cs.get("available", ["kotak_neo", "kite", "yahoo_finance", "google_finance"]):
        raise HTTPException(status_code=400, detail=f"Invalid chart source '{body.active}'.")
    cs["active"] = body.active
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    return cs


@router.post("/suite/ai/analyze")
async def suite_ai_analyze(body: AiAnalyzePayload) -> Dict[str, Any]:
    try:
        chain = await _analytics.get_full_option_chain(symbol=body.symbol, strike_count=11)
        return await run_ai_analysis(
            provider=body.provider,
            chain=chain,
            model=body.model,
            api_key=body.api_key,
            local_url=body.local_url,
            user_question=body.user_question,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except Exception as exc:
        raise _handle_error(exc) from exc


# ---------- Shared Breakout & EMA Screener (reusing AZQScreener screener_engine) ----------
from AZQScreener.lib.screener_engine import (  # noqa: E402
    get_technical_deep_dive,
    load_signal_history,
    load_universe,
    run_screener_scan,
)


@router.get("/screener/scan")
async def kotak_screener_scan(
    scope: str = Query("stocks"),
    timeframe: str = Query("DAILY"),
    limit: Optional[int] = Query(None, ge=1, le=500),
    refresh: bool = Query(False),
) -> Dict[str, Any]:
    return run_screener_scan(scope=scope, timeframe=timeframe, limit=limit, force_refresh=refresh)


@router.get("/screener/technical")
async def kotak_screener_technical(
    ticker: str = Query("RELIANCE"),
    asset_type: str = Query("Stocks"),
    timeframe: str = Query("DAILY"),
) -> Dict[str, Any]:
    return get_technical_deep_dive(ticker=ticker, asset_type=asset_type, timeframe=timeframe)


@router.get("/screener/history")
async def kotak_screener_history() -> Dict[str, Any]:
    return load_signal_history()


@router.get("/screener/universe")
async def kotak_screener_universe() -> Dict[str, Any]:
    return load_universe()
