"""
Sandboxed Pine-Style Custom Indicator Studio for AZQScreener.

Provides familiar Pine-like `ta.*` functions (ema, sma, rsi, macd, bb, atr, crossover, crossunder)
and `plot()` / `hline()` directives executed in a restricted namespace (no imports, no file/OS I/O)
to render custom overlays and oscillators on Apache ECharts.
"""

from __future__ import annotations

import ast
import json
import math
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

IST = timezone(timedelta(hours=5, minutes=30))
KITE_ROOT = Path(__file__).resolve().parent.parent
INDICATORS_FILE = KITE_ROOT / "data" / "indicators.json"

DEFAULT_PRESETS: List[Dict[str, Any]] = [
    {
        "id": "intraday_15m_ma_sr",
        "name": "Intraday <=15m (5/8/13/21 EMA + VWAP + S/R)",
        "timeframe_scope": "INTRADAY",
        "version": "1.0.0",
        "enabled": False,
        "code": (
            "plot(ta.ema(close, 5), title='EMA 5', color='#22c55e', overlay=True)\n"
            "plot(ta.ema(close, 8), title='EMA 8', color='#f59e0b', overlay=True)\n"
            "plot(ta.ema(close, 13), title='EMA 13', color='#eab308', overlay=True)\n"
            "plot(ta.ema(close, 21), title='EMA 21', color='#ef4444', overlay=True)\n"
            "plot(ta.vwap(), title='VWAP', color='#38bdf8', overlay=True)\n"
            "res, sup = ta.sr_levels(15)\n"
            "plot(res, title='15m Resistance', color='#f472b6', overlay=True)\n"
            "plot(sup, title='15m Support', color='#2dd4bf', overlay=True)\n"
        ),
    },
    {
        "id": "daily_breakout_monthly_confirm",
        "name": "Daily Breakout + Monthly Confirmation (21/34/55/89/200 + S/R)",
        "timeframe_scope": "DAILY",
        "version": "1.0.0",
        "enabled": False,
        "code": (
            "plot(ta.ema(close, 21), title='21 EMA', color='#22c55e', overlay=True)\n"
            "plot(ta.ema(close, 55), title='55 EMA', color='#eab308', overlay=True)\n"
            "plot(ta.ema(close, 200), title='200 EMA', color='#3b82f6', overlay=True)\n"
            "res, sup = ta.sr_levels(20)\n"
            "plot(res, title='Daily Resistance (20P)', color='#f59e0b', overlay=True)\n"
            "plot(sup, title='Daily Support (20P)', color='#38bdf8', overlay=True)\n"
        ),
    },
    {
        "id": "intraday_5_8_13_21",
        "name": "Intraday 15m (5/8/13/21 + VWAP)",
        "enabled": False,
        "code": (
            "plot(ta.ema(close, 5), title='EMA 5', color='#22c55e', overlay=True)\n"
            "plot(ta.ema(close, 8), title='EMA 8', color='#f59e0b', overlay=True)\n"
            "plot(ta.ema(close, 13), title='EMA 13', color='#eab308', overlay=True)\n"
            "plot(ta.ema(close, 21), title='EMA 21', color='#ef4444', overlay=True)\n"
            "plot(ta.vwap(), title='VWAP', color='#38bdf8', overlay=True)\n"
        ),
    },
    {
        "id": "swing_21_34_55_89_200",
        "name": "Swing Ribbon (21/34/55/89/200)",
        "enabled": False,
        "code": (
            "plot(ta.ema(close, 21), title='21 EMA', color='#22c55e', overlay=True)\n"
            "plot(ta.ema(close, 34), title='34 EMA', color='#f97316', overlay=True)\n"
            "plot(ta.ema(close, 55), title='55 EMA', color='#eab308', overlay=True)\n"
            "plot(ta.ema(close, 89), title='89 EMA', color='#ef4444', overlay=True)\n"
            "plot(ta.ema(close, 200), title='200 EMA', color='#3b82f6', overlay=True)\n"
        ),
    },
    {
        "id": "smc_order_blocks",
        "name": "SMC Order Blocks & S/R",
        "enabled": False,
        "code": (
            "bull_ob, bear_ob = ta.smc_ob(10)\n"
            "res, sup = ta.sr_levels(20)\n"
            "plot(bull_ob, title='Bullish OB', color='#10b981', overlay=True)\n"
            "plot(bear_ob, title='Bearish OB', color='#ef4444', overlay=True)\n"
            "plot(res, title='Resistance (20P)', color='#f59e0b', overlay=True)\n"
            "plot(sup, title='Support (20P)', color='#38bdf8', overlay=True)\n"
        ),
    },
    {
        "id": "ema_ribbon",
        "name": "EMA Ribbon (9 / 21 / 55)",
        "enabled": False,
        "code": (
            "plot(ta.ema(close, 9), title='EMA 9', color='#22d3ee', overlay=True)\n"
            "plot(ta.ema(close, 21), title='EMA 21', color='#a78bfa', overlay=True)\n"
            "plot(ta.ema(close, 55), title='EMA 55', color='#f472b6', overlay=True)\n"
        ),
    },
    {
        "id": "macd_12_26_9",
        "name": "MACD (12, 26, 9)",
        "enabled": False,
        "code": (
            "macd_line, sig_line, hist = ta.macd(close, 12, 26, 9)\n"
            "plot(macd_line, title='MACD', color='#38bdf8', overlay=False)\n"
            "plot(sig_line, title='Signal', color='#f59e0b', overlay=False)\n"
            "hline(0, title='Zero', color='#64748b')\n"
        ),
    },
    {
        "id": "atr_channel",
        "name": "ATR Volatility Channel (14, 2x)",
        "enabled": False,
        "code": (
            "basis = ta.ema(close, 20)\n"
            "band = ta.atr(14)\n"
            "upper = [round(b + 2 * a, 2) if (b is not None and a is not None) else None for b, a in zip(basis, band)]\n"
            "lower = [round(b - 2 * a, 2) if (b is not None and a is not None) else None for b, a in zip(basis, band)]\n"
            "plot(upper, title='ATR Upper', color='#ef4444', overlay=True)\n"
            "plot(lower, title='ATR Lower', color='#10b981', overlay=True)\n"
        ),
    },
    {
        "id": "supertrend_10_3",
        "name": "SuperTrend (10, 3.0)",
        "enabled": False,
        "code": (
            "st, direction = ta.supertrend(10, 3.0)\n"
            "plot(st, title='SuperTrend', color='#10b981', overlay=True)\n"
        ),
    },
    {
        "id": "vwap_line",
        "name": "VWAP",
        "enabled": False,
        "code": (
            "plot(ta.vwap(), title='VWAP', color='#f59e0b', overlay=True)\n"
        ),
    },
    {
        "id": "donchian_20",
        "name": "Donchian Channel (20)",
        "enabled": False,
        "code": (
            "hi = ta.highest(high, 20)\n"
            "lo = ta.lowest(low, 20)\n"
            "plot(hi, title='Donchian High', color='#38bdf8', overlay=True)\n"
            "plot(lo, title='Donchian Low', color='#f43f5e', overlay=True)\n"
        ),
    },
    {
        "id": "stoch_14_3",
        "name": "Stochastic (14, 3)",
        "enabled": False,
        "code": (
            "k, d = ta.stoch(14, 3)\n"
            "plot(k, title='Stoch %K', color='#38bdf8', overlay=False)\n"
            "plot(d, title='Stoch %D', color='#f59e0b', overlay=False)\n"
            "hline(80, title='Overbought', color='#ef4444')\n"
            "hline(20, title='Oversold', color='#10b981')\n"
        ),
    },
    {
        "id": "rsi_ma",
        "name": "Relative Strength Index (RSI 14 + EMA 9)",
        "category": "Technicals",
        "kind": "Indicator",
        "favorite": True,
        "enabled": False,
        "code": (
            "r = ta.rsi(close, 14)\n"
            "r_clean = [x if x is not None else 50.0 for x in r]\n"
            "plot(r, title='RSI 14', color='#a855f7', overlay=False)\n"
            "plot(ta.ema(r_clean, 9), title='RSI Signal', color='#f59e0b', overlay=False)\n"
            "hline(70, title='OB 70', color='#ef4444')\n"
            "hline(30, title='OS 30', color='#10b981')\n"
        ),
    },
    {
        "id": "ichimoku_cloud",
        "name": "Ichimoku Cloud (9, 26, 52)",
        "category": "Technicals",
        "kind": "Indicator",
        "favorite": True,
        "enabled": False,
        "code": (
            "tenkan, kijun, span_a, span_b = ta.ichimoku(9, 26, 52)\n"
            "plot(tenkan, title='Tenkan-sen', color='#38bdf8', overlay=True)\n"
            "plot(kijun, title='Kijun-sen', color='#ef4444', overlay=True)\n"
            "plot(span_a, title='Senkou Span A', color='#10b981', overlay=True)\n"
            "plot(span_b, title='Senkou Span B', color='#f97316', overlay=True)\n"
        ),
    },
    {
        "id": "auto_fib_retracement",
        "name": "Auto Fib Retracement",
        "category": "Technicals",
        "kind": "Indicator",
        "favorite": True,
        "enabled": False,
        "code": (
            "fibs = ta.auto_fib(120)\n"
            "for lbl, lvl_series, col in fibs:\n"
            "    plot(lvl_series, title=lbl, color=col, overlay=True)\n"
        ),
    },
    {
        "id": "smc_order_block",
        "name": "SMC Order Block (Swing OB)",
        "category": "Strategies",
        "kind": "Strategy",
        "favorite": True,
        "enabled": False,
        "code": (
            "bull_ob, bear_ob = ta.smc_order_blocks(20)\n"
            "plot(bull_ob, title='Bullish OB', color='#10b981', overlay=True)\n"
            "plot(bear_ob, title='Bearish OB', color='#ef4444', overlay=True)\n"
        ),
    },
]


