"""
NSE Breakout & EMA Ribbon Screener Engine for AZQScreener
Implements 100% of the 'Screened Stocks List' workbook:
- EMA Ribbon (21, 34, 55, 89)
- RSI (14) & RSI Zone
- Volume vs 20-Period Avg
- 52W High/Low, 20P High/Low, Swing High & ATH Drawdown
- Breakout Verdict & Trade Signal rules
- Signal State-Change History & Live Snapshot
- Universe Management (Base Stocks List & Indices India)
"""

from __future__ import annotations

import json
import math
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from CommonChartKit.ohlc_provider import build_candles, fetch_yahoo_ohlcv
from CommonChartKit.ts_store import get_ts_store

KITE_DATA_DIR = Path(__file__).resolve().parent.parent / "data"
UNIVERSE_PATH = KITE_DATA_DIR / "screener_universe.json"
HISTORY_PATH = KITE_DATA_DIR / "signal_history.json"
CACHE_PATH = KITE_DATA_DIR / "screener_cache.json"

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
    "INDEXNSE:NIFTY_PVT_BANK": "NIFTY_PVT_BANK.NS",
    "INDEXNSE:NIFTY_MIDCAP_100": "NIFTY_MIDCAP_100.NS",
    "INDEXNSE:NIFTY_SMLCAP_100": "^CNXSC",
    "INDEXNSE:NIFTY_NEXT_50": "^NSMIDCP",
    "INDEXNSE:NIFTY_MIDCAP_50": "^NSEMDCP50",
    "INDEXBOM:SENSEX": "^BSESN",
    "INDEXBOM:BSE_MIDCAP": "BSE-MIDCAP.BO",
    "INDEXBOM:BSE_SMLCAP": "BSE-SMLCAP.BO",
}


def _dedupe_universe(data: Dict[str, List[Dict[str, str]]]) -> Dict[str, List[Dict[str, str]]]:
    """Ensure unique stocks by uppercase ticker and unique indices by uppercase tv_symbol."""
