"""Chunk 3 (with the labels dial): features known at the entry-day close. Reuses features.vol_features
(iv_rv_gap, iv_pct, term_slope, skew, days_to_earnings); adds callput_iv_gap, ret_1/5/20, mom_12_1, rev_5,
rel_spread, rv_20, spy_iv_regime (SPY's IV percentile that day). F2's hist_implied_vs_actual_earnings_move is
score_f2 on the earnings rows (labels.earnings_labels).

Leak detector: the same features are also computed one trading day EARLIER (lag_ columns). A real signal decays
a little with one more day of staleness; a score whose rank IC collapses from day t to day t-1 is flagged LEAK?
(it may be using the entry day's own move). Plus a code test that truncating the data after the entry day changes
nothing.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..features import _atm, atm_iv_series, iv_percentile, vol_features, vol_settings

FEATURES = ["iv_atm", "rv_20", "iv_rv_gap", "iv_pct", "term_slope", "skew", "callput_iv_gap", "days_to_earnings",
            "ret_1", "ret_5", "ret_20", "mom_12_1", "rev_5", "rel_spread", "spy_iv_regime"]
SCORE_INPUTS = ["iv_rv_gap", "callput_iv_gap", "skew", "term_slope"]


def callput_gap(chain: pd.DataFrame | None, und, target_dte: float) -> float:
    """Call IV - put IV at the same ATM strike and expiry (expiry nearest target_dte). NaN if either is missing."""
    if chain is None or chain.empty or und is None or not np.isfinite(und):
        return np.nan
    c = chain[chain["iv"].notna() & (chain["iv"] > 0)]
    if c.empty:
        return np.nan
    dte = (pd.to_datetime(c["expiry"]) - pd.to_datetime(c["date"])).dt.days
    c = c[(dte - target_dte).abs() == (dte - target_dte).abs().min()]
    k = c.loc[(c["strike"] - und).abs().idxmin(), "strike"]
    at = c[c["strike"] == k].set_index("type")["iv"]
    return float(at["C"] - at["P"]) if "C" in at and "P" in at else np.nan


def atm_spread(chain: pd.DataFrame | None, und, target_dte: float) -> float:
    if chain is None or chain.empty or und is None or not np.isfinite(und):
        return np.nan
    dte = (pd.to_datetime(chain["expiry"]) - pd.to_datetime(chain["date"])).dt.days
    c = chain[(dte - target_dte).abs() == (dte - target_dte).abs().min()]
    k = c.loc[(c["strike"] - und).abs().idxmin(), "strike"]
    at = c[c["strike"] == k].set_index("type")
    if not {"C", "P"} <= set(at.index):
        return np.nan
    b, a = at["bid"].sum(), at["ask"].sum()
    return float((a - b) / ((a + b) / 2) * 100) if a + b > 0 else np.nan


def _with_dte(opts: pd.DataFrame) -> pd.DataFrame:
    o = opts.assign(date=pd.to_datetime(opts["date"]), expiry=pd.to_datetime(opts["expiry"]))
    return o.assign(dte=(o["expiry"] - o["date"]).dt.days)


def iv_series(opts: pd.DataFrame, closes: pd.Series, cfg: dict) -> pd.Series:
    if opts.empty:
        return pd.Series(dtype="float64")
    by_day = dict(tuple(_with_dte(opts).groupby("date")))
    return atm_iv_series(by_day, lambda d: closes.get(d), vol_settings(cfg)["target_dte"])


def spy_regime(spy_opts: pd.DataFrame, spy_closes: pd.Series, cfg: dict) -> pd.Series:
    """SPY's ATM IV percentile per day (market fear regime), today and earlier only."""
    s = iv_series(spy_opts, spy_closes, cfg)
    v = vol_settings(cfg)
    return pd.Series({d: iv_percentile(s, d, v["rank_days"], v["rank_min_days"]) for d in s.index}, dtype="float64")


