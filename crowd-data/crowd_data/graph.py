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


def _pack(sources: list[tuple], dd: pd.DataFrame, bd: float, smh: pd.Series | None, S: dict, block_days: set | None) -> dict:
    """sources = [(day0, x0)]. Follower lags vs SPY and SMH, same-direction share with bands, capture, splits (down / sharp drop / up, inside / outside regime block)."""
    dpos = {pd.Timestamp(d): i for i, d in enumerate(dd["date"])}
    a_dst = dd["abn"].to_numpy(dtype="float64")
    ret = dd["ret"].to_numpy(dtype="float64")
    sm = dd["date"].map(smh).to_numpy(dtype="float64") if smh is not None else np.full(len(dd), np.nan)
    rows = []
    for day0, x0 in sources:
        i0 = dpos.get(pd.Timestamp(day0))
        if i0 is None:
            continue
        lag = {}
        for k in S["lags"]:
            j = i0 + k
            if 0 <= j < len(a_dst) and np.isfinite(a_dst[j]):
                lag[k] = (float(a_dst[j]), float(ret[j] - sm[j]) if np.isfinite(sm[j]) and np.isfinite(ret[j]) else np.nan, float(a_dst[j]) / bd if bd and bd > 0 else np.nan)
        if 0 in lag:
            rows.append({"x0": float(x0), "lag": lag, "day0": pd.Timestamp(day0)})
    n, mn = len(rows), S["min_events"]
    if n < mn:
        return {"n": n, "why": f"too few source events ({n}; need {mn})"}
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
    return {"n": n, "lags": main["lags"], "lags_vs_smh": sect["lags"], "sign": main["sign"], "sign_vs_smh": sect["sign"], "capture_median": main["capture_median"],
            "beyond_sector": bool(sect["sign"] and sect["sign"].startswith("positive")),
            "splits": splits, "sig": sig, "same_dir_lag0": l0.get("same_dir_share"), "band_lag0": l0.get("band")}


def move_sources(src: str, frames: dict, S: dict) -> list[tuple]:
    """Amendment 4: every AI-race-era day the source moved >= min_abs_x of its own normal vs the market, reader event or not."""
    d, b = frames[src]
    M = S["move_days"]
    if not b or b <= 0:
        return []
    x = d["abn"].to_numpy(dtype="float64") / b
    ok = np.isfinite(x) & (np.abs(x) >= M["min_abs_x"]) & (pd.to_datetime(d["date"]).to_numpy() >= np.datetime64(M["start"]))
    return [(pd.Timestamp(dt), float(v)) for dt, v in zip(d["date"][ok], x[ok])]


def measure_edge(e: dict, objs: pd.DataFrame, frames: dict, cfg: dict, smh: pd.Series | None = None, block_days: set | None = None) -> dict:
    """Two source sets per edge: (1) the source's reader-event days with |x0| >= min_abs_x0 (strict), (2) any day it moved >= 2x normal (Amendment 4).
    Follower measured vs SPY (primary) and vs SMH, in % WITH the source's direction (a rival that rises when the source falls shows negative), same-direction
    share with a Wilson band, capture = median(x_dst / x_src) at lag 0, splits down / sharp drop / up and inside / outside a regime block. Thin histories marked."""
    S = settings(cfg)
    base = {"src": e["src"], "dst": e["dst"], "type": e["type"], "status": e["status"], "note": e.get("note"), "source": e.get("source")}
    if e["src"] not in frames or e["dst"] not in frames:
        return {**base, "n": 0, "why": "no price series for " + (e["src"] if e["src"] not in frames else e["dst"]) + " (non-traded or not downloaded yet)"}
    dd, bd = frames[e["dst"]]
    thin = len(dd) < S["thin_sessions"]
    ev = objs[(objs["ticker"] == e["src"]) & (objs["era"] == "ai_race") & objs["x0"].notna() & (objs["x0"].abs() >= S["min_abs_x0"])].drop_duplicates("day0")
    strict = _pack([(r.day0, r.x0) for r in ev.itertuples()], dd, bd, smh, S, block_days)
    moves = _pack(move_sources(e["src"], frames, S), dd, bd, smh, S, block_days) if S["move_days"]["enabled"] else {"n": 0, "why": "off"}
    row = {**base, "n": strict["n"], "thin_history": bool(thin), "listed_sessions": int(len(dd)), "by_move_days": moves}
    rate = lambda r: "green" if r.get("lags") and r["n"] >= S["green_events"] and r["sig"] and not thin else "yellow"
    if moves.get("lags"):
        moves["rating"] = rate(moves)
        moves["beyond_sector"] = bool(moves.get("beyond_sector"))
        moves["why"] = f"{moves['n']} big-move days; same-direction share at lag 0 {moves['same_dir_lag0']} band {moves['band_lag0']}" + ("" if moves["sig"] else " (band includes 50%)") + (" [thin history]" if thin else "")
    if not strict.get("lags"):
        return {**row, "why": strict["why"] + (f"; {e['dst']} has only {len(dd)} sessions of history" if thin else "") + (f". Big-move days: {moves['n']}" if moves.get("n") else "")}
    return {**row, **{k: strict[k] for k in ("lags", "lags_vs_smh", "sign", "sign_vs_smh", "capture_median", "splits", "beyond_sector")}, "rating": rate(strict),
            "why": f"{strict['n']} source events; same-direction share at lag 0 {strict['same_dir_lag0']} band {strict['band_lag0']}" + ("" if strict["sig"] else " (band includes 50%)") + (" [thin history]" if thin else "")}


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
        mv = m.get("by_move_days") or {}
        cap = m.get("capture_median") if m.get("lags") else mv.get("capture_median")
        if m["status"] not in USED or cap is None or (m["n"] if m.get("lags") else mv.get("n", 0)) < P["min_events"]:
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
                    acc.iloc[i0 + k] += dose * cap * float(np.exp(-k / tau))
        out[m["dst"]] = acc
    return {t: s.clip(-P["cap"], P["cap"]) for t, s in out.items()}


def propagation_latest(objs: pd.DataFrame, frames: dict, edges: list[dict], cfg: dict, days: int = 40) -> list[dict]:
    """Most recent big source events and what each linked name did the same day and the next (counted, no forecast)."""
    S = settings(cfg)
    out = []
    ev = objs[(objs["era"] == "ai_race") & objs["x0"].notna() & (objs["x0"].abs() >= S["min_abs_x0"])].sort_values("day0")
    srcs = {e["src"] for e in edges}
    ev = ev[ev["ticker"].isin(srcs)]
    if ev.empty:
        return out
    for r in ev.drop_duplicates(["ticker", "day0"]).tail(12).itertuples():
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
