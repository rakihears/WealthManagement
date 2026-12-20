"""
Lightweight Serverless FastAPI Entrypoint for Vercel Hobby Deployment
Serves the full NSE Breakout & EMA Screener (637 stocks + 50 indices)
using async httpx Yahoo Finance chart API (zero pandas/numpy/yfinance bloat).
"""

from __future__ import annotations

import asyncio
import json
import math
import random
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse  # noqa: E402
from pydantic import BaseModel

try:
    from .ip_observability import ip_observability_middleware
except ImportError:
    from ip_observability import ip_observability_middleware  # type: ignore

BASE_DIR = Path(__file__).resolve().parent.parent
ASSETS_DIR = Path(__file__).resolve().parent / "_assets"
UNIVERSE_PATH = (BASE_DIR / "data" / "screener_universe.json") if (BASE_DIR / "data" / "screener_universe.json").exists() else (ASSETS_DIR / "screener_universe.json")
PUBLIC_DIR = (BASE_DIR / "public") if (BASE_DIR / "public" / "screener.html").exists() else ASSETS_DIR

INDEX_YAHOO_MAP: Dict[str, str] = {
    "INDEXNSE:NIFTY_50": "^NSEI",
    "INDEXNSE:NIFTY_BANK": "^NSEBANK",
    "INDEXNSE:NIFTY_500": "^CRSLDX",
    "INDEXNSE:INDIA_VIX": "^INDIAVIX",
    "INDEXNSE:NIFTY_IT": "^CNXIT",
    "INDEXNSE:NIFTY_AUTO": "^CNXAUTO",
    "INDEXNSE:NIFTY_FIN_SERVICE": "NIFTY_FIN_SERVICE.NS",
    "INDEXNSE:NIFTY_PHARMA": "^CNXPHARMA",
    "INDEXNSE:NIFTY_FMCG": "^CNXFMCG",
    "INDEXNSE:NIFTY_METAL": "^CNXMETAL",
    "INDEXNSE:NIFTY_REALTY": "^CNXREALTY",
    "INDEXNSE:NIFTY_ENERGY": "^CNXENERGY",
    "INDEXNSE:NIFTY_INFRA": "^CNXINFRA",
    "INDEXNSE:NIFTY_MEDIA": "^CNXMEDIA",
    "INDEXNSE:NIFTY_PSU_BANK": "^CNXPSUBANK",
    "INDEXNSE:NIFTY_SMLCAP_100": "^CNXSC",
    "INDEXNSE:NIFTY_NEXT_50": "^NSMIDCP",
    "INDEXNSE:NIFTY_MIDCAP_50": "^NSEMDCP50",
    "INDEXBOM:SENSEX": "^BSESN",
}

_UNIVERSE_CACHE: Optional[Dict[str, List[Dict[str, str]]]] = None
_OHLC_MEM_CACHE: Dict[str, tuple[float, List[Dict[str, Any]]]] = {}
_HISTORY_MEM: Dict[str, Any] = {"events": [], "last_signals": {}}


def load_universe() -> Dict[str, List[Dict[str, str]]]:
    global _UNIVERSE_CACHE
    if _UNIVERSE_CACHE is None and UNIVERSE_PATH.exists():
        _UNIVERSE_CACHE = json.loads(UNIVERSE_PATH.read_text(encoding="utf-8"))
    return _UNIVERSE_CACHE or {"stocks": [], "indices": []}


def _ema_series(closes: List[float], period: int) -> List[float]:
    if not closes:
        return []
    alpha = 2.0 / (period + 1.0)
    out = [closes[0]]
    for px in closes[1:]:
        out.append(px * alpha + out[-1] * (1.0 - alpha))
    return out


def _rsi_series(closes: List[float], period: int = 14) -> List[Optional[float]]:
    n = len(closes)
    out: List[Optional[float]] = [None] * n
    if n <= period:
        return out
    gains = [0.0] + [max(0.0, closes[i] - closes[i - 1]) for i in range(1, n)]
    losses = [0.0] + [max(0.0, closes[i - 1] - closes[i]) for i in range(1, n)]
    for i in range(period, n):
        avg_g = sum(gains[i - period + 1 : i + 1]) / period
        avg_l = sum(losses[i - period + 1 : i + 1]) / period
        out[i] = 100.0 if avg_l == 0 else 100.0 - (100.0 / (1.0 + avg_g / avg_l))
    return out


