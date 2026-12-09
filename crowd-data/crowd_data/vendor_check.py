"""Vendor overlap check: same contracts, same days, two sources. Pass/fail thresholds come from config."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

COLS = ["date", "expiry", "strike", "type", "bid", "ask", "mid", "iv"]


def _years(store: Path, source: str, ticker: str) -> dict[int, Path]:
    d = store / "options" / source / ticker
    return {int(f.stem): f for f in d.glob("*.parquet") if f.stem.isdigit()} if d.exists() else {}


def compare(store: Path, ticker: str, a: str, b: str, cfg: dict) -> dict:
    ya, yb = _years(store, a, ticker), _years(store, b, ticker)
    key = cfg["vendor_check"]["match_on"]
    gaps, iv_gaps, spread_a, spread_b, n = [], [], [], [], 0
    for year in sorted(set(ya) & set(yb)):
        x = pq.read_table(ya[year], columns=COLS).to_pandas()
        y = pq.read_table(yb[year], columns=COLS).to_pandas()
        m = x.merge(y, on=key, suffixes=("_a", "_b"))
        m = m[m["mid_a"].notna() & m["mid_b"].notna() & (m["mid_a"] > 0)]
        n += len(m)
        gaps.append((m["mid_a"] - m["mid_b"]).abs() / m["mid_a"] * 100)
        iv_gaps.append((m["iv_a"] - m["iv_b"]).abs())
        spread_a.append(m["ask_a"] - m["bid_a"])
        spread_b.append(m["ask_b"] - m["bid_b"])
    c = cfg["vendor_check"]
    if n == 0:
        return {"ticker": ticker, "a": a, "b": b, "matched": 0, "verdict": "no overlap"}
    g = pd.concat(gaps)
    res = {"ticker": ticker, "a": a, "b": b, "matched": n,
           "median_mid_gap_pct": round(float(g.median()), 3),
           "share_over_10pct": round(float((g > 10).mean() * 100), 2),
           "median_iv_gap": round(float(pd.concat(iv_gaps).median()), 4) if n else None,
           "median_spread_a": round(float(pd.concat(spread_a).median()), 3),
           "median_spread_b": round(float(pd.concat(spread_b).median()), 3)}
    ok = (n >= c["min_matched_rows"] and res["median_mid_gap_pct"] <= c["max_median_mid_gap_pct"]
          and res["share_over_10pct"] <= c["max_share_over_10pct"])
    res["verdict"] = "pass" if ok else ("too little overlap" if n < c["min_matched_rows"] else "FAIL")
    return res


def run(cfg: dict, data_root: Path, tickers: list[str]) -> pd.DataFrame:
    store = data_root / "store"
    srcs = cfg["options_schema_source_priority"]
    rows = []
    for t in tickers:
        have = [s for s in srcs if _years(store, s, t)]
        for i in range(len(have)):
            for j in range(i + 1, len(have)):
                rows.append(compare(store, t, have[i], have[j], cfg))
    return pd.DataFrame(rows)


def to_markdown(df: pd.DataFrame, cfg: dict) -> str:
    c = cfg["vendor_check"]
    lines = ["# Vendor overlap check", "",
             f"Pass = at least {c['min_matched_rows']} matched contracts, median mid gap ≤ {c['max_median_mid_gap_pct']}%, "
             f"and ≤ {c['max_share_over_10pct']}% of contracts more than 10% apart. Thresholds were set before any data was looked at.",
             "Snapshot times differ by source (lambdaclass is the 4:00 PM close); some gap is expected from that alone.", ""]
    if df.empty:
        return "\n".join(lines + ["No ticker is in two sources yet."]) + "\n"
    cols = list(df.columns)
    lines += ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for _, r in df.iterrows():
        lines.append("| " + " | ".join("—" if pd.isna(v) else str(v) for v in r.values) + " |")
    return "\n".join(lines) + "\n"
