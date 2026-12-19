"""AZQScreener project-local management and safety audit CLI."""

import argparse
import json
from pathlib import Path
import sys

KITE_ROOT = Path(__file__).resolve().parent.parent
WORKSPACE_ROOT = KITE_ROOT.parent
CONFIG_PATH = KITE_ROOT / "config" / "kite_mcp_config.json"
SAFETY_RULE_PATH = WORKSPACE_ROOT / ".agents" / "rules" / "kite_mcp_safety.md"
SCHEMAS_DIR = KITE_ROOT / "schemas"

REQUIRED_BLOCKED = {
    "orders": {"place", "modify", "cancel", "permissions"},
    "gtt": {"place", "modify", "delete"},
    "alerts": {"create", "modify", "delete"},
}


def audit_safety() -> int:
    """Verify AZQScreener config, schemas, and workspace safety rules."""
    errors: list[str] = []

    if not CONFIG_PATH.exists():
        errors.append(f"Missing config: {CONFIG_PATH}")
    else:
        cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        if not cfg.get("zero_money_transactions"):
            errors.append("zero_money_transactions must be true")
        if cfg.get("mode") != "strict_read_only":
            errors.append("mode must be strict_read_only")

        perms = cfg.get("tool_permissions", {})
        for tool, required_blocks in REQUIRED_BLOCKED.items():
            tool_cfg = perms.get(tool, {})
            if tool_cfg.get("default") != "deny":
                errors.append(f"Tool '{tool}' default permission must be 'deny'")
            blocked = set(tool_cfg.get("blocked_modes", []))
            missing = required_blocks - blocked
            if missing:
                errors.append(f"Tool '{tool}' missing blocked_modes: {sorted(missing)}")

    if not SAFETY_RULE_PATH.exists():
        errors.append(f"Missing workspace safety rule: {SAFETY_RULE_PATH}")

    expected_schemas = {
        "orders.json", "gtt.json", "alerts.json", "portfolio.json",
        "market.json", "mutual_funds.json", "session.json", "help.json",
    }
    present = {p.name for p in SCHEMAS_DIR.glob("*.json")} if SCHEMAS_DIR.exists() else set()
    missing_schemas = expected_schemas - present
    if missing_schemas:
        errors.append(f"Missing schemas in {SCHEMAS_DIR}: {sorted(missing_schemas)}")

    if errors:
        print("KITE MCP AUDIT: FAILED")
        for err in errors:
            print(f"  - {err}")
        return 1

    print("KITE MCP AUDIT: PASSED")
    print(f"  Config : {CONFIG_PATH}")
    print(f"  Rule   : {SAFETY_RULE_PATH}")
    print(f"  Schemas: {len(present)} JSON schemas verified")
    print("  Policy : strict_read_only (zero_money_transactions=true)")
    return 0


def calc_nfo_options_pnl(buy_value: float, sell_value: float, num_orders: int) -> dict[str, float]:
    """Estimate Zerodha NFO Options charges and net P&L."""
    gross_pnl = sell_value - buy_value
    brokerage = 20.0 * num_orders
    stt = round(sell_value * 0.001)
    exch_txn = (buy_value + sell_value) * 0.0003503
    sebi = (buy_value + sell_value) * 0.000001
    stamp = round(buy_value * 0.00003)
    gst = (brokerage + exch_txn + sebi) * 0.18
    total_charges = brokerage + stt + exch_txn + sebi + stamp + gst
    return {
        "gross_pnl": round(gross_pnl, 2),
        "brokerage": round(brokerage, 2),
        "stt": float(stt),
        "exchange_txn": round(exch_txn, 2),
        "sebi": round(sebi, 2),
        "stamp": float(stamp),
        "gst": round(gst, 2),
        "total_charges": round(total_charges, 2),
        "net_pnl": round(gross_pnl - total_charges, 2),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="AZQScreener management & audit utility")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("audit", help="Audit AZQScreener read-only config and safety rules")

    pnl_p = sub.add_parser("calc-pnl", help="Estimate Zerodha NFO Options charges & Net P&L")
    pnl_p.add_argument("--buy-value", type=float, required=True)
    pnl_p.add_argument("--sell-value", type=float, required=True)
    pnl_p.add_argument("--orders", type=int, required=True)

    args = parser.parse_args()
    if args.command == "audit":
        return audit_safety()
    if args.command == "calc-pnl":
        res = calc_nfo_options_pnl(args.buy_value, args.sell_value, args.orders)
        print(json.dumps(res, indent=2))
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
