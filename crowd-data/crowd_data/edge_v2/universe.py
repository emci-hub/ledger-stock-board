"""Chunk 1 (dial edge_v2.universe): AI core + control group + benchmarks, the frozen filters, and the
correlation check (how many truly independent names there are).

Filters (PREREGISTRATION.md section 3), every name: option rows exist; >= min_stock_years of stock history;
>= min_test_option_days days inside the test window with an ATM call+put pair in the spread_dte window; on at least
min_good_day_pct of those days the pair's quoted spread is <= max_spread_pct of mid with bid > 0 on both legs.
A name that fails is logged with the reason, never used.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import settings


def ai_core(cfg: dict) -> list[str]:
    t, U = cfg["tickers"], settings(cfg, "universe")
    skip = {s.upper() for s in t.get("not_us_listed", [])}
    out: list[str] = []
    for g in U["groups"]:
        block = t.get(g) or []
        names = [s for v in block.values() for s in v] if isinstance(block, dict) else list(block)
        for s in names:
            s = s.upper()
            if s not in skip and s not in out:
                out.append(s)
    return out


def control_pool(cfg: dict) -> dict[str, list[str]]:
    return {sec: [s.upper() for s in names] for sec, names in settings(cfg, "universe")["control_pool"].items()}


def atm_pairs(options: pd.DataFrame, closes: pd.Series, dte_lo: float, dte_hi: float) -> pd.DataFrame:
    """Per day: the ATM call+put (same expiry and strike, expiry inside [dte_lo, dte_hi], expiry nearest the window
    middle, strike nearest the raw close). Columns date, expiry, strike, bid_c, ask_c, bid_p, ask_p."""
    if options.empty:
        return pd.DataFrame(columns=["date", "expiry", "strike", "bid_c", "ask_c", "bid_p", "ask_p"])
    o = options.copy()
    o["dte"] = (pd.to_datetime(o["expiry"]) - pd.to_datetime(o["date"])).dt.days
    o = o[o["dte"].between(dte_lo, dte_hi)]
    o = o.assign(close=pd.to_datetime(o["date"]).map(closes)).dropna(subset=["close"])
    if o.empty:
        return pd.DataFrame(columns=["date", "expiry", "strike", "bid_c", "ask_c", "bid_p", "ask_p"])
    w = o.pivot_table(index=["date", "expiry", "strike", "close", "dte"], columns="type", values=["bid", "ask"],
                      aggfunc="first")
    w.columns = [f"{a}_{b.lower()}" for a, b in w.columns]
    w = w.reset_index()
    need = ["bid_c", "ask_c", "bid_p", "ask_p"]
    for c in need:
        if c not in w:
            w[c] = np.nan
    w = w.dropna(subset=["ask_c", "ask_p"])
    mid_dte = (dte_lo + dte_hi) / 2
    w = w.assign(_d=(w["dte"] - mid_dte).abs(), _k=(w["strike"] - w["close"]).abs())
    w = w.sort_values(["date", "_d", "_k"]).drop_duplicates("date")
    return w[["date", "expiry", "strike"] + need].reset_index(drop=True)


def check_name(ticker: str, stock: pd.DataFrame | None, options: pd.DataFrame, cfg: dict) -> dict:
    """Apply the frozen filters. Returns {ticker, ok, reason, stock_years, test_days, good_day_pct}."""
    U = settings(cfg, "universe")
    out = {"ticker": ticker, "ok": False, "reason": None, "stock_years": None, "test_days": 0, "good_day_pct": None}
    if stock is None or stock.empty:
        out["reason"] = "no stock prices"
        return out
    d = pd.to_datetime(stock["date"])
    out["stock_years"] = round((d.max() - d.min()).days / 365.25, 2)
    if options is None or options.empty:
        out["reason"] = "no DoltHub option rows"
        return out
    if out["stock_years"] < U["min_stock_years"]:
        out["reason"] = f"only {out['stock_years']} years of stock history"
        return out
    closes = pd.Series(pd.to_numeric(stock["close"], errors="coerce").values, index=d)
    lo, hi = U["spread_dte"]
    p = atm_pairs(options, closes, lo, hi)
    p = p[(pd.to_datetime(p["date"]) >= U["test_start"]) & (pd.to_datetime(p["date"]) <= U["test_end"])]
    out["test_days"] = int(len(p))
    if len(p) < U["min_test_option_days"]:
        out["reason"] = f"only {len(p)} test-window days with an ATM {lo}-{hi} DTE pair"
        return out
    mid = (p["bid_c"] + p["ask_c"] + p["bid_p"] + p["ask_p"]) / 2
    spread = (p["ask_c"] + p["ask_p"] - p["bid_c"] - p["bid_p"]) / mid * 100
    good = (p["bid_c"] > 0) & (p["bid_p"] > 0) & (spread <= U["max_spread_pct"])
    out["good_day_pct"] = round(float(good.mean() * 100), 1)
    if out["good_day_pct"] < U["min_good_day_pct"]:
        out["reason"] = f"spread <= {U['max_spread_pct']}% with bid > 0 on only {out['good_day_pct']}% of days"
        return out
    out["ok"] = True
    return out


def dollar_volume(stock: pd.DataFrame | None, year: int) -> float:
    """Average daily stock dollar volume in a calendar year (adj close x adj volume, split-proof). NaN if none."""
    if stock is None or stock.empty:
        return np.nan
    s = stock[pd.to_datetime(stock["date"]).dt.year == year]
    vol = s["adj_volume"] if "adj_volume" in s else s.get("volume")
    px = s["adj_close"] if "adj_close" in s else s.get("close")
    if vol is None or px is None or s.empty:
        return np.nan
    dv = (pd.to_numeric(px, errors="coerce") * pd.to_numeric(vol, errors="coerce")).dropna()
    return float(dv.mean()) if len(dv) else np.nan


def rank_control(dollar_vols: dict[str, float], cfg: dict) -> dict[str, list[str]]:
    """Control pool per sector, highest 2020 dollar volume first (names with no 2020 data go last)."""
    out = {}
    for sec, names in control_pool(cfg).items():
        out[sec] = sorted(names, key=lambda n: (np.isnan(dollar_vols.get(n, np.nan)), -np.nan_to_num(dollar_vols.get(n, np.nan))))
    return out


def pick_control(ranked: dict[str, list[str]], checks: dict[str, dict], cfg: dict) -> dict[str, list[str]]:
    """Top control_per_sector names per sector, in rank order, that passed the filters."""
    k = settings(cfg, "universe")["control_per_sector"]
    return {sec: [n for n in names if checks.get(n, {}).get("ok")][:k] for sec, names in ranked.items()}


# ---- correlation check ----

def avg_pairwise_corr(wide: pd.DataFrame, min_overlap: int = 10) -> float:
    """Average pairwise correlation of the columns (names), pairs with >= min_overlap common rows. NaN if none."""
    c = wide.corr(min_periods=min_overlap).to_numpy()
    iu = np.triu_indices_from(c, k=1)
    vals = c[iu]
    vals = vals[~np.isnan(vals)]
    return float(vals.mean()) if len(vals) else np.nan


def residualize(wide: pd.DataFrame, factors: pd.DataFrame) -> pd.DataFrame:
    """Each column minus its OLS fit on the factor columns (same index). Rows with a missing factor drop out."""
    f = factors.reindex(wide.index).dropna()
    out = pd.DataFrame(index=f.index, columns=wide.columns, dtype="float64")
    X = np.column_stack([np.ones(len(f)), f.to_numpy()])
    for col in wide.columns:
        y = wide[col].reindex(f.index)
        m = y.notna().to_numpy()
        if m.sum() <= X.shape[1] + 2:
            continue
        beta, *_ = np.linalg.lstsq(X[m], y.to_numpy()[m], rcond=None)
        out.loc[m, col] = y.to_numpy()[m] - X[m] @ beta
    return out


def r2_vs(wide: pd.DataFrame, factor: pd.Series) -> dict[str, float]:
    out = {}
    for col in wide.columns:
        j = pd.concat([wide[col], factor], axis=1).dropna()
        out[col] = round(float(j.corr().iloc[0, 1] ** 2), 3) if len(j) > 3 else np.nan
    return out


def effective_n(n: int, rho: float) -> float:
    """N / (1 + (N - 1) rho). rho <= 0 or NaN = N (never more names than exist)."""
    if n <= 0:
        return 0.0
    if rho is None or np.isnan(rho) or rho <= 0:
        return float(n)
    return float(n / (1 + (n - 1) * rho))


def correlation_check(wide: pd.DataFrame, factors: pd.DataFrame, smh: pd.Series | None) -> dict:
    """wide = label (or stock return) per entry date x name. factors = SPY/QQQ/SMH returns on the same windows."""
    n = int(wide.shape[1])
    raw = avg_pairwise_corr(wide)
    res = avg_pairwise_corr(residualize(wide, factors)) if factors is not None and len(factors.columns) else np.nan
    return {"names": n, "rho_raw": raw, "rho_after_factors": res,
            "effective_n_raw": effective_n(n, raw), "effective_n_after_factors": effective_n(n, res),
            "r2_vs_smh": r2_vs(wide, smh) if smh is not None else {}}
