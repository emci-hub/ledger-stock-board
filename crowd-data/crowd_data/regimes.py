"""QUIET vs EVENT regime tags ("What's driving it", Appendix C). Uses only what was known that morning:
  - scheduled events (earnings report dates, FOMC decisions, CPI, jobs report): EVENT from scheduled_window[0] to
    scheduled_window[1] trading days around the event day. Assumes the date was public in advance (true for the
    Fed/BLS calendars; companies announce report dates weeks ahead, though the store does not record when).
  - unscheduled 8-K filings: EVENT for unscheduled_days trading days starting the first session that opens AFTER
    the filing was accepted (accepted before the open = that day; otherwise the next trading day).
  - QUIET: every other trading day. Never uses a price, a move size or anything dated later.
Every tagged day keeps its reasons ("EARNINGS 2023-05-24 d-3", "CPI 2023-05-10 d+0", "8-K 5.02 2023-06-01").
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parent.parent


def settings(cfg: dict) -> dict:
    return (cfg.get("driver_lab") or {}).get("regimes") or {}


def load_macro(cfg: dict) -> pd.DataFrame:
    p = REPO / settings(cfg)["macro_calendar"]
    m = pd.read_csv(p, comment="#")
    return m.assign(date=pd.to_datetime(m["date"]))


def _session_on_or_after(days: pd.DatetimeIndex, d) -> int | None:
    i = days.searchsorted(pd.Timestamp(d))
    return int(i) if i < len(days) else None


def eightk_known(filings: pd.DataFrame | None, days: pd.DatetimeIndex, earnings_days: list[int], cfg: dict) -> list[tuple[int, str]]:
    """(first trading-day index the 8-K is known at the open, reason) for the 8-Ks that count as unscheduled news."""
    R = settings(cfg)
    if filings is None or filings.empty:
        return []
    f = filings[filings["form"].astype(str).str.upper().isin(["8-K", "8-K/A"])]
    out = []
    hh, mm = (int(x) for x in R["market_open_et"].split(":"))
    for _, r in f.iterrows():
        acc = pd.to_datetime(r.get("accepted"), utc=True, errors="coerce")
        if pd.notna(acc):
            et = acc.tz_convert("America/New_York")
            day = et.normalize().tz_localize(None)
            before_open = (et.hour, et.minute) < (hh, mm)
        else:                                              # no timestamp: assume after the open (later = safer)
            day, before_open = pd.Timestamp(r["filed"]).normalize(), False
        i = _session_on_or_after(days, day)
        if i is None:
            continue
        if not (before_open and i < len(days) and days[i] == day):
            i = i + 1 if days[i] == day else i            # filed during/after a session: known next session
        if i >= len(days):
            continue
        items = r.get("items")
        if isinstance(items, str) and items.strip():
            hit = [x.strip() for x in items.split(",") if x.strip() in R["eightk_items"]]
            if not hit:
                continue
            out.append((i, f"8-K {'/'.join(hit)} {day.date()}"))
        else:                                             # no item codes: skip the ones next to an earnings report
            if any(abs(i - e) <= R["earnings_proxy_days"] for e in earnings_days):
                continue
            out.append((i, f"8-K (items unknown) {day.date()}"))
    return out


def tag(days, earnings: pd.DataFrame | None, macro: pd.DataFrame, filings: pd.DataFrame | None, cfg: dict,
        macro_window: tuple[int, int] | None = None) -> pd.DataFrame:
    """One row per trading day: date, regime (QUIET/EVENT), reasons (; joined)."""
    R = settings(cfg)
    days = pd.DatetimeIndex(sorted(pd.to_datetime(pd.Series(days)).unique()))
    lo, hi = R["scheduled_window"]
    mlo, mhi = macro_window if macro_window is not None else (lo, hi)
    reasons: list[list[str]] = [[] for _ in days]

    def mark(i0: int, a: int, b: int, label: str):
        for j in range(max(i0 + a, 0), min(i0 + b, len(days) - 1) + 1):
            reasons[j].append(f"{label} d{j - i0:+d}")

    e_idx = []
    if earnings is not None and len(earnings):
        for d in pd.to_datetime(earnings["report_date"]).dropna().unique():
            i = _session_on_or_after(days, d)
            if i is not None and (days[i] - pd.Timestamp(d)).days <= 4:
                e_idx.append(i)
                mark(i, lo, hi, f"EARNINGS {pd.Timestamp(d).date()}")
    for d, ev in macro[["date", "event"]].itertuples(index=False):
        i = _session_on_or_after(days, d)
        if i is not None and (days[i] - pd.Timestamp(d)).days <= 4:
            mark(i, mlo, mhi, f"{ev} {pd.Timestamp(d).date()}")
    for i, why in eightk_known(filings, days, e_idx, cfg):
        for j in range(i, min(i + R["unscheduled_days"], len(days))):
            reasons[j].append(why)
    return pd.DataFrame({"date": days, "regime": ["EVENT" if r else "QUIET" for r in reasons],
                         "reasons": ["; ".join(r) for r in reasons]})
