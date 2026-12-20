import importlib.util
import os
import tempfile
from pathlib import Path
from fastapi.testclient import TestClient

os.environ.setdefault("PARQUET_DIR", str(Path(tempfile.gettempdir()) / "azq_duckdb_test"))

_MOD_PATH = Path(__file__).resolve().parent / "worker.py"
_SPEC = importlib.util.spec_from_file_location("duck_worker", _MOD_PATH)
_MOD = importlib.util.module_from_spec(_SPEC)
assert _SPEC and _SPEC.loader
_SPEC.loader.exec_module(_MOD)


def test_duckdb_health_and_parquet(tmp_path, monkeypatch):
    monkeypatch.setattr(_MOD, "DATA_DIR", tmp_path)
    monkeypatch.setattr(_MOD, "DB_PATH", str(tmp_path / "test.duckdb"))
    c = TestClient(_MOD.app)
    assert c.get("/health").status_code == 200
    r = c.post(
        "/archive",
        json={
            "symbol": "BANKNIFTY",
            "timeframe": "5m",
            "candles": [
                {"time": 1700000000, "open": 64000, "high": 64100, "low": 63950, "close": 64080, "volume": 10000},
                {"time": 1700000300, "open": 64080, "high": 64150, "low": 64010, "close": 64120, "volume": 12000},
            ],
        },
    )
    assert r.status_code == 200
    d = r.json()
    assert d["rows"] == 2
    assert d["max_high"] == 64150.0
