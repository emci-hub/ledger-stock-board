"""Contract Reference: both doors side by side, from the newest stored Yahoo chain for one stock. Learning aid only: no Up or Down lean, no buy or sell advice.
Expiry rule (emci 2026-12-23): the monthly expiry 14-30 days AFTER the next dated anchor when one is within 30 days; otherwise the monthly nearest 45-60 days out; none = say so.
Two strikes per side by delta: about 0.50 (near the stock price) and about 0.27 (a bit further out). Delta is Black-Scholes from the stored IV (Yahoo carries none), r = config.
Break-even and the market's priced move are measured from the stock price; priced move is ONE standard deviation to expiry (iv x sqrt(days/365)). Missing input gives None, never a default."""
from __future__ import annotations

from math import erf, log, sqrt
from pathlib import Path

import numpy as np
import pandas as pd


def settings(cfg: dict) -> dict:
    return cfg["contract_ref"]


def _ncdf(x: float) -> float:
    return 0.5 * (1 + erf(x / sqrt(2)))


def delta(typ: str, spot: float, k: float, iv: float, dte: float, r: float) -> float | None:
    if not (iv and iv > 0 and spot > 0 and k > 0 and dte > 0):
        return None
    t = dte / 365.0
    d1 = (log(spot / k) + (r + iv * iv / 2) * t) / (iv * sqrt(t))
    return _ncdf(d1) if typ == "C" else _ncdf(d1) - 1


def is_monthly(d: pd.Timestamp) -> bool:
    return d.weekday() == 4 and 15 <= d.day <= 21               # the third Friday


def pick_expiry(expiries, chain_day: pd.Timestamp, anchor: pd.Timestamp | None, C: dict) -> tuple[pd.Timestamp | None, str]:
    """Returns (expiry, rule). rule is 'after_anchor', 'nearest_45_60' or 'none'."""
    mons = sorted(pd.Timestamp(e) for e in expiries if is_monthly(pd.Timestamp(e)))
    if anchor is not None and 0 <= (anchor - chain_day).days <= int(C["anchor_within_days"]):
        c = [m for m in mons if int(C["after_anchor_min"]) <= (m - anchor).days <= int(C["after_anchor_max"])]
        if c:
            return c[0], "after_anchor"
    c = [m for m in mons if int(C["fallback_min_dte"]) <= (m - chain_day).days <= int(C["fallback_max_dte"])]
    if c:
        return min(c, key=lambda m: abs((m - chain_day).days - (int(C["fallback_min_dte"]) + int(C["fallback_max_dte"])) / 2)), "nearest_45_60"
    return None, "none"


def _leg(row, typ: str, spot: float, dte: int, C: dict) -> dict:
    bid, ask = row["bid"], row["ask"]
    mid = (bid + ask) / 2 if pd.notna(bid) and pd.notna(ask) and ask >= bid and ask > 0 else None
    spread = (ask - bid) / mid * 100 if mid else None
    oi = None if pd.isna(row["open_interest"]) else int(row["open_interest"])
    iv = None if pd.isna(row["iv"]) or row["iv"] <= 0 else float(row["iv"])
    k = float(row["strike"])
    be = None
    if pd.notna(ask):                                              # the move from today's stock price to the break-even price at expiry: + for a call, - for a put
        be = round(float(((k + ask) / spot - 1) * 100 if typ == "C" else ((k - ask) / spot - 1) * 100), 1)
    flags = [f for f, bad in (("missing_iv", iv is None), ("no_quote", mid is None), ("wide_gap", spread is not None and spread > float(C["wide_spread_pct"])),
                              ("thin_open_interest", oi is not None and oi < int(C["thin_oi"])), ("no_open_interest", oi is None)) if bad]
    return {"strike": k, "bid": None if pd.isna(bid) else float(bid), "ask": None if pd.isna(ask) else float(ask), "mid": None if mid is None else round(float(mid), 2),
            "spread_pct": None if spread is None else round(float(spread), 1), "open_interest": oi, "iv": None if iv is None else round(iv, 3), "dte": int(dte),
            "breakeven_pct": be, "priced_pct": None if iv is None else round(iv * sqrt(dte / 365.0) * 100, 1), "delta": None, "flags": flags}


