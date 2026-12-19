"""
Smart, Idempotent Backup & Initial Load-Up Manager for CommonChartKit (AZQ & AZQScreener).
- Never duplicates rows (merges by Primary Key & newest `updated_at`).
- Never loses user profile/watchlist/drawing/indicator/screener/OHLCV data across restarts or resets.
- CLI:
    python -m CommonChartKit.backup_manager dump
    python -m CommonChartKit.backup_manager restore
"""

from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from CommonChartKit.ts_store import ROOT_DIR, TimeSeriesStore, get_ts_store

BACKUP_DIR = ROOT_DIR / "backups"
MANIFEST_PATH = BACKUP_DIR / "manifest.json"
OHLCV_DUMP_PATH = BACKUP_DIR / "ohlcv_bars.jsonl"
PROFILE_FILES: Dict[str, Path] = {
    "kite:watchlists": ROOT_DIR / "AZQScreener" / "data" / "watchlists.json",
    "kite:drawings": ROOT_DIR / "AZQScreener" / "data" / "drawings.json",
    "kite:indicators": ROOT_DIR / "AZQScreener" / "data" / "indicators.json",
    "kite:symbol_layouts": ROOT_DIR / "AZQScreener" / "data" / "symbol_layouts.json",
    "kite:chart_defaults": ROOT_DIR / "AZQScreener" / "data" / "chart_defaults.json",
    "kite:signal_history": ROOT_DIR / "AZQScreener" / "data" / "signal_history.json",
    "kite:screener_universe": ROOT_DIR / "AZQScreener" / "data" / "screener_universe.json",
    "azq:drawings": ROOT_DIR / "AZQInsights" / "data" / "drawings.json",
    "azq:indicators": ROOT_DIR / "AZQInsights" / "data" / "indicators.json",
    "azq:symbol_layouts": ROOT_DIR / "AZQInsights" / "data" / "symbol_layouts.json",
    "azq:chart_defaults": ROOT_DIR / "AZQInsights" / "data" / "chart_defaults.json",
}


def dump_all(store: TimeSeriesStore | None = None) -> Dict[str, Any]:
    """Incrementally & idempotently back up all DB bars and user profile/state files."""
    st = store or get_ts_store()
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Snapshot all JSON profile/watchlist/drawing/indicator/universe files into DB + backup dir
    backed_profiles = 0
    for key, fpath in PROFILE_FILES.items():
        app, state_key = key.split(":", 1)
        if fpath.exists():
            try:
                data = json.loads(fpath.read_text(encoding="utf-8"))
                mtime = fpath.stat().st_mtime
                st.upsert_user_state(app, state_key, data, updated_at=mtime)
                b_file = BACKUP_DIR / f"{app}_{state_key}.json"
                b_file.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
                backed_profiles += 1
            except Exception:
                pass

    # 2. Deduplicated OHLCV bars dump (merge existing dump + current DB by PK, keeping newest updated_at)
    merged: Dict[str, Dict[str, Any]] = {}
    if OHLCV_DUMP_PATH.exists():
        for line in OHLCV_DUMP_PATH.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
                pk = f"{rec['source']}|{rec['symbol']}|{rec['timeframe']}|{rec['ts']}"
                if pk not in merged or float(rec.get("updated_at", 0)) >= float(merged[pk].get("updated_at", 0)):
                    merged[pk] = rec
            except Exception:
                continue

    with st._lock:
        cur = st._conn.execute(
            "SELECT source, symbol, timeframe, ts, open, high, low, close, volume, updated_at FROM ohlcv_bars"
        )
        for r in cur.fetchall():
            rec = {
                "source": r[0], "symbol": r[1], "timeframe": r[2], "ts": r[3],
                "open": r[4], "high": r[5], "low": r[6], "close": r[7],
                "volume": r[8], "updated_at": r[9],
            }
            pk = f"{rec['source']}|{rec['symbol']}|{rec['timeframe']}|{rec['ts']}"
            if pk not in merged or float(rec["updated_at"]) >= float(merged[pk].get("updated_at", 0)):
                merged[pk] = rec

    sorted_recs = sorted(merged.values(), key=lambda x: (x["source"], x["symbol"], x["timeframe"], x["ts"]))
    OHLCV_DUMP_PATH.write_text(
        "".join(json.dumps(r) + "\n" for r in sorted_recs),
        encoding="utf-8",
    )

    manifest = {
        "last_dump_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "backend": st.active_backend,
        "ohlcv_bars_backed_up": len(sorted_recs),
        "profiles_backed_up": backed_profiles,
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def restore_if_empty_or_merge(store: TimeSeriesStore | None = None) -> Dict[str, Any]:
    """Initial load-up script: restores missing profile files & OHLCV bars from backups without duplicates."""
    st = store or get_ts_store()
    restored_profiles = 0
    restored_bars = 0

    for key, fpath in PROFILE_FILES.items():
        app, state_key = key.split(":", 1)
        b_file = BACKUP_DIR / f"{app}_{state_key}.json"
        if not fpath.exists() and b_file.exists():
            try:
                fpath.parent.mkdir(parents=True, exist_ok=True)
                data = json.loads(b_file.read_text(encoding="utf-8"))
                fpath.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
                st.upsert_user_state(app, state_key, data, updated_at=time.time())
                restored_profiles += 1
            except Exception:
                pass
        elif fpath.exists():
            try:
                data = json.loads(fpath.read_text(encoding="utf-8"))
                st.upsert_user_state(app, state_key, data, updated_at=fpath.stat().st_mtime)
            except Exception:
                pass

    if OHLCV_DUMP_PATH.exists():
        grouped: Dict[tuple, List[Dict[str, Any]]] = {}
        for line in OHLCV_DUMP_PATH.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
                k = (rec["source"], rec["symbol"], rec["timeframe"])
                grouped.setdefault(k, []).append({
                    "time": rec["ts"], "open": rec["open"], "high": rec["high"],
                    "low": rec["low"], "close": rec["close"], "volume": rec["volume"],
                })
            except Exception:
                continue
        for (src, sym, tf), candles in grouped.items():
            restored_bars += st.upsert_ohlcv_bars(src, sym, tf, candles)

    return {
        "backend": st.active_backend,
        "restored_profiles": restored_profiles,
        "restored_ohlcv_bars": restored_bars,
    }


if __name__ == "__main__":
    cmd = sys.argv[1].lower() if len(sys.argv) > 1 else "dump"
    if cmd == "restore":
        print(json.dumps(restore_if_empty_or_merge(), indent=2))
    else:
        print(json.dumps(dump_all(), indent=2))
