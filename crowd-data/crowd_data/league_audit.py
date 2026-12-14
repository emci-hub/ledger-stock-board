"""Structure audit (read-only): edge coverage of the web, who feeds spill, tonight's anchor dose rows. Reads stored files only, $0."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import league_anchor as LA


def edge_coverage(cards: dict, tickers: list[str], cfg: dict) -> dict:
    g = (cards or {}).get("graph") or {}
    edges = g.get("edges", [])
    ts = set(tickers)
    inside = [e for e in edges if e["src"] in ts and e["dst"] in ts]
    measured = [e for e in inside if e.get("lags")]
    min_ev = int(cfg["driver_lab"]["graph"]["spill"]["min_events"])
    used = ("verified", "reported", "sec_10k")
    feeds = [e for e in measured if e["status"] in used and (e.get("n", 0) >= min_ev)]
    followers = sorted({e["dst"] for e in feeds})
    sources = sorted({e["src"] for e in feeds})
    counts = {}
    for e in inside:
        counts[e["status"]] = counts.get(e["status"], 0) + 1
    touched = {x for e in inside for x in (e["src"], e["dst"])}
    pairs = len(tickers) * (len(tickers) - 1)
    return {"tickers": len(tickers), "edges_total": len(edges), "edges_between_league_tickers": len(inside), "by_status": counts,
            "measured_from_price_history": len(measured), "feeding_spill_dose": len(feeds), "followers_that_can_get_a_spill_dose": followers,
            "sources_that_can_send_one": sources, "tickers_with_any_edge": len(touched), "share_of_tickers_with_any_edge": round(len(touched) / max(len(tickers), 1), 3),
            "share_of_ordered_pairs_with_a_weight": round(len(feeds) / max(pairs, 1), 4)}


def earnings_sources(root: Path, tickers: list[str]) -> dict:
    n = {}
    for t in tickers:
        p = root / "store" / "earnings" / f"{t}.parquet"
        if p.exists():
            e = pd.read_parquet(p)
            col = next((c for c in ("date", "report_date", "earnings_date") if c in e), None)
            n[t] = int(e[col].nunique()) if col else 0
        else:
            n[t] = 0
    return {"tickers_with_8plus_earnings_dates": sum(v >= 8 for v in n.values()), "tickers_with_none": sum(v == 0 for v in n.values()), "per_ticker": n}


def tonight_rows(root: Path, cards: dict, cols: pd.DataFrame | None, anchor: str, names: list[str], cfg: dict) -> pd.DataFrame:
    edges = ((cards or {}).get("graph") or {}).get("edges", [])
    rows = []
    for t in names:
        e = [x for x in edges if {x["src"], x["dst"]} == {anchor, t} and t != anchor]
        best = sorted(e, key=lambda x: (not x.get("lags"), x["status"] == "unverified"))[:1]
        ed = best[0] if best else None
        r = {"ticker": t, "edge_to_anchor": "(is the anchor)" if t == anchor else (f"{ed['src']}->{ed['dst']} {ed['type']} [{ed['status']}]" if ed else "NONE"),
             "weight": None if not ed else ed.get("capture_median"), "weight_from": "n/a" if t == anchor else ("measured, price history" if ed and ed.get("lags") else ("hand/sec only, no measurement" if ed else "missing")),
             "n_source_events": None if not ed else ed.get("n")}
        if cols is not None and len(cols):
            c = cols[cols["ticker"] == t].tail(1)
            if len(c):
                c = c.iloc[0]
                r.update({"last_row_date": str(c["date"].date()), "anchor_dose": c["anchor_dose"], "binary_anchors": c["anchor_binary_n"], "spill_dose": c["spill_dose"], "spill_dose_hyp": c["spill_dose_hyp"]})
        rows.append(r)
    return pd.DataFrame(rows)


def run(root: Path, cfg: dict, anchor: str = "ORCL", names: list[str] | None = None) -> dict:
    names = names or ["ORCL", "NVDA", "AVGO", "MRVL", "MSFT"]
    cp = root / "reports" / "event_cards.json"
    cards = json.loads(cp.read_text()) if cp.exists() else {}
    tab = root / cfg["paper_desk"]["day"]["table_file"]
    tickers = sorted(pd.read_parquet(tab, columns=["ticker"])["ticker"].unique()) if tab.exists() else []
    cc = root / cfg["league"]["out_dir"] / "anchor_columns.parquet"
    cols = pd.read_parquet(cc) if cc.exists() else None
    ep = root / "store" / "earnings" / f"{anchor}.parquet"
    nxt = None
    if ep.exists():
        e = pd.read_parquet(ep)
        col = next((c for c in ("date", "report_date", "earnings_date") if c in e), None)
        if col:
            d = pd.to_datetime(e[col])
            nxt = {"newest_stored_earnings_date": str(d.max().date()), "any_date_after_today": bool((d > pd.Timestamp.today().normalize()).any())}
    pill = None
    if tickers:
        S = cfg["league"]["anchor"]["pillars"]
        abn, smh = _wide(root, sorted(set(tickers) | set(S["named"])), S["start"])
        pill = pillar_ranking(abn, smh, ((cards or {}).get("graph") or {}).get("edges", []), cfg)
    return {"pillars": pill, "edge_coverage": edge_coverage(cards, tickers, cfg), "earnings_sources": earnings_sources(root, tickers), "anchor_store": nxt,
            "tonight": tonight_rows(root, cards, cols, anchor, names, cfg), "graph_has_cards": bool(cards)}


def report_md(res: dict) -> str:
    es = {k: v for k, v in res["earnings_sources"].items() if k != "per_ticker"}
    return "\n".join(["# Structure audit (read-only, $0)", "", "## Edge coverage", str(res["edge_coverage"]), "",
                      "## Earnings dates available to MEASURE pair weights", str(es), "", f"## ORCL earnings in the store: {res['anchor_store']}", "",
                      "## Pillars measured from our own history (Q7/Q8)", _pill_md(res.get("pillars")), "",
                      "## Tonight's dose rows as the app sees them", "```\n" + res["tonight"].to_string(index=False) + "\n```", ""])


# ---------- pillars (Q7/Q8) ----------
def _wide(root: Path, tickers: list[str], start: str) -> tuple[pd.DataFrame, pd.Series | None]:
    ab, smh = {}, None
    spy = LA._bars(root, "SPY")
    sm = LA._bars(root, "SMH")
    spyr = spy["close"].pct_change() if spy is not None else None
    for t in tickers:
        b = LA._bars(root, t)
        if b is None or spyr is None:
            continue
        ab[t] = b["close"].pct_change() - spyr.reindex(b.index)
    df = pd.DataFrame(ab)
    df = df[df.index >= pd.Timestamp(start)]
    if sm is not None:
        smh = (sm["close"].pct_change() - spyr.reindex(sm.index)).reindex(df.index)
    return df, smh


def pillar_ranking(abn: pd.DataFrame, smh: pd.Series | None, edges: list[dict], cfg: dict, named: list[str] | None = None) -> dict:
    """For each name P: complex move (equal-weight mean of the OTHER names' normalised abnormal moves) on P's big days vs ordinary days,
    share of the complex's daily variance P explains, edge count, and which names P drags most. Counted from stored prices only."""
    S = cfg["league"]["anchor"]["pillars"]
    named = named or S["named"]
    x = abn / abn.abs().mean()
    rows, drag, sig = [], {}, {}
    deg = {}
    for e in edges:
        for k in (e["src"], e["dst"]):
            deg[k] = deg.get(k, 0) + 1
    from .event_objects import wilson
    for p in x.columns:
        others = [c for c in x.columns if c != p]
        comp = x[others].mean(axis=1)
        xp = x[p]
        big = xp.abs() >= float(S["big_x"])
        nb = int(big.sum())
        if nb < int(S["min_days"]):
            rows.append({"ticker": p, "big_days": nb, "thin": True, "edges": deg.get(p, 0)})
            continue
        signed_big = float((np.sign(xp[big]) * comp[big]).mean())
        abs_big, abs_norm = float(comp[big].abs().mean()), float(comp[~big].abs().mean())
        r2 = float(xp.corr(comp) ** 2) if xp.notna().sum() > 30 else np.nan
        # per name: same-direction share on pillar big days, raw and after removing the sector (SMH) move
        d = {}
        for b in others:
            y, s_ = x[b][big], np.sign(xp[big])
            ok = y.notna()
            if ok.sum() < int(S["min_days"]):
                continue
            same = int((np.sign(y[ok]) == s_[ok]).sum())
            lo, _ = wilson(same, int(ok.sum()))
            cap = float((s_[ok] * y[ok]).median())
            d[b] = {"n": int(ok.sum()), "drag": float((s_[ok] * y[ok]).mean()), "capture": cap, "same_lo": lo}
            if smh is not None:
                ys = (abn[b][big] - smh[big]).dropna()
                ss = np.sign(xp[big]).reindex(ys.index)
                if len(ys) >= int(S["min_days"]):
                    lo2, _ = wilson(int((np.sign(ys) == ss).sum()), len(ys))
                    d[b]["same_lo_vs_smh"] = lo2
        drag[p] = d
        sig[p] = {b for b, v in d.items() if v["same_lo"] > 0.5}
        rows.append({"ticker": p, "big_days": nb, "complex_signed_on_big": round(signed_big, 3), "complex_abs_big": round(abs_big, 3),
                     "complex_abs_normal": round(abs_norm, 3), "ratio": round(abs_big / abs_norm, 2) if abs_norm else np.nan,
                     "r2_of_complex": round(r2, 3), "edges": deg.get(p, 0), "names_dragged_sig": len(sig[p]), "thin": False})
    rk = pd.DataFrame(rows)
    rk = rk[~rk["thin"].fillna(False)].sort_values("complex_signed_on_big", ascending=False).reset_index(drop=True)
    rk["rank"] = rk.index + 1
    topk = list(rk["ticker"].head(int(S["top_k"])))
    allt = [c for c in x.columns]

    def cov(pillars, key):
        covered = set()
        for p in pillars:
            for b, v in drag.get(p, {}).items():
                if v.get(key, 0) > 0.5:
                    covered.add(b)
        return len(covered - set(pillars)) / max(len(set(allt) - set(pillars)), 1)
    named = [n for n in named if n in drag]
    out = {"ranking": rk, "top_k": topk, "named_rank": rk[rk["ticker"].isin(named)][["rank", "ticker", "big_days", "complex_signed_on_big", "ratio", "r2_of_complex", "edges", "names_dragged_sig"]],
           "coverage": {"named_pillars": named, "named_cover_raw": round(cov(named, "same_lo"), 3), "named_cover_vs_smh": round(cov(named, "same_lo_vs_smh"), 3),
                        "data_top_pillars": topk, "top_cover_raw": round(cov(topk, "same_lo"), 3), "top_cover_vs_smh": round(cov(topk, "same_lo_vs_smh"), 3),
                        "names_in_complex": len(allt)}}
    out["drag_top"] = {p: sorted(((b, round(v["drag"], 2), v["n"]) for b, v in drag[p].items() if v["same_lo"] > 0.5), key=lambda z: -z[1])[:int(S["drag_top"])] for p in named}
    thin = [r["ticker"] for r in rows if r.get("thin")]
    out["thin_history"] = thin
    return out


def _pill_md(p) -> str:
    if not p:
        return "(no day-cell table found)"
    f = lambda d: "```\n" + d.to_string(index=False) + "\n```"
    return "\n".join(["Data-chosen top pillars (by complex move on their big days, signed in their direction, x-normal):", f(p["ranking"].head(15)),
                       "Your 7 named candidates:", f(p["named_rank"]), "Coverage from pillars alone (names with a significant drag): " + str(p["coverage"]),
                       "Most dragged per named pillar (name, mean drag, n): " + str(p["drag_top"]), "Too few big days (thin): " + str(p["thin_history"])])
