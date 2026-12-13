"""The ONE pre-registered retest (Constitution rule 12): the frozen seed models scored once on the locked holdout. Pass bars come from config
paper_desk.retest, frozen before it runs. Refuses before not_before, refuses to run twice, never reads a tuned model. Fail = parked."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import paper_models as PM


def _auc(p, y) -> float:
    from sklearn.metrics import roc_auc_score
    return float(roc_auc_score(y, p)) if len(set(y)) == 2 else float("nan")


def brier_skill(p, y) -> float:
    """1 - Brier(model) / Brier(base rate). Above 0 = better than always saying the base rate."""
    p, y = np.asarray(p, float), np.asarray(y, float)
    base = y.mean()
    b0 = ((base - y) ** 2).mean()
    return float(1 - ((p - y) ** 2).mean() / b0) if b0 > 0 else float("nan")


def block_bootstrap_skill(dates, p, y, R: dict) -> tuple[float, float]:
    """5th and 95th percentile of Brier skill, resampling whole weeks (rows of a week stay together)."""
    wk = pd.to_datetime(pd.Series(dates)).dt.to_period("W").astype(str).to_numpy()
    p, y = np.asarray(p, float), np.asarray(y, float)
    groups = {w: np.where(wk == w)[0] for w in np.unique(wk)}
    keys = list(groups)
    rng = np.random.default_rng(R["bootstrap_seed"])
    out = []
    for _ in range(R["bootstrap_resamples"]):
        idx = np.concatenate([groups[k] for k in rng.choice(keys, size=len(keys), replace=True)])
        out.append(brier_skill(p[idx], y[idx]))
    out = [v for v in out if np.isfinite(v)]
    return (float(np.percentile(out, 5)), float(np.percentile(out, 95))) if out else (float("nan"), float("nan"))


def run_retest(table: pd.DataFrame, cfg: dict, folder: Path, root: Path, today) -> dict:
    R = cfg["paper_desk"]["retest"]
    M = PM.settings(cfg)
    result_file = Path(root) / R["result_file"]
    if result_file.exists():
        raise FileExistsError("the one retest has already run; its result is final")
    if pd.Timestamp(today) < pd.Timestamp(R["not_before"]):
        raise ValueError(f"the retest is pre-registered for {R['not_before']} or later")
    lo, hi = (pd.Timestamp(x) for x in R["holdout"])
    hold = table[(table["date"] >= lo) & (table["date"] <= hi) & table[M["label"]].notna()]
    if len(hold) < R["min_rows"]:
        raise ValueError(f"holdout has {len(hold)} rows, need {R['min_rows']}: not enough to decide")
    y = (hold[M["label"]] > 0).astype(int).to_numpy()
    res = {"made_at": str(pd.Timestamp(today).date()), "rows": int(len(hold)), "models": {}}
    for spec in M["specs"]:
        m = PM.load_seed(folder, spec["id"])
        p = m.predict(hold)
        lo5, hi95 = block_bootstrap_skill(hold["date"], p, y, R)
        skill, auc = brier_skill(p, y), _auc(p, y)
        ok = bool(skill > R["min_brier_skill"] and auc >= R["min_auc"] and lo5 > 0)
        res["models"][spec["id"]] = {"brier_skill": skill, "auc": auc, "skill_ci_5_95": [lo5, hi95], "verdict": "PASS" if ok else "FAIL"}
    res["verdict"] = "PASS" if any(v["verdict"] == "PASS" for k, v in res["models"].items() if k != "shadow_counted") else "FAIL (parked)"
    result_file.parent.mkdir(parents=True, exist_ok=True)
    result_file.write_text(json.dumps(res, indent=2), encoding="utf-8")
    return res