class _TA:
    """Pine-like `ta.*` technical analysis helper namespace."""

    def __init__(self, opens: List[float], highs: List[float], lows: List[float], closes: List[float], volumes: List[int]):
        self.opens = opens
        self.highs = highs
        self.lows = lows
        self.closes = closes
        self.volumes = volumes

    def sma(self, src: List[float], length: int) -> List[Optional[float]]:
        n = len(src)
        out: List[Optional[float]] = [None] * n
        if length <= 0:
            return out
        for i in range(length - 1, n):
            out[i] = round(sum(src[i - length + 1 : i + 1]) / length, 2)
        return out

    def ema(self, src: List[float], length: int) -> List[Optional[float]]:
        n = len(src)
        if n == 0 or length <= 0:
            return [None] * n
        alpha = 2.0 / (length + 1.0)
        out: List[Optional[float]] = [round(src[0], 2)]
        val = float(src[0])
        for x in src[1:]:
            val = alpha * float(x) + (1.0 - alpha) * val
            out.append(round(val, 2))
        return out

    def rsi(self, src: List[float], length: int = 14) -> List[Optional[float]]:
        n = len(src)
        out: List[Optional[float]] = [None] * n
        if n <= length:
            return out
        gains = [max(src[i] - src[i - 1], 0.0) for i in range(1, n)]
        losses = [max(src[i - 1] - src[i], 0.0) for i in range(1, n)]
        ag = sum(gains[:length]) / length
        al = sum(losses[:length]) / length
        for i in range(length, n):
            if i > length:
                ag = (ag * (length - 1) + gains[i - 1]) / length
                al = (al * (length - 1) + losses[i - 1]) / length
            out[i] = 100.0 if al == 0 else round(100.0 - (100.0 / (1.0 + ag / al)), 2)
        return out

    def macd(self, src: List[float], fast: int = 12, slow: int = 26, signal: int = 9):
        ef = self.ema(src, fast)
        es = self.ema(src, slow)
        macd_line = [round(a - b, 2) if (a is not None and b is not None) else 0.0 for a, b in zip(ef, es, strict=False)]
        sig_line = self.ema(macd_line, signal)
        hist = [round(m - s, 2) if (m is not None and s is not None) else 0.0 for m, s in zip(macd_line, sig_line, strict=False)]
        return macd_line, sig_line, hist

    def atr(self, length: int = 14) -> List[Optional[float]]:
        n = len(self.closes)
        if n == 0:
            return []
        trs = [self.highs[0] - self.lows[0]]
        for i in range(1, n):
            tr = max(
                self.highs[i] - self.lows[i],
                abs(self.highs[i] - self.closes[i - 1]),
                abs(self.lows[i] - self.closes[i - 1]),
            )
            trs.append(tr)
        return self.ema(trs, length)

    def crossover(self, a: List[Optional[float]], b: List[Optional[float]]) -> List[bool]:
        n = min(len(a), len(b))
        out = [False] * n
        for i in range(1, n):
            if None not in (a[i - 1], b[i - 1], a[i], b[i]):
                out[i] = a[i - 1] <= b[i - 1] and a[i] > b[i]
        return out

    def crossunder(self, a: List[Optional[float]], b: List[Optional[float]]) -> List[bool]:
        n = min(len(a), len(b))
        out = [False] * n
        for i in range(1, n):
            if None not in (a[i - 1], b[i - 1], a[i], b[i]):
                out[i] = a[i - 1] >= b[i - 1] and a[i] < b[i]
        return out

    def highest(self, src: List[float], length: int) -> List[Optional[float]]:
        n = len(src)
        out: List[Optional[float]] = [None] * n
        for i in range(length - 1, n):
            out[i] = round(max(src[i - length + 1 : i + 1]), 2)
        return out

    def lowest(self, src: List[float], length: int) -> List[Optional[float]]:
        n = len(src)
        out: List[Optional[float]] = [None] * n
        for i in range(length - 1, n):
            out[i] = round(min(src[i - length + 1 : i + 1]), 2)
        return out

    def sr_levels(self, lookback: int = 20) -> tuple[List[Optional[float]], List[Optional[float]]]:
        return self.highest(self.highs, lookback), self.lowest(self.lows, lookback)

    def smc_ob(self, lookback: int = 10) -> tuple[List[Optional[float]], List[Optional[float]]]:
        """Detect Smart Money Concepts (SMC) Bullish & Bearish Order Block zones."""
        n = len(self.closes)
        bull_ob: List[Optional[float]] = [None] * n
        bear_ob: List[Optional[float]] = [None] * n
        last_bull: Optional[float] = None
        last_bear: Optional[float] = None
        for i in range(lookback + 1, n):
            swing_hi = max(self.highs[i - lookback : i])
            swing_lo = min(self.lows[i - lookback : i])
            if self.closes[i] > swing_hi:
                last_bull = round(min(self.lows[max(0, i - 3) : i + 1]), 2)
            if self.closes[i] < swing_lo:
                last_bear = round(max(self.highs[max(0, i - 3) : i + 1]), 2)
            bull_ob[i] = last_bull
            bear_ob[i] = last_bear
        return bull_ob, bear_ob

    def vwap(self) -> List[Optional[float]]:
        cum_pv = 0.0
        cum_v = 0.0
        out: List[Optional[float]] = []
        for h, lo, c, v in zip(self.highs, self.lows, self.closes, self.volumes, strict=False):
            tp = (h + lo + c) / 3.0
            vol = max(float(v), 1.0)
            cum_pv += tp * vol
            cum_v += vol
            out.append(round(cum_pv / cum_v, 2))
        return out

    def stoch(self, k_period: int = 14, d_period: int = 3):
        n = len(self.closes)
        k_vals: List[float] = [50.0] * n
        for i in range(k_period - 1, n):
            hi = max(self.highs[i - k_period + 1 : i + 1])
            lo = min(self.lows[i - k_period + 1 : i + 1])
            k_vals[i] = 50.0 if hi == lo else round(((self.closes[i] - lo) / (hi - lo)) * 100.0, 2)
        d_vals = self.sma(k_vals, d_period)
        return k_vals, d_vals

    def supertrend(self, period: int = 10, mult: float = 3.0):
        n = len(self.closes)
        atr = self.atr(period)
        st: List[Optional[float]] = [None] * n
        direction: List[int] = [1] * n
        upper_band = [0.0] * n
        lower_band = [0.0] * n
        for i in range(n):
            a = atr[i] or 0.0
            hl2 = (self.highs[i] + self.lows[i]) / 2.0
            bu = hl2 + mult * a
            bl = hl2 - mult * a
            if i == 0:
                upper_band[i], lower_band[i] = bu, bl
                st[i] = round(bl, 2)
                continue
            upper_band[i] = bu if (bu < upper_band[i - 1] or self.closes[i - 1] > upper_band[i - 1]) else upper_band[i - 1]
            lower_band[i] = bl if (bl > lower_band[i - 1] or self.closes[i - 1] < lower_band[i - 1]) else lower_band[i - 1]
            if st[i - 1] == round(upper_band[i - 1], 2):
                direction[i] = 1 if self.closes[i] > upper_band[i] else -1
            else:
                direction[i] = -1 if self.closes[i] < lower_band[i] else 1
            st[i] = round(lower_band[i] if direction[i] == 1 else upper_band[i], 2)
        return st, direction

    def ichimoku(self, conv: int = 9, base: int = 26, span_b_len: int = 52):
        def mid_hl(length: int) -> List[Optional[float]]:
            n = len(self.closes)
            out: List[Optional[float]] = [None] * n
            for i in range(length - 1, n):
                hi = max(self.highs[i - length + 1 : i + 1])
                lo = min(self.lows[i - length + 1 : i + 1])
                out[i] = round((hi + lo) / 2.0, 2)
            return out

        tenkan = mid_hl(conv)
        kijun = mid_hl(base)
        span_a = [round((t + k) / 2.0, 2) if (t is not None and k is not None) else None for t, k in zip(tenkan, kijun, strict=False)]
        span_b = mid_hl(span_b_len)
        return tenkan, kijun, span_a, span_b

    def auto_fib(self, lookback: int = 120):
        n = len(self.closes)
        w = min(n, lookback)
        hi = max(self.highs[-w:]) if w else 0.0
        lo = min(self.lows[-w:]) if w else 0.0
        diff = hi - lo
        levels = [
            ("Fib 0% (High)", 0.0, "#ef4444"),
            ("Fib 23.6%", 0.236, "#f59e0b"),
            ("Fib 38.2%", 0.382, "#eab308"),
            ("Fib 50.0%", 0.5, "#38bdf8"),
            ("Fib 61.8%", 0.618, "#a855f7"),
            ("Fib 100% (Low)", 1.0, "#10b981"),
        ]
        out = []
        for lbl, ratio, col in levels:
            val = round(hi - diff * ratio, 2)
            out.append((lbl, [val] * n, col))
        return out

    def smc_order_blocks(self, lookback: int = 20):
        n = len(self.closes)
        bull_ob: List[Optional[float]] = [None] * n
        bear_ob: List[Optional[float]] = [None] * n
        last_bull = None
        last_bear = None
        for i in range(1, n):
            body = abs(self.closes[i] - self.opens[i])
            prev_body = max(abs(self.closes[i - 1] - self.opens[i - 1]), 1e-6)
            if self.closes[i] > self.opens[i] and self.closes[i - 1] < self.opens[i - 1] and body > prev_body * 1.4:
                last_bull = round(self.lows[i - 1], 2)
            elif self.closes[i] < self.opens[i] and self.closes[i - 1] > self.opens[i - 1] and body > prev_body * 1.4:
                last_bear = round(self.highs[i - 1], 2)
            bull_ob[i] = last_bull
            bear_ob[i] = last_bear
        return bull_ob, bear_ob


