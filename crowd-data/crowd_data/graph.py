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


def measure_edge(e: dict, objs: pd.DataFrame, frames: dict, cfg: dict) -> dict:
    """Source events = src's AI-race event days with |x0| >= min_abs_x0 (one per day). Target's market-adjusted move at each lag, in % and in
    multiples of its own normal day; same-direction share (target moves WITH the source) at each lag with a Wilson band; capture = median(x_dst / x_src) at lag 0."""
    S = settings(cfg)
    base = {"src": e["src"], "dst": e["dst"], "type": e["type"], "status": e["status"], "note": e.get("note"), "source": e.get("source")}
    if e["src"] not in frames or e["dst"] not in frames:
        return {**base, "n": 0, "why": "no price series for " + (e["src"] if e["src"] not in frames else e["dst"]) + " (non-traded or missing)"}
    ev = objs[(objs["ticker"] == e["src"]) & (objs["era"] == "ai_race") & objs["x0"].notna() & (objs["x0"].abs() >= S["min_abs_x0"])].drop_duplicates("day0")
    ds, bs = frames[e["src"]]
    dd, bd = frames[e["dst"]]
    dpos = {pd.Timestamp(d): i for i, d in enumerate(dd["date"])}
    a_dst = dd["abn"].to_numpy(dtype="float64")
    per = {k: [] for k in S["lags"]}
    cap = []
    for r in ev.itertuples():
        i0 = dpos.get(pd.Timestamp(r.day0))
        if i0 is None:
            continue
        sg = np.sign(r.x0)
        for k in S["lags"]:
            j = i0 + k
            if 0 <= j < len(a_dst) and np.isfinite(a_dst[j]):
                per[k].append((float(a_dst[j]) * sg, float(a_dst[j]) / bd if bd and bd > 0 else np.nan))
        if np.isfinite(a_dst[i0]) and bd and bd > 0:
            cap.append(float(a_dst[i0]) / bd / float(r.x0))
    n = len(per[0])
    row = {**base, "n": n}
    if n < S["min_events"]:
        return {**row, "why": f"too few source events ({n}; need {S['min_events']})"}
    lagrows = []
    for k in S["lags"]:
        v = np.array([p[0] for p in per[k]])
        if len(v) < S["min_events"]:
            lagrows.append({"lag": k, "n": len(v)})
            continue
        up = int((v > 0).sum())
        lo, hi = wilson(up, len(v))
        lagrows.append({"lag": k, "n": len(v), "median_pct_with_source": round(float(np.median(v)), 2), "same_dir_share": round(up / len(v), 3), "band": [round(lo, 3), round(hi, 3)]})
    l0 = next(x for x in lagrows if x["lag"] == 0)
    sig = l0.get("band") is not None and (l0["band"][0] > 0.5 or l0["band"][1] < 0.5)
    rating = "green" if n >= S["green_events"] and sig else "yellow"
    return {**row, "lags": lagrows, "capture_median": round(float(np.median(cap)), 2) if cap else None, "rating": rating,
            "why": f"{n} source events; same-direction share at lag 0 {l0.get('same_dir_share')} band {l0.get('band')}" + ("" if sig else " (band includes 50%)")}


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
