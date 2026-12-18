"""BLIND-PREREG Amendment 3: size arms A-E on the frozen universe, a leak screen, hist-vs-exact parity, diagnostics. MEASUREMENT ONLY.
Arms are column subsets of the same table, the same booster, the same refits and embargo; only the feature list differs. Confirmatory window = 2025,
2026 is reported as 'seen'. Every list and number below lives in config `league.arms`; nothing is tuned after a result."""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import league as LG
from . import league_blind as LB


def settings(cfg: dict) -> dict:
    return cfg["league"]["arms"]


def _meta(cfg: dict) -> list[str]:
    return list(cfg["paper_desk"]["models"]["meta_columns"])


def numeric_features(table: pd.DataFrame, cfg: dict) -> list[str]:
    return LG.PM.feature_columns(table, cfg["paper_desk"]["models"])


def _dropped(cols: list[str], names: list[str], prefixes: list[str]) -> list[str]:
    return [c for c in cols if c not in set(names) and not any(c.startswith(p) for p in prefixes)]


def coverage_dropped(table: pd.DataFrame, cols: list[str], cfg: dict, start: str) -> list[str]:
    """Columns that carry no information anywhere in the table: all missing, or one single value. A column that is only blank in the early years
    (headlines before Dec 2025) stays: the booster holds an all-blank training column constant per refit, so it cannot leak and it is live in later refits.
    `*_missing` flags are never dropped."""
    S = settings(cfg)
    out = []
    for c in cols:
        if c.endswith("_missing"):
            continue
        s = table[c]
        if float(s.notna().mean()) < float(S["min_real_share"]) or s.dropna().nunique() <= 1:
            out.append(c)
    return out


def arm_columns(table: pd.DataFrame, cfg: dict) -> dict[str, list[str]]:
    """The five frozen column sets. A = every numeric non-meta column except hindsight and dead ones; B/C are the named short lists; D drops news/reader columns
    and their interactions; E drops the full-history cellx columns."""
    S = settings(cfg)
    start = cfg["league"]["blind"]["start"]
    allc = numeric_features(table, cfg)
    base = _dropped(allc, S["hindsight_cols"], S["hindsight_prefixes"])
    dead = coverage_dropped(table, base, cfg, start)
    A = sorted(c for c in base if c not in set(dead))
    need = set(cfg["league"]["size"]["iv_columns"]) | {cfg["league"]["size"]["vol_column"]}
    B = sorted((set(S["vol_only"]) & set(A)) | (need & set(A)))
    C = sorted(set(B) | (set(S["calendar"]) & set(A)))
    D = sorted(c for c in _dropped(A, S["news_cols"], S["news_prefixes"]))
    E = sorted(c for c in A if c not in set(S["cellx_cols"]))
    return {"A": A, "B": B, "C": C, "D": D, "E": E, "_dead": dead, "_hindsight": sorted(set(allc) - set(base)), "_unlisted_in_B": sorted(set(S["vol_only"]) - set(A))}


def list_hash(cols: dict) -> str:
    return hashlib.sha256(json.dumps({k: cols[k] for k in "ABCDE"}, sort_keys=True).encode()).hexdigest()[:16]


def leak_screen(table: pd.DataFrame, cols: list[str], cfg: dict) -> dict:
    """A feature that reproduces the future outcome by itself must fail. Two checks per column on rows with a known label: the single-column AUC for 'big'
    (|y| above its median) must stay under the cap, and the column must not be a near copy of |y| or y (rank correlation under the cap)."""
    S = settings(cfg)
    label = cfg["league"]["label"]
    t = table[table[label].notna()]
    y = t[label].to_numpy(dtype="float64")
    big = (np.abs(y) > np.median(np.abs(y))).astype(float)
    bad = []
    for c in cols:
        x = pd.to_numeric(t[c], errors="coerce")
        ok = x.notna().to_numpy()
        if ok.sum() < 200 or x[ok].nunique() < 3:
            continue
        auc = LG._auc(x[ok].to_numpy(dtype="float64"), big[ok])
        auc = max(auc, 1 - auc)
        r = max(abs(float(pd.Series(x[ok].to_numpy()).corr(pd.Series(np.abs(y[ok])), method="spearman"))), abs(float(pd.Series(x[ok].to_numpy()).corr(pd.Series(y[ok]), method="spearman"))))
        if auc >= float(S["max_single_auc"]) or r >= float(S["max_copy_corr"]):
            bad.append({"column": c, "single_auc": round(auc, 3), "copy_corr": round(r, 3)})
    return {"failed": bad, "passed": not bad, "checked": len(cols)}


