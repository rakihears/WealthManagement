"""
Kotak Neo Trade API v2 Strict Read-Only REST Client.

Implements the two-step TOTP + MPIN authentication flow and all read-only
portfolio, order-book, trade-book, limits, margin-check, and market-data
endpoints, guarded by AZQInsights/lib/agent_guardrails.py.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from typing import Any, Dict, Optional

import httpx

from AZQInsights.lib.agent_guardrails import enforce_tool_policy, load_config
from AZQInsights.lib.api_monitor import record_api_call


class KotakNeoAuthError(RuntimeError):
    """Raised when Kotak Neo credentials or session tokens are missing/invalid."""


@dataclass
class KotakNeoSession:
    consumer_key: str = field(default_factory=lambda: os.getenv("KOTAK_CONSUMER_KEY", ""))
    base_url: str = field(
        default_factory=lambda: os.getenv("KOTAK_BASE_URL", load_config()["rest_api"]["base_url"])
    )
    neo_fin_key: str = field(
        default_factory=lambda: os.getenv("KOTAK_NEO_FIN_KEY", load_config()["rest_api"]["neo_fin_key"])
    )
    view_token: str = ""
    view_sid: str = ""
    auth_token: str = field(default_factory=lambda: os.getenv("KOTAK_AUTH_TOKEN", ""))
    sid: str = field(default_factory=lambda: os.getenv("KOTAK_SID", ""))
    ucc: str = field(default_factory=lambda: os.getenv("KOTAK_UCC", ""))

    @property
    def is_authenticated(self) -> bool:
        return bool(self.auth_token and ((self.consumer_key and self.sid) or self.direct_token_only))

    direct_token_only: bool = False

    def status_dict(self) -> Dict[str, Any]:
        return {
            "authenticated": self.is_authenticated,
            "auth_mode": "direct_token" if self.direct_token_only else "totp_mpin",
            "has_consumer_key": bool(self.consumer_key),
            "has_view_token": bool(self.view_token),
            "has_auth_token": bool(self.auth_token),
            "has_sid": bool(self.sid),
            "ucc": self.ucc or None,
            "base_url": self.base_url,
            "mode": "strict_read_only",
        }


class KotakNeoRestClient:
    """Async REST client for Kotak Neo Trade API v2 (strict read-only)."""

    def __init__(
        self,
        session: Optional[KotakNeoSession] = None,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ) -> None:
        self.session = session or KotakNeoSession()
        self._transport = transport
        self._timeout = float(load_config()["rest_api"].get("timeout_seconds", 15.0))

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self.session.base_url.rstrip("/"),
            timeout=self._timeout,
            transport=self._transport,
        )

    def _require_consumer_key(self) -> None:
        if not self.session.consumer_key:
            raise KotakNeoAuthError(
                "Missing KOTAK_CONSUMER_KEY. Configure it in environment or session."
            )

    def _require_session(self, path: str = "") -> None:
        if not self.session.direct_token_only:
            self._require_consumer_key()
        if not self.session.is_authenticated:
            raise KotakNeoAuthError(
                "Kotak Neo session is not authenticated. Complete totp_login + totp_validate or token_connect first."
            )
        if path.startswith(("/portfolio/", "/quick/")) and not self.session.sid:
            raise KotakNeoAuthError(
                "Portfolio, Positions & Open Orders require TOTP + MPIN login (or both Auth + Sid + Base URL). "
                "Market Quotes work with Consumer Key alone."
            )

    def _auth_headers(self) -> Dict[str, str]:
        auth_val = self.session.consumer_key or self.session.auth_token
        headers = {
            "Authorization": auth_val,
            "Auth": self.session.auth_token,
            "neo-fin-key": self.session.neo_fin_key,
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        if self.session.sid:
            headers["Sid"] = self.session.sid
        return headers

    def set_token_session(
        self,
        auth_token: str,
        sid: str = "",
        consumer_key: str = "",
        base_url: str = "",
        caller: str = "rest_api",
    ) -> Dict[str, Any]:
        """Alternate quick-connect using an existing Kotak Neo token."""
        enforce_tool_policy("session", "totp_validate", caller=caller)
        if not auth_token.strip():
            raise KotakNeoAuthError("auth_token cannot be empty.")
        self.session.auth_token = auth_token.strip()
        if sid.strip():
            self.session.sid = sid.strip()
        if consumer_key.strip():
            self.session.consumer_key = consumer_key.strip()
        if base_url.strip():
            self.session.base_url = base_url.strip()
        self.session.direct_token_only = not (self.session.consumer_key and self.session.sid)
        return self.session.status_dict()

    async def totp_login(
        self, mobile_number: str, ucc: str, totp: str, caller: str = "rest_api"
    ) -> Dict[str, Any]:
        enforce_tool_policy("session", "totp_login", caller=caller)
        self._require_consumer_key()
        headers = {
            "Authorization": self.session.consumer_key,
            "neo-fin-key": self.session.neo_fin_key,
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        payload = {"mobileNumber": mobile_number, "ucc": ucc, "totp": totp}
        async with self._client() as client:
            resp = await client.post("/login/1.0/tradeApiLogin", headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()

        inner = data.get("data", data)
        self.session.view_token = inner.get("token", "")
        self.session.view_sid = inner.get("sid", "")
        self.session.ucc = ucc
        if inner.get("baseUrl"):
            self.session.base_url = inner["baseUrl"]
        return {"status": "view_token_issued", "ucc": ucc, "has_view_token": bool(self.session.view_token)}

    async def totp_validate(self, mpin: str, caller: str = "rest_api") -> Dict[str, Any]:
        enforce_tool_policy("session", "totp_validate", caller=caller)
        self._require_consumer_key()
        if not self.session.view_token or not self.session.view_sid:
            raise KotakNeoAuthError("Missing view_token/view_sid. Run totp_login before totp_validate.")
        headers = {
            "Authorization": self.session.consumer_key,
            "neo-fin-key": self.session.neo_fin_key,
            "Auth": self.session.view_token,
            "sid": self.session.view_sid,
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        async with self._client() as client:
            resp = await client.post("/login/1.0/tradeApiValidate", headers=headers, json={"mpin": mpin})
            resp.raise_for_status()
            data = resp.json()

        inner = data.get("data", data)
        self.session.auth_token = inner.get("token", "")
        self.session.sid = inner.get("sid", "")
        if inner.get("baseUrl"):
            self.session.base_url = inner["baseUrl"]
        return self.session.status_dict()

    def session_status(self, caller: str = "rest_api") -> Dict[str, Any]:
        enforce_tool_policy("session", "status", caller=caller)
        return self.session.status_dict()

    def logout(self, caller: str = "rest_api") -> Dict[str, Any]:
        enforce_tool_policy("session", "logout", caller=caller)
        self.session.view_token = ""
        self.session.view_sid = ""
        self.session.auth_token = ""
        self.session.sid = ""
        return {"status": "logged_out", "authenticated": False}

    async def _get(self, path: str, params: Optional[Dict[str, Any]] = None, caller: str = "rest_api") -> Any:
        self._require_session(path)
        full_url = f"{self.session.base_url.rstrip('/')}{path}"
        t0 = time.perf_counter()
        status_code: Optional[int] = None
        err_msg: Optional[str] = None
        try:
            async with self._client() as client:
                resp = await client.get(path, headers=self._auth_headers(), params=params)
                status_code = resp.status_code
                resp.raise_for_status()
                return resp.json()
        except Exception as exc:
            err_msg = str(exc)
            raise
        finally:
            record_api_call(
                "GET",
                full_url,
                status_code,
                (time.perf_counter() - t0) * 1000.0,
                caller=caller,
                source="kotak_neo",
                error=err_msg,
            )

    async def _post(self, path: str, payload: Optional[Dict[str, Any]] = None, caller: str = "rest_api") -> Dict[str, Any]:
        self._require_session(path)
        full_url = f"{self.session.base_url.rstrip('/')}{path}"
        t0 = time.perf_counter()
        status_code: Optional[int] = None
        err_msg: Optional[str] = None
        try:
            async with self._client() as client:
                resp = await client.post(path, headers=self._auth_headers(), json=payload or {})
                status_code = resp.status_code
                resp.raise_for_status()
                return resp.json()
        except Exception as exc:
            err_msg = str(exc)
            raise
        finally:
            record_api_call(
                "POST",
                full_url,
                status_code,
                (time.perf_counter() - t0) * 1000.0,
                caller=caller,
                source="kotak_neo",
                error=err_msg,
            )

    async def get_holdings(self, caller: str = "rest_api") -> Dict[str, Any]:
        enforce_tool_policy("portfolio", "holdings", caller=caller)
        return await self._get("/portfolio/v1/holdings")

    async def get_positions(self, caller: str = "rest_api") -> Dict[str, Any]:
        enforce_tool_policy("portfolio", "positions", caller=caller)
        return await self._get("/quick/user/positions")

    async def get_limits(
        self, segment: str = "ALL", exchange: str = "ALL", product: str = "ALL", caller: str = "rest_api"
    ) -> Dict[str, Any]:
        enforce_tool_policy("portfolio", "limits", caller=caller)
        return await self._post(
            "/quick/user/limits",
            {"seg": segment, "exch": exchange, "prod": product},
        )

    async def check_margin(self, payload: Dict[str, Any], caller: str = "rest_api") -> Dict[str, Any]:
        enforce_tool_policy("portfolio", "margin_check", caller=caller)
        return await self._post("/quick/user/check-margin", payload)

    async def get_orders(self, caller: str = "rest_api") -> Dict[str, Any]:
        enforce_tool_policy("orders", "list", caller=caller)
        return await self._get("/quick/user/orders")

    async def get_order_detail(self, order_number: str, caller: str = "rest_api") -> Dict[str, Any]:
        enforce_tool_policy("orders", "history", caller=caller)
        return await self._get(f"/quick/user/orders/{order_number}")

    async def get_order_history(self, order_number: str, caller: str = "rest_api") -> Dict[str, Any]:
        enforce_tool_policy("orders", "history", caller=caller)
        return await self._post("/quick/order/history", {"nOrdNo": order_number})

    async def get_trades(self, caller: str = "rest_api") -> Dict[str, Any]:
        enforce_tool_policy("orders", "trades", caller=caller)
        return await self._get("/quick/user/trades")

    async def get_quotes(
        self,
        exchange_segment: str,
        symbol: str,
        filter_name: str = "all",
        caller: str = "rest_api",
    ) -> Any:
        enforce_tool_policy("market", "quotes", caller=caller)
        path = f"/script-details/1.0/quotes/neosymbol/{exchange_segment}|{symbol}/{filter_name}"
        return await self._get(path)

    async def get_quotes_batch(
        self,
        queries: list[str],
        filter_name: str = "all",
        caller: str = "rest_api",
    ) -> Any:
        enforce_tool_policy("market", "quotes", caller=caller)
        joined = ",".join(queries)
        path = f"/script-details/1.0/quotes/neosymbol/{joined}/{filter_name}"
        return await self._get(path)

    async def get_scrip_master(self, caller: str = "rest_api") -> Dict[str, Any]:
        enforce_tool_policy("market", "scrip_master", caller=caller)
        return await self._get("/script-details/1.0/masterscrip/file-paths")
