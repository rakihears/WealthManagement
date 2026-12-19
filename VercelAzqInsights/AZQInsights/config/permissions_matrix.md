# Kotak Neo MCP & REST API — Permissions Matrix

**Policy Mode:** `strict_read_only` (`zero_money_transactions = true`)

| Domain | Allowed Modes (Read-Only) | Blocked Modes (Zero-Transaction Guardrail) |
|---|---|---|
| `session` | `status`, `totp_login`, `totp_validate`, `logout` | — |
| `portfolio` | `holdings`, `positions`, `limits`, `margin_check` | — |
| `orders` | `list`, `history`, `trades` | `place`, `modify`, `cancel`, `exit_cover`, `exit_bracket` |
| `market` | `quotes`, `ltp`, `ohlc`, `depth`, `scrip_master`, `search_instruments` | — |
| `mcp_bridge` | `list_tools`, `call_readonly_tool`, `config_snippet` | `call_mutation_tool` |
