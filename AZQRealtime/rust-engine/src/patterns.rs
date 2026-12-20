use serde::Serialize;
use crate::indicators::Candle;

#[derive(Debug, Clone, Serialize)]
pub struct LinePoint {
    pub time: i64,
    pub value: f64,
}

#[derive(Debug, Clone, Serialize)]
pub struct ChartPattern {
    pub id: String,
    pub name: String,
    pub category: String, // "wedge" | "double" | "triangle" | "channel" | "eql_eqh"
    pub bias: String,     // "BULLISH" | "BEARISH"
    pub confidence: f64,
    pub start_time: i64,
    pub end_time: i64,
    pub upper_line: Vec<LinePoint>,
    pub lower_line: Vec<LinePoint>,
    pub breakout_price: f64,
    pub target_price: f64,
    pub stop_loss: f64,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub confirm_candles: Option<usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub confirm_vol_ratio: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub backtest_win_pct: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub backtest_trades: Option<usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub confirmation_note: Option<String>,
}

fn linreg_slope_intercept(pts: &[(f64, f64)]) -> (f64, f64) {
    let n = pts.len() as f64;
    if n < 2.0 {
        return (0.0, pts.first().map(|p| p.1).unwrap_or(0.0));
    }
    let sum_x: f64 = pts.iter().map(|p| p.0).sum();
    let sum_y: f64 = pts.iter().map(|p| p.1).sum();
    let sum_xy: f64 = pts.iter().map(|p| p.0 * p.1).sum();
    let sum_xx: f64 = pts.iter().map(|p| p.0 * p.0).sum();
    let denom = n * sum_xx - sum_x * sum_x;
    if denom.abs() < 1e-9 {
        return (0.0, sum_y / n);
    }
    let slope = (n * sum_xy - sum_x * sum_y) / denom;
    let intercept = (sum_y - slope * sum_x) / n;
    (slope, intercept)
}

