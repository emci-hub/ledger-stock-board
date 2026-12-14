"""League table (step 1 of linking the engines, emci 2026-12-14). MEASUREMENT ONLY: nothing here changes a live number or feeds a screen.
Each engine replays the test window day by day. For session d it may train only on rows whose 5-session outcome was already over by d
(date index <= d minus horizon), so no future label ever reaches it, and it refits as the window grows. Every engine is graded on the
SAME rows and the SAME outcome (the table's forward 5-session move y: up = y > 0). Pre-registration: docs/plans/league/PREREG.md."""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import rankdata

from . import paper_models as PM

NO_EVENT = {"", "none", "nan", "<na>"}
KIND_TO_ENGINE = {"logistic": "ridge", "boosting": "boost"}
VERDICT_ORDER = {"GREEN": 0, "YELLOW": 1, "BAR": 2, "UNDECIDED": 3, "RED": 4}


def settings(cfg: dict) -> dict:
    return cfg["league"]


def _specs(cfg: dict) -> dict:
    out: dict = {}
    for s in cfg["paper_desk"]["models"]["specs"]:
        e = KIND_TO_ENGINE.get(s["kind"])
        if e and e not in out:
            out[e] = s
    return out


def _counted_stats(train: pd.DataFrame, label: str) -> dict:
    if "last_key" not in train:
        return {}
    g = train.assign(_up=(train[label] > 0).astype(float)).groupby(train["last_key"].astype(str))["_up"].agg(["count", "mean"])
    return {k: (int(r["count"]), float(r["mean"])) for k, r in g.iterrows()}


