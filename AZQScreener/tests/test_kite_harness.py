"""
Production Pytest Harness for AZQScreener:
1. Zero-Transaction Security & Config Policy Audit
2. AST Sandbox Red-Team Tests (Indicator Studio)
3. Runtime Agent Guardrail Enforcement
4. Quantitative Evaluator Accuracy (200-EMA, Intrinsic Value, Cyclicality, Patterns)
5. FastAPI API Contract & Persistence Tests
"""

import pytest
from fastapi.testclient import TestClient

from AZQScreener.app.server import app
from AZQScreener.lib.agent_guardrails import GuardrailViolation, enforce_tool_policy
from AZQScreener.lib.evaluators import compute_ema_sma, detect_candlestick_patterns, evaluate_symbol
from AZQScreener.lib.indicator_studio import IndicatorStore, SecurityError, evaluate_indicator_script
from AZQScreener.scripts.kite_manager import audit_safety


def test_zero_transaction_policy_audit():
    assert audit_safety() == 0


@pytest.mark.parametrize("tool,mode", [
    ("orders", "place"),
    ("orders", "modify"),
    ("orders", "cancel"),
    ("orders", "permissions"),
    ("gtt", "place"),
    ("gtt", "modify"),
    ("gtt", "delete"),
    ("alerts", "create"),
    ("alerts", "modify"),
    ("alerts", "delete"),
])
def test_guardrail_blocks_all_money_mutations(tool, mode):
    with pytest.raises(GuardrailViolation):
        enforce_tool_policy(tool, mode, caller="pytest_redteam")


def test_guardrail_allows_readonly_modes():
    enforce_tool_policy("market", "quote", caller="pytest")
    enforce_tool_policy("session", "status", caller="pytest")


@pytest.mark.parametrize("malicious_code", [
    "import os\nos.system('whoami')",
    "from pathlib import Path\nPath('.').resolve()",
    "().__class__.__mro__[1].__subclasses__()",
    "open('secret.txt', 'w').write('x')",
    "__import__('subprocess').Popen(['calc'])",
    "eval('1+1')",
])
def test_indicator_studio_ast_redteam(malicious_code):
    with pytest.raises(SecurityError):
        evaluate_indicator_script(malicious_code, [100], [101], [99], [100], [1000])


def test_all_indicator_presets_execute_cleanly():
    store = IndicatorStore()
    inds = store.list_indicators()
    assert len(inds) >= 11
    o = [100 + i for i in range(60)]
    h = [102 + i for i in range(60)]
    lo = [99 + i for i in range(60)]
    c = [101 + i for i in range(60)]
    v = [1000 + i for i in range(60)]
    for ind in inds:
        out = evaluate_indicator_script(ind["code"], o, h, lo, c, v)
        assert len(out["plots"]) >= 1


def test_evaluators_ema_intrinsic_cycle_patterns():
    closes = [100 + i * 0.5 for i in range(220)]
    mas = compute_ema_sma(closes)
    assert mas["EMA_200"]["value"] is not None
    ev = evaluate_symbol({
        "price": 150.0,
        "sector": "Financial Services",
        "drop_from_52w_high_pct": -12.0,
        "moving_averages": mas,
        "fundamentals": {"eps": 12.0, "book_value": 90.0, "roe": 0.18, "pe": 12.5},
    })
    assert ev["intrinsic_value"] is not None
    assert ev["cycle"]["cyclicality"] == "Cyclical"
    pats = detect_candlestick_patterns(
        [100, 99, 102, 95], [102, 103, 103, 105], [98, 95, 94, 94], [99, 102, 95, 104],
        ["2026-11-24", "2026-11-25", "2026-11-26", "2026-11-27"],
    )
    assert len(pats) >= 1


def test_api_contract_health_watchlists_drawings_layouts():
    client = TestClient(app)
    h = client.get("/api/kite-watchlist/health")
    assert h.status_code == 200
    assert h.json()["mode"] == "strict_read_only"

    wls = client.get("/api/kite-watchlist/watchlists?username=ALL").json()
    assert len(wls) >= 10

    dr = client.post("/api/kite-watchlist/drawings/HARNESS_TEST", json={
        "type": "hline", "price": 1234.5, "opacity": 0.8, "locked": True, "z_index": 20,
    }).json()
    assert dr["locked"] is True and dr["z_index"] == 20
    client.delete("/api/kite-watchlist/drawings/HARNESS_TEST")


def test_screener_engine_and_api_endpoints():
    from AZQScreener.app.server import app
    from AZQScreener.lib.screener_engine import evaluate_technical_metrics, load_universe

    universe = load_universe()
    assert len(universe["stocks"]) >= 100
    assert len(universe["indices"]) >= 20

    # Uptrend candles -> Bullish Stack / Buy or Strong Buy
    up_candles = [
        {"time": 1700000000 + i * 86400, "open": 100 + i * 2, "high": 102 + i * 2, "low": 99 + i * 2, "close": 101 + i * 2, "volume": 100000 if i < 99 else 250000}
        for i in range(100)
    ]
    m = evaluate_technical_metrics(up_candles, is_index=False)
    assert m["ema_stack"] == "BULLISH STACK"
    assert m["breakout_verdict"] == "CONFIRMED BREAKOUT"
    assert m["trade_signal"] == "STRONG BUY"

    client = TestClient(app)
    assert client.get("/screener").status_code == 200
    scan_res = client.get("/api/kite-watchlist/screener/scan?scope=stocks&timeframe=DAILY&limit=3")
    assert scan_res.status_code == 200
    assert len(scan_res.json()["rows"]) == 3
    assert client.get("/api/kite-watchlist/screener/technical?ticker=RELIANCE&asset_type=Stocks").status_code == 200
    assert client.get("/api/kite-watchlist/screener/history").status_code == 200
