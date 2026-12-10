"""Chunk 4 (dial edge_v2.validation): judge each family x horizon ONCE against the pre-registered bar.

Order of analysis (spec): decile table first; then a walk-forward regression of the label on the score; boosting on
all features only if the decile table is monotonic (rank correlation >= monotonic_min_rho). Regression and boosting
are information, not extra trials: the verdict uses only the pre-registered quintile trade.
Walk-forward: calendar test years from first_test_year; each year trains on rows whose label window ENDED at least
embargo_days before the year starts (purge + embargo).
Stats (PREREGISTRATION.md section 8): cluster t by calendar month (CR1); month-cluster bootstrap CI; PSR/DSR on the
per-entry-date portfolio with the real trial count; PBO by CSCV when >= 5 configs; power table; cost sensitivity.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
from scipy.stats import norm, spearmanr

from . import settings
from .universe import avg_pairwise_corr, effective_n

LABEL = {"F1": "dh_ret", "F4": "dh_ret", "F2": "straddle_ret", "F3": "excess_ret"}
SECONDARY = {"F1": "straddle_ret", "F4": "straddle_ret", "F3": "tb_ret"}
SCORE = {"F1": "score_f1", "F2": "score_f2", "F3": "score_f3", "F4": "score_f4"}


# ---- the trade ----

def trial_rows(panel: pd.DataFrame, family: str, label: str | None = None) -> pd.DataFrame:
    """Rows with a score and a label: ticker, group, entry_date, exit_date, score, lag_score, full, half, mid."""
    label = label or LABEL[family]
    p = panel.dropna(subset=[SCORE[family]]).copy()
    if label in ("excess_ret", "tb_ret"):            # stock labels: no option cost, all three variants the same
        for v in ("full", "half", "mid"):
            p[v] = p[label]
    else:
        for v in ("full", "half", "mid"):
            p[v] = p[f"{label}_{v}"]
    p = p.dropna(subset=["full"])
    p["score"] = p[SCORE[family]]
    p["lag_score"] = p.get(f"lag_{SCORE[family]}", np.nan)
    cols = ["ticker", "group", "entry_date", "exit_date", "score", "lag_score", "full", "half", "mid"]
    return p[[c for c in cols if c in p] + [c for c in p.columns if c not in cols]].reset_index(drop=True)


def buckets(rows: pd.DataFrame, q: int, min_names: int, col: str = "score") -> pd.Series:
    """Quantile bucket 0..q-1 of `col` within each entry date (dates with fewer than min_names names: NaN)."""
    n = rows.groupby("entry_date")[col].transform("count")
    pct = rows.groupby("entry_date")[col].rank(pct=True, method="first")
    b = np.ceil(pct * q) - 1
    return b.where(n >= min_names)


def trades(rows: pd.DataFrame, family: str, cfg: dict, col: str = "score") -> pd.DataFrame:
    """The pre-registered trade: top quintile (side CALL / LONG VOL); F3 also the bottom quintile as PUT (return
    flipped). Returns the trade rows with a `ret_<variant>` per cost variant."""
    V = settings(cfg, "validation")
    b = buckets(rows, V["quantiles"], V["min_names_per_date"], col)
    top = rows[b == V["quantiles"] - 1].assign(side="CALL" if family == "F3" else "LONG VOL")
    parts = [top]
    if family == "F3":
        bot = rows[b == 0].assign(side="PUT")
        for v in ("full", "half", "mid"):
            bot[v] = -bot[v]
        parts.append(bot)
    out = pd.concat(parts, ignore_index=True)
    return out.rename(columns={"full": "ret_full", "half": "ret_half", "mid": "ret_mid"})


def in_window(df: pd.DataFrame, cfg: dict, holdout: bool = False) -> pd.DataFrame:
    U = settings(cfg, "universe")
    d = pd.to_datetime(df["entry_date"])
    if holdout:
        lo, hi = pd.Timestamp(U["test_end"]) + pd.Timedelta(days=1), pd.Timestamp(cfg["training"]["holdout_start"]) \
            + pd.DateOffset(years=1) - pd.Timedelta(days=1)
        return df[(d >= lo) & (d <= hi)]
    lo = pd.Timestamp(f"{settings(cfg, 'validation')['first_test_year']}-01-01")
    return df[(d >= lo) & (d <= pd.Timestamp(U["test_end"])) & (pd.to_datetime(df["exit_date"]) <= pd.Timestamp(U["test_end"]))]


# ---- statistics ----

def month_key(dates) -> np.ndarray:
    return pd.to_datetime(pd.Series(dates)).dt.to_period("M").astype(str).to_numpy()


def month_t(r, dates) -> tuple[float, int]:
    """Mean / CR1 cluster-robust SE, clusters = calendar month of entry. (t, months). NaN under 2 months."""
    r = np.asarray(r, dtype="float64")
    m = month_key(dates)
    ok = np.isfinite(r)
    r, m = r[ok], m[ok]
    if len(r) < 2:
        return np.nan, len(set(m))
    sums = pd.Series(r - r.mean()).groupby(m).sum()
    g = len(sums)
    if g < 2:
        return np.nan, g
    se = math.sqrt(float((sums ** 2).sum()) * g / (g - 1)) / len(r)
    return (float(r.mean() / se) if se > 0 else np.nan), g


def bootstrap_ci(r, dates, n: int, seed: int) -> tuple[float, float]:
    """95% CI of the mean trade, resampling whole months (keeps same-month trades together)."""
    r = np.asarray(r, dtype="float64")
    m = month_key(dates)
    ok = np.isfinite(r)
    df = pd.DataFrame({"r": r[ok], "m": m[ok]})
    if df["m"].nunique() < 2:
        return np.nan, np.nan
    g = df.groupby("m")["r"].agg(["sum", "count"])
    s, c = g["sum"].to_numpy(), g["count"].to_numpy()
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(g), size=(n, len(g)))
    means = s[idx].sum(axis=1) / c[idx].sum(axis=1)
    return float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))


def psr(sr: float, T: int, skew: float, kurt: float, sr0: float) -> float:
    """Probabilistic Sharpe ratio (Bailey & Lopez de Prado 2012): P(true SR > sr0). kurt = raw (normal = 3)."""
    if T < 3 or not np.isfinite(sr):
        return np.nan
    den = 1 - skew * sr + (kurt - 1) / 4 * sr ** 2
    if den <= 0:
        return np.nan
    return float(norm.cdf((sr - sr0) * math.sqrt(T - 1) / math.sqrt(den)))


def dsr_threshold(n_trials: int, var_sr: float) -> float:
    """Expected max Sharpe of n_trials skill-less tries (Bailey & Lopez de Prado 2014, False Strategy Theorem)."""
    if n_trials <= 1:
        return 0.0
    g = 0.5772156649
    return float(math.sqrt(var_sr) * ((1 - g) * norm.ppf(1 - 1 / n_trials) + g * norm.ppf(1 - 1 / (n_trials * math.e))))


def portfolio(tr: pd.DataFrame, col: str = "ret_full") -> pd.Series:
    """Equal-weight average trade per entry date (one number per date, the series Sharpe is computed on)."""
    return tr.groupby("entry_date")[col].mean().sort_index()


def sharpe_stats(series: pd.Series) -> dict:
    x = series.dropna().to_numpy(dtype="float64")
    if len(x) < 3 or x.std(ddof=1) == 0:
        return {"T": len(x), "sr": np.nan, "skew": np.nan, "kurt": np.nan}
    sd = x.std(ddof=1)
    z = (x - x.mean()) / x.std(ddof=0)
    return {"T": len(x), "sr": float(x.mean() / sd), "skew": float((z ** 3).mean()), "kurt": float((z ** 4).mean())}


def pbo_cscv(perf: pd.DataFrame, S: int = 8) -> float:
    """Probability of backtest overfitting (Bailey, Borwein, Lopez de Prado & Zhu 2017) by CSCV.
    perf = periods x configs (e.g. monthly mean return). NaN with < 5 configs or < S periods."""
    from itertools import combinations
    perf = perf.dropna(how="all").fillna(0.0)
    if perf.shape[1] < 5 or len(perf) < S:
        return np.nan
    blocks = np.array_split(np.arange(len(perf)), S)
    logits = []
    for is_b in combinations(range(S), S // 2):
        is_idx = np.concatenate([blocks[i] for i in is_b])
        oos_idx = np.concatenate([blocks[i] for i in range(S) if i not in is_b])
        sr = lambda idx: perf.iloc[idx].mean() / perf.iloc[idx].std(ddof=1).replace(0, np.nan)  # noqa: E731
        best = sr(is_idx).idxmax()
        oos = sr(oos_idx)
        rank = (oos.rank(pct=True)[best]) if np.isfinite(oos[best]) else 0.5
        rank = min(max(rank, 1e-6), 1 - 1e-6)
        logits.append(math.log(rank / (1 - rank)))
    return float(np.mean(np.array(logits) <= 0))


def placebo(rows: pd.DataFrame, family: str, cfg: dict, actual: float) -> dict:
    """Shuffled-date placebos: each date's score vector is moved to a random other date (matched by ticker), the
    trade rule re-run; p = share of placebo means >= the real mean."""
    V = settings(cfg, "validation")
    rng = np.random.default_rng(V["seed"])
    wide = rows.pivot_table(index="entry_date", columns="ticker", values="score", aggfunc="first")
    dates = wide.index.to_numpy()
    means = []
    for _ in range(int(V["placebos"])):
        perm = wide.copy()
        perm.index = rng.permutation(dates)
        sh = perm.stack().rename("pscore").reset_index().rename(columns={"level_0": "entry_date"})
        sh.columns = ["entry_date", "ticker", "pscore"]
        j = rows.drop(columns=["score"]).merge(sh, on=["entry_date", "ticker"], how="inner")
        j = j.rename(columns={"pscore": "score"})
        tr = in_window(trades(j, family, cfg), cfg)
        means.append(tr["ret_full"].mean() if len(tr) else np.nan)
    means = np.array(means, dtype="float64")
    means = means[np.isfinite(means)]
    return {"placebo_mean": float(means.mean()) if len(means) else np.nan,
            "placebo_p": float((means >= actual).mean()) if len(means) and np.isfinite(actual) else np.nan}


# ---- order of analysis: decile table, regression, boosting ----

def decile_table(rows: pd.DataFrame, cfg: dict) -> tuple[pd.DataFrame, float]:
    V = settings(cfg, "validation")
    r = in_window(rows, cfg)
    b = buckets(r, V["deciles"], V["min_names_per_date"])
    tab = r.assign(decile=b + 1).dropna(subset=["decile"]).groupby("decile")["full"].agg(["count", "mean"])
    rho = float(spearmanr(tab.index, tab["mean"])[0]) if len(tab) > 2 else np.nan
    return tab.reset_index(), rho


def walk_forward(rows: pd.DataFrame, cfg: dict, features: list[str] | None = None, boosting: bool = False) -> dict:
    """Out-of-sample mean rank IC (per-date Spearman of prediction vs label), test years with purge + embargo."""
    from sklearn.ensemble import HistGradientBoostingRegressor
    from sklearn.linear_model import LinearRegression
    V, U = settings(cfg, "validation"), settings(cfg, "universe")
    r = rows.copy()
    r["z"] = r.groupby("entry_date")["score"].rank(pct=True)
    cols = features or ["z"]
    preds = []
    last = pd.Timestamp(U["test_end"]).year
    for y in range(V["first_test_year"], last + 1):
        start = pd.Timestamp(f"{y}-01-01")
        tr = r[pd.to_datetime(r["exit_date"]) < start - pd.Timedelta(days=V["embargo_days"])].dropna(subset=["full"])
        te = in_window(r[pd.to_datetime(r["entry_date"]).dt.year == y], cfg)
        if len(tr) < 50 or te.empty:
            continue
        if boosting:
            m = HistGradientBoostingRegressor(random_state=V["seed"], **V["boosting"])
            m.fit(tr[cols], tr["full"])
        else:
            tr2 = tr.dropna(subset=cols)
            if len(tr2) < 50:
                continue
            m = LinearRegression().fit(tr2[cols], tr2["full"])
            te = te.dropna(subset=cols)
        preds.append(te.assign(pred=m.predict(te[cols])))
    if not preds:
        return {"ic": np.nan, "ic_t": np.nan, "years": 0}
    p = pd.concat(preds)
    ics = p.groupby("entry_date").apply(lambda g: spearmanr(g["pred"], g["full"])[0] if len(g) > 3 else np.nan,
                                        include_groups=False).dropna()
    t = float(ics.mean() / (ics.std(ddof=1) / math.sqrt(len(ics)))) if len(ics) > 2 and ics.std() > 0 else np.nan
    return {"ic": float(ics.mean()) if len(ics) else np.nan, "ic_t": t, "years": int(p["entry_date"].dt.year.nunique())}


def lag_ic(rows: pd.DataFrame, cfg: dict) -> dict:
    """Leak detector: mean per-date rank IC of the score at the entry close vs one day earlier."""
    r = in_window(rows, cfg)

    def ic(col):
        s = r.dropna(subset=[col]).groupby("entry_date").apply(
            lambda g: spearmanr(g[col], g["full"])[0] if len(g) > 3 else np.nan, include_groups=False).dropna()
        return float(s.mean()) if len(s) else np.nan
    now, lag = ic("score"), (ic("lag_score") if r["lag_score"].notna().any() else np.nan)
    flag = bool(np.isfinite(now) and np.isfinite(lag) and abs(now) > 0.03 and abs(lag) < abs(now) / 3)
    return {"ic_now": now, "ic_lag1": lag, "leak_flag": flag}


# ---- one family x horizon ----

def evaluate(rows: pd.DataFrame, family: str, H: int, cfg: dict, n_trials: int, var_sr: float | None = None,
             run_placebo: bool = True, holdout_rows: pd.DataFrame | None = None) -> dict:
    V = settings(cfg, "validation")
    tr_all = trades(rows, family, cfg)
    tr = in_window(tr_all, cfg)
    r, d = tr["ret_full"], tr["entry_date"]
    mean = float(r.mean()) if len(r) else np.nan
    t, months = month_t(r, d)
    lo, hi = bootstrap_ci(r, d, V["bootstrap"], V["seed"])
    bar = max(float(V["min_t"]), float(norm.ppf(1 - V["alpha"] / (2 * max(n_trials, 1)))))
    allr = in_window(rows, cfg)
    uncond = float(allr["full"].mean()) if len(allr) else np.nan
    cost = float((tr["ret_mid"] - tr["ret_full"]).mean()) if len(tr) else np.nan
    wide = allr.pivot_table(index="entry_date", columns="ticker", values="full", aggfunc="first")
    rho = avg_pairwise_corr(wide)
    per_date = tr.groupby("entry_date").size()
    n_names = float(per_date.mean()) if len(per_date) else 0.0
    eff = effective_n(int(round(n_names)), rho)
    bets = months * eff
    sd = float(r.std(ddof=1)) if len(r) > 1 else np.nan
    mde = (3 + 0.84) * sd / math.sqrt(bets) if bets > 0 and np.isfinite(sd) else np.nan
    years = {}
    yr_src = tr_all[(pd.to_datetime(tr_all["entry_date"]).dt.year >= 2020)
                    & (pd.to_datetime(tr_all["exit_date"]) <= pd.Timestamp(settings(cfg, "universe")["test_end"]))]
    for y, g in yr_src.groupby(pd.to_datetime(yr_src["entry_date"]).dt.year):
        years[int(y)] = {"n": int(len(g)), "mean": float(g["ret_full"].mean())}
    pos_years = sum(1 for v in years.values() if v["mean"] > 0)
    k = int(math.ceil(len(r) * V["drop_best_pct"] / 100))
    trimmed = float(r.sort_values().iloc[:-k].mean()) if len(r) > k > 0 else mean
    port = portfolio(tr)
    ss = sharpe_stats(port)
    v = var_sr if var_sr is not None and np.isfinite(var_sr) else np.nan
    v = max(v if np.isfinite(v) else 0.0, 1 / max(ss["T"] - 1, 1))
    sr0 = dsr_threshold(n_trials, v)
    dsr = psr(ss["sr"], ss["T"], ss["skew"], ss["kurt"], sr0) if np.isfinite(ss["sr"]) else np.nan
    naive = trades(rows.assign(score=rows.get("score_f1", np.nan)), "F1", cfg) if "score_f1" in rows else None
    naive_mean = float(in_window(naive, cfg)["ret_full"].mean()) if naive is not None and len(naive) else np.nan
    res = {"family": family, "H": H, "n": int(len(r)), "mean": mean, "t": t, "months": months, "bar": bar,
           "ci_lo": lo, "ci_hi": hi, "uncond": uncond, "cost": cost, "naive_ivrv_mean": naive_mean,
           "mean_half": float(tr["ret_half"].mean()) if len(tr) else np.nan,
           "mean_mid": float(tr["ret_mid"].mean()) if len(tr) else np.nan,
           "rho": rho, "names_per_date": n_names, "effective_names": eff, "bets": bets, "sd": sd, "mde": mde,
           "years": years, "positive_years": pos_years, "trimmed_mean": trimmed, "sharpe": ss["sr"],
           "T": ss["T"], "sr0": sr0, "dsr": dsr, "n_trials": n_trials,
           "sides": {s: {"n": int(len(g)), "mean": float(g["ret_full"].mean())} for s, g in tr.groupby("side")}}
    res.update(lag_ic(rows, cfg))
    if run_placebo and len(r):
        res.update(placebo(rows, family, cfg, mean))
    if holdout_rows is not None:
        h = in_window(trades(holdout_rows, family, cfg), cfg, holdout=True)
        res["holdout_mean"] = float(h["ret_full"].mean()) if len(h) else np.nan
        res["holdout_n"] = int(len(h))
    return res


def checks(res: dict, cfg: dict, bench: dict | None = None) -> dict:
    """Every SUCCESS BAR item -> True / False / None (not measured yet)."""
    V = settings(cfg, "validation")
    f = lambda x: x is not None and np.isfinite(x)  # noqa: E731
    c = {"net_positive": f(res["mean"]) and res["mean"] > 0,
         "t_clears_bar": f(res["t"]) and res["t"] >= res["bar"],
         "ci_lower_above_0": f(res["ci_lo"]) and res["ci_lo"] > 0,
         "enough_bets": f(res["bets"]) and res["bets"] >= V["min_bets"],
         "beats_unconditional_by_costs": f(res["mean"]) and f(res["uncond"])
         and (res["mean"] - res["uncond"]) > (res["cost"] if f(res["cost"]) else 0),
         "positive_years": res["positive_years"] >= V["min_positive_years"],
         "positive_without_best_5pct": f(res["trimmed_mean"]) and res["trimmed_mean"] > 0,
         "dsr": f(res["dsr"]) and res["dsr"] >= V["min_dsr"],
         "holdout_same_sign": (None if "holdout_mean" not in res else
                               bool(f(res["holdout_mean"]) and np.sign(res["holdout_mean"]) == np.sign(res["mean"])))}
    if bench is not None:
        c["alpha_vs_smh_qqq"] = bench.get("alpha_clears_bar")
        c["not_bull_run_artifact"] = not bench.get("bull_run_artifact", False)
    else:
        c["alpha_vs_smh_qqq"] = None
        c["not_bull_run_artifact"] = None
    return c


def verdict(res: dict, c: dict, cfg: dict) -> tuple[str, list[str]]:
    """CANDIDATE / UNDERPOWERED - NOT YET / NO EDGE (never BUY), plus the kill-rule notes."""
    V = settings(cfg, "validation")
    notes = []
    if np.isfinite(res.get("ci_hi", np.nan)) and res["ci_hi"] < V["stop_upper_pct"]:
        notes.append(f"KILL RULE: 95% upper bound {res['ci_hi']:.2f}% < +{V['stop_upper_pct']}% per trade: STOP this family")
    if res.get("leak_flag"):
        notes.append("LEAK? the score's IC collapses when it is one day older: check before trusting anything")
    hard = [k for k, v in c.items() if k != "holdout_same_sign" and v is False]
    if not hard and all(v is not None for k, v in c.items() if k != "holdout_same_sign"):
        return ("CANDIDATE" + (" (holdout still closed)" if c["holdout_same_sign"] is None else "")
                if c["holdout_same_sign"] is not False else "NO EDGE"), notes
    if c["enough_bets"] is False and c["net_positive"]:
        return "UNDERPOWERED - NOT YET", notes
    return "NO EDGE", notes
