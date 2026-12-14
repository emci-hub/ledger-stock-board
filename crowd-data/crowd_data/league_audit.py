"""Structure audit (read-only): edge coverage of the web, who feeds spill, tonight's anchor dose rows. Reads stored files only, $0."""
from __future__ import annotations

import json
from pathlib import Path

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
    return {"edge_coverage": edge_coverage(cards, tickers, cfg), "earnings_sources": earnings_sources(root, tickers), "anchor_store": nxt,
            "tonight": tonight_rows(root, cards, cols, anchor, names, cfg), "graph_has_cards": bool(cards)}


def report_md(res: dict) -> str:
    es = {k: v for k, v in res["earnings_sources"].items() if k != "per_ticker"}
    return "\n".join(["# Structure audit (read-only, $0)", "", "## Edge coverage", str(res["edge_coverage"]), "",
                      "## Earnings dates available to MEASURE pair weights", str(es), "", f"## ORCL earnings in the store: {res['anchor_store']}", "",
                      "## Tonight's dose rows as the app sees them", "```\n" + res["tonight"].to_string(index=False) + "\n```", ""])
