"""Market weather (Amendment 4, Test 2): what the market looked like AT the New York open, strictly as-of 7:30 AM Calgary (9:30 AM New York).
Contains the opening gap and prior-close information only: nothing after the open. No futures. Missing stays NaN, never 0.
Columns per date t: spy_gap qqq_gap smh_gap (open_t / close_t-1 - 1), vix_prev, vix_chg1 (prior close and its 1-day change), breadth_above20 (share of the
universe above its own 20-session mean at the PRIOR close), breadth_gap_up (share gapping up at the open), wx_composite (mean of the three index gaps)."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

WEATHER_COLUMNS = ["spy_gap", "qqq_gap", "smh_gap", "vix_prev", "vix_chg1", "breadth_above20", "breadth_gap_up", "wx_composite", "wx_missing"]


def settings(cfg: dict) -> dict:
    return cfg["league"]["phase2"]["weather"]


def load_bars(root: Path, ticker: str) -> pd.DataFrame | None:
    p = Path(root) / "store" / "stocks" / f"{ticker}.parquet"
    if not p.exists():
        return None
    cols = [c for c in ("date", "open", "close", "split_factor") if c in pd.read_parquet(p, columns=None).columns]
    df = pd.read_parquet(p, columns=cols)
    df["date"] = pd.to_datetime(df["date"])
    return df.sort_values("date").drop_duplicates("date", keep="last").reset_index(drop=True)


def gaps(bars: pd.DataFrame, max_abs: float) -> pd.Series:
    """open_t / close_t-1 - 1 on raw prices; NaN across a split-factor change or a gap above max_abs (a data break, not a market gap)."""
    g = bars["open"] / bars["close"].shift(1) - 1.0
    if "split_factor" in bars:
        g = g.where(bars["split_factor"].eq(bars["split_factor"].shift(1)) | bars["split_factor"].isna() | bars["split_factor"].shift(1).isna())
    g = g.where(g.abs() <= max_abs)
    return pd.Series(g.to_numpy(), index=bars["date"])


def open_to_close(bars: pd.DataFrame) -> pd.Series:
    """Same-day close / open - 1 on raw prices (a ratio inside one day, so a split cannot distort it except on the split day itself, dropped above max)."""
    r = bars["close"] / bars["open"] - 1.0
    return pd.Series(r.to_numpy(), index=bars["date"])


def load_vix(root: Path, series: str = "VIXCLS") -> pd.Series | None:
    p = Path(root) / "store" / "macro" / f"{series}.csv"
    if not p.exists():
        return None
    d = pd.read_csv(p)
    d.columns = [c.strip() for c in d.columns]
    dc, vc = d.columns[0], d.columns[1]
    s = pd.Series(pd.to_numeric(d[vc], errors="coerce").to_numpy(), index=pd.to_datetime(d[dc])).dropna()
    return s.sort_index()


def weather_table(bars: dict[str, pd.DataFrame], vix: pd.Series | None, universe: list[str], dates: pd.DatetimeIndex, cfg: dict) -> pd.DataFrame:
    S = settings(cfg)
    ma = int(S["ma_days"])
    out = pd.DataFrame(index=pd.DatetimeIndex(dates).unique().sort_values())
    out.index.name = "date"
    for key, t in (("spy_gap", S["spy"]), ("qqq_gap", S["qqq"]), ("smh_gap", S["smh"])):
        out[key] = gaps(bars[t], S["max_abs_gap"]).reindex(out.index) if t in bars else np.nan
    if vix is not None and len(vix):
        out["vix_prev"] = _prior(vix, out.index)                   # the last value strictly before the open
        out["vix_chg1"] = _prior((vix / vix.shift(1) - 1.0).dropna(), out.index)
    else:
        out["vix_prev"] = out["vix_chg1"] = np.nan
    above, gapup, have = [], [], []
    for t in universe:
        b = bars.get(t)
        if b is None:
            continue
        c = b.set_index("date")["close"]
        a = (c > c.rolling(ma).mean()).astype("float64").where(c.rolling(ma).mean().notna())
        above.append(a.shift(1).reindex(out.index))                  # at the PRIOR close
        gp = gaps(b, S["max_abs_gap"])
        gapup.append((gp > 0).astype("float64").where(gp.notna()).reindex(out.index))
    out["breadth_above20"] = pd.concat(above, axis=1).mean(axis=1, skipna=True) if above else np.nan
    out["breadth_gap_up"] = pd.concat(gapup, axis=1).mean(axis=1, skipna=True) if gapup else np.nan
    out["wx_composite"] = out[["spy_gap", "qqq_gap", "smh_gap"]].mean(axis=1, skipna=False)
    out["wx_missing"] = out[["spy_gap", "qqq_gap", "smh_gap", "vix_prev"]].isna().any(axis=1).astype("float64")
    return out.reset_index()[["date"] + WEATHER_COLUMNS]


def _prior(s: pd.Series, idx: pd.DatetimeIndex) -> pd.Series:
    """Value of s at the last observation STRICTLY before each date in idx."""
    s = s.dropna().sort_index()
    pos = s.index.searchsorted(idx, side="left") - 1
    vals = np.where(pos >= 0, s.to_numpy()[np.clip(pos, 0, None)], np.nan) if len(s) else np.full(len(idx), np.nan)
    return pd.Series(vals, index=idx)
