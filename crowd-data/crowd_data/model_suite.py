"""Model suite: which odds engine fits each specialist best, judged on unseen years (dial `model.suite`, default off).

The job of every engine is the same: say how likely a rule signal is to make money (exit above breakeven),
as an honest percentage. Engines compared, one pooled model per bucket (= per expiry specialist):

  counted         past cases, widened step by step when thin (what tickets use today)
  counted_shrunk  past cases pulled toward the wider group's rate (empirical Bayes): steadier when n is small
  logistic        L2-regularised logistic regression on the features + strategy + direction
  boosting        small, heavily regularised gradient boosting (shallow trees, big leaves, early stopping)

Models can be wrapped in sigmoid (Platt) calibration fitted on later slices of the training years only.
Judged by walk-forward: each fold trains on labels that EXITED before the fold starts (purged), tests on
that fold's year, never touches the holdout. Scores are proper scoring rules (Brier, log loss), calibration
gap (ECE) and ranking (AUC); trading numbers are shown beside them. A model only replaces counted odds when
its Brier beats the best counted engine by `min_brier_skill` (rule 9: only if it wins on unseen data).
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score
from sklearn.model_selection import TimeSeriesSplit
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .train_baseline import FEATURES, boosting, metrics, take_mask, win_loss

COUNTED = ("counted", "counted_shrunk")


def usable(labels: pd.DataFrame, tiers: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    tier_of = dict(zip(tiers["ticker"], tiers["tier"]))
    window = pd.Timestamp(cfg["training"]["window_start"])
    holdout = pd.Timestamp(cfg["training"]["holdout_start"])
    d = labels[(labels["ticker"].map(tier_of) == "FULL") & (labels["outcome"] != "no_exit_data")].copy()
    d["signal_date"], d["exit_date"] = pd.to_datetime(d["signal_date"]), pd.to_datetime(d["exit_date"])
    d = d[d["exit_date"].notna() & (d["signal_date"] >= window) & (d["exit_date"] < holdout)]
    d["win"] = (d["return_pct"] > 0).astype(int)
    return d.sort_values("signal_date").reset_index(drop=True)


def folds(df: pd.DataFrame, cfg: dict):
    """Yearly walk-forward folds: (fold start, train rows exited before it, test rows signalled in it)."""
    s = cfg["model"]["suite"]
    holdout = pd.Timestamp(cfg["training"]["holdout_start"])
    start = pd.Timestamp(s["walk_forward_start"])
    while start < holdout:
        end = min(start + pd.DateOffset(months=s["fold_months"]), holdout)
        tr = df[df["exit_date"] < start]
        te = df[(df["signal_date"] >= start) & (df["signal_date"] < end)]
        if len(tr) >= cfg["model"]["min_rows"] and tr["win"].nunique() == 2 and len(te):
            yield start, tr, te
        start = end


def design(df: pd.DataFrame, strategies: list[str]) -> pd.DataFrame:
    X = df[FEATURES].astype("float64").copy()
    for s in strategies:
        X[f"is_{s}"] = (df["strategy"] == s).astype("float64")
    X["is_call"] = (df["direction"] == "C").astype("float64")
    return X


def _counted(tr: pd.DataFrame, te: pd.DataFrame, cfg: dict, shrink: bool) -> np.ndarray:
    """Win rate per (strategy, direction) from training rows. Plain: widen to strategy, then bucket, when the
    group has fewer than signals.odds.min_cases. Shrunk: (wins + a*p_parent)/(n + a), parent = strategy, then
    bucket, so thin groups lean on the wider rate instead of jumping to it."""
    min_cases = cfg["signals"]["odds"]["min_cases"]
    a = cfg["model"]["suite"]["shrink_prior_cases"]
    p_bucket = tr["win"].mean()
    by_s = tr.groupby("strategy")["win"].agg(["sum", "count"])
    by_sd = tr.groupby(["strategy", "direction"])["win"].agg(["sum", "count"])
    out = []
    for s, d in zip(te["strategy"], te["direction"]):
        k_s, n_s = (by_s.loc[s, "sum"], by_s.loc[s, "count"]) if s in by_s.index else (0, 0)
        k, n = (by_sd.loc[(s, d), "sum"], by_sd.loc[(s, d), "count"]) if (s, d) in by_sd.index else (0, 0)
        if shrink:
            p_s = (k_s + a * p_bucket) / (n_s + a)
            out.append((k + a * p_s) / (n + a))
        elif n >= min_cases:
            out.append(k / n)
        elif n_s >= min_cases:
            out.append(k_s / n_s)
        else:
            out.append(p_bucket)
    return np.clip(np.array(out, dtype=float), 1e-6, 1 - 1e-6)


def _model(name: str, cfg: dict):
    s, seed = cfg["model"]["suite"], cfg["model"]["random_seed"]
    if name == "logistic":
        return make_pipeline(SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True),
                             StandardScaler(), LogisticRegression(C=s["logistic_C"], max_iter=2000, random_state=seed))
    b = s["boosting"]
    return boosting(random_state=seed, max_depth=b["max_depth"], max_iter=b["max_iter"],
                    learning_rate=b["learning_rate"], min_samples_leaf=b["min_samples_leaf"],
                    l2_regularization=b["l2_regularization"], early_stopping=True,
                    validation_fraction=b["validation_fraction"])


def _fit_predict(name: str, tr: pd.DataFrame, te: pd.DataFrame, strategies: list[str], cfg: dict) -> np.ndarray:
    s = cfg["model"]["suite"]
    m = _model(name, cfg)
    Xtr, Xte = design(tr, strategies), design(te, strategies)
    if s["calibrate"] and len(tr) >= s["calibration_min_rows"]:
        cal = CalibratedClassifierCV(m, method="sigmoid", cv=TimeSeriesSplit(s["calibration_splits"]), ensemble=True)
        try:
            cal.fit(Xtr, tr["win"])
            return np.clip(cal.predict_proba(Xte)[:, 1], 1e-6, 1 - 1e-6)
        except ValueError:                       # a time slice with one class only: fall back to the plain model
            m = _model(name, cfg)
    m.fit(Xtr, tr["win"])
    return np.clip(m.predict_proba(Xte)[:, 1], 1e-6, 1 - 1e-6)


def ece(p: np.ndarray, y: np.ndarray, bins: int) -> float:
    """Expected calibration error: average |stated - happened| over equal-width bins, weighted by count."""
    edges = np.linspace(0, 1, bins + 1)
    idx = np.clip(np.digitize(p, edges[1:-1]), 0, bins - 1)
    return float(sum(abs(p[idx == b].mean() - y[idx == b].mean()) * (idx == b).sum()
                     for b in range(bins) if (idx == b).any()) / len(p))


def score(p: np.ndarray, y: np.ndarray, returns: pd.Series, cfg: dict, take: np.ndarray | None = None) -> dict:
    s = cfg["model"]["suite"]
    take = p >= cfg["model"]["take_threshold"] if take is None else take
    out = {"n": int(len(y)), "brier": round(float(brier_score_loss(y, p)), 4),
           "log_loss": round(float(log_loss(y, p, labels=[0, 1])), 4),
           "auc": round(float(roc_auc_score(y, p)), 4) if len(set(y)) == 2 else None,
           "ece_pct": round(100 * ece(p, y, s["ece_bins"]), 1),
           "stated_avg_pct": round(100 * float(p.mean()), 1), "happened_pct": round(100 * float(y.mean()), 1)}
    taken = metrics(returns[take])
    out.update({f"taken_{k}": v for k, v in taken.items()})
    return out


def run(labels: pd.DataFrame, tiers: pd.DataFrame, cfg: dict) -> dict:
    """{bucket: {"engines": {name: scores}, "winner": name, "why": text, "folds": [...] }}"""
    s = cfg["model"]["suite"]
    df = usable(labels, tiers, cfg)
    strategies = sorted(df["strategy"].unique()) if len(df) else []
    out = {}
    for bucket in cfg["labels"]["buckets"]:
        d = df[df["bucket"] == bucket]
        preds = {e: [] for e in COUNTED + tuple(s["models"])}
        takes = {e: [] for e in preds}
        ys, rets, fold_names = [], [], []
        for start, tr, te in folds(d, cfg):
            fold_names.append(str(start.date()))
            ys.append(te["win"].to_numpy())
            rets.append(te["return_pct"])
            preds["counted"].append(_counted(tr, te, cfg, shrink=False))
            preds["counted_shrunk"].append(_counted(tr, te, cfg, shrink=True))
            for name in s["models"]:
                preds[name].append(_fit_predict(name, tr, te, strategies, cfg))
            wl = {st: win_loss(g["return_pct"]) for st, g in tr.groupby("strategy")}
            bucket_wl = win_loss(tr["return_pct"])
            for e in preds:                       # take rule per signal, avg win/loss from its setup's training rows
                p = preds[e][-1]
                takes[e].append(np.concatenate([take_mask(p[i:i + 1], cfg, wl.get(st) or bucket_wl)
                                                for i, st in enumerate(te["strategy"])]) if len(te) else np.array([], bool))
        if not ys:
            out[bucket] = {"engines": {}, "winner": "counted", "folds": [],
                           "why": "too few labelled signals for a walk-forward test: counted odds stay"}
            continue
        y, r = np.concatenate(ys), pd.concat(rets).reset_index(drop=True)
        engines = {e: score(np.concatenate(p), y, r, cfg, np.concatenate(takes[e])) for e, p in preds.items()}
        base = min(COUNTED, key=lambda e: engines[e]["brier"])
        best = min(engines, key=lambda e: engines[e]["brier"])
        skill = 1 - engines[best]["brier"] / engines[base]["brier"]
        for e in engines:
            engines[e]["brier_skill_vs_counted"] = round(1 - engines[e]["brier"] / engines[base]["brier"], 4)
        if best in COUNTED or skill < s["min_brier_skill"]:
            winner = base
            why = (f"no model beat counted odds by {s['min_brier_skill']:.0%} on unseen years "
                   f"(best model skill {max(engines[e]['brier_skill_vs_counted'] for e in s['models']):+.1%})")
        else:
            winner = best
            why = f"{best} beat counted odds by {skill:.1%} (Brier) on {len(y)} unseen signals"
        out[bucket] = {"engines": engines, "winner": winner, "why": why, "folds": fold_names}
    return out


def to_markdown(suite: dict, cfg: dict) -> str:
    s = cfg["model"]["suite"]
    lines = ["# Model suite (walk-forward, unseen years only)", "",
             "Each engine says how likely a signal is to finish above breakeven. Lower Brier = more precise; "
             "ECE = average gap between the stated % and what happened; AUC 0.5 = coin flip. "
             f"Models are {'calibrated (sigmoid)' if s['calibrate'] else 'uncalibrated'}. "
             f"A model must beat counted odds by {s['min_brier_skill']:.0%} to be used.", ""]
    cols = ["n", "brier", "brier_skill_vs_counted", "log_loss", "auc", "ece_pct", "stated_avg_pct", "happened_pct",
            "taken_n", "taken_win_rate", "taken_expectancy_pct"]
    for bucket, b in suite.items():
        lines += [f"## {bucket}: winner **{b['winner']}**", "", b["why"] + ".",
                  f"Folds start: {', '.join(b['folds']) or 'none'}.", ""]
        if not b["engines"]:
            continue
        lines += ["| engine | " + " | ".join(cols) + " |", "|" + "---|" * (len(cols) + 1)]
        for e, sc in b["engines"].items():
            lines.append(f"| {e} | " + " | ".join("—" if sc.get(c) is None else str(sc.get(c)) for c in cols) + " |")
        lines.append("")
    return "\n".join(lines) + "\n"
