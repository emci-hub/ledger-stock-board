"""PROJECT_CONTEXT 8c: BUY or DON'T BUY more data (~$600), with the reason. Thresholds from config."""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score

from .split import time_split
from .train_baseline import FEATURES


def learning_curve(labels: pd.DataFrame, tiers: pd.DataFrame, cfg: dict) -> list[dict]:
    """Test AUC when training on the most recent 50% / 75% / 100% of the FULL training rows."""
    tier_of = dict(zip(tiers["ticker"], tiers["tier"]))
    df = labels[(labels["ticker"].map(tier_of) == "FULL") & (labels["outcome"] != "no_exit_data")].copy()
    df["win"] = (df["return_pct"] > 0).astype(int)
    tr, te = time_split(df, cfg)
    out = []
    if len(tr) < cfg["model"]["min_rows"] or te["win"].nunique() < 2:
        return out
    tr = tr.sort_values("signal_date")
    for frac in cfg["data_check"]["learning_curve_fractions"]:
        part = tr.iloc[int(len(tr) * (1 - frac)):]
        if part["win"].nunique() < 2:
            continue
        m = HistGradientBoostingClassifier(random_state=cfg["model"]["random_seed"], max_depth=3, max_iter=200)
        m.fit(part[FEATURES], part["win"])
        out.append({"fraction": frac, "train_rows": len(part),
                    "test_auc": round(float(roc_auc_score(te["win"], m.predict_proba(te[FEATURES])[:, 1])), 4)})
    return out


def decide(checks: dict, labels: pd.DataFrame, results: pd.DataFrame, tiers: pd.DataFrame,
           earnings_events: int, map_tickers: list[str], cfg: dict) -> dict:
    c = cfg["data_check"]
    reasons, info = [], []

    curve = learning_curve(labels, tiers, cfg) if len(labels) else []
    if len(curve) >= 2:
        gain = curve[-1]["test_auc"] - curve[-2]["test_auc"]
        info.append(f"learning curve (test AUC): " + ", ".join(f"{int(p['fraction']*100)}% → {p['test_auc']}" for p in curve))
        if gain > c["learning_curve_min_gain"]:
            reasons.append(f"1. still learning: AUC rose {gain:.3f} from 75% to 100% of the data")
    else:
        info.append("learning curve: not enough labelled FULL rows to draw one")

    per_bucket = labels.groupby("bucket").size().to_dict() if len(labels) else {}
    for b in cfg["labels"]["buckets"]:
        n = per_bucket.get(b, 0)
        if n < c["min_setups_per_bucket"]:
            reasons.append(f"2. too few examples: {b} has {n} labelled setups (< {c['min_setups_per_bucket']})")
    if earnings_events < c["min_earnings_events"]:
        reasons.append(f"2. too few earnings events: {earnings_events} (< {c['min_earnings_events']})")

    with_opts = [t for t in map_tickers if any(o.get("days_in_training_window", 0) > 0
                                                for o in checks.get(t, {}).get("options", {}).values())]
    cov = 100 * len(with_opts) / len(map_tickers) if map_tickers else 0
    info.append(f"map coverage: {len(with_opts)} of {len(map_tickers)} map tickers have options in the training window")
    if cov < c["min_map_coverage_pct"]:
        reasons.append(f"3. map not covered: {cov:.0f}% of map tickers have option history (< {c['min_map_coverage_pct']}%)")

    gaps = [t for t, v in checks.items() if (v["stock"].get("missing_pct") or 0) > c["max_missing_pct"]
            or any(o.get("crossed_pct", 0) + o.get("bid0_pct", 0) > c["max_missing_pct"] for o in v["options"].values())]
    if gaps:
        reasons.append(f"4. quality gaps in {len(gaps)} tickers: {', '.join(sorted(gaps)[:10])}")

    holdout = pd.Timestamp(cfg["training"]["holdout_start"])
    covered = [t for t in map_tickers if any(o.get("last") and pd.Timestamp(o["last"]) >= holdout
                                             for o in checks.get(t, {}).get("options", {}).values())]
    info.append(f"holdout: {len(covered)} of {len(map_tickers)} map tickers have options with bid/ask in the holdout period")
    if not covered:
        reasons.append("5. holdout not covered by any free source with bid/ask")

    edge = False
    if results is not None and len(results) and "expectancy_pct" in results:
        t = results[(results["set"] == "test_FULL") & results["expectancy_pct"].notna()]
        edge = bool((t["expectancy_pct"] > 0).any())
    if not edge:
        verdict = "DON'T BUY"
        lead = "No specialist shows an edge after costs on the free data (kill criterion 1). More history is not bought to rescue it."
    elif reasons:
        verdict, lead = "BUY", "Edge seen on free data, and at least one trigger fired."
    else:
        verdict, lead = "DON'T BUY", "Edge seen, and the free data is enough: no trigger fired."
    return {"verdict": verdict, "lead": lead, "triggers": reasons, "info": info, "edge_after_costs": edge}


def to_markdown(d: dict, placeholder_strategies: bool) -> str:
    lines = ["# Data check (PROJECT_CONTEXT 8c)", "", f"## {d['verdict']}", "", d["lead"], ""]
    if placeholder_strategies:
        lines += ["**Only Claude-proposed strategies (cp_) are running, not emci's originals. Read this verdict as being about those setups.**", ""]
    lines += ["## Triggers fired", ""] + ([f"- {r}" for r in d["triggers"]] or ["None."])
    lines += ["", "## Measurements", ""] + [f"- {i}" for i in d["info"]]
    return "\n".join(lines) + "\n"
