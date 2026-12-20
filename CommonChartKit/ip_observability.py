"""Shared Per-IP Request Observability, Interval Frequency & Sliding-Window Rate Limiter."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import threading
import time
from collections import deque
from datetime import datetime, timedelta, timezone
from typing import Any, Deque, Dict, List, Optional

from fastapi import Request
from fastapi.responses import JSONResponse

_IST = timezone(timedelta(hours=5, minutes=30))
_LOCK = threading.Lock()

_RATE_LIMIT_CFG: Dict[str, Any] = {
    "enabled": True,
    "max_requests": 120,
    "window_seconds": 60,
}

_IP_STATS: Dict[str, Dict[str, Any]] = {}


def extract_client_ip(request: Request) -> str:
    """Resolve client IP honoring X-Forwarded-For / X-Real-IP headers."""
    xff = request.headers.get("x-forwarded-for", "").strip()
    if xff:
        return xff.split(",")[0].strip()
    xri = request.headers.get("x-real-ip", "").strip()
    if xri:
        return xri
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def get_rate_limit_config() -> Dict[str, Any]:
    with _LOCK:
        return dict(_RATE_LIMIT_CFG)


def update_rate_limit_config(
    enabled: Optional[bool] = None,
    max_requests: Optional[int] = None,
    window_seconds: Optional[int] = None,
) -> Dict[str, Any]:
    with _LOCK:
        if enabled is not None:
            _RATE_LIMIT_CFG["enabled"] = bool(enabled)
        if max_requests is not None:
            _RATE_LIMIT_CFG["max_requests"] = max(5, min(10000, int(max_requests)))
        if window_seconds is not None:
            _RATE_LIMIT_CFG["window_seconds"] = max(5, min(3600, int(window_seconds)))
        return dict(_RATE_LIMIT_CFG)


def reset_ip_observability() -> None:
    with _LOCK:
        _IP_STATS.clear()


def _prune(dq: Deque[float], cutoff: float) -> None:
    while dq and dq[0] < cutoff:
        dq.popleft()


def check_and_record_ip(
    ip: str,
    method: str,
    path: str,
    exempt_limit: bool = False,
) -> Dict[str, Any]:
    """Check sliding-window rate limit for IP and record request timestamp."""
    now = time.time()
    with _LOCK:
        st = _IP_STATS.setdefault(
            ip,
            {
                "ip": ip,
                "total_requests": 0,
                "rate_limited_count": 0,
                "total_latency_ms": 0.0,
                "last_seen_ts": now,
                "last_seen_ist": "",
                "last_method": method,
                "last_path": path,
                "last_status": 200,
                "timestamps_10s": deque(),
                "timestamps_win": deque(),
            },
        )
        win_sec = int(_RATE_LIMIT_CFG["window_seconds"])
        max_req = int(_RATE_LIMIT_CFG["max_requests"])
        enabled = bool(_RATE_LIMIT_CFG["enabled"])

        _prune(st["timestamps_10s"], now - 10.0)
        _prune(st["timestamps_win"], now - win_sec)

        st["total_requests"] += 1
        st["last_seen_ts"] = now
        st["last_seen_ist"] = datetime.fromtimestamp(now, tz=_IST).strftime("%Y-%m-%d %H:%M:%S IST")
        st["last_method"] = method.upper()
        st["last_path"] = path

        limited = enabled and (not exempt_limit) and (len(st["timestamps_win"]) >= max_req)
        if limited:
            st["rate_limited_count"] += 1
            st["last_status"] = 429
            oldest = st["timestamps_win"][0] if st["timestamps_win"] else now
            retry_after = max(1, int(win_sec - (now - oldest)))
            return {
                "allowed": False,
                "retry_after": retry_after,
                "limit": max_req,
                "remaining": 0,
                "window_seconds": win_sec,
            }

        if not exempt_limit:
            st["timestamps_10s"].append(now)
            st["timestamps_win"].append(now)
        remaining = max(0, max_req - len(st["timestamps_win"]))
        return {
            "allowed": True,
            "retry_after": 0,
            "limit": max_req,
            "remaining": remaining,
            "window_seconds": win_sec,
        }


def finalize_ip_record(ip: str, status_code: int, latency_ms: float) -> None:
    with _LOCK:
        st = _IP_STATS.get(ip)
        if st:
            st["last_status"] = int(status_code)
            st["total_latency_ms"] += float(latency_ms)


def get_ip_observability_snapshot() -> Dict[str, Any]:
    now = time.time()
    with _LOCK:
        win_sec = int(_RATE_LIMIT_CFG["window_seconds"])
        max_req = int(_RATE_LIMIT_CFG["max_requests"])
        rows: List[Dict[str, Any]] = []
        for st in _IP_STATS.values():
            _prune(st["timestamps_10s"], now - 10.0)
            _prune(st["timestamps_win"], now - win_sec)
            c10 = len(st["timestamps_10s"])
            cwin = len(st["timestamps_win"])
            tot = st["total_requests"]
            avg_ms = round(st["total_latency_ms"] / tot, 2) if tot else 0.0
            freq_rpm = round((cwin / win_sec) * 60.0, 2) if win_sec else 0.0
            rows.append(
                {
                    "ip": st["ip"],
                    "total_requests": tot,
                    "req_10s": c10,
                    "req_window": cwin,
                    "freq_per_min": freq_rpm,
                    "rate_limited_count": st["rate_limited_count"],
                    "avg_latency_ms": avg_ms,
                    "last_method": st["last_method"],
                    "last_path": st["last_path"],
                    "last_status": st["last_status"],
                    "last_seen_ist": st["last_seen_ist"],
                    "utilization_pct": round((cwin / max_req) * 100.0, 1) if max_req else 0.0,
                }
            )
        rows.sort(key=lambda r: (r["req_window"], r["total_requests"]), reverse=True)
        return {
            "rate_limit": dict(_RATE_LIMIT_CFG),
            "unique_ips": len(rows),
            "total_requests": sum(r["total_requests"] for r in rows),
            "total_rate_limited": sum(r["rate_limited_count"] for r in rows),
            "ips": rows,
        }


def is_public_restricted_mode() -> bool:
    return os.getenv("AZQ_PUBLIC_PROD", "").strip() == "1" or os.getenv("VERCEL", "").strip() == "1"


def _sign_admin_cookie(secret: str, exp_ts: str) -> str:
    sig = hmac.new(secret.encode("utf-8"), exp_ts.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{exp_ts}.{sig}"


def is_admin_request(request: Request) -> bool:
    client_ip = extract_client_ip(request)
    raw_ips = os.getenv("AZQ_ADMIN_IPS", "").strip()
    allowlist = {x.strip() for x in raw_ips.split(",") if x.strip()}
    if not is_public_restricted_mode():
        # Local dev mode: allow loopback + any explicitly configured admin IPs
        if client_ip in {"127.0.0.1", "::1", "testclient", "unknown"} or client_ip in allowlist:
            return True
    if allowlist and client_ip in allowlist:
        return True
    # Optional fallback only if AZQ_ADMIN_KEY is explicitly provided via header/cookie
    secret = os.getenv("AZQ_ADMIN_KEY", "").strip()
    if secret:
        hdr = (request.headers.get("X-AZQ-Admin-Key") or "").strip()
        if hdr and hmac.compare_digest(hdr, secret):
            return True
        ck = (request.cookies.get("azq_admin") or "").strip()
        if "." in ck:
            exp_ts, _ = ck.split(".", 1)
            if exp_ts.isdigit() and int(exp_ts) > int(time.time()):
                if hmac.compare_digest(ck, _sign_admin_cookie(secret, exp_ts)):
                    return True
    return False


async def ip_observability_middleware(request: Request, call_next):
    """FastAPI HTTP middleware for per-IP tracking, sliding-window rate limiting & exclusive admin gating."""
    path = request.url.path

    if path == "/api/v1/azq/admin/status":
        return JSONResponse({
            "restricted_mode": is_public_restricted_mode(),
            "admin_unlocked": is_admin_request(request),
        })

    if path == "/api/v1/azq/admin/unlock" and request.method == "POST":
        secret = os.getenv("AZQ_ADMIN_KEY", "").strip()
        try:
            body = json.loads((await request.body()).decode("utf-8") or "{}")
        except Exception:
            body = {}
        key = str(body.get("key") or "").strip()
        if not secret or not hmac.compare_digest(key, secret):
            return JSONResponse(status_code=403, content={"detail": "Invalid admin key"})
        exp_ts = str(int(time.time()) + 14400)
        resp = JSONResponse({"status": "unlocked", "admin_unlocked": True})
        resp.set_cookie(
            key="azq_admin",
            value=_sign_admin_cookie(secret, exp_ts),
            httponly=True,
            secure=(request.url.scheme == "https"),
            samesite="strict",
            max_age=14400,
            path="/",
        )
        return resp

    if is_public_restricted_mode() and not is_admin_request(request):
        if (
            path.startswith("/api/v1/azq/observability")
            or "/universe" in path
            or "/monitor/" in path
            or "/config/source" in path
        ):
            return JSONResponse(status_code=403, content={"detail": "Restricted admin-only endpoint"})

    if path == "/api/v1/azq/observability/ips":
        return JSONResponse(get_ip_observability_snapshot())

    if path == "/api/v1/azq/observability/rate-limit" and request.method == "POST":
        try:
            body = json.loads((await request.body()).decode("utf-8") or "{}")
        except Exception:
            body = {}
        cfg = update_rate_limit_config(
            enabled=body.get("enabled"),
            max_requests=body.get("max_requests"),
            window_seconds=body.get("window_seconds"),
        )
        return JSONResponse({"status": "ok", "rate_limit": cfg})

    if path.startswith("/api/v1/azq/observability"):
        return await call_next(request)
    ip = extract_client_ip(request)
    exempt = path.startswith("/static/") or path in ("/health", "/", "/suite", "/screener")
    t0 = time.perf_counter()
    gate = check_and_record_ip(ip, request.method, path, exempt_limit=exempt)
    if not gate["allowed"]:
        return JSONResponse(
            status_code=429,
            content={
                "detail": f"Rate limit exceeded for IP {ip} ({gate['limit']} req / {gate['window_seconds']}s)",
                "retry_after": gate["retry_after"],
            },
            headers={
                "Retry-After": str(gate["retry_after"]),
                "X-RateLimit-Limit": str(gate["limit"]),
                "X-RateLimit-Remaining": "0",
            },
        )
    response = await call_next(request)
    ms = (time.perf_counter() - t0) * 1000.0
    finalize_ip_record(ip, response.status_code, ms)
    response.headers["X-Client-IP"] = ip
    response.headers["X-RateLimit-Limit"] = str(gate["limit"])
    response.headers["X-RateLimit-Remaining"] = str(gate["remaining"])
    return response
