mod backtest;
mod indicators;
mod options;
mod patterns;
mod walkforward;

use axum::{
    routing::{get, post},
    Json, Router,
};
use serde::{Deserialize, Serialize};
use tower_http::cors::CorsLayer;

use crate::backtest::{run_swing_backtest, BacktestSummary};
use crate::indicators::{atr_series, ema_series, rsi_series, vwap_series, Candle};
use crate::options::{compute_bs_greeks, GreeksRequest, GreeksResponse};
use crate::patterns::{detect_chart_patterns, ChartPattern};
use crate::walkforward::{run_walkforward_backtest, WalkForwardReport};

#[derive(Debug, Deserialize)]
struct AnalyzeRequest {
    candles: Vec<Candle>,
}

#[derive(Debug, Serialize)]
struct AnalyzeResponse {
    ema21: Vec<Option<f64>>,
    ema34: Vec<Option<f64>>,
    ema55: Vec<Option<f64>>,
    ema89: Vec<Option<f64>>,
    rsi14: Vec<Option<f64>>,
    vwap: Vec<Option<f64>>,
    atr14: Vec<Option<f64>>,
    patterns: Vec<ChartPattern>,
    backtest: BacktestSummary,
    walkforward: WalkForwardReport,
}

async fn health() -> Json<serde_json::Value> {
    Json(serde_json::json!({"status": "ok", "engine": "azq-rust-engine"}))
}

async fn analyze(Json(req): Json<AnalyzeRequest>) -> Json<AnalyzeResponse> {
    let closes: Vec<f64> = req.candles.iter().map(|c| c.close).collect();
    Json(AnalyzeResponse {
        ema21: ema_series(&closes, 21),
        ema34: ema_series(&closes, 34),
        ema55: ema_series(&closes, 55),
        ema89: ema_series(&closes, 89),
        rsi14: rsi_series(&closes, 14),
        vwap: vwap_series(&req.candles),
        atr14: atr_series(&req.candles, 14),
        patterns: detect_chart_patterns(&req.candles),
        backtest: run_swing_backtest(&req.candles),
        walkforward: run_walkforward_backtest(&req.candles),
    })
}

async fn walkforward(Json(req): Json<AnalyzeRequest>) -> Json<WalkForwardReport> {
    Json(run_walkforward_backtest(&req.candles))
}

async fn greeks(Json(req): Json<GreeksRequest>) -> Json<GreeksResponse> {
    Json(compute_bs_greeks(&req))
}

#[tokio::main]
async fn main() {
    let app = Router::new()
        .route("/health", get(health))
        .route("/analyze", post(analyze))
        .route("/walkforward", post(walkforward))
        .route("/greeks", post(greeks))
        .layer(CorsLayer::permissive());

    let listener = tokio::net::TcpListener::bind("0.0.0.0:8090").await.unwrap();
    axum::serve(listener, app).await.unwrap();
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample_falling_wedge() -> Vec<Candle> {
        let mut out = Vec::new();
        for i in 0..45 {
            let t = 1_700_000_000 + (i as i64) * 300;
            // Converging downward wedge: highs drop faster than lows
            let hi = 120.0 - (i as f64) * 0.45 + if i % 4 == 0 { 1.5 } else { 0.0 };
            let lo = 110.0 - (i as f64) * 0.15 - if i % 4 == 2 { 1.2 } else { 0.0 };
            let close = (hi + lo) / 2.0 + if i == 44 { 2.0 } else { 0.0 };
            out.push(Candle { time: t, open: close - 0.3, high: hi, low: lo, close, volume: 10000.0 + (i as f64) * 100.0 });
        }
        out
    }

    #[test]
    fn test_patterns_and_backtest() {
        let candles = sample_falling_wedge();
        let pats = detect_chart_patterns(&candles);
        assert!(!pats.is_empty(), "expected wedge/triangle pattern");
        let bt = run_swing_backtest(&candles);
        assert!(bt.forward_plan.safe_entry > 0.0);
    }

    #[test]
    fn test_bs_greeks() {
        let g = compute_bs_greeks(&GreeksRequest {
            spot: 64000.0, strike: 64000.0, t_years: 10.0 / 365.0, r_rate: 0.07, iv: 0.15, option_type: "CE".into(),
        });
        assert!(g.price > 0.0 && g.delta > 0.45 && g.delta < 0.65);
    }
}
