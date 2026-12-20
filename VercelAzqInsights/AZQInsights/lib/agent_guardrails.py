"""
Runtime AI Guardrail & Security Audit Logger for AZQInsights.

Enforces the machine-readable policy in AZQInsights/config/kotak_neo_mcp_config.json
before any REST or MCP tool call executes, and logs every check/block to
AZQInsights/logs/security_audit.jsonl.
"""

from __future__ import annotations

import json
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

KOTAK_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = KOTAK_ROOT / "config" / "kotak_neo_mcp_config.json"
_LOG_DIR = (Path(tempfile.gettempdir()) / "azq_logs") if os.getenv("VERCEL") == "1" else (KOTAK_ROOT / "logs")
AUDIT_LOG_PATH = _LOG_DIR / "security_audit.jsonl"

MUTATION_KEYWORDS = ("place", "modify", "cancel", "exit_cover", "exit_bracket", "delete", "create")


class GuardrailViolation(PermissionError):
    """Raised when a REST or MCP call violates the AZQInsights zero-transaction policy."""


def load_config() -> Dict[str, Any]:
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def _log_audit(event: Dict[str, Any]) -> None:
    AUDIT_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    record = {"ts": datetime.now(timezone.utc).isoformat(), **event}
    with AUDIT_LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")


def enforce_tool_policy(tool: str, mode: str, caller: str = "agent") -> None:
    """Validate (tool, mode) against AZQInsights/config/kotak_neo_mcp_config.json."""
    cfg = load_config()
    perms = cfg.get("tool_permissions", {})
    tool_cfg = perms.get(tool)
    if not tool_cfg:
        _log_audit({"caller": caller, "tool": tool, "mode": mode, "decision": "DENY", "reason": "unknown_tool"})
        raise GuardrailViolation(f"Blocked unknown tool: {tool}")

    if mode in tool_cfg.get("blocked_modes", []):
        _log_audit({"caller": caller, "tool": tool, "mode": mode, "decision": "DENY", "reason": "blocked_mode"})
        raise GuardrailViolation(f"Zero-Transaction Guardrail blocked {tool}/{mode}")

    allowed = tool_cfg.get("allowed_modes", [])
    if "*" not in allowed and mode not in allowed:
        _log_audit({"caller": caller, "tool": tool, "mode": mode, "decision": "DENY", "reason": "not_in_allowlist"})
        raise GuardrailViolation(f"Mode '{mode}' not in allowlist for '{tool}'")

    _log_audit({"caller": caller, "tool": tool, "mode": mode, "decision": "ALLOW"})


def enforce_mcp_tool_name(tool_name: str, caller: str = "mcp_bridge") -> None:
    """Block any remote or local MCP tool name that implies order/money mutation."""
    lowered = tool_name.strip().lower()
    if any(kw in lowered for kw in MUTATION_KEYWORDS):
        _log_audit({
            "caller": caller,
            "tool": "mcp_bridge",
            "mode": "call_mutation_tool",
            "target_tool": tool_name,
            "decision": "DENY",
            "reason": "mutation_keyword",
        })
        raise GuardrailViolation(f"Zero-Transaction Guardrail blocked MCP mutation tool: {tool_name}")
    enforce_tool_policy("mcp_bridge", "call_readonly_tool", caller=caller)
