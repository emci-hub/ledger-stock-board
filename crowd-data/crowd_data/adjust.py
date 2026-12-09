"""Split- and dividend-adjusted OHLCV built from raw prices plus split and dividend tables.

Backward adjustment: every price BEFORE an event's ex-date is multiplied by that event's factor.
  split  (to_factor-for-1, e.g. NVDA 10:1 on 2024-06-10): factor = for_factor / to_factor; volume divided by it
  dividend D on ex-date E: factor = 1 - D / (raw close on the last trading day before E)
Raw columns are kept: option strikes are unadjusted, so option joins use the raw close.

Split tables can be wrong (the same split listed twice on different dates, a "5-for-1" stored as 4 extra
shares, a reverse split missing). So a listed split is used only if the raw prices actually jump by that
ratio on its ex-date (clean_splits). Twelve Data's own adjusted series give a second, table-free way:
factors_from_adjusted() reads the factor straight off adjusted / raw.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

PRICE_COLS = ("open", "high", "low", "close")


def _event_factors(dates: pd.DatetimeIndex, events: pd.DataFrame) -> pd.Series:
    """Cumulative factor for each trading date: product of factors of events dated after it."""
    f = pd.Series(1.0, index=dates)
    for ex_date, factor in zip(events["ex_date"], events["factor"]):
        f[dates < ex_date] *= factor
    return f


def clean_splits(dates: pd.DatetimeIndex, close: pd.Series, s: pd.DataFrame, tolerance_pct: float) -> tuple[pd.DataFrame, list[str]]:
    """Keep only listed splits the raw prices confirm. s has ex_date + factor; close is indexed by dates (sorted).
    A split dated outside the price history changes nothing and is kept as is."""
    notes: list[str] = []
    if s.empty or len(dates) < 2:
        return s, notes
    keep, seen = [], set()
    tol = math.log(1 + tolerance_pct / 100)
    for i, row in s.sort_values("ex_date").iterrows():
        pos = dates.searchsorted(row["ex_date"])          # first trading day on/after the ex-date
        if pos == 0 or pos >= len(dates):
            keep.append(i)
            continue
        key = (pos, round(row["factor"], 6))
        if key in seen:
            notes.append(f"split x{1 / row['factor']:g} on {row['ex_date'].date()} listed twice: duplicate ignored")
            continue
        before, on = close.iloc[pos - 1], close.iloc[pos]
        observed = before / on if on and on > 0 else float("nan")
        if not (observed > 0) or abs(math.log(observed * row["factor"])) > tol:
            notes.append(f"split x{1 / row['factor']:g} on {row['ex_date'].date()} not seen in prices "
                         f"(close moved x{observed:.3g}): ignored")
            continue
        seen.add(key)
        keep.append(i)
    return s.loc[keep], notes


def _snap_steps(r: pd.Series, step_pct: float) -> pd.Series:
    """Adjusted/raw ratio -> clean step function: a new step starts where the ratio moves by more than step_pct;
    each step takes its median (removes rounding noise in the vendor's adjusted prices)."""
    vals = r.to_numpy(dtype=float)
    out = np.empty_like(vals)
    start = 0
    for i in range(1, len(vals) + 1):
        if i == len(vals) or abs(vals[i] / vals[start] - 1) * 100 > step_pct:
            out[start:i] = np.median(vals[start:i])
            start = i
    return pd.Series(out, index=r.index)


def factors_from_adjusted(raw: pd.DataFrame, by_splits: pd.DataFrame, by_all: pd.DataFrame,
                          step_pct: float) -> tuple[pd.DataFrame, list[str]]:
    """Vendor's own adjusted closes -> per-date split_factor and div_factor (adj = raw * factor).
    raw / by_splits / by_all: frames with date + close (raw, split-adjusted, split+dividend-adjusted)."""
    notes: list[str] = []
    raw = raw.assign(date=pd.to_datetime(raw["date"])).drop_duplicates("date", keep="last").sort_values("date")
    idx = pd.DatetimeIndex(raw["date"])
    rc = pd.Series(pd.to_numeric(raw["close"], errors="coerce").values, index=idx)

    def ratio(adj: pd.DataFrame) -> pd.Series:
        a = pd.Series(pd.to_numeric(adj["close"], errors="coerce").values, index=pd.to_datetime(adj["date"]))
        a = a[~a.index.duplicated(keep="last")]
        r = (a.reindex(idx) / rc).replace([np.inf, -np.inf], np.nan)
        r = r.where(r > 0)
        return r.ffill().bfill().fillna(1.0)

    split_f = _snap_steps(ratio(by_splits), step_pct)
    total = ratio(by_all)
    div_f = (total / split_f).clip(upper=1.0)
    steps = split_f[split_f.ne(split_f.shift())].iloc[1:]
    for d, f in steps.items():
        prev = split_f[split_f.index < d].iloc[-1]
        notes.append(f"split x{f / prev:.4g} on {d.date()} (from Twelve Data)")
    if abs(split_f.iloc[-1] - 1) > step_pct / 100:
        notes.append(f"latest split factor is {split_f.iloc[-1]:.4g}, not 1: check by hand")
    return pd.DataFrame({"split_factor": split_f.values, "div_factor": div_f.values}, index=idx), notes


def adjust(ohlcv: pd.DataFrame, splits: pd.DataFrame, dividends: pd.DataFrame,
           factors: pd.DataFrame | None = None, tolerance_pct: float | None = None) -> tuple[pd.DataFrame, list[str]]:
    """Returns (frame with raw + adj_* columns and the two factor columns, notes).
    factors (from factors_from_adjusted, indexed by date) replaces the split/dividend tables when given.
    tolerance_pct: how far a listed split's price jump may be off before it is ignored (None = trust the table)."""
    notes: list[str] = []
    df = ohlcv.copy()
    df["date"] = pd.to_datetime(df["date"])
    df = df.sort_values("date").drop_duplicates("date", keep="last").reset_index(drop=True)
    for c in (*PRICE_COLS, "volume"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    dates = pd.DatetimeIndex(df["date"])

    if factors is not None:
        f = factors.reindex(dates).ffill().bfill().fillna(1.0)
        df["split_factor"] = f["split_factor"].values
        df["div_factor"] = f["div_factor"].values
        return _finish(df), notes

    s = splits.copy()
    if not s.empty:
        s["ex_date"] = pd.to_datetime(s["ex_date"])
        s["factor"] = pd.to_numeric(s["for_factor"]) / pd.to_numeric(s["to_factor"])
        bad = ~(s["factor"] > 0)
        if bad.any():
            notes.append(f"ignored {int(bad.sum())} split rows with a zero or missing factor")
            s = s[~bad]
        if tolerance_pct is not None:
            s, more = clean_splits(dates, pd.Series(df["close"].values, index=dates), s, tolerance_pct)
            notes += more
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
    return _finish(df), notes


def _finish(df: pd.DataFrame) -> pd.DataFrame:
    total = df["split_factor"] * df["div_factor"]
    for c in PRICE_COLS:
        df[f"adj_{c}"] = df[c] * total
    df["adj_volume"] = df["volume"] / df["split_factor"]
    return df