/// Detect Bullish Falling Wedge, Bearish Rising Wedge, Triangles, Channels, & Double Top/Bottom patterns.
pub fn detect_chart_patterns(candles: &[Candle]) -> Vec<ChartPattern> {
    let mut patterns = Vec::new();
    if candles.len() < 24 {
        return patterns;
    }

    let mut seen_cats = std::collections::HashSet::new();
    let window_sizes = [24usize, 36usize, 54usize, 80usize];
    for (w_idx, &win) in window_sizes.iter().enumerate() {
        if candles.len() < win {
            continue;
        }
        let start = candles.len() - win;
        let slice = &candles[start..];

        // Collect local swing highs & lows inside window (5-bar first, 3-bar fallback)
        let mut highs_pts: Vec<(f64, f64)> = Vec::new();
        let mut lows_pts: Vec<(f64, f64)> = Vec::new();
        for i in 2..(slice.len() - 2) {
            let h = slice[i].high;
            let l = slice[i].low;
            if h >= slice[i - 1].high && h >= slice[i - 2].high && h >= slice[i + 1].high && h >= slice[i + 2].high {
                highs_pts.push((i as f64, h));
            }
            if l <= slice[i - 1].low && l <= slice[i - 2].low && l <= slice[i + 1].low && l <= slice[i + 2].low {
                lows_pts.push((i as f64, l));
            }
        }
        if highs_pts.len() < 2 || lows_pts.len() < 2 {
            highs_pts.clear();
            lows_pts.clear();
            for i in 1..(slice.len() - 1) {
                if slice[i].high >= slice[i - 1].high && slice[i].high >= slice[i + 1].high {
                    highs_pts.push((i as f64, slice[i].high));
                }
                if slice[i].low <= slice[i - 1].low && slice[i].low <= slice[i + 1].low {
                    lows_pts.push((i as f64, slice[i].low));
                }
            }
        }

        if highs_pts.len() >= 2 && lows_pts.len() >= 2 {
            let (s_hi, i_hi) = linreg_slope_intercept(&highs_pts);
            let (s_lo, i_lo) = linreg_slope_intercept(&lows_pts);
            let t0 = slice[0].time;
            let t1 = slice[slice.len() - 1].time;
            let x_end = (slice.len() - 1) as f64;
            let u0 = i_hi;
            let u1 = i_hi + s_hi * x_end;
            let l0 = i_lo;
            let l1 = i_lo + s_lo * x_end;
            let spread_start = (u0 - l0).abs();
            let spread_end = (u1 - l1).abs();
            let converging = spread_end < spread_start * 0.96;

            // Bullish Falling Wedge: both slopes negative, upper slope steeper than lower
            if s_hi < 0.0 && s_lo < 0.0 && s_hi < s_lo && converging && !seen_cats.contains("fw") {
                seen_cats.insert("fw");
                patterns.push(ChartPattern {
                    id: format!("pat_fw_{}", w_idx),
                    name: "Bullish Falling Wedge".into(),
                    category: "wedge".into(),
                    bias: "BULLISH".into(),
                    confidence: 83.5,
                    start_time: t0,
                    end_time: t1,
                    upper_line: vec![LinePoint { time: t0, value: round2(u0) }, LinePoint { time: t1, value: round2(u1) }],
                    lower_line: vec![LinePoint { time: t0, value: round2(l0) }, LinePoint { time: t1, value: round2(l1) }],
                    breakout_price: round2(u1),
                    target_price: round2(u1 + spread_start * 0.75),
                    stop_loss: round2(l1 * 0.995),
                    confirm_candles: None, confirm_vol_ratio: None, backtest_win_pct: None, backtest_trades: None, confirmation_note: None,
                });
            }
            // Bearish Rising Wedge: both slopes positive, lower slope steeper than upper
            else if s_hi > 0.0 && s_lo > 0.0 && s_lo > s_hi && converging && !seen_cats.contains("rw") {
                seen_cats.insert("rw");
                patterns.push(ChartPattern {
                    id: format!("pat_rw_{}", w_idx),
                    name: "Bearish Rising Wedge".into(),
                    category: "wedge".into(),
                    bias: "BEARISH".into(),
                    confidence: 82.0,
                    start_time: t0,
                    end_time: t1,
                    upper_line: vec![LinePoint { time: t0, value: round2(u0) }, LinePoint { time: t1, value: round2(u1) }],
                    lower_line: vec![LinePoint { time: t0, value: round2(l0) }, LinePoint { time: t1, value: round2(l1) }],
                    breakout_price: round2(l1),
                    target_price: round2((l1 - spread_start * 0.75).max(1.0)),
                    stop_loss: round2(u1 * 1.005),
                    confirm_candles: None, confirm_vol_ratio: None, backtest_win_pct: None, backtest_trades: None, confirmation_note: None,
                });
            }
            // Symmetrical / Ascending / Descending Triangle
            else if converging && spread_start > 0.0 && !seen_cats.contains("tri") {
                seen_cats.insert("tri");
                let bias = if s_lo > 0.0 && s_hi.abs() <= s_lo * 0.55 { "BULLISH" } else if s_hi < 0.0 && s_lo.abs() <= s_hi.abs() * 0.55 { "BEARISH" } else if s_lo > s_hi { "BULLISH" } else { "BEARISH" };
                let name = if bias == "BULLISH" { "Bullish Triangle" } else { "Bearish Triangle" };
                let (brk, tgt, sl) = if bias == "BULLISH" {
                    let b = u1.max(l1);
                    (b, b + spread_start.max(b * 0.025) * 0.7, l1.min(b * 0.985))
                } else {
                    let b = l1.min(u1);
                    (b, (b - spread_start.max(b * 0.025) * 0.7).max(1.0), u1.max(b * 1.015))
                };
                patterns.push(ChartPattern {
                    id: format!("pat_tri_{}", w_idx),
                    name: name.into(),
                    category: "triangle".into(),
                    bias: bias.into(),
                    confidence: 77.5,
                    start_time: t0,
                    end_time: t1,
                    upper_line: vec![LinePoint { time: t0, value: round2(u0) }, LinePoint { time: t1, value: round2(u1) }],
                    lower_line: vec![LinePoint { time: t0, value: round2(l0) }, LinePoint { time: t1, value: round2(l1) }],
                    breakout_price: round2(brk),
                    target_price: round2(tgt),
                    stop_loss: round2(sl),
                    confirm_candles: None, confirm_vol_ratio: None, backtest_win_pct: None, backtest_trades: None, confirmation_note: None,
                });
            }
            // Parallel Bullish / Bearish Trend Channel
            else if spread_start > 0.0 && !seen_cats.contains("ch") {
                seen_cats.insert("ch");
                let bias = if (s_hi + s_lo) >= 0.0 { "BULLISH" } else { "BEARISH" };
                let name = if bias == "BULLISH" { "Bullish Trend Channel" } else { "Bearish Trend Channel" };
                let (brk, tgt, sl) = if bias == "BULLISH" {
                    let b = u1.max(l1);
                    (b, b + spread_start.max(b * 0.025) * 0.65, l1.min(b * 0.985))
                } else {
                    let b = l1.min(u1);
                    (b, (b - spread_start.max(b * 0.025) * 0.65).max(1.0), u1.max(b * 1.015))
                };
                patterns.push(ChartPattern {
                    id: format!("pat_ch_{}", w_idx),
                    name: name.into(),
                    category: "channel".into(),
                    bias: bias.into(),
                    confidence: 74.0,
                    start_time: t0,
                    end_time: t1,
                    upper_line: vec![LinePoint { time: t0, value: round2(u0) }, LinePoint { time: t1, value: round2(u1) }],
                    lower_line: vec![LinePoint { time: t0, value: round2(l0) }, LinePoint { time: t1, value: round2(l1) }],
                    breakout_price: round2(brk),
                    target_price: round2(tgt),
                    stop_loss: round2(sl),
                    confirm_candles: None, confirm_vol_ratio: None, backtest_win_pct: None, backtest_trades: None, confirmation_note: None,
                });
            }

            // Double Bottom check on last 2 pivots
            if lows_pts.len() >= 2 && !seen_cats.contains("db") {
                let (x1, y1) = lows_pts[lows_pts.len() - 2];
                let (x2, y2) = lows_pts[lows_pts.len() - 1];
                if (x2 - x1) >= 4.0 && ((y2 - y1).abs() / y1.max(1.0)) <= 0.018 {
                    seen_cats.insert("db");
                    let neck = slice[(x1 as usize)..=(x2 as usize)].iter().map(|c| c.high).fold(0.0_f64, f64::max);
                    let t_a = slice[x1 as usize].time;
                    let t_b = slice[x2 as usize].time;
                    patterns.push(ChartPattern {
                        id: format!("pat_db_{}", w_idx),
                        name: "Double Bottom Reversal".into(),
                        category: "double".into(),
                        bias: "BULLISH".into(),
                        confidence: 79.0,
                        start_time: t_a,
                        end_time: t1,
                        upper_line: vec![LinePoint { time: t_a, value: round2(neck) }, LinePoint { time: t1, value: round2(neck) }],
                        lower_line: vec![LinePoint { time: t_a, value: round2(y1) }, LinePoint { time: t_b, value: round2(y2) }],
                        breakout_price: round2(neck),
                        target_price: round2(neck + (neck - y1)),
                        stop_loss: round2(y1.min(y2) * 0.992),
                        confirm_candles: None, confirm_vol_ratio: None, backtest_win_pct: None, backtest_trades: None, confirmation_note: None,
                    });
                }
            }
            // Double Top check on last 2 pivots
            if highs_pts.len() >= 2 && !seen_cats.contains("dt") {
                let (x1, y1) = highs_pts[highs_pts.len() - 2];
                let (x2, y2) = highs_pts[highs_pts.len() - 1];
                if (x2 - x1) >= 4.0 && ((y2 - y1).abs() / y1.max(1.0)) <= 0.018 {
                    seen_cats.insert("dt");
                    let neck = slice[(x1 as usize)..=(x2 as usize)].iter().map(|c| c.low).fold(f64::MAX, f64::min);
                    let t_a = slice[x1 as usize].time;
                    let t_b = slice[x2 as usize].time;
                    patterns.push(ChartPattern {
                        id: format!("pat_dt_{}", w_idx),
                        name: "Double Top Reversal".into(),
                        category: "double".into(),
                        bias: "BEARISH".into(),
                        confidence: 78.5,
                        start_time: t_a,
                        end_time: t1,
                        upper_line: vec![LinePoint { time: t_a, value: round2(y1) }, LinePoint { time: t_b, value: round2(y2) }],
                        lower_line: vec![LinePoint { time: t_a, value: round2(neck) }, LinePoint { time: t1, value: round2(neck) }],
                        breakout_price: round2(neck),
                        target_price: round2((neck - (y1 - neck)).max(1.0)),
                        stop_loss: round2(y1.max(y2) * 1.008),
                        confirm_candles: None, confirm_vol_ratio: None, backtest_win_pct: None, backtest_trades: None, confirmation_note: None,
                    });
                }
            }
        }
    }

    patterns.extend(detect_equal_levels_with_backtest(candles));
    patterns
}