def evaluate_technical_metrics(
    candles: List[Dict[str, Any]], is_index: bool = False, timeframe: str = "DAILY"
) -> Dict[str, Any]:
    if len(candles) < 25:
        return {}
    closes = [float(c["close"]) for c in candles]
    highs = [float(c["high"]) for c in candles]
    lows = [float(c["low"]) for c in candles]
    vols = [float(c.get("volume", 0) or 0) for c in candles]

    tf_u = timeframe.upper()
    is_intraday = tf_u in ("INTRADAY_15M", "15M", "INTRADAY")
    is_monthly = tf_u in ("MONTHLY", "1MO", "1M")
    p1, p2, p3, p4 = (5, 8, 13, 21) if is_intraday else ((10, 20, 50, 100) if is_monthly else (21, 34, 55, 89))
    ema21_s = _ema_series(closes, p1)
    ema34_s = _ema_series(closes, p2)
    ema55_s = _ema_series(closes, p3)
    ema89_s = _ema_series(closes, p4)
    ema200_s = _ema_series(closes, 200)
    rsi_s = _rsi_series(closes, 14)

    c_last = closes[-1]
    e21, e34, e55, e89, e200 = ema21_s[-1], ema34_s[-1], ema55_s[-1], ema89_s[-1], ema200_s[-1]
    rsi_val = rsi_s[-1] if rsi_s[-1] is not None else 50.0

    vwap_win = candles[-26:] if is_intraday else candles[-20:]
    pv_sum = sum(((x["high"] + x["low"] + x["close"]) / 3.0) * max(1.0, float(x.get("volume", 0) or 1.0)) for x in vwap_win)
    v_sum = sum(max(1.0, float(x.get("volume", 0) or 1.0)) for x in vwap_win)
    vwap_val = pv_sum / v_sum if v_sum else c_last

    smc_signal = "NEUTRAL"
    if len(candles) >= 12:
        swing_hi, swing_lo = max(highs[-11:-2]), min(lows[-11:-2])
        if c_last > swing_hi and closes[-2] <= swing_hi:
            smc_signal = "BOS BULLISH (OB Support)"
        elif c_last < swing_lo and closes[-2] >= swing_lo:
            smc_signal = "BOS BEARISH (OB Supply)"
        elif c_last > e21 and lows[-1] <= e34 and c_last > candles[-1]["open"]:
            smc_signal = "BULLISH OB RETEST"
        elif c_last < e21 and highs[-1] >= e34 and c_last < candles[-1]["open"]:
            smc_signal = "BEARISH OB RETEST"

    px_up = closes[-1] >= closes[-2]
    vol_up = vols[-1] >= (sum(vols[-10:]) / min(10, len(vols))) if vols[-1] > 0 else (rsi_val >= 52)
    buildup = (
        "L (Long Buildup)" if (px_up and vol_up) else
        "SC (Short Covering)" if (px_up and not vol_up) else
        "S (Short Buildup)" if (not px_up and vol_up) else "LU (Long Unwinding)"
    )

    ema_stack = (
        "BULLISH STACK" if e21 > e34 > e55 > e89 else
        "BEARISH STACK" if e21 < e34 < e55 < e89 else "MIXED / CONSOLIDATING"
    )
    pct_vs_21 = ((c_last - e21) / e21) * 100.0 if e21 else 0.0
    price_above_21 = f"YES (+{pct_vs_21:.2f}%)" if c_last > e21 else f"NO ({pct_vs_21:.2f}%)"
    ema_spread_pct = ((e21 - e89) / e89) * 100.0 if e89 else 0.0

    win_52 = min(len(highs), 252)
    high_52w, low_52w, ath_high = max(highs[-win_52:]), min(lows[-win_52:]), max(highs)
    high_20p = max(highs[-21:-1] if len(highs) >= 22 else highs[-20:])
    low_20p = min(lows[-21:-1] if len(lows) >= 22 else lows[-20:])

    idx_5 = max(0, len(ema21_s) - 6)
    ema_cross = (
        "FRESH GOLDEN CROSS (<=5 bars)" if (e21 > e89 and ema21_s[idx_5] <= ema89_s[idx_5]) else
        "BULLISH (EMA21 > EMA89)" if e21 > e89 else "BEARISH (EMA21 < EMA89)"
    )
    rsi_zone = (
        "OVERBOUGHT (>=70)" if rsi_val >= 70 else
        "BULLISH MOMENTUM (55-70)" if rsi_val >= 55 else
        "NEUTRAL (45-55)" if rsi_val >= 45 else
        "WEAK (30-45)" if rsi_val > 30 else "OVERSOLD (<=30)"
    )
    vol_ratio = round(vols[-1] / (sum(vols[-20:]) / min(20, len(vols))), 2) if (not is_index and vols[-1] > 0) else None
    vol_ok = (vol_ratio >= 1.2) if vol_ratio is not None else (rsi_val >= 55.0)

    if ema_stack == "BULLISH STACK" and c_last > high_20p and vol_ok:
        verdict = "CONFIRMED BREAKOUT"
    elif ema_stack == "BULLISH STACK" and c_last > e21 and rsi_val >= 50.0:
        verdict = "BULLISH TREND (WATCH R)"
    elif c_last > high_20p and vol_ok:
        verdict = "EARLY BREAKOUT (STACK FORMING)"
    elif c_last < e89:
        verdict = "BEARISH / BELOW EMA 89"
    else:
        verdict = "CONSOLIDATING / NEUTRAL"

    if verdict == "CONFIRMED BREAKOUT" or (ema_stack == "BULLISH STACK" and c_last > e21 and rsi_val >= 60.0):
        signal = "STRONG BUY"
    elif verdict == "EARLY BREAKOUT (STACK FORMING)" or (ema_stack == "BULLISH STACK" and c_last > e21 and rsi_val >= 50.0):
        signal = "BUY"
    elif ema_stack == "BEARISH STACK" and c_last < e89 and rsi_val < 45.0:
        signal = "STRONG SELL"
    elif verdict == "BEARISH / BELOW EMA 89" or (c_last < e89 and e21 < e89):
        signal = "SELL"
    elif ema_stack == "BULLISH STACK" or (c_last > e21 and rsi_val >= 45.0):
        signal = "HOLD"
    else:
        signal = "WATCH / NEUTRAL"

    diff_swing = c_last - high_20p
    pct_swing = (diff_swing / high_20p) * 100.0 if high_20p else 0.0
    pct_52w = ((c_last - high_52w) / high_52w) * 100.0 if high_52w else 0.0
    diff_ath = c_last - ath_high
    pct_ath = (diff_ath / ath_high) * 100.0 if ath_high else 0.0
    insight = (
        "NEAR ATH / BREAKOUT ZONE" if pct_ath >= -5.0 else
        "MODERATE PULLBACK (5-20% OFF ATH)" if pct_ath >= -20.0 else "DEEP CORRECTION (>20% OFF ATH)"
    )
    last_dt = datetime.fromtimestamp(candles[-1]["time"], tz=timezone.utc).strftime("%Y-%m-%d")

    return {
        "latest_date": last_dt, "close": round(c_last, 2),
        "ema21": round(e21, 2), "ema34": round(e34, 2), "ema55": round(e55, 2),
        "ema89": round(e89, 2), "ema200": round(e200, 2),
        "vwap": round(vwap_val, 2), "smc_signal": smc_signal, "buildup": buildup,
        "trade_signal": signal, "price_above_ema21": price_above_21,
        "price_vs_ema21_pct": round(pct_vs_21, 2), "ema_stack": ema_stack,
        "ema_spread_pct": round(ema_spread_pct, 2),
        "high_52w": round(high_52w, 2), "low_52w": round(low_52w, 2),
        "high_20p": round(high_20p, 2), "low_20p": round(low_20p, 2),
        "ema_cross": ema_cross, "rsi": round(rsi_val, 2), "rsi_zone": rsi_zone,
        "vol_ratio": vol_ratio, "breakout_verdict": verdict,
        "diff_swing": round(diff_swing, 2), "pct_swing": round(pct_swing, 2),
        "pct_52w": round(pct_52w, 2), "ath_high": round(ath_high, 2),
        "diff_ath": round(diff_ath, 2), "pct_ath": round(pct_ath, 2),
        "structure_insight": insight,
        "_series": {
            "ema21": [round(x, 2) for x in ema21_s], "ema34": [round(x, 2) for x in ema34_s],
            "ema55": [round(x, 2) for x in ema55_s], "ema89": [round(x, 2) for x in ema89_s],
            "ema200": [round(x, 2) for x in ema200_s],
            "rsi": [round(x, 2) if x is not None else None for x in rsi_s],
        },
    }


