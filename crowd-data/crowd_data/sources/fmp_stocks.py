"""Fallback stock-price vendor: Financial Modeling Prep (the site's FMP_API_KEY), used when Twelve Data's research
budget is used up. Same three series as Twelve Data, so the same factor maths applies (adjust.factors_from_adjusted):
  none   -> /stable/historical-price-eod/non-split-adjusted
  splits -> /stable/historical-price-eod/full              (split-adjusted)
  all    -> /stable/historical-price-eod/dividend-adjusted (split + dividend adjusted)
Its own research slice (config fmp.daily_budget) leaves the site's discovery calls alone. The free plan's symbol
coverage and history depth are unverified here: test with `python crowd-data\\fetch.py stocks-fmp --tickers NVDA`.
"""
from __future__ import annotations

import os
from datetime import date
from pathlib import Path

import pandas as pd
import requests

from .twelvedata_stocks import Budget, Vendor

SOURCE = "fmp"
PATHS = {"none": "historical-price-eod/non-split-adjusted", "splits": "historical-price-eod/full",
         "all": "historical-price-eod/dividend-adjusted"}
COLS = ("open", "high", "low", "close")


def http_series(cfg: dict):
    f = cfg["fmp"]
    key = os.environ.get(f["key_env"], "")
    if not key:
        return None

    def get(symbol: str, start: date, end: date, adjust: str = "none"):
        r = requests.get(f"{f['api']}/{PATHS[adjust]}", timeout=cfg["download"]["timeout_seconds"],
                         params={"symbol": symbol, "from": str(start), "to": str(end), "apikey": key})
        try:
            return r.json()
        except ValueError:
            return {"Error Message": f"HTTP {r.status_code}: {r.text[:120]}"}

    return get


def to_rows(body, ticker: str) -> pd.DataFrame:
    if isinstance(body, dict):
        raise IOError(f"FMP: {body.get('Error Message') or body.get('message') or body}")
    v = pd.DataFrame(body or [])
    if v.empty:
        return pd.DataFrame(columns=["date", "act_symbol", *COLS, "volume"])
    out = pd.DataFrame({"date": v["date"], "act_symbol": ticker})
    for c in COLS:                                 # plain names, or adjOpen/adjClose on the adjusted endpoints
        src = c if c in v.columns else "adj" + c.capitalize()
        out[c] = pd.to_numeric(v[src], errors="coerce") if src in v.columns else pd.NA
    out["volume"] = pd.to_numeric(v.get("volume"), errors="coerce")
    return out.sort_values("date").reset_index(drop=True)


def vendor(cfg: dict, data_root: Path, today: date | None = None) -> Vendor | None:
    """None when FMP_API_KEY isn't set: then there is simply no fallback."""
    series = http_series(cfg)
    if series is None:
        return None
    return Vendor(SOURCE, series, to_rows, Budget(cfg, data_root / "raw" / SOURCE / "usage.json", today=today,
                                                   section="fmp"))