class IndicatorStore:
    """Manages saved custom indicators in AZQScreener/data/indicators.json."""

    def __init__(self, path: Path = INDICATORS_FILE):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self._write(DEFAULT_PRESETS)

    def _read(self) -> List[Dict[str, Any]]:
        items = json.loads(self.path.read_text(encoding="utf-8"))
        existing_ids = {it["id"] for it in items}
        changed = False
        for preset in DEFAULT_PRESETS:
            if preset["id"] not in existing_ids:
                items.append(preset)
                changed = True
        if changed:
            self._write(items)
        return items

    def _write(self, items: List[Dict[str, Any]]) -> None:
        self.path.write_text(json.dumps(items, indent=2), encoding="utf-8")

    def list_indicators(self) -> List[Dict[str, Any]]:
        return self._read()

    def upsert_indicator(
        self,
        ind_id: str,
        name: str,
        code: str,
        enabled: bool = True,
        favorite: Optional[bool] = None,
        category: Optional[str] = None,
        kind: Optional[str] = None,
    ) -> Dict[str, Any]:
        items = self._read()
        for it in items:
            if it["id"] == ind_id:
                it["name"] = name
                it["code"] = code
                it["enabled"] = enabled
                if favorite is not None:
                    it["favorite"] = favorite
                if category is not None:
                    it["category"] = category
                if kind is not None:
                    it["kind"] = kind
                self._write(items)
                return it
        new_it = {
            "id": ind_id,
            "name": name,
            "code": code,
            "enabled": enabled,
            "favorite": bool(favorite) if favorite is not None else False,
            "category": category or "My Scripts",
            "kind": kind or "Indicator",
        }
        items.append(new_it)
        self._write(items)
        return new_it

    def delete_indicator(self, ind_id: str) -> bool:
        items = self._read()
        new_items = [it for it in items if it["id"] != ind_id]
        if len(new_items) == len(items):
            return False
        self._write(new_items)
        return True