def _fallback_candles(symbol: str, base_px: float = 1500.0, bars: int = 120) -> List[Dict[str, Any]]:
    rng = random.Random(sum(ord(c) for c in symbol))
    now = int(time.time())
    px = base_px
    out = []
    for i in range(bars):
        o = px
        px = max(10.0, px * (1.0 + rng.gauss(0.0, 0.01)))
        out.append({
            "time": now - (bars - i) * 86400,
            "open": round(o, 2), "high": round(max(o, px) * 1.005, 2),
            "low": round(min(o, px) * 0.995, 2), "close": round(px, 2),
            "volume": rng.randint(50000, 500000),
        })
    return out


async def fetch_yahoo_chart_async(
    client: httpx.AsyncClient, yf_sym: str, timeframe: str
) -> List[Dict[str, Any]]:
    key = f"{yf_sym}:{timeframe}"
    cached = _OHLC_MEM_CACHE.get(key)
    if cached and (time.time() - cached[0]) < 180:
        return cached[1]
    tf_u = timeframe.upper()
    if tf_u in ("INTRADAY_15M", "15M"):
        rng_p, interval = "1mo", "15m"
    elif tf_u in ("MONTHLY", "1MO", "1M"):
        rng_p, interval = "10y", "1mo"
    elif tf_u == "WEEKLY":
        rng_p, interval = "3y", "1wk"
    else:
        rng_p, interval = "2y", "1d"
    try:
        r = await client.get(
            f"https://query1.finance.yahoo.com/v8/finance/chart/{yf_sym}",
            params={"range": rng_p, "interval": interval},
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=6.0,
        )
        if r.status_code != 200:
            return []
        res = r.json().get("chart", {}).get("result", [])
        if not res:
            return []
        ts_list = res[0].get("timestamp") or []
        q = (res[0].get("indicators", {}).get("quote") or [{}])[0]
        opens, highs, lows, closes, vols = q.get("open", []), q.get("high", []), q.get("low", []), q.get("close", []), q.get("volume", [])
        out: List[Dict[str, Any]] = []
        for i, t in enumerate(ts_list):
            o, h, lo, c = opens[i], highs[i], lows[i], closes[i]
            if any(v is None or (isinstance(v, float) and math.isnan(v)) for v in (o, h, lo, c)):
                continue
            v = vols[i] if i < len(vols) and vols[i] is not None else 0
            out.append({"time": int(t), "open": round(float(o), 2), "high": round(float(h), 2), "low": round(float(lo), 2), "close": round(float(c), 2), "volume": int(v)})
        if out:
            _OHLC_MEM_CACHE[key] = (time.time(), out)
        return out
    except Exception:
        return []


