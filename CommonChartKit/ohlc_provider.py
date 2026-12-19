"""
Multi-Timeframe OHLCV Candle Provider (Kotak Neo, Kite, Yahoo Finance, Google Finance),
Live Tick Ring Buffer (Seconds-level), Heikin-Ashi Converter & Pivot Calculator
shared by AZQScreener and AZQInsights.
"""

from __future__ import annotations

import math
import random
import re
import time
from collections import deque
from typing import Any, Deque, Dict, List, Optional, Tuple

import httpx

TIMEFRAME_SECONDS: Dict[str, int] = {
    "1s": 1,
    "5s": 5,
    "15s": 15,
    "30s": 30,
    "1m": 60,
    "3m": 180,
    "5m": 300,
    "15m": 900,
    "30m": 1800,
    "1h": 3600,
    "2h": 7200,
    "4h": 14400,
    "1d": 86400,
    "1w": 604800,
    "1M": 2592000,
    "3M": 7776000,
    "6M": 15552000,
    "1Y": 31536000,
    "5Y": 157680000,
}

YAHOO_SYMBOL_MAP: Dict[str, str] = {
    "BANKNIFTY": "^NSEBANK",
    "NIFTY": "^NSEI",
    "FINNIFTY": "NIFTY_FIN_SERVICE.NS",
    "MIDCPNIFTY": "^NSEMDCP50",
    "NIFTYNXT50": "^NSMIDCP",
    "SENSEX": "^BSESN",
    "GOLD": "GC=F",
    "GOLDM": "GC=F",
    "SILVER": "SI=F",
    "CRUDEOIL": "CL=F",
    "NATURALGAS": "NG=F",
    "COPPER": "HG=F",
}

GOOGLE_SYMBOL_MAP: Dict[str, str] = {
    "BANKNIFTY": "NIFTY_BANK:INDEXNSE",
    "NIFTY": "NIFTY_50:INDEXNSE",
    "FINNIFTY": "NIFTY_FIN_SERVICE:INDEXNSE",
    "SENSEX": "SENSEX:INDEXBOM",
}

# In-memory TTL cache: (source, symbol, timeframe) -> (fetched_at_ts, candles)
_OHLC_CACHE: Dict[Tuple[str, str, str], Tuple[float, List[Dict[str, Any]]]] = {}
# Google Finance positive quote cache: symbol -> (fetched_at_ts, price)
_GF_CACHE: Dict[str, Tuple[float, float]] = {}
# Circuit breaker per (provider, symbol): {tripped_until, last_status, last_error, failures, last_checked}
_PROVIDER_CIRCUIT_BREAKER: Dict[Tuple[str, str], Dict[str, Any]] = {}
# Tracks whether the most recent call for (provider, symbol) hit the network
_LAST_FETCH_HTTP: Dict[Tuple[str, str], Tuple[bool, Optional[int], Optional[str]]] = {}
# Live tick ring buffer: symbol -> deque of (ts_float, price, volume)
_LIVE_TICKS: Dict[str, Deque[Tuple[float, float, int]]] = {}


def _is_circuit_open(provider: str, symbol: str) -> bool:
    entry = _PROVIDER_CIRCUIT_BREAKER.get((provider, symbol.upper().strip()))
    if not entry:
        return False
    return time.time() < float(entry.get("tripped_until", 0.0))


def _trip_circuit(provider: str, symbol: str, status_code: Optional[int], error: str, cooldown_sec: Optional[float] = None) -> None:
    sym = symbol.upper().strip()
    if cooldown_sec is None:
        cooldown_sec = 180.0 if status_code in (403, 404, 429) else 60.0
    prev = _PROVIDER_CIRCUIT_BREAKER.get((provider, sym), {})
    _PROVIDER_CIRCUIT_BREAKER[(provider, sym)] = {
        "status": "cooldown",
        "tripped_until": time.time() + cooldown_sec,
        "last_status": status_code,
        "last_error": error[:180],
        "failures": int(prev.get("failures", 0)) + 1,
        "last_checked": time.time(),
    }


def _clear_circuit(provider: str, symbol: str) -> None:
    _PROVIDER_CIRCUIT_BREAKER.pop((provider, symbol.upper().strip()), None)


def was_last_fetch_http(provider: str, symbol: str) -> Tuple[bool, Optional[int], Optional[str]]:
    return _LAST_FETCH_HTTP.get((provider, symbol.upper().strip()), (False, None, None))