FORBIDDEN_NAMES = {"__import__", "eval", "exec", "compile", "open", "globals", "locals", "vars", "dir", "getattr", "setattr", "delattr"}


def validate_indicator_ast(code: str) -> None:
    """Reject imports, dunder attribute access, and dangerous builtins via AST inspection."""
    tree = ast.parse(code, mode="exec")
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom, ast.Global, ast.Nonlocal)):
            raise SecurityError(f"Disallowed statement: {type(node).__name__}")
        if isinstance(node, ast.Attribute) and node.attr.startswith("__"):
            raise SecurityError(f"Disallowed dunder attribute: {node.attr}")
        if isinstance(node, ast.Name) and node.id in FORBIDDEN_NAMES:
            raise SecurityError(f"Disallowed identifier: {node.id}")


class SecurityError(ValueError):
    """Raised when an indicator script violates sandbox AST policy."""


def evaluate_indicator_script(
    code: str,
    opens: List[float],
    highs: List[float],
    lows: List[float],
    closes: List[float],
    volumes: List[int],
) -> Dict[str, Any]:
    """Execute a Pine-style indicator script in a locked-down namespace."""
    validate_indicator_ast(code)
    plots: List[Dict[str, Any]] = []
    hlines: List[Dict[str, Any]] = []

    def plot(series: List[Any], title: str = "Indicator", color: str = "#38bdf8", overlay: bool = True):
        plots.append({
            "title": str(title),
            "color": str(color),
            "overlay": bool(overlay),
            "data": list(series),
        })

    def hline(price: float, title: str = "Level", color: str = "#64748b"):
        hlines.append({"yAxis": float(price), "name": str(title), "color": str(color)})

    safe_builtins = {
        "len": len, "min": min, "max": max, "sum": sum, "abs": abs,
        "round": round, "zip": zip, "range": range, "enumerate": enumerate,
        "float": float, "int": int, "list": list, "math": math,
    }
    env = {
        "__builtins__": safe_builtins,
        "open": opens,
        "high": highs,
        "low": lows,
        "close": closes,
        "volume": volumes,
        "ta": _TA(opens, highs, lows, closes, volumes),
        "plot": plot,
        "hline": hline,
    }
    exec(compile(code, "<indicator_studio>", "exec"), env, env)
    return {"plots": plots, "hlines": hlines}


