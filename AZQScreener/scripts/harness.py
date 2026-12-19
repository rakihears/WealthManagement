"""
AZQScreener Production Harness Runner.

Runs:
  [1/3] Ruff Static Linter
  [2/3] Zero-Transaction Security & Schema Audit
  [3/3] Pytest Contract, Evaluator & Red-Team Suite
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

KITE_ROOT = Path(__file__).resolve().parent.parent
WORKSPACE_ROOT = KITE_ROOT.parent
VENV_PYTHON = sys.executable


def _run(step: str, cmd: list[str]) -> int:
    print(f"\n=== {step} ===")
    proc = subprocess.run(cmd, cwd=str(WORKSPACE_ROOT))
    if proc.returncode != 0:
        print(f"FAILED: {step}")
    else:
        print(f"PASSED: {step}")
    return proc.returncode


def main() -> int:
    steps = [
        ("[1/3] Ruff Static & Security (Bandit-S) Analysis", [VENV_PYTHON, "-m", "ruff", "check", "--config", "AZQScreener/pyproject.toml", "AZQScreener"]),
        ("[2/3] Zero-Transaction Security Audit", [VENV_PYTHON, "AZQScreener/scripts/kite_manager.py", "audit"]),
        ("[3/3] Pytest Harness & Red-Team Suite", [VENV_PYTHON, "-m", "pytest", "AZQScreener/tests/test_kite_harness.py", "-v"]),
    ]
    for title, cmd in steps:
        rc = _run(title, cmd)
        if rc != 0:
            return rc
    print("\nALL KITEMCP HARNESS GATES PASSED.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
