"""
Extensible Wealth Management & Technical Evaluation Library.

Decoupled from any web framework or database; operates purely on price/fundamental dicts
and pandas Series/DataFrames so it can be imported by AZQScreener, WealthMgmt, or external apps.
"""

from __future__ import annotations

import math
from typing import Any, Callable, Dict, Optional

# Sector cyclicality & typical cycle metadata (extensible mapping)
SECTOR_CYCLE_MAP: Dict[str, Dict[str, str]] = {
    "Financial Services": {
        "cyclicality": "Cyclical",
        "cycle_type": "Credit & Rate Cycle (3-5 yrs)",
        "default_phase": "Mid Cycle",
        "typical_window": "Rate cuts / credit growth expansion -> NPA normalization",
    },
    "Banks": {
        "cyclicality": "Cyclical",
        "cycle_type": "Credit & NIM Cycle (3-5 yrs)",
        "default_phase": "Mid Cycle",
        "typical_window": "Credit upcycle -> Peak NIM -> Provisioning cycle",
    },
    "Technology": {
        "cyclicality": "Semi-Cyclical",
        "cycle_type": "Global Capex / AI & IT Spend (2-4 yrs)",
        "default_phase": "Early Expansion",
        "typical_window": "US/EU enterprise spend recovery -> Deal ramp",
    },
    "Energy": {
        "cyclicality": "Deep Cyclical",
        "cycle_type": "Commodity & Refining Margin (2-4 yrs)",
        "default_phase": "Mid Cycle",
        "typical_window": "Supply tightness / GRM expansion -> Capex glut",
    },
    "Basic Materials": {
        "cyclicality": "Deep Cyclical",
        "cycle_type": "Commodity Supercycle (3-6 yrs)",
        "default_phase": "Early Expansion",
        "typical_window": "China/Infra restocking -> Peak pricing",
    },
    "Industrials": {
        "cyclicality": "Cyclical",
        "cycle_type": "Capex & Infra Orderbook (4-7 yrs)",
        "default_phase": "Mid Cycle",
        "typical_window": "Order inflow surge -> Execution peak",
    },
    "Consumer Cyclical": {
        "cyclicality": "Cyclical",
        "cycle_type": "Discretionary & Auto Demand (2-4 yrs)",
        "default_phase": "Mid Cycle",
        "typical_window": "Festive/urban demand uptick -> Inventory peak",
    },
    "Consumer Defensive": {
        "cyclicality": "Defensive",
        "cycle_type": "Staples / Rural Demand (Low Beta)",
        "default_phase": "Steady Compounder",
        "typical_window": "All-weather; margin expands when input inflation cools",
    },
    "Healthcare": {
        "cyclicality": "Defensive",
        "cycle_type": "Pharma / USFDA & Domestic Chronic",
        "default_phase": "Steady Compounder",
        "typical_window": "All-weather; specialty launches drive rerating",
    },
    "Utilities": {
        "cyclicality": "Defensive",
        "cycle_type": "Regulated Power & Grid Capex",
        "default_phase": "Steady Compounder",
        "typical_window": "Stable ROE; power demand peaks in summer",
    },
    "Communication Services": {
        "cyclicality": "Semi-Cyclical",
        "cycle_type": "ARPU & Telecom Capex Cycle",
        "default_phase": "Mid Cycle",
        "typical_window": "Tariff hike cycle -> 5G FCF harvest",
    },
    "Real Estate": {
        "cyclicality": "Deep Cyclical",
        "cycle_type": "Real Estate Inventory Cycle (5-8 yrs)",
        "default_phase": "Mid Cycle",
        "typical_window": "Low inventory / rate easing -> Supply overhang",
    },
}


def _safe_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    try:
        f = float(val)
        return None if (math.isnan(f) or math.isinf(f)) else f
    except (TypeError, ValueError):
        return None


