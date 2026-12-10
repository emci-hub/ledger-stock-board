"""The lab (dial-free research tool; emci 2026-12-10: "do a small sample so you can check issues and keep
improving"). Fast try-fix-retry loop on a small ticker sample, with the overfitting guards kept on.

Why this shape (research, docs/plans/edge-lab/PLAN.md):
- Option returns are predictable CROSS-SECTIONALLY (which options are cheap compared with the others today), not
  as "will this one win" (Bali et al. 2023; Goyal & Saretto 2009; Vasquez 2017; Heston et al. 2023).
- The target is the ATM straddle return (vol), bought at the ask, sold at the bid: direction is a coin flip.
- Costs decide it: the published edges shrink or vanish after the spread, so every idea is also scored on
  tight-spread names only.

Guards: the lab reads only rows dated before `lab.validation_end` (= the start of the test years). The test years
are opened once, at the end, with --final; the locked holdout is never read here. Every run of every idea is a
trial in reports/lab_log.csv, and the bar it must clear grows with the number of tries (pre-registered bar).
"""
from __future__ import annotations

import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

from .move_model import MOVE_FEATURES, _reg
from .train_baseline import block_t

EXTRA = ["iv_change_5", "straddle_mom", "log_price", "straddle_spread_pct"]
FEATURES = MOVE_FEATURES + EXTRA
EXPERIMENTS: dict = {}


def settings(cfg: dict) -> dict:
    return cfg["lab"]


def experiment(name: str, why: str):
    def wrap(fn):
        EXPERIMENTS[name] = {"fn": fn, "why": why}
        return fn
    return wrap


# ---------------- rows ----------------

def with_expiry(cfg: dict, name: str) -> dict:
    """Copy of cfg set up for one expiry bucket (config lab.expiries): straddle days-to-expiry and hold horizon."""
    import copy
    if name not in cfg["lab"]["expiries"]:
        raise SystemExit(f"unknown expiry {name!r}: one of {', '.join(cfg['lab']['expiries'])}")
    c = copy.deepcopy(cfg)
    e = c["lab"]["expiries"][name]
    c["vol_target"].update(min_dte=e["min_dte"], max_dte=e["max_dte"], target_dte=e["target_dte"],
                           horizons=[e["horizon"]])
    c["lab"]["horizon"] = e["horizon"]
    c["lab"]["expiry"] = name
    return c


def cache_path(cfg: dict, root: Path, tickers: list[str]) -> Path:
    key = json.dumps({"t": sorted(tickers), "v": cfg["vol_target"], "f": cfg["features"]["vol_set"]},
                     sort_keys=True, default=str)
    return root / "lab" / f"rows_{hashlib.sha1(key.encode()).hexdigest()[:10]}.parquet"


def add_features(rows: pd.DataFrame, h: int) -> pd.DataFrame:
    """Lab-only features, each known at the row's close:
    iv_change_5 = ATM IV now minus 5 chain-days ago; straddle_mom = average return of this ticker's straddles whose
    exit was known by today (option momentum, Heston et al.); log_price; straddle_spread_pct (cost)."""
    out = []
    for _, g in rows.sort_values(["ticker", "date"]).groupby("ticker", sort=False):
        g = g.copy()
        g["iv_change_5"] = g["iv_atm"] - g["iv_atm"].shift(5)
        known = g[["date", f"end_{h}", f"straddle_ret_{h}"]].dropna()
        ends = pd.to_datetime(known[f"end_{h}"]).to_numpy()
        rets = known[f"straddle_ret_{h}"].to_numpy()
        order = np.argsort(ends)
        ends, rets = ends[order], rets[order]
        csum = np.concatenate([[0.0], np.cumsum(rets)])
        dates = pd.to_datetime(g["date"]).to_numpy()
        k = np.searchsorted(ends, dates, side="left")            # straddles that EXITED strictly before today
        lo = np.maximum(k - 60, 0)                                # the last 60 of them
        n = k - lo
        g["straddle_mom"] = np.where(n >= 10, (csum[k] - csum[lo]) / np.maximum(n, 1), np.nan)
        g["log_price"] = np.log(g["close"].astype("float64")) if "close" in g else np.nan
        out.append(g)
    return pd.concat(out, ignore_index=True) if out else rows


