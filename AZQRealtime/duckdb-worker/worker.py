"""Dedicated Single-Writer DuckDB + Parquet Analytical Worker for AZQRealtime."""

import os
from pathlib import Path
from typing import Any, Dict, List

import duckdb
from fastapi import FastAPI
from pydantic import BaseModel

DATA_DIR = Path(os.getenv("PARQUET_DIR", str(Path(__file__).resolve().parent / "data" / "parquet")))
DB_PATH = os.getenv("DUCKDB_PATH", str(Path(__file__).resolve().parent / "data" / "azq_analytics.duckdb"))

app = FastAPI(title="AZQRealtime DuckDB + Parquet Worker", version="1.0.0")


class CandleRow(BaseModel):
    time: int
    open: float
    high: float
    low: float
    close: float
    volume: float


class ParquetArchiveRequest(BaseModel):
    symbol: str
    timeframe: str = "5m"
    candles: List[CandleRow]


@app.get("/health")
def health() -> Dict[str, Any]:
    return {"status": "ok", "engine": "duckdb", "parquet_dir": str(DATA_DIR)}


@app.post("/archive")
def archive_parquet(req: ParquetArchiveRequest) -> Dict[str, Any]:
    if not req.candles:
        return {"written": 0}
    sym = req.symbol.upper().strip()
    out_dir = DATA_DIR / sym
    out_dir.mkdir(parents=True, exist_ok=True)
    pq_file = out_dir / f"{req.timeframe}.parquet"
    con = duckdb.connect(DB_PATH)
    try:
        con.execute("CREATE OR REPLACE TEMP TABLE tmp_c (t BIGINT, o DOUBLE, h DOUBLE, l DOUBLE, c DOUBLE, v DOUBLE)")
        con.executemany(
            "INSERT INTO tmp_c VALUES (?, ?, ?, ?, ?, ?)",
            [(x.time, x.open, x.high, x.low, x.close, x.volume) for x in req.candles],
        )
        con.execute(f"COPY tmp_c TO '{pq_file.as_posix()}' (FORMAT PARQUET)")
        stats = con.execute(
            "SELECT COUNT(*), MIN(l), MAX(h), AVG(c) FROM tmp_c"
        ).fetchone()
    finally:
        con.close()
    return {
        "symbol": sym,
        "timeframe": req.timeframe,
        "parquet_file": str(pq_file),
        "rows": stats[0],
        "min_low": round(stats[1], 2),
        "max_high": round(stats[2], 2),
        "avg_close": round(stats[3], 2),
    }