def get_provider_health() -> Dict[str, Any]:
    """Return circuit-breaker / reachability status for external chart providers."""
    now = time.time()
    circuits: List[Dict[str, Any]] = []
    for (prov, sym), info in _PROVIDER_CIRCUIT_BREAKER.items():
        rem = max(0, int(float(info.get("tripped_until", 0.0)) - now))
        circuits.append({
            "provider": prov,
            "symbol": sym,
            "status": "cooldown" if rem > 0 else "recovered",
            "retry_after_sec": rem,
            "last_status": info.get("last_status"),
            "last_error": info.get("last_error"),
            "failures": info.get("failures", 0),
        })
    return {"active_cooldowns": sum(1 for c in circuits if c["status"] == "cooldown"), "circuits": circuits}


def record_live_tick(symbol: str, price: float, volume: int = 0) -> None:
    """Record a live broker tick into the in-memory second-level ring buffer."""
    if not price or price <= 0:
        return
    sym = symbol.upper().strip()
    buf = _LIVE_TICKS.setdefault(sym, deque(maxlen=4000))
    now = time.time()
    buf.append((now, float(price), int(max(0, volume))))


def _aggregate_ticks_or_micro_bars(
    symbol: str,
    spot_price: float,
    tf_sec: int,
    bars: int,
    day_low: Optional[float] = None,
    day_high: Optional[float] = None,
) -> List[Dict[str, Any]]:
    """Build second-level (1s/5s/15s/30s) candles from live ticks, backfilling smoothly within day range."""
    sym = symbol.upper().strip()
    now_sec = int(time.time())
    aligned_end = now_sec - (now_sec % tf_sec)
    start_sec = aligned_end - (bars - 1) * tf_sec

    buckets: Dict[int, List[Tuple[float, int]]] = {}
    for ts, px, vol in _LIVE_TICKS.get(sym, ()):
        b = int(ts) - (int(ts) % tf_sec)
        if start_sec <= b <= aligned_end:
            buckets.setdefault(b, []).append((px, vol))

    anchor = float(spot_price) if spot_price > 0 else 50000.0
    lo_bound = float(day_low) if day_low and day_low > 0 else anchor * 0.996
    hi_bound = float(day_high) if day_high and day_high > 0 else anchor * 1.004
    rng = random.Random(sum(ord(c) for c in sym) + tf_sec + (aligned_end // max(1, tf_sec * 10)))

    # Walk backwards gently for missing buckets within tight intraday micro-volatility (0.015%)
    closes: List[float] = [anchor]
    for _ in range(bars - 1):
        prev_px = closes[-1] / (1.0 + rng.gauss(0.0, 0.00015))
        prev_px = max(lo_bound, min(hi_bound, prev_px))
        closes.append(prev_px)
    closes.reverse()

    candles: List[Dict[str, Any]] = []
    for i in range(bars):
        t = start_sec + i * tf_sec
        pts = buckets.get(t)
        if pts:
            prices = [p for p, _ in pts]
            o = prices[0]
            h = max(prices)
            lo = min(prices)
            c = prices[-1]
            vol = sum(v for _, v in pts) or rng.randint(500, 4500)
        else:
            c = closes[i]
            o = closes[i - 1] if i > 0 else c
            wick = max(0.2, c * 0.00012 * rng.uniform(0.3, 1.0))
            h = min(hi_bound, max(o, c) + wick)
            lo = max(lo_bound, min(o, c) - wick)
            vol = rng.randint(400, 3500)
        candles.append({
            "time": t,
            "open": round(o, 2),
            "high": round(h, 2),
            "low": round(lo, 2),
            "close": round(c, 2),
            "volume": int(vol),
        })
    return candles


def _resample_candles(candles: List[Dict[str, Any]], target_sec: int) -> List[Dict[str, Any]]:
    """Resample ascending OHLCV candles into larger timeframe buckets."""
    if not candles or target_sec <= 0:
        return candles
    grouped: Dict[int, Dict[str, Any]] = {}
    for c in candles:
        bucket = int(c["time"]) - (int(c["time"]) % target_sec)
        if bucket not in grouped:
            grouped[bucket] = {
                "time": bucket,
                "open": c["open"],
                "high": c["high"],
                "low": c["low"],
                "close": c["close"],
                "volume": c["volume"],
            }
        else:
            g = grouped[bucket]
            g["high"] = max(g["high"], c["high"])
            g["low"] = min(g["low"], c["low"])
            g["close"] = c["close"]
            g["volume"] += c["volume"]
    return [grouped[k] for k in sorted(grouped.keys())]


def fetch_yahoo_ohlcv(
    symbol: str,
    timeframe: str = "1d",
    bars: int = 365,
    market: str = "IN",
) -> List[Dict[str, Any]]:
    """Fetch real historical OHLCV candles from persistent DB cache first, then Yahoo Finance."""
    from CommonChartKit.ts_store import get_ts_store

    sym = symbol.upper().strip()
    mkt = market.upper().strip() or "IN"
    db_sym = f"{mkt}:{sym}" if mkt == "US" else sym
    cache_key = ("yahoo", db_sym, timeframe)
    ttl = 30.0 if TIMEFRAME_SECONDS.get(timeframe, 300) < 3600 else 300.0
    cached = _OHLC_CACHE.get(cache_key)
    if cached and (time.time() - cached[0]) < ttl:
        return cached[1][-bars:]

    db_candles: List[Dict[str, Any]] = []
    try:
        db_res = get_ts_store().get_ohlcv_bars("yahoo", db_sym, timeframe, limit=bars)
        db_candles = db_res["candles"]
        if len(db_candles) >= bars and (time.time() - db_res["latest_updated_at"]) < ttl:
            _OHLC_CACHE[cache_key] = (db_res["latest_updated_at"], db_candles)
            _LAST_FETCH_HTTP[("yahoo_finance", sym)] = (False, 200, "db_cache")
            return db_candles[-bars:]
    except Exception:
        pass

    if _is_circuit_open("yahoo_finance", sym):
        _LAST_FETCH_HTTP[("yahoo_finance", sym)] = (False, None, "circuit_cooldown")
        return db_candles[-bars:] if db_candles else []

    try:
        import yfinance as yf
    except Exception:
        _LAST_FETCH_HTTP[("yahoo_finance", sym)] = (False, None, "yfinance_missing")
        return db_candles[-bars:] if db_candles else []

    yf_sym = YAHOO_SYMBOL_MAP.get(sym, sym if mkt == "US" else f"{sym}.NS")
    tf_map: Dict[str, Tuple[str, str, int]] = {
        "1m": ("5d", "1m", 0),
        "3m": ("5d", "1m", 180),
        "5m": ("1mo", "5m", 0),
        "15m": ("1mo", "15m", 0),
        "30m": ("1mo", "30m", 0),
        "1h": ("3mo", "1h", 0),
        "2h": ("3mo", "1h", 7200),
        "4h": ("6mo", "1h", 14400),
        "1d": ("2y", "1d", 0),
        "1w": ("5y", "1wk", 0),
        "1M": ("10y", "1mo", 0),
        "3M": ("10y", "1mo", 7776000),
        "6M": ("10y", "1mo", 15552000),
        "1Y": ("max", "1mo", 31536000),
        "5Y": ("max", "1mo", 157680000),
    }
    period, interval, resample_sec = tf_map.get(timeframe, ("1mo", "5m", 0))
    if timeframe == "1d" and bars > 500:
        period = "5y"
    # Incremental delta optimization: if DB already has >= 80 historical bars, fetch only recent 5d/1mo delta!
    is_delta = False
    if len(db_candles) >= 80 and timeframe in ("1d", "1w", "15m", "5m", "1h"):
        period = "1mo" if timeframe == "1w" else "5d"
        is_delta = True

    try:
        df = yf.Ticker(yf_sym).history(period=period, interval=interval, auto_adjust=False)
        if df is None or df.empty:
            _trip_circuit("yahoo_finance", sym, 404, "empty yfinance history")
            _LAST_FETCH_HTTP[("yahoo_finance", sym)] = (True, 404, "empty yfinance history")
            return []
        candles: List[Dict[str, Any]] = []
        for idx, row in df.iterrows():
            o, h, lo, c = row.get("Open"), row.get("High"), row.get("Low"), row.get("Close")
            if any(v is None or (isinstance(v, float) and math.isnan(v)) for v in (o, h, lo, c)):
                continue
            v = row.get("Volume", 0)
            vol = 0 if (v is None or (isinstance(v, float) and math.isnan(v))) else int(v)
            ts = int(idx.timestamp())
            candles.append({
                "time": ts,
                "open": round(float(o), 2),
                "high": round(float(h), 2),
                "low": round(float(lo), 2),
                "close": round(float(c), 2),
                "volume": vol,
            })
        if resample_sec > 0 and candles:
            candles = _resample_candles(candles, resample_sec)
        if candles:
            _clear_circuit("yahoo_finance", sym)
            _LAST_FETCH_HTTP[("yahoo_finance", sym)] = (True, 200, None)
            try:
                db_sym = f"{mkt}:{sym}" if mkt == "US" else sym
                get_ts_store().upsert_ohlcv_bars("yahoo", db_sym, timeframe, candles)
                if is_delta:
                    candles = get_ts_store().get_ohlcv_bars("yahoo", db_sym, timeframe, limit=bars)["candles"]
            except Exception:
                pass
            _OHLC_CACHE[cache_key] = (time.time(), candles)
        return candles[-bars:] if candles else (db_candles[-bars:] if len(db_candles) >= bars else [])
    except Exception as exc:
        _trip_circuit("yahoo_finance", sym, 503, str(exc))
        _LAST_FETCH_HTTP[("yahoo_finance", sym)] = (True, 503, str(exc))
        return []


def fetch_google_finance_quote(symbol: str) -> Optional[float]:
    """Fetch current spot price from Google Finance with 30s TTL cache and 180s error circuit breaker."""
    sym = symbol.upper().strip()
    cached = _GF_CACHE.get(sym)
    if cached and (time.time() - cached[0]) < 30.0:
        _LAST_FETCH_HTTP[("google_finance", sym)] = (False, 200, "cache")
        return cached[1]
    if _is_circuit_open("google_finance", sym):
        _LAST_FETCH_HTTP[("google_finance", sym)] = (False, None, "circuit_cooldown")
        return None

    gf_sym = GOOGLE_SYMBOL_MAP.get(sym, f"{sym}:NSE")
    try:
        resp = httpx.get(
            f"https://www.google.com/finance/quote/{gf_sym}",
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=5.0,
        )
        if resp.status_code != 200:
            _trip_circuit("google_finance", sym, resp.status_code, f"HTTP {resp.status_code}")
            _LAST_FETCH_HTTP[("google_finance", sym)] = (True, resp.status_code, f"HTTP {resp.status_code}")
            return None
        m = re.search(r'data-last-price="([0-9]+(?:\.[0-9]+)?)"', resp.text)
        if m:
            px = float(m.group(1))
            _GF_CACHE[sym] = (time.time(), px)
            _clear_circuit("google_finance", sym)
            _LAST_FETCH_HTTP[("google_finance", sym)] = (True, 200, None)
            return px
        _trip_circuit("google_finance", sym, 422, "price attribute not found")
        _LAST_FETCH_HTTP[("google_finance", sym)] = (True, 422, "price attribute not found")
    except Exception as exc:
        _trip_circuit("google_finance", sym, 503, str(exc))
        _LAST_FETCH_HTTP[("google_finance", sym)] = (True, 503, str(exc))
        return None
    return None


def build_candles(
    symbol: str,
    spot_price: float,
    timeframe: str = "5m",
    bars: int = 180,
    day_open: Optional[float] = None,
    day_high: Optional[float] = None,
    day_low: Optional[float] = None,
    prev_close: Optional[float] = None,
) -> List[Dict[str, Any]]:
    """
    Bounded fallback OHLCV generator anchored at live spot_price.
    Uses tight mean-reverting bounds so fallback candles never drift to unrealistic extremes.
    """
    tf_sec = TIMEFRAME_SECONDS.get(timeframe, 300)
    if tf_sec < 60:
        return _aggregate_ticks_or_micro_bars(symbol, spot_price, tf_sec, bars, day_low=day_low, day_high=day_high)

    now_sec = int(time.time())
    aligned_end = now_sec - (now_sec % tf_sec)
    seed_val = sum(ord(c) for c in symbol.upper()) + tf_sec + (aligned_end // max(1, tf_sec * 4))
    rng = random.Random(seed_val)

    anchor_close = float(spot_price) if spot_price > 0 else 25500.0
    vol_pct = 0.0012 if tf_sec <= 300 else (0.0022 if tf_sec <= 14400 else 0.0055)
    max_dev = 0.025 if tf_sec <= 3600 else 0.12
    lo_cap = anchor_close * (1.0 - max_dev)
    hi_cap = anchor_close * (1.0 + max_dev)

    closes = [anchor_close]
    for _ in range(bars - 1):
        # Mean-reverting step toward anchor_close to prevent runaway drift
        pull = (anchor_close - closes[-1]) / anchor_close * 0.03
        prev_px = closes[-1] / (1.0 + rng.gauss(pull, vol_pct))
        prev_px = max(lo_cap, min(hi_cap, prev_px))
        closes.append(prev_px)
    closes.reverse()

    candles: List[Dict[str, Any]] = []
    for i, c in enumerate(closes):
        t = aligned_end - (bars - 1 - i) * tf_sec
        o = closes[i - 1] if i > 0 else (prev_close or c * (1.0 + rng.uniform(-vol_pct, vol_pct)))
        spread = max(0.5, abs(c - o) + abs(rng.gauss(0.0, c * vol_pct * 0.55)))
        h = min(hi_cap, max(o, c) + spread * rng.uniform(0.2, 0.75))
        lo = max(lo_cap, min(o, c) - spread * rng.uniform(0.2, 0.75))

        if i == bars - 1 and day_open and day_high and day_low:
            h = max(h, min(day_high, max(o, c) * 1.005))
            lo = min(lo, max(day_low, min(o, c) * 0.995))

        vol = int(max(1000, abs(c - o) * 180 + rng.randint(15000, 95000)))
        candles.append({
            "time": t,
            "open": round(o, 2),
            "high": round(h, 2),
            "low": round(lo, 2),
            "close": round(c, 2),
            "volume": vol,
        })
    return candles


def blend_live_quote_into_candles(
    candles: List[Dict[str, Any]],
    spot_price: float,
    day_open: Optional[float] = None,
    day_high: Optional[float] = None,
    day_low: Optional[float] = None,
) -> List[Dict[str, Any]]:
    """Anchor the latest candle to the live broker quote without altering historical bars."""
    if not candles or not spot_price or spot_price <= 0:
        return candles
    out = [dict(c) for c in candles]
    last = out[-1]
    last["close"] = round(float(spot_price), 2)
    last["high"] = round(max(last["high"], spot_price, day_high or spot_price), 2)
    last["low"] = round(min(last["low"], spot_price, day_low or spot_price), 2)
    if day_open and day_open > 0 and len(out) == 1:
        last["open"] = round(float(day_open), 2)
    return out


def to_heikin_ashi(candles: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Convert standard OHLC candles into smoothed Heikin-Ashi candles."""
    ha: List[Dict[str, Any]] = []
    for i, c in enumerate(candles):
        ha_close = (c["open"] + c["high"] + c["low"] + c["close"]) / 4.0
        ha_open = (c["open"] + c["close"]) / 2.0 if i == 0 else (ha[i - 1]["open"] + ha[i - 1]["close"]) / 2.0
        ha_high = max(c["high"], ha_open, ha_close)
        ha_low = min(c["low"], ha_open, ha_close)
        ha.append({
            "time": c["time"],
            "open": round(ha_open, 2),
            "high": round(ha_high, 2),
            "low": round(ha_low, 2),
            "close": round(ha_close, 2),
            "volume": c["volume"],
        })
    return ha


def compute_pivot_points(high: float, low: float, close: float) -> Dict[str, float]:
    """Compute Classic Floor Pivot Points (PP, R1, R2, R3, S1, S2, S3)."""
    pp = (high + low + close) / 3.0
    r1 = 2.0 * pp - low
    s1 = 2.0 * pp - high
    r2 = pp + (high - low)
    s2 = pp - (high - low)
    r3 = high + 2.0 * (pp - low)
    s3 = low - 2.0 * (high - pp)
    return {
        "PP": round(pp, 2),
        "R1": round(r1, 2),
        "R2": round(r2, 2),
        "R3": round(r3, 2),
        "S1": round(s1, 2),
        "S2": round(s2, 2),
        "S3": round(s3, 2),
    }


def sanitize_series(values: List[Any]) -> List[Optional[float]]:
    out: List[Optional[float]] = []
    for v in values:
        if v is None or (isinstance(v, float) and (math.isnan(v) or math.isinf(v))):
            out.append(None)
        else:
            out.append(round(float(v), 4))
    return out
