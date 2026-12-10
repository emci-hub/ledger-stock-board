"""Chunk 1: lean option store (pilot first). Never writes raw files: each DoltHub slice is trimmed in memory and
only the trimmed rows are saved, one Parquet per ticker: <data_root>/store/edge_v2/options/<T>.parquet.

Kept: date, expiry, strike, type, bid, ask, iv, delta (DoltHub has no option volume or open interest).
Expiries: the ones nearest keep_dte (30 and 45 DTE) on any day. Strikes: within +/- strike_band_pct of the raw
close on any day that expiry is quoted (so an ATM contract keeps its quotes for the whole time it is held).
Names already in the full store (the AI core) are trimmed the same way on read, so every name is treated alike.
"""
from __future__ import annotations

import time
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from . import settings, store_dir


def lean_filter(df: pd.DataFrame, closes: pd.Series, cfg: dict) -> pd.DataFrame:
    """df has date, expiry, strike, type, bid, ask, iv, delta (clean names). closes = raw close by date."""
    F = settings(cfg, "fetch")
    cols = F["columns"]
    if df.empty:
        return pd.DataFrame(columns=cols)
    o = df.copy()
    o["date"], o["expiry"] = pd.to_datetime(o["date"]), pd.to_datetime(o["expiry"])
    o["type"] = o["type"].astype(str).str.upper().str[0]
    o["close"] = o["date"].map(closes)
    o = o.dropna(subset=["close"])
    if o.empty:
        return pd.DataFrame(columns=cols)
    o["dte"] = (o["expiry"] - o["date"]).dt.days
    exp = o[["date", "expiry", "dte"]].drop_duplicates()
    keep = set()
    for target in F["keep_dte"]:
        g = exp.assign(_g=(exp["dte"] - target).abs()).sort_values(["date", "_g"]).drop_duplicates("date")
        keep |= set(g["expiry"])
    o = o[o["expiry"].isin(keep)]
    band = F["strike_band_pct"] / 100
    rng = o.groupby("expiry")["close"].agg(["min", "max"])
    lo, hi = o["expiry"].map(rng["min"]) * (1 - band), o["expiry"].map(rng["max"]) * (1 + band)
    o = o[(o["strike"] >= lo) & (o["strike"] <= hi)]
    for c in cols:
        if c not in o:
            o[c] = np.nan
    return o[cols].sort_values(["date", "expiry", "strike", "type"]).reset_index(drop=True)


def dolt_slice_to_clean(raw: pd.DataFrame) -> pd.DataFrame:
    return raw.rename(columns={"expiration": "expiry", "call_put": "type", "vol": "iv", "act_symbol": "ticker"})


def lean_path(root: Path, cfg: dict, ticker: str) -> Path:
    return store_dir(root, cfg) / "options" / f"{ticker.upper()}.parquet"


def fetch_ticker(reader, ticker: str, closes: pd.Series, cfg: dict, root: Path, today: date | None = None,
                 log=print) -> dict:
    """Read one ticker year by year from the dolt clone, trim each year in memory, write one lean Parquet.
    Returns {ticker, rows, seconds, bytes}."""
    today = today or date.today()
    start = date.fromisoformat(settings(cfg, "fetch")["start"])
    t0 = time.monotonic()
    parts = []
    for year in range(start.year, today.year + 1):
        lo, hi = max(start, date(year, 1, 1)), min(today, date(year, 12, 31))
        raw = reader([ticker], lo, hi)
        if len(raw):
            parts.append(lean_filter(dolt_slice_to_clean(raw), closes, cfg))
    parts = [p for p in parts if len(p)]
    df = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=settings(cfg, "fetch")["columns"])
    path = lean_path(root, cfg, ticker)
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False)
    out = {"ticker": ticker, "rows": int(len(df)), "seconds": round(time.monotonic() - t0, 1),
           "bytes": int(path.stat().st_size)}
    log(f"{ticker}: {out['rows']} lean option rows, {out['seconds']}s, {out['bytes'] / 1e6:.1f} MB")
    return out


def extrapolate(pilot: list[dict], n_names: int, cfg: dict) -> dict:
    """Per-ticker averages from the pilot, scaled to n_names (linear = an upper bound: later names reuse nothing).
    ok = under both limits; otherwise plan = the most names that fit."""
    F = settings(cfg, "fetch")
    sec = float(np.mean([p["seconds"] for p in pilot])) if pilot else np.nan
    mb = float(np.mean([p["bytes"] for p in pilot]) / 1e6) if pilot else np.nan
    total_min, total_gb = sec * n_names / 60, mb * n_names / 1000
    ok = bool(total_min <= F["max_minutes"] and total_gb <= F["max_gb"])
    fit = int(min(F["max_minutes"] * 60 / sec if sec > 0 else n_names,
                  F["max_gb"] * 1000 / mb if mb > 0 else n_names))
    return {"seconds_per_ticker": round(sec, 1), "mb_per_ticker": round(mb, 2), "names": n_names,
            "total_minutes": round(total_min, 1), "total_gb": round(total_gb, 3), "ok": ok,
            "names_that_fit": min(fit, n_names)}


def cut_down_plan(ext: dict, ranked: dict[str, list[str]], cfg: dict) -> list[str]:
    """Plain lines when the full fetch is over the limits: fetch fewer control names per sector, in rank order."""
    k = settings(cfg, "universe")["control_per_sector"]
    sectors = len(ranked)
    per = max(ext["names_that_fit"] // max(sectors, 1), 0)
    lines = [f"STOP: the full fetch would take ~{ext['total_minutes']} min and ~{ext['total_gb']} GB "
             f"(limits {settings(cfg, 'fetch')['max_minutes']} min / {settings(cfg, 'fetch')['max_gb']} GB).",
             f"Cut-down plan: about {ext['names_that_fit']} names fit. Fetch the top {per} per sector by 2020 dollar "
             f"volume (need {k} passing per sector), stop a sector as soon as {k} pass."]
    if per < k:
        lines.append(f"That is fewer than {k} per sector: run the control group with {per} per sector or skip it "
                     "(AI core alone, flagged as no control). emci decides.")
    for sec, names in ranked.items():
        lines.append(f"  {sec}: {', '.join(names[:max(per, 1)])}")
    return lines


def raw_closes(stock: pd.DataFrame | None) -> pd.Series:
    if stock is None or stock.empty:
        return pd.Series(dtype="float64")
    s = pd.Series(pd.to_numeric(stock["close"], errors="coerce").values, index=pd.to_datetime(stock["date"]).values)
    return s[~s.index.duplicated(keep="last")].sort_index()


def load_stock(root: Path, ticker: str) -> pd.DataFrame | None:
    p = Path(root) / "store" / "stocks" / f"{ticker.upper()}.parquet"
    if not p.exists():
        return None
    s = pd.read_parquet(p)
    s["date"] = pd.to_datetime(s["date"])
    return s.sort_values("date").reset_index(drop=True)


def load_options(root: Path, ticker: str, cfg: dict, stock: pd.DataFrame | None = None) -> pd.DataFrame:
    """Lean options for a name: the edge_v2 lean file if fetched, else the full store trimmed the same way."""
    p = lean_path(root, cfg, ticker)
    if p.exists():
        return pd.read_parquet(p)
    from ..clean_options import read_options
    full = read_options(Path(root) / "store", ticker, cfg)
    if full.empty:
        return pd.DataFrame(columns=settings(cfg, "fetch")["columns"])
    stock = stock if stock is not None else load_stock(root, ticker)
    return lean_filter(full, raw_closes(stock), cfg)
