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
# Library files stamped with an older basis are redone on the next run (raw downloads are reused, so it's cheap).
# v2 (2026-12-09): spin-offs in a vendor's split series no longer scale volume.
# v3 (2026-12-09): dividends Twelve Data didn't rescale for a later split are scaled back.
# v4 (2026-12-09): that fix only for big events with dividends close by on both sides (WDC was wrongly scaled).
VENDOR_BASIS = "vendor_factors_v4"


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


def is_split_ratio(r: float, max_den: int, tol_pct: float) -> bool:
    """True when r (or 1/r) is a whole-number fraction like 2, 3/2, 10 or 1/10. Twelve Data also folds spin-offs
    into its split-adjusted series (WDC x1.323 for SanDisk, DELL x1.973 for VMware): those ratios aren't fractions."""
    x = r if r >= 1 else 1 / r
    return any(abs(round(x * m) / m / x - 1) * 100 <= tol_pct for m in range(1, max_den + 1))


def _fix_unscaled_dividends(pure_div: pd.Series, split_f: pd.Series, rc: pd.Series, events: list[tuple],
                            chk: dict, notes: list[str]) -> pd.Series:
    """Twelve Data sometimes applies dividends paid before a recent split at their old per-share amount against
    split-adjusted prices, so each looks k times too big (2026-12-09 cross-check: KLAC 10:1 split 2026-06 -> 2017
    prices 3.5x low; APH 2:1 2026-09 -> 20% low). Test: in split-adjusted dollars a company's dividend is about the
    same on both sides of a split. If the dividends just before look about k times the ones just after, divide them
    by k. Only for big events (k >= min_ratio) with dividends close in time on both sides: WDC's x1.323 spin-off
    sat between a 2020 dividend and a much smaller 2025 one, which is a real dividend cut, not a vendor slip."""
    min_drop_pct, compare_n = chk["min_drop_pct"], chk["compare_count"]
    window = pd.Timedelta(days=chk["window_days"])
    tol = math.log(1 + chk["tolerance_pct"] / 100)
    idx = pure_div.index
    prev, cur = pure_div.shift(1), pure_div
    drop = 1 - prev / cur                                         # dividend fraction taken out on each ex-date
    ev = drop[(drop * 100 > min_drop_pct)].dropna()
    if ev.empty:
        return pure_div
    f = ev.copy()
    pos = idx.get_indexer(f.index)
    amount = pd.Series([f.iloc[j] * rc.iloc[p - 1] * split_f.iloc[p - 1] for j, p in enumerate(pos)], index=f.index)
    changed = False
    for d, k in sorted(events, key=lambda e: e[0], reverse=True):  # latest split first; earlier ones see the fix
        if k <= 0 or abs(math.log(k)) < math.log(chk["min_ratio"]):
            continue
        before = amount[(amount.index < d) & (amount.index >= d - window)].tail(compare_n)
        after = amount[(amount.index >= d) & (amount.index <= d + window)].head(compare_n)
        if before.empty or after.empty:
            continue
        r = before.median() / after.median()
        if r > 0 and abs(math.log(r / k)) <= tol:
            f[f.index < d] /= k
            amount[amount.index < d] /= k
            changed = True
            notes.append(f"dividends before the x{k:.4g} event on {d.date()} were {r:.3g}x too big in Twelve Data's "
                         "adjusted prices: scaled back")
    if not changed:
        return pure_div                                           # untouched: no rounding noise added
    # Rebuild from the corrected events, keeping the vendor's own small day-to-day ratio drift out of it.
    fixed = pd.Series(1.0, index=idx)
    for d, x in f.items():
        fixed[idx < d] *= (1 - x)
    return fixed


def factors_from_adjusted(raw: pd.DataFrame, by_splits: pd.DataFrame, by_all: pd.DataFrame,
                          step_pct: float, max_den: int = 10, tol_pct: float = 0.05,
                          div_check: dict | None = None) -> tuple[pd.DataFrame, list[str]]:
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
    if abs(split_f.iloc[-1] - 1) > step_pct / 100:
        notes.append(f"latest split factor is {split_f.iloc[-1]:.4g}, not 1: check by hand")
    # Keep only real splits (whole-number ratios) in split_factor, which also scales volume. Anything else in
    # the vendor's split series is a spin-off or similar: it stays in the price adjustment (div_factor), never volume.
    true_split = pd.Series(1.0, index=idx)
    steps = split_f[split_f.ne(split_f.shift())].iloc[1:]
    events = []
    for d, f in steps.items():
        r = f / split_f[split_f.index < d].iloc[-1]
        events.append((d, r))
        if is_split_ratio(r, max_den, tol_pct):
            true_split[idx < d] /= r
            notes.append(f"split x{r:.4g} on {d.date()} (from Twelve Data)")
        else:
            notes.append(f"spin-off or other event x{r:.4g} on {d.date()} (from Twelve Data): prices adjusted, volume not")
    pure_div = (total / split_f).clip(upper=1.0)                  # dividends only, as the vendor applied them
    if div_check and events:
        pure_div = _fix_unscaled_dividends(pure_div, split_f, rc, events, div_check, notes)
    div_f = (pure_div * split_f / true_split).clip(upper=1.0)      # + spin-offs (price-only events)
    return pd.DataFrame({"split_factor": true_split.values, "div_factor": div_f.values}, index=idx), notes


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