app = FastAPI(title="AnalyticsZoneQ AZQ Screener (Vercel)", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.middleware("http")(ip_observability_middleware)


@app.get("/health")
async def health_check():
    return {"status": "ok", "service": "AZQ Screener (Vercel)"}


@app.get("/")
@app.get("/screener")
async def serve_screener():
    return FileResponse(str(PUBLIC_DIR / "screener.html"), headers={"Cache-Control": "no-store"})


@app.get("/static/screener.js")
async def serve_screener_js():
    return FileResponse(str(PUBLIC_DIR / "screener.js"), headers={"Cache-Control": "no-store"})


@app.get("/static/common/azq_chart_widget.js")
async def serve_common_widget_js():
    return FileResponse(str(PUBLIC_DIR / "azq_chart_widget.js"), headers={"Cache-Control": "no-store"})


@app.get("/static/common/azq_nav_shell.js")
async def serve_common_nav_shell_js():
    return FileResponse(str(PUBLIC_DIR / "azq_nav_shell.js"), headers={"Cache-Control": "no-store"})


@app.get("/api/v1/azq/screener/universe")
async def api_universe():
    return load_universe()


@app.get("/api/v1/azq/screener/history")
async def api_history():
    return _HISTORY_MEM


@app.get("/api/v1/azq/screener/scan")
async def api_scan(
    scope: str = Query("stocks"),
    timeframe: str = Query("DAILY"),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=650),
    refresh: bool = Query(False),
):
    u = load_universe()
    u_key = scope if scope in ("indices", "us_stocks", "us_indices") else "stocks"
    items = u.get(u_key, [])
    total_count = len(items)
    batch = items[offset : offset + limit]

    async with httpx.AsyncClient() as client:
        sem = asyncio.Semaphore(12)

        async def _one(it: Dict[str, str]) -> Dict[str, Any]:
            async with sem:
                is_us = scope in ("us_stocks", "us_indices")
                is_idx = scope in ("indices", "us_indices")
                tkr = it["tv_symbol"] if is_idx else it["ticker"]
                if is_us:
                    yf_sym = tkr
                else:
                    yf_sym = INDEX_YAHOO_MAP.get(it.get("gf_symbol", ""), f"{tkr}.NS") if is_idx else f"{tkr}.NS"
                candles = await fetch_yahoo_chart_async(client, yf_sym, timeframe)
                if len(candles) < 25:
                    candles = _fallback_candles(tkr, 25000.0 if is_idx else 1500.0)
                m = evaluate_technical_metrics(candles, is_index=is_idx, timeframe=timeframe)
                m.pop("_series", None)
                return {
                    "asset_type": ("US Indices" if is_idx else "US Stocks") if is_us else ("Indices" if is_idx else "Stocks"),
                    "name": it["name"],
                    "ticker": tkr,
                    "sector": "Index" if is_idx else it.get("sector", ""),
                    "tv_url": f"https://www.tradingview.com/chart/?symbol={tkr if (is_us or ':' in tkr) else 'NSE:' + tkr}",
                    "nse_url": f"https://finance.yahoo.com/quote/{tkr}" if is_us else f"https://www.nseindia.com/get-quotes/equity?symbol={tkr}",
                    **m,
                }

        rows = await asyncio.gather(*[_one(it) for it in batch])

    for r in rows:
        _HISTORY_MEM["last_signals"][r["ticker"]] = r.get("trade_signal", "WATCH / NEUTRAL")

    return {
        "scope": scope,
        "timeframe": timeframe.upper(),
        "total_universe": total_count,
        "offset": offset,
        "limit": limit,
        "last_updated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "rows": rows,
    }