def _dedupe_stock_list(items: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    seen: Dict[str, Dict[str, str]] = {}
    for item in items:
        tkr = str(item.get("ticker", "")).strip().upper()
        if not tkr:
            continue
        if tkr not in seen:
            seen[tkr] = {
                "name": str(item.get("name", tkr)).strip() or tkr,
                "ticker": tkr,
                "sector": str(item.get("sector", "")).strip(),
            }
        elif not seen[tkr]["sector"] and str(item.get("sector", "")).strip():
            seen[tkr]["sector"] = str(item.get("sector", "")).strip()
    return list(seen.values())


def _dedupe_index_list(items: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    seen: Dict[str, Dict[str, str]] = {}
    for item in items:
        tv = str(item.get("tv_symbol", "")).strip().upper()
        if not tv:
            continue
        if tv not in seen:
            seen[tv] = {
                "tv_symbol": tv,
                "gf_symbol": str(item.get("gf_symbol", "")).strip(),
                "name": str(item.get("name", tv)).strip() or tv,
            }
    return list(seen.values())


def _dedupe_universe(data: Dict[str, List[Dict[str, str]]]) -> Dict[str, List[Dict[str, str]]]:
    """Ensure unique India & US stocks by ticker and indices by tv_symbol."""
    return {
        "stocks": _dedupe_stock_list(data.get("stocks", [])),
        "indices": _dedupe_index_list(data.get("indices", [])),
        "us_stocks": _dedupe_stock_list(data.get("us_stocks", [])),
        "us_indices": _dedupe_index_list(data.get("us_indices", [])),
    }


def load_universe() -> Dict[str, List[Dict[str, str]]]:
    if UNIVERSE_PATH.exists():
        raw = json.loads(UNIVERSE_PATH.read_text(encoding="utf-8"))
        return _dedupe_universe(raw)
    return {"stocks": [], "indices": [], "us_stocks": [], "us_indices": []}


def save_universe(data: Dict[str, List[Dict[str, str]]]) -> None:
    UNIVERSE_PATH.parent.mkdir(parents=True, exist_ok=True)
    clean = _dedupe_universe(data)
    UNIVERSE_PATH.write_text(json.dumps(clean, indent=2) + "\n", encoding="utf-8")


def load_signal_history() -> Dict[str, Any]:
    if HISTORY_PATH.exists():
        return json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
    return {"events": [], "last_signals": {}}


def save_signal_history(data: Dict[str, Any]) -> None:
    HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    HISTORY_PATH.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _ema_series(closes: List[float], period: int) -> List[float]:
    """Exponential Moving Average matching Google Sheets SCAN(c_1, cl_s, ...)."""
    if not closes:
        return []
    alpha = 2.0 / (period + 1.0)
    out = [closes[0]]
    for px in closes[1:]:
        out.append(px * alpha + out[-1] * (1.0 - alpha))
    return out


def _rsi_series(closes: List[float], period: int = 14) -> List[Optional[float]]:
    """14-period RSI matching the sheet's average gain / average loss formula."""
    n = len(closes)
    out: List[Optional[float]] = [None] * n
    if n <= period:
        return out
    gains: List[float] = [0.0]
    losses: List[float] = [0.0]
    for i in range(1, n):
        diff = closes[i] - closes[i - 1]
        gains.append(max(0.0, diff))
        losses.append(max(0.0, -diff))
    for i in range(period, n):
        avg_g = sum(gains[i - period + 1 : i + 1]) / period
        avg_l = sum(losses[i - period + 1 : i + 1]) / period
        if avg_l == 0:
            out[i] = 100.0
        else:
            rs = avg_g / avg_l
            out[i] = 100.0 - (100.0 / (1.0 + rs))
    return out


def evaluate_technical_metrics(
    candles: List[Dict[str, Any]],
    is_index: bool = False,
    timeframe: str = "DAILY",
) -> Dict[str, Any]:
    """Compute all Screened Stocks List metrics, Intraday (5/8/13/21) + EMA200, VWAP, SMC & L/SC/S/LU."""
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
    e21 = ema21_s[-1]
    e34 = ema34_s[-1]
    e55 = ema55_s[-1]
    e89 = ema89_s[-1]
    e200 = ema200_s[-1]
    rsi_val = rsi_s[-1] if rsi_s[-1] is not None else 50.0

    # VWAP (cumulative over last 26 bars for intraday or last 20 bars for swing)
    vwap_win = candles[-26:] if is_intraday else candles[-20:]
    pv_sum = sum(((float(x["high"]) + float(x["low"]) + float(x["close"])) / 3.0) * max(1.0, float(x.get("volume", 0) or 1.0)) for x in vwap_win)
    v_sum = sum(max(1.0, float(x.get("volume", 0) or 1.0)) for x in vwap_win)
    vwap_val = pv_sum / v_sum if v_sum else c_last

    # SMC Order Block & BOS/CHoCH detection
    smc_signal = "NEUTRAL"
    if len(candles) >= 12:
        swing_hi = max(highs[-11:-2])
        swing_lo = min(lows[-11:-2])
        if c_last > swing_hi and closes[-2] <= swing_hi:
            smc_signal = "BOS BULLISH (OB Support)"
        elif c_last < swing_lo and closes[-2] >= swing_lo:
            smc_signal = "BOS BEARISH (OB Supply)"
        elif c_last > e21 and lows[-1] <= e34 and c_last > float(candles[-1]["open"]):
            smc_signal = "BULLISH OB RETEST"
        elif c_last < e21 and highs[-1] >= e34 and c_last < float(candles[-1]["open"]):
            smc_signal = "BEARISH OB RETEST"

    # Price + Volume Positioning (L / SC / S / LU)
    px_up = closes[-1] >= closes[-2]
    vol_up = vols[-1] >= (sum(vols[-10:]) / min(10, len(vols))) if vols[-1] > 0 else (rsi_val >= 52)
    if px_up and vol_up:
        buildup = "L (Long Buildup)"
    elif px_up and not vol_up:
        buildup = "SC (Short Covering)"
    elif not px_up and vol_up:
        buildup = "S (Short Buildup)"
    else:
        buildup = "LU (Long Unwinding)"

    # EMA Stack
    if e21 > e34 > e55 > e89:
        ema_stack = "BULLISH STACK"
    elif e21 < e34 < e55 < e89:
        ema_stack = "BEARISH STACK"
    else:
        ema_stack = "MIXED / CONSOLIDATING"

    # Price vs EMA 21
    pct_vs_21 = ((c_last - e21) / e21) * 100.0 if e21 else 0.0
    price_above_21 = f"YES (+{pct_vs_21:.2f}%)" if c_last > e21 else f"NO ({pct_vs_21:.2f}%)"
    ema_spread_pct = ((e21 - e89) / e89) * 100.0 if e89 else 0.0

    # 52W High/Low (approx 252 trading days or 52 weeks)
    win_52 = min(len(highs), 252)
    high_52w = max(highs[-win_52:])
    low_52w = min(lows[-win_52:])
    ath_high = max(highs)

    # 20-Period High/Low (prior 20 bars excluding current bar for breakout check, or last 20)
    prev_slice_hi = highs[-21:-1] if len(highs) >= 22 else highs[-20:]
    prev_slice_lo = lows[-21:-1] if len(lows) >= 22 else lows[-20:]
    high_20p = max(prev_slice_hi)
    low_20p = min(prev_slice_lo)

    # Recent EMA 21/89 Cross
    idx_5 = max(0, len(ema21_s) - 6)
    if e21 > e89 and ema21_s[idx_5] <= ema89_s[idx_5]:
        ema_cross = "FRESH GOLDEN CROSS (<=5 bars)"
    elif e21 > e89:
        ema_cross = "BULLISH (EMA21 > EMA89)"
    else:
        ema_cross = "BEARISH (EMA21 < EMA89)"

    # RSI Zone
    if rsi_val >= 70:
        rsi_zone = "OVERBOUGHT (>=70)"
    elif rsi_val >= 55:
        rsi_zone = "BULLISH MOMENTUM (55-70)"
    elif rsi_val >= 45:
        rsi_zone = "NEUTRAL (45-55)"
    elif rsi_val > 30:
        rsi_zone = "WEAK (30-45)"
    else:
        rsi_zone = "OVERSOLD (<=30)"

    # Volume vs 20-Period Avg
    vol_ratio: Optional[float] = None
    if not is_index and vols[-1] > 0:
        avg_v = sum(vols[-20:]) / min(20, len(vols))
        if avg_v > 0:
            vol_ratio = round(vols[-1] / avg_v, 2)

    # Breakout Verdict (exact sheet formula)
    vol_or_rsi_ok = (vol_ratio >= 1.2) if (vol_ratio is not None) else (rsi_val >= 55.0)
    if ema_stack == "BULLISH STACK" and c_last > high_20p and vol_or_rsi_ok:
        breakout_verdict = "CONFIRMED BREAKOUT"
    elif ema_stack == "BULLISH STACK" and c_last > e21 and rsi_val >= 50.0:
        breakout_verdict = "BULLISH TREND (WATCH R)"
    elif c_last > high_20p and vol_or_rsi_ok:
        breakout_verdict = "EARLY BREAKOUT (STACK FORMING)"
    elif c_last < e89:
        breakout_verdict = "BEARISH / BELOW EMA 89"
    else:
        breakout_verdict = "CONSOLIDATING / NEUTRAL"

    # Trade Signal (exact sheet formula)
    if breakout_verdict == "CONFIRMED BREAKOUT" or (ema_stack == "BULLISH STACK" and c_last > e21 and rsi_val >= 60.0):
        trade_signal = "STRONG BUY"
    elif breakout_verdict == "EARLY BREAKOUT (STACK FORMING)" or (ema_stack == "BULLISH STACK" and c_last > e21 and rsi_val >= 50.0):
        trade_signal = "BUY"
    elif ema_stack == "BEARISH STACK" and c_last < e89 and rsi_val < 45.0:
        trade_signal = "STRONG SELL"
    elif breakout_verdict == "BEARISH / BELOW EMA 89" or (c_last < e89 and e21 < e89):
        trade_signal = "SELL"
    elif ema_stack == "BULLISH STACK" or (c_last > e21 and rsi_val >= 45.0):
        trade_signal = "HOLD"
    else:
        trade_signal = "WATCH / NEUTRAL"

    # Swing & ATH structure insights
    diff_swing = c_last - high_20p
    pct_swing = (diff_swing / high_20p) * 100.0 if high_20p else 0.0
    pct_52w = ((c_last - high_52w) / high_52w) * 100.0 if high_52w else 0.0
    diff_ath = c_last - ath_high
    pct_ath = (diff_ath / ath_high) * 100.0 if ath_high else 0.0
    if pct_ath >= -5.0:
        structure_insight = "NEAR ATH / BREAKOUT ZONE"
    elif pct_ath >= -20.0:
        structure_insight = "MODERATE PULLBACK (5-20% OFF ATH)"
    else:
        structure_insight = "DEEP CORRECTION (>20% OFF ATH)"

    last_dt = datetime.fromtimestamp(candles[-1]["time"], tz=timezone.utc).strftime("%Y-%m-%d")

    return {
        "latest_date": last_dt,
        "close": round(c_last, 2),
        "ema21": round(e21, 2),
        "ema34": round(e34, 2),
        "ema55": round(e55, 2),
        "ema89": round(e89, 2),
        "ema200": round(e200, 2),
        "vwap": round(vwap_val, 2),
        "smc_signal": smc_signal,
        "buildup": buildup,
        "ema_labels": [p1, p2, p3, p4],
        "trade_signal": trade_signal,
        "price_above_ema21": price_above_21,
        "price_vs_ema21_pct": round(pct_vs_21, 2),
        "ema_stack": ema_stack,
        "ema_spread_pct": round(ema_spread_pct, 2),
        "high_52w": round(high_52w, 2),
        "low_52w": round(low_52w, 2),
        "high_20p": round(high_20p, 2),
        "low_20p": round(low_20p, 2),
        "ema_cross": ema_cross,
        "rsi": round(rsi_val, 2),
        "rsi_zone": rsi_zone,
        "vol_ratio": vol_ratio,
        "breakout_verdict": breakout_verdict,
        "diff_swing": round(diff_swing, 2),
        "pct_swing": round(pct_swing, 2),
        "pct_52w": round(pct_52w, 2),
        "ath_high": round(ath_high, 2),
        "diff_ath": round(diff_ath, 2),
        "pct_ath": round(pct_ath, 2),
        "structure_insight": structure_insight,
        "_series": {
            "ema21": [round(x, 2) for x in ema21_s],
            "ema34": [round(x, 2) for x in ema34_s],
            "ema55": [round(x, 2) for x in ema55_s],
            "ema89": [round(x, 2) for x in ema89_s],
            "ema200": [round(x, 2) for x in ema200_s],
            "rsi": [round(x, 2) if x is not None else None for x in rsi_s],
        },
    }


def compute_chart_signal_markers(
    candles: List[Dict[str, Any]],
    series: Dict[str, List[Any]],
) -> List[Dict[str, Any]]:
    """Build TradingView Lightweight Charts Buy/Sell/Hold markers across bar transitions."""
    if len(candles) < 25:
        return []
    e21_s = series.get("ema21") or []
    e34_s = series.get("ema34") or []
    e55_s = series.get("ema55") or []
    e89_s = series.get("ema89") or []
    rsi_s = series.get("rsi") or []
    markers: List[Dict[str, Any]] = []
    prev_sig = ""
    highs = [float(c["high"]) for c in candles]
    last_idx = len(candles) - 1
    for i in range(20, len(candles)):
        if i >= len(e21_s) or i >= len(e89_s):
            break
        c_val = float(candles[i]["close"])
        e1, e2, e3, e4 = e21_s[i], e34_s[i], e55_s[i], e89_s[i]
        rsi_v = float(rsi_s[i]) if (i < len(rsi_s) and rsi_s[i] is not None) else 50.0
        hi_20 = max(highs[max(0, i - 20):i]) if i > 0 else highs[0]
        bull_stack = e1 > e2 > e3 > e4
        bear_stack = e1 < e2 < e3 < e4
        if (bull_stack and c_val > hi_20 and rsi_v >= 55.0) or (bull_stack and c_val > e1 and rsi_v >= 60.0):
            sig = "STRONG BUY"
        elif (c_val > hi_20 and rsi_v >= 55.0) or (bull_stack and c_val > e1 and rsi_v >= 50.0):
            sig = "BUY"
        elif bear_stack and c_val < e4 and rsi_v < 45.0:
            sig = "STRONG SELL"
        elif c_val < e4 and e1 < e4:
            sig = "SELL"
        elif bull_stack or (c_val > e1 and rsi_v >= 45.0):
            sig = "HOLD"
        else:
            sig = "WATCH"
        if sig != "WATCH" and (sig != prev_sig or i == last_idx):
            is_buy = "BUY" in sig
            is_hold = sig == "HOLD"
            markers.append({
                "time": candles[i]["time"],
                "position": "belowBar" if is_buy else "aboveBar",
                "color": "#10b981" if sig == "STRONG BUY" else ("#34d399" if is_buy else ("#f59e0b" if is_hold else ("#ef4444" if sig == "STRONG SELL" else "#f87171"))),
                "shape": "arrowUp" if is_buy else ("circle" if is_hold else "arrowDown"),
                "text": sig,
            })
        prev_sig = sig
    return markers


def _is_nse_market_open() -> bool:
    ist = timezone(timedelta(hours=5, minutes=30))
    now = datetime.now(ist)
    if now.weekday() >= 5:
        return False
    return (9, 15) <= (now.hour, now.minute) <= (15, 30)


def _fetch_symbol_candles(
    ticker: str,
    timeframe: str = "DAILY",
    is_index: bool = False,
    gf_symbol: str = "",
    is_us: bool = False,
) -> List[Dict[str, Any]]:
    tf_u = timeframe.upper()
    if tf_u in ("INTRADAY_15M", "15M", "INTRADAY"):
        tf_key, bars, period, interval = "15m", 300, "1mo", "15m"
    elif tf_u in ("MONTHLY", "1MO", "1M"):
        tf_key, bars, period, interval = "1mo", 120, "10y", "1mo"
    elif tf_u == "WEEKLY":
        tf_key, bars, period, interval = "1w", 156, "3y", "1wk"
    else:
        tf_key, bars, period, interval = "1d", 360, "2y", "1d"
    if is_us:
        real_us = fetch_yahoo_ohlcv(ticker, timeframe=tf_key, bars=bars, market="US")
        if real_us:
            return real_us
    elif is_index and gf_symbol:
        yf_sym = INDEX_YAHOO_MAP.get(gf_symbol)
        if yf_sym:
            store = get_ts_store()
            db_candles: List[Dict[str, Any]] = []
            try:
                db_res = store.get_ohlcv_bars("yahoo_idx", yf_sym, tf_key, limit=bars)
                db_candles = db_res["candles"]
                ttl = 300 if _is_nse_market_open() else 14 * 3600
                if len(db_candles) >= min(bars, 20) and (time.time() - db_res["latest_updated_at"]) < ttl:
                    return db_candles[-bars:]
            except Exception:
                pass
            is_delta = len(db_candles) >= 80
            fetch_period = ("1mo" if tf_key == "1w" else "5d") if is_delta else period
            try:
                import yfinance as yf
                df = yf.Ticker(yf_sym).history(period=fetch_period, interval=interval, auto_adjust=False)
                if df is not None and not df.empty:
                    out: List[Dict[str, Any]] = []
                    for idx, row in df.iterrows():
                        o, h, lo, c = row.get("Open"), row.get("High"), row.get("Low"), row.get("Close")
                        if any(v is None or (isinstance(v, float) and math.isnan(v)) for v in (o, h, lo, c)):
                            continue
                        v = row.get("Volume", 0)
                        vol = 0 if (v is None or (isinstance(v, float) and math.isnan(v))) else int(v)
                        out.append({
                            "time": int(idx.timestamp()),
                            "open": round(float(o), 2),
                            "high": round(float(h), 2),
                            "low": round(float(lo), 2),
                            "close": round(float(c), 2),
                            "volume": vol,
                        })
                    if out:
                        try:
                            store.upsert_ohlcv_bars("yahoo_idx", yf_sym, tf_key, out)
                            if is_delta:
                                out = store.get_ohlcv_bars("yahoo_idx", yf_sym, tf_key, limit=bars)["candles"]
                        except Exception:
                            pass
                        return out[-bars:]
            except Exception:
                pass
            if db_candles:
                return db_candles[-bars:]
    else:
        real = fetch_yahoo_ohlcv(ticker, timeframe=tf_key, bars=bars)
        if real:
            return real

    # Offline / test fallback
    base_px = 25000.0 if is_index else 1500.0
    return build_candles(ticker, spot_price=base_px, timeframe=tf_key, bars=120)


def _classify_entry_exit(prev_signal: str, new_signal: str) -> str:
    """Classify signal state transition into clear Upside / Downside Entry & Exit cues."""
    bull = {"BUY", "STRONG BUY"}
    bear = {"SELL", "STRONG SELL"}
    if new_signal in bull and prev_signal not in bull:
        return "UPSIDE ENTRY"
    if prev_signal in bull and new_signal not in bull:
        return "DOWNSIDE ENTRY (SHORT)" if new_signal in bear else "UPSIDE EXIT"
    if new_signal in bear and prev_signal not in bear:
        return "DOWNSIDE ENTRY (SHORT)"
    if prev_signal in bear and new_signal not in bear:
        return "UPSIDE ENTRY" if new_signal in bull else "DOWNSIDE EXIT (COVER)"
    return "MOMENTUM SHIFT"


def _detect_recent_transitions(
    candles: List[Dict[str, Any]],
    asset_type: str,
    ticker: str,
    name: str,
    is_index: bool,
    lookback_bars: int = 5,
    timeframe: str = "DAILY",
) -> List[Dict[str, Any]]:
    """Evaluate last N bars to capture real historical signal state changes."""
    if len(candles) < 35:
        return []
    out: List[Dict[str, Any]] = []
    start = max(25, len(candles) - lookback_bars - 1)
    prev_m: Optional[Dict[str, Any]] = None
    for end_idx in range(start, len(candles) + 1):
        m = evaluate_technical_metrics(candles[:end_idx], is_index=is_index, timeframe=timeframe)
        if not m:
            continue
        if prev_m and prev_m.get("trade_signal") != m.get("trade_signal"):
            prev_sig = prev_m["trade_signal"]
            new_sig = m["trade_signal"]
            ts_str = datetime.fromtimestamp(candles[end_idx - 1]["time"], tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
            out.append({
                "timestamp": ts_str,
                "asset_type": asset_type,
                "ticker": ticker,
                "name": name,
                "previous_signal": prev_sig,
                "new_signal": new_sig,
                "action_cue": _classify_entry_exit(prev_sig, new_sig),
                "close": m.get("close"),
                "ema21": m.get("ema21"),
                "ema34": m.get("ema34"),
                "ema55": m.get("ema55"),
                "ema89": m.get("ema89"),
                "rsi": m.get("rsi"),
                "breakout_verdict": m.get("breakout_verdict"),
            })
        prev_m = m
    return out


def _build_in_tv_url(symbol: str) -> str:
    """Build TradingView India URL, preserving existing exchange prefixes (e.g. BSE:, MCX:)."""
    sym = (symbol or "").strip()
    qualified = sym if ":" in sym else f"NSE:{sym}"
    return f"https://in.tradingview.com/chart/?symbol={qualified}"


def _scan_one_stock(item: Dict[str, str], timeframe: str) -> Dict[str, Any]:
    ticker = item["ticker"]
    candles = _fetch_symbol_candles(ticker, timeframe=timeframe, is_index=False)
    metrics = evaluate_technical_metrics(candles, is_index=False, timeframe=timeframe)
    metrics.pop("_series", None)
    transitions = _detect_recent_transitions(candles, "Stocks", ticker, item["name"], is_index=False, timeframe=timeframe)
    return {
        "asset_type": "Stocks",
        "name": item["name"],
        "ticker": ticker,
        "sector": item.get("sector", ""),
        "tv_url": _build_in_tv_url(ticker),
        "nse_url": f"https://www.nseindia.com/get-quotes/equity?symbol={ticker}",
        "_transitions": transitions,
        **metrics,
    }


def _scan_one_index(item: Dict[str, str], timeframe: str) -> Dict[str, Any]:
    tv_sym = item["tv_symbol"]
    gf_sym = item["gf_symbol"]
    candles = _fetch_symbol_candles(tv_sym, timeframe=timeframe, is_index=True, gf_symbol=gf_sym)
    metrics = evaluate_technical_metrics(candles, is_index=True, timeframe=timeframe)
    metrics.pop("_series", None)
    transitions = _detect_recent_transitions(candles, "Indices", tv_sym, item["name"], is_index=True, timeframe=timeframe)
    return {
        "asset_type": "Indices",
        "name": item["name"],
        "ticker": tv_sym,
        "gf_symbol": gf_sym,
        "sector": "Index",
        "tv_url": _build_in_tv_url(tv_sym),
        "nse_url": f"https://www.nseindia.com/market-data/live-equity-market?symbol={item['name'].upper()}",
        "_transitions": transitions,
        **metrics,
    }


def _record_signal_changes(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    hist = load_signal_history()
    last_sigs: Dict[str, str] = hist.setdefault("last_signals", {})
    events: List[Dict[str, Any]] = hist.setdefault("events", [])
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    seen_keys = {(e.get("timestamp"), e.get("ticker"), e.get("new_signal")) for e in events}
    for r in rows:
        tkr = r.get("ticker")
        sig = r.get("trade_signal")
        if not tkr or not sig:
            continue
        # Backfill recent historical bar transitions if not yet recorded
        for tr in r.pop("_transitions", []):
            key = (tr["timestamp"], tr["ticker"], tr["new_signal"])
            if key not in seen_keys:
                events.insert(0, tr)
                seen_keys.add(key)
        prev = last_sigs.get(tkr)
        if prev and prev != sig:
            events.insert(0, {
                "timestamp": now_iso,
                "asset_type": r.get("asset_type", "Stocks"),
                "ticker": tkr,
                "name": r.get("name", tkr),
                "previous_signal": prev,
                "new_signal": sig,
                "action_cue": _classify_entry_exit(prev, sig),
                "close": r.get("close"),
                "ema21": r.get("ema21"),
                "ema34": r.get("ema34"),
                "ema55": r.get("ema55"),
                "ema89": r.get("ema89"),
                "rsi": r.get("rsi"),
                "breakout_verdict": r.get("breakout_verdict"),
            })
        last_sigs[tkr] = sig

    events.sort(key=lambda x: x.get("timestamp", ""), reverse=True)
    hist["events"] = events[:400]
    save_signal_history(hist)
    return hist


def _scan_one_us_stock(item: Dict[str, str], timeframe: str) -> Dict[str, Any]:
    ticker = item["ticker"]
    candles = _fetch_symbol_candles(ticker, timeframe=timeframe, is_index=False, is_us=True)
    m = evaluate_technical_metrics(candles, is_index=False, timeframe=timeframe)
    m.pop("_series", None)
    transitions = _detect_recent_transitions(candles, "US Stocks", ticker, item["name"], is_index=False, timeframe=timeframe)
    return {
        "asset_type": "US Stocks",
        "name": item["name"],
        "ticker": ticker,
        "sector": item.get("sector", ""),
        "tv_url": f"https://www.tradingview.com/chart/?symbol={ticker}",
        "nse_url": f"https://finance.yahoo.com/quote/{ticker}",
        "_transitions": transitions,
        **m,
    }


def _scan_one_us_index(item: Dict[str, str], timeframe: str) -> Dict[str, Any]:
    ticker = item["tv_symbol"]
    candles = _fetch_symbol_candles(ticker, timeframe=timeframe, is_index=True, is_us=True)
    m = evaluate_technical_metrics(candles, is_index=True, timeframe=timeframe)
    m.pop("_series", None)
    transitions = _detect_recent_transitions(candles, "US Indices", ticker, item["name"], is_index=True, timeframe=timeframe)
    return {
        "asset_type": "US Indices",
        "name": item["name"],
        "ticker": ticker,
        "gf_symbol": item.get("gf_symbol", ""),
        "tv_url": f"https://www.tradingview.com/chart/?symbol={ticker}",
        "nse_url": f"https://finance.yahoo.com/quote/{ticker}",
        "_transitions": transitions,
        **m,
    }


def _summarize_scan_rows(rows: List[Dict[str, Any]]) -> Dict[str, int]:
    return {
        "total": len(rows),
        "bullish_stacks": sum(1 for r in rows if r.get("ema_stack") == "BULLISH STACK"),
        "bearish_stacks": sum(1 for r in rows if r.get("ema_stack") == "BEARISH STACK"),
        "breakout_signals": sum(1 for r in rows if "BREAKOUT" in (r.get("breakout_verdict") or "")),
        "bullish_trend": sum(1 for r in rows if r.get("breakout_verdict") == "BULLISH TREND (WATCH R)"),
        "price_above_ema21": sum(1 for r in rows if (r.get("price_above_ema21") or "").startswith("YES")),
        "rsi_bullish": sum(1 for r in rows if (r.get("rsi") or 0) >= 55),
        "high_volume": sum(1 for r in rows if (r.get("vol_ratio") or 0) >= 1.2),
        "strong_buy": sum(1 for r in rows if r.get("trade_signal") == "STRONG BUY"),
        "buy": sum(1 for r in rows if r.get("trade_signal") == "BUY"),
        "sell": sum(1 for r in rows if r.get("trade_signal") in ("SELL", "STRONG SELL")),
    }


def run_screener_scan(
    scope: str = "stocks",
    timeframe: str = "DAILY",
    limit: Optional[int] = None,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    """DB-first Breakout & EMA Screener: serves derived rows from TimeSeriesStore when fresh/post-market."""
    universe = load_universe()
    tf = timeframe.upper() if timeframe.upper() in ("DAILY", "WEEKLY", "MONTHLY", "INTRADAY_15M") else "DAILY"
    store = get_ts_store()
    mkt_open = _is_nse_market_open()
    db_ttl = (300 if tf == "INTRADAY_15M" else 1800) if mkt_open else 16 * 3600

    if not force_refresh:
        try:
            db_scan = store.get_screener_scans(scope, tf, limit=limit)
            db_rows = db_scan["rows"]
            if db_rows and (time.time() - db_scan["latest_scanned_at"]) < db_ttl:
                u_key = scope if scope in ("indices", "us_stocks", "us_indices") else "stocks"
                exp_len = len(universe.get(u_key, []))
                if limit or len(db_rows) >= min(exp_len, 10):
                    return {
                        "scope": scope,
                        "timeframe": tf,
                        "last_updated": datetime.fromtimestamp(db_scan["latest_scanned_at"], tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
                        "cache_hit": True,
                        "db_backend": store.active_backend,
                        "summary": _summarize_scan_rows(db_rows),
                        "rows": db_rows,
                    }
        except Exception:
            pass

    if scope == "indices":
        items = universe.get("indices", [])
        if limit:
            items = items[:limit]
        with ThreadPoolExecutor(max_workers=8) as pool:
            rows = list(pool.map(lambda it: _scan_one_index(it, tf), items))
    elif scope == "us_indices":
        items = universe.get("us_indices", [])
        if limit:
            items = items[:limit]
        with ThreadPoolExecutor(max_workers=8) as pool:
            rows = list(pool.map(lambda it: _scan_one_us_index(it, tf), items))
    elif scope == "us_stocks":
        items = universe.get("us_stocks", [])
        if limit:
            items = items[:limit]
        with ThreadPoolExecutor(max_workers=12) as pool:
            rows = list(pool.map(lambda it: _scan_one_us_stock(it, tf), items))
    else:
        items = universe.get("stocks", [])
        if limit:
            items = items[:limit]
        with ThreadPoolExecutor(max_workers=12) as pool:
            rows = list(pool.map(lambda it: _scan_one_stock(it, tf), items))

    _record_signal_changes(rows)
    try:
        store.upsert_screener_scans(scope, tf, rows)
    except Exception:
        pass

    payload = {
        "scope": scope,
        "timeframe": tf,
        "last_updated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "cache_hit": False,
        "db_backend": store.active_backend,
        "summary": _summarize_scan_rows(rows),
        "rows": rows,
    }
    return payload


def get_technical_deep_dive(
    ticker: str,
    asset_type: str = "Stocks",
    timeframe: str = "DAILY",
) -> Dict[str, Any]:
    """Full Technical Analysis dashboard for 1 India/US stock or index."""
    universe = load_universe()
    at_low = asset_type.lower()
    is_us = at_low.startswith("us")
    is_idx = "ind" in at_low
    tkr = ticker.upper().strip()
    meta: Dict[str, str] = {"name": tkr, "ticker": tkr}
    gf_sym = ""
    if is_us and is_idx:
        for it in universe.get("us_indices", []):
            if it["tv_symbol"].upper() == tkr or it["gf_symbol"].upper() == tkr:
                meta = {"name": it["name"], "ticker": it["tv_symbol"]}
                gf_sym = it["gf_symbol"]
                break
    elif is_us:
        for it in universe.get("us_stocks", []):
            if it["ticker"].upper() == tkr:
                meta = it
                break
    elif is_idx:
        for it in universe.get("indices", []):
            if it["tv_symbol"].upper() == tkr or it["gf_symbol"].upper() == tkr:
                meta = {"name": it["name"], "ticker": it["tv_symbol"]}
                gf_sym = it["gf_symbol"]
                break
    else:
        for it in universe.get("stocks", []):
            if it["ticker"].upper() == tkr:
                meta = it
                break

    candles = _fetch_symbol_candles(meta["ticker"], timeframe=timeframe, is_index=is_idx, gf_symbol=gf_sym, is_us=is_us)
    metrics = evaluate_technical_metrics(candles, is_index=is_idx, timeframe=timeframe)
    series = metrics.pop("_series", {"ema21": [], "ema34": [], "ema55": [], "ema89": [], "rsi": []})
    chart_markers = compute_chart_signal_markers(candles, series)

    history_table: List[Dict[str, Any]] = []
    for i in range(len(candles) - 1, max(-1, len(candles) - 121), -1):
        c = candles[i]
        prev_c = candles[i - 1]["close"] if i > 0 else c["close"]
        diff = c["close"] - prev_c
        dt_fmt = "%Y-%m-%d %H:%M" if timeframe.upper() == "INTRADAY_15M" else "%Y-%m-%d"
        history_table.append({
            "date": datetime.fromtimestamp(c["time"], tz=timezone.utc).strftime(dt_fmt),
            "open": c["open"],
            "high": c["high"],
            "low": c["low"],
            "close": c["close"],
            "volume": c["volume"],
            "ema21": series["ema21"][i] if i < len(series["ema21"]) else None,
            "ema34": series["ema34"][i] if i < len(series["ema34"]) else None,
            "ema55": series["ema55"][i] if i < len(series["ema55"]) else None,
            "ema89": series["ema89"][i] if i < len(series["ema89"]) else None,
            "gain": round(max(0.0, diff), 2),
            "loss": round(max(0.0, -diff), 2),
            "rsi": series["rsi"][i] if i < len(series["rsi"]) else None,
        })

    return {
        "asset_type": "Indices" if is_idx else "Stocks",
        "name": meta.get("name", tkr),
        "ticker": meta.get("ticker", tkr),
        "sector": meta.get("sector", "Index" if is_idx else ""),
        "timeframe": timeframe.upper(),
        "tv_url": _build_in_tv_url(meta.get('ticker', tkr)),
        "nse_url": f"https://www.nseindia.com/get-quotes/equity?symbol={meta.get('ticker', tkr)}",
        "metrics": metrics,
        "candles": candles,
        "series": series,
        "chart_markers": chart_markers,
        "history_table": history_table,
    }


def compute_bullish_sectors(
    timeframe: str = "DAILY",
    market: str = "IN",
    force_refresh: bool = False,
) -> Dict[str, Any]:
    """Compute Bullish Sectors Screener (Indices & Stocks) matching the Bullish Sectors sheet."""
    is_us = market.upper() == "US"
    idx_scope = "us_indices" if is_us else "indices"
    stk_scope = "us_stocks" if is_us else "stocks"

    idx_scan = run_screener_scan(scope=idx_scope, timeframe=timeframe, force_refresh=force_refresh)
    stk_scan = run_screener_scan(scope=stk_scope, timeframe=timeframe, force_refresh=force_refresh)

    def _is_qualified(r: Dict[str, Any]) -> bool:
        sig = (r.get("trade_signal") or "").upper()
        pct_21 = float(r.get("price_vs_ema21_pct") or 0.0)
        rsi_v = float(r.get("rsi") or 0.0)
        return sig in ("BUY", "STRONG BUY") and pct_21 > 0.0 and rsi_v > 55.0

    bull_indices = [r for r in idx_scan.get("rows", []) if _is_qualified(r)]
    bull_indices.sort(key=lambda r: float(r.get("rsi") or 0.0), reverse=True)

    sec_map: Dict[str, List[Dict[str, Any]]] = {}
    for r in stk_scan.get("rows", []):
        sec = (r.get("sector") or "Other").strip() or "Other"
        sec_map.setdefault(sec, []).append(r)

    sector_rows: List[Dict[str, Any]] = []
    for sec in sorted(sec_map.keys()):
        all_in_sec = sec_map[sec]
        bulls = [r for r in all_in_sec if _is_qualified(r)]
        tot = len(all_in_sec)
        b_cnt = len(bulls)
        breadth = round((b_cnt / tot) * 100.0, 1) if tot else 0.0
        sb_cnt = sum(1 for r in bulls if r.get("trade_signal") == "STRONG BUY")
        buy_cnt = sum(1 for r in bulls if r.get("trade_signal") == "BUY")
        brk_cnt = sum(1 for r in bulls if r.get("breakout_verdict") == "CONFIRMED BREAKOUT")
        avg_rsi = round(sum(float(r.get("rsi") or 0.0) for r in bulls) / b_cnt, 1) if b_cnt else 0.0
        vols = [float(r.get("vol_ratio")) for r in bulls if r.get("vol_ratio") is not None]
        avg_vol = round(sum(vols) / len(vols), 2) if vols else 0.0
        avg_e21 = round(sum(float(r.get("price_vs_ema21_pct") or 0.0) for r in bulls) / b_cnt, 2) if b_cnt else 0.0
        sector_rows.append({
            "sector": sec,
            "bullish_stocks": b_cnt,
            "total_stocks": tot,
            "breadth_pct": breadth,
            "strong_buy_count": sb_cnt,
            "buy_count": buy_cnt,
            "confirmed_breakouts": brk_cnt,
            "avg_bullish_rsi": avg_rsi,
            "avg_bullish_vol": avg_vol,
            "avg_price_vs_ema21_pct": avg_e21,
        })

    bullish_sec_count = sum(1 for s in sector_rows if s["bullish_stocks"] > 0)
    top_sec = max(sector_rows, key=lambda s: (s["breadth_pct"], s["bullish_stocks"]), default=None)
    avg_idx_rsi = round(
        sum(float(r.get("rsi") or 0.0) for r in bull_indices) / len(bull_indices), 1
    ) if bull_indices else 0.0

    return {
        "market": "US" if is_us else "IN",
        "timeframe": timeframe.upper(),
        "criteria": "Trade Signal = BUY or STRONG BUY | Price > EMA 21 | RSI (14) > 55",
        "kpis": {
            "total_bullish_indices": len(bull_indices),
            "bullish_stock_sectors": bullish_sec_count,
            "total_sectors": len(sector_rows),
            "top_sector_name": top_sec["sector"] if top_sec else "—",
            "top_sector_breadth_pct": top_sec["breadth_pct"] if top_sec else 0.0,
            "avg_bullish_rsi_indices": avg_idx_rsi,
        },
        "bullish_indices": bull_indices,
        "sector_summary": sector_rows,
    }
