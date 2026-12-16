"""League table (step 1 of linking the engines, emci 2026-12-14). MEASUREMENT ONLY: nothing here changes a live number or feeds a screen.
Each engine replays the test window day by day. For session d it may train only on rows whose 5-session outcome was already over by d
(date index <= d minus horizon), so no future label ever reaches it, and it refits as the window grows. Every engine is graded on the
SAME rows and the SAME outcome (the table's forward 5-session move y: up = y > 0). Pre-registration: docs/plans/league/PREREG.md.
Amendment 1 adds two more questions in the same replay: SIZE (is the next 5-day move big or quiet?) and TRUST (is our own lean right today?)."""
from __future__ import annotations

import copy

import numpy as np
import pandas as pd
from scipy.stats import rankdata

from . import paper_models as PM

NO_EVENT = {"", "none", "nan", "<na>"}
KIND_TO_ENGINE = {"logistic": "ridge", "boosting": "boost"}
VERDICT_ORDER = {"GREEN": 0, "YELLOW": 1, "BAR": 2, "UNDECIDED": 3, "RED": 4}


class Ckpt:
    """Resume + live status for a long walk-forward (blind run). Every finished 5-session section is written to disk the moment it is done; a restart with the
    same config and table skips finished sections, a changed config or table starts clean (the old sections are never reused). status.json shows stage and section N of M."""

    def __init__(self, folder, key: str):
        import json
        import time
        from pathlib import Path
        self.dir, self.key, self._json, self._time = Path(folder), key, json, time
        self.dir.mkdir(parents=True, exist_ok=True)
        man = self.dir / "manifest.json"
        old = json.loads(man.read_text()).get("key") if man.exists() else None
        if old != key:
            for f in self.dir.rglob("*.parquet"):
                f.unlink()
            man.write_text(json.dumps({"key": key}))
        self.t0, self.loaded, self.fitted = time.time(), 0, 0

    def get(self, kind: str, k: int):
        f = self.dir / kind / f"s{k:05d}.parquet"
        if f.exists():
            try:
                df = pd.read_parquet(f)
            except Exception:
                return None                                   # a half-written file from a crash: refit that section
            self.loaded += 1
            return df
        return None

    def put(self, kind: str, k: int, df: pd.DataFrame) -> None:
        (self.dir / kind).mkdir(exist_ok=True)
        tmp = self.dir / kind / f"s{k:05d}.tmp"
        df.to_parquet(tmp, index=False)
        tmp.replace(self.dir / kind / f"s{k:05d}.parquet")      # atomic: a crash never leaves a section that looks finished
        self.fitted += 1

    def status(self, kind: str, k: int, total: int, note: str = "") -> None:
        now = self._time.time()
        (self.dir / "status.json").write_text(self._json.dumps({"stage": kind, "section": k + 1, "of": total, "loaded_from_disk": self.loaded, "fitted_now": self.fitted, "elapsed_s": round(now - self.t0),
                                                                "updated_utc": pd.Timestamp.now(tz="UTC").isoformat(), "note": note}))


def settings(cfg: dict) -> dict:
    return cfg["league"]


def _specs(cfg: dict) -> dict:
    out: dict = {}
    for s in cfg["paper_desk"]["models"]["specs"]:
        e = KIND_TO_ENGINE.get(s["kind"])
        if e and e not in out:
            out[e] = {**s, "impl": cfg["league"]["boost_impl"]} if (e == "boost" and cfg["league"].get("boost_impl")) else s
    return out


def _counted_stats(train: pd.DataFrame, label: str) -> dict:
    if "last_key" not in train:
        return {}
    g = train.assign(_up=(train[label] > 0).astype(float)).groupby(train["last_key"].astype(str))["_up"].agg(["count", "mean"])
    return {k: (int(r["count"]), float(r["mean"])) for k, r in g.iterrows()}


def _setup(table: pd.DataFrame, cfg: dict):
    L, M = settings(cfg), cfg["paper_desk"]["models"]
    label = L["label"]
    df = table.copy()
    df["date"] = pd.to_datetime(df["date"])
    sessions = np.array(sorted(df["date"].unique()))
    df["_i"] = pd.Series(df["date"]).map({d: i for i, d in enumerate(sessions)}).to_numpy()
    feats = PM.feature_columns(df.drop(columns=["_i"]), M)
    known = df[df[label].notna()]
    test = known[known["date"] >= pd.Timestamp(L["start"])]
    return df, known, test, sorted(test["_i"].unique()), feats, _specs(cfg)


def _counted_predict(train: pd.DataFrame, rows: pd.DataFrame, label: str, base: float, min_cell_n: int) -> tuple[list, list]:
    st = _counted_stats(train, label)
    keys = rows["last_key"].astype(str) if "last_key" in rows else pd.Series("None", index=rows.index)
    p, ab = [], []
    for k in keys:
        n_up = st.get(k)
        bad = k.strip().lower() in NO_EVENT or n_up is None or n_up[0] < min_cell_n
        ab.append(bad)
        p.append(base if bad else n_up[1])
    return p, ab


