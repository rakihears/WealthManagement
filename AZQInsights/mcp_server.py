"""
Local Strict Read-Only MCP Server for Kotak Neo Trade API v2.

Run via stdio:
    WealthMgmt\\wealth_tracker\\venv\\Scripts\\python.exe -m AZQInsights.mcp_server
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict

from mcp.server.fastmcp import FastMCP

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from AZQInsights.lib.rest_client import KotakNeoRestClient  # noqa: E402

mcp = FastMCP("kotak-neo-readonly")
_client = KotakNeoRestClient()


@mcp.tool()
def kotak_session_status() -> Dict[str, Any]:
    """Return current Kotak Neo REST session authentication status (read-only)."""
    return _client.session_status(caller="mcp_server")


@mcp.tool()
async def kotak_login_totp(mobile_number: str, ucc: str, totp: str) -> Dict[str, Any]:
    """Step 1 of Kotak Neo v2 login: submit mobileNumber, UCC, and 6-digit TOTP."""
    return await _client.totp_login(mobile_number, ucc, totp, caller="mcp_server")


@mcp.tool()
async def kotak_validate_mpin(mpin: str) -> Dict[str, Any]:
    """Step 2 of Kotak Neo v2 login: validate MPIN to obtain active session token & sid."""
    return await _client.totp_validate(mpin, caller="mcp_server")


@mcp.tool()
async def kotak_holdings() -> Dict[str, Any]:
    """Fetch Kotak Neo demat/portfolio holdings."""
    return await _client.get_holdings(caller="mcp_server")


@mcp.tool()
async def kotak_positions() -> Dict[str, Any]:
    """Fetch Kotak Neo open/day positions."""
    return await _client.get_positions(caller="mcp_server")


@mcp.tool()
async def kotak_limits(segment: str = "ALL", exchange: str = "ALL", product: str = "ALL") -> Dict[str, Any]:
    """Fetch Kotak Neo account cash/margin limits."""
    return await _client.get_limits(segment=segment, exchange=exchange, product=product, caller="mcp_server")


@mcp.tool()
async def kotak_margin_check(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Calculate required margin for a hypothetical order (read-only simulation)."""
    return await _client.check_margin(payload, caller="mcp_server")


@mcp.tool()
async def kotak_orders() -> Dict[str, Any]:
    """Fetch Kotak Neo order book (read-only)."""
    return await _client.get_orders(caller="mcp_server")


@mcp.tool()
async def kotak_order_detail(order_number: str) -> Dict[str, Any]:
    """Fetch details for a specific Kotak Neo order via GET /quick/user/orders/{order_no}."""
    return await _client.get_order_detail(order_number, caller="mcp_server")


@mcp.tool()
async def kotak_order_history(order_number: str) -> Dict[str, Any]:
    """Fetch lifecycle history for a specific Kotak Neo order number (read-only)."""
    return await _client.get_order_history(order_number, caller="mcp_server")


@mcp.tool()
async def kotak_trades() -> Dict[str, Any]:
    """Fetch Kotak Neo executed trade book (read-only)."""
    return await _client.get_trades(caller="mcp_server")


@mcp.tool()
async def kotak_quotes(exchange_segment: str, symbol: str, filter_name: str = "all") -> Dict[str, Any]:
    """Fetch live quotes/LTP/OHLC/depth for a Kotak Neo symbol (e.g. nse_cm, RELIANCE)."""
    return await _client.get_quotes(exchange_segment, symbol, filter_name=filter_name, caller="mcp_server")


@mcp.tool()
async def kotak_scrip_master() -> Dict[str, Any]:
    """Fetch Kotak Neo scrip master CSV file paths for all exchanges."""
    return await _client.get_scrip_master(caller="mcp_server")


if __name__ == "__main__":
    mcp.run()
