"""
Kotak Neo MCP Integration Bridge.

Provides:
1. Client configuration & connection metadata for both the official remote
   Kotak Neo MCP server (`https://neo.kotaksecurities.com/mcp-server/mcp`)
   and the local strict-read-only AZQInsights server (`AZQInsights.mcp_server`).
2. Guardrail-enforced JSON-RPC / Streamable-HTTP tool invocation so AI agents
   can read all Kotak Neo data while mutation tools remain strictly blocked.
"""

from __future__ import annotations

import json
import time
from typing import Any, Dict, List, Optional

import httpx

from AZQInsights.lib.agent_guardrails import (
    KOTAK_ROOT,
    enforce_mcp_tool_name,
    enforce_tool_policy,
    load_config,
)
from AZQInsights.lib.api_monitor import record_api_call

MCP_CLIENT_CONFIG_PATH = KOTAK_ROOT / "config" / "mcp_client_config.json"
MCP_TOOLS_SCHEMA_PATH = KOTAK_ROOT / "schemas" / "mcp_tools.json"


class AZQInsightsBridge:
    """Bridge for inspecting and invoking Kotak Neo MCP tools safely."""

    def __init__(self, transport: Optional[httpx.AsyncBaseTransport] = None) -> None:
        self._transport = transport

    def get_config_snippet(self, caller: str = "mcp_bridge") -> Dict[str, Any]:
        enforce_tool_policy("mcp_bridge", "config_snippet", caller=caller)
        cfg = json.loads(MCP_CLIENT_CONFIG_PATH.read_text(encoding="utf-8"))
        policy = load_config()
        return {
            "remote_url": policy["mcp"]["remote_url"],
            "local_server": policy["mcp"]["local_server_name"],
            "mode": policy["mode"],
            "mcp_client_config": cfg,
        }

    def list_readonly_tools(self, caller: str = "mcp_bridge") -> List[Dict[str, Any]]:
        enforce_tool_policy("mcp_bridge", "list_tools", caller=caller)
        schema = json.loads(MCP_TOOLS_SCHEMA_PATH.read_text(encoding="utf-8"))
        return [t for t in schema.get("tools", []) if t.get("readonly") is True]

    async def call_remote_tool(
        self,
        tool_name: str,
        arguments: Optional[Dict[str, Any]] = None,
        bearer_token: Optional[str] = None,
        caller: str = "mcp_bridge",
    ) -> Dict[str, Any]:
        """Invoke a read-only tool on the remote Kotak Neo MCP endpoint via JSON-RPC."""
        enforce_mcp_tool_name(tool_name, caller=caller)
        remote_url = load_config()["mcp"]["remote_url"]
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if bearer_token:
            headers["Authorization"] = f"Bearer {bearer_token}"

        rpc_payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": tool_name, "arguments": arguments or {}},
        }
        t0 = time.perf_counter()
        status_code: Optional[int] = None
        err_msg: Optional[str] = None
        try:
            async with httpx.AsyncClient(timeout=20.0, transport=self._transport) as client:
                resp = await client.post(remote_url, headers=headers, json=rpc_payload)
                status_code = resp.status_code
                resp.raise_for_status()
                return resp.json()
        except Exception as exc:
            err_msg = str(exc)
            raise
        finally:
            record_api_call(
                "MCP",
                f"{remote_url}#{tool_name}",
                status_code,
                (time.perf_counter() - t0) * 1000.0,
                caller=caller,
                source="kotak_neo_mcp",
                error=err_msg,
            )
