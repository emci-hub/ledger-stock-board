"""Small synthetic stocks and lean chains for the Edge Method v2 tests."""
import copy

import numpy as np
import pandas as pd

from crowd_data.config import load_config

BASE = load_config()


def cfg_on(*parts, **over):
    c = copy.deepcopy(BASE)
    for p in parts:
        c["edge_v2"][p]["enabled"] = True
    for k, v in over.items():
        part, key = k.split("__")
        c["edge_v2"][part][key] = v
    return c


def stock(n=900, start="2019-01-02", seed=1, drift=0.0004, vol=0.02, closes=None):
    dates = pd.bdate_range(start, periods=n)
    if closes is None:
        rng = np.random.default_rng(seed)
        closes = 100 * np.exp(np.cumsum(rng.normal(drift, vol, n)))
    closes = np.asarray(closes, dtype="float64")
    return pd.DataFrame({"date": dates, "close": closes, "adj_close": closes, "adj_volume": np.full(n, 1e6),
                         "volume": np.full(n, 1e6)})


def chain(stk, expiries_dte=(20, 34, 48), spread=0.1, iv=0.3, strikes=(0.9, 1.1), step=2.5):
    """Per day: monthly-style expiries fixed in calendar time so the same contract is quoted day after day."""
    rows = []
    d0 = stk["date"].iloc[0]
    for d, c in zip(stk["date"], stk["close"]):
        for dte in expiries_dte:
            # roll a fixed expiry calendar: expiries every 14 days from d0; pick the one nearest d + dte
            k = round(((d + pd.Timedelta(days=dte)) - d0).days / 14)
            exp = d0 + pd.Timedelta(days=14 * k)
            if exp <= d:
                continue
            for strike in np.arange(np.ceil(c * strikes[0] / step), np.floor(c * strikes[1] / step) + 1) * step:
                for t in ("C", "P"):
                    rows.append({"date": d, "expiry": exp, "strike": float(strike), "type": t,
                                 "bid": 2.0, "ask": 2.0 + spread, "iv": iv, "delta": 0.5 if t == "C" else -0.5})
    return pd.DataFrame(rows).drop_duplicates(["date", "expiry", "strike", "type"])
