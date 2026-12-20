use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Candle {
    pub time: i64,
    pub open: f64,
    pub high: f64,
    pub low: f64,
    pub close: f64,
    pub volume: f64,
}

pub fn ema_series(values: &[f64], period: usize) -> Vec<Option<f64>> {
    let mut out = vec![None; values.len()];
    if values.is_empty() || period == 0 {
        return out;
    }
    let k = 2.0 / (period as f64 + 1.0);
    let mut prev = values[0];
    for (i, &v) in values.iter().enumerate() {
        prev = if i == 0 { v } else { v * k + prev * (1.0 - k) };
        if i + 1 >= period.min(values.len()) {
            out[i] = Some((prev * 100.0).round() / 100.0);
        }
    }
    out
}

pub fn rsi_series(closes: &[f64], period: usize) -> Vec<Option<f64>> {
    let mut out = vec![None; closes.len()];
    if closes.len() <= period {
        return out;
    }
    let mut gains = 0.0;
    let mut losses = 0.0;
    for i in 1..=period {
        let diff = closes[i] - closes[i - 1];
        if diff >= 0.0 {
            gains += diff;
        } else {
            losses -= diff;
        }
    }
    let mut avg_g = gains / period as f64;
    let mut avg_l = losses / period as f64;
    out[period] = Some(calc_rsi(avg_g, avg_l));
    for i in (period + 1)..closes.len() {
        let diff = closes[i] - closes[i - 1];
        let g = if diff > 0.0 { diff } else { 0.0 };
        let l = if diff < 0.0 { -diff } else { 0.0 };
        avg_g = (avg_g * (period as f64 - 1.0) + g) / period as f64;
        avg_l = (avg_l * (period as f64 - 1.0) + l) / period as f64;
        out[i] = Some(calc_rsi(avg_g, avg_l));
    }
    out
}

fn calc_rsi(avg_g: f64, avg_l: f64) -> f64 {
    if avg_l <= 1e-9 {
        return 100.0;
    }
    let rs = avg_g / avg_l;
    let v = 100.0 - (100.0 / (1.0 + rs));
    (v * 100.0).round() / 100.0
}

pub fn atr_series(candles: &[Candle], period: usize) -> Vec<Option<f64>> {
    let mut out = vec![None; candles.len()];
    if candles.len() < 2 || period == 0 {
        return out;
    }
    let mut trs = Vec::with_capacity(candles.len());
    trs.push(candles[0].high - candles[0].low);
    for i in 1..candles.len() {
        let hl = candles[i].high - candles[i].low;
        let hc = (candles[i].high - candles[i - 1].close).abs();
        let lc = (candles[i].low - candles[i - 1].close).abs();
        trs.push(hl.max(hc).max(lc));
    }
    let mut atr = trs[0];
    for (i, &tr) in trs.iter().enumerate() {
        atr = if i < period {
            trs[..=i].iter().sum::<f64>() / (i + 1) as f64
        } else {
            (atr * (period as f64 - 1.0) + tr) / period as f64
        };
        if i + 1 >= period.min(candles.len()) {
            out[i] = Some((atr * 100.0).round() / 100.0);
        }
    }
    out
}

pub fn vwap_series(candles: &[Candle]) -> Vec<Option<f64>> {
    let mut out = vec![None; candles.len()];
    let mut cum_pv = 0.0;
    let mut cum_v = 0.0;
    for (i, c) in candles.iter().enumerate() {
        let tp = (c.high + c.low + c.close) / 3.0;
        let v = c.volume.max(1.0);
        cum_pv += tp * v;
        cum_v += v;
        out[i] = Some(((cum_pv / cum_v) * 100.0).round() / 100.0);
    }
    out
}
