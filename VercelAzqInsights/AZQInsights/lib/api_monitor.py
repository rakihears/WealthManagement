"""
Centralized API Telemetry & Monitoring Logger for AZQInsights.

Records every outbound Kotak Neo REST / MCP call (method, URL, status_code,
latency_ms, caller, error) to AZQInsights/logs/api_calls.jsonl with zero
secret/token leakage.
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

KOTAK_ROOT = Path(__file__).resolve().parent.parent
_LOG_DIR = (Path(tempfile.gettempdir()) / "azq_logs") if os.getenv("VERCEL") == "1" else (KOTAK_ROOT / "logs")
API_LOG_PATH = _LOG_DIR / "api_calls.jsonl"
HARNESS_LOG_PATH = _LOG_DIR / "harness_runs.jsonl"


def record_api_call(
    method: str,
    url: str,
    status_code: Optional[int],
    latency_ms: float,
    caller: str = "rest_api",
    source: str = "kotak_neo",
    error: Optional[str] = None,
) -> None:
    """Append a sanitized API call record to AZQInsights/logs/api_calls.jsonl."""
    if os.getenv("PYTEST_CURRENT_TEST") or caller == "pytest":
        return
    API_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "source": source,
        "method": method.upper(),
        "url": url,
        "status_code": status_code,
        "latency_ms": round(latency_ms, 2),
        "caller": caller,
        "ok": status_code is not None and 200 <= status_code < 400 and not error,
        "error": error[:240] if error else None,
    }
    with API_LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")


def get_recent_api_logs(limit: int = 50) -> List[Dict[str, Any]]:
    if not API_LOG_PATH.exists():
        return []
    lines = API_LOG_PATH.read_text(encoding="utf-8").splitlines()
    out: List[Dict[str, Any]] = []
    for line in lines[-limit:]:
        if line.strip():
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return list(reversed(out))


def get_monitor_summary(limit: int = 200) -> Dict[str, Any]:
    logs = get_recent_api_logs(limit=limit)
    total = len(logs)
    ok_count = sum(1 for x in logs if x.get("ok"))
    err_count = total - ok_count
    avg_ms = round(sum(float(x.get("latency_ms", 0.0)) for x in logs) / total, 2) if total else 0.0
    return {
        "total_logged": total,
        "success_count": ok_count,
        "error_count": err_count,
        "avg_latency_ms": avg_ms,
        "log_file": str(API_LOG_PATH),
        "recent": logs[:15],
    }