def build(chain: pd.DataFrame | None, anchor: pd.Timestamp | None, C: dict) -> dict:
    """chain = one stock's stored Yahoo chain frame (all days); uses the newest day. Everything absent says why."""
    if chain is None or chain.empty:
        return {"available": False, "note": "No stored option chain for this stock yet."}
    chain = chain.copy()
    chain["date"] = pd.to_datetime(chain["date"])
    day = chain["date"].max()
    c = chain[chain["date"] == day]
    spot = pd.to_numeric(c["underlying_close"], errors="coerce").dropna()
    if spot.empty or not float(spot.iloc[0]) > 0:
        return {"available": False, "note": "No stock price on the newest chain."}
    spot = float(spot.iloc[0])
    exp, rule = pick_expiry(c["expiry"].dropna().unique(), day, anchor, C)
    out = {"available": exp is not None, "asof": str(day.date()), "spot": round(spot, 2), "rule": rule, "anchor": None if anchor is None else str(pd.Timestamp(anchor).date()),
           "note": None, "source": "Yahoo options chain (free), a mid-day reading, not the close"}
    if exp is None:
        out["note"] = "No monthly expiry in the window yet, so there is no contract to show."
        return out
    e = c[c["expiry"] == exp]
    dte = int((pd.Timestamp(exp) - day).days)
    out["expiry"] = str(pd.Timestamp(exp).date())
    out["dte"] = dte
    out["days_after_anchor"] = None if anchor is None or rule != "after_anchor" else int((pd.Timestamp(exp) - pd.Timestamp(anchor)).days)
    r = float(C["rate"])
    for typ, key in (("C", "call"), ("P", "put")):
        z = e[e["type"] == typ].copy()
        z["d"] = [delta(typ, spot, float(k), float(i) if pd.notna(i) else 0.0, dte, r) for k, i in zip(z["strike"], z["iv"])]
        z = z.dropna(subset=["d"])
        legs = {}
        for name, tgt in (("near", float(C["delta_near"])), ("further", float(C["delta_far"]))):
            if z.empty:
                continue
            row = z.iloc[(z["d"].abs() - tgt).abs().argsort().iloc[0]]
            leg = _leg(row, typ, spot, dte, C)
            leg["delta"] = round(float(abs(row["d"])), 2)
            legs[name] = leg
        out[key] = legs
    if not out.get("call") and not out.get("put"):
        out["available"] = False
        out["note"] = "The chain has no usable IV at that expiry."
        return out
    out["earnings"] = earnings_check(exp, anchor)
    out["range"] = shared_range(out, spot)
    return out


def earnings_check(exp: pd.Timestamp, anchor: pd.Timestamp | None) -> dict:
    """Does the chosen expiry end before the next dated earnings? No date = unknown, never a guess."""
    if anchor is None:
        return {"known": False, "date": None, "expires_before": None}
    a = pd.Timestamp(anchor)
    return {"known": True, "date": str(a.date()), "expires_before": bool(pd.Timestamp(exp) < a)}


def shared_range(out: dict, spot: float) -> dict | None:
    """One dollar range for both cards: the average of the Call and Put near-the-price priced moves (one standard deviation to expiry, about 2 in 3 times).
    Each side keeps its own priced_pct; this just removes the 19.1 vs 17.5 confusion. None when either side has no priced move."""
    vals = [out.get(k, {}).get("near", {}).get("priced_pct") for k in ("call", "put")]
    vals = [v for v in vals if v is not None]
    if not vals:
        return None
    pct = round(sum(vals) / len(vals), 1)
    return {"pct": pct, "lo": round(spot * (1 - pct / 100), 2), "hi": round(spot * (1 + pct / 100), 2), "ref_price": round(spot, 2), "odds_word": "about 2 in 3"}