def compute_ema_sma(closes: list[float], periods: tuple[int, ...] = (9, 20, 50, 200)) -> Dict[str, Any]:
    """Compute EMA and SMA values and % distance from current close."""
    if not closes:
        return {}
    last_close = _safe_float(closes[-1])
    if last_close is None or last_close <= 0:
        return {}

    result: Dict[str, Any] = {}
    n = len(closes)

    for p in periods:
        # SMA
        if n >= p:
            sma_val = sum(closes[-p:]) / p
            sma_diff = ((last_close - sma_val) / sma_val) * 100.0 if sma_val else None
        else:
            sma_val, sma_diff = None, None

        # EMA (standard alpha = 2 / (p + 1))
        alpha = 2.0 / (p + 1.0)
        ema_val = closes[0]
        for price in closes[1:]:
            ema_val = alpha * price + (1.0 - alpha) * ema_val
        ema_diff = ((last_close - ema_val) / ema_val) * 100.0 if ema_val and n >= min(p, 10) else None

        result[f"SMA_{p}"] = {
            "value": round(sma_val, 2) if sma_val is not None else None,
            "diff_pct": round(sma_diff, 2) if sma_diff is not None else None,
        }
        result[f"EMA_{p}"] = {
            "value": round(ema_val, 2) if ema_val is not None and n >= min(p, 10) else None,
            "diff_pct": round(ema_diff, 2) if ema_diff is not None else None,
        }

    ema_50 = result.get("EMA_50", {}).get("value")
    ema_200 = result.get("EMA_200", {}).get("value")
    if ema_50 is not None and ema_200 is not None:
        result["trend_cross"] = "Golden Cross (Bullish)" if ema_50 > ema_200 else "Death Cross (Bearish)"
    else:
        result["trend_cross"] = "Insufficient Data"

    return result


