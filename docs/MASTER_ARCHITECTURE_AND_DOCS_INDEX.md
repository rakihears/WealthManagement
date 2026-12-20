# AnalyticsZoneQ (AZQ) & WealthManagement — Master Architecture, Specs & Tracking Index

> **Version**: `1.0.0` ([VERSION](../VERSION))  
> **Local-First Rule**: All changes are developed, tested, and frozen locally (`127.0.0.1:8010` / `127.0.0.1:8011`) before any GitHub push or Vercel deploy ([deployment_freeze_rule.md](../.agents/rules/deployment_freeze_rule.md)).

---

## 1. High-Level Design (HLD) Architecture Diagrams (In Workspace)

- **Holistic WealthManagement & AZQ Umbrella HLD (Logo-First, All Services & DBs, Numbered 1-Way/2-Way Glowing Flows)**: [`docs/architecture/holistic_wealthmanagement_hld.html`](./architecture/holistic_wealthmanagement_hld.html)
- **AZQ Insights Interactive HLD (Animated Flows + CAP + All Sub-Modules)**: [`docs/architecture/azq_insights_hld.html`](./architecture/azq_insights_hld.html) (and [`azq_insights_architecture_hld.svg`](./architecture/azq_insights_architecture_hld.svg))
- **AZQ Screener Interactive HLD (Animated Flows + CAP + All Sub-Modules)**: [`docs/architecture/azq_screener_hld.html`](./architecture/azq_screener_hld.html) (and [`azq_screener_architecture_hld.svg`](./architecture/azq_screener_architecture_hld.svg))
- **AZQ Realtime Interactive HLD (Go + Rust + OpenTick + CAP Zones)**: [`docs/architecture/azq_realtime_hld.html`](./architecture/azq_realtime_hld.html)
- **Master CAP Theorem & Bidirectional Flow**: [`docs/architecture/azq_master_cap_architecture.jpg`](./architecture/azq_master_cap_architecture.jpg)

---

## 2. Combined Documentation, Specs & Rules Across All Projects

| Project / Scope | Document | Purpose |
| :--- | :--- | :--- |
| **Workspace Governance** | [AGENTS.md](../AGENTS.md) | Master workspace layout, separation directives (`WealthManagement` vs `Kaalakanitham`), tracking & freeze rules |
| **Read-Only Safety Rules** | [kite_mcp_safety.md](../.agents/rules/kite_mcp_safety.md) / [kotak_neo_mcp_safety.md](../.agents/rules/kotak_neo_mcp_safety.md) | Strict zero-money-transaction guardrails (`zero_money_transactions=true`) |
| **Tracking & Freeze Rules** | [project_tracking_rule.md](../.agents/rules/project_tracking_rule.md) / [deployment_freeze_rule.md](../.agents/rules/deployment_freeze_rule.md) | Mandatory `TRK-XXX` logging & local-first freeze before Git/Vercel |
| **CommonChartKit Spec** | [CommonChartKit/FEATURES_SPEC.md](../CommonChartKit/FEATURES_SPEC.md) | Shared chart engine, `MarketDataFacade`, Pine/Python indicator studio, DB switcher (`SQLite`/`DuckDB`/`TimescaleDB`), & `azq_chart_widget.js` |
| **AZQ Insights Docs** | [AZQInsights/README.md](../AZQInsights/README.md) / [permissions_matrix.md](../AZQInsights/config/permissions_matrix.md) | Options Chain, PE-CE Difference (1m–1h clustering), Strategy Builder, Simulator, AI Analyst & Chart Studio |
| **AZQ Screener Docs** | [AZQScreener/README.md](../AZQScreener/README.md) / [schemas/instructions.md](../AZQScreener/schemas/instructions.md) | Multi-timeframe EMA/SMC/VWAP Screener (`DAILY`, `WEEKLY`, `MONTHLY`, `INTRADAY_15M`), India & US Universes |
| **AZQ Realtime (Go + Rust)** | [AZQRealtime/FEATURES_AND_IMPLEMENTATION_PLAN.md](../AZQRealtime/FEATURES_AND_IMPLEMENTATION_PLAN.md) / [docker-compose.yml](../AZQRealtime/docker-compose.yml) | Functional Requirements (FR-01..FR-08), Floor Plan, CAP/Saga Design, Implementation Phases, Go/Rust/DuckDB/OpenTick Stack |
| **WealthMgmt Docs** | [WealthMgmt/ARCHITECTURE.md](../WealthMgmt/ARCHITECTURE.md) / [SOFTWARE_REGISTRY.md](../WealthMgmt/SOFTWARE_REGISTRY.md) / [RULES.md](../WealthMgmt/RULES.md) | Portfolio Tracker, Dividend Engine, Tax/Inflation Calculators, Neo4j/Mongo/SQLite |

---

## 3. Combined Project Trackers & Bug / Changelog Ledgers

| Ledger | Coverage |
| :--- | :--- |
| **[PROJECT_TRACKER.md](../PROJECT_TRACKER.md)** | Master cross-project tracker (`TRK-001` through latest) covering every user query, bug, feature, enhancement, architecture update, and rule |
| **[AZQInsights/AZQ_FEATURES_TRACKER.md](../AZQInsights/AZQ_FEATURES_TRACKER.md)** | Detailed feature matrix for AZQ Insights (Options Lab, Future Lab, PE-CE Difference, Chart Studio, API Monitor) |
| **[AZQInsights/CHANGELOG_AND_BUGS.md](../AZQInsights/CHANGELOG_AND_BUGS.md)** | Bug root-causes & regression history for AZQ Insights |
| **[WealthMgmt/task.md](../WealthMgmt/task.md)** & **[implementation_plan.md](../WealthMgmt/implementation_plan.md)** | WealthMgmt portfolio & dividend engine task and implementation logs |
