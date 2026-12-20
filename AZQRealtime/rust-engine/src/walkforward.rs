use serde::Serialize;
use std::collections::HashMap;
use crate::indicators::Candle;
use crate::patterns::detect_chart_patterns;

#[derive(Debug, Clone, Serialize)]
pub struct WalkForwardTrade {
    pub id: usize,
    pub pattern_name: String,
    pub bias: String,
    pub detected_time: i64,
    pub entry_price: f64,
    pub target_price: f64,
    pub stop_loss: f64,
    pub outcome: String, // "SUCCEEDED" | "FAILED" | "FAKE_BREAKOUT_RECOVERED" | "OPEN"
    pub bars_to_outcome: usize,
    pub pnl_pct: f64,
}

#[derive(Debug, Clone, Serialize)]
pub struct UpcomingSuggestion {
    pub action: String, // "BUY_LONG" | "SELL_SHORT" | "WAIT"
    pub pattern_name: String,
    pub entry_price: f64,
    pub target_price: f64,
    pub stop_loss: f64,
    pub confidence_pct: f64,
    pub walkforward_assurance_pct: f64,
    pub rationale: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct WalkForwardReport {
    pub total_candles: usize,
    pub total_signals: usize,
    pub succeeded_count: usize,
    pub failed_count: usize,
    pub fake_breakout_recovered_count: usize,
    pub open_count: usize,
    pub success_rate_pct: f64,
    pub directional_accuracy_pct: f64,
    pub upcoming_suggestion: UpcomingSuggestion,
    pub trades: Vec<WalkForwardTrade>,
}

/// Zero-lookahead bar-by-bar walk-forward replay backtester.
/// At each bar `t`, ONLY `&candles[0..=t]` is visible to pattern detection.
pub fn run_walkforward_backtest(candles: &[Candle]) -> WalkForwardReport {
    let mut trades = Vec::new();
    if candles.len() < 35 {
        let last = candles.last().map(|c| c.close).unwrap_or(0.0);
        return WalkForwardReport {
            total_candles: candles.len(),
            total_signals: 0,
            succeeded_count: 0,
            failed_count: 0,
            fake_breakout_recovered_count: 0,
            open_count: 0,
            success_rate_pct: 0.0,
            directional_accuracy_pct: 0.0,
            upcoming_suggestion: UpcomingSuggestion {
                action: "WAIT".into(),
                pattern_name: "Insufficient Candles (<35)".into(),
                entry_price: round2(last),
                target_price: round2(last),
                stop_loss: round2(last),
                confidence_pct: 0.0,
                walkforward_assurance_pct: 0.0,
                rationale: "Need at least 35 candles for walk-forward replay".into(),
            },
            trades,
        };
    }

    let mut last_bar_by_key: HashMap<String, usize> = HashMap::new();
    let mut succeeded = 0usize;
    let mut failed = 0usize;
    let mut fake_recovered = 0usize;
    let mut open_cnt = 0usize;

    // Bar-by-bar reveal: strictly NO future candles beyond `t` are passed to `detect_chart_patterns`
    for t in 30..(candles.len() - 2) {
        let visible_slice = &candles[..=t];
        let pats = detect_chart_patterns(visible_slice);
        let c_now = &candles[t];

        for p in pats {
            let key = format!("{}:{}", p.category, p.bias);
            if let Some(&prev_t) = last_bar_by_key.get(&key) {
                if t.saturating_sub(prev_t) < 8 {
                    continue;
                }
            }
            last_bar_by_key.insert(key, t);

            let entry = round2(c_now.close);
            let is_bull = p.bias == "BULLISH";
            let target = if is_bull {
                round2(p.target_price.max(entry * 1.008))
            } else {
                round2(p.target_price.min(entry * 0.992).max(1.0))
            };
            let sl = if is_bull {
                round2(p.stop_loss.min(entry * 0.994).max(1.0))
            } else {
                round2(p.stop_loss.max(entry * 1.006))
            };

            // Reveal future candles one by one after `t`
            let max_f = (t + 30).min(candles.len() - 1);
            let mut hit_sl_bar: Option<usize> = None;
            let mut outcome = "OPEN".to_string();
            let mut outcome_bar = max_f;

            for f in (t + 1)..=max_f {
                let cf = &candles[f];
                if is_bull {
                    if hit_sl_bar.is_none() && cf.low <= sl {
                        hit_sl_bar = Some(f);
                    }
                    if cf.high >= target {
                        outcome_bar = f;
                        if hit_sl_bar.is_some() {
                            outcome = "FAKE_BREAKOUT_RECOVERED".into();
                        } else {
                            outcome = "SUCCEEDED".into();
                        }
                        break;
                    }
                } else {
                    if hit_sl_bar.is_none() && cf.high >= sl {
                        hit_sl_bar = Some(f);
                    }
                    if cf.low <= target {
                        outcome_bar = f;
                        if hit_sl_bar.is_some() {
                            outcome = "FAKE_BREAKOUT_RECOVERED".into();
                        } else {
                            outcome = "SUCCEEDED".into();
                        }
                        break;
                    }
                }
            }

            if outcome == "OPEN" && hit_sl_bar.is_some() {
                outcome = "FAILED".into();
                outcome_bar = hit_sl_bar.unwrap();
            }

            let pnl_pct = match outcome.as_str() {
                "SUCCEEDED" | "FAKE_BREAKOUT_RECOVERED" => {
                    round2(((target - entry).abs() / entry.max(1.0)) * 100.0)
                }
                "FAILED" => round2(-((sl - entry).abs() / entry.max(1.0)) * 100.0),
                _ => {
                    let end_px = candles[max_f].close;
                    let raw = if is_bull { (end_px - entry) / entry.max(1.0) } else { (entry - end_px) / entry.max(1.0) };
                    round2(raw * 100.0)
                }
            };

            match outcome.as_str() {
                "SUCCEEDED" => succeeded += 1,
                "FAILED" => failed += 1,
                "FAKE_BREAKOUT_RECOVERED" => fake_recovered += 1,
                _ => open_cnt += 1,
            }

            trades.push(WalkForwardTrade {
                id: trades.len() + 1,
                pattern_name: p.name,
                bias: p.bias,
                detected_time: c_now.time,
                entry_price: entry,
                target_price: target,
                stop_loss: sl,
                outcome,
                bars_to_outcome: outcome_bar.saturating_sub(t),
                pnl_pct,
            });
        }
    }

    let closed = succeeded + failed + fake_recovered;
    let success_rate = if closed > 0 { round2((succeeded as f64 / closed as f64) * 100.0) } else { 0.0 };
    let dir_accuracy = if closed > 0 { round2(((succeeded + fake_recovered) as f64 / closed as f64) * 100.0) } else { 0.0 };

    // Derive Upcoming Suggestion from latest full-history patterns + walk-forward assurance
    let latest_pats = detect_chart_patterns(candles);
    let last_px = candles.last().map(|c| c.close).unwrap_or(0.0);
    let upcoming = if let Some(best) = latest_pats.iter().max_by(|a, b| a.confidence.partial_cmp(&b.confidence).unwrap_or(std::cmp::Ordering::Equal)) {
        let action = if best.bias == "BULLISH" { "BUY_LONG" } else { "SELL_SHORT" };
        UpcomingSuggestion {
            action: action.into(),
            pattern_name: best.name.clone(),
            entry_price: best.breakout_price,
            target_price: best.target_price,
            stop_loss: best.stop_loss,
            confidence_pct: best.confidence,
            walkforward_assurance_pct: dir_accuracy,
            rationale: format!(
                "{} ({}) backed by {} walk-forward signals: {} Succeeded, {} Fake-Breakout-Recovered, {} Failed ({:.1}% directional accuracy)",
                best.name, best.bias, trades.len(), succeeded, fake_recovered, failed, dir_accuracy
            ),
        }
    } else {
        UpcomingSuggestion {
            action: "WAIT".into(),
            pattern_name: "No Active Pattern".into(),
            entry_price: round2(last_px),
            target_price: round2(last_px),
            stop_loss: round2(last_px),
            confidence_pct: 50.0,
            walkforward_assurance_pct: dir_accuracy,
            rationale: format!(
                "No fresh pattern at close {:.2}; prior walk-forward directional accuracy {:.1}% across {} closed signals",
                last_px, dir_accuracy, closed
            ),
        }
    };

    WalkForwardReport {
        total_candles: candles.len(),
        total_signals: trades.len(),
        succeeded_count: succeeded,
        failed_count: failed,
        fake_breakout_recovered_count: fake_recovered,
        open_count: open_cnt,
        success_rate_pct: success_rate,
        directional_accuracy_pct: dir_accuracy,
        upcoming_suggestion: upcoming,
        trades,
    }
}

fn round2(v: f64) -> f64 {
    (v * 100.0).round() / 100.0
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_walkforward_zero_lookahead() {
        let mut candles = Vec::new();
        for i in 0..95 {
            let base = 100.0 + (i as f64) * 0.3 + ((i as f64) * 0.6).sin() * 2.5;
            candles.push(Candle {
                time: 1700000000 + i * 300,
                open: base - 0.4,
                high: base + 1.4,
                low: base - 1.4,
                close: base + 0.5,
                volume: 30000.0 + (i as f64) * 200.0,
            });
        }
        let rep = run_walkforward_backtest(&candles);
        assert_eq!(rep.total_candles, 95);
        assert!(rep.total_signals > 0, "Expected walk-forward signals");
        assert_eq!(
            rep.total_signals,
            rep.succeeded_count + rep.failed_count + rep.fake_breakout_recovered_count + rep.open_count
        );
    }
}
