"""Sourced relationship map (Amendment 4): documented facts, kept apart from measured co-move. No row without a source URL and retrieval date counts."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

KINDS = {"competitor", "foundry_supplier", "memory_supplier", "server_supplier", "customer", "investor"}


def load(path: Path) -> tuple[pd.DataFrame, list[str]]:
    d = pd.read_csv(path, comment="#", dtype=str).fillna("")
    why, keep = [], []
    for r in d.itertuples():
        if r.relation not in KINDS:
            why.append(f"{r.from_ticker}->{r.to_ticker}: unknown relation {r.relation}")
        elif not r.source_url.strip() or not r.retrieved.strip():
            why.append(f"{r.from_ticker}->{r.to_ticker}: no source or retrieval date")
        else:
            keep.append(r.Index)
    return d.loc[keep].reset_index(drop=True), why


def measured_comove(ret_a: pd.Series, ret_b: pd.Series, smh: pd.Series, window: int = 120) -> pd.Series:
    """Rolling correlation of the two names' returns AFTER removing SMH (residuals of each on SMH over the same window), using returns up to the PRIOR session only."""
    out = []
    idx = ret_a.index
    for i in range(len(idx)):
        lo = max(0, i - window)
        a, b, m = ret_a.iloc[lo:i], ret_b.iloc[lo:i], smh.reindex(idx).iloc[lo:i]
        d = pd.concat([a, b, m], axis=1).dropna()
        if len(d) < 30:
            out.append(float("nan"))
            continue
        x = d.iloc[:, 2]
        ra = d.iloc[:, 0] - (d.iloc[:, 0].cov(x) / x.var()) * x
        rb = d.iloc[:, 1] - (d.iloc[:, 1].cov(x) / x.var()) * x
        out.append(float(ra.corr(rb)))
    return pd.Series(out, index=idx)
