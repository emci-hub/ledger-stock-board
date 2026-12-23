"""PAPER ONLY, measurement only, never on the live site (emci 2026-12-22). Cheap-IV-Rank calls bought the session before a CPI day or an FOMC day,
tracked with CPI and FOMC kept SEPARATE, never pooled. Our 2025-2026 SPY check had cheap-IVR calls into CPI positive and into FOMC negative; one pooled number would hide that.
Prices are the daily Yahoo chains (free) as they build up. Buy at the ask on the entry session's reading, sell at the bid on the exit reading, same contract.
CPI exits on its own day's reading (released 8:30 ET, before the read); FOMC exits one session later (the 2:00 ET decision comes after the read). Not a trade signal, no advice.
n on every row; under min_n the row says SMALL SAMPLE and is rated THIN; nothing here feeds a page."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import iv30 as IV
from . import options_gauges as OG

COLS = ["date", "expiry", "strike", "type", "bid", "ask", "underlying_close", "dte"]
TYPES = ("CPI", "FOMC")


def settings(cfg: dict) -> dict:
    return cfg["options_gauges"]["macro_split"]


def _day(root: Path, t: str, day: pd.Timestamp) -> pd.DataFrame:
    f = Path(root) / "store" / "options" / "yahoo_chain" / t / f"{pd.Timestamp(day).year}.parquet"
    if not f.exists():
        return pd.DataFrame(columns=COLS)
    df = pd.read_parquet(f, columns=COLS)
    df["date"] = pd.to_datetime(df["date"])
    return df[df["date"] == pd.Timestamp(day)]


def pick_call(chain: pd.DataFrame, M: dict) -> dict | None:
    """The at-the-money call nearest target_dte (at least min_dte). None when there is no usable quote."""
    c = chain[(chain["type"] == "C") & chain["ask"].notna() & (chain["ask"] > 0) & chain["dte"].notna() & (chain["dte"].astype("float64") >= M["min_dte"])]
    spot = chain["underlying_close"].dropna()
    if c.empty or spot.empty:
        return None
    c = c[(c["dte"].astype("float64") - M["target_dte"]).abs() == (c["dte"].astype("float64") - M["target_dte"]).abs().min()]
    r = c.iloc[(c["strike"] - float(spot.iloc[0])).abs().argsort()[:1]].iloc[0]
    return {"expiry": pd.Timestamp(r["expiry"]), "strike": float(r["strike"]), "ask": float(r["ask"])}


def exit_bid(chain: pd.DataFrame, expiry: pd.Timestamp, strike: float) -> float | None:
    x = chain[(chain["type"] == "C") & (pd.to_datetime(chain["expiry"]) == expiry) & (chain["strike"] == strike) & chain["bid"].notna() & (chain["bid"] >= 0)]
    return float(x["bid"].iloc[0]) if len(x) else None


def observe(root: Path, cfg: dict, t: str, etype: str, event: pd.Timestamp, sessions: pd.DatetimeIndex) -> dict | None:
    """One paper observation, or None while either reading is not stored yet (never filled in)."""
    M = settings(cfg)
    i = int(sessions.searchsorted(event))
    if i >= len(sessions) or sessions[i] != event or i < 1:
        return None
    j = i + int(M["exit_after_sessions"][etype])
    if j >= len(sessions):
        return None
    entry_day, exit_day = sessions[i - 1], sessions[j]
    a, b = _day(root, t, entry_day), _day(root, t, exit_day)
    if a.empty or b.empty:
        return None
    call = pick_call(a, M)
    bid = exit_bid(b, call["expiry"], call["strike"]) if call else None
    if call is None or bid is None:
        return None
    g = IV.rank_gauge(OG.iv_history(root, t, cfg, entry_day), cfg["iv30"])
    rank = g.get("rank") if g.get("available") else None
    return {"type": etype, "event": str(event.date()), "ticker": t, "entry": str(entry_day.date()), "exit": str(exit_day.date()), "expiry": str(call["expiry"].date()), "strike": call["strike"],
            "ask_in": call["ask"], "bid_out": bid, "return_pct": round((bid - call["ask"]) / call["ask"] * 100, 1), "iv_rank": rank, "cheap": None if rank is None else bool(rank < M["cheap_ivr_below"])}


def summary(obs: pd.DataFrame, cfg: dict) -> dict:
    """Per event type, kept apart: cheap-IV-Rank calls, and for comparison all calls and the rank-unknown ones. Never a CPI+FOMC total."""
    M = settings(cfg)
    out = {}
    for ty in TYPES:
        o = obs[obs["type"] == ty] if len(obs) else obs
        rows = {}
        for name, sub in (("cheap_ivr_calls", o[o["cheap"] == True]), ("all_calls", o), ("rank_unknown", o[o["cheap"].isna()])):   # noqa: E712
            n = int(len(sub))
            rows[name] = {"n": n, "events": int(sub["event"].nunique()) if n else 0,
                          **({"mean_return_pct": round(float(sub["return_pct"].mean()), 1), "median_return_pct": round(float(sub["return_pct"].median()), 1), "share_positive": round(float((sub["return_pct"] > 0).mean()), 2)} if n else {}),
                          "small_sample": n < int(M["min_n"]), "rating": "THIN" if n < int(M["min_n"]) else "ENOUGH TO RATE"}
        out[ty] = rows
    return out


def run(root: Path, cfg: dict, today: pd.Timestamp, tickers: list[str] | None = None) -> dict:
    M = settings(cfg)
    root = Path(root)
    spy = root / "store" / "stocks" / "SPY.parquet"
    if not spy.exists():
        return {"error": "no SPY price file to take trading sessions from"}
    sessions = pd.DatetimeIndex(sorted(pd.to_datetime(pd.read_parquet(spy, columns=["date"])["date"]).unique()))
    macro = OG.macro_dates(Path(__file__).resolve().parent.parent / "calendars" / "macro_us.csv")
    base = root / "store" / "options" / "yahoo_chain"
    names = tickers if tickers is not None else sorted(p.name for p in base.iterdir() if p.is_dir()) if base.exists() else []
    f = root / M["out_file"]
    old = pd.read_parquet(f) if f.exists() else pd.DataFrame()
    have = set(zip(old["type"], old["event"], old["ticker"])) if len(old) else set()
    new = []
    for ty in TYPES:
        for ev in macro[ty]:
            if ev > pd.Timestamp(today):
                continue
            for t in names:
                if (ty, str(ev.date()), t) in have:
                    continue                                                      # a graded observation is never rewritten
                r = observe(root, cfg, t, ty, ev, sessions)
                if r:
                    new.append(r)
    obs = pd.concat([old, pd.DataFrame(new)], ignore_index=True) if new else old
    if len(obs):
        f.parent.mkdir(parents=True, exist_ok=True)
        obs.to_parquet(f, index=False)
    res = {"paper_only": True, "asof": str(pd.Timestamp(today).date()), "added": len(new), "total": int(len(obs)), "split": summary(obs if len(obs) else pd.DataFrame(columns=["type", "event", "return_pct", "cheap"]), cfg),
           "note": "CPI and FOMC are kept separate on purpose. Daily Yahoo chains (free) build the sample; under min_n a row is SMALL SAMPLE and THIN. Not on the live site, not advice."}
    rf = root / M["report_file"]
    rf.parent.mkdir(parents=True, exist_ok=True)
    rf.write_text(json.dumps(res, indent=1), encoding="utf-8")
    return res
