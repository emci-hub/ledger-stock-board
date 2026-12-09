"""Check-only comparison of our adjusted closes against an independent reference.

Reference order: lambdaclass underlying file (SPY/QQQ/IWM) if it has an adjusted close, else yfinance.
Nothing from the reference is stored or used as a feature; only the gap report is written.
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

# reference(ticker, dates) -> Series of adjusted closes indexed by date (missing dates simply absent)
Reference = Callable[[str, list[pd.Timestamp]], pd.Series]


def lambdaclass_reference(data_root: Path) -> Reference:
    def ref(ticker: str, dates: list[pd.Timestamp]) -> pd.Series:
        p = data_root / "raw" / "lambdaclass" / f"{ticker}_underlying.parquet"
        if not p.exists():
            return pd.Series(dtype=float)
        u = pd.read_parquet(p).rename(columns=str.lower)
        col = next((c for c in ("adjusted_close", "adj_close", "adjclose") if c in u.columns), None)
        if col is None:
            return pd.Series(dtype=float)
        s = pd.Series(pd.to_numeric(u[col], errors="coerce").values, index=pd.to_datetime(u["date"]).values)
        return s.reindex(dates).dropna()
    return ref


def backup_reference(data_root: Path, source: str) -> Reference:
    """Another vendor's copy of the same ticker (store/stocks_backup/<source>/), e.g. DoltHub beside Twelve Data."""
    def ref(ticker: str, dates: list[pd.Timestamp]) -> pd.Series:
        p = data_root / "store" / "stocks_backup" / source / f"{ticker}.parquet"
        if not p.exists():
            return pd.Series(dtype=float)
        u = pd.read_parquet(p, columns=["date", "adj_close"])
        s = pd.Series(u["adj_close"].values, index=pd.to_datetime(u["date"]).values)
        return s.reindex(dates).dropna()
    return ref


def yfinance_reference() -> Reference | None:
    try:
        import yfinance as yf
    except ImportError:
        return None

    def ref(ticker: str, dates: list[pd.Timestamp]) -> pd.Series:
        lo, hi = min(dates), max(dates) + pd.Timedelta(days=1)
        h = yf.Ticker(ticker).history(start=lo, end=hi, auto_adjust=True)
        if h.empty:
            return pd.Series(dtype=float)
        h.index = pd.to_datetime(h.index).tz_localize(None).normalize()
        return h["Close"].reindex(dates).dropna()
    return ref


def sample_dates(df: pd.DataFrame, n: int, seed: int) -> list[pd.Timestamp]:
    rng = np.random.default_rng(seed)
    dates = pd.to_datetime(df["date"]).sort_values().unique()
    take = min(n, len(dates))
    return sorted(pd.Timestamp(d) for d in rng.choice(dates, size=take, replace=False))


def check_ticker(df: pd.DataFrame, ticker: str, refs: list[tuple[str, Reference]], cfg: dict) -> list[dict]:
    c = cfg["crosscheck"]
    dates = sample_dates(df, c["dates_per_ticker"], c["random_seed"])
    ours = pd.Series(df["adj_close"].values, index=pd.to_datetime(df["date"]).values)
    for name, ref in refs:
        theirs = ref(ticker, dates)
        if theirs.empty:
            continue
        rows = []
        for d, v in theirs.items():
            mine = ours.get(d)
            gap = abs(mine / v - 1) * 100 if mine and v else None
            rows.append({"ticker": ticker, "date": d, "ours": mine, "reference": v, "reference_name": name,
                         "gap_pct": gap, "flag": gap is not None and gap > c["max_gap_pct"]})
        return rows
    return [{"ticker": ticker, "date": None, "ours": None, "reference": None, "reference_name": "none",
             "gap_pct": None, "flag": False}]
