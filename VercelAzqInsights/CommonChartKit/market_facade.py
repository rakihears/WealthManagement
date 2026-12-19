"""
Provider-Agnostic Market Data Adapter & Facade Layer (CommonChartKit).

Decouples all downstream DB storage (`TimeSeriesStore`), analytics (`AZQ Insights`),
screener (`AZQ Screener`), and frontend UI calls from specific upstream vendors
(Yahoo Finance, Google Finance, Broker REST/MCP feeds).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional

from CommonChartKit.ohlc_provider import (
    TIMEFRAME_SECONDS,
    blend_live_quote_into_candles,
    build_candles,
    fetch_google_finance_quote,
    fetch_yahoo_ohlcv,
    get_provider_health,
)


class MarketDataAdapter(ABC):
    """Unified adapter contract for any market data provider."""

    @property
    @abstractmethod
    def provider_id(self) -> str:
        """Internal provider identifier."""

    @abstractmethod
    def get_ohlcv(self, symbol: str, timeframe: str = "5m", bars: int = 180) -> List[Dict[str, Any]]:
        """Return normalized OHLCV bars: [{time, open, high, low, close, volume}]."""

    @abstractmethod
    def get_quote(self, symbol: str) -> Optional[float]:
        """Return latest spot price if available."""


class YahooFinanceAdapter(MarketDataAdapter):
    @property
    def provider_id(self) -> str:
        return "yahoo_finance"

    def get_ohlcv(self, symbol: str, timeframe: str = "5m", bars: int = 180) -> List[Dict[str, Any]]:
        return fetch_yahoo_ohlcv(symbol, timeframe=timeframe, bars=bars)

    def get_quote(self, symbol: str) -> Optional[float]:
        bars = fetch_yahoo_ohlcv(symbol, timeframe="5m", bars=5)
        return float(bars[-1]["close"]) if bars else None


class GoogleFinanceAdapter(MarketDataAdapter):
    @property
    def provider_id(self) -> str:
        return "google_finance"

    def get_ohlcv(self, symbol: str, timeframe: str = "5m", bars: int = 180) -> List[Dict[str, Any]]:
        tf_sec = TIMEFRAME_SECONDS.get(timeframe, 300)
        candles = fetch_yahoo_ohlcv(symbol, timeframe=timeframe, bars=bars) if tf_sec >= 60 else []
        px = self.get_quote(symbol)
        if candles and px and px > 0:
            candles = blend_live_quote_into_candles(candles, px)
        return candles

    def get_quote(self, symbol: str) -> Optional[float]:
        return fetch_google_finance_quote(symbol)


class PrimaryFeedAdapter(MarketDataAdapter):
    """Primary market feed adapter (delegates to active broker/market feed or historical fallback)."""

    @property
    def provider_id(self) -> str:
        return "primary_feed"

    def get_ohlcv(self, symbol: str, timeframe: str = "5m", bars: int = 180) -> List[Dict[str, Any]]:
        tf_sec = TIMEFRAME_SECONDS.get(timeframe, 300)
        if tf_sec >= 60:
            return fetch_yahoo_ohlcv(symbol, timeframe=timeframe, bars=bars)
        return []

    def get_quote(self, symbol: str) -> Optional[float]:
        bars = fetch_yahoo_ohlcv(symbol, timeframe="5m", bars=2)
        return float(bars[-1]["close"]) if bars else None


class MarketDataFacade:
    """Single facade entrypoint shielding DB, analytics, and UI from provider differences."""

    def __init__(self) -> None:
        self._adapters: Dict[str, MarketDataAdapter] = {
            "primary_feed": PrimaryFeedAdapter(),
            "secondary_feed": PrimaryFeedAdapter(),
            "historical_feed": YahooFinanceAdapter(),
            "quote_feed": GoogleFinanceAdapter(),
            "yahoo_finance": YahooFinanceAdapter(),
            "google_finance": GoogleFinanceAdapter(),
            # Legacy internal aliases mapped transparently behind the facade
            "kotak_neo": PrimaryFeedAdapter(),
            "kite": PrimaryFeedAdapter(),
        }

    def get_adapter(self, source: str = "primary_feed") -> MarketDataAdapter:
        return self._adapters.get(source.strip().lower(), self._adapters["primary_feed"])

    def fetch_candles(
        self,
        symbol: str,
        timeframe: str = "5m",
        bars: int = 180,
        source: str = "primary_feed",
        fallback_spot: float = 25500.0,
    ) -> Dict[str, Any]:
        adapter = self.get_adapter(source)
        candles = adapter.get_ohlcv(symbol, timeframe=timeframe, bars=bars)
        if not candles:
            candles = build_candles(symbol, spot_price=fallback_spot, timeframe=timeframe, bars=bars)
            used_source = "synthetic_fallback"
        else:
            used_source = adapter.provider_id
        return {"symbol": symbol.upper().strip(), "timeframe": timeframe, "source": used_source, "candles": candles}

    @staticmethod
    def health() -> Dict[str, Any]:
        return get_provider_health()


_FACADE = MarketDataFacade()


def get_market_facade() -> MarketDataFacade:
    return _FACADE
