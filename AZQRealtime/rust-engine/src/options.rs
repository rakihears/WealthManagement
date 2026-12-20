use serde::{Deserialize, Serialize};
use std::f64::consts::PI;

#[derive(Debug, Deserialize)]
pub struct GreeksRequest {
    pub spot: f64,
    pub strike: f64,
    pub t_years: f64,
    pub r_rate: f64,
    pub iv: f64,
    pub option_type: String, // "CE" | "PE"
}

#[derive(Debug, Serialize)]
pub struct GreeksResponse {
    pub price: f64,
    pub delta: f64,
    pub gamma: f64,
    pub theta_daily: f64,
    pub vega: f64,
}

fn norm_cdf(x: f64) -> f64 {
    0.5 * (1.0 + erf(x / 2.0_f64.sqrt()))
}

fn norm_pdf(x: f64) -> f64 {
    (-0.5 * x * x).exp() / (2.0 * PI).sqrt()
}

/// Abramowitz & Stegun erf approximation (max error ~1.5e-7)
fn erf(x: f64) -> f64 {
    let sign = if x < 0.0 { -1.0 } else { 1.0 };
    let x = x.abs();
    let t = 1.0 / (1.0 + 0.3275911 * x);
    let y = 1.0 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * (-x * x).exp();
    sign * y
}

pub fn compute_bs_greeks(req: &GreeksRequest) -> GreeksResponse {
    let s = req.spot.max(1.0);
    let k = req.strike.max(1.0);
    let t = req.t_years.max(1e-4);
    let r = req.r_rate;
    let sigma = req.iv.max(0.01);

    let sqrt_t = t.sqrt();
    let d1 = ((s / k).ln() + (r + 0.5 * sigma * sigma) * t) / (sigma * sqrt_t);
    let d2 = d1 - sigma * sqrt_t;
    let is_call = req.option_type.to_uppercase() != "PE";

    let price = if is_call {
        s * norm_cdf(d1) - k * (-r * t).exp() * norm_cdf(d2)
    } else {
        k * (-r * t).exp() * norm_cdf(-d2) - s * norm_cdf(-d1)
    };
    let delta = if is_call { norm_cdf(d1) } else { norm_cdf(d1) - 1.0 };
    let gamma = norm_pdf(d1) / (s * sigma * sqrt_t);
    let vega = s * norm_pdf(d1) * sqrt_t / 100.0;
    let theta_annual = if is_call {
        -(s * norm_pdf(d1) * sigma) / (2.0 * sqrt_t) - r * k * (-r * t).exp() * norm_cdf(d2)
    } else {
        -(s * norm_pdf(d1) * sigma) / (2.0 * sqrt_t) + r * k * (-r * t).exp() * norm_cdf(-d2)
    };

    GreeksResponse {
        price: round4(price),
        delta: round4(delta),
        gamma: round4(gamma),
        theta_daily: round4(theta_annual / 365.0),
        vega: round4(vega),
    }
}

fn round4(v: f64) -> f64 {
    (v * 10000.0).round() / 10000.0
}
