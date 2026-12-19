# Mandatory Project Tracking & Pre-Restart Backup Rule

1. **Always Log Every Query & Change**: For every user request that results in an investigation, bug fix, feature, enhancement, or config change, update `d:\Data\WealthManagement\PROJECT_TRACKER.md` **before** sending the final response—never wait to be asked.
2. **Required Fields**: `ID (TRK-XXX)`, `Timestamp (IST)`, `App`, `Type`, `Summary / User Request`, `Action Taken / Root Cause & Fix`, `Created / Enhanced`, `Status (OPEN / IN_PROGRESS / ENHANCED / CLOSED)`.
3. **Backup Before Reset/Restart**: Always preserve data via `CommonChartKit.backup_manager.dump_all()` before any reset or server restart.