def walk_forward(table: pd.DataFrame, cfg: dict, ckpt: "Ckpt | None" = None) -> pd.DataFrame:
    """DIRECTION: predictions for every scored row (test window, outcome known), one column p_<engine> each, plus abstain_counted."""
    L = settings(cfg)
    label, h = L["label"], int(L["horizon"])
    df, known, test, test_sessions, feats, specs = _setup(table, cfg)
    engines = list(L["engines"])
    parts = []
    total = (len(test_sessions) + int(L["refit_every"]) - 1) // int(L["refit_every"])
    for bi, b in enumerate(range(0, len(test_sessions), int(L["refit_every"]))):
        block = test_sessions[b:b + int(L["refit_every"])]
        if ckpt is not None:
            hit = ckpt.get("direction", bi)
            if hit is not None:
                parts.append(hit)
                ckpt.status("direction", bi, total, "from disk")
                continue
        train = known[known["_i"] <= block[0] - h]                    # outcome already over before the block began
        rows = test[test["_i"].isin(block)].copy()
        up = (train[label] > 0).astype(float)
        base = float(up.mean()) if len(train) else 0.5
        enough = len(train) >= int(L["min_train_rows"])
        out = rows[["ticker", "date", label] + (["last_key"] if "last_key" in rows else [])].copy()
        out["p_base_rate"] = base
        for e in engines:
            if e in ("ridge", "boost"):
                out[f"p_{e}"] = PM.fit_one(specs[e], train, feats, label, fingerprint=False).predict(rows) if enough else base
        if "counted" in engines:
            out["p_counted"], out["abstain_counted"] = _counted_predict(train, rows, label, base, int(L["min_cell_n"]))
        parts.append(out)
        if ckpt is not None:
            ckpt.put("direction", bi, out)
            ckpt.status("direction", bi, total)
    if not parts:
        return pd.DataFrame(columns=["ticker", "date", label])
    res = pd.concat(parts, ignore_index=True).rename(columns={label: "y"})
    return res[[c for c in ["ticker", "date", "y", "last_key"] if c in res] + [c for c in res.columns if c.startswith("p_")] + (["abstain_counted"] if "abstain_counted" in res else [])]


def walk_forward_size(table: pd.DataFrame, cfg: dict, ckpt: "Ckpt | None" = None) -> pd.DataFrame:
    """SIZE: P(big move). big = |y| above the training rows' |y| quantile (cut re-estimated each refit from known rows only)."""
    L = settings(cfg)
    S = L["size"]
    label, h = L["label"], int(L["horizon"])
    df, known, test, test_sessions, feats, specs = _setup(table, cfg)
    vol = S["vol_column"]
    parts = []
    total = (len(test_sessions) + int(L["refit_every"]) - 1) // int(L["refit_every"])
    for bi, b in enumerate(range(0, len(test_sessions), int(L["refit_every"]))):
        block = test_sessions[b:b + int(L["refit_every"])]
        if ckpt is not None:
            hit = ckpt.get("size", bi)
            if hit is not None:
                parts.append(hit)
                ckpt.status("size", bi, total, "from disk")
                continue
        train = known[known["_i"] <= block[0] - h].copy()
        if train.empty:
            continue
        rows = test[test["_i"].isin(block)].copy()
        thr = float(train[label].abs().quantile(S["quantile"]))
        train["_sz"] = train[label].abs() - thr                         # > 0 means big
        base = float((train["_sz"] > 0).mean())
        enough = len(train) >= int(L["min_train_rows"])
        out = rows[["ticker", "date", label] + (["last_key"] if "last_key" in rows else [])].copy()
        out["abs_y"], out["thr"] = rows[label].abs().to_numpy(), thr
        out["big"] = (out["abs_y"] > thr).astype(float)
        out["p_base_rate"] = base
        for e in S["engines"]:
            if e in ("recent_vol", "iv_pct", "dumb_vol"):                 # the dumb baselines: plain volatility persistence and/or IV percentile only
                cols = {"recent_vol": [vol], "iv_pct": list(S["iv_columns"]), "dumb_vol": [vol] + list(S["iv_columns"])}[e]
                out[f"p_{e}"] = PM.fit_one(specs["ridge"], train, cols, "_sz", fingerprint=False).predict(rows) if (enough and all(c in df for c in cols)) else base
            elif e in ("ridge", "boost"):
                out[f"p_{e}"] = PM.fit_one(specs[e], train, feats, "_sz", fingerprint=False).predict(rows) if enough else base
        if "counted" in S["engines"]:
            out["p_counted"], out["abstain_counted"] = _counted_predict(train, rows, "_sz", base, int(L["min_cell_n"]))
        parts.append(out)
        if ckpt is not None:
            ckpt.put("size", bi, out)
            ckpt.status("size", bi, total)
    if not parts:
        return pd.DataFrame(columns=["ticker", "date", label])
    res = pd.concat(parts, ignore_index=True).rename(columns={label: "y"})
    return res[[c for c in ["ticker", "date", "y", "abs_y", "big", "thr", "last_key"] if c in res] + [c for c in res.columns if c.startswith("p_")] + (["abstain_counted"] if "abstain_counted" in res else [])]


