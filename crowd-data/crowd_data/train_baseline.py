"""Baseline meta-label models on top of the rule signals. Scaffolding: numbers here are not claims.

Train on FULL tickers only; test on FULL tickers' later period; PARTIAL tickers are a separate
out-of-sample check; NEW tickers are excluded. Every run appends a row to reports/trial_log.csv.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .features import OPTION_FEATURES, STOCK_FEATURES
from .split import time_split

FEATURES = STOCK_FEATURES + OPTION_FEATURES


class DropEmptyColumns(BaseEstimator, TransformerMixin):
    """Drop columns with no values in the training rows (e.g. open interest, which only SPY/QQQ/IWM have).
    Gradient boosting crashes on an all-missing column; the same columns are dropped at predict time."""

    def fit(self, X, y=None):
        X = pd.DataFrame(X)
        self.keep_ = [c for c in X.columns if X[c].notna().any()]
        return self

    def transform(self, X):
        return pd.DataFrame(X)[self.keep_]


def boosting(**kw):
    return make_pipeline(DropEmptyColumns(), HistGradientBoostingClassifier(**kw))


def models(seed: int) -> dict:
    return {
        "logistic": make_pipeline(SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True),
                                  StandardScaler(), LogisticRegression(max_iter=1000, random_state=seed)),
        "gradient_boosting": boosting(random_state=seed, max_depth=3, max_iter=200),
    }


def metrics(returns: pd.Series) -> dict:
    r = returns.dropna()
    if r.empty:
        return {"n": 0, "win_rate": None, "avg_win_pct": None, "avg_loss_pct": None, "expectancy_pct": None,
                "std_pct": None}
    wins, losses = r[r > 0], r[r <= 0]
    return {"n": int(len(r)), "win_rate": round(float((r > 0).mean()), 3),
            "avg_win_pct": round(float(wins.mean()), 2) if len(wins) else None,
            "avg_loss_pct": round(float(losses.mean()), 2) if len(losses) else None,
            "expectancy_pct": round(float(r.mean()), 2),
            "std_pct": round(float(r.std(ddof=1)), 2) if len(r) > 1 else None}


def win_loss(returns: pd.Series) -> tuple[float, float] | None:
    """Average win and average loss (both after costs) from training rows; None when either side is missing."""
    r = returns.dropna()
    w, l = r[r > 0], r[r <= 0]
    return (float(w.mean()), float(l.mean())) if len(w) and len(l) else None


def take_mask(p: np.ndarray, cfg: dict, wl: tuple[float, float] | None) -> np.ndarray:
    """Which signals the model would take. Rule from config model.take_rule (see config)."""
    m = cfg["model"]
    if m.get("take_rule", "probability") == "expected_value":
        if wl is None:
            return np.zeros(len(p), dtype=bool)
        w, l = wl
        return p * w + (1 - p) * l > m["take_min_expected_pct"]
    return p >= m["take_threshold"]


def recency_weights(signal_dates: pd.Series, half_life_years: float) -> np.ndarray:
    """1.0 for the newest training signal, halving every half_life_years back. The test set and the holdout
    are never weighted: only how much each training row counts changes."""
    d = pd.to_datetime(signal_dates)
    age_years = (d.max() - d).dt.days / 365.25
    return np.power(0.5, age_years.to_numpy() / half_life_years)


def _fit(model, X, y, weights):
    if weights is None:
        return model.fit(X, y)
    if hasattr(model, "steps"):                                    # pipeline: weight goes to the final step
        return model.fit(X, y, **{f"{model.steps[-1][0]}__sample_weight": weights})
    return model.fit(X, y, sample_weight=weights)


def evaluate(labels: pd.DataFrame, tiers: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    tier_of = dict(zip(tiers["ticker"], tiers["tier"]))
    df = labels.assign(tier=labels["ticker"].map(tier_of))
    df = df[df["tier"].isin(["FULL", "PARTIAL"])]                       # NEW and NO_DATA never used
    df = df[df["outcome"] != "no_exit_data"]
    df["win"] = (df["return_pct"] > 0).astype(int)
    full_train, full_test = time_split(df[df["tier"] == "FULL"], cfg)
    _, partial_test = time_split(df[df["tier"] == "PARTIAL"], cfg)
    m = cfg["model"]
    rw = m.get("recency_weighting") or {}
    variants = [("", False)] + ([("+recency", True)] if rw.get("enabled") else [])
    rows = []
    for (strategy, bucket), _ in df.groupby(["strategy", "bucket"]):
        sel = lambda d: d[(d["strategy"] == strategy) & (d["bucket"] == bucket)]
        tr, te, pt = sel(full_train), sel(full_test), sel(partial_test)
        base = {"strategy": strategy, "bucket": bucket}
        for name, part in (("train_FULL", tr), ("test_FULL", te), ("test_PARTIAL", pt)):
            rows.append({**base, "model": "all_rule_signals", "set": name, **metrics(part["return_pct"])})
        if len(tr) < m["min_rows"] or tr["win"].nunique() < 2:
            rows.append({**base, "model": "too_thin_to_train", "set": "train_FULL", "n": len(tr)})
            continue
        for suffix, weighted in variants:
            w = recency_weights(tr["signal_date"], rw["half_life_years"]) if weighted else None
            for mname, model in models(m["random_seed"]).items():
                _fit(model, tr[FEATURES], tr["win"], w)
                for name, part in (("train_FULL", tr), ("test_FULL", te), ("test_PARTIAL", pt)):
                    if part.empty:
                        continue
                    take = take_mask(model.predict_proba(part[FEATURES])[:, 1], cfg, win_loss(tr["return_pct"]))
                    rows.append({**base, "model": mname + suffix, "set": name, **metrics(part.loc[take, "return_pct"])})
    return pd.DataFrame(rows)


def fire_line(labels: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """The 'if you'd held' odds per strategy and bucket, with the count behind them."""
    cols = [f"reached_{x}x" for x in cfg["labels"]["fire_multiples"]]
    g = labels.dropna(subset=["max_multiple_if_held"]).groupby(["strategy", "bucket"])
    out = g[cols].mean().mul(100).round(1)
    out["cases"] = g.size()
    return out.reset_index()


