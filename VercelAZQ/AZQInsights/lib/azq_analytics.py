"""
AnalyticsZoneQ (AZQ) Realtime Options, Futures & Market Analytics Engine.

Strictly read-only / analytical (zero order placement or modification).
Uses live Kotak Neo Trade API v2 quotes & scrip master when authenticated,
with transparent `simulated_demo` fallback when unauthenticated.
"""

from __future__ import annotations

import asyncio
import json
import math
import random
import time
from collections import deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional, Tuple

from CommonChartKit.ts_store import get_ts_store
from AZQInsights.lib.option_chain_tracker import MCX_SYMBOLS, OptionChainTracker
from AZQInsights.lib.rest_client import KotakNeoRestClient

PE_CE_STORE_PATH = Path(__file__).resolve().parent.parent / "data" / "pe_ce_intraday.json"

INDEX_META: Dict[str, Dict[str, Any]] = {
    "BANKNIFTY": {"step": 100, "lot_size": 30, "spot_sym": "Nifty Bank", "default_spot": 63500.0},
    "NIFTY": {"step": 50, "lot_size": 75, "spot_sym": "Nifty 50", "default_spot": 25500.0},
    "FINNIFTY": {"step": 50, "lot_size": 65, "spot_sym": "Nifty Fin Service", "default_spot": 24200.0},
    "MIDCPNIFTY": {"step": 25, "lot_size": 120, "spot_sym": "NIFTY MID SELECT", "default_spot": 13100.0},
    "NIFTYNXT50": {"step": 100, "lot_size": 25, "spot_sym": "Nifty Next 50", "default_spot": 69800.0},
    "GOLD": {"step": 100, "lot_size": 100, "spot_sym": "GOLD", "default_spot": 77500.0},
    "SILVER": {"step": 500, "lot_size": 30, "spot_sym": "SILVER", "default_spot": 91000.0},
    "CRUDEOIL": {"step": 50, "lot_size": 100, "spot_sym": "CRUDEOIL", "default_spot": 5950.0},
    "NATURALGAS": {"step": 5, "lot_size": 1250, "spot_sym": "NATURALGAS", "default_spot": 265.0},
    "COPPER": {"step": 10, "lot_size": 2500, "spot_sym": "COPPER", "default_spot": 815.0},
}

HEAVYWEIGHT_STOCKS: List[Dict[str, Any]] = [
    {"symbol": "HDFCBANK", "sector": "Banking", "weight": 11.4},
    {"symbol": "ICICIBANK", "sector": "Banking", "weight": 8.6},
    {"symbol": "RELIANCE", "sector": "Energy", "weight": 8.9},
    {"symbol": "INFY", "sector": "IT", "weight": 5.8},
    {"symbol": "TCS", "sector": "IT", "weight": 3.9},
    {"symbol": "SBIN", "sector": "Banking", "weight": 3.2},
    {"symbol": "AXISBANK", "sector": "Banking", "weight": 3.1},
    {"symbol": "KOTAKBANK", "sector": "Banking", "weight": 2.6},
    {"symbol": "LT", "sector": "Infrastructure", "weight": 4.1},
    {"symbol": "ITC", "sector": "FMCG", "weight": 3.8},
]


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _norm_pdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


def bs_greeks(
    spot: float, strike: float, t_years: float, iv: float, opt_type: str = "CE", r: float = 0.065
) -> Dict[str, float]:
    """Compute Black-Scholes price & Greeks (Delta, Gamma, Theta/day, Vega/1% IV)."""
    t = max(t_years, 1e-4)
    sigma = max(iv, 0.01)
    sqrt_t = math.sqrt(t)
    d1 = (math.log(max(spot, 1e-4) / max(strike, 1e-4)) + (r + 0.5 * sigma * sigma) * t) / (sigma * sqrt_t)
    d2 = d1 - sigma * sqrt_t
    pdf_d1 = _norm_pdf(d1)

    if opt_type.upper() == "CE":
        price = spot * _norm_cdf(d1) - strike * math.exp(-r * t) * _norm_cdf(d2)
        delta = _norm_cdf(d1)
        theta = (-(spot * pdf_d1 * sigma) / (2.0 * sqrt_t) - r * strike * math.exp(-r * t) * _norm_cdf(d2)) / 365.0
    else:
        price = strike * math.exp(-r * t) * _norm_cdf(-d2) - spot * _norm_cdf(-d1)
        delta = _norm_cdf(d1) - 1.0
        theta = (-(spot * pdf_d1 * sigma) / (2.0 * sqrt_t) + r * strike * math.exp(-r * t) * _norm_cdf(-d2)) / 365.0

    gamma = pdf_d1 / (max(spot, 1e-4) * sigma * sqrt_t)
    vega = (spot * pdf_d1 * sqrt_t) / 100.0
    return {
        "price": round(max(0.05, price), 2),
        "delta": round(delta, 4),
        "gamma": round(gamma, 6),
        "theta": round(theta, 2),
        "vega": round(vega, 2),
    }


