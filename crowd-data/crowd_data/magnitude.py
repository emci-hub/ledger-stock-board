"""Magnitude layer (emci 2026-12-11; rules frozen in config `driver_lab.magnitude` and docs/plans/driver-lab/MAGNITUDE-PREREG.md first).
Direction + size spread of an event, conditioned on company group (layer, size, pre-event volatility). Counted, descriptive, no AI, paper only."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from .case_paths import layer_of
from .event_objects import wilson


def settings(cfg: dict) -> dict:
    return cfg["driver_lab"]["magnitude"]


# ---- company size from SEC cover-page share counts -------------------------------------------------------------------------------
def shares_path(root: Path, t: str) -> Path:
    return root / "store" / "shares" / f"{t}.json"


def fetch_shares(root: Path, tickers: list[str], ciks: dict, get_json, base: str) -> tuple[int, list[str]]:
    """One small companyconcept file per ticker (resumable: cached files are skipped). Returns (fetched, missing)."""
    (root / "store" / "shares").mkdir(parents=True, exist_ok=True)
    got, miss = 0, []
    for t in tickers:
        p = shares_path(root, t)
        if p.exists():
            continue
        cik = ciks.get(t.upper())
        if cik is None:
            miss.append(f"{t}: no CIK")
            continue
        j = get_json(f"{base}/api/xbrl/companyconcept/CIK{int(cik):010d}/dei/EntityCommonStockSharesOutstanding.json")
        if not j:
            miss.append(f"{t}: no share-count concept")
            p.write_text(json.dumps({"ticker": t, "facts": []}))
            continue
        facts = [{"end": f.get("end"), "filed": f.get("filed"), "val": f.get("val")} for u in (j.get("units") or {}).values() for f in u if f.get("val")]
        p.write_text(json.dumps({"ticker": t, "facts": facts}))
        got += 1
    return got, miss


def shares_at(root: Path, t: str, day) -> float | None:
    """Latest share count FILED on or before the day (point in time). Several classes in one filing: the sum of the same 'end'."""
    p = shares_path(root, t)
    if not p.exists():
        return None
    f = pd.DataFrame(json.loads(p.read_text()).get("facts") or [])
    if f.empty:
        return None
    f["filed"] = pd.to_datetime(f["filed"], errors="coerce")
    f = f[f["filed"] <= pd.Timestamp(day)]
    if f.empty:
        return None
    last = f.sort_values(["filed", "end"]).iloc[-1]
    same = f[(f["filed"] == last["filed"]) & (f["end"] == last["end"])]
    return float(same["val"].astype(float).sum())


def shares_series(root: Path, t: str, dates) -> pd.Series:
    """Point-in-time cover-page share count for each date (latest fact FILED on or before it); NaN before the first filing or without a file."""
    p = shares_path(root, t)
    idx = pd.DatetimeIndex(dates)
    if not p.exists():
        return pd.Series(np.nan, index=idx)
    f = pd.DataFrame(json.loads(p.read_text()).get("facts") or [])
    if f.empty:
        return pd.Series(np.nan, index=idx)
    f["filed"] = pd.to_datetime(f["filed"], errors="coerce")
    f["val"] = f["val"].astype(float)
    g = f.dropna(subset=["filed"]).groupby(["filed", "end"], as_index=False)["val"].sum().sort_values(["filed", "end"]).drop_duplicates("filed", keep="last")
    m = pd.merge_asof(pd.DataFrame({"date": idx}), g[["filed", "val"]], left_on="date", right_on="filed", direction="backward")
    return pd.Series(m["val"].to_numpy(), index=idx)


# ---- per-event features ---------------------------------------------------------------------------------------------------------
def beta_to(abn_stock: np.ndarray, smh: np.ndarray, i: int, days: int, min_days: int) -> float:
    a, b = abn_stock[max(0, i - days):i], smh[max(0, i - days):i]
    m = np.isfinite(a) & np.isfinite(b)
    if m.sum() < min_days or np.var(b[m]) == 0:
        return np.nan
    return float(np.cov(a[m], b[m])[0, 1] / np.var(b[m], ddof=1))


def features(paths: pd.DataFrame, frames: dict, smh: pd.Series | None, root: Path, cfg: dict) -> pd.DataFrame:
    S = settings(cfg)
    out = []
    founder = set(S["key_person"]["founder_led"])
    for r in paths.itertuples(index=False):
        if r.ticker not in frames:
            continue
        day, _ = frames[r.ticker]
        i = int(r.i)
        abn = day["abn"].to_numpy(dtype="float64")
        w = abn[max(0, i - S["prevol_days"]):i]
        pre_vol = float(np.nanstd(w)) if np.isfinite(w).sum() >= 10 else np.nan
        m = abn[max(0, i - S["momentum_days"]):i]
        mom = float(np.nansum(m)) if np.isfinite(m).sum() >= 10 else np.nan
        sm = day["date"].map(smh).to_numpy(dtype="float64") if smh is not None else np.full(len(day), np.nan)
        beta = beta_to(day["ret"].to_numpy(dtype="float64"), sm, i, S["beta_days"], 60)
        sh = shares_at(root, r.ticker, r.day0)
        px = float(day["adj_close"].iloc[i - 1]) if i >= 1 else np.nan
        # adj_close is split/dividend adjusted; shares are as filed. Market cap is therefore an approximation, labelled YELLOW on the map.
        cap = sh * px / 1e9 if sh and np.isfinite(px) else np.nan
        out.append({"accession": r.accession, "pre_vol20": pre_vol, "momentum20": mom, "beta_smh": beta, "mcap_usd_b": cap,
                    "founder_led": r.ticker in founder})
    f = pd.DataFrame(out)
    return paths.merge(f, on="accession", how="left") if len(f) else paths.assign(pre_vol20=np.nan, momentum20=np.nan, beta_smh=np.nan, mcap_usd_b=np.nan, founder_led=False)


def add_buckets(df: pd.DataFrame, cfg: dict) -> tuple[pd.DataFrame, list[float]]:
    S = settings(cfg)
    cuts = S["size_buckets_usd_b"]
    tr = df[(df["day0"] <= pd.Timestamp(S["train_end"])) & df["pre_vol20"].notna()]
    q = [float(tr["pre_vol20"].quantile(1 / 3)), float(tr["pre_vol20"].quantile(2 / 3))] if len(tr) >= 30 else [np.nan, np.nan]
    d = df.copy()
    d["size"] = np.where(d["mcap_usd_b"].isna(), "unknown", np.where(d["mcap_usd_b"] < cuts[0], "small", np.where(d["mcap_usd_b"] < cuts[1], "mid", "large")))
    d["prevol"] = np.where(d["pre_vol20"].isna() | np.isnan(q[0]), "unknown", np.where(d["pre_vol20"] <= q[0], "low", np.where(d["pre_vol20"] <= q[1], "mid", "high")))
    return d, q


def _side(df: pd.DataFrame, tiers: list[str]) -> pd.DataFrame:
    return df[df["tier"].isin(tiers)]


def _group_median(train: pd.DataFrame, row, order: list[list[str]], col: str, min_group: int):
    """Most specific group (per frozen order) with >= min_group train events; unknown buckets never form a group."""
    for keys in order:
        if any(row[k] == "unknown" for k in keys):
            continue
        g = train
        for k in keys:
            g = g[g[k] == row[k]]
        if len(g) >= min_group:
            return float(g[col].median()), "/".join(keys) or "whole side", len(g)
    return float(train[col].median()) if len(train) else np.nan, "whole side", len(train)


def iqr(x) -> float:
    x = np.asarray([v for v in x if v is not None and np.isfinite(v)], dtype=float)
    return float(np.percentile(x, 75) - np.percentile(x, 25)) if len(x) >= 4 else np.nan


def conditioning_test(feat: pd.DataFrame, cfg: dict) -> dict:
    """Train/test: does conditioning on layer x size x pre-vol shrink the spread of the day-5 move? Frozen gate in config."""
    S = settings(cfg)
    col = S["outcome"]
    d, cuts = add_buckets(feat[(feat["era"] == "ai_race") & feat[col].notna()], cfg)
    res = {"prevol_cuts_pct": cuts, "sides": {}}
    for side, tiers in S["sides"].items():
        e = _side(d, tiers)
        train = e[e["day0"] <= pd.Timestamp(S["train_end"])]
        test = e[e["day0"] >= pd.Timestamp(S["test_start"])]
        row = {"n_train": int(len(train)), "n_test": int(len(test))}
        if len(test) < 5 or len(train) < S["min_group"]:
            res["sides"][side] = {**row, "rating": "red", "why": "too few events"}
            continue
        resid, hit, used = [], [], {}
        for r in test.itertuples():
            m, lvl, k = _group_median(train, r._asdict(), S["group_order"], col, S["min_group"])
            resid.append(getattr(r, col) - m)
            hit.append(np.sign(m) == np.sign(getattr(r, col)))
            used[lvl] = used.get(lvl, 0) + 1
        raw, after = iqr(test[col]), iqr(resid)
        ratio = after / raw if raw and np.isfinite(raw) and raw > 0 else np.nan
        lo, hi = wilson(int(np.sum(hit)), len(hit))
        if not np.isfinite(ratio):
            rt, why = "red", "IQR not computable"
        elif len(test) < S["min_test_n"]:
            rt, why = "yellow", f"only {len(test)} test events (need {S['min_test_n']}); ratio {ratio:.2f}"
        elif ratio <= S["gate"]["green_iqr_ratio"]:
            rt, why = "green", f"residual spread {ratio:.0%} of the raw spread"
        elif ratio <= S["gate"]["yellow_iqr_ratio"]:
            rt, why = "yellow", f"residual spread {ratio:.0%} of the raw spread"
        else:
            rt, why = "red", f"residual spread {ratio:.0%} of the raw spread: conditioning does not help"
        res["sides"][side] = {**row, "iqr_raw": round(raw, 2), "iqr_after": round(after, 2), "ratio": None if not np.isfinite(ratio) else round(ratio, 3),
                              "direction_hit": round(float(np.mean(hit)), 3), "direction_band": [round(lo, 3), round(hi, 3)], "levels_used": used,
                              "rating": rt, "why": why}
    return res


def group_table(feat: pd.DataFrame, cfg: dict) -> list[dict]:
    """Per side x layer x size x pre-vol: how many events, share up, quartiles of day 5 and day 20 (train + test together, AI-race era)."""
    S = settings(cfg)
    d, _ = add_buckets(feat[(feat["era"] == "ai_race")], cfg)
    rows = []
    for side, tiers in S["sides"].items():
        e = _side(d, tiers)
        for (layer, size), g in e.groupby(["layer", "size"]):
            n = len(g)
            q = lambda c, p: None if g[c].dropna().empty else round(float(np.percentile(g[c].dropna(), p)), 2)
            up = int((g["day5_pct"] > 0).sum())
            lo, hi = wilson(up, n) if n else (np.nan, np.nan)
            rows.append({"side": side, "layer": layer, "size": size, "n": n, "p_up": round(up / n, 3) if n else None, "band": [round(lo, 3), round(hi, 3)],
                         "day5_p25": q("day5_pct", 25), "day5_p50": q("day5_pct", 50), "day5_p75": q("day5_pct", 75), "day20_p50": q("day20_pct", 50),
                         "founder_led_share": round(float(g["founder_led"].mean()), 2), "note": None if n >= 30 else f"thin (n={n})"})
    return sorted(rows, key=lambda r: (r["side"], -r["n"]))


def weighted_quantile(values: np.ndarray, weights: np.ndarray, q: float) -> float:
    o = np.argsort(values)
    v, w = values[o], weights[o]
    c = (np.cumsum(w) - 0.5 * w) / w.sum()
    return float(np.interp(q / 100, c, v))


def related_cone(paths: pd.DataFrame, feat: pd.DataFrame, ev: dict, wide_abn: pd.DataFrame, cfg: dict, edge_pairs: dict | None = None) -> dict | None:
    """Like the plain cone (same pool, tier, era, other companies, 20-day path closed) but each case weighted by how related its company is:
    same layer 1.0; other layer but correlated >= 0.6 over 120 sessions before this event 0.6; else 0.25 (all frozen)."""
    from .case_paths import settings as CPS
    S, C = settings(cfg)["related"], CPS(cfg)
    d = paths[(paths["pool"] == ev["pool"]) & (paths["tier"] == ev["tier"]) & (paths["era"] == ev["era"]) & (paths["ticker"] != ev["ticker"])
              & (paths["day0"] + pd.Timedelta(days=int(C["post_days"] * 1.5) + 2) < pd.Timestamp(ev["day0"]))]
    if len(d) < C["cone_min_cases"]:
        return None
    end = pd.Timestamp(ev["day0"])
    win = wide_abn[(wide_abn.index < end)].tail(S["corr_days"])
    my = win.get(ev["ticker"])
    my_layer = layer_of(ev["ticker"], cfg)
    w, cors = [], []
    for r in d.itertuples():
        c = np.nan
        if my is not None and r.ticker in win.columns:
            pair = pd.concat([my, win[r.ticker]], axis=1).dropna()
            if len(pair) >= S["min_corr_days"]:
                c = float(pair.corr().iloc[0, 1])
        cors.append(c)
        wt = S["w_same_layer"] if layer_of(r.ticker, cfg) == my_layer and my_layer != "unavailable" else (S["w_linked"] if np.isfinite(c) and c >= S["linked_corr"] else S["w_other"])
        if edge_pairs and tuple(sorted((ev["ticker"], r.ticker))) in edge_pairs:       # a verified / SEC graph edge between the two companies
            wt = max(wt, S["w_graph"])
        w.append(wt)
    w = np.array(w)
    m = np.vstack([np.array(p[C["pre_days"]:]) for p in d["path"]])
    n_eff = float(w.sum() ** 2 / (w ** 2).sum())
    return {"n": int(len(d)), "n_effective": round(n_eff, 1), "share_same_layer": round(float((w == S["w_same_layer"]).mean()), 2),
            "share_linked": round(float((w == S["w_linked"]).mean()), 2), "share_graph_edge": round(float((w == S["w_graph"]).mean()), 2),
            "bands": {f"p{q}": [round(weighted_quantile(m[:, k], w, q), 2) for k in range(m.shape[1])] for q in C["cone_percentiles"]},
            "thin": bool(n_eff < C["cone_thin_below"]), "note": "weighted by relatedness (same layer 1.0, graph edge 0.9, correlated 0.6, other 0.25)",
            "cases": [{"ticker": c.ticker, "day0": str(c.day0.date()), "weight": round(float(wi), 2), "day5_pct": c.day5_pct, "day20_pct": c.day20_pct}
                      for c, wi in sorted(zip(d.itertuples(), w), key=lambda z: -z[1] * 1e6 + (-z[0].day0.value / 1e18))[:8]]}


def wide_abn_frame(frames: dict) -> pd.DataFrame:
    return pd.DataFrame({t: pd.Series(d["abn"].to_numpy(dtype="float64"), index=pd.to_datetime(d["date"])) for t, (d, _b) in frames.items()})


def capture_table(objs: pd.DataFrame, frames: dict, wide: pd.DataFrame, cfg: dict) -> dict:
    """Spillover capture per linked name: when ticker A has a Day 0 with |x| >= min, how much of that x-normal move did each linked name show the same day?
    Linked = correlation >= linked_corr over the 120 sessions before the event. Median per pair, only pairs with >= min_events events."""
    S = settings(cfg)
    R, P = S["related"], S["spillover"]
    bases = {t: b for t, (d, b) in frames.items()}
    rows = {}
    for t, g in objs[(objs["era"] == "ai_race") & objs["x0"].notna()].groupby("ticker"):
        g = g[g["x0"].abs() >= P["min_abs_x0"]]
        if g.empty or t not in wide.columns:
            continue
        pairs: dict[str, list[float]] = {}
        for r in g.itertuples():
            day0 = pd.Timestamp(r.day0)
            if day0 not in wide.index:
                continue
            win = wide[wide.index < day0].tail(R["corr_days"])
            if win[t].notna().sum() < R["min_corr_days"]:
                continue
            c = win.corr()[t].drop(t, errors="ignore")
            for o in c[c >= R["linked_corr"]].index:
                bo = bases.get(o)
                if not bo or not np.isfinite(bo) or bo <= 0 or not np.isfinite(wide.at[day0, o]):
                    continue
                pairs.setdefault(o, []).append(float(wide.at[day0, o] / bo) / float(r.x0))
        top = sorted(((o, float(np.median(v)), len(v)) for o, v in pairs.items() if len(v) >= P["min_events"]), key=lambda z: -z[2])[:P["top_links"]]
        if top:
            rows[t] = [{"linked": o, "capture": round(c, 2), "events": n} for o, c, n in top]
    return rows


def exit_split(exit_feat: pd.DataFrame, cfg: dict) -> dict:
    """CEO surprise exits, AI race: day-5 spread before vs after conditioning on layer, size, pre-vol (in-sample group medians, descriptive)."""
    S = settings(cfg)
    E = S["exit_split"]
    col = S["outcome"]
    d = exit_feat[(exit_feat["era"] == E["era"]) & (exit_feat.get("role") == E["role"]) & (exit_feat.get("kind") == E["kind"]) & exit_feat[col].notna()]
    if len(d) < 8:
        return {"n": int(len(d)), "status": "too few exits"}
    d, _ = add_buckets(d, cfg)
    resid = []
    for r in d.itertuples():
        others = d[d["accession"] != r.accession]
        m, lvl, k = _group_median(others, r._asdict(), [["layer", "size", "prevol"], ["layer", "size"], ["layer"], ["size"], []], col, 4)
        resid.append(getattr(r, col) - m)
    raw, after = iqr(d[col]), iqr(resid)
    by = []
    for key in ("layer", "size", "prevol"):
        for v, g in d.groupby(key):
            by.append({"by": key, "group": v, "n": int(len(g)), "day5_median": round(float(g[col].median()), 2), "up_share": round(float((g[col] > 0).mean()), 2),
                       "note": None if len(g) >= 4 else "thin"})
    return {"n": int(len(d)), "status": "ok", "iqr_raw": round(raw, 2), "iqr_after": round(after, 2), "ratio": round(after / raw, 3) if raw else None,
            "up_share": round(float((d[col] > 0).mean()), 2), "groups": by, "note": "leave-one-out group medians on the same exits, descriptive (too few for a train/test split)"}
