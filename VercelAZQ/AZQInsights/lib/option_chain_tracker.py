"""
Live CE/PE Open Interest (OI) & Rolling 10s / 15s / 30s Change Tracker.

- When KotakNeoRestClient is authenticated (KOTAK_CONSUMER_KEY + TOTP + MPIN),
  fetches live option quotes from Kotak Neo Trade API v2:
    GET /script-details/1.0/quotes/neosymbol/{exchange_segment}|{symbol}/all
- When unauthenticated, runs an explicitly labeled `simulated_demo` feed so
  the UI and rolling 10s/15s/30s delta engine can be previewed and tested
  without faking live broker connectivity.
"""

from __future__ import annotations

import csv
import io
import random
import time
from collections import deque
from dataclasses import dataclass
from typing import Any, Deque, Dict, List, Optional, Tuple

import httpx

from AZQInsights.lib.rest_client import KotakNeoRestClient

NSE_INDEX_TOKENS: Dict[str, str] = {
    "BANKNIFTY": "26009",
    "NIFTY": "26000",
    "FINNIFTY": "26037",
    "MIDCPNIFTY": "26074",
    "NIFTYNXT50": "26013",
}

NSE_INDEX_NAMES: Dict[str, str] = {
    "BANKNIFTY": "Nifty Bank",
    "NIFTY": "Nifty 50",
    "FINNIFTY": "Nifty Fin Service",
    "MIDCPNIFTY": "NIFTY MID SELECT",
    "NIFTYNXT50": "Nifty Next 50",
}

_FAILED_INDEX_COOLDOWN: Dict[str, float] = {}


async def fetch_kotak_index_quote(rest: KotakNeoRestClient, underlying: str, caller: str = "option_chain_ui") -> Any:
    """
    Fetch NSE index quote via numeric pSymbol token first (avoids 400 Bad Request on spaces),
    with a 120s cooldown on failed queries so the broker API is never spammed.
    """
    sym = underlying.upper().strip()
    now = time.time()
    candidates: List[str] = []
    if sym in NSE_INDEX_TOKENS:
        candidates.append(NSE_INDEX_TOKENS[sym])
    if sym in NSE_INDEX_NAMES:
        candidates.append(NSE_INDEX_NAMES[sym])
    if not candidates:
        candidates.append(sym)

    for q_sym in candidates:
        cooldown_until = _FAILED_INDEX_COOLDOWN.get(f"{sym}:{q_sym}", 0.0)
        if now < cooldown_until:
            continue
        try:
            resp = await rest.get_quotes("nse_cm", q_sym, caller=caller)
            if isinstance(resp, list) and resp and float(resp[0].get("ltp", 0) or 0) > 0:
                return resp
            if isinstance(resp, dict) and resp.get("data"):
                return resp
        except Exception:
            _FAILED_INDEX_COOLDOWN[f"{sym}:{q_sym}"] = now + 120.0
    return []


@dataclass
class OISnapshotPoint:
    ts: float
    ce_oi: int
    pe_oi: int
    ce_ltp: float
    pe_ltp: float


MCX_SYMBOLS = {
    "GOLD": {"step": 100, "default_spot": 77500.0},
    "SILVER": {"step": 500, "default_spot": 91000.0},
    "CRUDEOIL": {"step": 50, "default_spot": 5950.0},
    "NATURALGAS": {"step": 5, "default_spot": 265.0},
    "COPPER": {"step": 10, "default_spot": 815.0},
}


@dataclass
class StrikeConfig:
    strike: int
    ce_symbol: str
    pe_symbol: str
    exchange_segment: str = "nse_fo"


