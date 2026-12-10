"""Chunk 4b (dial edge_v2.benchmark): is it an edge or just riding AI stocks in a bull market?

Per family x horizon, on the test-window trades: drift baseline; excess return vs SMH and QQQ over each trade's own
window; beta-adjusted alpha (trade return on SMH and QQQ window returns, signed by side, month-cluster t, must clear
the same bar); direction balance (CALL vs PUT); regime split (2020-21, 2022, 2023-25, and without 2023-25) with a
BULL-RUN ARTIFACT flag; versus buy-and-hold QQQ/SMH (return on capital, max drawdown, share of days invested);
AI core versus control with a BETA verdict.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from . import settings
from .validate import month_key, month_t, portfolio


def adj_series(stock: pd.DataFrame) -> pd.Series:
    return pd.Series(stock["adj_close"].to_numpy(dtype="float64"), index=pd.to_datetime(stock["date"])).sort_index()


def window_ret(s: pd.Series, entry, exit_) -> float:
    a, b = s.get(pd.Timestamp(entry), np.nan), s.get(pd.Timestamp(exit_), np.nan)
    return float((b / a - 1) * 100) if np.isfinite(a) and np.isfinite(b) and a > 0 else np.nan


def side_sign(tr: pd.DataFrame) -> np.ndarray:
    return np.where(tr["side"].eq("PUT"), -1.0, 1.0)


def ols_cluster(y: np.ndarray, X: np.ndarray, clusters: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """OLS with CR1 cluster-robust standard errors. Returns (coefficients, t stats)."""
    XtX_inv = np.linalg.pinv(X.T @ X)
    beta = XtX_inv @ X.T @ y
    u = y - X @ beta
    meat = np.zeros((X.shape[1], X.shape[1]))
    groups = pd.Series(np.arange(len(y))).groupby(clusters).indices
    for idx in groups.values():
        s = X[idx].T @ u[idx]
        meat += np.outer(s, s)
    g, n, k = len(groups), len(y), X.shape[1]
    adj = g / (g - 1) * (n - 1) / (n - k) if g > 1 and n > k else np.nan
    se = np.sqrt(np.diag(XtX_inv @ meat @ XtX_inv) * adj)
    return beta, np.where(se > 0, beta / se, np.nan)


def max_drawdown(equity: pd.Series) -> float:
    if equity.empty:
        return np.nan
    return float((equity / equity.cummax() - 1).min() * 100)


def run(tr: pd.DataFrame, bench: dict[str, pd.DataFrame], cfg: dict, bar: float, days_held: int | None = None) -> dict:
    """tr = test-window trades (entry_date, exit_date, ret_full, side, group, stock_ret optional)."""
    B = settings(cfg, "benchmark")
    U = settings(cfg, "universe")
    out: dict = {}
    if tr.empty:
        return {"n": 0, "alpha_clears_bar": False, "bull_run_artifact": False, "beta_verdict": "no trades"}
    tr = tr.copy()
    sign = side_sign(tr)
    for b in ("SMH", "QQQ"):
        s = adj_series(bench[b]) if b in bench and bench[b] is not None else pd.Series(dtype="float64")
        tr[f"{b}_ret"] = [window_ret(s, e, x) for e, x in zip(tr["entry_date"], tr["exit_date"])]
        out[f"excess_vs_{b}"] = float((tr["ret_full"] - sign * tr[f"{b}_ret"]).mean())
    if "stock_ret" in tr:
        out["drift_traded_names"] = float((sign * tr["stock_ret"]).mean())
    j = tr.dropna(subset=["ret_full", "SMH_ret", "QQQ_ret"])
    if len(j) > 5:
        sg = side_sign(j)
        X = np.column_stack([np.ones(len(j)), sg * j["SMH_ret"], sg * j["QQQ_ret"]])
        beta, t = ols_cluster(j["ret_full"].to_numpy(dtype="float64"), X, month_key(j["entry_date"]))
        out.update(alpha=float(beta[0]), alpha_t=float(t[0]), beta_smh=float(beta[1]), beta_qqq=float(beta[2]))
    else:
        out.update(alpha=np.nan, alpha_t=np.nan, beta_smh=np.nan, beta_qqq=np.nan)
    out["alpha_clears_bar"] = bool(np.isfinite(out["alpha_t"]) and out["alpha"] > 0 and out["alpha_t"] >= bar)
    out["sides"] = {s: {"n": int(len(g)), "mean": float(g["ret_full"].mean())} for s, g in tr.groupby("side")}
    yr = pd.to_datetime(tr["entry_date"]).dt.year
    reg = {}
    for name, (a, b) in B["regimes"].items():
        g = tr[(yr >= a) & (yr <= b)]
        reg[name] = {"n": int(len(g)), "mean": float(g["ret_full"].mean()) if len(g) else np.nan}
    a, b = B["regimes"][B["bull_run"]]
    rest = tr[(yr < a) | (yr > b)]
    reg[f"without {B['bull_run']}"] = {"n": int(len(rest)),
                                       "mean": float(rest["ret_full"].mean()) if len(rest) else np.nan}
    out["regimes"] = reg
    overall = float(tr["ret_full"].mean())
    wo = reg[f"without {B['bull_run']}"]["mean"]
    out["bull_run_artifact"] = bool(overall > 0 and not (np.isfinite(wo) and wo > 0))
    port = portfolio(tr)
    eq = (1 + port / 100).cumprod()
    lo, hi = pd.Timestamp(f"{settings(cfg, 'validation')['first_test_year']}-01-01"), pd.Timestamp(U["test_end"])
    spy_days = adj_series(bench["SPY"]).loc[lo:hi] if "SPY" in bench and bench["SPY"] is not None else pd.Series(dtype="float64")
    total_days = len(spy_days)
    if days_held is None:
        held = tr.groupby("entry_date")["exit_date"].max()
        days_held = int(sum(len(spy_days.loc[e:x]) - 1 for e, x in held.items())) if total_days else 0
    out["strategy"] = {"return_pct": float((eq.iloc[-1] - 1) * 100) if len(eq) else np.nan,
                       "max_drawdown_pct": max_drawdown(eq),
                       "share_days_invested": round(min(days_held / total_days, 1.0), 3) if total_days else np.nan}
    bh = {}
    for b in B["buy_hold"]:
        if b in bench and bench[b] is not None:
            s = adj_series(bench[b]).loc[lo:hi]
            bh[b] = {"return_pct": float((s.iloc[-1] / s.iloc[0] - 1) * 100) if len(s) else np.nan,
                     "max_drawdown_pct": max_drawdown(s)}
    out["buy_hold"] = bh
    grp = {}
    for g, d in tr.groupby("group"):
        t, m = month_t(d["ret_full"], d["entry_date"])
        grp[g] = {"n": int(len(d)), "mean": float(d["ret_full"].mean()), "t": t}
    out["groups"] = grp
    ai, ctl = grp.get("ai_core"), grp.get("control")
    if ai and ctl and ai["mean"] > 0 and ctl["mean"] <= 0 and not out["alpha_clears_bar"]:
        out["beta_verdict"] = "BETA: the AI core makes money and the control does not, with no alpha after SMH/QQQ"
    elif ai and not ctl:
        out["beta_verdict"] = "no control group: BETA cannot be ruled out"
    else:
        out["beta_verdict"] = "no BETA flag"
    out["n"] = int(len(tr))
    return out