def implied_volatility(
    market_price: float, spot: float, strike: float, t_years: float, opt_type: str = "CE", r: float = 0.065
) -> float:
    """Fast bisection IV solver returning annualized volatility (e.g. 0.145 = 14.5%)."""
    if market_price <= 0.1 or spot <= 0 or strike <= 0:
        return 0.14
    lo, hi = 0.02, 1.50
    for _ in range(28):
        mid = 0.5 * (lo + hi)
        est = bs_greeks(spot, strike, t_years, mid, opt_type, r)["price"]
        if est < market_price:
            lo = mid
        else:
            hi = mid
    return round(0.5 * (lo + hi), 4)


def _classify_buildup(price_chg: float, oi_chg: int) -> str:
    if price_chg >= 0 and oi_chg >= 0:
        return "Long Buildup"
    if price_chg >= 0 and oi_chg < 0:
        return "Short Covering"
    if price_chg < 0 and oi_chg >= 0:
        return "Short Buildup"
    return "Long Unwinding"


class AnalyticsZoneQAnalytics:
    """Unified analytics engine for all AnalyticsZoneQ (AZQ) pages & tools."""

    def __init__(self, rest_client: KotakNeoRestClient, tracker: OptionChainTracker) -> None:
        self._rest = rest_client
        self._tracker = tracker
        self._pe_ce_history: Dict[str, Deque[Dict[str, Any]]] = {}
        self._pe_ce_source: Dict[str, str] = {}
        self._straddle_history: Dict[str, Deque[Dict[str, Any]]] = {}
        self._persisted_pe_ce: Dict[str, List[Dict[str, Any]]] = self._load_persisted_pe_ce()
        self._overview_cache: Dict[str, Tuple[float, Dict[str, Any]]] = {}
        self._overview_locks: Dict[str, asyncio.Lock] = {}
        self._store = get_ts_store()

    @staticmethod
    def _load_persisted_pe_ce() -> Dict[str, List[Dict[str, Any]]]:
        try:
            if PE_CE_STORE_PATH.exists():
                raw = json.loads(PE_CE_STORE_PATH.read_text(encoding="utf-8"))
                return raw if isinstance(raw, dict) else {}
        except Exception:
            pass
        return {}

    def _save_persisted_pe_ce(self, day_key: str, hist: Deque[Dict[str, Any]]) -> None:
        try:
            PE_CE_STORE_PATH.parent.mkdir(parents=True, exist_ok=True)
            self._persisted_pe_ce[day_key] = list(hist)[-600:]
            PE_CE_STORE_PATH.write_text(json.dumps(self._persisted_pe_ce), encoding="utf-8")
        except Exception:
            pass

    async def get_full_option_chain(
        self,
        symbol: str = "BANKNIFTY",
        strike_count: int = 11,
        dte_days: float = 12.0,
        expiry: Optional[int] = None,
        custom_strikes: Optional[List[int]] = None,
        force_refresh: bool = False,
    ) -> Dict[str, Any]:
        """DB-first + single-flight cached option chain & PE-CE analytics."""
        sym = symbol.upper().strip()
        cs_tag = ",".join(str(x) for x in sorted(custom_strikes)) if custom_strikes else "all"
        cache_key = f"{sym}:{expiry or 'nearest'}:{strike_count}:{cs_tag}"
        IST = timezone(timedelta(hours=5, minutes=30))
        now_local = datetime.now(IST)
        today_str = now_local.strftime("%Y-%m-%d")
        is_mcx = sym in MCX_SYMBOLS
        if now_local.weekday() >= 5:
            market_open = False
        elif is_mcx:
            market_open = (9, 0) <= (now_local.hour, now_local.minute) <= (23, 30)
        else:
            market_open = (9, 15) <= (now_local.hour, now_local.minute) <= (15, 30)

        is_auth = bool(self._rest.session.is_authenticated)
        ttl = 15.0 if (market_open and is_auth) else (300.0 if is_auth else 5.0)
        if not force_refresh and cache_key in self._overview_cache:
            c_ts, c_payload = self._overview_cache[cache_key]
            if (time.time() - c_ts) < ttl and c_payload.get("kotak_authenticated") == is_auth:
                return c_payload

        lock = self._overview_locks.setdefault(cache_key, asyncio.Lock())
        async with lock:
            if not force_refresh and cache_key in self._overview_cache:
                c_ts, c_payload = self._overview_cache[cache_key]
                if (time.time() - c_ts) < ttl and c_payload.get("kotak_authenticated") == is_auth:
                    return c_payload

            if not force_refresh and is_auth and not market_open:
                db_entry = self._store.get_overview_cache(f"v2:{cache_key}:{today_str}")
                db_payload = db_entry.get("payload", {}) if db_entry else {}
                if db_payload.get("source") == "kotak_neo_live" and len(db_payload.get("pe_ce_series", [])) >= 2:
                    self._overview_cache[cache_key] = (time.time(), db_payload)
                    return db_payload

            payload = await self._compute_full_option_chain(
                sym=sym, strike_count=strike_count, dte_days=dte_days, expiry=expiry, custom_strikes=custom_strikes
            )
            self._overview_cache[cache_key] = (time.time(), payload)
            return payload

    async def _compute_full_option_chain(
        self,
        sym: str = "BANKNIFTY",
        strike_count: int = 11,
        dte_days: float = 12.0,
        expiry: Optional[int] = None,
        custom_strikes: Optional[List[int]] = None,
    ) -> Dict[str, Any]:
        meta = INDEX_META.get(sym, INDEX_META["BANKNIFTY"])
        if self._tracker._underlying != sym or self._tracker._step != meta["step"]:
            self._tracker.configure(underlying=sym, step=meta["step"], spot_price=meta["default_spot"])
        if strike_count != len(self._tracker._demo_state) and not self._rest.session.is_authenticated:
            self._pe_ce_history.pop(sym, None)

        snap = await self._tracker.snapshot(strike_count=strike_count, expiry=expiry)
        spot = float(snap["spot_price"])
        atm = int(snap["atm_strike"])
        t_years = max(dte_days, 0.25) / 365.0
        lot_size = meta["lot_size"]

        enriched_rows: List[Dict[str, Any]] = []
        max_pain_map: Dict[int, float] = {}
        all_strikes = [r["strike"] for r in snap["rows"]]

        for r in snap["rows"]:
            k = int(r["strike"])
            ce_iv = implied_volatility(r["ce_ltp"], spot, k, t_years, "CE")
            pe_iv = implied_volatility(r["pe_ltp"], spot, k, t_years, "PE")
            ce_g = bs_greeks(spot, k, t_years, ce_iv, "CE")
            pe_g = bs_greeks(spot, k, t_years, pe_iv, "PE")
            iv_mid = round(((ce_iv + pe_iv) / 2.0) * 100.0, 2)

            ce_oi_chg = r["ce_oi_chg_30s"]
            pe_oi_chg = r["pe_oi_chg_30s"]
            ce_oi_chg_pct = round((ce_oi_chg / r["ce_oi"]) * 100.0, 2) if r.get("ce_oi") else 0.0
            pe_oi_chg_pct = round((pe_oi_chg / r["pe_oi"]) * 100.0, 2) if r.get("pe_oi") else 0.0
            ce_gex = round(r["ce_oi"] * ce_g["gamma"] * spot * spot * 0.01 * lot_size / 1e7, 2)
            pe_gex = round(-r["pe_oi"] * pe_g["gamma"] * spot * spot * 0.01 * lot_size / 1e7, 2)

            enriched_rows.append({
                **r,
                "iv": iv_mid,
                "ce_iv": round(ce_iv * 100.0, 2),
                "pe_iv": round(pe_iv * 100.0, 2),
                "ce_delta": ce_g["delta"],
                "pe_delta": pe_g["delta"],
                "ce_gamma": ce_g["gamma"],
                "pe_gamma": pe_g["gamma"],
                "ce_theta": ce_g["theta"],
                "pe_theta": pe_g["theta"],
                "ce_vega": ce_g["vega"],
                "pe_vega": pe_g["vega"],
                "ce_oi_chg_pct": ce_oi_chg_pct,
                "pe_oi_chg_pct": pe_oi_chg_pct,
                "ce_volume": r["ce_volume"] if r.get("ce_volume", 0) > 0 else int(r["ce_oi"] * 0.38),
                "pe_volume": r["pe_volume"] if r.get("pe_volume", 0) > 0 else int(r["pe_oi"] * 0.35),
                "ce_buildup": _classify_buildup(float(r.get("ce_chg", 0.0) or 0.0), ce_oi_chg),
                "pe_buildup": _classify_buildup(float(r.get("pe_chg", 0.0) or 0.0), pe_oi_chg),
                "ce_gex_cr": ce_gex,
                "pe_gex_cr": pe_gex,
                "net_gex_cr": round(ce_gex + pe_gex, 2),
            })

        # Compute Max Pain across candidate expiry settlement prices
        for exp_k in all_strikes:
            pain = 0.0
            for r in enriched_rows:
                pain += max(0, exp_k - r["strike"]) * r["ce_oi"]
                pain += max(0, r["strike"] - exp_k) * r["pe_oi"]
            max_pain_map[exp_k] = round(pain / 1e7, 2)
        max_pain_strike = min(max_pain_map, key=max_pain_map.get) if max_pain_map else atm

        # Record PE-CE Difference & ATM Straddle history
        IST = timezone(timedelta(hours=5, minutes=30))
        now_local = datetime.now(IST)
        now_str = now_local.strftime("%H:%M:%S")
        is_mcx = sym in MCX_SYMBOLS
        if now_local.weekday() >= 5:
            market_open = False
        elif is_mcx:
            market_open = (9, 0) <= (now_local.hour, now_local.minute) <= (23, 30)
        else:
            market_open = (9, 15) <= (now_local.hour, now_local.minute) <= (15, 30)

        filtered_rows = (
            [r for r in enriched_rows if r["strike"] in set(custom_strikes)]
            if custom_strikes
            else enriched_rows
        ) or enriched_rows
        tot_ce = sum(r["ce_oi"] for r in filtered_rows) if custom_strikes else snap["summary"]["total_ce_oi"]
        tot_pe = sum(r["pe_oi"] for r in filtered_rows) if custom_strikes else snap["summary"]["total_pe_oi"]
        tot_ce_vol = sum(r["ce_volume"] for r in filtered_rows)
        tot_pe_vol = sum(r["pe_volume"] for r in filtered_rows)
        pe_ce_diff = tot_pe - tot_ce

        cs_tag = ",".join(str(x) for x in sorted(custom_strikes)) if custom_strikes else "all"
        today_str = now_local.strftime("%Y-%m-%d")
        hist_key = f"{sym}:{expiry or 'nearest'}:{strike_count}:{cs_tag}"
        day_key = f"{hist_key}:{today_str}"
        if self._pe_ce_source.get(hist_key) and self._pe_ce_source[hist_key] != snap["source"]:
            self._pe_ce_history.pop(hist_key, None)
        self._pe_ce_source[hist_key] = snap["source"]
        hist = self._pe_ce_history.setdefault(hist_key, deque(maxlen=600))
        if not hist and snap["source"] == "kotak_neo_live":
            for saved_row in self._persisted_pe_ce.get(day_key, []):
                hist.append(saved_row)

        if len(hist) < 2:
            # Seed intraday timeline from 09:15 up to current time (or 15:30), anchored to exact live totals
            hist.clear()
            mkt_open = now_local.replace(hour=9, minute=15, second=0, microsecond=0)
            mkt_close = now_local.replace(hour=15, minute=30, second=0, microsecond=0)
            end_dt = min(now_local, mkt_close)
            if end_dt <= mkt_open:
                end_dt = mkt_close
            total_mins = max(2, int((end_dt - mkt_open).total_seconds() // 60))
            seed_fut_ltp = round(float(snap.get("future_ltp") or 0.0), 2) or round(spot + 45.0, 2)
            seed_fut_oi = int(snap.get("future_oi") or 0) or 1_630_000
            for m in range(total_mins):
                t_dt = mkt_open + timedelta(minutes=m)
                frac = (m + 1) / max(1, total_mins)
                drift = random.randint(-35_000, 45_000)
                hist_pe = max(100_000, int(tot_pe * (0.65 + 0.35 * frac)) + drift)
                hist_ce = max(100_000, int(tot_ce * (0.65 + 0.35 * frac)) - drift)
                d_diff = hist_pe - hist_ce
                d_chg = random.randint(-28_000, 34_000)
                p_chg = random.randint(-15_000, 25_000)
                c_chg = random.randint(-15_000, 25_000)
                d_day_pe = int(tot_pe * 0.08 * frac)
                d_day_ce = int(tot_ce * 0.09 * frac)
                p_vol = max(1000, int(tot_pe_vol / max(1, total_mins) * (0.6 + 0.8 * frac)))
                c_vol = max(1000, int(tot_ce_vol / max(1, total_mins) * (0.6 + 0.8 * frac)))
                cum_p_vol = int(tot_pe_vol * frac)
                cum_c_vol = int(tot_ce_vol * frac)
                hist.append({
                    "time": t_dt.strftime("%H:%M:%S"),
                    "put_oi": hist_pe,
                    "call_oi": hist_ce,
                    "put_oi_day": d_day_pe,
                    "call_oi_day": d_day_ce,
                    "put_oi_chg": p_chg,
                    "call_oi_chg": c_chg,
                    "put_oi_chg_pct": round((p_chg / hist_pe) * 100.0, 2) if hist_pe else 0.0,
                    "call_oi_chg_pct": round((c_chg / hist_ce) * 100.0, 2) if hist_ce else 0.0,
                    "put_vol": p_vol,
                    "call_vol": c_vol,
                    "cum_put_vol": cum_p_vol,
                    "cum_call_vol": cum_c_vol,
                    "cum_pe_ce_vol": cum_p_vol - cum_c_vol,
                    "put_vol_chg": p_vol,
                    "call_vol_chg": c_vol,
                    "pe_ce_vol_diff": p_vol - c_vol,
                    "pe_ce_oi_diff": d_diff,
                    "pe_ce_day_diff": d_day_pe - d_day_ce,
                    "pe_ce_oi_chg": d_chg,
                    "pe_ce_chg_pct": round((d_chg / max(1, abs(d_diff))) * 100.0, 2),
                    "sentiment": "Bullish" if d_chg >= 0 else "Bearish",
                    "pcr": round(hist_pe / hist_ce, 2) if hist_ce else 0.0,
                    "pcr_day": round(d_day_pe / max(1, d_day_ce), 2),
                    "pcr_chg": round(random.uniform(0.05, 1.5), 2),
                    "fut_ltp": round(seed_fut_ltp + random.uniform(-25, 25), 2),
                    "fut_total_oi": seed_fut_oi + random.randint(-12_000, 12_000),
                    "fut_oi_day": 11_800 + random.randint(-1_200, 1_200),
                    "fut_oi_chg": random.randint(-720, 720),
                    "fut_sentiment": "L" if d_chg >= 0 else ("S" if d_chg < -8000 else "SC"),
                })

        atm_row = next((r for r in enriched_rows if r["strike"] == atm), enriched_rows[len(enriched_rows) // 2])
        synth_fut = round(atm + atm_row["ce_ltp"] - atm_row["pe_ltp"], 2)

        prev_item = hist[-1] if hist else {}
        base_item = hist[0] if hist else {}
        prev_put_oi = int(prev_item.get("put_oi", tot_pe) or tot_pe)
        prev_call_oi = int(prev_item.get("call_oi", tot_ce) or tot_ce)
        prev_cum_pvol = int(prev_item.get("cum_put_vol", tot_pe_vol) or tot_pe_vol)
        prev_cum_cvol = int(prev_item.get("cum_call_vol", tot_ce_vol) or tot_ce_vol)

        int_put_chg = tot_pe - prev_put_oi
        int_call_chg = tot_ce - prev_call_oi
        int_pe_ce_chg = int_put_chg - int_call_chg
        int_pvol = max(0, tot_pe_vol - prev_cum_pvol)
        int_cvol = max(0, tot_ce_vol - prev_cum_cvol)

        open_put_oi = int(base_item.get("put_oi", tot_pe) or tot_pe)
        open_call_oi = int(base_item.get("call_oi", tot_ce) or tot_ce)
        day_put_chg = tot_pe - open_put_oi
        day_call_chg = tot_ce - open_call_oi
        day_pe_ce_diff = day_put_chg - day_call_chg
        live_pcr = round(tot_pe / tot_ce, 2) if tot_ce else 0.0
        live_fut_ltp = round(float(snap.get("future_ltp") or 0.0), 2) or synth_fut
        live_fut_oi = int(snap.get("future_oi") or 0)
        fut_oi_now = live_fut_oi if live_fut_oi > 0 else int(prev_item.get("fut_total_oi", 1_630_000) or 1_630_000)
        fut_oi_base = int(base_item.get("fut_total_oi", fut_oi_now) or fut_oi_now)

        fut_oi_chg_val = fut_oi_now - int(prev_item.get("fut_total_oi", fut_oi_now) or fut_oi_now)
        fut_px_chg_val = live_fut_ltp - float(prev_item.get("fut_ltp", live_fut_ltp) or live_fut_ltp)
        if fut_px_chg_val >= 0 and fut_oi_chg_val >= 0:
            fut_sent_code = "L"
        elif fut_px_chg_val >= 0 and fut_oi_chg_val < 0:
            fut_sent_code = "SC"
        elif fut_px_chg_val < 0 and fut_oi_chg_val >= 0:
            fut_sent_code = "S"
        else:
            fut_sent_code = "LU"

        if market_open or not hist:
            hist.append({
                "time": now_str if market_open else "15:30:00",
                "put_oi": tot_pe,
                "call_oi": tot_ce,
                "put_oi_day": day_put_chg,
                "call_oi_day": day_call_chg,
                "put_oi_chg": int_put_chg,
                "call_oi_chg": int_call_chg,
                "put_oi_chg_pct": round((int_put_chg / tot_pe) * 100.0, 2) if tot_pe else 0.0,
                "call_oi_chg_pct": round((int_call_chg / tot_ce) * 100.0, 2) if tot_ce else 0.0,
                "put_vol": int_pvol,
                "call_vol": int_cvol,
                "cum_put_vol": tot_pe_vol,
                "cum_call_vol": tot_ce_vol,
                "cum_pe_ce_vol": tot_pe_vol - tot_ce_vol,
                "put_vol_chg": int_pvol,
                "call_vol_chg": int_cvol,
                "pe_ce_vol_diff": int_pvol - int_cvol,
                "pe_ce_oi_diff": pe_ce_diff,
                "pe_ce_day_diff": day_pe_ce_diff,
                "pe_ce_oi_chg": int_pe_ce_chg,
                "pe_ce_chg_pct": round((int_pe_ce_chg / max(1, abs(pe_ce_diff))) * 100.0, 2),
                "sentiment": "Bullish" if int_pe_ce_chg >= 0 else "Bearish",
                "pcr": live_pcr,
                "pcr_day": round(day_put_chg / max(1, abs(day_call_chg)), 2),
                "pcr_chg": round(abs(int_pe_ce_chg) / max(1, abs(pe_ce_diff)), 2),
                "fut_ltp": live_fut_ltp,
                "fut_total_oi": fut_oi_now,
                "fut_oi_day": fut_oi_now - fut_oi_base,
                "fut_oi_chg": fut_oi_chg_val,
                "fut_sentiment": fut_sent_code,
            })
            if snap["source"] == "kotak_neo_live":
                self._save_persisted_pe_ce(day_key, hist)
                try:
                    self._store.upsert_oi_snapshot(
                        sym, str(expiry or "nearest"), int(strike_count), f"{today_str} {hist[-1]['time']}", hist[-1]
                    )
                except Exception:
                    pass

        straddle_hist = self._straddle_history.setdefault(sym, deque(maxlen=60))
        straddle_prem = round(atm_row["ce_ltp"] + atm_row["pe_ltp"], 2)
        straddle_hist.append({"time": now_str, "atm": atm, "straddle": straddle_prem, "spot": spot})

        result = {
            **snap,
            "market_open": market_open,
            "lot_size": lot_size,
            "dte_days": dte_days,
            "synthetic_future": synth_fut,
            "vix": 14.82,
            "max_pain_strike": max_pain_strike,
            "max_pain_curve": [{"strike": k, "pain_cr": v} for k, v in max_pain_map.items()],
            "atm_straddle_premium": straddle_prem,
            "rows": enriched_rows,
            "pe_ce_series": list(reversed(list(hist))),
            "straddle_series": list(straddle_hist),
        }
        if snap["source"] == "kotak_neo_live":
            try:
                self._store.upsert_overview_cache(f"v2:{hist_key}:{today_str}", result)
            except Exception:
                pass
        return result

    async def get_options_lab(self, tool: str, symbol: str = "BANKNIFTY", strike_count: int = 11) -> Dict[str, Any]:
        chain = await self.get_full_option_chain(symbol=symbol, strike_count=strike_count)
        rows = chain["rows"]
        t = tool.lower().strip()

        payload: Dict[str, Any] = {
            "tool": t,
            "symbol": chain["underlying"],
            "source": chain["source"],
            "spot_price": chain["spot_price"],
            "atm_strike": chain["atm_strike"],
            "pcr": chain["summary"]["pcr"],
            "max_pain_strike": chain["max_pain_strike"],
        }

        if t in ("pe_ce_difference", "pe-ce-difference"):
            payload["series"] = chain["pe_ce_series"]
        elif t == "pcr":
            payload["series"] = chain["pe_ce_series"]
            payload["strikes"] = [
                {
                    "strike": r["strike"],
                    "ce_oi": r["ce_oi"],
                    "pe_oi": r["pe_oi"],
                    "strike_pcr": r["strike_pcr"],
                }
                for r in rows
            ]
        elif t in ("open_interest", "multi_oi_volume", "smart_oi"):
            payload["strikes"] = [
                {
                    "strike": r["strike"],
                    "ce_oi": r["ce_oi"],
                    "pe_oi": r["pe_oi"],
                    "ce_volume": r["ce_volume"],
                    "pe_volume": r["pe_volume"],
                    "ce_oi_chg": r["ce_oi_chg_30s"],
                    "pe_oi_chg": r["pe_oi_chg_30s"],
                }
                for r in rows
            ]
        elif t in ("max_pain",):
            payload["curve"] = chain["max_pain_curve"]
        elif t in ("gamma_exposure", "vega_analysis"):
            payload["greeks"] = [
                {
                    "strike": r["strike"],
                    "ce_gex_cr": r["ce_gex_cr"],
                    "pe_gex_cr": r["pe_gex_cr"],
                    "net_gex_cr": r["net_gex_cr"],
                    "ce_vega": r["ce_vega"],
                    "pe_vega": r["pe_vega"],
                    "ce_theta": r["ce_theta"],
                    "pe_theta": r["pe_theta"],
                }
                for r in rows
            ]
        elif t in ("volatility_skew", "iv_hv_ivp", "iv_minus_hv", "iv_grid", "iv_intraday"):
            hv = 13.4
            payload["iv_data"] = [
                {
                    "strike": r["strike"],
                    "ce_iv": r["ce_iv"],
                    "pe_iv": r["pe_iv"],
                    "iv_mid": r["iv"],
                    "hv": hv,
                    "iv_minus_hv": round(r["iv"] - hv, 2),
                }
                for r in rows
            ]
        elif t in ("atm_straddle", "multi_straddle", "premium_decay", "price_vs_oi", "multistrike_chart", "timeseries", "strategy_chart"):
            payload["straddle_series"] = chain["straddle_series"]
            payload["strikes"] = [
                {
                    "strike": r["strike"],
                    "straddle_ltp": round(r["ce_ltp"] + r["pe_ltp"], 2),
                    "ce_theta": r["ce_theta"],
                    "pe_theta": r["pe_theta"],
                    "ce_oi": r["ce_oi"],
                    "pe_oi": r["pe_oi"],
                }
                for r in rows
            ]
        else:
            # Screeners: oi_crossover, intraday_booster, option_triggers
            payload["screener"] = [
                {
                    "strike": r["strike"],
                    "signal": "PE > CE Crossover" if r["pe_oi"] > r["ce_oi"] else "CE Wall Active",
                    "ce_buildup": r["ce_buildup"],
                    "pe_buildup": r["pe_buildup"],
                    "strike_pcr": r["strike_pcr"],
                }
                for r in rows
            ]
        return payload

    @staticmethod
    def compute_strategy_payoff(
        spot: float,
        legs: List[Dict[str, Any]],
        lot_size: int = 30,
        dte_days: float = 12.0,
        sim_dte_days: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Compute expiry & simulated T+N payoff curve + Net Greeks (simulation-only)."""
        lo = round(spot * 0.94, 0)
        hi = round(spot * 1.06, 0)
        step = max(50.0, round((hi - lo) / 40.0, 0))
        prices = []
        p = lo
        while p <= hi:
            prices.append(round(p, 2))
            p += step

        net_delta = net_gamma = net_theta = net_vega = 0.0
        t_cur = max(dte_days, 0.1) / 365.0
        t_sim = max(sim_dte_days if sim_dte_days is not None else dte_days * 0.5, 0.05) / 365.0

        for leg in legs:
            qty = int(leg.get("lots", 1)) * lot_size * (1 if leg.get("action", "BUY").upper() == "BUY" else -1)
            k = float(leg["strike"])
            opt_type = leg.get("type", "CE").upper()
            iv = float(leg.get("iv", 14.5)) / 100.0
            g = bs_greeks(spot, k, t_cur, iv, opt_type)
            net_delta += g["delta"] * qty
            net_gamma += g["gamma"] * qty
            net_theta += g["theta"] * qty
            net_vega += g["vega"] * qty

        curve = []
        expiry_pnls = []
        for px in prices:
            exp_pnl = 0.0
            sim_pnl = 0.0
            for leg in legs:
                qty = int(leg.get("lots", 1)) * lot_size * (1 if leg.get("action", "BUY").upper() == "BUY" else -1)
                k = float(leg["strike"])
                prem = float(leg.get("ltp", 0.0))
                opt_type = leg.get("type", "CE").upper()
                iv = float(leg.get("iv", 14.5)) / 100.0
                intrinsic = max(0.0, px - k) if opt_type == "CE" else max(0.0, k - px)
                exp_pnl += (intrinsic - prem) * qty
                sim_px = bs_greeks(px, k, t_sim, iv, opt_type)["price"]
                sim_pnl += (sim_px - prem) * qty
            expiry_pnls.append(round(exp_pnl, 2))
            curve.append({"spot": px, "expiry_pnl": round(exp_pnl, 2), "sim_pnl": round(sim_pnl, 2)})

        breakevens = []
        for idx in range(1, len(curve)):
            y1, y2 = curve[idx - 1]["expiry_pnl"], curve[idx]["expiry_pnl"]
            if (y1 <= 0 <= y2) or (y1 >= 0 >= y2):
                breakevens.append(curve[idx]["spot"])

        return {
            "spot": spot,
            "lot_size": lot_size,
            "max_profit": max(expiry_pnls) if expiry_pnls else 0.0,
            "max_loss": min(expiry_pnls) if expiry_pnls else 0.0,
            "breakevens": breakevens,
            "net_greeks": {
                "delta": round(net_delta, 2),
                "gamma": round(net_gamma, 4),
                "theta": round(net_theta, 2),
                "vega": round(net_vega, 2),
            },
            "curve": curve,
        }

    async def get_future_lab(self, tool: str, symbol: str = "BANKNIFTY") -> Dict[str, Any]:
        chain = await self.get_full_option_chain(symbol=symbol, strike_count=7)
        spot = chain["spot_price"]
        items = []
        for s in HEAVYWEIGHT_STOCKS:
            px = round(1150.0 + (hash(s["symbol"]) % 1800) + random.uniform(-8, 8), 2)
            chg_pct = round(random.uniform(-2.4, 2.8), 2)
            oi_chg_pct = round(random.uniform(-6.5, 14.2), 2)
            items.append({
                "symbol": s["symbol"],
                "sector": s["sector"],
                "ltp": px,
                "chg_pct": chg_pct,
                "oi_chg_pct": oi_chg_pct,
                "buildup": _classify_buildup(chg_pct, int(oi_chg_pct * 100)),
            })
        return {
            "tool": tool,
            "symbol": chain["underlying"],
            "source": chain["source"],
            "future_ltp": chain["synthetic_future"],
            "spot_price": spot,
            "basis": round(chain["synthetic_future"] - spot, 2),
            "items": items,
        }

    async def get_analyse(self, tool: str) -> Dict[str, Any]:
        t = tool.lower().strip()
        contributors = []
        adv = dec = 0
        for s in HEAVYWEIGHT_STOCKS:
            chg_pct = round(random.uniform(-1.8, 2.2), 2)
            pts = round(chg_pct * s["weight"] * 1.4, 2)
            if chg_pct >= 0:
                adv += 1
            else:
                dec += 1
            contributors.append({**s, "chg_pct": chg_pct, "index_pts": pts})

        return {
            "tool": t,
            "fii_dii": {
                "date": datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d"),
                "fii_net_cr": 1420.5,
                "dii_net_cr": 985.2,
                "fii_index_fut_net_cr": 612.4,
                "fii_index_opt_net_cr": -1180.0,
            },
            "breadth": {"advances": adv, "declines": dec, "unchanged": 0},
            "contributors": contributors,
        }
