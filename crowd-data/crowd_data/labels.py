"""Option labels for rule signals: did the contract hit the target before the stop within the time limit?

Fixed before testing (PROJECT_CONTEXT rule 7); every number comes from config `labels`.
Entry on the first trading day after the signal at the ask + fee; marks at the bid - fee.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .clean_options import read_options
from .features import (STOCK_FEATURES, VOL_FEATURES, atm_iv_series, earnings_in_life, option_features,
                       stock_features, vol_enabled, vol_features, vol_settings)
from .strategies import run_strategies

LABEL_COLS = ["ticker", "strategy", "direction", "signal_date", "bucket", "entry_date", "expiry", "strike",
              "entry_cost", "exit_date", "exit_value", "outcome", "return_pct", "days_held", "max_multiple_if_held"]


def pick_contract(chain: pd.DataFrame, direction: str, underlying: float, lo: int, hi: int):
    """Nearest-the-money contract of this type whose days-to-expiry fall in [lo, hi], with a real two-sided quote."""
    c = chain[(chain["type"] == direction) & chain["dte"].between(lo, hi) & (chain["bid"] > 0) &
              (chain["ask"] > chain["bid"])]
    if c.empty or underlying is None or pd.isna(underlying):
        return None
    mid_dte = (lo + hi) / 2
    c = c.assign(_d=(c["dte"] - mid_dte).abs(), _k=(c["strike"] - underlying).abs())
    return c.sort_values(["_d", "_k"]).iloc[0]


def label_one(path: pd.DataFrame, entry: pd.Series, cfg: dict) -> dict:
    """path: this contract's quotes after the entry day, sorted by date."""
    L = cfg["labels"]
    fee = L["fee_per_contract"] / L["contract_multiplier"]
    cost = entry["ask"] + fee
    timeout = entry["date"] + pd.Timedelta(days=int(entry["dte"] * L["timeout_fraction_of_dte"]))
    marks = path[path["bid"].notna()].copy()
    marks["value"] = marks["bid"] - fee
    held = marks["value"].max() / cost if len(marks) else np.nan
    out = {"entry_cost": cost, "max_multiple_if_held": held}
    window = marks[marks["date"] <= timeout]
    for _, m in window.iterrows():
        if m["value"] >= cost * L["target_multiple"]:
            return {**out, "exit_date": m["date"], "exit_value": m["value"], "outcome": "target"}
        if m["value"] <= cost * L["stop_multiple"]:
            return {**out, "exit_date": m["date"], "exit_value": m["value"], "outcome": "stop"}
    if window.empty:
        return {**out, "exit_date": pd.NaT, "exit_value": np.nan, "outcome": "no_exit_data"}
    last = window.iloc[-1]
    return {**out, "exit_date": last["date"], "exit_value": last["value"], "outcome": "timeout"}


def build_ticker(ticker: str, stock: pd.DataFrame, options: pd.DataFrame, cfg: dict,
                 earnings: pd.DataFrame | None = None, filings: pd.DataFrame | None = None) -> pd.DataFrame:
    stock = stock.assign(date=pd.to_datetime(stock["date"])).sort_values("date").reset_index(drop=True)
    signals = run_strategies(stock, cfg, {"options": options, "earnings": earnings, "filings": filings})
    if signals.empty or options.empty:
        return pd.DataFrame(columns=LABEL_COLS + STOCK_FEATURES + ["iv_atm", "oi_atm"]
                            + (VOL_FEATURES if vol_enabled(cfg) else []))
    feats = stock_features(stock).set_index("date")
    raw_close = stock.set_index("date")["close"]
    by_day = dict(tuple(options.groupby("date")))
    days = pd.DatetimeIndex(sorted(by_day))
    use_oi = ticker in cfg["model"]["oi_feature_tickers"]
    vol_on = vol_enabled(cfg)
    if vol_on:                       # dial features.vol_set: one ATM IV per chain day, for the IV percentile
        und_of = lambda d: (by_day[d]["underlying_close"].dropna().iloc[0]
                            if by_day[d]["underlying_close"].notna().any() else raw_close.get(d))
        iv_series = atm_iv_series(by_day, und_of, vol_settings(cfg)["target_dte"])
    rows = []
    for _, s in signals.iterrows():
        t = pd.Timestamp(s["date"])
        i = days.searchsorted(t, side="right")
        if i >= len(days):
            continue
        e = days[i]
        chain = by_day[e]
        und = chain["underlying_close"].dropna().iloc[0] if chain["underlying_close"].notna().any() else raw_close.get(e)
        sig_chain = by_day.get(t)
        sig_und = raw_close.get(t)
        ofe = option_features(sig_chain, sig_und, s["direction"], use_oi)
        if vol_on:
            ofe.update(vol_features(sig_chain, sig_und, t, iv_series, feats["realized_vol_20"].get(t, np.nan),
                                    earnings, cfg))
        for bucket, b in cfg["labels"]["buckets"].items():
            k = pick_contract(chain, s["direction"], und, b["min_dte"], b["max_dte"])
            if k is None:
                continue
            path = options[(options["expiry"] == k["expiry"]) & (options["strike"] == k["strike"]) &
                           (options["type"] == k["type"]) & (options["date"] > e)].sort_values("date")
            lab = label_one(path, k, cfg)
            ret = (lab["exit_value"] / lab["entry_cost"] - 1) * 100 if pd.notna(lab["exit_value"]) else np.nan
            row = {"ticker": ticker, "strategy": s["strategy"], "direction": s["direction"], "signal_date": t,
                   "bucket": bucket, "entry_date": e, "expiry": k["expiry"], "strike": k["strike"], **lab,
                   "return_pct": ret,
                   "days_held": (lab["exit_date"] - e).days if pd.notna(lab["exit_date"]) else np.nan,
                   **ofe}
            if vol_on:
                row["earnings_in_life"] = earnings_in_life(earnings, t, k["expiry"])
            row.update({f: feats[f].get(t, np.nan) for f in STOCK_FEATURES})
            rows.append(row)
    df = pd.DataFrame(rows)
    for m in cfg["labels"]["fire_multiples"]:
        df[f"reached_{m}x"] = df["max_multiple_if_held"] >= m if len(df) else pd.Series(dtype=bool)
    return df


def build_dataset(cfg: dict, data_root: Path, tickers: list[str], log=print) -> pd.DataFrame:
    from .progress import Progress
    store = data_root / "store"
    frames = []
    prog = Progress(len(tickers), "labels", log)
    for t in tickers:
        sp = store / "stocks" / f"{t}.parquet"
        if not sp.exists():
            prog.done_one(f"{t}: no stock prices, skipped")
            continue
        opts = read_options(store, t, cfg)
        if opts.empty:
            prog.done_one(f"{t}: no options, skipped")
            continue
        ep = store / "earnings" / f"{t}.parquet"
        earn = pd.read_parquet(ep) if ep.exists() else None
        fp = store / "filings" / f"{t}.parquet"
        fil = pd.read_parquet(fp) if fp.exists() else None
        df = build_ticker(t, pd.read_parquet(sp), opts, cfg, earn, fil)
        prog.done_one(f"{t}: {len(df)} labelled signals")
        if len(df):
            frames.append(df)
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=LABEL_COLS)