def spinoff_factors(parent: pd.DataFrame, child: pd.DataFrame | None, event: dict, search_days: int) -> tuple[pd.Series | None, str]:
    """One spin-off -> per-date factor for the parent (1.0 on/after the ex-date), like a dividend paid in shares:
    factor = 1 - ratio * child's first raw close on/after ex_date / parent's last raw close before ex_date.
    parent/child: store frames (date, close, div_factor). Returns (None, reason) when it can't be done honestly."""
    ex = pd.Timestamp(event["ex_date"])
    dates = pd.DatetimeIndex(pd.to_datetime(parent["date"]))
    if child is None or child.empty:
        return None, f"spin-off {event['child']} on {ex.date()}: no {event['child']} prices in the store, not adjusted"
    cd = pd.Series(pd.to_numeric(child["close"]).values, index=pd.to_datetime(child["date"])).dropna()
    pc = pd.Series(pd.to_numeric(parent["close"]).values, index=dates).dropna()
    # Filings give the distribution date; the exchange's ex-date can be a day either side. Try the trading days
    # near it and keep the one where the parent's own drop best matches the value handed out.
    best = None
    win = pd.Timedelta(days=search_days)
    for day in pc.index[(pc.index >= ex - win) & (pc.index <= ex + win)]:
        child_px, prev_px = cd[cd.index >= day], pc[pc.index < day]
        if child_px.empty or prev_px.empty:
            continue
        f = 1 - event["ratio"] * child_px.iloc[0] / prev_px.iloc[-1]
        if not 0 < f < 1:
            continue
        miss = abs(math.log((pc[day] / prev_px.iloc[-1]) / f))
        if best is None or miss < best[0]:
            best = (miss, day, f)
    if best is None:
        return None, f"spin-off {event['child']} near {ex.date()}: no usable prices, not adjusted"
    _, ex, f = best
    if "div_factor" in parent.columns:                      # vendor's own adjusted series already took it out?
        dv = pd.Series((parent["div_factor"] * parent.get("split_factor", 1.0)).values, index=dates)
        before, on = dv[dv.index < ex].iloc[-1], dv[dv.index >= ex].iloc[0]
        if before / on < 1 - (1 - f) / 2:
            return None, f"spin-off {event['child']} on {ex.date()}: already in the vendor's adjustment"
    s = pd.Series(1.0, index=dates)
    s[dates < ex] = f
    return s, f"spin-off {event['child']} on {ex.date()}: factor {f:.4f}"


def apply_spinoffs(store_dir, spinoffs: dict, search_days: int, log=print) -> dict:
    """Rewrite each parent's store file with a spinoff_factor column (recomputed from scratch, so running it
    again changes nothing) and adj_* = raw * split_factor * div_factor * spinoff_factor."""
    from pathlib import Path
    store_dir = Path(store_dir)
    out = {}
    for parent, events in (spinoffs or {}).items():
        p = store_dir / f"{parent}.parquet"
        if not p.exists():
            continue
        df = pd.read_parquet(p)
        total = pd.Series(1.0, index=pd.DatetimeIndex(pd.to_datetime(df["date"])))
        notes = []
        for ev in events:
            cp = store_dir / f"{ev['child']}.parquet"
            f, note = spinoff_factors(df, pd.read_parquet(cp) if cp.exists() else None, ev, search_days)
            notes.append(note)
            if f is not None:
                total *= f
        df["spinoff_factor"] = total.values
        all_f = df["split_factor"] * df["div_factor"] * df["spinoff_factor"]
        for c in PRICE_COLS:
            df[f"adj_{c}"] = df[c] * all_f
        tmp = p.with_suffix(".tmp")
        df.to_parquet(tmp, index=False)
        tmp.replace(p)
        out[parent] = notes
        log(f"{parent}: " + "; ".join(notes))
    return out