@app.get("/api/v1/azq/screener/technical")
async def api_technical(
    ticker: str = Query("RELIANCE"),
    asset_type: str = Query("Stocks"),
    timeframe: str = Query("DAILY"),
):
    u = load_universe()
    at_low = asset_type.lower()
    is_us = at_low.startswith("us")
    is_idx = "ind" in at_low
    tkr = ticker.upper().strip()
    meta = {"name": tkr, "ticker": tkr, "sector": "Index" if is_idx else ""}
    yf_sym = tkr if is_us else f"{tkr}.NS"
    if is_us and is_idx:
        for it in u.get("us_indices", []):
            if it["tv_symbol"].upper() == tkr or it["gf_symbol"].upper() == tkr:
                meta = {"name": it["name"], "ticker": it["tv_symbol"], "sector": "Index"}
                yf_sym = it["tv_symbol"]
                break
    elif is_us:
        for it in u.get("us_stocks", []):
            if it["ticker"].upper() == tkr:
                meta = it
                break
    elif is_idx:
        for it in u.get("indices", []):
            if it["tv_symbol"].upper() == tkr or it["gf_symbol"].upper() == tkr:
                meta = {"name": it["name"], "ticker": it["tv_symbol"], "sector": "Index"}
                yf_sym = INDEX_YAHOO_MAP.get(it["gf_symbol"], "^NSEI")
                break
    else:
        for it in u.get("stocks", []):
            if it["ticker"].upper() == tkr:
                meta = it
                break

    async with httpx.AsyncClient() as client:
        candles = await fetch_yahoo_chart_async(client, yf_sym, timeframe)
    if len(candles) < 25:
        candles = _fallback_candles(tkr, 25000.0 if is_idx else 1500.0)
    m = evaluate_technical_metrics(candles, is_index=is_idx, timeframe=timeframe)
    series = m.pop("_series", {"ema21": [], "ema34": [], "ema55": [], "ema89": [], "rsi": []})
    chart_markers = []
    e21_s, e34_s, e55_s, e89_s, rsi_s = series.get("ema21", []), series.get("ema34", []), series.get("ema55", []), series.get("ema89", []), series.get("rsi", [])
    highs_list = [float(c["high"]) for c in candles]
    prev_sig = ""
    for i in range(20, len(candles)):
        if i >= len(e21_s) or i >= len(e89_s):
            break
        cv, e1, e2, e3, e4 = float(candles[i]["close"]), e21_s[i], e34_s[i], e55_s[i], e89_s[i]
        rv = float(rsi_s[i]) if (i < len(rsi_s) and rsi_s[i] is not None) else 50.0
        h20 = max(highs_list[max(0, i - 20):i]) if i > 0 else highs_list[0]
        bull, bear = (e1 > e2 > e3 > e4), (e1 < e2 < e3 < e4)
        if (bull and cv > h20 and rv >= 55.0) or (bull and cv > e1 and rv >= 60.0):
            sig = "STRONG BUY"
        elif (cv > h20 and rv >= 55.0) or (bull and cv > e1 and rv >= 50.0):
            sig = "BUY"
        elif bear and cv < e4 and rv < 45.0:
            sig = "STRONG SELL"
        elif cv < e4 and e1 < e4:
            sig = "SELL"
        elif bull or (cv > e1 and rv >= 45.0):
            sig = "HOLD"
        else:
            sig = "WATCH"
        if sig != "WATCH" and (sig != prev_sig or i == len(candles) - 1):
            is_b, is_h = "BUY" in sig, sig == "HOLD"
            chart_markers.append({
                "time": candles[i]["time"],
                "position": "belowBar" if is_b else "aboveBar",
                "color": "#10b981" if sig == "STRONG BUY" else ("#34d399" if is_b else ("#f59e0b" if is_h else ("#ef4444" if sig == "STRONG SELL" else "#f87171"))),
                "shape": "arrowUp" if is_b else ("circle" if is_h else "arrowDown"),
                "text": sig,
            })
        prev_sig = sig
    dt_fmt = "%Y-%m-%d %H:%M" if timeframe.upper() == "INTRADAY_15M" else "%Y-%m-%d"
    hist_table = []
    for i in range(len(candles) - 1, max(-1, len(candles) - 121), -1):
        c = candles[i]
        prev_c = candles[i - 1]["close"] if i > 0 else c["close"]
        diff = c["close"] - prev_c
        hist_table.append({
            "date": datetime.fromtimestamp(c["time"], tz=timezone.utc).strftime(dt_fmt),
            **c,
            "ema21": series["ema21"][i] if i < len(series["ema21"]) else None,
            "ema34": series["ema34"][i] if i < len(series["ema34"]) else None,
            "ema55": series["ema55"][i] if i < len(series["ema55"]) else None,
            "ema89": series["ema89"][i] if i < len(series["ema89"]) else None,
            "gain": round(max(0.0, diff), 2),
            "loss": round(max(0.0, -diff), 2),
            "rsi": series["rsi"][i] if i < len(series["rsi"]) else None,
        })
    sym_out = meta.get("ticker", tkr)
    return {
        "asset_type": "Indices" if is_idx else "Stocks",
        "name": meta.get("name", tkr),
        "ticker": sym_out,
        "sector": meta.get("sector", ""),
        "timeframe": timeframe.upper(),
        "tv_url": f"https://in.tradingview.com/chart/?symbol={sym_out if (is_us or ':' in sym_out) else 'NSE:' + sym_out}",
        "nse_url": f"https://www.nseindia.com/get-quotes/equity?symbol={sym_out}",
        "metrics": m,
        "candles": candles,
        "series": series,
        "chart_markers": chart_markers,
        "history_table": hist_table,
    }


class UniverseReq(BaseModel):
    name: str
    ticker: str = ""
    sector: str = ""
    tv_symbol: str = ""
    gf_symbol: str = ""


@app.get("/static/{filename}")
async def serve_static(filename: str):
    target = PUBLIC_DIR / filename
    if not target.exists():
        target = ASSETS_DIR / filename
    if not target.exists():
        raise HTTPException(status_code=404, detail="Asset not found")
    return FileResponse(str(target))


@app.post("/api/v1/azq/screener/universe/stocks")
@app.post("/api/v1/azq/screener/universe/indices")
@app.post("/api/v1/azq/screener/universe/us-stocks")
@app.post("/api/v1/azq/screener/universe/us-indices")
async def add_stock(body: UniverseReq):
    raise HTTPException(status_code=501, detail="Read-only serverless deployment — add/remove items locally on http://127.0.0.1:8010")