def window(rows: pd.DataFrame, cfg: dict, final: bool = False) -> pd.DataFrame:
    """Validation rows only (before lab.validation_end), or with final the test years too; never the holdout.
    A row counts only once its straddle exit is known before that end."""
    L, h = settings(cfg), settings(cfg)["horizon"]
    end = pd.Timestamp(cfg["training"]["holdout_start"] if final else L["validation_end"])
    d = rows[(pd.to_datetime(rows["date"]) >= pd.Timestamp(cfg["training"]["window_start"]))
             & rows[f"straddle_ret_{h}"].notna() & (pd.to_datetime(rows[f"end_{h}"]) < end)]
    return d.assign(y=d[f"straddle_ret_{h}"], date=pd.to_datetime(d["date"]))


def folds(d: pd.DataFrame, cfg: dict):
    """Yearly walk-forward: train on rows whose exit is known before the fold starts."""
    L, h = settings(cfg), settings(cfg)["horizon"]
    start = pd.Timestamp(L["first_test"])
    last = d["date"].max() if len(d) else start
    while start <= last:
        end = start + pd.DateOffset(months=12)
        yield (d[pd.to_datetime(d[f"end_{h}"]) < start], d[(d["date"] >= start) & (d["date"] < end)])
        start = end


def _rank(d: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    """Per-date percentile ranks (0..1): removes the market's mood of the day, keeps who is cheap vs whom."""
    return d.groupby("date")[cols].rank(pct=True)


# ---------------- experiments: each returns a score per test row (higher = buy the straddle) ----------------

@experiment("gap_rule", "Goyal & Saretto 2009: realized vol well above implied = cheap. No model.")
def _gap_rule(d, cfg):
    return pd.concat([te["realized_vol_20"] - te["iv_atm"] for _, te in folds(d, cfg)])


@experiment("term_slope_rule", "Vasquez 2017: steeper upward IV term slope = higher straddle returns. No model.")
def _slope(d, cfg):
    return pd.concat([te["term_slope"] for _, te in folds(d, cfg)])


@experiment("momentum_rule", "Heston et al. 2023: options whose straddles did well keep doing well. No model.")
def _mom(d, cfg):
    return pd.concat([te["straddle_mom"] for _, te in folds(d, cfg)])


@experiment("calm_rule", "Cao & Han 2013: low-volatility stocks' options are relatively cheap. No model.")
def _calm(d, cfg):
    return pd.concat([-te["realized_vol_20"] for _, te in folds(d, cfg)])


def _boost(d, cfg, ranked: bool, feats: list[str]):
    L = settings(cfg)
    out = []
    for tr, te in folds(d, cfg):
        if len(tr) < L["min_train_rows"] or te.empty:
            continue
        X = (lambda x: _rank(x, feats)) if ranked else (lambda x: x.reindex(columns=feats).astype("float64"))
        y = tr.groupby("date")["y"].rank(pct=True) if ranked else tr["y"]
        m = _reg({"boosting": L["boosting"]}, cfg["model"]["random_seed"]).fit(X(tr), y.to_numpy(dtype="float64"))
        out.append(pd.Series(m.predict(X(te)), index=te.index))
    return pd.concat(out) if out else pd.Series(dtype=float)


@experiment("boost_absolute", "Today's approach: one pooled model predicting the straddle return itself.")
def _boost_abs(d, cfg):
    return _boost(d, cfg, False, MOVE_FEATURES)


@experiment("boost_ranked", "Bali et al. 2023 style: rank everything within each day, learn who beats whom.")
def _boost_rank(d, cfg):
    return _boost(d, cfg, True, MOVE_FEATURES)


@experiment("boost_ranked_plus", "boost_ranked + IV change, option momentum, price level, spread.")
def _boost_rank_plus(d, cfg):
    return _boost(d, cfg, True, FEATURES)


@experiment("skew_rule", "Steep put skew = fear already priced in, so straddles are rich (score = minus skew). No model.")
def _skew(d, cfg):
    return pd.concat([-te["skew"] for _, te in folds(d, cfg)])


def _with_regime(x: pd.DataFrame, feats: list[str]) -> pd.DataFrame:
    """Ranked stock features + the market's own vol that day (average ATM IV across names, and its change), left
    unranked so the model can learn that the premium behaves differently in calm and scared markets."""
    r = _rank(x, feats)
    mkt = x.groupby("date")["iv_atm"].transform("mean")
    r["mkt_iv"] = mkt
    r["mkt_iv_change_5"] = x.groupby("date")["iv_change_5"].transform("mean")
    return r


@experiment("boost_ranked_regime", "boost_ranked_plus + market regime (average IV across names and its change).")
def _boost_regime(d, cfg):
    L = settings(cfg)
    out = []
    for tr, te in folds(d, cfg):
        if len(tr) < L["min_train_rows"] or te.empty:
            continue
        y = tr.groupby("date")["y"].rank(pct=True)
        m = _reg({"boosting": L["boosting"]}, cfg["model"]["random_seed"]).fit(_with_regime(tr, FEATURES),
                                                                             y.to_numpy(dtype="float64"))
        out.append(pd.Series(m.predict(_with_regime(te, FEATURES)), index=te.index))
    return pd.concat(out) if out else pd.Series(dtype=float)


@experiment("ensemble", "Average rank of the four research rules and boost_ranked_plus.")
def _ensemble(d, cfg):
    parts = [EXPERIMENTS[n]["fn"](d, cfg) for n in ("gap_rule", "term_slope_rule", "momentum_rule", "calm_rule",
                                                    "boost_ranked_plus")]
    df = pd.concat(parts, axis=1).dropna(how="all")
    return df.groupby(d.loc[df.index, "date"]).rank(pct=True).mean(axis=1)


# ---------------- scoring ----------------

def score(d: pd.DataFrame, s: pd.Series, cfg: dict, tight_only: bool = False) -> dict:
    """Daily rank correlation (IC) between score and straddle return, and the buy-the-top-group return vs buying
    every straddle that day. t values count each block of days as one bet (rows overlap)."""
    L = settings(cfg)
    x = d.loc[s.dropna().index].assign(score=s.dropna())
    if tight_only:
        x = x[x["straddle_spread_pct"] <= L["max_spread_pct"]]
    x = x[x.groupby("date")["ticker"].transform("size") >= L["min_names"]]
    if x.empty:
        return {"days": 0}
    ic = x.groupby("date").apply(lambda g: spearmanr(g["score"], g["y"])[0] if g["score"].nunique() > 1 else np.nan,
                                 include_groups=False).dropna()
    grp = x.groupby("date")["score"].rank(pct=True)
    top = x[grp > 1 - 1 / L["groups"]]
    excess = top.groupby("date")["y"].mean() - x.groupby("date")["y"].mean().reindex(top["date"].unique())
    bd = cfg["data_check"]["strict"]["overlap"]["block_days"]
    t_ic, _ = block_t(ic, pd.Series(ic.index, index=ic.index), bd)
    t_ex, blocks = block_t(excess.dropna(), pd.Series(excess.dropna().index, index=excess.dropna().index), bd)
    return {"days": int(len(ic)), "rows": int(len(x)), "ic": round(float(ic.mean()), 4), "ic_t": t_ic,
            "top_avg_pct": round(float(top["y"].mean()), 2), "all_avg_pct": round(float(x["y"].mean()), 2),
            "top_excess_pct": round(float(excess.mean()), 2), "excess_t": t_ex, "blocks": blocks}


def trials(log: Path) -> int:
    return sum(1 for _ in open(log, encoding="utf-8")) - 1 if log.exists() else 0


def bar(cfg: dict, n_trials: int) -> float:
    from .data_check import _bar
    pre = cfg["data_check"].get("preregistered") or {}
    return round(_bar({"min_t": pre.get("min_t", 3.0), "alpha": pre.get("alpha", 0.05)}, max(n_trials, 1)), 2)


def log_run(log: Path, name: str, res: dict, cfg: dict, tickers: list[str], final: bool,
            expiry: str = "medium") -> None:
    log.parent.mkdir(parents=True, exist_ok=True)
    new = not log.exists()
    with open(log, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["time", "experiment", "final", "tickers", "horizon", "days", "ic", "ic_t", "top_excess_pct",
                        "excess_t", "tight_excess_pct", "tight_excess_t", "expiry"])
        a, t = res["all"], res["tight"]
        w.writerow([datetime.now(timezone.utc).isoformat(timespec="seconds"), name, final, len(tickers),
                    settings(cfg)["horizon"], a.get("days"), a.get("ic"), a.get("ic_t"), a.get("top_excess_pct"),
                    a.get("excess_t"), t.get("top_excess_pct"), t.get("excess_t"), expiry])


def to_markdown(results: dict, cfg: dict, n_trials: int, final: bool, tickers: list[str]) -> str:
    L = settings(cfg)
    b = bar(cfg, n_trials)
    lines = ["# Lab results" + (" (FINAL: test years opened)" if final else " (validation years only)")
             + f": {L.get('expiry', 'medium')} expiries", "",
             f"{len(tickers)} tickers, straddles with {cfg['vol_target']['min_dte']}-{cfg['vol_target']['max_dte']} "
             f"days to expiry, held {L['horizon']} trading days, bought at the ask and sold at "
             f"the bid. IC = average daily rank correlation between the score and the straddle return (0 = none). "
             f"Top group = the best 1/{L['groups']} of names each day; excess = its return minus buying every "
             f"straddle that day. Tight = only straddles with spread <= {L['max_spread_pct']}% of the mid.",
             f"Tries logged so far: {n_trials}. To count, an idea needs excess t >= {b} (the bar grows with every try).",
             "", "| idea | why | days | IC | IC t | top avg % | all avg % | excess % | excess t | tight excess % | tight t | clears bar |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    f = lambda v: "—" if v is None or (isinstance(v, float) and np.isnan(v)) else v
    for name, r in results.items():
        a, t = r["all"], r["tight"]
        ok = (a.get("excess_t") or 0) >= b and (a.get("top_excess_pct") or 0) > 0
        lines.append(f"| {name} | {EXPERIMENTS[name]['why']} | {a.get('days', 0)} | {f(a.get('ic'))} | {f(a.get('ic_t'))} | "
                     f"{f(a.get('top_avg_pct'))} | {f(a.get('all_avg_pct'))} | {f(a.get('top_excess_pct'))} | "
                     f"{f(a.get('excess_t'))} | {f(t.get('top_excess_pct'))} | {f(t.get('excess_t'))} | "
                     f"{'yes' if ok else 'no'} |")
    lines += ["", "Read it like this: a real idea shows a positive IC with t well above 2 AND a positive excess that "
              "survives the tight-spread column. Note that even the top group can lose money in absolute terms: "
              "buying straddles pays the volatility premium; the lab finds the least-bad ones first."]
    return "\n".join(lines) + "\n"


def run(rows: pd.DataFrame, cfg: dict, names: list[str], final: bool = False) -> dict:
    d = window(add_features(rows, settings(cfg)["horizon"]), cfg, final)
    out = {}
    for n in names:
        s = EXPERIMENTS[n]["fn"](d, cfg)
        out[n] = {"all": score(d, s, cfg), "tight": score(d, s, cfg, tight_only=True)}
    return out