def compute_intrinsic_value(
    price: Optional[float],
    eps: Optional[float],
    book_value: Optional[float],
    roe: Optional[float] = None,
    pe: Optional[float] = None,
    forward_pe: Optional[float] = None,
    target_mean_price: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Estimate Intrinsic Value using blended classical models:
      1. Graham Number: sqrt(22.5 * EPS * BookValue)
      2. ROE-Adjusted Fair P/E Value: EPS * clamp(ROE% * 1.2, 12, 32)
      3. Consensus / Forward anchor (if available)
    """
    p = _safe_float(price)
    e = _safe_float(eps)
    bv = _safe_float(book_value)
    r = _safe_float(roe)
    t_mean = _safe_float(target_mean_price)

    estimates: list[float] = []
    graham = None
    if e is not None and e > 0 and bv is not None and bv > 0:
        graham = math.sqrt(22.5 * e * bv)
        estimates.append(graham)

    roe_fair = None
    if e is not None and e > 0:
        roe_pct = (r * 100.0) if (r is not None and r < 1.5) else (r or 15.0)
        fair_mult = max(12.0, min(32.0, roe_pct * 1.2))
        roe_fair = e * fair_mult
        estimates.append(roe_fair)

    if t_mean is not None and t_mean > 0:
        estimates.append(t_mean)

    if not estimates:
        return {
            "intrinsic_value": None,
            "graham_number": None,
            "roe_fair_value": None,
            "margin_of_safety_pct": None,
            "upside_pct": None,
        }

    intrinsic = sum(estimates) / len(estimates)
    mos_pct = ((intrinsic - p) / intrinsic) * 100.0 if (p is not None and intrinsic > 0) else None
    upside_pct = ((intrinsic - p) / p) * 100.0 if (p is not None and p > 0) else None

    return {
        "intrinsic_value": round(intrinsic, 2),
        "graham_number": round(graham, 2) if graham is not None else None,
        "roe_fair_value": round(roe_fair, 2) if roe_fair is not None else None,
        "margin_of_safety_pct": round(mos_pct, 2) if mos_pct is not None else None,
        "upside_pct": round(upside_pct, 2) if upside_pct is not None else None,
    }


def classify_valuation(
    margin_of_safety_pct: Optional[float],
    ema_200_diff_pct: Optional[float] = None,
    pe: Optional[float] = None,
) -> Dict[str, str]:
    """Classify stock into Safe / Undervalued, Fair Value, Overvalued, or High Risk."""
    mos = _safe_float(margin_of_safety_pct)
    d200 = _safe_float(ema_200_diff_pct)
    pe_val = _safe_float(pe)

    if mos is None:
        if d200 is not None and d200 < -8:
            return {"status": "Pullback / Watch", "tier": "neutral", "reason": "Trading >8% below 200-EMA (no EPS/BVPS)"}
        return {"status": "Unrated", "tier": "neutral", "reason": "Insufficient fundamental data"}

    if mos >= 20:
        return {"status": "Safe / Undervalued", "tier": "safe", "reason": f"+{mos:.1f}% margin of safety"}
    if mos >= 5:
        return {"status": "Undervalued", "tier": "undervalued", "reason": f"+{mos:.1f}% margin of safety"}
    if mos >= -12:
        return {"status": "Fair Value", "tier": "fair", "reason": f"{mos:+.1f}% vs intrinsic value"}
    if mos >= -35:
        return {"status": "Overvalued", "tier": "overvalued", "reason": f"{mos:.1f}% above intrinsic value"}
    return {"status": "High Risk / Stretched", "tier": "high_risk", "reason": f"{mos:.1f}% stretched (PE {pe_val or '-'})"}


def classify_sector_cycle(
    sector: Optional[str],
    ema_200_diff_pct: Optional[float] = None,
    drop_from_52w_high_pct: Optional[float] = None,
    user_note: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Infer sector cyclicality, current cycle phase, and start/end timing hints."""
    sec_name = (sector or "Unknown").strip()
    meta = SECTOR_CYCLE_MAP.get(sec_name, {
        "cyclicality": "Semi-Cyclical" if sec_name != "Unknown" else "Unknown",
        "cycle_type": "General Market Cycle",
        "default_phase": "Mid Cycle",
        "typical_window": "Track 200-EMA & earnings momentum",
    })

    d200 = _safe_float(ema_200_diff_pct)
    drop52 = _safe_float(drop_from_52w_high_pct)

    inferred_phase = meta["default_phase"]
    if d200 is not None and drop52 is not None:
        if d200 < -10 and drop52 <= -20:
            inferred_phase = "Contraction / Trough"
        elif -10 <= d200 <= 5 and drop52 <= -10:
            inferred_phase = "Early Expansion"
        elif d200 > 18 and drop52 > -5:
            inferred_phase = "Late Peak"
        elif d200 > 0:
            inferred_phase = "Mid Cycle"

    note = user_note or {}
    return {
        "sector": sec_name,
        "cyclicality": note.get("cycle_sector") or meta["cyclicality"],
        "cycle_type": meta["cycle_type"],
        "cycle_phase": note.get("cycle_phase") or inferred_phase,
        "cycle_start_est": note.get("cycle_start_est") or "",
        "cycle_end_est": note.get("cycle_end_est") or "",
        "typical_window": meta["typical_window"],
    }


# Extensible registry so external modules can register custom evaluators
EVALUATOR_REGISTRY: Dict[str, Callable[[Dict[str, Any]], Dict[str, Any]]] = {}


def detect_candlestick_patterns(
    opens: list[float],
    highs: list[float],
    lows: list[float],
    closes: list[float],
    dates: list[str],
) -> list[Dict[str, Any]]:
    """Detect classic TradingView-style candlestick patterns for ECharts markPoint annotations."""
    patterns: list[Dict[str, Any]] = []
    n = min(len(opens), len(highs), len(lows), len(closes), len(dates))
    if n < 2:
        return patterns

    for i in range(1, n):
        o, h, lo, c = opens[i], highs[i], lows[i], closes[i]
        po, pc = opens[i - 1], closes[i - 1]
        body = abs(c - o)
        rng = max(h - lo, 1e-6)
        upper_wick = h - max(o, c)
        lower_wick = min(o, c) - lo
        prev_body = abs(pc - po)

        # Bullish Engulfing
        if pc < po and c > o and o <= pc and c >= po and body > prev_body * 1.05:
            patterns.append({"date": dates[i], "price": lo, "name": "Bull Engulf", "bias": "bullish"})
        # Bearish Engulfing
        elif pc > po and c < o and o >= pc and c <= po and body > prev_body * 1.05:
            patterns.append({"date": dates[i], "price": h, "name": "Bear Engulf", "bias": "bearish"})
        # Hammer (long lower wick, small body near top)
        elif body > 0 and lower_wick >= body * 2.0 and upper_wick <= body * 0.5 and (body / rng) < 0.35:
            patterns.append({"date": dates[i], "price": lo, "name": "Hammer", "bias": "bullish"})
        # Shooting Star (long upper wick, small body near bottom)
        elif body > 0 and upper_wick >= body * 2.0 and lower_wick <= body * 0.5 and (body / rng) < 0.35:
            patterns.append({"date": dates[i], "price": h, "name": "Shooting Star", "bias": "bearish"})
        # Doji
        elif body / rng <= 0.08:
            patterns.append({"date": dates[i], "price": h, "name": "Doji", "bias": "neutral"})

    return patterns[-20:]  # Keep latest 20 annotations so chart stays clean


def compute_rsi_and_bollinger(closes: list[float], rsi_period: int = 14, bb_period: int = 20) -> Dict[str, Any]:
    """Compute RSI(14) and Bollinger Bands(20, 2) series."""
    n = len(closes)
    rsi: list[Optional[float]] = [None] * n
    bb_upper: list[Optional[float]] = [None] * n
    bb_mid: list[Optional[float]] = [None] * n
    bb_lower: list[Optional[float]] = [None] * n

    if n > rsi_period:
        gains = [max(closes[i] - closes[i - 1], 0.0) for i in range(1, n)]
        losses = [max(closes[i - 1] - closes[i], 0.0) for i in range(1, n)]
        avg_gain = sum(gains[:rsi_period]) / rsi_period
        avg_loss = sum(losses[:rsi_period]) / rsi_period
        for i in range(rsi_period, n):
            if i > rsi_period:
                avg_gain = (avg_gain * (rsi_period - 1) + gains[i - 1]) / rsi_period
                avg_loss = (avg_loss * (rsi_period - 1) + losses[i - 1]) / rsi_period
            if avg_loss == 0:
                rsi[i] = 100.0
            else:
                rs = avg_gain / avg_loss
                rsi[i] = round(100.0 - (100.0 / (1.0 + rs)), 2)

    for i in range(bb_period - 1, n):
        window = closes[i - bb_period + 1 : i + 1]
        mean = sum(window) / bb_period
        var = sum((x - mean) ** 2 for x in window) / bb_period
        std = math.sqrt(var)
        bb_mid[i] = round(mean, 2)
        bb_upper[i] = round(mean + 2.0 * std, 2)
        bb_lower[i] = round(mean - 2.0 * std, 2)

    return {"rsi": rsi, "bb_upper": bb_upper, "bb_mid": bb_mid, "bb_lower": bb_lower}


def evaluate_symbol(quote_data: Dict[str, Any], user_note: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Run all wealth management evaluations for a single symbol payload."""
    price = _safe_float(quote_data.get("price"))
    mas = quote_data.get("moving_averages") or {}
    ema_200 = mas.get("EMA_200") or {}
    sma_200 = mas.get("SMA_200") or {}
    ema_50 = mas.get("EMA_50") or {}
    ema_20 = mas.get("EMA_20") or {}

    ema_200_diff = _safe_float(ema_200.get("diff_pct"))
    fundamentals = quote_data.get("fundamentals") or {}

    intrinsic = compute_intrinsic_value(
        price=price,
        eps=fundamentals.get("eps"),
        book_value=fundamentals.get("book_value"),
        roe=fundamentals.get("roe"),
        pe=fundamentals.get("pe"),
        forward_pe=fundamentals.get("forward_pe"),
        target_mean_price=fundamentals.get("target_mean_price"),
    )
    valuation = classify_valuation(
        margin_of_safety_pct=intrinsic.get("margin_of_safety_pct"),
        ema_200_diff_pct=ema_200_diff,
        pe=fundamentals.get("pe"),
    )
    cycle = classify_sector_cycle(
        sector=quote_data.get("sector"),
        ema_200_diff_pct=ema_200_diff,
        drop_from_52w_high_pct=quote_data.get("drop_from_52w_high_pct"),
        user_note=user_note,
    )

    out = {
        "ema_20": ema_20.get("value"),
        "ema_20_diff_pct": ema_20.get("diff_pct"),
        "ema_50": ema_50.get("value"),
        "ema_50_diff_pct": ema_50.get("diff_pct"),
        "ema_200": ema_200.get("value"),
        "ema_200_diff_pct": ema_200_diff,
        "sma_200": sma_200.get("value"),
        "sma_200_diff_pct": sma_200.get("diff_pct"),
        "trend_cross": mas.get("trend_cross", "N/A"),
        **intrinsic,
        "valuation": valuation,
        "cycle": cycle,
        "custom": {},
    }

    for name, fn in EVALUATOR_REGISTRY.items():
        try:
            out["custom"][name] = fn(quote_data)
        except Exception as exc:
            out["custom"][name] = {"error": str(exc)}

    return out