def walk_forward(table: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Predictions for every scored row (test window, outcome known), one column p_<engine> each, plus abstain_counted."""
    L, M = settings(cfg), cfg["paper_desk"]["models"]
    label, h = L["label"], int(L["horizon"])
    df = table.copy()
    df["date"] = pd.to_datetime(df["date"])
    sessions = np.array(sorted(df["date"].unique()))
    df["_i"] = pd.Series(df["date"]).map({d: i for i, d in enumerate(sessions)}).to_numpy()
    feats = PM.feature_columns(df.drop(columns=["_i"]), M)
    known = df[df[label].notna()]
    test = known[known["date"] >= pd.Timestamp(L["start"])]
    test_sessions = sorted(test["_i"].unique())
    engines = list(L["engines"])
    specs = _specs(cfg)
    parts = []
    for b in range(0, len(test_sessions), int(L["refit_every"])):
        block = test_sessions[b:b + int(L["refit_every"])]
        train = known[known["_i"] <= block[0] - h]                    # outcome already over before the block began
        rows = test[test["_i"].isin(block)].copy()
        up = (train[label] > 0).astype(float)
        base = float(up.mean()) if len(train) else 0.5
        enough = len(train) >= int(L["min_train_rows"])
        out = rows[["ticker", "date", label] + (["last_key"] if "last_key" in rows else [])].copy()
        out["p_base_rate"] = base
        for e in engines:
            if e in ("ridge", "boost"):
                out[f"p_{e}"] = PM.fit_one(specs[e], train, feats, label).predict(rows) if enough else base
        if "counted" in engines:
            st = _counted_stats(train, label)
            keys = rows["last_key"].astype(str) if "last_key" in rows else pd.Series("None", index=rows.index)
            p, ab = [], []
            for k in keys:
                n_up = st.get(k)
                bad = k.strip().lower() in NO_EVENT or n_up is None or n_up[0] < int(L["min_cell_n"])
                ab.append(bad)
                p.append(base if bad else n_up[1])
            out["p_counted"], out["abstain_counted"] = p, ab
        parts.append(out)
    if not parts:
        return pd.DataFrame(columns=["ticker", "date", label])
    res = pd.concat(parts, ignore_index=True).rename(columns={label: "y"})
    return res[[c for c in ["ticker", "date", "y", "last_key"] if c in res] + [c for c in res.columns if c.startswith("p_")] + (["abstain_counted"] if "abstain_counted" in res else [])]


def _auc(p: np.ndarray, up: np.ndarray) -> float:
    n1 = float(up.sum())
    n0 = len(up) - n1
    if n1 == 0 or n0 == 0:
        return float("nan")
    r = rankdata(p)
    return float((r[up == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def _verdict(engine: str, n: int, skill: float, skill_lo: float, auc_lo: float, L: dict) -> str:
    if engine == "base_rate":
        return "BAR"
    if n < int(L["min_n"]):
        return "UNDECIDED"
    if skill_lo > 0 and auc_lo > 0.5:
        return "GREEN"
    return "YELLOW" if skill > 0 else "RED"


def overlap(preds: pd.DataFrame, engines: list[str], p_call: float, p_put: float) -> dict:
    cols = [f"p_{e}" for e in engines]
    corr = preds[cols].corr()
    corr.index, corr.columns = engines, engines
    side = {e: np.where(preds[f"p_{e}"] >= p_call, 1, np.where(preds[f"p_{e}"] <= p_put, -1, 0)) for e in engines}
    agree = pd.DataFrame(np.nan, index=engines, columns=engines)
    for a in engines:
        for b in engines:
            either = (side[a] != 0) | (side[b] != 0)
            if either.any():
                agree.loc[a, b] = float((side[a][either] == side[b][either]).mean())
    return {"corr": corr, "agree": agree}


def score(preds: pd.DataFrame, cfg: dict) -> dict:
    L, T = settings(cfg), cfg["paper_desk"]["trader"]
    engines = [e for e in L["engines"]]
    up = (preds["y"] > 0).to_numpy().astype(float)
    n = len(preds)
    se = {e: (preds[f"p_{e}"].to_numpy() - up) ** 2 for e in engines}
    se_base = se["base_rate"]
    compared = [e for e in engines if e != "base_rate"]
    alpha_each = float(L["alpha"]) / max(len(compared), 1)
    wk = preds["date"].dt.to_period("W").astype(str).to_numpy()
    groups = [np.where(wk == w)[0] for w in np.unique(wk)]
    rng = np.random.default_rng(int(L["bootstrap"]["seed"]))
    reps = int(L["bootstrap"]["reps"])
    draws = [np.concatenate([groups[i] for i in rng.integers(0, len(groups), len(groups))]) for _ in range(reps)] if groups else []
    rows = []
    for e in engines:
        p = preds[f"p_{e}"].to_numpy()
        skill = 1 - se[e].sum() / se_base.sum() if se_base.sum() > 0 else float("nan")
        auc = _auc(p, up)
        ic = float(pd.Series(p).corr(pd.Series(preds["y"].to_numpy()), method="spearman")) if np.std(p) > 0 else float("nan")
        conf = (p >= T["p_call"]) | (p <= T["p_put"])
        hits = ((p >= T["p_call"]) & (up == 1)) | ((p <= T["p_put"]) & (up == 0))
        sk_b = np.array([1 - se[e][i].sum() / se_base[i].sum() for i in draws]) if draws else np.array([np.nan])
        au_b = np.array([_auc(p[i], up[i]) for i in draws]) if (draws and e != "base_rate") else np.array([0.5])
        row = {"engine": e, "n": n, "brier": float(se[e].mean()), "brier_skill": float(skill), "auc": auc, "rank_corr": ic,
               "calls": int(conf.sum()), "call_hit_rate": float(hits[conf].mean()) if conf.any() else None,
               "skill_ci90": [float(np.nanquantile(sk_b, .05)), float(np.nanquantile(sk_b, .95))],
               "skill_lo": float(np.nanquantile(sk_b, alpha_each)), "auc_ci90": [float(np.nanquantile(au_b, .05)), float(np.nanquantile(au_b, .95))],
               "auc_lo": float(np.nanquantile(au_b, alpha_each))}
        if e == "counted" and "abstain_counted" in preds:
            act = ~preds["abstain_counted"].to_numpy()
            row["coverage"] = float(act.mean())
            row["skill_active_rows"] = float(1 - se[e][act].sum() / se_base[act].sum()) if act.any() and se_base[act].sum() > 0 else None
        row["verdict"] = _verdict(e, n, row["brier_skill"], row["skill_lo"], row["auc_lo"], L)
        rows.append(row)
    rows.sort(key=lambda r: (VERDICT_ORDER[r["verdict"]], -(r["brier_skill"] if r["brier_skill"] == r["brier_skill"] else -9)))
    for i, r in enumerate(rows, 1):
        r["rank"] = i
    return {"table": rows, "alpha_each": alpha_each}


def run(table: pd.DataFrame, cfg: dict, require_enabled: bool = False) -> dict:
    L = settings(cfg)
    if require_enabled and not L.get("enabled"):
        raise PermissionError("league.enabled is false: flip it in crowd-data/config.local.yaml (measurement only, changes no live number)")
    preds = walk_forward(table, cfg)
    if preds.empty:
        return {"table": [], "alpha_each": None, "n_rows": 0, "preds": preds, "overlap": None, "window": None}
    res = score(preds, cfg)
    res["n_rows"], res["preds"] = int(len(preds)), preds
    res["window"] = [str(preds["date"].min())[:10], str(preds["date"].max())[:10]]
    res["tickers"] = int(preds["ticker"].nunique())
    T = cfg["paper_desk"]["trader"]
    res["overlap"] = overlap(preds, [e for e in L["engines"] if e != "base_rate"], T["p_call"], T["p_put"])
    return res


def _f(x, d=3):
    return "n/a" if x is None or x != x else f"{x:+.{d}f}"


def report_md(res: dict) -> str:
    out = ["# League table (measurement only, changes no live number)", ""]
    if not res.get("table"):
        return "\n".join(out + ["No scored rows: nothing to rank."])
    out += [f"Window {res['window'][0]} to {res['window'][1]}, {res['tickers']} tickers, {res['n_rows']} scored ticker-days. Every engine guessed each day "
            "using only rows whose 5-day outcome was already over, then was graded on the real 5-day outcome (up or down).",
            f"The bar is the plain **base rate** (always guess the usual share of up days). Skill above 0 beats it. A pass needs the lower end of the "
            f"confidence range above 0 at alpha {res['alpha_each']:.4f} each (Bonferroni).", "",
            "| Rank | Engine | Verdict | Skill vs base rate | 90% range | AUC | Calls (hit rate) |", "|---|---|---|---|---|---|---|"]
    for r in res["table"]:
        hr = "n/a" if r["call_hit_rate"] is None else f"{r['call_hit_rate']:.0%}"
        out.append(f"| {r['rank']} | {r['engine']} | {r['verdict']} | {_f(r['brier_skill'])} | {_f(r['skill_ci90'][0])} to {_f(r['skill_ci90'][1])} | "
                   f"{'n/a' if r['engine'] == 'base_rate' else format(r['auc'], '.3f')} | {r['calls']} ({hr}) |")
    for r in res["table"]:
        if r["engine"] == "counted":
            out += ["", f"counted engine: speaks on {r['coverage']:.0%} of days (needs enough past cases), skill on those days {_f(r['skill_active_rows'])}."]
    ov = res.get("overlap")
    if ov is not None and len(ov["corr"]) > 1:
        out += ["", "## Overlap (do engines just repeat each other?)", "", "Correlation of their P(up):", "", "```", ov["corr"].round(2).to_string(), "```"]
    out += ["", "Not replayable (no stored history): watchlist grade, face-card count, old Crowd Signal specialists. Nothing is blended, gated or wired here."]
    return "\n".join(out)
