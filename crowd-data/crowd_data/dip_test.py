"""E2 test: bad-news 8-K dip, then recovery? (PREREGISTRATION.md dated entry E2, 2026-12-10). Paper research only.

Everything here follows the frozen entry: event = 8-K with keyword severity <= -2 under rules_id fe1ae86d65; buy at
the Day-0 close, sell H sessions later; label = stock minus SPY minus 0.10% cost; one open position per ticker;
H = 5 and 20 (2 trials); test names exclude the 7 discovery names. Stats: month-clustered t (CR1), month bootstrap,
shuffled-date placebos, PSR/DSR with the full trial count, beta-adjusted alpha vs SMH and QQQ, per-year table.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats as st


def settings(cfg: dict) -> dict:
    return (cfg.get("driver_lab") or {}).get("dip_test") or {}


def universe(cfg: dict, table: pd.DataFrame) -> list[str]:
    """table = build_ticker_table(cfg)[0] (ticker + group column)."""
    S = settings(cfg)
    gcol = [c for c in table.columns if c != "ticker"][0]
    names = list(table[table[gcol].isin(S["groups"])]["ticker"]) + list(S["control"])
    out, seen = [], set()
    for t in names:
        if t not in seen and t not in S["exclude"]:
            seen.add(t)
            out.append(t)
    return out


def events(text: pd.DataFrame | None, days: pd.DatetimeIndex, cfg: dict) -> list[int]:
    """Day-0 indexes of qualifying 8-Ks (scored with the frozen rules)."""
    from .event_decay import _known_at_open
    S = settings(cfg)
    if text is None or text.empty:
        return []
    t = text[(text["rules_id"] == S["rules_id"]) & (text["severity"] <= S["max_severity"])]
    idx = {_known_at_open(days, r.accepted, r.filed, (9, 30)) for r in t.itertuples(index=False)}
    return sorted(i for i in idx if i is not None)


def trades(ticker: str, px: pd.Series, bench: dict[str, pd.Series], day0: list[int], H: int, cfg: dict) -> pd.DataFrame:
    """px / bench: close series on the same trading-day index. Non-overlapping per ticker."""
    S = settings(cfg)
    days = px.index
    rows, free_from = [], 0
    for i in day0:
        if i < free_from or i + H >= len(days):
            continue
        a, b = days[i], days[i + H]
        r = px.iloc[i + H] / px.iloc[i] - 1
        br = {k: (v.get(b) / v.get(a) - 1) if a in v.index and b in v.index else np.nan for k, v in bench.items()}
        if not np.isfinite(r) or not np.isfinite(br.get("SPY", np.nan)):
            continue
        rows.append({"ticker": ticker, "entry": a, "exit": b, "ret": r * 100,
                     "excess": (r - br["SPY"]) * 100 - S["cost_round_trip_pct"],
                     "smh": br.get("SMH", np.nan) * 100, "qqq": br.get("QQQ", np.nan) * 100})
        free_from = i + H + 1
    return pd.DataFrame(rows, columns=["ticker", "entry", "exit", "ret", "excess", "smh", "qqq"])


def month_t(x: pd.Series, months: pd.Series) -> float:
    """Mean / CR1 month-clustered SE."""
    x = np.asarray(x, float)
    n = len(x)
    if n < 3:
        return np.nan
    m = x.mean()
    g = pd.Series(x - m).groupby(np.asarray(months)).sum()
    G = len(g)
    if G < 2:
        return np.nan
    var = (g ** 2).sum() / n ** 2 * G / (G - 1)
    return float(m / np.sqrt(var)) if var > 0 else np.nan


def bootstrap_ci(x: pd.Series, months: pd.Series, draws: int, seed: int) -> tuple[float, float]:
    rng = np.random.default_rng(seed)
    df = pd.DataFrame({"x": np.asarray(x, float), "m": np.asarray(months)})
    groups = [g["x"].to_numpy() for _, g in df.groupby("m")]
    if len(groups) < 2:
        return (np.nan, np.nan)
    means = []
    for _ in range(draws):
        pick = rng.integers(0, len(groups), len(groups))
        v = np.concatenate([groups[k] for k in pick])
        means.append(v.mean())
    return float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))


def psr(x: np.ndarray, sr_star: float = 0.0) -> float:
    x = np.asarray(x, float)
    n = len(x)
    if n < 10 or x.std(ddof=1) == 0:
        return np.nan
    sr = x.mean() / x.std(ddof=1)
    g3, g4 = st.skew(x), st.kurtosis(x, fisher=False)
    den = np.sqrt(max(1 - g3 * sr + (g4 - 1) / 4 * sr ** 2, 1e-12))
    return float(st.norm.cdf((sr - sr_star) * np.sqrt(n - 1) / den))


def dsr(x: np.ndarray, trials: int) -> float:
    """Deflated Sharpe probability (Bailey & Lopez de Prado 2014): PSR against the expected max Sharpe of `trials`
    null strategies, with the variance of Sharpe estimates taken as 1/(n-1)."""
    x = np.asarray(x, float)
    n, N = len(x), max(int(trials), 1)
    if n < 10:
        return np.nan
    if N == 1:
        return psr(x, 0.0)
    gamma = 0.5772156649
    sd = np.sqrt(1.0 / (n - 1))
    sr0 = sd * ((1 - gamma) * st.norm.ppf(1 - 1.0 / N) + gamma * st.norm.ppf(1 - 1.0 / (N * np.e)))
    return psr(x, sr0)


def alpha(tr: pd.DataFrame) -> dict:
    """OLS of the trade's raw return (minus cost) on SMH and QQQ returns over the same days; month-clustered t of the
    intercept."""
    d = tr.dropna(subset=["smh", "qqq"])
    if len(d) < 20:
        return {"alpha": np.nan, "alpha_t": np.nan}
    y = d["ret"].to_numpy() - 0.0
    X = np.column_stack([np.ones(len(d)), d["smh"].to_numpy(), d["qqq"].to_numpy()])
    b, *_ = np.linalg.lstsq(X, y, rcond=None)
    e = y - X @ b
    months = d["entry"].dt.to_period("M").to_numpy()
    XtX_inv = np.linalg.pinv(X.T @ X)
    meat = np.zeros((3, 3))
    for m in pd.unique(months):
        s = (X[months == m] * e[months == m, None]).sum(0)
        meat += np.outer(s, s)
    G, n = len(pd.unique(months)), len(d)
    V = XtX_inv @ meat @ XtX_inv * G / (G - 1) * (n - 1) / (n - 3)
    return {"alpha": float(b[0]), "alpha_t": float(b[0] / np.sqrt(V[0, 0])) if V[0, 0] > 0 else np.nan}


def placebo(px_by: dict[str, pd.Series], bench: dict, counts: dict[str, int], H: int, cfg: dict, runs: int,
            seed: int) -> np.ndarray:
    """Mean excess of random-entry trades, same count per ticker, same H."""
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(runs):
        vals = []
        for t, k in counts.items():
            px = px_by[t]
            if len(px) <= H + 1 or k == 0:
                continue
            pick = sorted(rng.choice(len(px) - H - 1, size=min(k, len(px) - H - 1), replace=False))
            vals.append(trades(t, px, bench, list(pick), H, cfg)["excess"])
        allv = pd.concat(vals) if vals else pd.Series(dtype=float)
        out.append(allv.mean() if len(allv) else np.nan)
    return np.asarray(out, float)


def effective_names(px_by: dict[str, pd.Series], spy: pd.Series) -> tuple[float, float]:
    """rho = average pairwise correlation of daily excess returns; effective = N / (1 + (N-1) rho)."""
    rets = pd.DataFrame({t: s.pct_change() - spy.pct_change().reindex(s.index) for t, s in px_by.items()})
    c = rets.corr().to_numpy()
    N = c.shape[0]
    if N < 2:
        return float(N), np.nan
    rho = float(np.nanmean(c[np.triu_indices(N, 1)]))
    return N / (1 + (N - 1) * max(rho, 0)), rho


def evaluate(tr: pd.DataFrame, cfg: dict, trials: int, plac: np.ndarray, eff_names: float) -> dict:
    S = settings(cfg)
    if tr.empty:
        return {"n": 0, "verdict": "NO EDGE (no trades)"}
    x = tr["excess"]
    months = tr["entry"].dt.to_period("M")
    lo, hi = bootstrap_ci(x, months, S["bootstrap_draws"], S["seed"])
    years = tr.groupby(tr["entry"].dt.year)["excess"].mean()
    keep = x[x < x.quantile(0.95)]
    bets = min(len(tr), months.nunique() * eff_names)   # section 8: months with a trade x effective names, <= trades
    a = alpha(tr)
    pct = float((plac < x.mean()).mean() * 100) if len(plac) and np.isfinite(plac).any() else np.nan
    early = tr[tr["entry"].dt.year <= 2022]["excess"].mean()
    late = tr[tr["entry"].dt.year >= 2023]["excess"].mean()
    r = {"n": len(tr), "names": int(tr["ticker"].nunique()), "mean_net_pct": round(float(x.mean()), 3),
         "t_month": round(month_t(x, months), 2), "ci95": (round(lo, 3), round(hi, 3)),
         "independent_bets": round(float(bets), 0), "placebo_pct": pct,
         "years_positive": int((years > 0).sum()), "years": {int(k): round(float(v), 3) for k, v in years.items()},
         "mean_wo_top5": round(float(keep.mean()), 3), "dsr": round(dsr(x.to_numpy(), trials), 3),
         "alpha_pct": round(a["alpha"], 3) if np.isfinite(a["alpha"]) else np.nan,
         "alpha_t": round(a["alpha_t"], 2) if np.isfinite(a["alpha_t"]) else np.nan,
         "bull_run_artifact": bool(late > 0 and not early > 0), "trials_counted": trials,
         "sd": round(float(x.std(ddof=1)), 3)}
    r["mde_pct"] = round((3 + 0.84) * r["sd"] / np.sqrt(max(bets, 1)), 3)
    fails = []
    if not r["mean_net_pct"] > 0: fails.append("net mean <= 0")  # noqa: E701
    if not r["t_month"] >= S["t_bar"]: fails.append(f"t < {S['t_bar']}")  # noqa: E701
    if not lo > 0: fails.append("CI includes 0")  # noqa: E701
    if not pct >= 95: fails.append("not above 95% of placebos")  # noqa: E701
    if r["years_positive"] < 4: fails.append("fewer than 4 positive years")  # noqa: E701
    if not r["mean_wo_top5"] > 0: fails.append("not positive without best 5%")  # noqa: E701
    if not r["dsr"] >= S["dsr_min"]: fails.append(f"DSR < {S['dsr_min']}")  # noqa: E701
    if not (r["alpha_pct"] > 0 and r["alpha_t"] >= S["t_bar"]): fails.append("beta-adjusted alpha fails")  # noqa: E701
    if r["bull_run_artifact"]: fails.append("BULL-RUN ARTIFACT")  # noqa: E701
    r["fails"] = fails
    if hi < S["kill_upper_pct"]:
        r["verdict"] = "STOP (kill: upper bound below 2x cost)"
    elif not fails and bets >= S["min_independent_bets"]:
        r["verdict"] = "CANDIDATE (needs holdout + live paper)"
    elif not fails:
        r["verdict"] = "UNDERPOWERED - NOT YET"
    else:
        r["verdict"] = "NO EDGE" if r["mean_net_pct"] <= 0 or r["t_month"] < 2 else "NOT YET"
    return r


def count_trials(cfg: dict, root) -> int:
    """Every trial ever run: legacy frozen setups x 2 buckets + lab log rows + Edge/E-family trial log rows."""
    n = 2 * len(((cfg.get("strategies") or {}).get("freeze") or {}).get("list") or [])
    for f in ("lab_log.csv", "edge_trial_log.csv"):
        p = root / "reports" / f
        if p.exists():
            n += max(0, sum(1 for _ in p.open(encoding="utf-8")) - 1)
    return n
