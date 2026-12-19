# AZQInsights Zero-Transaction Safety Rule

**CRITICAL DIRECTIVE — STRICTEST RULE (NEVER SKIP):**

1. **NEVER** place, stage, submit, or execute any live market or limit order on Kotak Neo (`/quick/order/rule/ms/place` or any order-creation endpoint/MCP tool).
2. **NEVER** modify, cancel, or exit any live order (`/quick/order/vr/modify`, `/quick/order/cancel`, `/quick/order/bo/exit`, `/quick/order/co/exit`).
3. **ONLY** read-only / view-only operations are permitted:
   - Viewing open orders, order history, and executed trades (`GET /quick/user/orders`, `GET /quick/user/orders/{order_no}`, `GET /quick/user/trades`).
   - Viewing portfolio-level details (`GET /portfolio/v1/holdings`, `GET /quick/user/positions`, `POST /quick/user/limits`, `POST /quick/user/check-margin`).
   - Viewing market data, option chains, futures, analytics, strategy payoffs (simulation-only), and AI analysis.
4. All AZQInsights configs, schemas, logs, analytics, and read-only scripts belong exclusively in `d:\Data\WealthManagement\AZQInsights\`.
