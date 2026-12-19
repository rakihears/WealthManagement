# CommonChartKit — Shared TradingView-Grade Charting & Indicator Library

Used by both **`AZQScreener`** and **`AZQInsights` (`AnalyticsZoneQ`)**.

## Feature Checklist & Status

| # | Category | Feature | Status |
|---|---|---|---|
| 1 | **Shared Core** | `CommonChartKit/chart_workspace.py` (Defaults, Drawings, Symbol Layouts) | Implemented & Tested |
| 2 | **Shared Core** | `CommonChartKit/indicator_studio.py` (AST-sandboxed Pine-like `ta.*` + Presets) | Implemented & Tested |
| 3 | **Shared Core** | `CommonChartKit/ohlc_provider.py` (Live OHLC-anchored multi-timeframe candles + Heikin-Ashi) | Implemented & Tested |
| 4 | **Chart Types** | Candlestick, Hollow Candles, Heikin-Ashi, OHLC Bars, Line, Area | Implemented & Tested |
| 5 | **Timeframes** | `1m`, `3m`, `5m`, `15m`, `30m`, `1h`, `1d` | Implemented & Tested |
| 6 | **Scales** | Normal/Auto, Logarithmic, Percentage, Fit Content | Implemented & Tested |
| 7 | **Default Overlays** | EMA (9, 20, 50, 200), VWAP, Bollinger Bands (20,2), SuperTrend (10,3), Pivot Points | Implemented & Tested |
| 8 | **Subpane Oscillators** | Volume Histogram, RSI (14), MACD (12,26,9), Stochastic (14,3) | Implemented & Tested |
| 9 | **Custom Indicator Studio** | Sandboxed Pine-style editor (`ta.*`, `plot()`, `hline()`) + persistent presets | Implemented & Tested |
| 10 | **Drawing Tools** | Horizontal S/R Line, 2-Click Trendline, 2-Click Fib Retracement, Clear/Persist | Implemented & Tested |
| 11 | **AZQScreener Integration** | `AZQScreener/lib/chart_workspace.py` & `indicator_studio.py` delegate to `CommonChartKit` | Implemented & Tested |
| 12 | **AZQInsights Integration** | `/api/kotak-neo/chart/*` routes + `Chart Studio` tab in `AnalyticsZoneQ` | Implemented & Tested |
