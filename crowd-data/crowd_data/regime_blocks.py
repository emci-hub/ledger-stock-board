"""Regime blocks (COVID, rate shock, tariff war) as parent states. Start dated as it happened; end by a fixed rule written before results:
first session the benchmark closes back within `recover_within` of its highest close in the `pre_start_sessions` before the start, AFTER it
has first closed more than `recover_within` below that peak (amendment 4), or the session cap. Blocks may overlap. The AI race is the primary era (a filter), not a covariate."""
from __future__ import annotations

import numpy as np
import pandas as pd


def settings(cfg: dict) -> dict:
    return cfg["driver_lab"]["regime_blocks"]


def build(bench: pd.DataFrame | None, cfg: dict) -> pd.DataFrame:
    """One row per benchmark session: date plus a 0/1 column per block. Empty frame when the benchmark is missing."""
    S = settings(cfg)
    if bench is None or bench.empty:
        return pd.DataFrame(columns=["date"] + [b["name"] for b in S["blocks"]])
    b = bench.assign(date=pd.to_datetime(bench["date"])).sort_values("date").reset_index(drop=True)
    close = b["adj_close"].astype("float64").to_numpy()
    dates = b["date"]
    out = pd.DataFrame({"date": dates})
    for blk in S["blocks"]:
        flag = np.zeros(len(b))
        i0 = int(dates.searchsorted(pd.Timestamp(blk["start"])))
        if i0 >= len(b) or i0 < 1:
            out[blk["name"]] = flag
            continue
        peak = np.nanmax(close[max(0, i0 - S["pre_start_sessions"]):i0])
        end = min(len(b) - 1, i0 + int(blk["cap_sessions"]))
        fell = False                                  # recovery only counts after the benchmark first closed more than recover_within below the peak
        for j in range(i0, end + 1):
            flag[j] = 1.0
            if close[j] < peak * (1 - S["recover_within"]):
                fell = True
            elif fell:
                break
        out[blk["name"]] = flag
    return out


def spans(blocks: pd.DataFrame, cfg: dict) -> list[dict]:
    """[{name, label, start, end}] for the chart; end = last flagged session (None if still running at the last session)."""
    S = settings(cfg)
    res = []
    for blk in S["blocks"]:
        if blk["name"] not in blocks or not len(blocks):
            continue
        on = blocks[blocks[blk["name"]] > 0]
        if on.empty:
            continue
        running = bool(blocks.iloc[-1][blk["name"]] > 0)
        res.append({"name": blk["name"], "label": blk["label"], "start": str(on["date"].iloc[0].date()),
                    "end": None if running else str(on["date"].iloc[-1].date())})
    p = S["primary_era"]
    res.append({"name": p["name"], "label": p["label"], "start": p["start"], "end": None})
    return res
