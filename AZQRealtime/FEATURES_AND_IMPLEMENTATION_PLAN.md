# AZQRealtime — Functional Requirements, Floor Plan & Implementation Plan

> **Scope**: Isolated, zero-regression real-time quantitative charting, pattern detection, swing backtesting, and WebSocket market gateway (`AZQRealtime/`), complementing `AZQScreener` (`:8010`) and `AZQInsights` (`:8011`).  
> **Safety & Freeze**: Strictly read-only (`zero_money_transactions=true`), local-first development only (no `git push` or `vercel --prod` without explicit user confirmation).

---

## 1. Functional Requirements Matrix

| ID | Requirement | Owner Service | Verification Target |
| :--- | :--- | :--- | :--- |
| **FR-01** | **Sub-second WebSocket Tick & PE-CE Fanout**: Stream live ticks, volume, and PE-CE OI differences per symbol (`/ws/ticks/{symbol}`) with multi-client broadcast hub. | `go-gateway` (`:8080`) | `TestHealthAndCandles`, live WS probe |
| **FR-02** | **OpenTick Integrated Terminal**: Bundle `RitOnchain/opentick` (`120 KB` terminal + `web/engine.js`) at `/opentick` alongside custom Quant Pro terminal at `/`. | `go-gateway` + `opentick` | `node AZQRealtime/opentick/web/engine.test.mjs` (`10/10`) |
| **FR-03** | **Automated Chart Pattern Detection**: Detect Bullish Falling Wedges, Bearish Rising Wedges, Symmetrical/Ascending Triangles, and Double Bottom Reversals with upper/lower trendline coordinates, breakout level, target, and stop. | `rust-engine` (`:8090`) | `cargo test` (`test_patterns_and_backtest`), `/analyze` |
| **FR-04** | **Swing Tops/Bottoms & Safe Entry/Exit Backtester**: Identify structural swing highs/lows, compute ATR-guarded safe entry/exit levels, and output win rate %, profit factor, max drawdown %, total return %, and forward swing plan. | `rust-engine` (`:8090`) | `cargo test`, `/api/v1/realtime/analyze` |
| **FR-05** | **Black-Scholes Option Greeks Engine**: Compute call/put theoretical price, Delta, Gamma, daily Theta, and Vega in Rust (`POST /greeks`). | `rust-engine` (`:8090`) | `cargo test` (`test_bs_greeks`), `/api/v1/realtime/greeks` |
| **FR-06** | **DB-First Caching, Saga Rollback & Circuit Breaker**: Write ticks through Redis hot cache + TimescaleDB `azq_rt_ticks` UPSERT; execute compensating Redis rollback if TimescaleDB write fails; trip Circuit Breaker on consecutive DB failures with in-memory fallback. | `go-gateway` (`store.go`) | `TestIngestSaga`, `/health` backend status |
| **FR-07** | **Single-Writer DuckDB + Parquet Lake**: Archive candle batches into partitioned Parquet files (`/data/parquet/{symbol}/{tf}.parquet`) via dedicated single-writer DuckDB worker (`POST /archive`). | `duckdb-worker` (`:8095`) | `pytest duckdb-worker/test_worker.py` (`1/1`) |
| **FR-08** | **Zero-Regression Parent UI Integration**: Expose `⚡ Realtime Pro (Go+Rust)` links in `AZQInsights` (`:8011`) and `AZQScreener` (`:8010`) without altering existing tabs or endpoints. | `suite.html` / `screener.html` | `AZQScreener/scripts/harness.py` (`22/22`), `AZQInsights/scripts/harness.py` (`19/19`) |

---

## 2. Microservice Floor Plan & Port Allocation

| Service | Tech Stack | Container / Host Port | Responsibility |
| :--- | :--- | :--- | :--- |
| **`go-gateway`** | Go 1.23, `gorilla/websocket`, `go-redis`, `pgx/v5` | `:8080` | REST/WS edge gateway, symbol hub fanout, Saga + Circuit Breaker, proxies to Rust & DuckDB |
| **`rust-engine`** | Rust 1.86, Axum, Tokio, Serde | `:8090` | EMAs, RSI(14), ATR(14), VWAP, Wedge/Triangle/Double-Bottom patterns, Swing Backtest, Black-Scholes Greeks |
| **`duckdb-worker`** | Python 3.12, FastAPI, DuckDB | `:8095` | Single-writer Parquet archival & fast analytical aggregations |
| **`redis`** | Redis 7 Alpine | `:6379` | AP hot-state cache for latest ticks & PE-CE snapshots |
| **`timescaledb`** | TimescaleDB PG16 | `:5432` | CP durable hypertable (`azq_rt_ticks`) for tick & OI history |
| **`redpanda`** | Redpanda v24.2 | `:9092` | Kafka-compatible event streaming backbone |
| **`prometheus`** | Prometheus latest | `:9090` | Scrape metrics & availability monitoring |
| **Parent Apps (Existing)** | Python FastAPI | `:8010` / `:8011` | `AZQScreener` & `AZQInsights` (unchanged core, linked to `:8080`) |

---

## 3. CAP Theorem & Resilience Design

1. **AP Hot Path (Availability + Partition Tolerance)**:
   - WebSocket tick fanout (`hub.go`) and Redis hot cache (`store.go`) continue serving live prices and cached candles even if TimescaleDB is temporarily unreachable.
   - A **Circuit Breaker** (`cbFailures >= 3` -> 15s open cooldown) prevents cascading DB timeouts.
2. **CP Durable Path (Consistency + Partition Tolerance)**:
   - `SaveTickSaga` writes to Redis and upserts into TimescaleDB `azq_rt_ticks` (`ON CONFLICT (symbol, ts) DO UPDATE`). If the TimescaleDB step fails, a **Saga compensating action** rolls back the uncommitted Redis key.
3. **Analytical Parquet Lake**:
   - Decoupled single-writer `duckdb-worker` avoids DuckDB file-lock contention during concurrent WebSocket/API bursts.

---

## 4. Implementation & Verification Phases

- **Phase 1 — Toolchain & OpenTick**: Clone `RitOnchain/opentick`, verify `web/engine.test.mjs` (`10/10`). *(Done)*
- **Phase 2 — Core Services**: Implement Rust compute modules, Go gateway + Saga + Hub, DuckDB Parquet worker, Pro Terminal UI, and `docker-compose.yml`. *(Done)*
- **Phase 3 — Parent Integration & Zero-Regression Gates**: Add `⚡ Realtime Pro (Go+Rust)` links to `suite.html` & `screener.html`; run `AZQScreener` (`22/22`) and `AZQInsights` (`19/19`) harnesses + `duckdb-worker` pytest (`1/1`). *(Done)*
- **Phase 4 — Live Market Feed, Pattern Upgrades, Container Build & E2E Verification**: Wired Yahoo Finance v8 OHLCV + full `573` India / `618` US universe (`/api/v1/realtime/symbols`), upgraded `patterns.rs` (multi-window Wedges, Triangles, Channels, Double Top/Bottom), added Trendline/H-Line/Fib drawing tools to `pro_terminal.html`, built all 7 Docker containers (`rust:1.86-slim`), and verified `go test` (`2/2`), `cargo test` (`2/2`), `duckdb-worker` (`1/1`), `opentick` (`10/10`), and live HTTP/WS endpoints (`:8080`, `:8090`, `:8095`, `:9090`). *(Done)*
