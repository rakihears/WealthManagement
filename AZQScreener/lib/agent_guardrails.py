"""
Runtime AI Guardrail & Security Audit Logger for AZQScreener.

Enforces the machine-readable policy in AZQScreener/config/kite_mcp_config.json
before any tool or agent action executes, and logs every check/block to
AZQScreener/logs/security_audit.jsonl.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

KITE_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = KITE_ROOT / "config" / "kite_mcp_config.json"
AUDIT_LOG_PATH = KITE_ROOT / "logs" / "security_audit.jsonl"


class GuardrailViolation(PermissionError):
    """Raised when an AI/agent call violates the AZQScreener zero-transaction policy."""


def _log_audit(event: Dict[str, Any]) -> None:
    AUDIT_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    record = {"ts": datetime.now(timezone.utc).isoformat(), **event}
    with AUDIT_LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")


def enforce_tool_policy(tool: str, mode: str, caller: str = "agent") -> None:
    """Validate (tool, mode) against AZQScreener/config/kite_mcp_config.json."""
    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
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
