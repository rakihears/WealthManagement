use serde::Serialize;
use crate::indicators::{atr_series, ema_series, rsi_series, Candle};

#[derive(Debug, Clone, Serialize)]
pub struct SwingMarker {
    pub time: i64,
    pub price: f64,
    pub kind: String, // "SAFE_ENTRY_LONG" | "SAFE_EXIT_LONG" | "SWING_TOP" | "SWING_BOTTOM"
    pub label: String,
    pub pnl_pct: Option<f64>,
}

#[derive(Debug, Clone, Serialize)]
pub struct ForwardSwingPlan {
    pub bias: String,
    pub safe_entry: f64,
    pub stop_loss: f64,
    pub target_1: f64,
    pub target_2: f64,
    pub risk_reward: f64,
    pub probability_pct: f64,
    pub vol_ratio: f64,
    pub vol_confirmed: bool,
    pub rationale: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct BacktestSummary {
    pub total_trades: usize,
    pub winning_trades: usize,
    pub win_rate_pct: f64,
    pub profit_factor: f64,
    pub total_return_pct: f64,
    pub max_drawdown_pct: f64,
    pub markers: Vec<SwingMarker>,
    pub forward_plan: ForwardSwingPlan,
}

/// Detect Swing Tops/Bottoms, compute Safe Long Entry/Exit with ATR risk guard, & backtest.
pub fn run_swing_backtest(candles: &[Candle]) -> BacktestSummary {
    let mut markers = Vec::new();
    if candles.len() < 30 {
        let last = candles.last().map(|c| c.close).unwrap_or(100.0);
        return BacktestSummary {
            total_trades: 0,
            winning_trades: 0,
            win_rate_pct: 0.0,
            profit_factor: 0.0,
            total_return_pct: 0.0,
            max_drawdown_pct: 0.0,
            markers,
            forward_plan: ForwardSwingPlan {
                bias: "NEUTRAL".into(),
                safe_entry: round2(last),
                stop_loss: round2(last * 0.985),
                target_1: round2(last * 1.03),
                target_2: round2(last * 1.05),
                risk_reward: 2.0,
                probability_pct: 50.0,
                vol_ratio: 1.0,
                vol_confirmed: false,
                rationale: "Insufficient bars (<30)".into(),
            },
        };
    }

    let closes: Vec<f64> = candles.iter().map(|c| c.close).collect();
    let e21 = ema_series(&closes, 21);
    let e55 = ema_series(&closes, 55);
    let rsi = rsi_series(&closes, 14);
    let atr = atr_series(candles, 14);

    // 1. Mark structural swing tops & bottoms (3-bar left/right pivot)
    for i in 3..(candles.len() - 3) {
        let h = candles[i].high;
        let l = candles[i].low;
        let is_top = (1..=3).all(|k| h >= candles[i - k].high && h >= candles[i + k].high);
        let is_bot = (1..=3).all(|k| l <= candles[i - k].low && l <= candles[i + k].low);
        if is_top {
            markers.push(SwingMarker {
                time: candles[i].time,
                price: round2(h),
                kind: "SWING_TOP".into(),
                label: "TOP".into(),
                pnl_pct: None,
            });
        } else if is_bot {
            markers.push(SwingMarker {
                time: candles[i].time,
                price: round2(l),
                kind: "SWING_BOTTOM".into(),
                label: "BTM".into(),
                pnl_pct: None,
            });
        }
    }

    // 2. Backtest Safe Swing Entries & Exits
    let mut in_trade = false;
    let mut entry_px = 0.0;
    let mut stop_px = 0.0;
    let mut target_px = 0.0;
    let mut total_trades = 0usize;
    let mut wins = 0usize;
    let mut gross_win = 0.0;
    let mut gross_loss = 0.0;
    let mut equity = 100.0;
    let mut peak = 100.0;
    let mut max_dd = 0.0;

    for i in 22..candles.len() {
        let c = &candles[i];
        let e21_v = e21[i].unwrap_or(c.close);
        let e55_v = e55[i].unwrap_or(e21_v);
        let rsi_v = rsi[i].unwrap_or(50.0);
        let atr_v = atr[i].unwrap_or(c.close * 0.015).max(0.01);

        if !in_trade {
            // Safe bottom-reversal / trend-pullback entry:
            // Price reclaims EMA21 with RSI recovering (45..68) and bullish candle
            let prev_close = candles[i - 1].close;
            let prev_e21 = e21[i - 1].unwrap_or(prev_close);
            let reclaim = c.close > e21_v && prev_close <= prev_e21 * 1.003;
            let momentum_ok = (e21_v >= e55_v * 0.995) && rsi_v >= 45.0 && rsi_v <= 68.0 && c.close > c.open;
            if reclaim && momentum_ok {
                in_trade = true;
                entry_px = c.close;
                stop_px = (c.low - atr_v * 1.2).max(1.0);
                target_px = entry_px + (entry_px - stop_px) * 2.2;
                markers.push(SwingMarker {
                    time: c.time,
                    price: round2(entry_px),
                    kind: "SAFE_ENTRY_LONG".into(),
                    label: "SAFE BUY".into(),
                    pnl_pct: None,
                });
            }
        } else {
            let hit_stop = c.low <= stop_px;
            let hit_target = c.high >= target_px;
            let trend_lost = c.close < e21_v && rsi_v < 44.0;
            if hit_stop || hit_target || trend_lost || i == candles.len() - 1 {
                let exit_px = if hit_stop { stop_px } else if hit_target { target_px } else { c.close };
                let pnl_pct = ((exit_px - entry_px) / entry_px) * 100.0;
                total_trades += 1;
                if pnl_pct > 0.0 {
                    wins += 1;
                    gross_win += pnl_pct;
                } else {
                    gross_loss += pnl_pct.abs();
                }
                equity *= 1.0 + pnl_pct / 100.0;
                if equity > peak {
                    peak = equity;
                }
                let dd = ((peak - equity) / peak) * 100.0;
                if dd > max_dd {
                    max_dd = dd;
                }
                in_trade = false;
                markers.push(SwingMarker {
                    time: c.time,
                    price: round2(exit_px),
                    kind: "SAFE_EXIT_LONG".into(),
                    label: if pnl_pct >= 0.0 { "EXIT +" } else { "STOP" }.into(),
                    pnl_pct: Some(round2(pnl_pct)),
                });
            }
        }
    }

    let win_rate = if total_trades > 0 { (wins as f64 / total_trades as f64) * 100.0 } else { 0.0 };
    let pf = if gross_loss > 1e-9 { gross_win / gross_loss } else if gross_win > 0.0 { 3.0 } else { 1.0 };

    // Forward-looking safe entry plan
    let last_c = candles.last().unwrap();
    let last_e21 = e21.last().and_then(|x| *x).unwrap_or(last_c.close);
    let last_e55 = e55.last().and_then(|x| *x).unwrap_or(last_e21);
    let last_rsi = rsi.last().and_then(|x| *x).unwrap_or(50.0);
    let last_atr = atr.last().and_then(|x| *x).unwrap_or(last_c.close * 0.015);
    let vol_win_start = candles.len().saturating_sub(21);
    let prev_vols = &candles[vol_win_start..candles.len().saturating_sub(1)];
    let avg_vol_20 = if !prev_vols.is_empty() {
        prev_vols.iter().map(|c| c.volume).sum::<f64>() / prev_vols.len() as f64
    } else {
        last_c.volume.max(1.0)
    };
    let vol_ratio = if avg_vol_20 > 0.0 { round2(last_c.volume / avg_vol_20) } else { 1.0 };
    let vol_confirmed = vol_ratio >= 1.15;
    let bullish = last_c.close > last_e21 && last_e21 >= last_e55;
    let safe_entry = if bullish { round2(last_e21.max(last_c.close - last_atr * 0.4)) } else { round2(last_c.close) };
    let sl = if bullish { round2((safe_entry - last_atr * 1.4).max(1.0)) } else { round2(safe_entry + last_atr * 1.4) };
    let risk = (safe_entry - sl).abs().max(0.5);
    let t1 = if bullish { round2(safe_entry + risk * 2.0) } else { round2((safe_entry - risk * 2.0).max(1.0)) };
    let t2 = if bullish { round2(safe_entry + risk * 3.2) } else { round2((safe_entry - risk * 3.2).max(1.0)) };
    let prob = (50.0_f64
        + if bullish { 13.0 } else { -6.0 }
        + if last_rsi >= 50.0 && last_rsi <= 68.0 { 9.0 } else { 0.0 }
        + if vol_confirmed { 10.0 } else if vol_ratio < 0.85 { -6.0 } else { 0.0 })
        .clamp(30.0, 90.0);

    markers.sort_by_key(|m| m.time);

    BacktestSummary {
        total_trades,
        winning_trades: wins,
        win_rate_pct: round2(win_rate),
        profit_factor: round2(pf),
        total_return_pct: round2(equity - 100.0),
        max_drawdown_pct: round2(max_dd),
        markers,
        forward_plan: ForwardSwingPlan {
            bias: if bullish { "BULLISH_SWING".into() } else { "BEARISH_OR_WAIT".into() },
            safe_entry,
            stop_loss: sl,
            target_1: t1,
            target_2: t2,
            risk_reward: 2.0,
            probability_pct: round2(prob),
            vol_ratio,
            vol_confirmed,
            rationale: format!(
                "EMA21={:.2}, EMA55={:.2}, RSI={:.1}, ATR={:.2}, Vol={:.2}x ({})",
                last_e21, last_e55, last_rsi, last_atr, vol_ratio,
                if vol_confirmed { "Confirmed" } else { "Neutral/Low" }
            ),
        },
    }
}

fn round2(v: f64) -> f64 {
    (v * 100.0).round() / 100.0
}
