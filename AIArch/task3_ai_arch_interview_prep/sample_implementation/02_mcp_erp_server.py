# pyright: reportMissingImports=false
"""
Stages 12-13: Standardized MCP Server for ERP (Catalog Read, Cart & Order Write)
paired with Temporal Durable Saga Workflow for Order Fulfillment & Rollback.
"""
from datetime import timedelta
import importlib

FastMCP = importlib.import_module("mcp.server.fastmcp").FastMCP
_temporalio = importlib.import_module("temporalio")
activity, workflow = _temporalio.activity, _temporalio.workflow
Client = importlib.import_module("temporalio.client").Client
RetryPolicy = importlib.import_module("temporalio.common").RetryPolicy

mcp = FastMCP("enterprise-erp-mcp")

# --- TEMPORAL DURABLE ACTIVITIES & SAGA WORKFLOW (Stage 13) ---
@activity.defn
async def reserve_inventory(order_id: str, sku: str, qty: int) -> bool:
    return True  # Calls ERP inventory lock API

@activity.defn
async def release_inventory(order_id: str, sku: str, qty: int) -> None:
    pass  # Compensating rollback activity

@activity.defn
async def charge_payment(order_id: str, user_id: str, amount: float, idempotency_key: str) -> str:
    return f"pay_{idempotency_key[:8]}"

@activity.defn
async def create_shipment(order_id: str, user_id: str) -> str:
    return f"ship_{order_id}"

@workflow.defn
class OrderFulfillmentSaga:
    """Durable workflow surviving pod crashes with compensating rollback on failure."""
    @workflow.run
    async def run(self, order_id: str, user_id: str, sku: str, qty: int, amount: float, idempotency_key: str) -> dict:
        retry = RetryPolicy(maximum_attempts=3, initial_interval=timedelta(seconds=2))
        reserved = await workflow.execute_activity(reserve_inventory, args=[order_id, sku, qty], start_to_close_timeout=timedelta(seconds=15), retry_policy=retry)
        try:
            payment_ref = await workflow.execute_activity(charge_payment, args=[order_id, user_id, amount, idempotency_key], start_to_close_timeout=timedelta(seconds=20), retry_policy=retry)
            shipment_ref = await workflow.execute_activity(create_shipment, args=[order_id, user_id], start_to_close_timeout=timedelta(seconds=20), retry_policy=retry)
            return {"status": "CONFIRMED", "order_id": order_id, "payment_ref": payment_ref, "shipment_ref": shipment_ref}
        except Exception:
            if reserved:
                await workflow.execute_activity(release_inventory, args=[order_id, sku, qty], start_to_close_timeout=timedelta(seconds=15))
            raise

# --- MCP TOOLS (Stage 12: Read vs Write Separation) ---
@mcp.tool()
async def erp_catalog_lookup(sku: str) -> dict:
    """READ-ONLY: Auto-executed by agents to verify stock & live pricing."""
    return {"sku": sku, "in_stock": 14, "unit_price": 1299.00, "currency": "USD"}

@mcp.tool()
async def erp_add_to_cart(user_id: str, sku: str, qty: int, idempotency_key: str) -> dict:
    """STATEFUL WRITE: Stages item in cart with idempotency protection."""
    return {"cart_id": f"cart_{user_id}", "sku": sku, "qty": qty, "idempotency_key": idempotency_key}

@mcp.tool()
async def erp_place_order(user_id: str, sku: str, qty: int, total_amount: float, idempotency_key: str, hitl_confirmed: bool) -> dict:
    """TRANSACTIONAL WRITE: Requires HITL confirmation=True; triggers Temporal Saga."""
    if not hitl_confirmed:
        raise ValueError("Blocked: Explicit Human-in-the-Loop confirmation is required before order commit.")
    temporal_client = await Client.connect("temporal.internal:7233")
    order_id = f"ORD-{idempotency_key[:8]}"
    handle = await temporal_client.start_workflow(
        OrderFulfillmentSaga.run,
        args=[order_id, user_id, sku, qty, total_amount, idempotency_key],
        id=f"order-saga-{idempotency_key}",
        task_queue="erp-order-queue",
    )
    return {"workflow_id": handle.id, "order_id": order_id, "status": "PROCESSING_SAGA"}
