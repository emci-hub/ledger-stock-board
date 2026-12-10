"""Black-Scholes arithmetic shared by the split brain, the ThetaData adapter's IV and the trader ticket.
Pure math: no data, no judgment. Rate defaults to 0 (callers pass config's value)."""
from __future__ import annotations

import numpy as np
from scipy.stats import norm


def _d1d2(S, K, T, sigma, r):
    T_ = np.maximum(T, 1e-9)
    vs = sigma * np.sqrt(T_)
    d1 = (np.log(S / K) + (r + sigma ** 2 / 2) * T_) / vs
    return d1, d1 - vs, T_


def bs_price(S, K, T, sigma, kind: str, r: float = 0.0):
    """Value per share. T in years; at T <= 0 the payoff."""
    S, K, T, sigma = (np.asarray(a, dtype="float64") for a in (S, K, T, sigma))
    intrinsic = np.maximum(S - K, 0) if kind == "C" else np.maximum(K - S, 0)
    d1, d2, T_ = _d1d2(S, K, T, sigma, r)
    if kind == "C":
        v = S * norm.cdf(d1) - K * np.exp(-r * T_) * norm.cdf(d2)
    else:
        v = K * np.exp(-r * T_) * norm.cdf(-d2) - S * norm.cdf(-d1)
    return np.where(T > 0, v, intrinsic)


def greeks(S, K, T, sigma, kind: str, r: float = 0.0) -> dict:
    """delta (per share), theta (per share per calendar day), vega (per share per 1 IV point)."""
    S, K, T, sigma = (np.asarray(a, dtype="float64") for a in (S, K, T, sigma))
    d1, d2, T_ = _d1d2(S, K, T, sigma, r)
    pdf = norm.pdf(d1)
    delta = norm.cdf(d1) if kind == "C" else norm.cdf(d1) - 1
    decay = -S * pdf * sigma / (2 * np.sqrt(T_))
    carry = r * K * np.exp(-r * T_) * (norm.cdf(d2) if kind == "C" else -norm.cdf(-d2))
    theta_year = decay - carry
    return {"delta": delta, "theta_per_day": theta_year / 365, "vega_per_point": S * pdf * np.sqrt(T_) / 100}


def implied_vol(price, S, K, T, kind: str, r: float = 0.0, lo: float = 1e-3, hi: float = 5.0,
                iters: int = 60):
    """IV that makes bs_price match price (bisection, vectorised). NaN where the price is outside what any IV
    in [lo, hi] can give (below intrinsic, or no time left)."""
    price, S, K, T = (np.asarray(a, dtype="float64") for a in (price, S, K, T))
    a, b = np.full(price.shape, lo), np.full(price.shape, hi)
    pa, pb = bs_price(S, K, T, a, kind, r), bs_price(S, K, T, b, kind, r)
    bad = ~((price >= pa) & (price <= pb) & (T > 0) & np.isfinite(price))
    for _ in range(iters):
        m = (a + b) / 2
        up = bs_price(S, K, T, m, kind, r) < price
        a, b = np.where(up, m, a), np.where(up, b, m)
    return np.where(bad, np.nan, (a + b) / 2)
