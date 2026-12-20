# Mandatory Project Tracking, Docs Sync & Pre-Restart Backup Rule

1. **Always Log Every Query & Change**: For every user request, iteration, bug fix, feature, enhancement, or config change, update `d:\Data\WealthManagement\PROJECT_TRACKER.md` **before** sending the final response—never wait to be asked.
2. **Sync Feature, Bug & Architecture Docs**: Whenever a feature, bug fix, or architectural change is made, also update the corresponding docs/trackers (`docs/MASTER_ARCHITECTURE_AND_DOCS_INDEX.md`, `docs/architecture/*`, `AZQInsights/AZQ_FEATURES_TRACKER.md`, `AZQInsights/CHANGELOG_AND_BUGS.md`, `CommonChartKit/FEATURES_SPEC.md`) in the same iteration.
3. **Required Fields**: `ID (TRK-XXX)`, `Timestamp (IST)`, `App`, `Type`, `Summary / User Request`, `Action Taken / Root Cause & Fix`, `Created / Enhanced`, `Status (OPEN / IN_PROGRESS / ENHANCED / CLOSED)`.
4. **Backup Before Reset/Restart**: Always preserve data via `CommonChartKit.backup_manager.dump_all()` before any reset or server restart.
