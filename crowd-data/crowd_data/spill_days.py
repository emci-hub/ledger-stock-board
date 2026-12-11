"""Spillover on chosen event days of one source company (descriptive, Driver Lab).

For each day, each neighbour's close-to-close return minus the benchmark's, also in "x normal" units (divided by the
neighbour's average absolute excess return over the `norm_days` trading days BEFORE the day), next to the source's
own move, the neighbour's correlation with the source over `corr_days` before the day, and the newest 10-K link known
before the day. One event is a story, not a pattern: this table maps relationships, it never grades a setup.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .relations import link_before, read_relations


def _closes(root: Path, t: str) -> pd.Series | None:
    p = root / "store" / "stocks" / f"{t}.parquet"
    if not p.exists():
        return None
    df = pd.read_parquet(p)
    col = "adj_close" if "adj_close" in df and df["adj_close"].notna().any() else "close"
    s = df.set_index(pd.to_datetime(df["date"]))[col].astype(float).sort_index()
    return s[~s.index.duplicated(keep="last")]


def table(root: Path, source: str, days: list[str], tickers: list[str], bench: str = "SPY",
          norm_days: int = 60, corr_days: int = 120) -> pd.DataFrame:
    px = {t: _closes(root, t) for t in set(tickers) | {source, bench}}
    ret = {t: s.pct_change() for t, s in px.items() if s is not None}
    if bench not in ret or source not in ret:
        raise SystemExit(f"need stored prices for {source} and {bench}")
    rel = read_relations(root)
    rows = []
    for d in days:
        day = pd.Timestamp(d)
        b = ret[bench]
        src_ex = ret[source] - b
        if day not in src_ex.index:
            rows.append({"day": d, "ticker": source, "note": "not a trading day in the store"})
            continue
        for t in [source] + [x for x in tickers if x != source]:
            r = ret.get(t)
            if r is None or day not in r.index or pd.isna(r.get(day)):
                rows.append({"day": d, "ticker": t, "note": "no price that day"})
                continue
            ex = (r - b).dropna()
            before = ex[ex.index < day]
            norm = before.tail(norm_days).abs().mean()
            sx = src_ex.dropna()
            joined = pd.concat([ex[ex.index < day], sx[sx.index < day]], axis=1, join="inner").tail(corr_days)
            link = link_before(rel, source, t, day) if t != source else None
            rows.append({"day": d, "ticker": t, "ret_pct": 100 * r[day], "excess_pct": 100 * ex.get(day, np.nan),
                         "x_normal": ex.get(day, np.nan) / norm if norm and norm > 0 else np.nan,
                         "corr_before": joined.corr().iloc[0, 1] if len(joined) >= 20 else np.nan,
                         "link": (f"{link['relation']} (10-K {link['by']} {link['filed'].date()})" if link else None),
                         "note": None})
    return pd.DataFrame(rows)
