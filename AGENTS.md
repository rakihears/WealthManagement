# SOVEREIGN WEALTHMANAGEMENT WORKSPACE — AGENT & WORKSPACE RULES

This workspace (`d:\Data\WealthManagement`) is exclusively dedicated to the **WealthManagement** financial portfolio platform.

> [!IMPORTANT]
> **Complete Separation Directive**:
> - **WealthManagement**: Resides exclusively in `d:\Data\WealthManagement\WealthMgmt` (portfolio tracker, dividend engine, inflation metrics, tax calculators, Neo4j, Mongo, SQLite `wealth_tracker.db`).
> - **Kaalakanitham (Astrological Sovereign System)**: Has been completely and permanently segregated into its own dedicated workspace at **`d:\Data\Kaalakanitham`** with its own independent database (`kaalakanitham.db` / `jyotisha.db`), data archives, scripts, diagnostic tools, and server daemons. Zero cross-contamination is allowed.

---

## 1. WEALTHMANAGEMENT CORE STRUCTURE
- **Portfolio & Tracker**: `WealthMgmt/wealth_tracker/`
- **Dividend Engine**: `WealthMgmt/dividend_engine/`
- **Database**: `WealthMgmt/wealth_tracker/wealth_tracker.db`
- **Scripts**: `WealthMgmt/manage.sh`, `WealthMgmt/deploy_phase6.sh`, `WealthMgmt/wealth_tracker/scripts/`
- **Documentation**: `WealthMgmt/ARCHITECTURE.md`, `WealthMgmt/SOFTWARE_REGISTRY.md`, `WealthMgmt/RULES.md`

---

## 2. KAALAKANITHAM LOCATION
For any work, tests, or deployment of the **Kaalakanitham (காலக்கணிதம்)** Vedic & Tamil Jyotisha Shastra engine:
- Workspace path: **`d:\Data\Kaalakanitham\`**
- Agent rules & docs: `d:\Data\Kaalakanitham\AGENTS.md`, `d:\Data\Kaalakanitham\REQUIREMENTS_AND_DELIVERABLES_MATRIX.md`
- Daemon & API: `http://127.0.0.1:8000` (started via `d:\Data\Kaalakanitham\redeploy_host.py`)

---

## 3. KITE MCP (STRICT READ-ONLY)
- **Dedicated Folder**: `d:\Data\WealthManagement\AZQScreener\` (`config/`, `schemas/`, `logs/`, `scripts/`)
- **Safety Rule**: `d:\Data\WealthManagement\.agents\rules\kite_mcp_safety.md` — **Zero money-based transactions**: `orders` (`place`/`modify`/`cancel`), `gtt` (`place`/`modify`/`delete`), and `alerts` (`create`/`modify`/`delete`) are strictly forbidden.

---

## 4. MANDATORY PROJECT TRACKING RULE (NEVER SKIP)
- **Tracker File**: `d:\Data\WealthManagement\PROJECT_TRACKER.md` (and `.agents/rules/project_tracking_rule.md`)
- **Strict Requirement**: **Every single user query and every code, config, bug fix, feature, or enhancement** MUST be logged as a row in `PROJECT_TRACKER.md` **automatically without being asked**, including:
  - Sequential `TRK-XXX` ID & exact IST timestamp
  - Target App (`AZQInsights / AZQ`, `AZQScreener`, `CommonChartKit`, `Workspace`)
  - Type (`Query`, `Bug`, `Feature`, `Enhancement`, `Rule`)
  - User Request summary, Action Taken / Root Cause & Fix, Created/Enhanced date, and Status (`OPEN` / `IN_PROGRESS` / `ENHANCED` / `CLOSED`)
- **Pre-Backup Rule**: Run `python -m CommonChartKit.backup_manager dump` before any reset or destructive operation.

---

## 5. LOCAL-FIRST DEVELOPMENT & GIT/VERCEL DEPLOYMENT FREEZE RULE (STRICT)
- **Rule File**: `.agents/rules/deployment_freeze_rule.md`
- **Strict Requirement**: Develop, test, and freeze all changes **locally first**. **Never** push to GitHub or deploy to Vercel without explicit user confirmation after discussion.



