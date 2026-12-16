"""Hands the prepared day-cell table to the paper desk (C7). Called from driver_lab right after timeline_model.prepare_cells, so the
paper desk reads exactly the table the cell model reads: no second feature build, no copied logic.
Writes two files under data_root: the whole table (the seed trains from it, up to seed_end) and today's rows (newest date per ticker,
label not known yet) that the daily run scores. Only AI-complex rows are exported (the caller already hid the rest)."""
from __future__ import annotations

from pathlib import Path

import pandas as pd


def export(prep: pd.DataFrame, cfg: dict, root: Path) -> dict:
    P = cfg["paper_desk"]
    if prep is None or prep.empty or "date" not in prep:
        return {"table": 0, "today": 0}
    root = Path(root)
    full = root / P["day"]["table_file"]
    today_f = root / P["day"]["cells_file"]
    full.parent.mkdir(parents=True, exist_ok=True)
    df = prep.copy()
    df["date"] = pd.to_datetime(df["date"])
    for c in df.columns:                       # parquet needs one type per column
        if df[c].dtype == object and c not in ("ticker", "layer", "last_key", "era"):
            df[c] = pd.to_numeric(df[c], errors="coerce")
    for c in ("last_key", "layer", "era"):
        if c in df:
            df[c] = df[c].astype(str)
    df.to_parquet(full, index=False)
    newest = df.groupby("ticker")["date"].transform("max")
    today = df[(df["date"] == newest) & df["y"].isna()]
    today.to_parquet(today_f, index=False)
    return {"table": int(len(df)), "today": int(len(today)), "table_file": str(full), "cells_file": str(today_f)}


def export_asof(prep: pd.DataFrame, cfg: dict, root: Path) -> dict:
    """The as-of twin of the table (per-ticker move scale expanding from earlier quiet days only, news decay at the frozen priors). Whole table only: nothing scores today's rows from it."""
    f = Path(root) / cfg["paper_desk"]["day"]["table_file_asof"]
    if prep is None or prep.empty:
        return {"table": 0}
    f.parent.mkdir(parents=True, exist_ok=True)
    df = prep.copy()
    df["date"] = pd.to_datetime(df["date"])
    for c in df.columns:
        if df[c].dtype == object and c not in ("ticker", "layer", "last_key", "era"):
            df[c] = pd.to_numeric(df[c], errors="coerce")
    for c in ("last_key", "layer", "era"):
        if c in df:
            df[c] = df[c].astype(str)
    df.to_parquet(f, index=False)
    return {"table": int(len(df)), "table_file": str(f)}
