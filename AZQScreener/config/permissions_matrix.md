# Kite MCP Tool Permissions & Safety Matrix

This document tracks every tool exposed by the `kite` MCP server and its enforced policy in this workspace.

## 1. Transactional / Money-Risk Tools (MUST BE BLOCKED / DENIED)

| Tool | Blocked Modes (Never Execute) | Read-Only Modes | Guard Status |
| :--- | :--- | :--- | :--- |
| `kite/orders` | `place`, `modify`, `cancel`, `permissions` | `list`, `history`, `trades`, `all_trades`, `approval_status` | **Client MCP Permission: DENY** + Kite browser/form approval guard |
| `kite/gtt` | `place`, `modify`, `delete` | `list` | **Outside `orders` approval guard** — keep **DENY** in MCP settings |
| `kite/alerts` | `create`, `modify`, `delete` | `get` | **Outside `orders` approval guard** (`alert_type="ato"` can trigger orders) — keep **DENY** in MCP settings |

## 2. Read-Only & Session Tools

| Tool | Modes | Purpose | Policy |
| :--- | :--- | :--- | :--- |
| `kite/portfolio` | `profile`, `margins`, `holdings`, `positions` | Account, funds, demat holdings, and positions | **Ask / Deny** (currently **DENY** per user preference) |
| `kite/mutual_funds` | `holdings` | Coin mutual fund holdings | Read-only |
| `kite/market` | Quotes, LTP, OHLC, candles, search | Market data & instrument lookup | Read-only |
| `kite/session` | `status`, `logout` | Check or terminate Kite MCP session | Allowed for status check |
| `kite/help` | Help/docs | Tool documentation | Read-only |

## 3. Where Permissions Are Enforced

1. **Workspace Agent Rule (Project-Level):** [kite_mcp_safety.md](file:///d:/Data/WealthManagement/.agents/rules/kite_mcp_safety.md)
2. **Antigravity IDE / Client MCP Settings:** Settings → MCP Servers / Plugins → `kite` (set `orders`, `gtt`, `alerts` to **Deny**).
3. **Global MCP Config (outside workspace):** `C:\Users\lenov\.gemini\config\mcp_config.json`