def narrowed(table: pd.DataFrame, cols: list[str], cfg: dict) -> pd.DataFrame:
    keep = [c for c in _meta(cfg) if c in table.columns] + [cfg["league"]["label"]] + list(cols)
    return table[list(dict.fromkeys(keep))].copy()


def arm_cfg(cfg: dict) -> dict:
    """The blind league config with the size table cut down to the engines the arms need (same booster, same refits, same embargo)."""
    c = LB.blind_cfg(cfg)
    c["league"]["size"]["engines"] = list(settings(cfg)["engines"])
    c["league"]["boost_impl"] = "hist"
    return c


def run_arm(table: pd.DataFrame, cfg: dict, name: str, cols: list[str], root: Path | None) -> dict:
    c = arm_cfg(cfg)
    t = narrowed(table, cols, cfg)
    key = LB.table_key(t, c)
    ck = LG.Ckpt(Path(root) / settings(cfg)["out_dir"] / f"arm_{name}", key) if root is not None else None
    preds = LG.walk_forward_size(t, c, ck)
    return {"preds": preds, "loaded": getattr(ck, "loaded", 0), "fitted": getattr(ck, "fitted", 0)}


def _blocks(dates: pd.Series, reps: int, seed: int, weeks: int) -> list[np.ndarray]:
    wk = dates.dt.to_period("W").astype(str).to_numpy()
    uw = np.unique(wk)
    groups = [np.where(np.isin(wk, uw[i:i + weeks]))[0] for i in range(0, len(uw), weeks)]
    rng = np.random.default_rng(seed)
    return [np.concatenate([groups[i] for i in rng.integers(0, len(groups), len(groups))]) for _ in range(reps)] if groups else []


def paired(pa: pd.DataFrame, pb: pd.DataFrame, cfg: dict, alpha_each: float, weeks: int = 1, col: str = "p_boost") -> dict:
    """Does arm A beat arm B on Brier? Skill difference = (SE_B - SE_A).sum() / SE_base.sum(), weekly-block bootstrap of the paired loss, lower bound at alpha_each."""
    m = pa.merge(pb[["ticker", "date", col]], on=["ticker", "date"], suffixes=("_a", "_b"))
    if m.empty:
        return {"n": 0}
    up = m["big"].to_numpy(dtype=float)
    sa, sb = (m[f"{col}_a"].to_numpy() - up) ** 2, (m[f"{col}_b"].to_numpy() - up) ** 2
    sbase = (m["p_base_rate"].to_numpy() - up) ** 2
    L = cfg["league"]["bootstrap"]
    draws = _blocks(pd.to_datetime(m["date"]), int(L["reps"]), int(L["seed"]), weeks)
    diff = (sb.sum() - sa.sum()) / sbase.sum()
    bs = np.array([(sb[i].sum() - sa[i].sum()) / sbase[i].sum() for i in draws]) if draws else np.array([np.nan])
    nweeks = int(pd.to_datetime(m["date"]).dt.to_period("W").nunique())
    return {"n": int(len(m)), "weeks": nweeks, "block_weeks": weeks, "skill_gain": float(diff), "lo": float(np.nanquantile(bs, alpha_each)), "ci90": [float(np.nanquantile(bs, .05)), float(np.nanquantile(bs, .95))],
            "a_beats_b": bool(np.nanquantile(bs, alpha_each) > 0)}


def murphy(p: np.ndarray, o: np.ndarray, bins: int = 10) -> dict:
    """Brier = reliability - resolution + uncertainty (binned)."""
    base = o.mean()
    idx = np.minimum((p * bins).astype(int), bins - 1)
    rel = res = 0.0
    for b in range(bins):
        m = idx == b
        if m.any():
            pk, ok = p[m].mean(), o[m].mean()
            rel += m.mean() * (pk - ok) ** 2
            res += m.mean() * (ok - base) ** 2
    return {"brier": float(((p - o) ** 2).mean()), "reliability": float(rel), "resolution": float(res), "uncertainty": float(base * (1 - base))}