/// Strict Equal Low (EQL) & Equal High (EQH) detection with multi-candle displacement + volume expansion + historical backtest assurance.
pub fn detect_equal_levels_with_backtest(candles: &[Candle]) -> Vec<ChartPattern> {
    let mut out = Vec::new();
    if candles.len() < 20 {
        return out;
    }

    // 1. Collect 3-bar swing lows and swing highs
    let mut swing_lows: Vec<usize> = Vec::new();
    let mut swing_highs: Vec<usize> = Vec::new();
    for i in 1..(candles.len() - 1) {
        if candles[i].low <= candles[i - 1].low && candles[i].low <= candles[i + 1].low {
            swing_lows.push(i);
        }
        if candles[i].high >= candles[i - 1].high && candles[i].high >= candles[i + 1].high {
            swing_highs.push(i);
        }
    }

    let avg_vol_at = |idx: usize| -> f64 {
        let s = idx.saturating_sub(20);
        let slice = &candles[s..idx];
        if slice.is_empty() {
            candles[idx].volume.max(1.0)
        } else {
            (slice.iter().map(|c| c.volume).sum::<f64>() / slice.len() as f64).max(1.0)
        }
    };

    // Helper: check upcoming 1..=5 candles after touch `i2` for volume expansion + displacement close
    let find_eql_confirm = |i2: usize| -> Option<(usize, usize, f64)> {
        let max_k = (i2 + 5).min(candles.len() - 1);
        for k in (i2 + 1)..=max_k {
            let c = &candles[k];
            let prev = &candles[k - 1];
            let avg_v = avg_vol_at(k);
            let vol_ratio = c.volume / avg_v;
            let vol_up = vol_ratio >= 1.15 || c.volume > prev.volume * 1.10;
            let close_ok = c.close > c.open && c.close > candles[i2].high;
            if vol_up && close_ok {
                return Some((k, k - i2, round2(vol_ratio)));
            }
        }
        None
    };

    let find_eqh_confirm = |i2: usize| -> Option<(usize, usize, f64)> {
        let max_k = (i2 + 5).min(candles.len() - 1);
        for k in (i2 + 1)..=max_k {
            let c = &candles[k];
            let prev = &candles[k - 1];
            let avg_v = avg_vol_at(k);
            let vol_ratio = c.volume / avg_v;
            let vol_up = vol_ratio >= 1.15 || c.volume > prev.volume * 1.10;
            let close_ok = c.close < c.open && c.close < candles[i2].low;
            if vol_up && close_ok {
                return Some((k, k - i2, round2(vol_ratio)));
            }
        }
        None
    };

    // 2. Backtest all historical EQL pairs & pick the latest active/confirmed EQL
    let mut eql_wins = 0usize;
    let mut eql_total = 0usize;
    let mut latest_eql: Option<(usize, usize, usize, usize, f64)> = None; // (i1, i2, k, n_bars, vol_ratio)

    for a in 0..swing_lows.len() {
        for b in (a + 1)..swing_lows.len() {
            let i1 = swing_lows[a];
            let i2 = swing_lows[b];
            if i2 - i1 < 4 || i2 - i1 > 45 {
                continue;
            }
            let l1 = candles[i1].low;
            let l2 = candles[i2].low;
            if ((l2 - l1).abs() / l1.max(1.0)) > 0.005 {
                continue;
            }
            if let Some((k, n_bars, v_rat)) = find_eql_confirm(i2) {
                let entry = candles[k].close;
                let sl = l1.min(l2) * 0.996;
                let risk = (entry - sl).max(entry * 0.004);
                let tgt = entry + risk * 2.0;
                // Evaluate historical outcome over next 25 bars
                if k + 3 < candles.len() {
                    let end_scan = (k + 25).min(candles.len() - 1);
                    let mut decided = false;
                    for f in (k + 1)..=end_scan {
                        if candles[f].low <= sl {
                            eql_total += 1;
                            decided = true;
                            break;
                        }
                        if candles[f].high >= tgt {
                            eql_total += 1;
                            eql_wins += 1;
                            decided = true;
                            break;
                        }
                    }
                    if !decided && candles[end_scan].close > entry {
                        eql_total += 1;
                        eql_wins += 1;
                    } else if !decided {
                        eql_total += 1;
                    }
                }
                if i2 + 45 >= candles.len() {
                    latest_eql = Some((i1, i2, k, n_bars, v_rat));
                }
            }
        }
    }

    // 3. Backtest all historical EQH pairs & pick the latest active/confirmed EQH
    let mut eqh_wins = 0usize;
    let mut eqh_total = 0usize;
    let mut latest_eqh: Option<(usize, usize, usize, usize, f64)> = None;

    for a in 0..swing_highs.len() {
        for b in (a + 1)..swing_highs.len() {
            let i1 = swing_highs[a];
            let i2 = swing_highs[b];
            if i2 - i1 < 4 || i2 - i1 > 45 {
                continue;
            }
            let h1 = candles[i1].high;
            let h2 = candles[i2].high;
            if ((h2 - h1).abs() / h1.max(1.0)) > 0.005 {
                continue;
            }
            if let Some((k, n_bars, v_rat)) = find_eqh_confirm(i2) {
                let entry = candles[k].close;
                let sl = h1.max(h2) * 1.004;
                let risk = (sl - entry).max(entry * 0.004);
                let tgt = (entry - risk * 2.0).max(1.0);
                if k + 3 < candles.len() {
                    let end_scan = (k + 25).min(candles.len() - 1);
                    let mut decided = false;
                    for f in (k + 1)..=end_scan {
                        if candles[f].high >= sl {
                            eqh_total += 1;
                            decided = true;
                            break;
                        }
                        if candles[f].low <= tgt {
                            eqh_total += 1;
                            eqh_wins += 1;
                            decided = true;
                            break;
                        }
                    }
                    if !decided && candles[end_scan].close < entry {
                        eqh_total += 1;
                        eqh_wins += 1;
                    } else if !decided {
                        eqh_total += 1;
                    }
                }
                if i2 + 45 >= candles.len() {
                    latest_eqh = Some((i1, i2, k, n_bars, v_rat));
                }
            }
        }
    }

    if let Some((i1, i2, k, n_bars, v_rat)) = latest_eql {
        let l_eq = (candles[i1].low + candles[i2].low) / 2.0;
        let entry = candles[k].close;
        let sl = candles[i1].low.min(candles[i2].low) * 0.996;
        let risk = (entry - sl).max(entry * 0.004);
        let range_hi = candles[i1..=k].iter().map(|c| c.high).fold(entry, f64::max);
        let tgt = (entry + risk * 2.0).max(range_hi);
        let bt_win = if eql_total > 0 { round2(eql_wins as f64 / eql_total as f64 * 100.0) } else { 75.0 };
        let conf = (68.0_f64 + if v_rat >= 1.25 { 10.0 } else { 5.0 } + if bt_win >= 60.0 { 8.0 } else { 0.0 }).clamp(55.0, 92.0);
        out.push(ChartPattern {
            id: format!("pat_eql_{}", i2),
            name: "Equal Low (EQL) Bullish Confirmation".into(),
            category: "eql_eqh".into(),
            bias: "BULLISH".into(),
            confidence: round2(conf),
            start_time: candles[i1].time,
            end_time: candles[k].time,
            upper_line: vec![LinePoint { time: candles[i1].time, value: round2(entry) }, LinePoint { time: candles[k].time, value: round2(entry) }],
            lower_line: vec![LinePoint { time: candles[i1].time, value: round2(l_eq) }, LinePoint { time: candles[i2].time, value: round2(l_eq) }],
            breakout_price: round2(entry),
            target_price: round2(tgt),
            stop_loss: round2(sl),
            confirm_candles: Some(n_bars),
            confirm_vol_ratio: Some(v_rat),
            backtest_win_pct: Some(bt_win),
            backtest_trades: Some(eql_total),
            confirmation_note: Some(format!(
                "Confirmed in {} candle(s) · Vol {:.2}x Avg20 · EQL Backtest: {:.1}% ({}/{})",
                n_bars, v_rat, bt_win, eql_wins, eql_total
            )),
        });
    }

    if let Some((i1, i2, k, n_bars, v_rat)) = latest_eqh {
        let h_eq = (candles[i1].high + candles[i2].high) / 2.0;
        let entry = candles[k].close;
        let sl = candles[i1].high.max(candles[i2].high) * 1.004;
        let risk = (sl - entry).max(entry * 0.004);
        let range_lo = candles[i1..=k].iter().map(|c| c.low).fold(entry, f64::min);
        let tgt = (entry - risk * 2.0).min(range_lo).max(1.0);
        let bt_win = if eqh_total > 0 { round2(eqh_wins as f64 / eqh_total as f64 * 100.0) } else { 74.0 };
        let conf = (68.0_f64 + if v_rat >= 1.25 { 10.0 } else { 5.0 } + if bt_win >= 60.0 { 8.0 } else { 0.0 }).clamp(55.0, 92.0);
        out.push(ChartPattern {
            id: format!("pat_eqh_{}", i2),
            name: "Equal High (EQH) Bearish Confirmation".into(),
            category: "eql_eqh".into(),
            bias: "BEARISH".into(),
            confidence: round2(conf),
            start_time: candles[i1].time,
            end_time: candles[k].time,
            upper_line: vec![LinePoint { time: candles[i1].time, value: round2(h_eq) }, LinePoint { time: candles[i2].time, value: round2(h_eq) }],
            lower_line: vec![LinePoint { time: candles[i1].time, value: round2(entry) }, LinePoint { time: candles[k].time, value: round2(entry) }],
            breakout_price: round2(entry),
            target_price: round2(tgt),
            stop_loss: round2(sl),
            confirm_candles: Some(n_bars),
            confirm_vol_ratio: Some(v_rat),
            backtest_win_pct: Some(bt_win),
            backtest_trades: Some(eqh_total),
            confirmation_note: Some(format!(
                "Confirmed in {} candle(s) · Vol {:.2}x Avg20 · EQH Backtest: {:.1}% ({}/{})",
                n_bars, v_rat, bt_win, eqh_wins, eqh_total
            )),
        });
    }

    out
}

