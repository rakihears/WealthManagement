"""
AZQInsights Management & Safety Audit CLI.

Usage:
    WealthMgmt\\wealth_tracker\\venv\\Scripts\\python.exe AZQInsights/scripts/kotak_manager.py audit
    WealthMgmt\\wealth_tracker\\venv\\Scripts\\python.exe AZQInsights/scripts/kotak_manager.py mcp-config
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from AZQInsights.lib.agent_guardrails import KOTAK_ROOT, load_config  # noqa: E402
from AZQInsights.lib.mcp_client import AZQInsightsBridge  # noqa: E402


def audit_safety() -> int:
    """Verify AZQInsights/config/kotak_neo_mcp_config.json enforces strict read-only policy."""
    cfg = load_config()
    issues = []

    if cfg.get("mode") != "strict_read_only":
        issues.append("mode is not 'strict_read_only'")
    if cfg.get("zero_money_transactions") is not True:
        issues.append("zero_money_transactions is not true")

    perms = cfg.get("tool_permissions", {})
    orders = perms.get("orders", {})
    required_blocked = {"place", "modify", "cancel", "exit_cover", "exit_bracket"}
    missing_blocked = required_blocked - set(orders.get("blocked_modes", []))
    if missing_blocked:
        issues.append(f"orders.blocked_modes missing: {sorted(missing_blocked)}")

    for mode in orders.get("allowed_modes", []):
        if mode in required_blocked:
            issues.append(f"orders.allowed_modes contains blocked mode: {mode}")

    if "call_mutation_tool" not in perms.get("mcp_bridge", {}).get("blocked_modes", []):
        issues.append("mcp_bridge.blocked_modes missing 'call_mutation_tool'")

    if issues:
        for issue in issues:
            print(f"[FAIL] {issue}", file=sys.stderr)
        return 1

    print("[PASS] AZQInsights strict read-only zero-transaction policy verified.")
    print(f"       Config: {KOTAK_ROOT / 'config' / 'kotak_neo_mcp_config.json'}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="AZQInsights management CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("audit", help="Run zero-transaction policy safety audit")
    sub.add_parser("mcp-config", help="Print MCP client configuration JSON")
    args = parser.parse_args()

    if args.cmd == "audit":
        return audit_safety()
    if args.cmd == "mcp-config":
        bridge = AZQInsightsBridge()
        print(json.dumps(bridge.get_config_snippet(caller="cli"), indent=2))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
