# AnalyticsZoneQ (AZQ) Feature Parity & AI Analysis — Documentation & Status Tracker

**Target App:** `AZQInsights` / `AnalyticsZoneQ` (`http://127.0.0.1:8011/`, strict view-only Kotak Neo Trade API v2)  
**Safety Rule:** [kotak_neo_mcp_safety.md](file:///d:/Data/WealthManagement/.agents/rules/kotak_neo_mcp_safety.md) — **Zero live market orders / zero order modifications**

## 1. Core Navigation & Global Controls

| # | Feature / Menu | Description | Dev Status | Test Status |
|---|---|---|---|---|
| 1 | Symbol Selector | `BANKNIFTY`, `NIFTY`, `FINNIFTY`, `MIDCPNIFTY`, `NIFTYNXT50` | Implemented | Tested (PASS) |
| 2 | Expiry Selector | Nearest active expiry auto-resolved from Kotak Neo `nse_fo.csv` | Implemented | Tested (PASS) |
| 3 | Live / Auto-Refresh | `5s`, `10s`, `15s`, `30s` live polling + manual Refresh | Implemented | Tested (PASS) |
| 4 | Kotak Neo Auth Modal | Direct Token (`auth_token` + `mis.kotaksecurities.com`) & 2-Step TOTP + MPIN | Implemented | Tested (PASS) |

## 2. Primary Pages

| # | Page | Key Capabilities | Dev Status | Test Status |
|---|---|---|---|---|
| 5 | **Option Chain** | Live CE/PE LTP, OI, Δ30s, Volume, IV%, Delta, Buildup (`Long Buildup`/`Short Covering`/`Short Buildup`/`Long Unwinding`), Max Pain, PCR, Synthetic Future | Implemented | Tested (PASS) |
| 6 | **Strategy Builder** | Ready-Made Strategies (Short Straddle, Short Strangle, Iron Condor, Iron Butterfly, Bull Call, Bear Put, Jade Lizard) + SVG Payoff Curve + Net Greeks | Implemented | Tested (PASS) |
| 7 | **Simulator** | Time-step replay (`-1d`, `-6h`, `-1h`, `+1h`, `+6h`, `+1d`) + T+N vs Expiry SVG Payoff | Implemented | Tested (PASS) |
| 8 | **Portfolio & Open Orders (View-Only)** | Read-only Holdings, Positions & Open Orders (`GET /portfolio/v1/holdings`, `GET /quick/user/positions`, `GET /quick/user/orders`) | Implemented | Tested (PASS) |

## 3. Options Lab (20 Tools via `/api/kotak-neo/suite/options-lab/{tool}`)

| # | Category | Tool | Dev Status | Test Status |
|---|---|---|---|---|
| 9 | OI Tools | Open Interest (`open_interest`) | Implemented | Tested (PASS) |
| 10 | OI Tools | Multi OI & Volume (`multi_oi_volume`) | Implemented | Tested (PASS) |
| 11 | OI Tools | Put-Call Ratio (`pcr`) | Implemented | Tested (PASS) |
| 12 | OI Tools | Max Pain (`max_pain`) | Implemented | Tested (PASS) |
| 13 | OI Tools | Gamma Exposure (`gamma_exposure`) | Implemented | Tested (PASS) |
| 14 | Popular Tools | **PE-CE Difference** (`pe_ce_difference` + `Views & Columns` toggles, Sentiment, PE-CE Bar, PCR, Future LTP/Sent) | Implemented | Tested (PASS) |
| 15 | Popular Tools | Timeseries (`timeseries`) | Implemented | Tested (PASS) |
| 16 | Popular Tools | Strategy Chart (`strategy_chart`) | Implemented | Tested (PASS) |
| 17 | Popular Tools | Smart OI (`smart_oi`) | Implemented | Tested (PASS) |
| 18 | Popular Tools | Vega Analysis (`vega_analysis`) | Implemented | Tested (PASS) |
| 19 | Price Tools | ATM Straddle Chart (`atm_straddle`) | Implemented | Tested (PASS) |
| 20 | Price Tools | Premium Decay (`premium_decay`) | Implemented | Tested (PASS) |
| 21 | Price Tools | Price vs OI (`price_vs_oi`) | Implemented | Tested (PASS) |
| 22 | Price Tools | MultiStrike Chart (`multistrike_chart`) | Implemented | Tested (PASS) |
| 23 | Price Tools | Multi-Straddle Chart (`multi_straddle`) | Implemented | Tested (PASS) |
| 24 | IV Tools | Volatility Skew (`volatility_skew`) | Implemented | Tested (PASS) |
| 25 | IV Tools | IV/HV/IVP Chart (`iv_hv_ivp`) | Implemented | Tested (PASS) |
| 26 | IV Tools | IV - HV (`iv_minus_hv`) | Implemented | Tested (PASS) |
| 27 | IV Tools | IV Grid (`iv_grid`) | Implemented | Tested (PASS) |
| 28 | IV Tools | IV - Intraday (`iv_intraday`) | Implemented | Tested (PASS) |
| 29 | Screeners | OI Crossover (`oi_crossover`) | Implemented | Tested (PASS) |
| 30 | Screeners | Intraday Booster (`intraday_booster`) | Implemented | Tested (PASS) |
| 31 | Screeners | Option Triggers (`option_triggers`) | Implemented | Tested (PASS) |

## 4. Future Lab (6 Tools via `/api/kotak-neo/suite/future-lab/{tool}`)

| # | Category | Tool | Dev Status | Test Status |
|---|---|---|---|---|
| 32–37 | Price & OI Tools | `future_dashboard`, `market_movers`, `future_heatmap`, `future_intraday`, `future_price_vs_oi`, `future_sentiment_cycle` | Implemented | Tested (PASS) |

## 5. Analyse (4+ Tools via `/api/kotak-neo/suite/analyse/{tool}`)

| # | Category | Tool | Dev Status | Test Status |
|---|---|---|---|---|
| 38–41 | FII/DII & Index | `fii_dii_summary`, `index_contributors`, `advance_decline`, `sector_rotation` | Implemented | Tested (PASS) |

## 6. AI Analysis Facility (Local & API-Key Providers)

| # | Mode | Capabilities | Dev Status | Test Status |
|---|---|---|---|---|
| 42 | **Local Model** | Ollama (`http://127.0.0.1:11434`) auto-discovery + custom local OpenAI-compatible URL | Implemented | Tested (PASS - mocked) |
| 43 | **Provider API-Key** | OpenAI, Google Gemini, Anthropic, Groq, OpenRouter (in-memory only) | Implemented | Tested (PASS - mocked) |