class OptionChainTracker:
    """Tracks CE/PE OI and computes rolling 10s, 15s, and 30s OI changes."""

    def __init__(self, rest_client: KotakNeoRestClient) -> None:
        self._rest = rest_client
        self._underlying: str = "NIFTY"
        self._spot_price: float = 24650.0
        self._step: int = 50
        self._history: Dict[int, Deque[OISnapshotPoint]] = {}
        self._demo_state: Dict[int, Tuple[int, int, float, float]] = {}
        self._custom_strikes: Optional[List[StrikeConfig]] = None
        self._fo_cache: Dict[str, List[Dict[str, str]]] = {}
        self._fo_cache_ts: float = 0.0
        self._mcx_cache: Dict[str, List[Dict[str, str]]] = {}
        self._mcx_cache_ts: float = 0.0
        self._selected_expiry: Optional[int] = None
        self._last_source: Optional[str] = None
        self._seed_demo_state()

    def _seed_demo_state(self) -> None:
        step = self._step or (100 if self._underlying == "BANKNIFTY" else 50)
        base_strike = round(self._spot_price / step) * step
        strikes = [base_strike + i * step for i in range(-4, 5)]
        self._demo_state.clear()
        for s in strikes:
            dist = abs(s - base_strike)
            ce_oi = max(800_000, int(4_800_000 - dist * 4200 + random.randint(-120_000, 120_000)))
            pe_oi = max(800_000, int(4_600_000 - dist * 3900 + random.randint(-120_000, 120_000)))
            ce_ltp = round(max(12.0, (self._spot_price - s) + 145.0 - dist * 0.18), 2)
            pe_ltp = round(max(12.0, (s - self._spot_price) + 140.0 - dist * 0.18), 2)
            self._demo_state[s] = (ce_oi, pe_oi, ce_ltp, pe_ltp)

    def configure(
        self,
        underlying: str = "NIFTY",
        strikes: Optional[List[Dict[str, Any]]] = None,
        step: Optional[int] = None,
        spot_price: Optional[float] = None,
    ) -> Dict[str, Any]:
        self._underlying = underlying.upper().strip() or "NIFTY"
        self._step = step if step is not None else (100 if self._underlying == "BANKNIFTY" else 50)
        default_spots = {
            "BANKNIFTY": 63580.0,
            "NIFTY": 25900.0,
            "FINNIFTY": 28900.0,
            "MIDCPNIFTY": 13200.0,
            "NIFTYNXT50": 71000.0,
            "GOLD": 77500.0,
            "SILVER": 91500.0,
            "CRUDEOIL": 6100.0,
            "NATURALGAS": 260.0,
            "COPPER": 820.0,
        }
        if spot_price is not None:
            self._spot_price = float(spot_price)
        else:
            self._spot_price = default_spots.get(self._underlying, 25900.0)
        if strikes:
            self._custom_strikes = [
                StrikeConfig(
                    strike=int(item["strike"]),
                    ce_symbol=str(item["ce_symbol"]),
                    pe_symbol=str(item["pe_symbol"]),
                    exchange_segment=str(item.get("exchange_segment", "nse_fo")),
                )
                for item in strikes
            ]
        else:
            self._custom_strikes = None
        self._history.clear()
        self._seed_demo_state()
        return {
            "underlying": self._underlying,
            "step": self._step,
            "spot_price": self._spot_price,
            "custom_strikes": len(self._custom_strikes) if self._custom_strikes else 0,
        }

    def _active_strikes(self, count: int = 9) -> List[StrikeConfig]:
        if self._custom_strikes:
            return self._custom_strikes
        keys = sorted(self._demo_state.keys())
        if len(keys) > count:
            mid = len(keys) // 2
            half = count // 2
            keys = keys[max(0, mid - half) : max(0, mid - half) + count]
        return [
            StrikeConfig(
                strike=s,
                ce_symbol=f"{self._underlying}{s}CE",
                pe_symbol=f"{self._underlying}{s}PE",
                exchange_segment="nse_fo",
            )
            for s in keys
        ]

    @staticmethod
    def _extract_quote_oi_ltp(quote_resp: Any) -> Tuple[int, float]:
        oi, ltp, _, _, _ = OptionChainTracker._extract_quote_full(quote_resp)
        return oi, ltp

    @staticmethod
    def _extract_quote_full(quote_resp: Any) -> Tuple[int, float, float, float, int]:
        data = quote_resp.get("data", quote_resp) if isinstance(quote_resp, dict) else quote_resp
        if isinstance(data, list) and data:
            item = data[0]
        elif isinstance(data, dict):
            item = data
        else:
            item = {}
        raw_oi = int(float(item.get("open_int", item.get("oi", item.get("open_interest", 0))) or 0))
        raw_ltp = float(item.get("ltp", item.get("last_traded_price", 0.0)) or 0.0)
        chg = float(item.get("change", 0.0) or 0.0)
        chg_pct = float(item.get("per_change", 0.0) or 0.0)
        vol = int(float(item.get("last_volume", item.get("volume", 0)) or 0))
        oi = raw_oi if 0 <= raw_oi <= 5_000_000_000 else -1
        ltp = raw_ltp if 0.0 <= raw_ltp <= 1_000_000.0 else -1.0
        return oi, ltp, chg, chg_pct, max(0, vol)

    async def _ensure_fo_cache(self, symbol: Optional[str] = None) -> List[Dict[str, str]]:
        sym = (symbol or self._underlying).upper().strip()
        now = time.time()
        is_mcx = sym in MCX_SYMBOLS
        if is_mcx:
            if sym in self._mcx_cache and (now - self._mcx_cache_ts) < 3600:
                return self._mcx_cache[sym]
            if not self._rest.session.is_authenticated:
                return []
            master = await self._rest.get_scrip_master(caller="option_chain_ui")
            paths = master.get("data", {}).get("filesPaths", [])
            mcx_url = next((p for p in paths if p.endswith("mcx_fo.csv")), None)
            if not mcx_url:
                return []
            async with httpx.AsyncClient(timeout=25.0) as client:
                resp = await client.get(mcx_url)
                resp.raise_for_status()
            all_mcx = [
                r for r in csv.DictReader(io.StringIO(resp.text))
                if r.get("pSymbolName") in MCX_SYMBOLS
            ]
            rows = [r for r in all_mcx if r.get("pInstType") in ("OPTFUT", "OPTIDX")]
            self._mcx_cache.clear()
            for m_sym in MCX_SYMBOLS:
                self._mcx_cache[m_sym] = [r for r in rows if r.get("pSymbolName") == m_sym]
                futs = sorted(
                    [r for r in all_mcx if r.get("pSymbolName") == m_sym and r.get("pInstType") in ("FUTCOM", "FUTIDX")],
                    key=lambda x: int(x.get("pExpiryDate", 0) or 0),
                )
                if futs:
                    getattr(self, "_fut_cache", {})
                    if not hasattr(self, "_fut_cache"):
                        self._fut_cache: Dict[str, str] = {}
                    self._fut_cache[m_sym] = futs[0]["pSymbol"]
            self._mcx_cache_ts = now
            return self._mcx_cache.get(sym, [])

        if sym in self._fo_cache and (now - self._fo_cache_ts) < 3600:
            return self._fo_cache[sym]
        if not self._rest.session.is_authenticated:
            return []
        master = await self._rest.get_scrip_master(caller="option_chain_ui")
        paths = master.get("data", {}).get("filesPaths", [])
        nse_fo_url = next((p for p in paths if p.endswith("nse_fo.csv")), None)
        if not nse_fo_url:
            raise RuntimeError("nse_fo.csv not found in Kotak Neo scrip master")
        async with httpx.AsyncClient(timeout=25.0) as client:
            resp = await client.get(nse_fo_url)
            resp.raise_for_status()
        target_syms = ("BANKNIFTY", "NIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50")
        all_nse = [
            r for r in csv.DictReader(io.StringIO(resp.text))
            if r.get("pSymbolName") in target_syms
        ]
        rows = [r for r in all_nse if r.get("pInstType") == "OPTIDX"]
        self._fo_cache.clear()
        if not hasattr(self, "_fut_cache"):
            self._fut_cache = {}
        for t_sym in target_syms:
            self._fo_cache[t_sym] = [r for r in rows if r.get("pSymbolName") == t_sym]
            futs = sorted(
                [r for r in all_nse if r.get("pSymbolName") == t_sym and r.get("pInstType") == "FUTIDX"],
                key=lambda x: int(x.get("pExpiryDate", 0) or 0),
            )
            if futs:
                self._fut_cache[t_sym] = futs[0]["pSymbol"]
        self._fo_cache_ts = now
        return self._fo_cache.get(sym, [])

    async def get_expiries(self, symbol: Optional[str] = None) -> List[Dict[str, Any]]:
        """Return upcoming expiries for the symbol with human-readable labels."""
        from datetime import datetime, timezone

        sym = (symbol or self._underlying).upper().strip()
        fo_rows = await self._ensure_fo_cache(sym)
        if not fo_rows:
            from datetime import timedelta

            IST = timezone(timedelta(hours=5, minutes=30))
            today = datetime.now(IST).date()
            out_fb: List[Dict[str, Any]] = []
            for d in (5, 12, 19, 39, 68):
                exp_dt = today + timedelta(days=d)
                unix_ts = int(datetime(exp_dt.year, exp_dt.month, exp_dt.day, tzinfo=timezone.utc).timestamp())
                out_fb.append({"expiry": unix_ts, "label": f"{exp_dt.strftime('%d %b')} ({d}d)", "days": d})
            return out_fb
        exps = sorted({int(r["pExpiryDate"]) for r in fo_rows if r.get("pExpiryDate")})
        # Kotak Neo pExpiryDate is seconds since 1980-01-01 00:00:00 UTC (+315532800s offset from Unix epoch)
        KOTAK_1980_OFFSET = 315532800
        today = datetime.now(timezone.utc).date()
        out: List[Dict[str, Any]] = []
        for e in exps[:8]:
            unix_ts = e + KOTAK_1980_OFFSET if e < 1_700_000_000 else e
            exp_dt = datetime.fromtimestamp(unix_ts, tz=timezone.utc).date()
            days_left = max(0, (exp_dt - today).days)
            dt_str = exp_dt.strftime("%d %b")
            out.append({"expiry": e, "label": f"{dt_str} ({days_left}d)", "days": days_left})
        return out

    async def _resolve_live_strikes(self, strike_count: int, expiry: Optional[int] = None) -> List[StrikeConfig]:
        if self._custom_strikes:
            return self._custom_strikes
        is_mcx = self._underlying in MCX_SYMBOLS
        fo_rows = await self._ensure_fo_cache(self._underlying)
        if not fo_rows:
            return self._active_strikes(strike_count if strike_count > 0 else 21)

        seg = "mcx_fo" if is_mcx else "nse_fo"
        fut_sym = getattr(self, "_fut_cache", {}).get(self._underlying)
        if fut_sym and self._rest.session.is_authenticated:
            try:
                f_resp = await self._rest.get_quotes(seg, fut_sym, caller="option_chain_ui")
                f_oi, f_ltp = self._extract_quote_oi_ltp(f_resp)
                if f_ltp > 0:
                    self._spot_price = f_ltp
                    self._fut_ltp = f_ltp
                if f_oi >= 0:
                    self._fut_oi = f_oi
            except Exception:
                pass
        elif not is_mcx:
            spot_resp = await fetch_kotak_index_quote(self._rest, self._underlying, caller="option_chain_ui")
            _, spot_ltp = self._extract_quote_oi_ltp(spot_resp)
            if spot_ltp > 0:
                self._spot_price = spot_ltp

        step = self._step or (100 if self._underlying == "BANKNIFTY" else 50)
        atm = round(self._spot_price / step) * step

        expiries = sorted({int(r["pExpiryDate"]) for r in fo_rows if r.get("pExpiryDate")})
        chosen_exp = expiry if (expiry and expiry in expiries) else (self._selected_expiry if self._selected_expiry in expiries else expiries[0])

        exp_rows = [r for r in fo_rows if int(r.get("pExpiryDate", 0) or 0) == chosen_exp]
        raw_strikes = [float(r.get("dStrikePrice;", 0) or 0) for r in exp_rows if r.get("dStrikePrice;")]
        # nse_fo stores strikes * 100 (e.g. 2590000); mcx_fo stores actual strike (e.g. 77000) or * 100
        scale = 100.0 if (not is_mcx or (raw_strikes and max(raw_strikes) > 500_000)) else 1.0

        by_strike: Dict[int, Dict[str, Dict[str, str]]] = {}
        for r in exp_rows:
            strike_val = int(round(float(r.get("dStrikePrice;", 0) or 0) / scale))
            if strike_val > 0:
                by_strike.setdefault(strike_val, {})[r.get("pOptionType", "")] = r

        all_k = sorted(k for k, v in by_strike.items() if "CE" in v and "PE" in v)
        n_pick = 45 if strike_count <= 0 else strike_count
        target_strikes = sorted(all_k, key=lambda k: abs(k - atm))[:n_pick]
        target_strikes.sort()

        resolved: List[StrikeConfig] = []
        for s in target_strikes:
            pair = by_strike.get(s, {})
            ce = pair.get("CE")
            pe = pair.get("PE")
            if ce and pe:
                resolved.append(
                    StrikeConfig(
                        strike=s,
                        ce_symbol=ce["pSymbol"],
                        pe_symbol=pe["pSymbol"],
                        exchange_segment=seg,
                    )
                )
        return resolved or self._active_strikes(strike_count if strike_count > 0 else 21)

    @staticmethod
    def _delta_for_window(hist: Deque[OISnapshotPoint], now: float, window_sec: float) -> Tuple[int, int]:
        if len(hist) < 2:
            return 0, 0
        latest = hist[-1]
        target_ts = now - window_sec
        baseline = hist[0]
        for pt in hist:
            if pt.ts <= target_ts:
                baseline = pt
            else:
                break
        return latest.ce_oi - baseline.ce_oi, latest.pe_oi - baseline.pe_oi

    async def snapshot(self, strike_count: int = 9, expiry: Optional[int] = None) -> Dict[str, Any]:
        now = time.time()
        if expiry is not None and expiry != self._selected_expiry:
            self._selected_expiry = expiry
            self._history.clear()
        strikes = self._active_strikes(strike_count)
        use_live = self._rest.session.is_authenticated
        source = "kotak_neo_live" if use_live else "simulated_demo"
        live_error: Optional[str] = None

        rows: List[Dict[str, Any]] = []
        total_ce_oi = 0
        total_pe_oi = 0

        if use_live:
            try:
                if self._last_source and self._last_source != "kotak_neo_live":
                    self._history.clear()
                live_strikes = await self._resolve_live_strikes(strike_count, expiry=expiry)
                queries = []
                for sc in live_strikes:
                    queries.append(f"{sc.exchange_segment}|{sc.ce_symbol}")
                    queries.append(f"{sc.exchange_segment}|{sc.pe_symbol}")
                items: List[Dict[str, Any]] = []
                # Kotak Neo supports up to 50 instruments per quotes call; chunk safely at 40
                for start in range(0, len(queries), 40):
                    batch_resp = await self._rest.get_quotes_batch(queries[start : start + 40], caller="option_chain_ui")
                    chunk = batch_resp.get("data", batch_resp) if isinstance(batch_resp, dict) else batch_resp
                    if isinstance(chunk, list):
                        items.extend(chunk)
                by_token = {str(it.get("exchange_token", "")): it for it in items}

                for idx, sc in enumerate(live_strikes):
                    ce_item = by_token.get(sc.ce_symbol) or (items[idx * 2] if isinstance(items, list) and idx * 2 < len(items) else {})
                    pe_item = by_token.get(sc.pe_symbol) or (items[idx * 2 + 1] if isinstance(items, list) and idx * 2 + 1 < len(items) else {})
                    ce_oi, ce_ltp, ce_chg, ce_chg_pct, ce_vol = self._extract_quote_full(ce_item)
                    pe_oi, pe_ltp, pe_chg, pe_chg_pct, pe_vol = self._extract_quote_full(pe_item)
                    prev = self._history.get(sc.strike)
                    last_pt = prev[-1] if prev else None
                    if ce_oi < 0:
                        ce_oi = last_pt.ce_oi if last_pt else 0
                    if pe_oi < 0:
                        pe_oi = last_pt.pe_oi if last_pt else 0
                    if ce_ltp < 0:
                        ce_ltp = last_pt.ce_ltp if last_pt else 0.0
                    if pe_ltp < 0:
                        pe_ltp = last_pt.pe_ltp if last_pt else 0.0
                    rows.append(self._record_and_format(
                        sc.strike, ce_oi, pe_oi, ce_ltp, pe_ltp, now, sc,
                        ce_chg=ce_chg, ce_chg_pct=ce_chg_pct, pe_chg=pe_chg, pe_chg_pct=pe_chg_pct,
                        ce_vol=ce_vol, pe_vol=pe_vol,
                    ))
                    total_ce_oi += ce_oi
                    total_pe_oi += pe_oi
            except Exception as exc:
                live_error = str(exc)
                source = "simulated_demo_fallback"
                rows.clear()
                total_ce_oi = 0
                total_pe_oi = 0

        if not rows:
            # Simulated tick progression so 10s / 15s / 30s OI deltas update smoothly
            self._spot_price = round(self._spot_price + random.uniform(-6.5, 6.5), 2)
            for sc in strikes:
                ce_oi, pe_oi, ce_ltp, pe_ltp = self._demo_state.get(
                    sc.strike, (1_500_000, 1_500_000, 120.0, 120.0)
                )
                ce_oi = max(100_000, ce_oi + random.randint(-18_000, 26_000))
                pe_oi = max(100_000, pe_oi + random.randint(-16_000, 28_000))
                ce_ltp = round(max(1.5, ce_ltp + random.uniform(-3.2, 3.2)), 2)
                pe_ltp = round(max(1.5, pe_ltp + random.uniform(-3.2, 3.2)), 2)
                self._demo_state[sc.strike] = (ce_oi, pe_oi, ce_ltp, pe_ltp)
                rows.append(self._record_and_format(sc.strike, ce_oi, pe_oi, ce_ltp, pe_ltp, now, sc))
                total_ce_oi += ce_oi
                total_pe_oi += pe_oi

        atm_strike = min(rows, key=lambda r: abs(r["strike"] - self._spot_price))["strike"] if rows else 0
        self._last_source = source
        max_ce_row = max(rows, key=lambda r: r["ce_oi"]) if rows else None
        max_pe_row = max(rows, key=lambda r: r["pe_oi"]) if rows else None
        pcr = round(total_pe_oi / total_ce_oi, 3) if total_ce_oi > 0 else 0.0

        return {
            "timestamp": now,
            "underlying": self._underlying,
            "spot_price": self._spot_price,
            "future_ltp": getattr(self, "_fut_ltp", 0.0),
            "future_oi": getattr(self, "_fut_oi", 0),
            "atm_strike": atm_strike,
            "source": source,
            "kotak_authenticated": self._rest.session.is_authenticated,
            "live_error": live_error,
            "summary": {
                "total_ce_oi": total_ce_oi,
                "total_pe_oi": total_pe_oi,
                "pcr": pcr,
                "resistance_strike": max_ce_row["strike"] if max_ce_row else None,
                "support_strike": max_pe_row["strike"] if max_pe_row else None,
            },
            "rows": rows,
        }

    def _record_and_format(
        self,
        strike: int,
        ce_oi: int,
        pe_oi: int,
        ce_ltp: float,
        pe_ltp: float,
        now: float,
        sc: StrikeConfig,
        ce_chg: float = 0.0,
        ce_chg_pct: float = 0.0,
        pe_chg: float = 0.0,
        pe_chg_pct: float = 0.0,
        ce_vol: int = 0,
        pe_vol: int = 0,
    ) -> Dict[str, Any]:
        hist = self._history.setdefault(strike, deque(maxlen=120))
        hist.append(OISnapshotPoint(ts=now, ce_oi=ce_oi, pe_oi=pe_oi, ce_ltp=ce_ltp, pe_ltp=pe_ltp))

        # Prune points older than 60s to keep memory bounded
        while len(hist) > 2 and (now - hist[0].ts) > 60.0:
            hist.popleft()

        ce_10, pe_10 = self._delta_for_window(hist, now, 10.0)
        ce_15, pe_15 = self._delta_for_window(hist, now, 15.0)
        ce_30, pe_30 = self._delta_for_window(hist, now, 30.0)

        return {
            "strike": strike,
            "ce_symbol": sc.ce_symbol,
            "pe_symbol": sc.pe_symbol,
            "ce_oi": ce_oi,
            "ce_ltp": ce_ltp,
            "ce_chg": round(ce_chg, 2),
            "ce_chg_pct": round(ce_chg_pct, 2),
            "ce_volume": ce_vol,
            "ce_oi_chg_10s": ce_10,
            "ce_oi_chg_15s": ce_15,
            "ce_oi_chg_30s": ce_30,
            "pe_oi": pe_oi,
            "pe_ltp": pe_ltp,
            "pe_chg": round(pe_chg, 2),
            "pe_chg_pct": round(pe_chg_pct, 2),
            "pe_volume": pe_vol,
            "pe_oi_chg_10s": pe_10,
            "pe_oi_chg_15s": pe_15,
            "pe_oi_chg_30s": pe_30,
            "strike_pcr": round(pe_oi / ce_oi, 2) if ce_oi > 0 else 0.0,
        }

    @staticmethod
    def build_spreads(
        rows: List[Dict[str, Any]], atm_strike: int, range_pts: int = 300, lot_size: int = 30
    ) -> Dict[str, List[Dict[str, Any]]]:
        """Compute Bull/Bear Call and Put spreads within [ATM - range_pts, ATM + range_pts]."""
        in_range = sorted(
            [r for r in rows if abs(r["strike"] - atm_strike) <= range_pts],
            key=lambda r: r["strike"],
        )
        bull_call: List[Dict[str, Any]] = []
        bear_call: List[Dict[str, Any]] = []
        bull_put: List[Dict[str, Any]] = []
        bear_put: List[Dict[str, Any]] = []

        for i in range(len(in_range)):
            for j in range(i + 1, len(in_range)):
                low = in_range[i]
                high = in_range[j]
                width = high["strike"] - low["strike"]

                # Bull Call Spread: Buy Low CE, Sell High CE (Debit)
                bc_debit = round(low["ce_ltp"] - high["ce_ltp"], 2)
                bc_max_prof = round(max(0.0, width - bc_debit), 2)
                bull_call.append({
                    "buy_strike": low["strike"],
                    "sell_strike": high["strike"],
                    "width": width,
                    "net_premium": bc_debit,
                    "type": "DEBIT",
                    "max_profit": round(bc_max_prof * lot_size, 2),
                    "max_loss": round(max(0.0, bc_debit) * lot_size, 2),
                    "breakeven": round(low["strike"] + bc_debit, 2),
                    "rr": round(bc_max_prof / bc_debit, 2) if bc_debit > 0 else 0.0,
                })

                # Bear Call Spread: Sell Low CE, Buy High CE (Credit)
                brc_credit = round(low["ce_ltp"] - high["ce_ltp"], 2)
                brc_max_loss = round(max(0.0, width - brc_credit), 2)
                bear_call.append({
                    "sell_strike": low["strike"],
                    "buy_strike": high["strike"],
                    "width": width,
                    "net_premium": brc_credit,
                    "type": "CREDIT",
                    "max_profit": round(max(0.0, brc_credit) * lot_size, 2),
                    "max_loss": round(brc_max_loss * lot_size, 2),
                    "breakeven": round(low["strike"] + brc_credit, 2),
                    "rr": round(brc_credit / brc_max_loss, 2) if brc_max_loss > 0 else 0.0,
                })

                # Bull Put Spread: Sell High PE, Buy Low PE (Credit)
                bp_credit = round(high["pe_ltp"] - low["pe_ltp"], 2)
                bp_max_loss = round(max(0.0, width - bp_credit), 2)
                bull_put.append({
                    "sell_strike": high["strike"],
                    "buy_strike": low["strike"],
                    "width": width,
                    "net_premium": bp_credit,
                    "type": "CREDIT",
                    "max_profit": round(max(0.0, bp_credit) * lot_size, 2),
                    "max_loss": round(bp_max_loss * lot_size, 2),
                    "breakeven": round(high["strike"] - bp_credit, 2),
                    "rr": round(bp_credit / bp_max_loss, 2) if bp_max_loss > 0 else 0.0,
                })

                # Bear Put Spread: Buy High PE, Sell Low PE (Debit)
                brp_debit = round(high["pe_ltp"] - low["pe_ltp"], 2)
                brp_max_prof = round(max(0.0, width - brp_debit), 2)
                bear_put.append({
                    "buy_strike": high["strike"],
                    "sell_strike": low["strike"],
                    "width": width,
                    "net_premium": brp_debit,
                    "type": "DEBIT",
                    "max_profit": round(brp_max_prof * lot_size, 2),
                    "max_loss": round(max(0.0, brp_debit) * lot_size, 2),
                    "breakeven": round(high["strike"] - brp_debit, 2),
                    "rr": round(brp_max_prof / brp_debit, 2) if brp_debit > 0 else 0.0,
                })

        return {
            "bull_call": bull_call,
            "bear_call": bear_call,
            "bull_put": bull_put,
            "bear_put": bear_put,
        }
