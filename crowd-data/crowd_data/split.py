"""Time-based split. No shuffling, and the locked holdout never appears in any set.

train: labels whose EXIT is before test_start (so no training label overlaps the test period)
test:  signals from test_start whose exit is before holdout_start
Anything touching the holdout is dropped here, before any model sees it.
"""
from __future__ import annotations

import pandas as pd


def time_split(df: pd.DataFrame, cfg: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    test_start = pd.Timestamp(cfg["split"]["test_start"])
    holdout = pd.Timestamp(cfg["training"]["holdout_start"])
    window = pd.Timestamp(cfg["training"]["window_start"])
    d = df[df["exit_date"].notna()]
    d = d[(d["signal_date"] >= window) & (d["exit_date"] < holdout) & (d["signal_date"] < holdout)]
    train = d[d["exit_date"] < test_start]
    test = d[d["signal_date"] >= test_start]
    return train.sort_values("signal_date"), test.sort_values("signal_date")
