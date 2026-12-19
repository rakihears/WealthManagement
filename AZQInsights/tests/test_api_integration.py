"""
API Integration, Reachability & Provider Circuit-Breaker Tests for AZQInsights (AZQ Insights).
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from CommonChartKit import ohlc_provider
from AZQInsights.app.server import app


def test_all_core_api_endpoints_reachable_and_valid() -> None:
    client = TestClient(app)

    r_root = client.get("/")
    assert r_root.status_code == 200
    assert "AZQ" in r_root.text

    r_health = client.get("/api/kotak-neo/health")
    assert r_health.status_code == 200
    h = r_health.json()
    assert h["status"] == "ok"
    assert h["zero_money_transactions"] is True
    assert "provider_health" in h

    r_exp = client.get("/api/kotak-neo/suite/expiries?symbol=BANKNIFTY")
    assert r_exp.status_code == 200
    assert len(r_exp.json().get("expiries", [])) >= 1

    r_ov = client.get("/api/kotak-neo/suite/overview?symbol=BANKNIFTY&strikes=31")
    assert r_ov.status_code == 200
    ov = r_ov.json()
    assert len(ov.get("rows", [])) >= 9
    assert len(ov.get("pe_ce_series", [])) >= 2

    r_cs = client.get("/api/kotak-neo/chart/candles?symbol=BANKNIFTY&timeframe=5m&bars=50")
    assert r_cs.status_code == 200
    assert len(r_cs.json().get("candles", [])) >= 10

    r_mon = client.get("/api/kotak-neo/monitor/logs")
    assert r_mon.status_code == 200
    assert "logs" in r_mon.json()

    r_sum = client.get("/api/kotak-neo/monitor/summary")
    assert r_sum.status_code == 200

    r_uni = client.get("/api/kotak-neo/screener/universe")
    assert r_uni.status_code == 200
    assert len(r_uni.json().get("stocks", [])) >= 500


def test_provider_circuit_breaker_prevents_404_spam(monkeypatch) -> None:
    """After a 404 from Google Finance, subsequent calls within cooldown must NOT hit upstream."""
    ohlc_provider._GF_CACHE.clear()
    ohlc_provider._PROVIDER_CIRCUIT_BREAKER.clear()
    ohlc_provider._LAST_FETCH_HTTP.clear()

    calls = {"n": 0}

    class FakeResp:
        def __init__(self, code: int, text: str = "") -> None:
            self.status_code = code
            self.text = text

    def fake_get_404(*args, **kwargs):
        calls["n"] += 1
        return FakeResp(404, "Not Found")

    monkeypatch.setattr(ohlc_provider.httpx, "get", fake_get_404)

    # First call hits upstream and trips 180s cooldown
    assert ohlc_provider.fetch_google_finance_quote("BANKNIFTY") is None
    assert calls["n"] == 1

    # Repeated calls within cooldown must be short-circuited (0 extra HTTP calls)
    for _ in range(5):
        assert ohlc_provider.fetch_google_finance_quote("BANKNIFTY") is None
    assert calls["n"] == 1

    did_http, code, reason = ohlc_provider.was_last_fetch_http("google_finance", "BANKNIFTY")
    assert did_http is False
    assert code is None
    assert reason == "circuit_cooldown"

    ph = ohlc_provider.get_provider_health()
    assert ph["active_cooldowns"] >= 1
    assert any(c["provider"] == "google_finance" and c["last_status"] == 404 for c in ph["circuits"])

    # Clean up and verify 200 positive TTL cache
    ohlc_provider._PROVIDER_CIRCUIT_BREAKER.clear()
    calls["n"] = 0

    def fake_get_200(*args, **kwargs):
        calls["n"] += 1
        return FakeResp(200, '<div data-last-price="64125.50"></div>')

    monkeypatch.setattr(ohlc_provider.httpx, "get", fake_get_200)
    assert ohlc_provider.fetch_google_finance_quote("BANKNIFTY") == 64125.50
    assert ohlc_provider.fetch_google_finance_quote("BANKNIFTY") == 64125.50
    assert calls["n"] == 1


def test_performance_load_under_concurrency() -> None:
    """Load test: 20 concurrent requests across core APIs must stay fast with DB-first cache."""
    import time
    from concurrent.futures import ThreadPoolExecutor

    client = TestClient(app)
    # Warm cache once
    client.get("/api/kotak-neo/suite/overview?symbol=BANKNIFTY&strikes=31")
    client.get("/api/kotak-neo/chart/candles?symbol=BANKNIFTY&timeframe=5m&bars=50")

    endpoints = [
        "/api/kotak-neo/health",
        "/api/kotak-neo/suite/overview?symbol=BANKNIFTY&strikes=31",
        "/api/kotak-neo/chart/candles?symbol=BANKNIFTY&timeframe=5m&bars=50",
        "/api/kotak-neo/screener/universe",
    ]

    def _hit(idx: int) -> float:
        url = endpoints[idx % len(endpoints)]
        t0 = time.perf_counter()
        r = client.get(url)
        dt = time.perf_counter() - t0
        assert r.status_code == 200, f"{url} returned {r.status_code}"
        return dt

    with ThreadPoolExecutor(max_workers=8) as pool:
        latencies = sorted(list(pool.map(_hit, range(20))))

    p95 = latencies[int(len(latencies) * 0.95) - 1]
    assert p95 < 1.5, f"p95 latency too high: {p95:.3f}s"
    assert latencies[-1] < 3.0, f"max latency too high: {latencies[-1]:.3f}s"