def diagnostics(preds: pd.DataFrame, table: pd.DataFrame, cfg: dict, col: str = "p_boost") -> dict:
    """Report only, no pass or fail (prereg 2c). Within-date AUC, skill vs the same-date realized big share, ex-earnings and constant-universe slices,
    half-year big share, Murphy decomposition, one row per ticker-day check against the trading calendar."""
    S = settings(cfg)
    d = preds.copy()
    d["date"] = pd.to_datetime(d["date"])
    d["half"] = d["date"].dt.year.astype(str) + "H" + ((d["date"].dt.month > 6) + 1).astype(str)
    out = {"big_share_by_half": {k: round(float(v), 3) for k, v in d.groupby("half")["big"].mean().items()}}
    aucs = []
    for _, g in d.groupby("date"):
        if g["big"].nunique() == 2 and len(g) >= 8:
            aucs.append(LG._auc(g[col].to_numpy(), g["big"].to_numpy()))
    out["within_date_auc"] = {"mean": float(np.mean(aucs)) if aucs else None, "dates": len(aucs)}
    share = d.groupby("date")["big"].transform("mean")
    se_m, se_s = ((d[col] - d["big"]) ** 2).sum(), ((share - d["big"]) ** 2).sum()
    out["skill_vs_same_date_big_share"] = float(1 - se_m / se_s) if se_s > 0 else None
    out["murphy"] = murphy(d[col].to_numpy(), d["big"].to_numpy())
    tcols = ["ticker", "date"] + [c for c in (S["earn_column"],) if c in table]
    tt = table[tcols].assign(date=pd.to_datetime(table["date"]))
    j = d.merge(tt, on=["ticker", "date"], how="left")
    h = int(cfg["league"]["horizon"])
    if S["earn_column"] in j:
        ex = j[(j[S["earn_column"]].isna()) | (j[S["earn_column"]] > h)]
        out["ex_earnings"] = {"n": int(len(ex)), "skill_vs_base": _skill(ex, col)}
    first = pd.to_datetime(table.groupby("ticker")["date"].min())
    const = [t for t, v in first.items() if v < pd.Timestamp(S["constant_universe_before"])]
    out["constant_universe"] = {"names": len(const), "n": int(d["ticker"].isin(const).sum()), "skill_vs_base": _skill(d[d["ticker"].isin(const)], col)}
    dup = int(table.duplicated(["ticker", "date"]).sum())
    sess = pd.to_datetime(table["date"]).drop_duplicates()
    gaps = 0
    for t, g in table.groupby("ticker"):
        dts = pd.to_datetime(g["date"])
        want = sess[(sess >= dts.min()) & (sess <= dts.max())]
        gaps += int(len(want) - dts.nunique())
    out["stock_day_check"] = {"duplicate_rows": dup, "gaps_vs_trading_calendar": gaps}
    return out


def _skill(d: pd.DataFrame, col: str) -> float | None:
    if d.empty:
        return None
    b = ((d["p_base_rate"] - d["big"]) ** 2).sum()
    return float(1 - ((d[col] - d["big"]) ** 2).sum() / b) if b > 0 else None


def parity(table: pd.DataFrame, cfg: dict, n_sections: int | None = None, cols: list[str] | None = None) -> dict:
    """D1: does the histogram booster match the exact one? On n sampled refit sections (evenly spread over the window) fit both on the SAME training rows,
    compare predictions on that section's rows: correlation per section and the Brier difference pooled."""
    S = settings(cfg)["parity"]
    n = int(n_sections or S["sections"])
    if cols is not None:                                   # the same column set as the verdict run (arm A), not every numeric column of the table
        table = narrowed(table, cols, cfg)
    c = LB.blind_cfg(cfg)
    L = c["league"]
    df, known, test, test_sessions, feats, specs = LG._setup(table, c)
    refit, h = int(L["refit_every"]), int(L["horizon"])
    blocks = [test_sessions[b:b + refit] for b in range(0, len(test_sessions), refit)]
    pick = np.unique(np.linspace(0, len(blocks) - 1, n).round().astype(int))
    sz = L["size"]
    exact = {**specs["boost"], "impl": S["exact_impl"]} if "boost" in specs else None
    hist = {**specs["boost"], "impl": "hist"}
    rows = []
    for k in pick:
        block = blocks[k]
        train = known[known["_i"] <= block[0] - h].copy()
        if len(train) < int(L["min_train_rows"]):
            continue
        r = test[test["_i"].isin(block)].copy()
        thr = float(train[L["label"]].abs().quantile(sz["quantile"]))
        train["_sz"] = train[L["label"]].abs() - thr
        o = (r[L["label"]].abs() > thr).astype(float).to_numpy()
        pe = LG.PM.fit_one(exact, train, feats, "_sz", fingerprint=False).predict(r)
        ph = LG.PM.fit_one(hist, train, feats, "_sz", fingerprint=False).predict(r)
        rows.append({"section": int(k), "n": int(len(r)), "corr": float(np.corrcoef(pe, ph)[0, 1]) if np.std(pe) > 0 and np.std(ph) > 0 else float("nan"),
                     "brier_exact": float(((pe - o) ** 2).mean()), "brier_hist": float(((ph - o) ** 2).mean())})
    if not rows:
        return {"sections": 0, "pass": False}
    d = pd.DataFrame(rows)
    w = d["n"] / d["n"].sum()
    bd = float(((d["brier_hist"] - d["brier_exact"]) * w).sum())
    cm = float(np.nanmean(d["corr"]))
    return {"sections": int(len(d)), "columns": len(cols) if cols is not None else None, "mean_corr": cm, "min_corr": float(np.nanmin(d["corr"])), "brier_diff_hist_minus_exact": bd,
            "pass": bool(cm >= float(S["min_corr"]) and abs(bd) <= float(S["max_brier_diff"])), "table": rows}


