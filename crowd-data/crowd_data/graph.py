"""Relationship graph (emci 2026-12-11): money, customer, supplier, investor, competitor edges among the AI tech complex.
Hand edges (config, each with status + source) + the 10-K links the relations step stored. A change in the edge set = a new version file.
Per edge, from price history: how the target moves around the source's big days (direction, size, lag). Descriptive; no AI; paper only."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .event_objects import wilson

USED = ("verified", "reported", "sec_10k")      # statuses that may feed similar-case weights


def settings(cfg: dict) -> dict:
    return cfg["driver_lab"]["graph"]


def sec_edges(rel: pd.DataFrame | None, keep: set[str], cfg: dict) -> list[dict]:
    """Latest 10-K link per (filer, mentioned, relation) among shown names, most mentions first. src = the company named, dst = the filer."""
    S = settings(cfg)
    if rel is None or rel.empty or not S["sec_edges"]:
        return []
    r = rel[rel["filer"].isin(keep) & rel["mentioned"].isin(keep) & (rel["relation"] != "mention")].sort_values("filed")
    r = r.groupby(["filer", "mentioned", "relation"], as_index=False).last().sort_values("mentions", ascending=False).head(S["sec_top"])
    return [{"src": x.mentioned, "dst": x.filer, "type": x.relation, "status": "sec_10k", "note": f"named {int(x.mentions)}x in the {x.filer} 10-K filed {str(x.filed)[:10]}" +
             (f", up to {x.share_pct:g}% of revenue in the same sentence" if pd.notna(x.share_pct) else ""), "source": x.url if isinstance(x.url, str) else ""} for x in r.itertuples()]


def all_edges(cfg: dict, rel: pd.DataFrame | None, keep: set[str]) -> list[dict]:
    hand = [dict(e) for e in settings(cfg)["edges"]]
    seen = {(e["src"], e["dst"], e["type"]) for e in hand}
    return hand + [e for e in sec_edges(rel, keep, cfg) if (e["src"], e["dst"], e["type"]) not in seen]


def snapshot(root: Path, cfg: dict, edges: list[dict]) -> dict:
    """Write store/graph/graph_v{N}.json for the config version. If the edge set changed since that version was written, the NEXT version number
    is used and a note says so (a frozen version is never edited)."""
    S = settings(cfg)
    d = root / "store" / "graph"
    d.mkdir(parents=True, exist_ok=True)
    body = sorted(({k: e.get(k) for k in ("src", "dst", "type", "status")} for e in edges), key=lambda e: (e["src"], e["dst"], e["type"]))
    h = hashlib.sha1(json.dumps(body, sort_keys=True).encode()).hexdigest()[:10]
    v = int(S["version"])
    while (d / f"graph_v{v}.json").exists():
        old = json.loads((d / f"graph_v{v}.json").read_text())
        if old["hash"] == h:
            return {"version": v, "hash": h, "edges": len(edges), "new_version": False}
        v += 1
    (d / f"graph_v{v}.json").write_text(json.dumps({"version": v, "hash": h, "edges": edges}))
    return {"version": v, "hash": h, "edges": len(edges), "new_version": v != int(S["version"]) or True}


def _same(v: np.ndarray, sign: np.ndarray) -> np.ndarray:
    return np.sign(v) * sign


def _summ(rows: list[dict], lags: list[int], min_n: int, key: str) -> dict:
    """rows: {'x0': source move, 'lag': {k: (spy_pct, smh_pct, x)}}. key = which follower adjustment ('spy' or 'smh')."""
    out = []
    for k in lags:
        v = np.array([r["lag"][k][0 if key == "spy" else 1] * np.sign(r["x0"]) for r in rows if k in r["lag"] and np.isfinite(r["lag"][k][0 if key == "spy" else 1])])
        if len(v) < min_n:
            out.append({"lag": k, "n": int(len(v))})
            continue
        up = int((v > 0).sum())
        lo, hi = wilson(up, len(v))
        out.append({"lag": k, "n": int(len(v)), "median_pct_with_source": round(float(np.median(v)), 2), "same_dir_share": round(up / len(v), 3), "band": [round(lo, 3), round(hi, 3)]})
    l0 = next(x for x in out if x["lag"] == 0)
    sign = None
    if l0.get("band"):
        sign = "positive (moves with the source)" if l0["band"][0] > 0.5 else ("negative (rotation: moves against it)" if l0["band"][1] < 0.5 else "no clear sign (band includes 50%)")
    caps = [r["lag"][0][2] / r["x0"] for r in rows if 0 in r["lag"] and np.isfinite(r["lag"][0][2])]
    return {"n": len(rows), "lags": out, "sign": sign, "capture_median": round(float(np.median(caps)), 2) if len(caps) >= min_n else None}


def measure_edge(e: dict, objs: pd.DataFrame, frames: dict, cfg: dict, smh: pd.Series | None = None, block_days: set | None = None) -> dict:
    """Source events = src's AI-race event days with |x0| >= min_abs_x0 (one per day). Follower's move at each lag vs SPY (primary) and vs SMH, in % WITH the
    source's direction (so a rival that rises when the source falls shows negative), same-direction share with a Wilson band, capture = median(x_dst / x_src) at
    lag 0. Splits: source down vs up, inside vs outside a regime block. Event-day windows only. Followers with a short listed history are marked thin."""
    S = settings(cfg)
    base = {"src": e["src"], "dst": e["dst"], "type": e["type"], "status": e["status"], "note": e.get("note"), "source": e.get("source")}
    if e["src"] not in frames or e["dst"] not in frames:
        return {**base, "n": 0, "why": "no price series for " + (e["src"] if e["src"] not in frames else e["dst"]) + " (non-traded or not downloaded yet)"}
    ev = objs[(objs["ticker"] == e["src"]) & (objs["era"] == "ai_race") & objs["x0"].notna() & (objs["x0"].abs() >= S["min_abs_x0"])].drop_duplicates("day0")
    dd, bd = frames[e["dst"]]
    dpos = {pd.Timestamp(d): i for i, d in enumerate(dd["date"])}
    a_dst = dd["abn"].to_numpy(dtype="float64")
    ret = dd["ret"].to_numpy(dtype="float64")
    sm = dd["date"].map(smh).to_numpy(dtype="float64") if smh is not None else np.full(len(dd), np.nan)
    rows = []
    for r in ev.itertuples():
        i0 = dpos.get(pd.Timestamp(r.day0))
        if i0 is None:
            continue
        lag = {}
        for k in S["lags"]:
            j = i0 + k
            if 0 <= j < len(a_dst) and np.isfinite(a_dst[j]):
                lag[k] = (float(a_dst[j]), float(ret[j] - sm[j]) if np.isfinite(sm[j]) and np.isfinite(ret[j]) else np.nan, float(a_dst[j]) / bd if bd and bd > 0 else np.nan)
        if 0 in lag:
            rows.append({"x0": float(r.x0), "lag": lag, "day0": pd.Timestamp(r.day0)})
    n, mn = len(rows), S["min_events"]
    thin = len(dd) < S["thin_sessions"]
    row = {**base, "n": n, "thin_history": bool(thin), "listed_sessions": int(len(dd))}
    if n < mn:
        return {**row, "why": f"too few source events ({n}; need {mn})" + (f"; {e['dst']} has only {len(dd)} sessions of history" if thin else "")}
    main = _summ(rows, S["lags"], mn, "spy")
    sect = _summ(rows, S["lags"], mn, "smh")
    l0 = next(x for x in main["lags"] if x["lag"] == 0)
    sig = bool(l0.get("band")) and (l0["band"][0] > 0.5 or l0["band"][1] < 0.5)
    splits = {}
    if "direction" in S["splits"]:
        splits["source_down"] = _summ([r for r in rows if r["x0"] < 0], S["lags"], mn, "spy")
        splits["source_sharp_drop"] = _summ([r for r in rows if r["x0"] <= S["sharp_drop_x"]], S["lags"], mn, "spy")
        splits["source_up"] = _summ([r for r in rows if r["x0"] > 0], S["lags"], mn, "spy")
    if "regime" in S["splits"] and block_days is not None:
        splits["inside_regime_block"] = _summ([r for r in rows if r["day0"] in block_days], S["lags"], mn, "spy")
        splits["outside_regime_block"] = _summ([r for r in rows if r["day0"] not in block_days], S["lags"], mn, "spy")
    rating = "green" if n >= S["green_events"] and sig and not thin else "yellow"
    return {**row, "lags": main["lags"], "lags_vs_smh": sect["lags"], "sign": main["sign"], "sign_vs_smh": sect["sign"], "capture_median": main["capture_median"],
            "splits": splits, "rating": rating, "why": f"{n} source events; same-direction share at lag 0 {l0.get('same_dir_share')} band {l0.get('band')}" + ("" if sig else " (band includes 50%)") + (" [thin history]" if thin else "")}


def spill_series(objs: pd.DataFrame, frames: dict, measured: list[dict], cfg: dict) -> dict[str, pd.Series]:
    """Per follower: spillover dose by day = sum over sourced edges (8+ measured events) and the source's events of dose x capture x decay(k), capped.
    A DISPLAY layer for the heatmap; it does not enter any model."""
    S = settings(cfg)
    P = S["spill"]
    out: dict[str, pd.Series] = {}
    if not P.get("enabled"):
        return out
    ev_by = {t: g for t, g in objs[objs["era"] == "ai_race"].groupby("ticker")}
    for m in measured:
        if not m.get("lags") or m["status"] not in USED or m.get("capture_median") is None or m["n"] < P["min_events"]:
            continue
        g = ev_by.get(m["src"])
        if g is None or m["dst"] not in frames:
            continue
        dd = frames[m["dst"]][0]
        dates = pd.DatetimeIndex(dd["date"])
        acc = out.get(m["dst"]) if m["dst"] in out else pd.Series(0.0, index=dates)
        for r in g.itertuples():
            i0 = dates.searchsorted(pd.Timestamp(r.day0))
            if i0 >= len(dates) or dates[i0] != pd.Timestamp(r.day0):
                continue
            grade = 0.5 if pd.isna(r.grade) else float(r.grade) / 10.0 if P["dose"]["scale_by_grade"] else 1.0
            sign = P["dose"]["good"] if r.tier == "good" else P["dose"]["bad"]
            dose = np.sign(sign) * abs(sign) * grade
            tau = P["decay_days"]["positive"] if dose > 0 else P["decay_days"]["negative"]
            for k in range(0, P["horizon_days"] + 1):
                if i0 + k < len(dates):
                    acc.iloc[i0 + k] += dose * m["capture_median"] * float(np.exp(-k / tau))
        out[m["dst"]] = acc
    return {t: s.clip(-P["cap"], P["cap"]) for t, s in out.items()}


def propagation_latest(objs: pd.DataFrame, frames: dict, edges: list[dict], cfg: dict, days: int = 40) -> list[dict]:
    """Most recent big source events and what each linked name did the same day and the next (counted, no forecast)."""
    S = settings(cfg)
    out = []
    ev = objs[(objs["era"] == "ai_race") & objs["x0"].notna() & (objs["x0"].abs() >= S["min_abs_x0"])].sort_values("day0")
    last = pd.Timestamp(ev["day0"].max()) if len(ev) else None
    if last is None:
        return out
    for r in ev[pd.to_datetime(ev["day0"]) >= last - pd.Timedelta(days=days)].drop_duplicates(["ticker", "day0"]).itertuples():
        tg = []
        for e in edges:
            if e["src"] != r.ticker or e["dst"] not in frames:
                continue
            dd, bd = frames[e["dst"]]
            pos = {pd.Timestamp(d): i for i, d in enumerate(dd["date"])}
            i0 = pos.get(pd.Timestamp(r.day0))
            if i0 is None:
                continue
            a = dd["abn"].to_numpy(dtype="float64")
            tg.append({"dst": e["dst"], "type": e["type"], "status": e["status"], "day0_pct": None if not np.isfinite(a[i0]) else round(float(a[i0]), 2),
                       "day1_pct": round(float(a[i0 + 1]), 2) if i0 + 1 < len(a) and np.isfinite(a[i0 + 1]) else None})
        if tg:
            out.append({"src": r.ticker, "day0": str(pd.Timestamp(r.day0).date()), "category": r.category, "x0": round(float(r.x0), 2), "targets": tg})
    return out[-12:]


def edge_pairs(edges: list[dict]) -> dict[tuple[str, str], str]:
    """Undirected pairs that carry a sourced edge (for similar-case weights). Unverified edges are left out."""
    return {tuple(sorted((e["src"], e["dst"]))): e["type"] for e in edges if e["status"] in USED}
