"""Split- and dividend-adjusted OHLCV built from raw prices plus split and dividend tables.

Backward adjustment: every price BEFORE an event's ex-date is multiplied by that event's factor.
  split  (to_factor-for-1, e.g. NVDA 10:1 on 2024-06-10): factor = for_factor / to_factor; volume divided by it
  dividend D on ex-date E: factor = 1 - D / (raw close on the last trading day before E)
Raw columns are kept: option strikes are unadjusted, so option joins use the raw close.
"""
from __future__ import annotations

import pandas as pd

PRICE_COLS = ("open", "high", "low", "close")


def _event_factors(dates: pd.DatetimeIndex, events: pd.DataFrame) -> pd.Series:
    """Cumulative factor for each trading date: product of factors of events dated after it."""
    f = pd.Series(1.0, index=dates)
    for ex_date, factor in zip(events["ex_date"], events["factor"]):
        f[dates < ex_date] *= factor
    return f


def adjust(ohlcv: pd.DataFrame, splits: pd.DataFrame, dividends: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """Returns (frame with raw + adj_* columns and the two factor columns, notes)."""
    notes: list[str] = []
    df = ohlcv.copy()
    df["date"] = pd.to_datetime(df["date"])
    df = df.sort_values("date").drop_duplicates("date", keep="last").reset_index(drop=True)
    for c in (*PRICE_COLS, "volume"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    dates = pd.DatetimeIndex(df["date"])

    s = splits.copy()
    if not s.empty:
        s["ex_date"] = pd.to_datetime(s["ex_date"])
        s["factor"] = pd.to_numeric(s["for_factor"]) / pd.to_numeric(s["to_factor"])
        bad = ~(s["factor"] > 0)
        if bad.any():
            notes.append(f"ignored {int(bad.sum())} split rows with a zero or missing factor")
            s = s[~bad]
    split_f = _event_factors(dates, s if not s.empty else pd.DataFrame({"ex_date": [], "factor": []}))

    d = dividends.copy()
    div_rows = []
    if not d.empty:
        d["ex_date"] = pd.to_datetime(d["ex_date"])
        close = pd.Series(df["close"].values, index=dates)
        split_days = set(s["ex_date"]) if not s.empty else set()
        for ex, amt in zip(d["ex_date"], pd.to_numeric(d["amount"])):
            prior = close[close.index < ex].dropna()
            if prior.empty or not amt or amt <= 0:
                continue
            if ex in split_days:
                notes.append(f"dividend and split on the same day {ex.date()}: dividend skipped, check by hand")
                continue
            factor = 1 - amt / prior.iloc[-1]
            if not 0 < factor < 1:
                notes.append(f"dividend {amt} on {ex.date()} vs close {prior.iloc[-1]}: implausible, skipped")
                continue
            div_rows.append({"ex_date": ex, "factor": factor})
    div_f = _event_factors(dates, pd.DataFrame(div_rows, columns=["ex_date", "factor"]))

    df["split_factor"] = split_f.values
    df["div_factor"] = div_f.values
    total = df["split_factor"] * df["div_factor"]
    for c in PRICE_COLS:
        df[f"adj_{c}"] = df[c] * total
    df["adj_volume"] = df["volume"] / df["split_factor"]
    return df, notes