def run(table: pd.DataFrame, cfg: dict, root: Path | None = None) -> dict:
    S = settings(cfg)
    table = LB.restrict_universe(table, cfg, cfg["league"]["blind"]["start"])[0] if cfg["league"].get("universe_ai") else table
    table = LB.mask_missing(table)
    cols = arm_columns(table, cfg)
    frozen = S.get("frozen_hash")
    got = list_hash(cols)
    if frozen and frozen != got:
        raise RuntimeError(f"the arm column lists changed since they were frozen ({frozen} vs {got}): a changed list is a new dated trial, not a rerun")
    if not frozen:
        raise RuntimeError(f"arm lists are not frozen yet: write frozen_hash: {got} into config league.arms (commit it with the prereg) before any verdict run")
    leak = leak_screen(table, cols["A"], cfg)
    if not leak["passed"]:
        raise RuntimeError(f"leak screen failed: {leak['failed']}")
    arms = {k: run_arm(table, cfg, k, cols[k], root) for k in "ABCDE"}
    end = pd.Timestamp(S["confirmatory_end"])
    out = {"columns": cols, "hash": got, "leak": leak, "tests": {}, "seen": {}, "diag": {}}
    pairs = [("A", "B"), ("A", "C"), ("A", "D"), ("A", "E")]
    alpha_each = float(cfg["league"]["alpha"]) / len(pairs)
    for scope, sel in (("confirmatory_2025", lambda p: p[pd.to_datetime(p["date"]) <= end]), ("seen_2026", lambda p: p[pd.to_datetime(p["date"]) > end])):
        res = {}
        for a, b in pairs:
            res[f"{a}_vs_{b}"] = {f"block{w}w": paired(sel(arms[a]["preds"]), sel(arms[b]["preds"]), arm_cfg(cfg), alpha_each, w) for w in S["block_weeks"]}
        out["tests" if scope.startswith("conf") else "seen"] = res
        out["diag"][scope] = diagnostics(sel(arms["A"]["preds"]), table, cfg)
    scored = S.get("scored")
    if scored and scored != "A":                                   # emci 2026-12-18: the scored model drops the full-history cellx columns (arm E); its own pass rule is the same as A's (beats B and C)
        for scope, sel in (("tests", lambda p: p[pd.to_datetime(p["date"]) <= end]), ("seen", lambda p: p[pd.to_datetime(p["date"]) > end])):
            for b in ("B", "C"):
                out[scope][f"{scored}_vs_{b}"] = {f"block{w}w": paired(sel(arms[scored]["preds"]), sel(arms[b]["preds"]), arm_cfg(cfg), alpha_each, w) for w in S["block_weeks"]}
    t = out["tests"]
    big = lambda k: bool(t[k]["block1w"].get("a_beats_b"))
    out["verdict"] = {"size_adds_value": big("A_vs_B") and big("A_vs_C"), "size_adds_value_without_cellx": big("A_vs_B") and big("A_vs_C") and bool(paired(arms["E"]["preds"][pd.to_datetime(arms["E"]["preds"]["date"]) <= end], arms["B"]["preds"][pd.to_datetime(arms["B"]["preds"]["date"]) <= end], arm_cfg(cfg), alpha_each)["a_beats_b"]),
                      "news_adds_value": big("A_vs_D"), "cellx_adds_value": big("A_vs_E")}
    if scored and scored != "A":
        out["verdict"]["scored_model_adds_value"] = big(f"{scored}_vs_B") and big(f"{scored}_vs_C")
        out["verdict"]["scored_arm"] = scored
    out["sections"] = {k: {"loaded": v["loaded"], "fitted": v["fitted"]} for k, v in arms.items()}
    out["preds"] = {k: v["preds"] for k, v in arms.items()}
    out["md"] = report_md(out, cfg)
    return out


