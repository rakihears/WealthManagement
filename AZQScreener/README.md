# Kite MCP — Dedicated Workspace Folder

This folder (`AZQScreener/`) is the exclusive, project-local home for all **Zerodha Kite MCP** configurations, tool schemas, safety policies, daily trade/P&L logs, and read-only analysis scripts.

> [!CAUTION]
> **Strict Read-Only Policy**: Money-based transactions, order placements, order modifications, order cancellations, GTT mutations, and ATO alert mutations are **strictly prohibited** in this workspace. See [permissions_matrix.md](file:///d:/Data/WealthManagement/AZQScreener/config/permissions_matrix.md) and [kite_mcp_safety.md](file:///d:/Data/WealthManagement/.agents/rules/kite_mcp_safety.md).

## Directory Structure

- `config/` — Project-local Kite MCP policy ([kite_mcp_config.json](file:///d:/Data/WealthManagement/AZQScreener/config/kite_mcp_config.json)) and permission matrix ([permissions_matrix.md](file:///d:/Data/WealthManagement/AZQScreener/config/permissions_matrix.md)).
- `schemas/` — Project-local mirror of Kite MCP tool schemas (`orders.json`, `gtt.json`, `alerts.json`, `portfolio.json`, `market.json`, `mutual_funds.json`, `session.json`, `help.json`, `instructions.md`).
- `logs/` — Daily order, fill, charge, and P&L snapshots.
- `scripts/` — Management, safety audit, and charge-estimation CLI ([kite_manager.py](file:///d:/Data/WealthManagement/AZQScreener/scripts/kite_manager.py)).

## Quick Commands

```bash
python AZQScreener/scripts/kite_manager.py audit
python AZQScreener/scripts/kite_manager.py calc-pnl --buy-value 45378 --sell-value 47067 --orders 3
```
