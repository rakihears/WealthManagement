"""
Standalone Market Data & Technical History Client for AZQScreener.

Fetches quotes, fundamentals, 200-day EMA/SMA, and OHLC history via yfinance
with an in-memory + disk JSON TTL cache for fast, responsive UI rendering.
"""

from __future__ import annotations

import json
import math
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Optional

from .evaluators import (
    compute_ema_sma,
    compute_rsi_and_bollinger,
    detect_candlestick_patterns,
    evaluate_symbol,
)

KITE_ROOT = Path(__file__).resolve().parent.parent
CACHE_FILE = KITE_ROOT / "data" / "market_cache.json"
DEFAULT_TTL_SECONDS = 900  # 15 minutes


def _clean_num(val: Any) -> Optional[float]:
    if val is None:
        return None
    try:
        f = float(val)
        return None if (math.isnan(f) or math.isinf(f)) else round(f, 2)
    except (TypeError, ValueError):
        return None


class MarketClient:
    """Cached, concurrent market data client with built-in Wealth evaluations."""

    def __init__(self, cache_path: Path = CACHE_FILE, ttl_seconds: int = DEFAULT_TTL_SECONDS):
        self.cache_path = Path(cache_path)
        self.ttl_seconds = ttl_seconds
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self._mem_cache: Dict[str, Dict[str, Any]] = self._load_disk_cache()

    def _load_disk_cache(self) -> Dict[str, Dict[str, Any]]:
        if not self.cache_path.exists():
            return {}
        try:
            return json.loads(self.cache_path.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _save_disk_cache(self) -> None:
        try:
            self.cache_path.write_text(json.dumps(self._mem_cache), encoding="utf-8")
        except Exception:
            pass

    def _resolve_yf_ticker(self, symbol: str) -> str:
        s = symbol.strip().upper()
        if s.startswith("^") or "." in s or s.isalpha() and len(s) <= 4 and s in {"MU", "AAPL", "MSFT", "NVDA", "AMD", "INTC", "TSLA", "GOOGL", "AMZN", "META"}:
            return s
        if " " in s:
            return s  # Mutual fund name fallback
        return f"{s}.NS" if not s.endswith((".NS", ".BO")) else s

    def fetch_symbol_snapshot(self, symbol: str, force_refresh: bool = False) -> Dict[str, Any]:
        """Fetch or return cached quote + 200-EMA/SMA + fundamentals for one symbol."""
        sym = symbol.strip().upper()
        now = time.time()
        cached = self._mem_cache.get(sym)
        if (
            not force_refresh
            and cached
            and cached.get("price") is not None
            and (now - cached.get("_cached_at", 0) < self.ttl_seconds)
        ):
            return cached

        # Non-Yahoo MF name strings
        if " " in sym and not sym.startswith("^"):
            payload = {
                "symbol": sym,
                "name": sym.title(),
                "sector": "Mutual Funds",
                "price": None,
                "change": None,
                "change_percent": None,
                "moving_averages": {},
                "fundamentals": {},
                "drop_from_52w_high_pct": None,
                "source": "MF_PLACEHOLDER",
                "_cached_at": now,
            }
            self._mem_cache[sym] = payload
            return payload

        try:
            import yfinance as yf  # type: ignore

            yf_sym = self._resolve_yf_ticker(sym)
            ticker = yf.Ticker(yf_sym)
            hist = ticker.history(period="2y", interval="1d")
            info = {}
            try:
                info = ticker.info or {}
            except Exception:
                info = {}

            closes = [float(x) for x in hist["Close"].dropna().tolist()] if not hist.empty else []
            price = _clean_num(closes[-1]) if closes else _clean_num(info.get("currentPrice") or info.get("regularMarketPrice"))
            prev_close = _clean_num(closes[-2]) if len(closes) >= 2 else _clean_num(info.get("previousClose"))
            change = round(price - prev_close, 2) if (price is not None and prev_close is not None) else None
            change_pct = round((change / prev_close) * 100.0, 2) if (change is not None and prev_close) else None

            mas = compute_ema_sma(closes) if closes else {}

            high_52w = _clean_num(hist["High"].tail(252).max()) if not hist.empty else _clean_num(info.get("fiftyTwoWeekHigh"))
            low_52w = _clean_num(hist["Low"].tail(252).min()) if not hist.empty else _clean_num(info.get("fiftyTwoWeekLow"))
            drop_52w = round(((price - high_52w) / high_52w) * 100.0, 2) if (price and high_52w) else None

            payload = {
                "symbol": sym,
                "yf_ticker": yf_sym,
                "name": info.get("longName") or info.get("shortName") or sym,
                "sector": info.get("sector") or ("Indices" if sym.startswith("^") else "Unknown"),
                "industry": info.get("industry") or "-",
                "price": price,
                "prev_close": prev_close,
                "change": change,
                "change_percent": change_pct,
                "high_52w": high_52w,
                "low_52w": low_52w,
                "drop_from_52w_high_pct": drop_52w,
                "moving_averages": mas,
                "fundamentals": {
                    "pe": _clean_num(info.get("trailingPE")),
                    "forward_pe": _clean_num(info.get("forwardPE")),
                    "pb": _clean_num(info.get("priceToBook")),
                    "eps": _clean_num(info.get("trailingEps")),
                    "book_value": _clean_num(info.get("bookValue")),
                    "roe": _clean_num(info.get("returnOnEquity")),
                    "dividend_yield": _clean_num((info.get("dividendYield") or 0) * 100) if info.get("dividendYield") else None,
                    "market_cap": info.get("marketCap"),
                    "target_mean_price": _clean_num(info.get("targetMeanPrice")),
                    "analyst_rating": info.get("recommendationKey"),
                },
                "source": "yfinance",
                "_cached_at": now,
            }
            self._mem_cache[sym] = payload
            return payload
        except Exception as exc:
            if cached and cached.get("price") is not None:
                return cached
            return {
                "symbol": sym,
                "name": sym,
                "sector": "Unknown",
                "price": None,
                "change": None,
                "change_percent": None,
                "moving_averages": {},
                "fundamentals": {},
                "error": str(exc),
                "source": "error",
            }

    def fetch_batch(
        self,
        symbols: List[str],
        notes_by_symbol: Optional[Dict[str, Dict[str, Any]]] = None,
        force_refresh: bool = False,
        max_workers: int = 8,
    ) -> List[Dict[str, Any]]:
        """Concurrently fetch snapshots and run Wealth evaluations for a list of symbols."""
        unique_syms = list(dict.fromkeys(s.strip().upper() for s in symbols if s.strip()))
        notes_map = notes_by_symbol or {}
        results: Dict[str, Dict[str, Any]] = {}

        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = {pool.submit(self.fetch_symbol_snapshot, sym, force_refresh): sym for sym in unique_syms}
            for fut in as_completed(futures):
                sym = futures[fut]
                try:
                    snap = fut.result()
                except Exception as exc:
                    snap = {"symbol": sym, "name": sym, "error": str(exc)}
                user_note = notes_map.get(sym, {})
                evals = evaluate_symbol(snap, user_note=user_note)
                results[sym] = {**snap, "evaluation": evals, "note": user_note}

        self._save_disk_cache()
        return [results[s] for s in unique_syms if s in results]

    def fetch_history_series(self, symbol: str, period: str = "1y", interval: str = "1d") -> Dict[str, Any]:
        """Fetch full OHLC, Heikin-Ashi, EMA(9/20/50/200), Bollinger, RSI(14) & Candlestick Patterns."""
        try:
            import yfinance as yf  # type: ignore

            yf_sym = self._resolve_yf_ticker(symbol)
            intraday = interval in {"1m", "5m", "15m", "60m", "1h"}
            yf_interval = "60m" if interval == "1h" else interval

            if yf_interval == "1m":
                yf_period = "7d"
            elif yf_interval in {"5m", "15m"}:
                yf_period = "60d"
            elif yf_interval == "60m":
                yf_period = "730d"
            elif period in {"5y", "10y", "max"}:
                yf_period = "max"
            else:
                yf_period = "2y"

            hist = yf.Ticker(yf_sym).history(period=yf_period, interval=yf_interval)
            if hist.empty:
                return {"symbol": symbol, "dates": [], "ohlc": [], "closes": [], "interval": yf_interval}

            closes_s = hist["Close"].astype(float)
            ema9 = closes_s.ewm(span=9, adjust=False).mean()
            ema20 = closes_s.ewm(span=20, adjust=False).mean()
            ema50 = closes_s.ewm(span=50, adjust=False).mean()
            ema200 = closes_s.ewm(span=200, adjust=False).mean()
            tech = compute_rsi_and_bollinger(closes_s.tolist())

            if intraday:
                tail_n = len(hist)
            else:
                period_bars = {"3m": 63, "6m": 126, "1y": 252, "2y": 504, "5y": 1260, "10y": 2520, "max": len(hist)}
                tail_n = min(len(hist), period_bars.get(period, 252))

            sub = hist.tail(tail_n)
            offset = len(hist) - len(sub)

            fmt = "%Y-%m-%d %H:%M" if intraday else "%Y-%m-%d"
            dates = [d.strftime(fmt) for d in sub.index]
            opens = [round(float(v), 2) for v in sub["Open"]]
            highs = [round(float(v), 2) for v in sub["High"]]
            lows = [round(float(v), 2) for v in sub["Low"]]
            closes = [round(float(v), 2) for v in sub["Close"]]
            volumes = [int(v) for v in sub["Volume"]]

            # ECharts candlestick order: [open, close, lowest, highest]
            ohlc = [[opens[i], closes[i], lows[i], highs[i]] for i in range(len(dates))]

            # Heikin-Ashi candles
            ha_ohlc: List[List[float]] = []
            for i in range(len(dates)):
                ha_c = (opens[i] + highs[i] + lows[i] + closes[i]) / 4.0
                ha_o = (opens[i] + closes[i]) / 2.0 if i == 0 else (ha_ohlc[i - 1][0] + ha_ohlc[i - 1][1]) / 2.0
                ha_h = max(highs[i], ha_o, ha_c)
                ha_l = min(lows[i], ha_o, ha_c)
                ha_ohlc.append([round(ha_o, 2), round(ha_c, 2), round(ha_l, 2), round(ha_h, 2)])

            patterns = detect_candlestick_patterns(opens, highs, lows, closes, dates)

            return {
                "symbol": symbol.upper(),
                "interval": yf_interval,
                "dates": dates,
                "ohlc": ohlc,
                "heikin_ashi": ha_ohlc,
                "closes": closes,
                "volumes": volumes,
                "ema9": [round(float(v), 2) for v in ema9.tail(tail_n)],
                "ema20": [round(float(v), 2) for v in ema20.tail(tail_n)],
                "ema50": [round(float(v), 2) for v in ema50.tail(tail_n)],
                "ema200": [round(float(v), 2) for v in ema200.tail(tail_n)],
                "rsi14": tech["rsi"][offset:],
                "bb_upper": tech["bb_upper"][offset:],
                "bb_mid": tech["bb_mid"][offset:],
                "bb_lower": tech["bb_lower"][offset:],
                "patterns": patterns,
            }
        except Exception as exc:
            return {"symbol": symbol, "dates": [], "ohlc": [], "closes": [], "error": str(exc)}
