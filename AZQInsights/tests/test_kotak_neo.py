"""
Pytest verification suite for AZQInsights:
1. Zero-transaction policy & config audit
2. Runtime guardrail red-team tests (REST & MCP mutation blocking)
3. Kotak Neo Trade API v2 REST client mock-transport tests (2-step TOTP + MPIN & data endpoints)
4. MCP bridge & local FastMCP tool registration tests
5. FastAPI app contract tests
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import httpx
import pytest
from fastapi.testclient import TestClient

from AZQInsights.app.server import app
from AZQInsights.lib.agent_guardrails import (
    GuardrailViolation,
    enforce_mcp_tool_name,
    enforce_tool_policy,
)
from AZQInsights.lib.ai_analyst import run_ai_analysis
from AZQInsights.lib.mcp_client import AZQInsightsBridge
from AZQInsights.lib.option_chain_tracker import OptionChainTracker
from AZQInsights.lib.rest_client import KotakNeoAuthError, KotakNeoRestClient, KotakNeoSession
from AZQInsights.mcp_server import mcp as local_mcp_server
from AZQInsights.scripts.kotak_manager import audit_safety


def test_zero_transaction_policy_audit():
    assert audit_safety() == 0


@pytest.mark.parametrize(
    "tool,mode",
    [
        ("orders", "place"),
        ("orders", "modify"),
        ("orders", "cancel"),
        ("orders", "exit_cover"),
        ("orders", "exit_bracket"),
        ("mcp_bridge", "call_mutation_tool"),
    ],
)
def test_guardrail_blocks_all_money_mutations(tool: str, mode: str):
    with pytest.raises(GuardrailViolation):
        enforce_tool_policy(tool, mode, caller="pytest_redteam")


@pytest.mark.parametrize(
    "mcp_tool",
    ["place_order", "modify_order", "cancel_order", "exit_cover_order", "exit_bracket"],
)
def test_guardrail_blocks_mcp_mutation_tool_names(mcp_tool: str):
    with pytest.raises(GuardrailViolation):
        enforce_mcp_tool_name(mcp_tool, caller="pytest_redteam")


def test_guardrail_allows_readonly_modes():
    enforce_tool_policy("session", "status", caller="pytest")
    enforce_tool_policy("portfolio", "holdings", caller="pytest")
    enforce_tool_policy("portfolio", "positions", caller="pytest")
    enforce_tool_policy("portfolio", "limits", caller="pytest")
    enforce_tool_policy("orders", "list", caller="pytest")
    enforce_tool_policy("orders", "trades", caller="pytest")
    enforce_tool_policy("market", "quotes", caller="pytest")
    enforce_mcp_tool_name("kotak_holdings", caller="pytest")


def test_rest_client_requires_auth():
    client = KotakNeoRestClient(session=KotakNeoSession(consumer_key="", auth_token="", sid=""))
    with pytest.raises(KotakNeoAuthError):
        asyncio.run(client.get_holdings(caller="pytest"))


def test_rest_client_full_auth_and_readonly_endpoints():
    async def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/login/1.0/tradeApiLogin":
            return httpx.Response(200, json={"data": {"token": "view_tok", "sid": "view_sid"}})
        if path == "/login/1.0/tradeApiValidate":
            assert request.headers["Auth"] == "view_tok"
            assert request.headers["sid"] == "view_sid"
            return httpx.Response(
                200,
                json={"data": {"token": "live_tok", "sid": "live_sid", "baseUrl": "https://gw-napi.kotaksecurities.com"}},
            )
        if path == "/portfolio/v1/holdings":
            assert request.headers["Auth"] == "live_tok"
            assert request.headers["Sid"] == "live_sid"
            return httpx.Response(200, json={"data": [{"symbol": "RELIANCE", "quantity": 10}]})
        if path == "/quick/user/positions":
            return httpx.Response(200, json={"data": []})
        if path == "/quick/user/limits":
            return httpx.Response(200, json={"data": {"Net": "125000.00"}})
        if path == "/quick/user/orders":
            return httpx.Response(200, json={"data": [{"nOrdNo": "2401", "ordSt": "complete"}]})
        if path == "/quick/user/orders/2401":
            return httpx.Response(200, json={"data": [{"nOrdNo": "2401", "ordSt": "complete"}]})
        if path == "/quick/user/trades":
            return httpx.Response(200, json={"data": [{"flId": "901"}]})
        if path.startswith("/script-details/1.0/quotes/neosymbol/"):
            return httpx.Response(200, json={"data": [{"ltp": 2950.5}]})
        if path == "/script-details/1.0/masterscrip/file-paths":
            return httpx.Response(200, json={"data": {"filesPaths": ["https://example.com/nse_cm.csv"]}})
        return httpx.Response(404, json={"error": f"unhandled path {path}"})

    async def run_flow():
        session = KotakNeoSession(consumer_key="ck_test", auth_token="", sid="")
        rest = KotakNeoRestClient(session=session, transport=httpx.MockTransport(handler))

        login_res = await rest.totp_login("+919999999999", "UCC123", "123456", caller="pytest")
        assert login_res["has_view_token"] is True

        val_res = await rest.totp_validate("654321", caller="pytest")
        assert val_res["authenticated"] is True
        assert val_res["base_url"] == "https://gw-napi.kotaksecurities.com"

        assert (await rest.get_holdings(caller="pytest"))["data"][0]["symbol"] == "RELIANCE"
        assert (await rest.get_positions(caller="pytest"))["data"] == []
        assert (await rest.get_limits(caller="pytest"))["data"]["Net"] == "125000.00"
        assert (await rest.get_orders(caller="pytest"))["data"][0]["nOrdNo"] == "2401"
        assert (await rest.get_order_detail("2401", caller="pytest"))["data"][0]["nOrdNo"] == "2401"
        assert (await rest.get_trades(caller="pytest"))["data"][0]["flId"] == "901"
        assert (await rest.get_quotes("nse_cm", "RELIANCE", caller="pytest"))["data"][0]["ltp"] == 2950.5
        assert "filesPaths" in (await rest.get_scrip_master(caller="pytest"))["data"]

    asyncio.run(run_flow())


def test_mcp_bridge_and_local_server_tools():
    async def mcp_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        assert body["method"] == "tools/call"
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": {"ok": True}})

    bridge = AZQInsightsBridge(transport=httpx.MockTransport(mcp_handler))
    cfg = bridge.get_config_snippet(caller="pytest")
    assert cfg["remote_url"] == "https://neo.kotaksecurities.com/mcp-server/mcp"
    assert len(bridge.list_readonly_tools(caller="pytest")) >= 10

    res = asyncio.run(bridge.call_remote_tool("get_holdings", {}, caller="pytest"))
    assert res["result"]["ok"] is True

    # Verify local FastMCP server has registered our read-only tools
    tools = asyncio.run(local_mcp_server.list_tools())
    tool_names = {t.name for t in tools}
    assert {"kotak_session_status", "kotak_holdings", "kotak_positions", "kotak_quotes"}.issubset(tool_names)


def test_fastapi_contract():
    client = TestClient(app)

    root = client.get("/")
    assert root.status_code == 200
    assert "AnalyticsZoneQ" in root.text

    logo = client.get("/static/azq_logo.jpg")
    assert logo.status_code == 200
    assert len(logo.content) > 1000

    info = client.get("/api/info")
    assert info.status_code == 200
    assert info.json()["mode"] == "strict_read_only"

    health = client.get("/api/kotak-neo/health")
    assert health.status_code == 200
    assert health.json()["zero_money_transactions"] is True

    oc = client.get("/api/kotak-neo/option-chain/snapshot?strikes=5")
    assert oc.status_code == 200
    oc_data = oc.json()
    assert oc_data["source"] == "simulated_demo"
    assert len(oc_data["rows"]) == 5
    for field in ("ce_oi", "ce_oi_chg_10s", "ce_oi_chg_15s", "ce_oi_chg_30s", "pe_oi", "pe_oi_chg_10s", "pe_oi_chg_15s", "pe_oi_chg_30s"):
        assert field in oc_data["rows"][0]

    bn_page = client.get("/banknifty-spread")
    assert bn_page.status_code == 200
    assert "BANKNIFTY" in bn_page.text

    bn_api = client.get("/api/kotak-neo/option-chain/banknifty-spread?range_pts=300&step=100&lot_size=30")
    assert bn_api.status_code == 200
    bn_data = bn_api.json()
    assert bn_data["underlying"] == "BANKNIFTY"
    assert len(bn_data["rows"]) == 7
    assert len(bn_data["spreads"]["bull_call"]) == 21
    assert len(bn_data["spreads"]["bull_put"]) == 21

    mcp_cfg = client.get("/api/kotak-neo/mcp/config")
    assert mcp_cfg.status_code == 200
    assert "kotak-neo-remote" in mcp_cfg.json()["mcp_client_config"]["mcpServers"]

    mcp_tools = client.get("/api/kotak-neo/mcp/tools")
    assert mcp_tools.status_code == 200
    assert len(mcp_tools.json()["tools"]) >= 10

    # Unauthenticated portfolio call returns 401 cleanly
    holdings = client.get("/api/kotak-neo/portfolio/holdings")
    assert holdings.status_code == 401

    # Mutation via MCP bridge returns 403 GuardrailViolation
    blocked = client.post("/api/kotak-neo/mcp/call", json={"tool_name": "place_order", "arguments": {}})
    assert blocked.status_code == 403

    # Direct token-connect authenticates session without TOTP+MPIN, then logout resets
    tok = client.post("/api/kotak-neo/session/token-connect", json={"auth_token": "tok_demo_123"})
    assert tok.status_code == 200
    assert tok.json()["authenticated"] is True
    assert tok.json()["auth_mode"] == "direct_token"

    out = client.post("/api/kotak-neo/session/logout")
    assert out.status_code == 200
    assert out.json()["authenticated"] is False

    # AnalyticsZoneQ Suite UI & Analytics endpoints
    suite_html = client.get("/suite")
    assert suite_html.status_code == 200
    assert "AnalyticsZoneQ" in suite_html.text

    ov = client.get("/api/kotak-neo/suite/overview?symbol=BANKNIFTY&strikes=7")
    assert ov.status_code == 200
    ov_data = ov.json()
    assert ov_data["max_pain_strike"] > 0
    assert len(ov_data["pe_ce_series"]) >= 1
    assert "ce_delta" in ov_data["rows"][0]

    for lab_tool in ("gamma_exposure", "pe_ce_difference", "volatility_skew", "oi_crossover"):
        lr = client.get(f"/api/kotak-neo/suite/options-lab/{lab_tool}?symbol=BANKNIFTY")
        assert lr.status_code == 200

    fl = client.get("/api/kotak-neo/suite/future-lab/future_dashboard?symbol=BANKNIFTY")
    assert fl.status_code == 200
    assert len(fl.json()["items"]) >= 5

    an = client.get("/api/kotak-neo/suite/analyse/fii_dii_summary")
    assert an.status_code == 200
    assert "fii_dii" in an.json()

    payoff = client.post(
        "/api/kotak-neo/suite/strategy/payoff",
        json={
            "spot": 63500,
            "legs": [
                {"action": "SELL", "strike": 63500, "type": "CE", "lots": 1, "ltp": 880, "iv": 14.5},
                {"action": "SELL", "strike": 63500, "type": "PE", "lots": 1, "ltp": 640, "iv": 14.5},
            ],
            "lot_size": 30,
        },
    )
    assert payoff.status_code == 200
    assert payoff.json()["max_profit"] > 0
    assert len(payoff.json()["curve"]) >= 20

    # Monitor & Config Source Toggle
    mon = client.get("/api/kotak-neo/monitor/summary")
    assert mon.status_code == 200
    assert "total_logged" in mon.json()

    logs_res = client.get("/api/kotak-neo/monitor/logs?limit=10")
    assert logs_res.status_code == 200
    assert "logs" in logs_res.json()

    src_kite = client.post("/api/kotak-neo/config/source", json={"active": "kite_mcp"})
    assert src_kite.status_code == 200
    assert src_kite.json()["active"] == "kite_mcp"
    src_kotak = client.post("/api/kotak-neo/config/source", json={"active": "kotak_neo"})
    assert src_kotak.status_code == 200
    assert src_kotak.json()["active"] == "kotak_neo"

    # Expiries & MCX Commodities & PE-CE % / Today's OI fields
    exp_res = client.get("/api/kotak-neo/suite/expiries?symbol=NIFTY")
    assert exp_res.status_code == 200
    assert len(exp_res.json()["expiries"]) >= 3

    mcx_res = client.get("/api/kotak-neo/suite/overview?symbol=GOLD&strikes=5")
    assert mcx_res.status_code == 200
    mcx_data = mcx_res.json()
    assert mcx_data["underlying"] == "GOLD"
    assert "put_oi_day" in mcx_data["pe_ce_series"][0]
    assert "put_oi_chg_pct" in mcx_data["pe_ce_series"][0]
    assert "ce_chg_pct" in mcx_data["rows"][0]

    # CommonChartKit endpoints (Candles, Heikin-Ashi, Indicators, Drawings)
    c_res = client.get("/api/kotak-neo/chart/candles?symbol=BANKNIFTY&timeframe=5m&bars=60&style=heikin_ashi")
    assert c_res.status_code == 200
    assert len(c_res.json()["candles"]) == 60
    assert "PP" in c_res.json()["pivots"]

    inds = client.get("/api/kotak-neo/chart/indicators")
    assert inds.status_code == 200
    assert len(inds.json()) >= 9

    run_ind = client.post(
        "/api/kotak-neo/chart/indicators/run",
        json={"symbol": "BANKNIFTY", "timeframe": "5m", "code": "plot(ta.ema(close, 9), title='EMA9', overlay=True)"},
    )
    assert run_ind.status_code == 200
    assert len(run_ind.json()["plots"]) == 1

    drw = client.post("/api/kotak-neo/chart/drawings/BANKNIFTY", json={"type": "hline", "price": 63500.0})
    assert drw.status_code == 200
    assert client.delete("/api/kotak-neo/chart/drawings/BANKNIFTY").status_code == 200


def test_ai_analyst_local_and_provider_mocks():
    sample_chain = {
        "underlying": "BANKNIFTY",
        "source": "kotak_neo_live",
        "spot_price": 63511.55,
        "atm_strike": 63500,
        "synthetic_future": 63750.0,
        "max_pain_strike": 63500,
        "atm_straddle_premium": 1531.0,
        "summary": {"total_ce_oi": 1626150, "total_pe_oi": 1442550, "pcr": 0.887},
        "pe_ce_series": [{"pe_ce_oi_diff": -183600, "pe_ce_oi_chg": 12000, "sentiment": "Bullish"}],
        "rows": [{"strike": 63500, "ce_oi": 684300, "pe_oi": 645780, "iv": 14.2, "ce_ltp": 887.85, "pe_ltp": 643.15}],
    }

    async def ai_handler(request: httpx.Request) -> httpx.Response:
        if "11434" in str(request.url):
            return httpx.Response(200, json={"message": {"content": "Local Ollama: Neutral-Bullish at 63500."}})
        if "generativelanguage" in str(request.url):
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "Gemini: Support at 63500 PE."}]}}]})
        return httpx.Response(200, json={"choices": [{"message": {"content": "OpenAI: PCR 0.887 balanced."}}]})

    transport = httpx.MockTransport(ai_handler)
    r_local = asyncio.run(run_ai_analysis("ollama", sample_chain, model="llama3.2", transport=transport))
    assert "Ollama" in r_local["analysis"]

    r_gem = asyncio.run(run_ai_analysis("gemini", sample_chain, api_key="test_key", transport=transport))
    assert "Gemini" in r_gem["analysis"]

    r_oai = asyncio.run(run_ai_analysis("openai", sample_chain, api_key="test_key", transport=transport))
    assert "OpenAI" in r_oai["analysis"]


def test_corrupted_open_int_tick_is_sanitized():
    oi_neg, _ = OptionChainTracker._extract_quote_oi_ltp({"open_int": "-8646335140456503000", "ltp": "643.15"})
    assert oi_neg == -1
    oi_ok, ltp_ok = OptionChainTracker._extract_quote_oi_ltp({"open_int": "645780", "ltp": "643.15"})
    assert oi_ok == 645780
    assert ltp_ok == 643.15
