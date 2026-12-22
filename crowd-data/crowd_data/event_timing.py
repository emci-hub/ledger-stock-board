"""Event Timing (2024 to now), stock moves only: what the stored price history says about the weeks around earnings and around big-move days.
Descriptive history, not a forecast, no options prices (those wait for the Jan-Feb 2027 chains), no direction (50/50), no buy/sell day.
Every number carries its case count n. Normal day = mean |1-day move| over sessions that sit outside every earnings window (anchor -14 .. +5).
Anchor session = the session the earnings move lands in: report date if the report is before the open, the next session if after the close (unknown timing is treated as after the close and counted).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

OFFSETS = (14, 10, 5, 1)          # sessions before the anchor session
AFTER = 5                         # sessions after
WIN_BEFORE = 14                   # earnings window for the normal-day baseline: anchor -14 .. +5
BIG_X = 2.0                       # a big-move day: |move| >= 2x the trailing-60 stdev (known the session before)
TRAIL = 60
GAP = 6                           # big-move days at least this many sessions apart count once
SMALL_N = 30                      # below this the card says SMALL SAMPLE
MIN_N = 3                         # below this no number is shown at all
CALM, CHOPPY = 0.9, 1.15          # ratio cut-offs for the plain words
FROM = pd.Timestamp("2024-01-01")


def _prep(bars: pd.DataFrame) -> pd.DataFrame:
    d = bars.copy()
    d["date"] = pd.to_datetime(d["date"])
    d = d.sort_values("date").drop_duplicates("date", keep="last").reset_index(drop=True)
    c = d["adj_close"] if "adj_close" in d and d["adj_close"].notna().any() else d["close"]
    d["c"] = c.astype(float)
    d["r"] = d["c"].pct_change()
    return d


def anchor_index(dates: pd.DatetimeIndex, report: pd.Timestamp, when) -> tuple[int | None, bool]:
    """Position of the anchor session in `dates`, and whether the timing was unknown (treated as after the close)."""
    w = str(when or "").lower()
    before = "before" in w
    unknown = not ("before" in w or "after" in w)
    i = int(dates.searchsorted(report))                       # first session on or after the report date
    if i >= len(dates):
        return None, unknown
    if not before and i < len(dates) and dates[i] == report:
        i += 1                                                # after the close: the move lands the next session
    elif not before and dates[i] > report:
        pass                                                  # report fell on a non-session; the next session is the first chance
    return (i if i < len(dates) else None), unknown


def _normal(d: pd.DataFrame, anchors: list[int]) -> float | None:
    bad = np.zeros(len(d), bool)
    for a in anchors:
        bad[max(0, a - WIN_BEFORE): a + AFTER + 1] = True
    x = d["r"].abs().where(~bad & (d["date"] >= FROM)).dropna()
    return float(x.mean()) if len(x) >= 60 else None


def _words(ratio: float) -> str:
    return "calmer than usual" if ratio < CALM else ("choppier than usual" if ratio > CHOPPY else "about usual")


def _stat(vals: list[float]) -> dict | None:
    v = [x for x in vals if x is not None and np.isfinite(x)]
    if len(v) < MIN_N:
        return {"n": len(v), "too_few": True}
    return {"n": len(v), "x": round(float(np.median(v)), 2), "share_above_1": round(float(np.mean([x > 1 for x in v])), 2), "words": _words(float(np.median(v))), "small": len(v) < SMALL_N}


def events(bars: pd.DataFrame, earn: pd.DataFrame | None) -> dict:
    """Per-event ratios against the stock's own normal day. Returns {"normal", "earn": [...], "big": [...], "unknown_timing"}."""
    d = _prep(bars)
    dates = pd.DatetimeIndex(d["date"])
    anchors, meta = [], []
    unknown = 0
    if earn is not None and len(earn):
        for r in earn.itertuples():
            rd = pd.Timestamp(r.report_date)
            if rd < FROM:
                continue
            i, unk = anchor_index(dates, rd, getattr(r, "when", None))
            if i is None or i < WIN_BEFORE + 1 or i + AFTER >= len(d):         # the window must be complete and in the past
                continue
            anchors.append(i)
            meta.append((i, unk, str(rd.date())))
            unknown += int(unk)
    normal = _normal(d, anchors)
    out = {"normal": normal, "earn": [], "big": [], "unknown_timing": unknown, "n_earn": len(anchors)}
    if not normal:
        return out
    ab = d["r"].abs().to_numpy()
    for i, unk, rd in meta:
        run = {k: float(np.nanmean(ab[i - k: i])) / normal for k in OFFSETS}        # the k sessions before the anchor session
        out["earn"].append({"report": rd, "date": str(d["date"].iloc[i].date()), "move": float(d["r"].iloc[i]), "x": abs(float(d["r"].iloc[i])) / normal,
                            "run": run, "after": float(np.nanmean(ab[i + 1: i + 1 + AFTER])) / normal, "unknown_timing": unk})
    # big-move days outside any earnings window: |move| >= BIG_X * trailing stdev known the session before
    sd = d["r"].rolling(TRAIL).std().shift(1)
    inwin = np.zeros(len(d), bool)
    for a in anchors:
        inwin[max(0, a - WIN_BEFORE): a + AFTER + 1] = True
    last = -10**9
    for i in range(TRAIL + 1, len(d) - AFTER):
        if d["date"].iloc[i] < FROM or inwin[i] or not np.isfinite(sd.iloc[i]) or sd.iloc[i] <= 0:
            continue
        if abs(d["r"].iloc[i]) >= BIG_X * sd.iloc[i] and i - last >= GAP:
            last = i
            out["big"].append({"date": str(d["date"].iloc[i].date()), "move": float(d["r"].iloc[i]), "after": float(np.nanmean(ab[i + 1: i + 1 + AFTER])) / normal})
    return out


def card(ev: dict) -> dict:
    """The three plain facts for one stock (or for the pooled list), every one with its n."""
    e = ev["earn"]
    last4 = [{"report": x["report"], "date": x["date"], "move_pct": round(x["move"] * 100, 1), "x": round(x["x"], 1)} for x in e[-4:]]
    return {"normal_day_pct": None if not ev["normal"] else round(ev["normal"] * 100, 2),
            "runup": {str(k): _stat([x["run"][k] for x in e]) for k in OFFSETS},
            "anchor": {**(_stat([x["x"] for x in e]) or {}), "last4": last4},
            "after_earnings": _stat([x["after"] for x in e]),
            "after_big": _stat([x["after"] for x in ev["big"]]),
            "n_earn": ev["n_earn"], "unknown_timing": ev["unknown_timing"]}


def pooled(evs: list[dict]) -> dict:
    """All names together (each event keeps its own stock's normal day), so a stock with 9 reports can still be read against ~350."""
    allv = {"normal": 1.0, "earn": [x for v in evs for x in v["earn"]], "big": [x for v in evs for x in v["big"]],
            "unknown_timing": sum(v["unknown_timing"] for v in evs), "n_earn": sum(v["n_earn"] for v in evs)}
    c = card(allv)
    c["normal_day_pct"] = None
    c["anchor"].pop("last4", None)
    return c
