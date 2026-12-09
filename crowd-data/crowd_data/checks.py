"""Data checks: coverage, missing trading days, quote quality. Reads the store; never changes it."""
from __future__ import annotations

from datetime import date
from functools import lru_cache
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

from .tiers import TickerStats

OPT_COLS = ["date", "expiry", "strike", "type", "bid", "ask"]


@lru_cache(maxsize=4)
def _calendar(name: str, start: str):
    import exchange_calendars as xc
    return xc.get_calendar(name, start=start)


def trading_days(cfg: dict, start, end) -> pd.DatetimeIndex:
    c = cfg["checks"]
    cal = _calendar(c["calendar"], c["calendar_start"])
    lo = max(pd.Timestamp(start), cal.first_session)
    hi = min(pd.Timestamp(end), cal.last_session)
    return pd.DatetimeIndex(cal.sessions_in_range(lo, hi)).tz_localize(None) if lo <= hi else pd.DatetimeIndex([])


def stock_check(df: pd.DataFrame, cfg: dict) -> dict:
    if df is None or df.empty:
        return {"rows": 0, "first": None, "last": None, "missing_days": None, "missing_pct": None}
    dates = pd.DatetimeIndex(pd.to_datetime(df["date"])).normalize().unique()
    expected = trading_days(cfg, dates.min(), dates.max())
    missing = expected.difference(dates)
    return {"rows": int(len(df)), "first": dates.min().date(), "last": dates.max().date(),
            "missing_days": int(len(missing)),
            "missing_pct": round(100 * len(missing) / len(expected), 2) if len(expected) else 0.0,
            "missing_sample": [str(d.date()) for d in missing[:5]]}


def _stale_rows(df: pd.DataFrame, n: int) -> int:
    """Rows that sit inside a run of >= n consecutive quotes with an unchanged bid and ask on one contract."""
    d = df.sort_values(["expiry", "strike", "type", "date"])
    key = d["expiry"].astype(str) + "|" + d["strike"].astype(str) + "|" + d["type"].astype(str)
    same = (key == key.shift()) & (d["bid"] == d["bid"].shift()) & (d["ask"] == d["ask"].shift())
    run_id = (~same).cumsum()
    sizes = run_id.map(run_id.value_counts())
    return int(((sizes >= n) & d["bid"].notna()).sum())


def option_check(files: list[Path], cfg: dict, window: tuple[str, str]) -> dict:
    """Per source per ticker. Reads only the needed columns, one year file at a time."""
    rows = bid0 = crossed = stale = 0
    days: set = set()
    window_days: set = set()
    exp_per_day = []
    first = last = None
    lo, hi = pd.Timestamp(window[0]), pd.Timestamp(window[1])
    near = cfg["checks"].get("quality_near_money_pct")   # dial: zero bids/crossed quotes counted near the money only
    q_rows = 0
    for f in files:
        has_u = "underlying_close" in pq.read_schema(f).names
        cols = OPT_COLS + (["underlying_close"] if near is not None and has_u else [])
        df = pq.read_table(f, columns=cols).to_pandas()
        if df.empty:
            continue
        rows += len(df)
        q = df
        if near is not None and has_u:     # no underlying price in the file: every strike counts (old behaviour)
            u = pd.to_numeric(df["underlying_close"], errors="coerce")
            q = df[u.notna() & ((df["strike"] / u - 1).abs() * 100 <= near)]
        q_rows += len(q)
        bid0 += int((q["bid"] == 0).sum())
        crossed += int((q["ask"] < q["bid"]).sum())
        stale += _stale_rows(df, cfg["checks"]["stale_quote_days"])
        d = pd.to_datetime(df["date"])
        days |= set(d.unique())
        window_days |= set(d[(d >= lo) & (d < hi)].unique())
        exp_per_day.append(df.groupby("date")["expiry"].nunique())
        first = min(first, d.min()) if first is not None else d.min()
        last = max(last, d.max()) if last is not None else d.max()
    if not rows:
        return {"rows": 0}
    epd = pd.concat(exp_per_day)
    pct = lambda x: round(100 * x / rows, 2)
    qpct = lambda x: round(100 * x / q_rows, 2) if q_rows else 0.0
    return {"rows": rows, "first": first.date(), "last": last.date(), "days": len(days),
            "days_in_training_window": len(window_days), "expiries_per_day_median": float(epd.median()),
            "bid0_pct": qpct(bid0), "crossed_pct": qpct(crossed), "stale_pct": pct(stale),
            "quality_rows": q_rows, "quality_near_money_pct": near}


def ticker_stats(ticker: str, stock: dict, options: dict[str, dict]) -> TickerStats:
    window_days = max([o.get("days_in_training_window", 0) for o in options.values()] or [0])
    return TickerStats(ticker, stock["first"], stock["last"], window_days, stock["missing_pct"] or 0.0)


def check_all(cfg: dict, data_root: Path, tickers: list[str]) -> dict:
    store = data_root / "store"
    t = cfg["training"]
    window = (t["window_start"], t["holdout_start"])         # holdout excluded from the training-window count
    out = {}
    for tk in tickers:
        sp = store / "stocks" / f"{tk}.parquet"
        stock = stock_check(pd.read_parquet(sp) if sp.exists() else None, cfg)
        options = {}
        for src in cfg["options_schema_source_priority"]:
            d = store / "options" / src / tk
            files = sorted(d.glob("*.parquet")) if d.exists() else []
            if files:
                options[src] = option_check(files, cfg, window)
        ep = store / "earnings" / f"{tk}.parquet"
        earnings = len(pd.read_parquet(ep)) if ep.exists() else 0
        out[tk] = {"stock": stock, "options": options, "earnings_rows": earnings}
    return out
