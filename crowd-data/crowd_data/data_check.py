"""PROJECT_CONTEXT 8c: BUY or DON'T BUY more data (~$600), with the reason. Thresholds from config."""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from .split import time_split
from .train_baseline import X_of, boosting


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
        m = boosting(random_state=cfg["model"]["random_seed"], max_depth=3, max_iter=200)
        m.fit(X_of(part, cfg), part["win"])
        out.append({"fraction": frac, "train_rows": len(part),
                    "test_auc": round(float(roc_auc_score(te["win"], m.predict_proba(X_of(te, cfg))[:, 1])), 4)})
    return out


def decide(checks: dict, labels: pd.DataFrame, results: pd.DataFrame, tiers: pd.DataFrame,
           earnings_events: int, map_tickers: list[str], cfg: dict) -> dict:
    c = cfg["data_check"]
    strict = c["strict"]["enabled"]
    reasons, info = [], []

    curve = learning_curve(labels, tiers, cfg) if len(labels) else []
    if len(curve) >= 2:
        gain = curve[-1]["test_auc"] - curve[-2]["test_auc"]
        info.append(f"learning curve (test AUC): " + ", ".join(f"{int(p['fraction']*100)}% → {p['test_auc']}" for p in curve))
        floor = c["strict"]["learning_curve_min_auc"] if strict else None
        if gain > c["learning_curve_min_gain"] and (floor is None or curve[-1]["test_auc"] >= floor):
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
        def why(t):
            v = checks[t]
            bits = [f"stock {v['stock'].get('missing_pct')}% days missing"] if (v["stock"].get("missing_pct") or 0) > c["max_missing_pct"] else []
            bits += [f"{src} zero-bid {o.get('bid0_pct', 0)}% crossed {o.get('crossed_pct', 0)}%"
                     + (f" (strikes within {o['quality_near_money_pct']}%)" if o.get("quality_near_money_pct") is not None else " (all strikes)")
                     for src, o in v["options"].items() if o.get("crossed_pct", 0) + o.get("bid0_pct", 0) > c["max_missing_pct"]]
            return f"{t} [{'; '.join(bits)}]"
        reasons.append(f"4. quality gaps in {len(gaps)} tickers: {', '.join(why(t) for t in sorted(gaps)[:5])}"
                       + (f" and {len(gaps) - 5} more" if len(gaps) > 5 else ""))

    holdout = pd.Timestamp(cfg["training"]["holdout_start"])
    covered = [t for t in map_tickers if any(o.get("last") and pd.Timestamp(o["last"]) >= holdout
                                             for o in checks.get(t, {}).get("options", {}).values())]
    info.append(f"holdout: {len(covered)} of {len(map_tickers)} map tickers have options with bid/ask in the holdout period")
    if not covered:
        reasons.append("5. holdout not covered by any free source with bid/ask")

    edge = False
    if results is not None and len(results) and "expectancy_pct" in results:
        t = results[(results["set"] == "test_FULL") & results["expectancy_pct"].notna()]
        pos = t[t["expectancy_pct"] > 0]
        if strict:
            pos = _strict_edge(pos, results, c["strict"])
            info.append(f"strict edge rule on: needs >= {c['strict']['min_test_trades']} test trades"
                        + (" and a profit in the train years too" if c["strict"]["require_train_profit"] else ""))
        alpha = c["strict"].get("multiple_testing_alpha") if strict else None
        pre = c.get("preregistered") or {}
        borderline = pd.DataFrame()
        if pre.get("enabled"):                  # dial data_check.preregistered (edge-reset chunk A)
            if not pos.empty:
                pos, borderline = _preregistered(pos, t, results, c["strict"]["min_test_trades"], pre, cfg, info)
            else:
                m = _tried_count(t, results, c["strict"]["min_test_trades"], pre, cfg)
                info.append(_prereg_line(pre, m, _bar(pre, m)))
        elif alpha and not pos.empty:
            pos, borderline = _multiple_testing(pos, t, c["strict"]["min_test_trades"], alpha, info)
        edge = not pos.empty
        for _, r in pos.sort_values("expectancy_pct", ascending=False).iterrows():
            parts = [str(r[k]) for k in ("strategy", "bucket", "model") if k in r and pd.notna(r[k])]
            n = f", n={int(r['n'])}" if "n" in r and pd.notna(r["n"]) else ""
            info.append(f"edge row: {' / '.join(parts) or 'row'}: {r['expectancy_pct']:+.2f}% per trade{n}")
        if not edge and not borderline.empty:
            return {"verdict": "NOT YET", "triggers": reasons, "info": info, "edge_after_costs": False,
                    "lead": ("A possible edge clears the plain bar but not the bar for the number of rows tried. "
                             "Don't spend yet: collect more unseen trades (paper or more free history) and re-check.")}
    if not edge:
        verdict = "DON'T BUY"
        lead = "No specialist shows an edge after costs on the free data (kill criterion 1). More history is not bought to rescue it."
    elif reasons:
        verdict, lead = "BUY", "Edge seen on free data, and at least one trigger fired."
    else:
        verdict, lead = "DON'T BUY", "Edge seen, and the free data is enough: no trigger fired."
    return {"verdict": verdict, "lead": lead, "triggers": reasons, "info": info, "edge_after_costs": edge}