def bump_semver(ver: str) -> str:
    parts = (ver or "1.0.0").split(".")
    if len(parts) == 3 and all(p.isdigit() for p in parts):
        return f"{parts[0]}.{parts[1]}.{int(parts[2]) + 1}"
    return "1.0.1"


def normalize_tf_scope(tf: str) -> str:
    t = (tf or "").strip().upper()
    if t in {"1M_INT", "1M", "3M", "5M", "15M", "INTRADAY", "INTRADAY_15M"} or t.endswith("M"):
        return "INTRADAY"
    if t in {"1W", "WEEKLY"}:
        return "WEEKLY"
    if t in {"1MO", "MONTHLY"}:
        return "MONTHLY"
    return "DAILY"


def select_indicators_for_timeframe(indicators: List[Dict[str, Any]], tf: str) -> List[Dict[str, Any]]:
    scope = normalize_tf_scope(tf)
    return [
        ind for ind in indicators
        if (ind.get("timeframe_scope", "ALL").upper() in {scope, "ALL"})
    ]


def save_versioned_indicator(
    indicators_file: Path,
    indicator_id: str,
    name: str,
    code: str,
    timeframe_scope: str = "ALL",
    note: str = "Updated indicator",
) -> Dict[str, Any]:
    """Create or update a named indicator with semantic versioning and change history."""
    validate_indicator_ast(code)
    items: List[Dict[str, Any]] = []
    if indicators_file.exists():
        items = json.loads(indicators_file.read_text(encoding="utf-8"))
    now_ist = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
    target = next((x for x in items if x.get("id") == indicator_id), None)
    if target is None:
        target = {
            "id": indicator_id,
            "name": name,
            "timeframe_scope": timeframe_scope.upper(),
            "version": "1.0.0",
            "updated_at": now_ist,
            "enabled": True,
            "code": code,
            "history": [{"version": "1.0.0", "updated_at": now_ist, "timeframe_scope": timeframe_scope.upper(), "note": note, "code": code}],
        }
        items.append(target)
    else:
        hist = list(target.get("history") or [])
        hist.append({
            "version": target.get("version", "1.0.0"),
            "updated_at": target.get("updated_at", now_ist),
            "timeframe_scope": target.get("timeframe_scope", "ALL"),
            "note": note,
            "code": target.get("code", ""),
        })
        new_ver = bump_semver(str(target.get("version", "1.0.0")))
        target["name"] = name or target.get("name", indicator_id)
        target["timeframe_scope"] = timeframe_scope.upper()
        target["version"] = new_ver
        target["updated_at"] = now_ist
        target["code"] = code
        target["history"] = hist[-20:]
    indicators_file.parent.mkdir(parents=True, exist_ok=True)
    indicators_file.write_text(json.dumps(items, indent=2), encoding="utf-8")
    return target
