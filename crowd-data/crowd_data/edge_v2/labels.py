"""Chunk 2 (dial edge_v2.labels): the labels, one row per (ticker, entry date, H), never a guessed number.

Entries: every H SPY trading days from grid_start, same dates for every name (non-overlapping per ticker).
Contract: ATM call+put (strike nearest the raw close) of the expiry nearest target_dte that is still listed
min_dte_after_exit days after the exit and no more than max_dte out. Bought at the entry-day close quotes.

F1/F4 label, delta-hedged call (primary): buy the call at the ask + fee, short delta shares at each close using that
day's chain delta (rebalanced daily, stock trades assumed free), sell the call at the exit bid - fee.
  ret = (exit value + hedge P&L - cost) / cost x 100, hedge P&L = sum_j -delta_j x (S_j+1 - S_j) on RAW closes.
  Any missing delta or quote in the window = null. A split inside the window (raw/adjusted ratio jumps) = null.
Straddle (secondary): call + put at the asks + 2 fees in, bids - 2 fees out.
Cost variants (sensitivity only): full = ask in / bid out (the only one used for pass/fail); half = half the
quoted spread each way ((mid+ask)/2 in, (mid+bid)/2 out); mid = mid in, mid out. Fees in all three.
F3 label: stock excess return vs SPY over H (adjusted closes) and a triple barrier: +/- k x trailing 20-day
daily vol x sqrt(H) on the adjusted path, first touch wins, vertical barrier at H (label 0).
F2 (earnings straddle): bought earnings_days_before trading days before the report day, sold at the close of the
reaction day (before-open report: the report day; after-close: the next trading day). Unknown timing = skipped.
Each row stores its label window (entry_date, exit_date) for purging.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import settings


def entry_grid(spy_dates, H: int, start) -> list[pd.Timestamp]:
    d = pd.DatetimeIndex(sorted(pd.to_datetime(pd.Series(spy_dates)).unique()))
    d = d[d >= pd.Timestamp(start)]
    return list(d[::H])


def fee_per_share(cfg: dict) -> float:
    return cfg["labels"]["fee_per_contract"] / cfg["labels"]["contract_multiplier"]


def quote_book(opts: pd.DataFrame) -> dict:
    o = opts.assign(date=pd.to_datetime(opts["date"]), expiry=pd.to_datetime(opts["expiry"]))
    return {(d, e, float(k), t): (b, a, dl) for d, e, k, t, b, a, dl in
            o[["date", "expiry", "strike", "type", "bid", "ask", "delta"]].itertuples(index=False)}


def pick_contract(day: pd.DataFrame, close: float, exit_date, cfg: dict, nearest: bool = False):
    """(expiry, strike) of the ATM pair with real asks on both legs. nearest=True: the first expiry that qualifies
    (earnings straddle); else the one nearest target_dte. None if nothing qualifies."""
    L = settings(cfg, "labels")
    if day is None or day.empty or close is None or not np.isfinite(close):
        return None
    d0 = pd.to_datetime(day["date"].iloc[0])
    c = day[(pd.to_datetime(day["expiry"]) >= pd.Timestamp(exit_date) + pd.Timedelta(days=L["min_dte_after_exit"]))
            & ((pd.to_datetime(day["expiry"]) - d0).dt.days <= L["max_dte"]) & (day["ask"] > 0) & day["bid"].notna()]
    if c.empty:
        return None
    both = c.groupby(["expiry", "strike"])["type"].nunique()
    both = both[both == 2].reset_index()
    if both.empty:
        return None
    dte = (pd.to_datetime(both["expiry"]) - d0).dt.days
    both = both.assign(_d=dte if nearest else (dte - L["target_dte"]).abs(), _k=(both["strike"] - close).abs())
    r = both.sort_values(["_d", "_k"]).iloc[0]
    return pd.Timestamp(r["expiry"]), float(r["strike"])


def _variants(bid0, ask0, bidx, askx, fee, legs: int) -> dict:
    """Buy/sell prices per cost variant for one package (already summed over legs). None when a quote is missing."""
    if any(v is None or not np.isfinite(v) for v in (bid0, ask0, bidx)) or ask0 <= 0:
        return {}
    mid0 = (bid0 + ask0) / 2
    midx = (bidx + askx) / 2 if askx is not None and np.isfinite(askx) and askx >= bidx else np.nan
    out = {"full": (ask0 + legs * fee, max(bidx - legs * fee, 0.0))}
    if np.isfinite(midx):
        out["half"] = ((mid0 + ask0) / 2 + legs * fee, max((midx + bidx) / 2 - legs * fee, 0.0))
        out["mid"] = (mid0 + legs * fee, max(midx - legs * fee, 0.0))
    return out


def _split_inside(stock: pd.DataFrame, i: int, j: int, jump: float) -> bool:
    r = (stock["close"].iloc[i:j + 1] / stock["adj_close"].iloc[i:j + 1]).to_numpy(dtype="float64")
    r = r[np.isfinite(r)]
    return bool(len(r) and (r.max() / r.min() - 1) > jump)


def daily_vol(adj: np.ndarray, i: int, n: int = 20) -> float:
    if i < n:
        return np.nan
    lr = np.diff(np.log(adj[i - n:i + 1]))
    return float(np.std(lr, ddof=1))


def triple_barrier(adj: np.ndarray, i: int, H: int, k: float) -> tuple[float, float, float]:
    """(label +1/-1/0, trading days to touch, return at touch or at H). NaN when the path or vol is missing."""
    sd = daily_vol(adj, i)
    if not np.isfinite(sd) or i + H >= len(adj):
        return np.nan, np.nan, np.nan
    b = k * sd * np.sqrt(H)
    for j in range(1, H + 1):
        r = adj[i + j] / adj[i] - 1
        if r >= b:
            return 1.0, float(j), float(r * 100)
        if r <= -b:
            return -1.0, float(j), float(r * 100)
    return 0.0, float(H), float((adj[i + H] / adj[i] - 1) * 100)


def ticker_labels(ticker: str, stock: pd.DataFrame, opts: pd.DataFrame, spy: pd.DataFrame, grid: list, H: int,
                  cfg: dict) -> pd.DataFrame:
    L = settings(cfg, "labels")
    fee = fee_per_share(cfg)
    stock = stock.sort_values("date").reset_index(drop=True)
    pos = {d: i for i, d in enumerate(pd.to_datetime(stock["date"]))}
    raw = stock["close"].to_numpy(dtype="float64")
    adj = stock["adj_close"].to_numpy(dtype="float64")
    spy_adj = pd.Series(spy["adj_close"].to_numpy(dtype="float64"), index=pd.to_datetime(spy["date"]))
    book = quote_book(opts) if len(opts) else {}
    by_day = dict(tuple(opts.assign(date=pd.to_datetime(opts["date"])).groupby("date"))) if len(opts) else {}
    rows = []
    for d in grid:
        i = pos.get(pd.Timestamp(d))
        if i is None or i + H >= len(stock):
            continue
        x = pd.Timestamp(stock["date"].iloc[i + H])
        row = {"ticker": ticker, "H": H, "entry_date": pd.Timestamp(d), "exit_date": x, "close": raw[i]}
        sret = adj[i + H] / adj[i] - 1
        spy_r = (spy_adj.get(x, np.nan) / spy_adj.get(pd.Timestamp(d), np.nan) - 1)
        row.update(stock_ret=sret * 100, spy_ret=spy_r * 100, excess_ret=(sret - spy_r) * 100)
        row["tb_label"], row["tb_days"], row["tb_ret"] = triple_barrier(adj, i, H, L["barrier_k"])
        for k in ("dh", "straddle"):
            for v in ("full", "half", "mid"):
                row[f"{k}_ret_{v}"] = np.nan
        row["null_reason"] = None
        if _split_inside(stock, i, i + H, L["split_ratio_jump"]):
            row["null_reason"] = "split inside window"
            rows.append(row)
            continue
        ct = pick_contract(by_day.get(pd.Timestamp(d)), raw[i], x, cfg)
        if ct is None:
            row["null_reason"] = "no ATM pair"
            rows.append(row)
            continue
        e, k = ct
        row.update(expiry=e, strike=k)
        c0, p0 = book.get((pd.Timestamp(d), e, k, "C")), book.get((pd.Timestamp(d), e, k, "P"))
        cx, px = book.get((x, e, k, "C")), book.get((x, e, k, "P"))
        if cx is None or px is None:
            row["null_reason"] = "no exit quote"
            rows.append(row)
            continue
        row["rel_spread"] = ((c0[1] + p0[1]) - (c0[0] + p0[0])) / ((c0[1] + p0[1] + c0[0] + p0[0]) / 2) * 100
        deltas = []
        for j in range(i, i + H):
            q = book.get((pd.Timestamp(stock["date"].iloc[j]), e, k, "C"))
            deltas.append(q[2] if q is not None else np.nan)
        hedge = (-np.asarray(deltas, dtype="float64") * np.diff(raw[i:i + H + 1])).sum()
        for v, (buy, sell) in _variants(c0[0], c0[1], cx[0], cx[1], fee, 1).items():
            row[f"dh_ret_{v}"] = (sell + hedge - buy) / buy * 100 if np.isfinite(hedge) else np.nan
        if not np.isfinite(hedge):
            row["null_reason"] = "missing delta"
        for v, (buy, sell) in _variants(c0[0] + p0[0], c0[1] + p0[1], cx[0] + px[0], cx[1] + px[1], fee, 2).items():
            row[f"straddle_ret_{v}"] = (sell - buy) / buy * 100
        rows.append(row)
    return pd.DataFrame(rows)


def timing(when, cfg: dict) -> str | None:
    """'bmo', 'amc' or None (unknown -> the event is skipped)."""
    L = settings(cfg, "labels")
    w = str(when).lower() if when is not None and not (isinstance(when, float) and np.isnan(when)) else ""
    if any(s in w for s in L["earnings_bmo"]):
        return "bmo"
    if any(s in w for s in L["earnings_amc"]):
        return "amc"
    return None


def earnings_labels(ticker: str, stock: pd.DataFrame, opts: pd.DataFrame, earnings: pd.DataFrame | None,
                    cfg: dict) -> tuple[pd.DataFrame, dict]:
    """F2 rows + counts {events, unknown_timing, used}. Score = past average |reaction-day move| - implied move
    (ATM straddle mid / stock at entry), both in %; needs earnings_min_past earlier events."""
    L = settings(cfg, "labels")
    fee = fee_per_share(cfg)
    counts = {"events": 0, "unknown_timing": 0, "not_trading_day": 0, "used": 0}
    if earnings is None or earnings.empty:
        return pd.DataFrame(), counts
    stock = stock.sort_values("date").reset_index(drop=True)
    dates = pd.to_datetime(stock["date"])
    pos = {d: i for i, d in enumerate(dates)}
    raw, adj = stock["close"].to_numpy(dtype="float64"), stock["adj_close"].to_numpy(dtype="float64")
    book = quote_book(opts) if len(opts) else {}
    by_day = dict(tuple(opts.assign(date=pd.to_datetime(opts["date"])).groupby("date"))) if len(opts) else {}
    ev = earnings.assign(report_date=pd.to_datetime(earnings["report_date"])).sort_values("report_date")
    past: list[tuple[pd.Timestamp, float]] = []     # (reaction date, |move| %)
    rows = []
    for rd, when in ev[["report_date", "when"]].itertuples(index=False):
        counts["events"] += 1
        t = timing(when, cfg)
        if t is None:
            counts["unknown_timing"] += 1
            continue
        r = pos.get(rd)
        if r is None:
            counts["not_trading_day"] += 1
            continue
        react = r if t == "bmo" else r + 1
        entry = r - L["earnings_days_before"]
        if entry < 0 or react >= len(stock):
            continue
        move = abs(adj[react] / adj[react - 1] - 1) * 100
        e_date, x_date = dates.iloc[entry], dates.iloc[react]
        known = [m for (dt, m) in past if dt < e_date]
        row = {"ticker": ticker, "H": 0, "entry_date": e_date, "exit_date": x_date, "report_date": rd, "when": t,
               "close": raw[entry], "event_move": move, "past_events": len(known),
               "hist_move": float(np.mean(known)) if len(known) >= L["earnings_min_past"] else np.nan,
               "implied_move": np.nan, "straddle_ret_full": np.nan, "straddle_ret_half": np.nan,
               "straddle_ret_mid": np.nan, "null_reason": None}
        past.append((x_date, move))
        ct = pick_contract(by_day.get(e_date), raw[entry], x_date, cfg, nearest=True)
        if ct is None or _split_inside(stock, entry, react, L["split_ratio_jump"]):
            row["null_reason"] = "no ATM pair" if ct is None else "split inside window"
            rows.append(row)
            continue
        e, k = ct
        c0, p0 = book.get((e_date, e, k, "C")), book.get((e_date, e, k, "P"))
        cx, px = book.get((x_date, e, k, "C")), book.get((x_date, e, k, "P"))
        row.update(expiry=e, strike=k)
        if np.isfinite(c0[0]) and np.isfinite(p0[0]):
            row["implied_move"] = ((c0[0] + c0[1] + p0[0] + p0[1]) / 2) / raw[entry] * 100
            row["rel_spread"] = ((c0[1] + p0[1]) - (c0[0] + p0[0])) / ((c0[1] + p0[1] + c0[0] + p0[0]) / 2) * 100
        if cx is None or px is None:
            row["null_reason"] = "no exit quote"
        else:
            for v, (buy, sell) in _variants(c0[0] + p0[0], c0[1] + p0[1], cx[0] + px[0], cx[1] + px[1], fee, 2).items():
                row[f"straddle_ret_{v}"] = (sell - buy) / buy * 100
        row["score_f2"] = row["hist_move"] - row["implied_move"]
        counts["used"] += 1
        rows.append(row)
    return pd.DataFrame(rows), counts
