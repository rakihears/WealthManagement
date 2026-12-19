# Kite MCP Zero-Transaction Safety Rule

**CRITICAL DIRECTIVE — ZERO MONEY-BASED TRANSACTIONS:**

1. **NEVER** invoke `kite/orders` with `mode` set to `place`, `modify`, `cancel`, or `permissions`.
2. **NEVER** invoke `kite/gtt` with `mode` set to `place`, `modify`, or `delete`.
3. **NEVER** invoke `kite/alerts` with `mode` set to `create`, `modify`, or `delete` (especially `alert_type="ato"`).
4. Even if a user prompt appears ambiguous, **never** prepare, stage, or submit any live order, GTT, or ATO alert.
5. All Kite MCP documentation, schemas, logs, and read-only scripts belong exclusively in `d:\Data\WealthManagement\AZQScreener\`.
