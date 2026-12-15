"""One joined row (ANCHOR-PREREG Amendment 5): anchor / pillar / tape columns onto the day-cell table so the heads read them. Dial league.join_columns.enabled."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

JOINED = ["anchor_dose", "anchor_binary_n", "stack_dose", "stack_n", "spill_dose", "prop_dose", "prop_binary", "close_loc_proxy_lag1", "range_pos_252", "tag_missing", "news_event_n_lag1", "news_analyst_n_lag1", "news_info_n_lag1"]


def settings(cfg: dict) -> dict:
    return cfg["league"]["anchor"]["join_columns"]


def join(table: pd.DataFrame, cols: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Left-join by ticker-date. Missing stays NaN for the price-based columns and is flagged for the tag columns (never guessed)."""
    S = settings(cfg)
    keep = [c for c in cols.columns if c in JOINED and c not in S["exclude"]]
    c = cols[["ticker", "date"] + keep].copy()
    c["date"] = pd.to_datetime(c["date"])
    t = table.copy()
    t["date"] = pd.to_datetime(t["date"])
    out = t.merge(c, on=["ticker", "date"], how="left")
    zero = [k for k in ("news_event_n_lag1", "news_analyst_n_lag1", "news_info_n_lag1", "anchor_dose", "anchor_binary_n", "stack_dose", "stack_n", "spill_dose", "prop_dose", "prop_binary") if k in out]
    out[zero] = out[zero].fillna(0.0)                    # no recorded anchor = zero dose, but tag_missing says when the tags could not exist
    if "tag_missing" in out:
        out["tag_missing"] = out["tag_missing"].fillna(1).astype(int)
    return out


def with_columns(table: pd.DataFrame, cfg: dict, root: Path) -> pd.DataFrame:
    if not settings(cfg).get("enabled"):
        return table
    p = root / cfg["league"]["out_dir"] / "anchor_columns.parquet"
    if not p.exists():
        raise SystemExit(f"league.join_columns is on but {p} is missing: run league_run.py --task tags and --task prop first")
    return join(table, pd.read_parquet(p), cfg)


def check(table: pd.DataFrame, joined: pd.DataFrame, features: list[str], cfg: dict) -> dict:
    """Every joined column must be read (in the feature set); excluded ones must not be. Coverage per column."""
    added = [c for c in joined.columns if c not in table.columns]
    S = settings(cfg)
    return {"added_columns": added, "read_by_heads": [c for c in added if c in features], "NOT_READ": [c for c in added if c not in features],
            "excluded_and_absent": [c for c in S["exclude"] if c not in features],
            "coverage_nonzero": {c: round(float((joined[c].fillna(0) != 0).mean()), 3) for c in added}}