def report_md(r: dict, cfg: dict) -> str:
    S = settings(cfg)
    f = lambda x: "n/a" if x is None or x != x else f"{x:+.4f}"
    o = [f"# Size arms A-E (BLIND-PREREG Amendment 3). Measurement only. Lists frozen as {r['hash']}", "",
         "Confirmatory window = 2025; 2026 is 'seen' (read on Dec 14) and descriptive. Gain = paired Brier skill gain of A over the other arm; lower = Bonferroni bound of a weekly block bootstrap.", ""]
    for k in "ABCDE":
        o.append(f"- Arm {k}: {len(r['columns'][k])} columns")
    o += ["", f"Dead columns dropped (almost no real value before the window): {', '.join(r['columns']['_dead']) or 'none'}",
          f"Hindsight columns dropped: {', '.join(r['columns']['_hindsight']) or 'none'}", f"Leak screen: {r['leak']['checked']} columns checked, failed: {r['leak']['failed'] or 'none'}", ""]
    for title, key in (("Confirmatory 2025", "tests"), ("Seen 2026 (descriptive)", "seen")):
        o += [f"## {title}", "", "| comparison | block | n | weeks | gain | lower bound | 90% CI | A beats |", "|---|---|---|---|---|---|---|---|"]
        for cmp_, blocks in r[key].items():
            for bk, v in blocks.items():
                if not v.get("n"):
                    o.append(f"| {cmp_} | {bk} | 0 | | | | | |")
                    continue
                o.append(f"| {cmp_} | {bk} | {v['n']} | {v['weeks']} | {f(v['skill_gain'])} | {f(v['lo'])} | {f(v['ci90'][0])} to {f(v['ci90'][1])} | {'YES' if v['a_beats_b'] else 'no'} |")
        o.append("")
    v = r["verdict"]
    o += ["## Verdict on 2025 (pass rules from the prereg)", "", f"- Size adds value (A beats B and C): **{'YES' if v['size_adds_value'] else 'NO'}**",
          f"- ... and still holds without the full-history cellx columns (E beats B): **{'YES' if v['size_adds_value_without_cellx'] else 'NO'}**",
          f"- News adds value (A beats D): **{'YES' if v['news_adds_value'] else 'NO'}** (headlines exist only from Dec 2025, so 2025 is mostly blank for them: expect NO; judged again on 2026 as exploratory)",
          f"- cellx columns add value (A beats E): {'YES' if v['cellx_adds_value'] else 'NO'}",
          (f"- **Scored model = arm {v['scored_arm']}** (no full-history cellx columns): beats B and C: **{'YES' if v['scored_model_adds_value'] else 'NO'}**" if "scored_arm" in v else ""), "", "## Diagnostics (report only)", ""]
    for scope, d in r["diag"].items():
        o += [f"### {scope}", "", f"- within-date AUC: {d['within_date_auc']}", f"- skill vs the same-date realized big share: {f(d['skill_vs_same_date_big_share'])}",
              f"- Murphy: {d['murphy']}", f"- ex-earnings: {d.get('ex_earnings')}", f"- constant universe (listed before {S['constant_universe_before']}): {d['constant_universe']}",
              f"- big share by half-year: {d['big_share_by_half']}", f"- stock-day check: {d['stock_day_check']}", ""]
    o += ["GAP: SMH-adjusted label is not in the table (label is market-adjusted); not computed.", f"Sections loaded from disk vs fitted now: {r['sections']}"]
    return "\n".join(o)


def parity_md(p: dict) -> str:
    if not p.get("sections"):
        return "Parity: no sections scored."
    o = [f"# Histogram vs exact booster (D1), {p['sections']} sampled sections, {p.get('columns') or 'all'} columns", "", f"- mean prediction correlation {p['mean_corr']:.4f} (min {p['min_corr']:.4f})",
         f"- pooled Brier difference hist minus exact {p['brier_diff_hist_minus_exact']:+.5f}", f"- PASS: {'YES' if p['pass'] else 'NO'}", "", "| section | n | corr | Brier exact | Brier hist |", "|---|---|---|---|---|"]
    o += [f"| {r['section']} | {r['n']} | {r['corr']:.4f} | {r['brier_exact']:.4f} | {r['brier_hist']:.4f} |" for r in p["table"]]
    return "\n".join(o)