def live_size(table: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Amendment 18: size guesses for the rows whose answer is NOT known yet (the newest feature dates). Trained only on rows whose 5-session answer is known and ended at least
    `horizon` sessions before the newest date; the unknown rows' own labels are never read (they are set to a dummy so the same code path predicts them, then dropped)."""
    L = settings(cfg)
    label = L["label"]
    t = table.copy()
    t["date"] = pd.to_datetime(t["date"])
    unknown = t[label].isna()
    if not unknown.any():
        return pd.DataFrame()
    newest = t.loc[unknown, "date"].max()
    t.loc[unknown, label] = 0.0
    sessions = sorted(t["date"].unique())
    start = sessions[max(len(sessions) - int(L["refit_every"]) - int(L["horizon"]) - 1, 0)]
    c2 = copy.deepcopy(cfg)
    c2["league"]["start"] = str(pd.Timestamp(start).date())
    c2["league"]["size"]["engines"] = list(L["guesses"]["engines"])
    preds = walk_forward_size(t, c2)
    if preds.empty:
        return preds
    preds["date"] = pd.to_datetime(preds["date"])
    key = t.loc[unknown, ["ticker", "date"]]
    out = preds.merge(key, on=["ticker", "date"], how="inner")
    return out[out["date"] == newest].reset_index(drop=True)


def walk_forward_trust(table: pd.DataFrame, dir_preds: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """TRUST (meta-label): P(our lean is right). Trained only on EARLIER out-of-sample leans whose 5-day outcome was already over."""
    L = settings(cfg)
    T = L["trust"]
    h, lean = int(L["horizon"]), T["lean"]
    tab = table.copy()
    tab["date"] = pd.to_datetime(tab["date"])
    sessions = np.array(sorted(tab["date"].unique()))
    sidx = {d: i for i, d in enumerate(sessions)}
    feats = PM.feature_columns(tab, cfg["paper_desk"]["models"])
    d = dir_preds[["ticker", "date", "y", f"p_{lean}", "p_base_rate"]].copy()
    d["date"] = pd.to_datetime(d["date"])
    d = d.merge(tab[["ticker", "date"] + feats], on=["ticker", "date"], how="left")
    d["_i"] = d["date"].map(sidx)
    d["dist"] = (d[f"p_{lean}"] - d["p_base_rate"]).abs()
    d["right"] = ((d[f"p_{lean}"] >= d["p_base_rate"]) == (d["y"] > 0)).astype(float)
    d["_ok"] = d["right"] - 0.5                                          # > 0 means the lean was right
    meta_feats = feats + ["dist"]
    spec = _specs(cfg)["ridge"]
    sess = sorted(d["_i"].unique())
    parts = []
    for b in range(0, len(sess), int(L["refit_every"])):
        block = sess[b:b + int(L["refit_every"])]
        train = d[d["_i"] <= block[0] - h]                               # earlier leans whose outcome was over before this block
        if len(train) < int(T["min_meta_rows"]):
            continue                                                     # warm-up: not scored
        rows = d[d["_i"].isin(block)]
        out = rows[["ticker", "date", "right", "dist"]].copy()
        out["p_meta"] = PM.fit_one(spec, train, meta_feats, "_ok", fingerprint=False).predict(rows)
        parts.append(out)
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=["ticker", "date", "right", "dist", "p_meta"])


def _auc(p: np.ndarray, up: np.ndarray) -> float:
    n1 = float(up.sum())
    n0 = len(up) - n1
    if n1 == 0 or n0 == 0:
        return float("nan")
    r = rankdata(p)
    return float((r[up == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def calibration(p: np.ndarray, truth: np.ndarray, bins: int) -> dict:
    """Reliability: predictions cut into equal-count bins, mean predicted vs actual rate per bin. ECE = weighted mean gap (0 = perfectly calibrated)."""
    p, truth = np.asarray(p, dtype=float), np.asarray(truth, dtype=float)
    order = np.argsort(p, kind="stable")
    out, ece = [], 0.0
    for chunk in np.array_split(order, bins):
        if len(chunk) == 0:
            continue
        mp, rt = float(p[chunk].mean()), float(truth[chunk].mean())
        out.append({"mean_p": mp, "rate": rt, "n": int(len(chunk))})
        ece += len(chunk) / len(p) * abs(mp - rt)
    return {"ece": float(ece), "bins": out}


def sniper(preds: pd.DataFrame, cfg: dict, kind: str, draws: list) -> dict:
    """The counted engine speaks rarely. Grade it ONLY on the days it spoke, against the base rate on those same days."""
    L = settings(cfg)
    if "abstain_counted" not in preds or "p_counted" not in preds:
        return {"verdict": "NO CALLS", "n_active": 0, "coverage": 0.0}
    act = ~preds["abstain_counted"].to_numpy()
    n_act = int(act.sum())
    out = {"n_active": n_act, "coverage": float(act.mean()), "alpha_each": float(L["alpha"]) / int(L["alpha_families"])}
    if n_act == 0:
        out["verdict"] = "NO CALLS"
        return out
    up = ((preds["big"] if kind == "size" else (preds["y"] > 0)).to_numpy()).astype(float)
    pc, pb = preds["p_counted"].to_numpy(), preds["p_base_rate"].to_numpy()
    sec, seb = (pc - up) ** 2, (pb - up) ** 2
    skill = float(1 - sec[act].sum() / seb[act].sum()) if seb[act].sum() > 0 else float("nan")
    boots = []
    for i in draws:
        j = i[act[i]]
        if len(j) and seb[j].sum() > 0:
            boots.append(1 - sec[j].sum() / seb[j].sum())
    lo = float(np.quantile(boots, out["alpha_each"])) if boots else float("nan")
    out.update({"skill_active": skill, "skill_active_lo": lo, "active_rate": float(up[act].mean()), "avg_p_counted": float(pc[act].mean()),
                "avg_p_base": float(pb[act].mean())})
    if kind == "direction":
        out["lean_hit"] = float(((pc[act] >= pb[act]) == (up[act] == 1)).mean())           # counted leans up when its cell beats the base rate
        out["base_lean_hit"] = float(((pb[act] >= 0.5) == (up[act] == 1)).mean())          # the base rate leans the usual side every day
    if n_act < int(L["min_n"]):
        out["verdict"] = "UNDECIDED"
    else:
        out["verdict"] = "SNIPER WINS" if (skill == skill and lo > 0) else "NO EDGE ON ITS CALLS"
    return out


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


def _boot_draws(dates: pd.Series, L: dict):
    wk = dates.dt.to_period("W").astype(str).to_numpy()
    groups = [np.where(wk == w)[0] for w in np.unique(wk)]
    rng = np.random.default_rng(int(L["bootstrap"]["seed"]))
    return [np.concatenate([groups[i] for i in rng.integers(0, len(groups), len(groups))]) for _ in range(int(L["bootstrap"]["reps"]))] if groups else []


def score(preds: pd.DataFrame, cfg: dict, kind: str = "direction") -> dict:
    """kind 'direction': truth = y > 0. kind 'size': truth = big move, benchmark = recent volatility, alpha also split over alpha_families."""
    L, T = settings(cfg), cfg["paper_desk"]["trader"]
    if kind == "size":
        S = L["size"]
        engines, up, target, div, bench = list(S["engines"]), preds["big"].to_numpy().astype(float), preds["abs_y"].to_numpy(), int(L["alpha_families"]), S["bench"]
    else:
        engines, up, target, div, bench = list(L["engines"]), (preds["y"] > 0).to_numpy().astype(float), preds["y"].to_numpy(), 1, None
    n = len(preds)
    se = {e: (preds[f"p_{e}"].to_numpy() - up) ** 2 for e in engines}
    se_base = se["base_rate"]
    compared = [e for e in engines if e != "base_rate"]
    alpha_each = float(L["alpha"]) / (div * max(len(compared), 1))
    draws = _boot_draws(preds["date"], L)
    rows = []
    for e in engines:
        p = preds[f"p_{e}"].to_numpy()
        skill = 1 - se[e].sum() / se_base.sum() if se_base.sum() > 0 else float("nan")
        auc = _auc(p, up)
        ic = float(pd.Series(p).corr(pd.Series(target), method="spearman")) if np.std(p) > 0 else float("nan")
        sk_b = np.array([1 - se[e][i].sum() / se_base[i].sum() for i in draws]) if draws else np.array([np.nan])
        au_b = np.array([_auc(p[i], up[i]) for i in draws]) if (draws and e != "base_rate") else np.array([0.5])
        row = {"engine": e, "n": n, "brier": float(se[e].mean()), "brier_skill": float(skill), "auc": auc, "rank_corr": ic,
               "skill_ci90": [float(np.nanquantile(sk_b, .05)), float(np.nanquantile(sk_b, .95))],
               "skill_lo": float(np.nanquantile(sk_b, alpha_each)), "auc_ci90": [float(np.nanquantile(au_b, .05)), float(np.nanquantile(au_b, .95))],
               "auc_lo": float(np.nanquantile(au_b, alpha_each))}
        if kind == "size":
            k = max(int(np.ceil(float(L["size"]["top_frac"]) * n)), 1)
            top = np.argsort(-p, kind="stable")[:k]
            row["top_hit_share"], row["base_share"] = float(up[top].mean()), float(up.mean())
            if bench in se and e not in ("base_rate", bench):
                vb = np.array([1 - se[e][i].sum() / se[bench][i].sum() for i in draws]) if draws else np.array([np.nan])
                row["skill_vs_bench"] = float(1 - se[e].sum() / se[bench].sum())
                row["skill_vs_bench_lo"] = float(np.nanquantile(vb, alpha_each))
                row["adds_over_bench"] = bool(row["skill_vs_bench_lo"] > 0)
            else:
                row["adds_over_bench"] = None
        else:
            conf = (p >= T["p_call"]) | (p <= T["p_put"])
            hits = ((p >= T["p_call"]) & (up == 1)) | ((p <= T["p_put"]) & (up == 0))
            row["calls"], row["call_hit_rate"] = int(conf.sum()), (float(hits[conf].mean()) if conf.any() else None)
        cal = calibration(p, up, int(cfg["paper_desk"]["models"]["calibration_bins"]))
        row["ece"], row["calibration_bins"] = cal["ece"], cal["bins"]
        row["coverage"] = 1.0
        if e == "counted" and "abstain_counted" in preds:
            act = ~preds["abstain_counted"].to_numpy()
            row["coverage"] = float(act.mean())
            row["skill_active_rows"] = float(1 - se[e][act].sum() / se_base[act].sum()) if act.any() and se_base[act].sum() > 0 else None
        row["verdict"] = _verdict(e, n, row["brier_skill"], row["skill_lo"], row["auc_lo"], L)
        rows.append(row)
    rows.sort(key=lambda r: (VERDICT_ORDER[r["verdict"]], -(r["brier_skill"] if r["brier_skill"] == r["brier_skill"] else -9)))
    for i, r in enumerate(rows, 1):
        r["rank"] = i
    return {"table": rows, "alpha_each": alpha_each, "sniper": sniper(preds, cfg, kind, draws)}


def score_trust(preds: pd.DataFrame, cfg: dict) -> dict:
    """Does the meta model tell right leans from wrong ones better than the lean's own strength does?"""
    L, T = settings(cfg), settings(cfg)["trust"]
    right = preds["right"].to_numpy().astype(float)
    score = {"own_confidence": preds["dist"].to_numpy(), "meta": preds["p_meta"].to_numpy()}
    n, tf = len(preds), float(T["top_frac"])
    alpha_each = float(L["alpha"]) / int(L["alpha_families"])            # one engine compared (meta); the lean's own strength is the bar

    def lift(sc, r):
        top = sc >= np.quantile(sc, 1 - tf)
        return float(r[top].mean() - r.mean()) if top.any() and len(r) else float("nan")

    draws = _boot_draws(preds["date"], L)
    st = {e: {"auc": [], "lift": []} for e in score}
    for i in draws:
        for e, sc in score.items():
            st[e]["auc"].append(_auc(sc[i], right[i]))
            st[e]["lift"].append(lift(sc[i], right[i]))
    diff = np.array(st["meta"]["auc"]) - np.array(st["own_confidence"]["auc"]) if draws else np.array([np.nan])
    rows = []
    for e, sc in score.items():
        auc, aus, lfs = _auc(sc, right), np.array(st[e]["auc"] or [np.nan]), np.array(st[e]["lift"] or [np.nan])
        row = {"engine": e, "n": n, "all_hit_rate": float(right.mean()), "auc": auc, "auc_ci90": [float(np.nanquantile(aus, .05)), float(np.nanquantile(aus, .95))],
               "auc_lo": float(np.nanquantile(aus, alpha_each)), "top_lift": lift(sc, right), "lift_ci90": [float(np.nanquantile(lfs, .05)), float(np.nanquantile(lfs, .95))]}
        if n < int(L["min_n"]):
            row["verdict"] = "UNDECIDED"
        elif e == "meta":
            row["beats_own_confidence"] = bool(np.nanquantile(diff, alpha_each) > 0)
            row["verdict"] = "GREEN" if (row["auc_lo"] > 0.5 and row["beats_own_confidence"]) else ("YELLOW" if auc > 0.5 else "RED")
        else:
            row["verdict"] = "GREEN" if row["auc_lo"] > 0.5 else ("YELLOW" if auc > 0.5 else "RED")
        rows.append(row)
    rows.sort(key=lambda r: (VERDICT_ORDER[r["verdict"]], -(r["auc"] if r["auc"] == r["auc"] else -9)))
    for i, r in enumerate(rows, 1):
        r["rank"] = i
    return {"table": rows, "alpha_each": alpha_each}


def stability(preds: pd.DataFrame, cfg: dict) -> dict:
    """JUDGE-PREREG check 1: is the carried engine's size edge over the base rate (and over the dumb baseline) steady month by month?"""
    L = settings(cfg)
    J, C, St = L["judge"]["engine"], L["judge"]["control"], L["stability"]
    d = preds.copy()
    up = d["big"].to_numpy().astype(float)
    se = {e: (d[f"p_{e}"].to_numpy() - up) ** 2 for e in ("base_rate", J, C)}
    month = d["date"].dt.to_period("M").astype(str).to_numpy()
    rows = []
    for m in sorted(set(month)):
        i = month == m
        if int(i.sum()) < int(St["min_month_rows"]) or se["base_rate"][i].sum() <= 0:
            continue
        sb, sd = 1 - se[J][i].sum() / se["base_rate"][i].sum(), 1 - se[C][i].sum() / se["base_rate"][i].sum()
        rows.append({"month": m, "n": int(i.sum()), "skill_boost": float(sb), "skill_dumb": float(sd), "diff": float(sb - sd)})
    if not rows:
        return {"months": [], "share": None, "verdict": "UNDECIDED", "carry_months": [], "engine": J, "control": C}
    win = [r["month"] for r in rows if r["diff"] > 0]
    share = len(win) / len(rows)
    return {"months": rows, "share": float(share), "carry_months": win, "engine": J, "control": C,
            "verdict": "STABLE" if share >= float(St["min_month_share"]) else "ONE STRETCH"}


def within_ticker(preds: pd.DataFrame, cfg: dict) -> dict:
    """JUDGE-PREREG check 2 (emci): timing vs name-picking. Each ticker's own average is removed from the truth and from every engine's P(big)
    (full test-window means: a diagnostic, never a prediction), then scored against the same de-meaned base rate."""
    L = settings(cfg)
    J, C = L["judge"]["engine"], L["judge"]["control"]
    alpha_each = float(L["alpha"]) / int(L["alpha_families"])
    d = preds.reset_index(drop=True).copy()
    g = d.groupby("ticker")
    big = d["big"].to_numpy().astype(float)
    big_dm = big - g["big"].transform("mean").to_numpy()
    dm = {e: d[f"p_{e}"].to_numpy() - g[f"p_{e}"].transform("mean").to_numpy() for e in ("base_rate", J, C)}
    err_b = (big_dm - dm["base_rate"]) ** 2
    err = {e: (big_dm - dm[e]) ** 2 for e in (J, C)}
    over = {e: 1 - ((big - d[f"p_{e}"].to_numpy()) ** 2).sum() / ((big - d["p_base_rate"].to_numpy()) ** 2).sum() for e in (J, C)}
    draws = _boot_draws(d["date"], L)

    def within(e, i=None):
        i = slice(None) if i is None else i
        return 1 - err[e][i].sum() / err_b[i].sum() if err_b[i].sum() > 0 else float("nan")

    boots = {e: np.array([within(e, i) for i in draws] or [np.nan]) for e in (J, C)}
    diff = boots[J] - boots[C]
    rows = []
    for e in (J, C):
        corr = d.assign(_p=d[f"p_{e}"]).groupby("ticker").apply(lambda x: pd.Series(x["_p"].to_numpy()).corr(pd.Series(x["big"].to_numpy()), method="spearman"), include_groups=False)
        rows.append({"engine": e, "overall_skill": float(over[e]), "within_skill": float(within(e)),
                     "within_ci90": [float(np.nanquantile(boots[e], .05)), float(np.nanquantile(boots[e], .95))],
                     "within_lo": float(np.nanquantile(boots[e], alpha_each)), "mean_ticker_corr": float(np.nanmean(corr))})
    jr = rows[0]
    dlo = float(np.nanquantile(diff, alpha_each))
    if jr["within_lo"] > 0 and dlo > 0:
        v = "TIMING"
    elif jr["overall_skill"] > 0 and jr["within_lo"] <= 0:
        v = "NAME-PICKING ONLY"
    else:
        v = "UNDECIDED"
    return {"table": rows, "boost_minus_dumb_lo": dlo, "boost_minus_dumb": float(within(J) - within(C)), "verdict": v, "engine": J, "control": C, "alpha_each": alpha_each, "n_rows": int(len(d))}


def report_checks(stab: dict, within: dict) -> str:
    J, C = stab["engine"], stab["control"]
    out = ["# League checks: is the size edge steady, and is it timing or just name-picking? (measurement only, changes no live number)", "",
           f"## Month by month: {J} vs the {C} baseline (skill vs base rate)", "", f"| Month | Rows | {J} | {C} | Difference |", "|---|---|---|---|---|"]
    out += [f"| {r['month']} | {r['n']} | {_f(r['skill_boost'])} | {_f(r['skill_dumb'])} | {_f(r['diff'])} |" for r in stab["months"]]
    out += ["", f"**{stab['verdict']}**" + (f": {J} beat {C} in {stab['share']:.0%} of the months with enough rows ({', '.join(stab['carry_months']) or 'none'})." if stab["share"] is not None else ": not enough rows per month."),
            "", "## Timing vs name-picking (each ticker's own average removed)", "", "| Engine | Overall skill | Within-ticker skill | 90% range | Mean per-ticker rank correlation |", "|---|---|---|---|---|"]
    out += [f"| {r['engine']} | {_f(r['overall_skill'])} | {_f(r['within_skill'])} | {_f(r['within_ci90'][0])} to {_f(r['within_ci90'][1])} | {_f(r['mean_ticker_corr'])} |" for r in within["table"]]
    out += ["", f"Within-ticker, {J} minus {C}: {_f(within['boost_minus_dumb'])} (lower end {_f(within['boost_minus_dumb_lo'])}). **{within['verdict']}.** "
            + {"TIMING": "It tells WHEN a name gets jumpy, not just WHICH names are jumpy.", "NAME-PICKING ONLY": "It mostly knows which names are jumpy; day-to-day timing adds nothing provable.",
               "UNDECIDED": "Not enough to call it timing."}[within["verdict"]],
            "The within-ticker averages are full-window means: a diagnostic of what the engine knows, never a prediction.", "", "Measurement only. Nothing is blended, gated or wired here."]
    return "\n".join(out)


def _gate(L: dict, require_enabled: bool):
    if require_enabled and not L.get("enabled"):
        raise PermissionError("league.enabled is false: flip it in crowd-data/config.local.yaml (measurement only, changes no live number)")


def run(table: pd.DataFrame, cfg: dict, require_enabled: bool = False, ckpt: "Ckpt | None" = None) -> dict:
    L = settings(cfg)
    _gate(L, require_enabled)
    preds = walk_forward(table, cfg, ckpt)
    if preds.empty:
        return {"task": "direction", "table": [], "alpha_each": None, "n_rows": 0, "preds": preds, "overlap": None, "window": None}
    res = score(preds, cfg)
    res["task"], res["n_rows"], res["preds"] = "direction", int(len(preds)), preds
    res["window"] = [str(preds["date"].min())[:10], str(preds["date"].max())[:10]]
    res["tickers"] = int(preds["ticker"].nunique())
    T = cfg["paper_desk"]["trader"]
    res["overlap"] = overlap(preds, [e for e in L["engines"] if e != "base_rate"], T["p_call"], T["p_put"])
    return res


def run_size(table: pd.DataFrame, cfg: dict, require_enabled: bool = False, ckpt: "Ckpt | None" = None) -> dict:
    L = settings(cfg)
    _gate(L, require_enabled)
    preds = walk_forward_size(table, cfg, ckpt)
    if preds.empty:
        return {"task": "size", "table": [], "alpha_each": None, "n_rows": 0, "preds": preds, "window": None}
    res = score(preds, cfg, kind="size")
    res["task"], res["n_rows"], res["preds"] = "size", int(len(preds)), preds
    res["window"] = [str(preds["date"].min())[:10], str(preds["date"].max())[:10]]
    res["tickers"] = int(preds["ticker"].nunique())
    res["big_share"] = float(preds["big"].mean())
    res["context_engines"] = list(L["size"].get("context_engines", []))
    return res


def run_trust(table: pd.DataFrame, dir_preds: pd.DataFrame, cfg: dict, require_enabled: bool = False) -> dict:
    L = settings(cfg)
    _gate(L, require_enabled)
    preds = walk_forward_trust(table, dir_preds, cfg)
    if preds.empty:
        return {"task": "trust", "table": [], "alpha_each": None, "n_rows": 0, "preds": preds, "window": None}
    res = score_trust(preds, cfg)
    res["task"], res["n_rows"], res["preds"] = "trust", int(len(preds)), preds
    res["window"] = [str(preds["date"].min())[:10], str(preds["date"].max())[:10]]
    res["tickers"] = int(preds["ticker"].nunique())
    res["lean"] = L["trust"]["lean"]
    res["warmup_rows_skipped"] = int(len(dir_preds) - len(preds))
    return res


def _f(x, d=3):
    return "n/a" if x is None or x != x else f"{x:+.{d}f}"


def _sniper_md(sn: dict | None, kind: str) -> list[str]:
    if not sn:
        return []
    out = ["", "## Sniper check (counted past cases, graded ONLY on the days it spoke)", ""]
    if sn["verdict"] == "NO CALLS":
        return out + ["The counted engine never spoke in this window, so there is nothing to grade. **NO CALLS**."]
    out.append(f"It spoke on {sn['coverage']:.1%} of days ({sn['n_active']} ticker-days). On those same days: counted skill vs the base rate "
               f"{_f(sn.get('skill_active'))} (lower end of the range {_f(sn.get('skill_active_lo'))}, alpha {sn['alpha_each']:.3f}). "
               f"Real rate on those days {sn['active_rate']:.0%}; counted said {sn['avg_p_counted']:.0%}, the base rate said {sn['avg_p_base']:.0%}.")
    if kind == "direction" and "lean_hit" in sn:
        out.append(f"Its up/down lean was right {sn['lean_hit']:.0%} of those days; always leaning the usual side was right {sn['base_lean_hit']:.0%}.")
    out.append(f"**Verdict: {sn['verdict']}.** " + {"SNIPER WINS": "Treat it as a rare-event trigger, not a general engine.",
               "NO EDGE ON ITS CALLS": "Even on its own calls it does no better than the base rate.", "UNDECIDED": "Too few calls to say."}.get(sn["verdict"], ""))
    return out


def _report_size(res: dict) -> str:
    out = ["# League table, question 2: SIZE (measurement only, changes no live number)", ""]
    if not res.get("table"):
        return "\n".join(out + ["No scored rows: nothing to rank."])
    out += [f"Window {res['window'][0]} to {res['window'][1]}, {res['tickers']} tickers, {res['n_rows']} scored ticker-days. Question: will the next 5 days be a BIG move "
            f"(bigger than the top share of past 5-day moves, cut set from past rows only) or quiet? {res['big_share']:.0%} of scored days were big.",
            "Bars: the plain base rate, and the **dumb volatility baseline** (recent realized volatility plus IV percentile: does today's calm or noise already predict tomorrow's?). An engine that only matches recent volatility adds nothing from our event work.", "",
            "| Rank | Engine | Verdict | Skill vs base rate | 90% range | Adds over the dumb volatility baseline? | AUC | Top-10% days: big share vs usual | Coverage | Calibration gap (ECE) |", "|---|---|---|---|---|---|---|---|---|---|"]
    ctx = set(res.get("context_engines", []))
    ranked = [r for r in res["table"] if r["engine"] not in ctx]
    row = lambda i, r: (f"| {i} | {r['engine']} | {r['verdict']} | {_f(r['brier_skill'])} | {_f(r['skill_ci90'][0])} to {_f(r['skill_ci90'][1])} | "
                        f"{ {True: 'yes', False: 'no', None: 'n/a'}[r['adds_over_bench']] } | "
                        f"{'n/a' if r['engine'] == 'base_rate' else format(r['auc'], '.3f')} | {r['top_hit_share']:.0%} vs {r['base_share']:.0%} | {r['coverage']:.0%} | {r['ece']:.3f} |")
    for i, r in enumerate(ranked, 1):
        out.append(row(i, r))
    if ctx:
        out += ["", "## Context only (explainer, not ranked, not carried forward)", "", "| | Engine | Verdict | Skill vs base rate | 90% range | Adds over the dumb volatility baseline? | AUC | Top-10% days: big share vs usual | Coverage | Calibration gap (ECE) |",
                "|---|---|---|---|---|---|---|---|---|---|"]
        out += [row("-", r) for r in res["table"] if r["engine"] in ctx]
    out += _sniper_md(res.get("sniper"), "size")
    out += ["", "Baselines: **recent volatility** = the table's recent-move column alone; **IV percentile** = our option store's IV percentile alone; **dumb volatility baseline** = both together. "
            "Calibration gap: 0 = when an engine says 30% it happens 30% of the time. Coverage = share of days an engine speaks (the counted engine abstains when a cell has too few past cases).",
            "The 20-day question is not scored: the day-cell table only carries the 5-day outcome (a 20-day label needs a table rebuild, listed under Later).",
            "", "Measurement only. Nothing is blended, gated or wired here."]
    return "\n".join(out)


def _report_trust(res: dict) -> str:
    out = ["# League table, question 3: TRUST (measurement only, changes no live number)", ""]
    if not res.get("table"):
        return "\n".join(out + ["No scored rows: nothing to rank (not enough earlier leans to learn from yet)."])
    out += [f"Window {res['window'][0]} to {res['window'][1]}, {res['n_rows']} scored leans ({res['warmup_rows_skipped']} early rows used only to warm up). Question: when is our own "
            f"'{res['lean']}' lean (up or down) believable? The trust model learns from earlier out-of-sample leans whose 5-day outcome was already over.",
            "Bar: the lean's own confidence (just how strong the lean is). Trust has to separate right leans from wrong ones better than that.", "",
            "| Rank | Engine | Verdict | AUC (right vs wrong) | 90% range | Beats own confidence? | Hit rate of top half by trust vs all |", "|---|---|---|---|---|---|---|"]
    for r in res["table"]:
        beats = {True: "yes", False: "no"}.get(r.get("beats_own_confidence"), "n/a")
        out.append(f"| {r['rank']} | {r['engine']} | {r['verdict']} | {r['auc']:.3f} | {r['auc_ci90'][0]:.3f} to {r['auc_ci90'][1]:.3f} | {beats} | {r['all_hit_rate'] + r['top_lift']:.1%} vs {r['all_hit_rate']:.1%} |")
    out += ["", "Measurement only. Nothing is blended, gated or wired here."]
    return "\n".join(out)


def report_md(res: dict) -> str:
    if res.get("task") == "size":
        return _report_size(res)
    if res.get("task") == "trust":
        return _report_trust(res)
    out = ["# League table (measurement only, changes no live number)", ""]
    if not res.get("table"):
        return "\n".join(out + ["No scored rows: nothing to rank."])
    out += [f"Window {res['window'][0]} to {res['window'][1]}, {res['tickers']} tickers, {res['n_rows']} scored ticker-days. Every engine guessed each day "
            "using only rows whose 5-day outcome was already over, then was graded on the real 5-day outcome (up or down).",
            f"The bar is the plain **base rate** (always guess the usual share of up days). Skill above 0 beats it. A pass needs the lower end of the "
            f"confidence range above 0 at alpha {res['alpha_each']:.4f} each (Bonferroni).", "",
            "| Rank | Engine | Verdict | Skill vs base rate | 90% range | AUC | Calls (hit rate) | Coverage | Calibration gap (ECE) |", "|---|---|---|---|---|---|---|---|---|"]
    for r in res["table"]:
        hr = "n/a" if r["call_hit_rate"] is None else f"{r['call_hit_rate']:.0%}"
        out.append(f"| {r['rank']} | {r['engine']} | {r['verdict']} | {_f(r['brier_skill'])} | {_f(r['skill_ci90'][0])} to {_f(r['skill_ci90'][1])} | "
                   f"{'n/a' if r['engine'] == 'base_rate' else format(r['auc'], '.3f')} | {r['calls']} ({hr}) | {r['coverage']:.0%} | {r['ece']:.3f} |")
    out += _sniper_md(res.get("sniper"), "direction")
    ov = res.get("overlap")
    if ov is not None and len(ov["corr"]) > 1:
        out += ["", "## Overlap (do engines just repeat each other?)", "", "Correlation of their P(up):", "", "```", ov["corr"].round(2).to_string(), "```"]
    out += ["", "Not replayable (no stored history): watchlist grade, face-card count, old Crowd Signal specialists. Nothing is blended, gated or wired here."]
    return "\n".join(out)
