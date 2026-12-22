"""Ticker personality, Calm or Mover (PROJECT_CONTEXT section 2c), from numbers knowable on the day.
It describes the ticker; it never decides a trade."""
from __future__ import annotations

import numpy as np
import pandas as pd


def _atm_iv(chain: pd.DataFrame, und: float) -> float | None:
    c = chain[chain["iv"].notna()] if "iv" in chain else chain.iloc[0:0]
    if c.empty or und is None or pd.isna(und):
        return None
    return float(c.loc[(c["strike"] - und).abs().idxmin(), "iv"])


def iv_rank_pct(past: pd.Series, today: float) -> float | None:
    """True IV Rank: where today's IV sits between the past year's low and high, 0-100. (IV - low) / (high - low).
    None when there is no range to measure against."""
    if past is None or len(past) < 2:
        return None
    lo, hi = float(min(past.min(), today)), float(max(past.max(), today))
    return round((today - lo) / (hi - lo) * 100, 1) if hi > lo else None


def iv_percentile_pct(past: pd.Series, today: float) -> float | None:
    """IV Percentile: share (%) of the past days whose IV was lower than today's. A different number from IV Rank. `past` holds the days before today."""
    if past is None or len(past) < 1:
        return None
    return round(float((past < today).mean() * 100), 1)


def personality(stock: pd.DataFrame, options: pd.DataFrame, as_of, cfg: dict) -> dict:
    p = cfg["signals"]["personality"]
    as_of = pd.Timestamp(as_of)
    s = stock.assign(date=pd.to_datetime(stock["date"])).sort_values("date")
    s = s[s["date"] <= as_of]
    out = {"label": None, "daily_range_pct": None, "realized_move_pct": None, "implied_move_pct": None,
           "move_gap_pct": None, "iv": None, "iv_rank_pct": None, "iv_percentile_pct": None}
    if len(s) < p["range_days"] + 1:
        return out
    w = s.tail(p["range_days"] + 1)
    out["daily_range_pct"] = round(float(((w["adj_high"] - w["adj_low"]) / w["adj_close"]).iloc[1:].mean() * 100), 2)
    realized = float(np.log(w["adj_close"] / w["adj_close"].shift(1)).std() * 100)
    out["realized_move_pct"] = round(realized, 2)
    out["label"] = "Mover" if realized >= p["mover_daily_move_pct"] else "Calm"
    if options is not None and len(options):
        o = options.assign(date=pd.to_datetime(options["date"]))
        o = o[(o["date"] <= as_of) & (o["date"] > as_of - pd.Timedelta(days=int(p["iv_rank_days"] * 365 / 252)))]
        close = s.set_index("date")["close"]
        ivs = {}
        for d, g in o.groupby("date"):
            und = g["underlying_close"].dropna().iloc[0] if g["underlying_close"].notna().any() else close.get(d)
            v = _atm_iv(g, und)
            if v is not None:
                ivs[d] = v
        if as_of in ivs:
            today = ivs[as_of]
            out["iv"] = round(today, 4)
            out["implied_move_pct"] = round(today / np.sqrt(252) * 100, 2)
            out["move_gap_pct"] = round(out["realized_move_pct"] - out["implied_move_pct"], 2)
            past = pd.Series(ivs).sort_index()
            before = past[past.index < as_of]
            out["iv_rank_pct"] = iv_rank_pct(past, today)            # true IV Rank, (IV - low) / (high - low)
            out["iv_percentile_pct"] = iv_percentile_pct(before, today) if len(past) > 1 else None
    return out
