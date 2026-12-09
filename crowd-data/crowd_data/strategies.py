"""Pluggable rule strategies. Each one turns a ticker's daily stock history into signals.

A strategy is a function (stock: DataFrame, params: dict) -> DataFrame[date, direction] where direction
is "C" (bullish: buy a call) or "P" (bearish: buy a put). Rules: it may only use rows dated on or before
the signal date (signals are made after that day's close). The look-ahead test checks every registered
strategy. Register with @strategy("name") and enable it in config `strategies.enabled`.

The two stubs below are placeholders until emci's strategies a–g are supplied.
"""
from __future__ import annotations

from typing import Callable

import pandas as pd

REGISTRY: dict[str, Callable[[pd.DataFrame, dict], pd.DataFrame]] = {}


def strategy(name: str):
    def wrap(fn):
        REGISTRY[name] = fn
        return fn
    return wrap


def _empty() -> pd.DataFrame:
    return pd.DataFrame({"date": pd.Series(dtype="datetime64[ns]"), "direction": pd.Series(dtype="string")})


@strategy("stub_volume_breakout")
def volume_breakout(stock: pd.DataFrame, p: dict) -> pd.DataFrame:
    """Close above the prior N-day high on volume >= ratio x the prior N-day average volume. Calls only."""
    s = stock.sort_values("date")
    n = p["lookback_days"]
    prior_high = s["adj_high"].shift(1).rolling(n).max()
    prior_vol = s["adj_volume"].shift(1).rolling(n).mean()
    hit = (s["adj_close"] > prior_high) & (s["adj_volume"] >= p["volume_ratio"] * prior_vol)
    out = s.loc[hit, ["date"]].copy()
    out["direction"] = "C"
    return out.reset_index(drop=True) if len(out) else _empty()


@strategy("stub_trend_continuation")
def trend_continuation(stock: pd.DataFrame, p: dict) -> pd.DataFrame:
    """Fast average crosses the slow one: up = calls, down = puts."""
    s = stock.sort_values("date")
    fast = s["adj_close"].rolling(p["fast_days"]).mean()
    slow = s["adj_close"].rolling(p["slow_days"]).mean()
    above = fast > slow
    cross = above != above.shift(1)
    valid = slow.notna() & slow.shift(1).notna()
    hit = cross & valid
    out = s.loc[hit, ["date"]].copy()
    out["direction"] = above[hit].map({True: "C", False: "P"}).values
    return out.reset_index(drop=True) if len(out) else _empty()


def run_strategies(stock: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    frames = []
    for name in cfg["strategies"]["enabled"]:
        if name not in REGISTRY:
            raise KeyError(f"strategy {name!r} is enabled in config but not registered")
        sig = REGISTRY[name](stock, cfg["strategies"].get(name, {}))
        if len(sig):
            frames.append(sig.assign(strategy=name))
    if not frames:
        return pd.DataFrame(columns=["date", "direction", "strategy"])
    return pd.concat(frames, ignore_index=True)
