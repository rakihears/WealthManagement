# AZQInsights / AnalyticsZoneQ — Versioned Changelog, Fixes & Bug Tracker

**Strict Rule:** [kotak_neo_mcp_safety.md](file:///d:/Data/WealthManagement/.agents/rules/kotak_neo_mcp_safety.md) — Zero live market orders, zero order modifications, strict view-only portfolio & open orders.

---

## Version History & Regression Log

### `v1.4.0` — Multi-Expiry, MCX Commodities, Blinking State & Spread Sizing (`2026-12-17`)
- **Added:** Dynamic **Expiry Selector** (`GET /api/kotak-neo/suite/expiries?symbol=...` + `expiry` param) so NIFTY weekly (`22 Dec`) vs monthly (`29 Dec`) can be switched to match Sensibull 1-to-1.
- **Added:** **MCX Commodities** (`GOLD`, `SILVER`, `CRUDEOIL`, `NATURALGAS`, `COPPER`) via `mcx_fo.csv` in `OptionChainTracker`, `AnalyticsZoneQAnalytics`, and `suite.html`.
- **Added:** Prominent blinking/pulsing **Running / Paused / Stopped** state controls (`stateBtn` & `stopBtn`) in `suite.html`.
- **Added:** Scrollable sticky-header historical timeline table (`max-height: 500px; overflow-y: auto`), **Total OI vs Today's OI** toggle, and colored **Put Chg% / Call Chg% / PE-CE %** columns in PE-CE Difference.
- **Added:** Colored **CE Chg% / PE Chg%** (`per_change`) columns in Option Chain.
- **Added:** **Spread Range (`±200` to `±1000`) & Width Filter (`100` to `500` pts)** in `banknifty_spread.html`.

### `v1.3.0` — Telemetry Monitor, Config Source Toggle & Dev Harness (`2026-12-17`)
- **Added:** `AZQInsights/lib/api_monitor.py` logging every outbound Kotak Neo REST & MCP call (`ts`, `method`, `url`, `status_code`, `latency_ms`, `caller`, `ok`, `error`) to `AZQInsights/logs/api_calls.jsonl` with zero token/key logging.
- **Added:** `/api/kotak-neo/monitor/summary`, `/api/kotak-neo/monitor/logs`, and `/api/kotak-neo/config/source` (toggle active source between `kotak_neo` and `kite_mcp` in `kotak_neo_mcp_config.json`).
- **Added:** `AZQInsights/scripts/harness.py` + `AZQInsights/pyproject.toml` logging CI/regression gate runs to `AZQInsights/logs/harness_runs.jsonl`.
- **Added:** **System & API Monitor** tab in `AnalyticsZoneQ` (`suite.html` / `suite.js`) showing live API call logs, Kotak MCP status, LLM status, and `kotak_neo` / `kite_mcp` source switcher.
- **Fixed:** Removed `onerror="this.href='style.css'"` fallback on HTTP-served `suite.html` to eliminate browser `Security Error: Content at http://localhost:8011/suite may not load or link to file:///`.

### `v1.2.0` — AnalyticsZoneQ Multi-Page Options/Futures Suite & AI Analyst (`2026-12-17`)
- **Added:** `AZQInsights/lib/azq_analytics.py` (Black-Scholes IV/Greeks, Max Pain, GEX, PE-CE Difference, Strategy Payoff & Simulator, Future Lab, Analyse).
- **Added:** `AZQInsights/lib/ai_analyst.py` (Local Ollama `127.0.0.1:11434` + Cloud API-Key providers: OpenAI, Gemini, Anthropic, Groq, OpenRouter).
- **Added:** `AZQInsights/app/ui/suite.html` & `suite.js` (rebranded to **AnalyticsZoneQ**) with rich SVG charts & tables for all lab/analyse/portfolio views.
- **Bug Fixed:** Corrupted `-86,46,33,51,40,45,65,03,000` (`int64` sentinel `open_int`) tick and Demo → Live transition delta spike fixed in `option_chain_tracker.py` and `azq_analytics.py`.
- **Bug Fixed:** Options Lab `pcr` route falling into `screener` fallback fixed in `azq_analytics.py`.
- **Bug Fixed:** Raw JSON `<pre>` output in Options Lab, Future Lab, Analyse, and Portfolio replaced with visual charts and formatted tables.

### `v1.1.0` — Live Kotak Neo Quote Resolution & BANKNIFTY ±300 Spreads (`2026-12-17`)
- **Added:** `AZQInsights/app/ui/banknifty_spread.html` (ATM ±300 Call/Put chain + Bull/Bear Call & Put Spreads).
- **Added:** Direct Token authentication (`POST /api/kotak-neo/session/token-connect`).
- **Bug Fixed (`401 Unauthorized`):** Removed erroneous `Bearer ` prefix from `Authorization` header for Kotak Neo Quotes API; kept `https://mis.kotaksecurities.com` (since `gw-napi.kotaksecurities.com` failed DNS).
- **Bug Fixed (`500 Internal Server Error`):** `market_quotes` return annotation changed from `Dict[str, Any]` to `Any` (Kotak Neo returns JSON `list`).
- **Bug Fixed (`0` OI):** Parsed `open_int` (Kotak Neo's actual field name) and auto-resolved nearest-expiry `nse_fo.csv` `OPTIDX` contracts.
- **Bug Fixed (`CORS request not http`):** Added `file:` origin `API_BASE` fallback in `banknifty_spread.html` and `app.js`.

### `v1.0.0` — Initial AZQInsights Foundation (`2026-12-13`)
- **Added:** `AZQInsights` folder mirroring `AZQScreener` with `rest_client.py`, `mcp_client.py`, `mcp_server.py`, `agent_guardrails.py`, `kotak_manager.py`, `router.py`, `server.py`, and `test_kotak_neo.py`.
