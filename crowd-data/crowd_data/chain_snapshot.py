"""Daily option chain snapshot (paper desk C1). Source: Yahoo via yfinance (emci yes 2026-12-13), free.
One chain pull per ticker per day with a gap between tickers (limits in config paper_desk.chain). Bad quotes are dropped with a
counted reason and never traded. A bad or missing quote is skipped, never guessed. Universe: the AI tech complex only (universe.shown)."""
from __future__ import annotations

import time
from collections import Counter
from datetime import datetime, timezone

import pandas as pd

from . import universe
from .paper_ledger import Ledger

REASONS = ("no_spot", "missing_quote", "zero_bid", "crossed", "wide_spread", "low_open_interest", "absurd_iv", "far_from_money", "dte_out_of_window")


def snapshot_tickers(cfg: dict) -> list[str]:
    """AI tech complex only, ETFs and everything else hidden (hide, never delete)."""
    return sorted(universe.shown(cfg))


def filter_chain(chain: pd.DataFrame, spot, today, S: dict) -> tuple[pd.DataFrame, dict]:
    """Keep only quotes that could really be traded. Returns (kept, drop counts by reason). First failing reason wins."""
    drops = Counter({r: 0 for r in REASONS})
    if chain is None or chain.empty:
        return pd.DataFrame(columns=list(chain.columns) if chain is not None else []), dict(drops)
    if spot is None or not pd.notna(spot) or spot <= 0:
        drops["no_spot"] = len(chain)
        return chain.iloc[0:0], dict(drops)
    keep = []
    today = pd.Timestamp(today)
    for r in chain.itertuples():
        bid, ask = r.bid, r.ask
        dte = (pd.Timestamp(r.expiry) - today).days
        if bid is None or ask is None or pd.isna(bid) or pd.isna(ask):
            why = "missing_quote"
        elif bid <= 0:
            why = "zero_bid"
        elif ask < bid:
            why = "crossed"
        elif (ask - bid) / ((ask + bid) / 2) * 100 > S["max_spread_pct"]:
            why = "wide_spread"
        elif r.open_interest is None or pd.isna(r.open_interest) or r.open_interest < S["min_open_interest"]:
            why = "low_open_interest"
        elif r.iv is None or pd.isna(r.iv) or r.iv <= 0 or r.iv > S["max_iv"]:
            why = "absurd_iv"
        elif abs(r.strike / spot - 1) * 100 > S["max_moneyness_pct"]:
            why = "far_from_money"
        elif dte < S["min_dte"] or dte > S["max_dte"]:
            why = "dte_out_of_window"
        else:
            why = None
        if why:
            drops[why] += 1
        else:
            keep.append(r.Index)
    return chain.loc[keep], dict(drops)


def fetch_yahoo(ticker: str) -> tuple[float | None, pd.DataFrame]:
    """One ticker's whole chain from Yahoo: (spot, frame with expiry,type,strike,bid,ask,iv,open_interest,volume)."""
    import yfinance as yf          # imported here so tests and other tools never need it
    t = yf.Ticker(ticker)
    spot = None
    try:
        spot = float(t.fast_info["last_price"])
    except Exception:
        pass
    frames = []
    for exp in t.options:
        ch = t.option_chain(exp)
        for typ, df in (("C", ch.calls), ("P", ch.puts)):
            f = df.rename(columns={"impliedVolatility": "iv", "openInterest": "open_interest"})
            f = f[["strike", "bid", "ask", "iv", "open_interest", "volume"]].copy()
            f["expiry"], f["type"] = exp, typ
            frames.append(f)
    return spot, (pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=["expiry", "type", "strike", "bid", "ask", "iv", "open_interest", "volume"]))


def bridge_to_store(kept: pd.DataFrame, ticker: str, spot, day, store_root, source: str) -> int:
    """Copy one day's kept chain into store/options/<source>/<T>/<year>.parquet in the clean schema, so the day table's IV reads it like any other
    options source. One snapshot per ticker per day; a re-run replaces that day. History is never invented: only days we really pulled."""
    from pathlib import Path
    from .schema import to_clean, conform
    if kept is None or kept.empty:
        return 0
    f = kept.copy()
    f["date"], f["ticker"], f["underlying_close"] = pd.Timestamp(day), ticker, spot
    new = to_clean(f, source)
    d = Path(store_root) / "options" / source / ticker.upper()
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"{pd.Timestamp(day).year}.parquet"
    if path.exists():
        old = pd.read_parquet(path)
        old = old[pd.to_datetime(old["date"]) != pd.Timestamp(day)]
        new = pd.concat([old, new], ignore_index=True)
    conform(new).to_parquet(path, index=False)
    return len(kept)


def run_snapshot(tickers, fetcher, ledger: Ledger, S: dict, now=None, sleep=time.sleep, store_root=None) -> dict:
    """Pull each ticker once (skipping any already done today), filter, append to the ledger. A failure is logged and the run goes on."""
    now = now or datetime.now(timezone.utc)
    day = pd.Timestamp(now).strftime("%Y-%m-%d")
    res = {"ok": [], "failed": {}, "skipped": []}
    pulled = False
    for t in tickers:
        if ledger.has_snapshot(t, day):
            res["skipped"].append(t)
            continue
        if pulled:
            sleep(S["gap_seconds"])
        pulled = True
        try:
            spot, chain = fetcher(t)
            kept, drops = filter_chain(chain, spot, day, S)
            sid = ledger.add_snapshot(ticker=t, taken_at=now, source=S["source"], spot=spot, n_raw=len(chain), n_kept=len(kept), drops=drops)
            ledger.add_quotes(sid, kept)
            if store_root is not None and S.get("bridge_source"):
                bridge_to_store(kept, t, spot, day, store_root, S["bridge_source"])
            res["ok"].append(t)
        except Exception as e:                       # one bad ticker never stops the run
            ledger.add_snapshot(ticker=t, taken_at=now, source=S["source"], spot=None, n_raw=0, n_kept=0, drops={}, error=str(e)[:300])
            res["failed"][t] = str(e)[:300]
    return res