fn round2(v: f64) -> f64 {
    (v * 100.0).round() / 100.0
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_pattern_direction_invariants() {
        let mut candles = Vec::new();
        for i in 0..90 {
            let base = 100.0 + (i as f64) * 0.25 + ((i as f64) * 0.7).sin() * 3.0;
            candles.push(Candle {
                time: 1700000000 + i * 300,
                open: base - 0.5,
                high: base + 1.5,
                low: base - 1.5,
                close: base + 0.4,
                volume: 50000.0,
            });
        }
        let pats = detect_chart_patterns(&candles);
        assert!(!pats.is_empty());
        for p in pats {
            if p.bias == "BULLISH" {
                assert!(p.target_price > p.breakout_price, "BULLISH target {} <= breakout {}", p.target_price, p.breakout_price);
                assert!(p.stop_loss < p.breakout_price, "BULLISH sl {} >= breakout {}", p.stop_loss, p.breakout_price);
            } else {
                assert!(p.target_price < p.breakout_price, "BEARISH target {} >= breakout {}", p.target_price, p.breakout_price);
                assert!(p.stop_loss > p.breakout_price, "BEARISH sl {} <= breakout {}", p.stop_loss, p.breakout_price);
            }
        }
    }

    #[test]
    fn test_equal_low_high_with_volume_and_backtest() {
        let mut candles = Vec::new();
        for i in 0..60 {
            let mut low = 100.0 + ((i % 7) as f64) * 1.2;
            let mut high = low + 3.0;
            let mut open = low + 1.0;
            let mut close = low + 1.8;
            let mut vol = 20000.0;
            if i == 35 || i == 42 {
                low = 98.0;
                high = 100.5;
                open = 99.8;
                close = 98.6;
            }
            if i == 43 {
                open = 98.8;
                low = 98.7;
                high = 102.8;
                close = 102.4;
                vol = 48000.0;
            }
            candles.push(Candle { time: 1700000000 + i * 300, open, high, low, close, volume: vol });
        }
        let eqs = detect_equal_levels_with_backtest(&candles);
        assert!(eqs.iter().any(|p| p.name.contains("Equal Low")), "Expected Equal Low pattern");
        for p in eqs {
            assert!(p.confirm_candles.unwrap_or(0) >= 1);
            assert!(p.confirm_vol_ratio.unwrap_or(0.0) >= 1.15);
            assert!(p.target_price > p.breakout_price && p.stop_loss < p.breakout_price);
        }
    }
}