def log_trial(results: pd.DataFrame, cfg: dict, n_rows: int, path: Path) -> str:
    settings = {k: cfg[k] for k in ("strategies", "labels", "split", "model")}
    key = hashlib.sha256(json.dumps(settings, sort_keys=True, default=str).encode()).hexdigest()[:12]
    best = results[(results["set"] == "test_FULL") & results["expectancy_pct"].notna()] \
        if "expectancy_pct" in results else pd.DataFrame()
    row = pd.DataFrame([{"run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "settings_id": key,
                         "labelled_rows": n_rows, "result_rows": len(results),
                         "test_full_best_expectancy_pct": best["expectancy_pct"].max() if len(best) else None,
                         "settings": json.dumps(settings, sort_keys=True, default=str)}])
    path.parent.mkdir(parents=True, exist_ok=True)
    row.to_csv(path, mode="a", header=not path.exists(), index=False)
    return key


def to_markdown(results: pd.DataFrame, fire: pd.DataFrame, settings_id: str, cfg: dict) -> str:
    lines = ["# crowd-data — baseline results (scaffolding, not a claim)", "",
             f"Settings {settings_id}. Strategies: {', '.join(cfg['strategies']['enabled'])}. "
             "Returns are per trade after the spread (ask in, bid out) and fees. Holdout excluded.", "",
             "Compare train vs test for the same model: a big drop means overfitting.", ""]
    cols = ["strategy", "bucket", "model", "set", "n", "win_rate", "avg_win_pct", "avg_loss_pct", "expectancy_pct"]
    r = results.reindex(columns=cols)
    lines += ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for _, x in r.iterrows():
        lines.append("| " + " | ".join("—" if pd.isna(v) else str(v) for v in x.values) + " |")
    lines += ["", "## If you'd held (display only, never the exit)", ""]
    if fire.empty:
        lines.append("No labelled signals.")
    else:
        fc = list(fire.columns)
        lines += ["| " + " | ".join(fc) + " |", "|" + "---|" * len(fc)]
        for _, x in fire.iterrows():
            lines.append("| " + " | ".join(str(v) for v in x.values) + " |")
    return "\n".join(lines) + "\n"
