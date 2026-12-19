# AZQInsights — REST API & MCP Integration

Dedicated workspace folder (`AZQInsights/`) for **Kotak Neo Trade API v2** REST connectivity and **Kotak Neo MCP** integration to access portfolio, orders, trades, limits, margin checks, and market quotes.

> [!CAUTION]
> **Strict Read-Only Policy**: `zero_money_transactions = true`. Order placement, modification, cancellation, and cover/bracket exits are **strictly blocked** in both the REST client and the MCP bridge/server. See [permissions_matrix.md](file:///d:/Data/WealthManagement/AZQInsights/config/permissions_matrix.md).

## Directory Structure

- `config/` — Policy ([kotak_neo_mcp_config.json](file:///d:/Data/WealthManagement/AZQInsights/config/kotak_neo_mcp_config.json)), permissions matrix ([permissions_matrix.md](file:///d:/Data/WealthManagement/AZQInsights/config/permissions_matrix.md)), and MCP client config ([mcp_client_config.json](file:///d:/Data/WealthManagement/AZQInsights/config/mcp_client_config.json)).
- `schemas/` — REST endpoint map ([rest_endpoints.json](file:///d:/Data/WealthManagement/AZQInsights/schemas/rest_endpoints.json)) and MCP tool catalog ([mcp_tools.json](file:///d:/Data/WealthManagement/AZQInsights/schemas/mcp_tools.json)).
- `lib/` — Runtime guardrails ([agent_guardrails.py](file:///d:/Data/WealthManagement/AZQInsights/lib/agent_guardrails.py)), Trade API v2 REST client ([rest_client.py](file:///d:/Data/WealthManagement/AZQInsights/lib/rest_client.py)), and MCP bridge ([mcp_client.py](file:///d:/Data/WealthManagement/AZQInsights/lib/mcp_client.py)).
- `app/` — Plug-and-play FastAPI router ([router.py](file:///d:/Data/WealthManagement/AZQInsights/app/router.py)) and standalone server ([server.py](file:///d:/Data/WealthManagement/AZQInsights/app/server.py)) on port `8011`.
- `mcp_server.py` — Local strict-read-only `FastMCP` stdio server ([mcp_server.py](file:///d:/Data/WealthManagement/AZQInsights/mcp_server.py)).
- `scripts/` — Policy audit and MCP config CLI ([kotak_manager.py](file:///d:/Data/WealthManagement/AZQInsights/scripts/kotak_manager.py)).
- `tests/` — Automated pytest verification suite ([test_kotak_neo.py](file:///d:/Data/WealthManagement/AZQInsights/tests/test_kotak_neo.py)).

## Environment Variables

Set these before authenticating via REST or the local MCP server:
- `KOTAK_CONSUMER_KEY` — Consumer Key from Kotak Neo Trade API Dashboard
- `KOTAK_MOBILE_NUMBER` — Registered mobile number (e.g. `+919876543210`, optional if passed at login)
- `KOTAK_UCC` — Unique Client Code (optional if passed at login)
- `KOTAK_BASE_URL` — Defaults to `https://mis.kotaksecurities.com`

## Quick Commands

```powershell
# 1. Run safety audit
WealthMgmt\wealth_tracker\venv\Scripts\python.exe AZQInsights/scripts/kotak_manager.py audit

# 2. Start standalone FastAPI REST + MCP Bridge server (port 8011)
WealthMgmt\wealth_tracker\venv\Scripts\python.exe -m AZQInsights.app.server

# 3. Run local stdio MCP server
WealthMgmt\wealth_tracker\venv\Scripts\python.exe -m AZQInsights.mcp_server

# 4. Run pytest suite
WealthMgmt\wealth_tracker\venv\Scripts\pytest.exe AZQInsights/tests/test_kotak_neo.py -v
```
