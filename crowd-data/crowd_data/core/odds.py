"""The odds line and the 🔥 line, counted from past labelled cases (PROJECT_CONTEXT section 2).

Every percentage comes with the number of cases behind it. Only cases that EXITED before `history_end`
count (default: the holdout start, so the locked holdout is never read; rule 5). Thin history widens
step by step and the ticket says which basis was used.
"""
from __future__ import annotations

import pandas as pd


def history_end(cfg: dict) -> pd.Timestamp:
    return pd.Timestamp(cfg["signals"]["history_end"] or cfg["training"]["holdout_start"])


def usable_history(labels: pd.DataFrame, as_of, cfg: dict) -> pd.DataFrame:
    if labels is None or labels.empty:
        return pd.DataFrame()
    cut = min(pd.Timestamp(as_of), history_end(cfg))
    lab = labels[pd.to_datetime(labels["exit_date"]) < cut]
    return lab[lab["return_pct"].notna()]


def _pick(hist: pd.DataFrame, strategy: str, bucket: str, direction: str, cfg: dict):
    o = cfg["signals"]["odds"]
    filters = {"strategy_direction": lambda h: h[(h["strategy"] == strategy) & (h["bucket"] == bucket) &
                                                 (h["direction"] == direction)],
               "strategy": lambda h: h[(h["strategy"] == strategy) & (h["bucket"] == bucket)],
               "bucket": lambda h: h[h["bucket"] == bucket]}
    last = ("none", hist.iloc[0:0])
    for basis in o["widen_order"]:
        rows = filters[basis](hist) if len(hist) else hist
        last = (basis, rows)
        if len(rows) >= o["min_cases"]:
            return basis, rows
    return last


def odds(hist: pd.DataFrame, strategy: str, bucket: str, direction: str, cfg: dict) -> dict:
    o = cfg["signals"]["odds"]
    basis, rows = _pick(hist, strategy, bucket, direction, cfg)
    n = int(len(rows))
    out = {"basis": basis, "n": n, "enough": n >= o["min_cases"], "breakeven": None, "double": None,
           "lose_most": None, "expected_profit_pct": None,
           "fire": {"n": 0, **{f"x{m}": None for m in cfg["labels"]["fire_multiples"]}}}
    if n == 0:
        return out
    r = rows["return_pct"]
    out["breakeven"] = round(float((r > 0).mean()) * 100, 1)
    out["double"] = round(float((rows["outcome"] == "target").mean()) * 100, 1)
    out["lose_most"] = round(float((r <= (o["lose_most_multiple"] - 1) * 100).mean()) * 100, 1)
    out["expected_profit_pct"] = round(float(r.mean()), 2)
    held = rows.dropna(subset=["max_multiple_if_held"])
    out["fire"]["n"] = int(len(held))
    for m in cfg["labels"]["fire_multiples"]:
        out["fire"][f"x{m}"] = round(float((held["max_multiple_if_held"] >= m).mean()) * 100, 1) if len(held) else None
    return out