def ticker_features(ticker: str, stock: pd.DataFrame, opts: pd.DataFrame, earnings: pd.DataFrame | None,
                    dates: list, cfg: dict, spy_ivpct: pd.Series | None = None,
                    ivs: pd.Series | None = None) -> pd.DataFrame:
    """One row per date in `dates` (must be stock trading days) with FEATURES, from data on or before that date."""
    v = vol_settings(cfg)
    stock = stock.sort_values("date").reset_index(drop=True)
    dts = pd.to_datetime(stock["date"])
    pos = {d: i for i, d in enumerate(dts)}
    raw = pd.Series(stock["close"].to_numpy(dtype="float64"), index=dts)
    adj = stock["adj_close"].to_numpy(dtype="float64")
    o = _with_dte(opts) if len(opts) else opts
    by_day = dict(tuple(o.groupby("date"))) if len(o) else {}
    ivs = ivs if ivs is not None else iv_series(opts, raw, cfg)
    rows = []
    for d in dates:
        d = pd.Timestamp(d)
        i = pos.get(d)
        if i is None:
            continue
        ret = lambda n: (adj[i] / adj[i - n] - 1) * 100 if i >= n else np.nan  # noqa: E731
        rv = float(np.std(np.diff(np.log(adj[i - 20:i + 1])), ddof=1) * np.sqrt(252)) if i >= 20 else np.nan
        ch, und = by_day.get(d), raw.iloc[i]
        vf = vol_features(ch, und, d, ivs, rv, earnings, cfg) if ch is not None else \
            {k: np.nan for k in ("iv_rv_gap", "iv_pct", "term_slope", "skew", "days_to_earnings")}
        rows.append({"ticker": ticker, "entry_date": d, "iv_atm": ivs.get(d, np.nan), "rv_20": rv, **vf,
                     "callput_iv_gap": callput_gap(ch, und, v["target_dte"]),
                     "ret_1": ret(1), "ret_5": ret(5), "ret_20": ret(20),
                     "mom_12_1": (adj[i - 21] / adj[i - 252] - 1) * 100 if i >= 252 else np.nan,
                     "rev_5": -ret(5), "rel_spread": atm_spread(ch, und, v["target_dte"]),
                     "spy_iv_regime": spy_ivpct.get(d, np.nan) if spy_ivpct is not None else np.nan})
    return pd.DataFrame(rows, columns=["ticker", "entry_date"] + FEATURES)


def with_lag(ticker: str, stock: pd.DataFrame, opts: pd.DataFrame, earnings, dates: list, cfg: dict,
             spy_ivpct=None) -> pd.DataFrame:
    """Features at each date plus lag_<score input> = the same input one trading day earlier (leak detector)."""
    raw = pd.Series(stock["close"].to_numpy(dtype="float64"), index=pd.to_datetime(stock["date"]))
    ivs = iv_series(opts, raw, cfg)
    now = ticker_features(ticker, stock, opts, earnings, dates, cfg, spy_ivpct, ivs)
    dts = list(pd.to_datetime(stock["date"]).sort_values())
    prev = {d: dts[dts.index(pd.Timestamp(d)) - 1] for d in dates if pd.Timestamp(d) in dts and dts.index(pd.Timestamp(d)) > 0}
    lag = ticker_features(ticker, stock, opts, earnings, list(prev.values()), cfg, spy_ivpct, ivs)
    lag = lag.set_index("entry_date")[SCORE_INPUTS].add_prefix("lag_")
    back = {p: d for d, p in prev.items()}
    lag.index = [back[p] for p in lag.index]
    return now.merge(lag, left_on="entry_date", right_index=True, how="left")


def scores(panel: pd.DataFrame) -> pd.DataFrame:
    """Family scores (high = trade). F1 = rv_20 - IV (= -iv_rv_gap); F4 = term_slope; F3 = within-date rank of
    callput_iv_gap minus rank of skew (needs both). lag_ versions for the leak detector."""
    p = panel.copy()
    for pre in ("", "lag_"):
        p[f"{pre}score_f1"] = -p[f"{pre}iv_rv_gap"]
        p[f"{pre}score_f4"] = p[f"{pre}term_slope"]
        g = p.groupby("entry_date")
        a, b = g[f"{pre}callput_iv_gap"].rank(pct=True), g[f"{pre}skew"].rank(pct=True)
        p[f"{pre}score_f3"] = a - b
    return p
