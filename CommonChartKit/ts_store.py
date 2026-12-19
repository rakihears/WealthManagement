"""
Pluggable Time-Series & State Store for CommonChartKit (AZQ & AZQScreener).
Supports switching backends via config:
  - "sqlite"      (built-in WAL mode, zero external dependencies, default active)
  - "duckdb"      (columnar embedded analytics when `duckdb` package is installed)
  - "timescaledb" (PostgreSQL + TimescaleDB hypertables via `psycopg` + DSN)

All writes use Primary-Key UPSERT (ON CONFLICT DO UPDATE) so there are ZERO
duplicates and ZERO data loss across restarts or incremental syncs.
"""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT_DIR = Path(__file__).resolve().parent.parent
_DATA_DIR = Path(tempfile.gettempdir()) if os.getenv("VERCEL") else (ROOT_DIR / "CommonChartKit" / "data")
DEFAULT_DB_PATH = _DATA_DIR / "market_timeseries.db"
DEFAULT_DUCKDB_PATH = _DATA_DIR / "market_timeseries.duckdb"
DB_CONFIG_PATH = _DATA_DIR / "db_config.json"


def load_db_config() -> Dict[str, Any]:
    if DB_CONFIG_PATH.exists():
        try:
            return json.loads(DB_CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {
        "active_backend": os.getenv("AZQ_DB_BACKEND", "sqlite"),
        "available_backends": ["sqlite", "duckdb", "timescaledb"],
        "sqlite_path": str(DEFAULT_DB_PATH),
        "duckdb_path": str(DEFAULT_DUCKDB_PATH),
        "timescaledb_dsn": os.getenv("TIMESCALE_DSN", "postgresql://postgres:postgres@127.0.0.1:5432/wealth_timeseries"),
    }


def save_db_config(cfg: Dict[str, Any]) -> Dict[str, Any]:
    DB_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    DB_CONFIG_PATH.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    return cfg


class TimeSeriesStore:
    """Thread-safe pluggable time-series store with idempotent UPSERTs."""

    def __init__(self, backend: Optional[str] = None, db_path: Optional[Path] = None) -> None:
        cfg = load_db_config()
        self.requested_backend = (backend or cfg.get("active_backend") or "sqlite").lower()
        self.active_backend = "sqlite"
        self.db_path = Path(db_path or cfg.get("sqlite_path") or DEFAULT_DB_PATH)
        self.duckdb_path = Path(cfg.get("duckdb_path") or DEFAULT_DUCKDB_PATH)
        self.timescale_dsn = cfg.get("timescaledb_dsn", "")
        self._lock = threading.Lock()
        self._conn: Any = None
        self._init_backend()

    def _init_backend(self) -> None:
        if self.requested_backend == "duckdb":
            try:
                import duckdb  # type: ignore
                self.duckdb_path.parent.mkdir(parents=True, exist_ok=True)
                self._conn = duckdb.connect(str(self.duckdb_path))
                self.active_backend = "duckdb"
                self._ensure_schema_sql()
                return
            except Exception:
                self.active_backend = "sqlite"
        elif self.requested_backend == "timescaledb" and self.timescale_dsn:
            try:
                import psycopg  # type: ignore
                self._conn = psycopg.connect(self.timescale_dsn, autocommit=True)
                self.active_backend = "timescaledb"
                self._ensure_schema_timescale()
                return
            except Exception:
                self.active_backend = "sqlite"

        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._conn.execute("PRAGMA synchronous=NORMAL;")
        self.active_backend = "sqlite"
        self._ensure_schema_sql()

    def _ensure_schema_sql(self) -> None:
        stmts = [
            """
            CREATE TABLE IF NOT EXISTS ohlcv_bars (
                source TEXT NOT NULL,
                symbol TEXT NOT NULL,
                timeframe TEXT NOT NULL,
                ts INTEGER NOT NULL,
                open REAL NOT NULL,
                high REAL NOT NULL,
                low REAL NOT NULL,
                close REAL NOT NULL,
                volume INTEGER NOT NULL DEFAULT 0,
                updated_at REAL NOT NULL,
                PRIMARY KEY (source, symbol, timeframe, ts)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS oi_intraday_snapshots (
                symbol TEXT NOT NULL,
                expiry TEXT NOT NULL,
                strike_count INTEGER NOT NULL,
                ts_str TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                updated_at REAL NOT NULL,
                PRIMARY KEY (symbol, expiry, strike_count, ts_str)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS screener_scans (
                scope TEXT NOT NULL,
                timeframe TEXT NOT NULL,
                ticker TEXT NOT NULL,
                scanned_at REAL NOT NULL,
                payload_json TEXT NOT NULL,
                PRIMARY KEY (scope, timeframe, ticker)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS user_profiles_state (
                app TEXT NOT NULL,
                state_key TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                updated_at REAL NOT NULL,
                PRIMARY KEY (app, state_key)
            )
            """,
        ]
        with self._lock:
            for s in stmts:
                self._conn.execute(s)
            if self.active_backend == "sqlite":
                self._conn.commit()

    def _ensure_schema_timescale(self) -> None:
        self._ensure_schema_sql()
        try:
            self._conn.execute(
                "SELECT create_hypertable('ohlcv_bars', by_range('ts'), if_not_exists => TRUE);"
            )
        except Exception:
            pass

    def upsert_ohlcv_bars(
        self, source: str, symbol: str, timeframe: str, candles: List[Dict[str, Any]]
    ) -> int:
        if not candles:
            return 0
        now = time.time()
        sym = symbol.upper().strip()
        rows = [
            (
                source,
                sym,
                timeframe,
                int(c["time"]),
                float(c["open"]),
                float(c["high"]),
                float(c["low"]),
                float(c["close"]),
                int(c.get("volume", 0) or 0),
                now,
            )
            for c in candles
        ]
        sql = (
            "INSERT INTO ohlcv_bars (source, symbol, timeframe, ts, open, high, low, close, volume, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(source, symbol, timeframe, ts) DO UPDATE SET "
            "open=excluded.open, high=excluded.high, low=excluded.low, close=excluded.close, "
            "volume=excluded.volume, updated_at=excluded.updated_at "
            "WHERE excluded.updated_at >= ohlcv_bars.updated_at"
        )
        if self.active_backend == "timescaledb":
            sql = sql.replace("?", "%s")
        with self._lock:
            if self.active_backend == "sqlite":
                self._conn.executemany(sql, rows)
                self._conn.commit()
            else:
                for r in rows:
                    self._conn.execute(sql, r)
        return len(rows)

    def get_ohlcv_bars(
        self, source: str, symbol: str, timeframe: str, limit: int = 500
    ) -> Dict[str, Any]:
        sym = symbol.upper().strip()
        ph = "%s" if self.active_backend == "timescaledb" else "?"
        sql = (
            f"SELECT ts, open, high, low, close, volume, updated_at FROM ohlcv_bars "
            f"WHERE source={ph} AND symbol={ph} AND timeframe={ph} "
            f"ORDER BY ts DESC LIMIT {int(limit)}"
        )
        with self._lock:
            cur = self._conn.execute(sql, (source, sym, timeframe))
            fetched = cur.fetchall()
        if not fetched:
            return {"candles": [], "latest_updated_at": 0.0}
        fetched.reverse()
        candles = [
            {"time": r[0], "open": r[1], "high": r[2], "low": r[3], "close": r[4], "volume": r[5]}
            for r in fetched
        ]
        latest_upd = max(float(r[6]) for r in fetched)
        return {"candles": candles, "latest_updated_at": latest_upd}

    def upsert_user_state(self, app: str, state_key: str, payload: Any, updated_at: Optional[float] = None) -> None:
        now = float(updated_at or time.time())
        raw = json.dumps(payload, ensure_ascii=False)
        ph = "%s" if self.active_backend == "timescaledb" else "?"
        sql = (
            f"INSERT INTO user_profiles_state (app, state_key, payload_json, updated_at) "
            f"VALUES ({ph}, {ph}, {ph}, {ph}) "
            "ON CONFLICT(app, state_key) DO UPDATE SET "
            "payload_json=excluded.payload_json, updated_at=excluded.updated_at "
            "WHERE excluded.updated_at >= user_profiles_state.updated_at"
        )
        with self._lock:
            self._conn.execute(sql, (app, state_key, raw, now))
            if self.active_backend == "sqlite":
                self._conn.commit()

    def get_user_state(self, app: str, state_key: str) -> Optional[Any]:
        ph = "%s" if self.active_backend == "timescaledb" else "?"
        sql = f"SELECT payload_json FROM user_profiles_state WHERE app={ph} AND state_key={ph}"
        with self._lock:
            row = self._conn.execute(sql, (app, state_key)).fetchone()
        return json.loads(row[0]) if row else None

    def upsert_oi_snapshot(
        self, symbol: str, expiry: str, strike_count: int, ts_str: str, payload: Dict[str, Any]
    ) -> None:
        """Persist a 1-tick / 1-minute PE-CE intraday snapshot idempotently."""
        now = time.time()
        raw = json.dumps(payload, ensure_ascii=False)
        ph = "%s" if self.active_backend == "timescaledb" else "?"
        sql = (
            f"INSERT INTO oi_intraday_snapshots (symbol, expiry, strike_count, ts_str, payload_json, updated_at) "
            f"VALUES ({ph}, {ph}, {ph}, {ph}, {ph}, {ph}) "
            "ON CONFLICT(symbol, expiry, strike_count, ts_str) DO UPDATE SET "
            "payload_json=excluded.payload_json, updated_at=excluded.updated_at "
            "WHERE excluded.updated_at >= oi_intraday_snapshots.updated_at"
        )
        with self._lock:
            self._conn.execute(sql, (symbol.upper().strip(), str(expiry), int(strike_count), ts_str, raw, now))
            if self.active_backend == "sqlite":
                self._conn.commit()

    def get_oi_snapshots(
        self, symbol: str, expiry: str, strike_count: int, date_prefix: str, limit: int = 600
    ) -> List[Dict[str, Any]]:
        """Retrieve persisted PE-CE intraday snapshots for a trading date (oldest -> newest)."""
        ph = "%s" if self.active_backend == "timescaledb" else "?"
        sql = (
            f"SELECT payload_json FROM oi_intraday_snapshots "
            f"WHERE symbol={ph} AND expiry={ph} AND strike_count={ph} AND ts_str LIKE {ph} "
            f"ORDER BY ts_str ASC LIMIT {int(limit)}"
        )
        with self._lock:
            rows = self._conn.execute(
                sql, (symbol.upper().strip(), str(expiry), int(strike_count), f"{date_prefix}%")
            ).fetchall()
        return [json.loads(r[0]) for r in rows]

    def upsert_overview_cache(self, cache_key: str, payload: Dict[str, Any]) -> None:
        """Persist latest serialized overview response in DB with timestamp for multi-user/post-market reads."""
        self.upsert_user_state("azq_overview_cache", cache_key, {"ts": time.time(), "payload": payload})

    def get_overview_cache(self, cache_key: str) -> Optional[Dict[str, Any]]:
        """Fetch persisted overview cache entry (`{ts, payload}`) if present."""
        return self.get_user_state("azq_overview_cache", cache_key)

    def upsert_screener_scans(self, scope: str, timeframe: str, rows: List[Dict[str, Any]]) -> int:
        """Persist derived screener scan rows in `screener_scans` so past calculations are never recomputed."""
        if not rows:
            return 0
        now = time.time()
        sc = scope.lower().strip()
        tf = timeframe.upper().strip()
        ph = "%s" if self.active_backend == "timescaledb" else "?"
        sql = (
            f"INSERT INTO screener_scans (scope, timeframe, ticker, scanned_at, payload_json) "
            f"VALUES ({ph}, {ph}, {ph}, {ph}, {ph}) "
            "ON CONFLICT(scope, timeframe, ticker) DO UPDATE SET "
            "scanned_at=excluded.scanned_at, payload_json=excluded.payload_json"
        )
        records = [
            (sc, tf, str(r.get("ticker", "")).upper().strip(), now, json.dumps(r, ensure_ascii=False))
            for r in rows
            if r.get("ticker")
        ]
        with self._lock:
            if self.active_backend == "sqlite":
                self._conn.executemany(sql, records)
                self._conn.commit()
            else:
                for rec in records:
                    self._conn.execute(sql, rec)
        return len(records)

    def get_screener_scans(
        self, scope: str, timeframe: str, limit: Optional[int] = None
    ) -> Dict[str, Any]:
        """Load persisted derived screener rows and latest scan timestamp from DB."""
        ph = "%s" if self.active_backend == "timescaledb" else "?"
        sql = (
            f"SELECT payload_json, scanned_at FROM screener_scans "
            f"WHERE scope={ph} AND timeframe={ph}"
        )
        if limit and limit > 0:
            sql += f" LIMIT {int(limit)}"
        with self._lock:
            fetched = self._conn.execute(sql, (scope.lower().strip(), timeframe.upper().strip())).fetchall()
        if not fetched:
            return {"rows": [], "latest_scanned_at": 0.0}
        rows = [json.loads(r[0]) for r in fetched]
        latest_ts = max(float(r[1]) for r in fetched)
        return {"rows": rows, "latest_scanned_at": latest_ts}

    def stats(self) -> Dict[str, Any]:
        with self._lock:
            ohlcv_cnt = self._conn.execute("SELECT COUNT(*) FROM ohlcv_bars").fetchone()[0]
            oi_cnt = self._conn.execute("SELECT COUNT(*) FROM oi_intraday_snapshots").fetchone()[0]
            scr_cnt = self._conn.execute("SELECT COUNT(*) FROM screener_scans").fetchone()[0]
            prof_cnt = self._conn.execute("SELECT COUNT(*) FROM user_profiles_state").fetchone()[0]
        return {
            "requested_backend": self.requested_backend,
            "active_backend": self.active_backend,
            "ohlcv_bars": int(ohlcv_cnt),
            "oi_intraday_snapshots": int(oi_cnt),
            "screener_scans": int(scr_cnt),
            "user_profiles_state": int(prof_cnt),
        }


_DEFAULT_STORE: Optional[TimeSeriesStore] = None


def get_ts_store() -> TimeSeriesStore:
    global _DEFAULT_STORE
    if _DEFAULT_STORE is None:
        _DEFAULT_STORE = TimeSeriesStore()
    return _DEFAULT_STORE


def switch_ts_backend(backend: str) -> Dict[str, Any]:
    global _DEFAULT_STORE
    cfg = load_db_config()
    if backend not in ("sqlite", "duckdb", "timescaledb"):
        raise ValueError(f"Unsupported backend: {backend}")
    cfg["active_backend"] = backend
    save_db_config(cfg)
    _DEFAULT_STORE = TimeSeriesStore(backend=backend)
    return _DEFAULT_STORE.stats()
