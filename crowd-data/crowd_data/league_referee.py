"""Referee stacking (unify step 3, ANCHOR-PREREG Amendment 17). A small second-layer logistic over the engines' OWN saved walk-forward size predictions
(boost, dumb_vol, ridge, iv_pct). Every referee prediction for a block of sessions is fit only on earlier saved rows whose 5-session answer is already known, so nothing leaks.
Scored with the same league scorer, against boost as the bar. Measurement only, $0, paper, no trade call."""
from __future__ import annotations

import copy

import numpy as np
import pandas as pd

from . import league as LG


def settings(cfg: dict) -> dict:
    return cfg["league"]["referee"]


def _logit(p: np.ndarray, eps: float) -> np.ndarray:
    p = np.clip(p, eps, 1 - eps)
    return np.log(p / (1 - p))


def walk_forward(preds: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Adds p_referee to the saved size predictions and returns only the rows after the warm-up (every engine is later scored on those same rows)."""
    from sklearn.linear_model import LogisticRegression
    R, L = settings(cfg), cfg["league"]
    inputs = [f"p_{e}" for e in R["inputs"]]
    miss = [c for c in inputs if c not in preds]
    if miss:
        raise ValueError(f"saved size predictions lack {miss}: run --task size first")
    d = preds.sort_values(["date", "ticker"]).reset_index(drop=True)
    sessions = np.array(sorted(d["date"].unique()))
    sidx = {s: i for i, s in enumerate(sessions)}
    d["_i"] = d["date"].map(sidx)
    X = np.column_stack([_logit(d[c].to_numpy(float), float(R["eps"])) for c in inputs])
    y = d["big"].to_numpy(float)
    h, step, warm = int(L["horizon"]), int(L["refit_every"]), int(R["warmup_sessions"])
    p_ref = np.full(len(d), np.nan)
    coefs = None
    for b in range(warm, len(sessions), step):
        block = sessions[b:b + step]
        tr = (d["_i"] <= b - h).to_numpy()                            # answer known: the session closed at least `horizon` sessions before the block starts
        te = d["_i"].isin([sidx[s] for s in block]).to_numpy()
        if tr.sum() < int(R["min_rows"]) or len(np.unique(y[tr])) < 2:
            continue
        m = LogisticRegression(C=float(R["C"]), max_iter=500).fit(X[tr], y[tr])
        p_ref[te] = m.predict_proba(X[te])[:, 1]
        coefs = {"intercept": float(m.intercept_[0]), **{c: float(w) for c, w in zip(inputs, m.coef_[0])}, "fit_rows": int(tr.sum())}
    d["p_referee"] = p_ref
    out = d[np.isfinite(p_ref)].drop(columns="_i").reset_index(drop=True)
    out.attrs["last_coefs"] = coefs
    return out


def run(preds: pd.DataFrame, cfg: dict) -> dict:
    R = settings(cfg)
    st = walk_forward(preds, cfg)
    if st.empty:
        return {"task": "referee", "table": [], "n_rows": 0}
    c2 = copy.deepcopy(cfg)
    c2["league"]["size"]["engines"] = list(R["compare"]) + ["referee"]
    c2["league"]["size"]["bench"] = R["bar"]                          # adds_over_bench now means: beats the bar engine (boost), lower bound above 0
    c2["league"]["size"]["context_engines"] = []
    res = LG.score(st, c2, kind="size")
    row = next(r for r in res["table"] if r["engine"] == "referee")
    res.update({"task": "referee", "n_rows": int(len(st)), "window": [str(st["date"].min())[:10], str(st["date"].max())[:10]], "coefs": st.attrs.get("last_coefs"),
                "verdict": "REFEREE ADDS OVER BOOST" if row.get("adds_over_bench") else "NO GAIN OVER BOOST", "referee_row": row, "preds": st})
    return res


def report_md(res: dict) -> str:
    if not res.get("n_rows"):
        return "# Referee stacking: no rows scored.\n"
    L = ["# Referee stacking on the saved walk-forward size predictions (paper only, measurement only, $0)", "",
         f"Window {res['window'][0]} to {res['window'][1]}, {res['n_rows']:,} scored ticker-days, every engine scored on the same rows after the warm-up.", "",
         "| engine | Brier skill vs base | 90% range | AUC | calibration gap | vs boost |", "|---|---|---|---|---|---|"]
    for r in res["table"]:
        vb = "" if r.get("skill_vs_bench") is None else f"{r['skill_vs_bench']:+.4f} (lower bound {r['skill_vs_bench_lo']:+.4f})"
        L.append(f"| {r['engine']} | {r['brier_skill']:+.3f} | {r['skill_ci90'][0]:+.3f} to {r['skill_ci90'][1]:+.3f} | {r['auc']:.3f} | {r['ece']:.3f} | {vb} |")
    L += ["", f"**Verdict: {res['verdict']}.** The referee has to beat boost with the lower end of its range above zero (alpha {res['alpha_each']:.4f}); anything less and boost stays the carried size engine."]
    if res.get("coefs"):
        L += ["", "Newest referee fit (weights on the logit of each engine's chance): " + ", ".join(f"{k} {v:+.3f}" if k != "fit_rows" else f"{k} {v:,}" for k, v in res["coefs"].items()) + "."]
    return "\n".join(L) + "\n"