def _multiple_testing(pos: pd.DataFrame, tested: pd.DataFrame, min_n: int, alpha: float, info: list):
    """Split positive rows into (survive Bonferroni over every test row tried, only clear the plain bar).
    t = average return / (spread of returns / sqrt(n)). Rows without a spread can't be tested: borderline."""
    from scipy.stats import norm
    m = int((tested["n"] >= min_n).sum()) if "n" in tested else len(tested)
    m = max(m, 1)
    z_plain, z_bonf = norm.ppf(1 - alpha / 2), norm.ppf(1 - alpha / (2 * m))
    std = pos["std_pct"] if "std_pct" in pos else pd.Series(np.nan, index=pos.index)
    tstat = pos["expectancy_pct"] / (std / np.sqrt(pos["n"]))
    info.append(f"luck bar: {m} test rows tried, so an edge needs t >= {z_bonf:.2f} (plain bar {z_plain:.2f})")
    if "t_block" in pos:            # dial data_check.strict.overlap: same-window trades count as one bet
        tstat = pd.to_numeric(pos["t_block"], errors="coerce")
        info.append("overlap check on: t counts trades from the same time block as one bet "
                    "(blocks per row shown as n_blocks)")
    for (_, r), tv in zip(pos.iterrows(), tstat):
        parts = " / ".join(str(r[k]) for k in ("strategy", "bucket", "model") if k in r)
        blocks = f", {int(r['n_blocks'])} independent blocks of {int(r['n'])} trades" \
            if "n_blocks" in r and pd.notna(r.get("n_blocks")) else ""
        info.append(f"t-check: {parts}: t = {tv:.2f}{blocks}" if pd.notna(tv) else f"t-check: {parts}: no spread recorded")
    return pos[tstat >= z_bonf], pos[(tstat >= z_plain) & ~(tstat >= z_bonf) | tstat.isna()]


def _tried_count(tested: pd.DataFrame, results: pd.DataFrame, min_n: int, pre: dict, cfg: dict) -> int:
    """Rows tried this run, or, with count_all_tried, every setup ever on record x buckets x models."""
    from .strategies import tried_setups
    m = int((tested["n"] >= min_n).sum()) if "n" in tested else len(tested)
    if pre.get("count_all_tried"):
        models = int(results["model"].nunique()) if "model" in results and len(results) else 1
        m = max(m, len(tried_setups(cfg)) * len(cfg["labels"]["buckets"]) * max(models, 1))
    return max(m, 1)


def _bar(pre: dict, m: int) -> float:
    from scipy.stats import norm
    return max(float(pre["min_t"]), float(norm.ppf(1 - pre["alpha"] / (2 * m))))


def _prereg_line(pre: dict, m: int, bar: float) -> str:
    return (f"pre-registered bar: t >= {bar:.2f} (the larger of {pre['min_t']} and the luck bar over {m} setups x "
            f"buckets x models tried so far)" + ("; only the overlap t counts (independent bets)"
                                                 if pre.get("require_overlap") else ""))


def _preregistered(pos: pd.DataFrame, tested: pd.DataFrame, results: pd.DataFrame, min_n: int, pre: dict,
                   cfg: dict, info: list):
    """Split positive rows into (clear the pre-registered bar, don't). With require_overlap and no overlap t
    on a row, the row can't be judged on independent bets: it stays borderline (NOT YET), never passes."""
    m = _tried_count(tested, results, min_n, pre, cfg)
    bar = _bar(pre, m)
    info.append(_prereg_line(pre, m, bar))
    if pre.get("require_overlap"):
        tstat = pd.to_numeric(pos["t_block"], errors="coerce") if "t_block" in pos else pd.Series(np.nan, index=pos.index)
        if "t_block" not in pos:
            info.append("pre-registered bar needs the overlap check (data_check.strict.overlap) on: no row can pass yet")
    else:
        std = pos["std_pct"] if "std_pct" in pos else pd.Series(np.nan, index=pos.index)
        tstat = pos["expectancy_pct"] / (std / np.sqrt(pos["n"]))
    for (_, r), tv in zip(pos.iterrows(), tstat):
        parts = " / ".join(str(r[k]) for k in ("strategy", "bucket", "model") if k in r)
        info.append(f"t-check: {parts}: t = {tv:.2f} (needs {bar:.2f})" if pd.notna(tv)
                    else f"t-check: {parts}: no independent-bet t recorded")
    ok = tstat >= bar
    return pos[ok], pos[~ok]


def _strict_edge(pos: pd.DataFrame, results: pd.DataFrame, sc: dict) -> pd.DataFrame:
    """Keep test rows with enough trades and, if asked, a profit for the same setup in the train years."""
    if "n" in pos:
        pos = pos[pos["n"] >= sc["min_test_trades"]]
    if sc["require_train_profit"] and not pos.empty:
        keys = [k for k in ("strategy", "bucket", "model") if k in results]
        tr = results[(results["set"] == "train_FULL") & (results["expectancy_pct"] > 0)][keys].drop_duplicates()
        pos = pos.merge(tr, on=keys, how="inner") if keys else pos.iloc[0:0]
    return pos


def to_markdown(d: dict, placeholder_strategies: bool) -> str:
    lines = ["# Data check (PROJECT_CONTEXT 8c)", "", f"## {d['verdict']}", "", d["lead"], ""]
    if placeholder_strategies:
        lines += ["**Only Claude-proposed strategies (cp_) are running, not emci's originals. Read this verdict as being about those setups.**", ""]
    lines += ["## Triggers fired", ""] + ([f"- {r}" for r in d["triggers"]] or ["None."])
    lines += ["", "## Measurements", ""] + [f"- {i}" for i in d["info"]]
    return "\n".join(lines) + "\n"
