"""
AZQInsights Production Harness Runner.

Runs:
  [1/3] Ruff Static & Security (Bandit-S) Analysis
  [2/3] Zero-Transaction Security & Schema Audit
  [3/3] Pytest Contract, Analytics, AI & Red-Team Suite

Appends a structured run record to AZQInsights/logs/harness_runs.jsonl.
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

KOTAK_ROOT = Path(__file__).resolve().parent.parent
WORKSPACE_ROOT = KOTAK_ROOT.parent
VENV_PYTHON = sys.executable
HARNESS_LOG = KOTAK_ROOT / "logs" / "harness_runs.jsonl"


def _run(step: str, cmd: list[str]) -> int:
    print(f"\n=== {step} ===")
    proc = subprocess.run(cmd, cwd=str(WORKSPACE_ROOT))
    if proc.returncode != 0:
        print(f"FAILED: {step}")
    else:
        print(f"PASSED: {step}")
    return proc.returncode


def _log_run(status: str, failed_step: str = "") -> None:
    HARNESS_LOG.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "status": status,
        "failed_step": failed_step or None,
    }
    with HARNESS_LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")


def main() -> int:
    steps = [
        ("[1/3] Ruff Static & Security (Bandit-S) Analysis", [VENV_PYTHON, "-m", "ruff", "check", "--config", "AZQInsights/pyproject.toml", "AZQInsights"]),
        ("[2/3] Zero-Transaction Security Audit", [VENV_PYTHON, "AZQInsights/scripts/kotak_manager.py", "audit"]),
        ("[3/3] Pytest Harness & Red-Team Suite", [VENV_PYTHON, "-m", "pytest", "AZQInsights/tests/test_kotak_neo.py", "-v"]),
    ]
    for title, cmd in steps:
        rc = _run(title, cmd)
        if rc != 0:
            _log_run("FAILED", title)
            return rc
    _log_run("PASSED")
    print("\nALL KOTAKNEOMCP HARNESS GATES PASSED.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
