"""Timelines, regime gauge, quiet baseline, transition band, unexplained-quiet alarm (unified app, emci 2026-12-11).
Counted, no AI. Per ticker and day: good / bad / mixed shade from the decaying pressure of that ticker's event objects.
  pressure(side) = sum of grade/10 x linear decay over the pool's decay days; the strongest item counts fully and the
  others only `stack_extra` (step 0 measured stacks as sub-additive: 0.56 vs 0.75 single reference) = saturation.
  band = days after the last shade while pressure is below `shade_min` and within `band_days` (not clean quiet);
  quiet = no pressure outside the band; an unexplained quiet day = quiet and |abn| >= big_x x quiet baseline.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def settings(cfg: dict) -> dict:
    return cfg["driver_lab"]["timelines"]


def _side_pressure(n: int, items: list[tuple[int, float, int]], extra: float) -> np.ndarray:
    contrib = [[] for _ in range(n)]
    for i, mag, dec in items:
        for k in range(dec + 1):
            if i + k < n:
                contrib[i + k].append(mag * (1 - k / (dec + 1)))
    out = np.zeros(n)
    for j, c in enumerate(contrib):
        if c:
            c = sorted(c, reverse=True)
            out[j] = c[0] + extra * sum(c[1:])
    return out


def build(day: pd.DataFrame, objs: pd.DataFrame, base: float, cfg: dict) -> pd.DataFrame:
    """day: date, abn. objs: this ticker's event objects (needs i, tier, grade, pool)."""
    S = settings(cfg)
    n = len(day)
    dec = S["decay_days"]
    good, bad = [], []
    for r in objs.itertuples(index=False):
        if pd.isna(r.i) or pd.isna(r.grade):
            continue
        item = (int(r.i), float(r.grade) / 10.0, int(dec.get(r.pool, dec["default"])))
        (good if r.tier == "good" else bad).append(item)
    gp, bp = _side_pressure(n, good, S["stack_extra"]), _side_pressure(n, bad, S["stack_extra"])
    mn = S["shade_min"]
    state, last_shade = [], -10**9
    abn = day["abn"].to_numpy(dtype="float64")
    unexpl = []
    for j in range(n):
        if gp[j] >= mn and bp[j] >= mn:
            s = "mixed"
        elif gp[j] >= mn:
            s = "good"
        elif bp[j] >= mn:
            s = "bad"
        elif gp[j] + bp[j] > 0 or j - last_shade <= S["band_days"]:
            s = "band"
        else:
            s = "quiet"
        if s in ("good", "bad", "mixed"):
            last_shade = j
        state.append(s)
        unexpl.append(bool(s == "quiet" and np.isfinite(abn[j]) and base and base > 0 and abs(abn[j]) >= S["big_x"] * base))
    return pd.DataFrame({"date": day["date"].to_numpy(), "state": state, "good_p": gp.round(3), "bad_p": bp.round(3), "unexplained": unexpl})


def segments(tl: pd.DataFrame, last_days: int) -> list[dict]:
    t = tl.tail(last_days)
    out, start, cur = [], None, None
    for d, s in zip(t["date"], t["state"]):
        if s != cur:
            if cur is not None:
                out.append({"from": str(pd.Timestamp(start).date()), "to": str(pd.Timestamp(prev).date()), "state": cur})
            start, cur = d, s
        prev = d
    if cur is not None:
        out.append({"from": str(pd.Timestamp(start).date()), "to": str(pd.Timestamp(prev).date()), "state": cur})
    return out


def gauge(tl: pd.DataFrame, cfg: dict) -> dict:
    """Where the ticker stands on its last day, plus the unexplained-quiet alarm (rate in the last window vs its own history)."""
    S = settings(cfg)
    if tl.empty:
        return {}
    last = tl.iloc[-1]
    quiet = tl[tl["state"] == "quiet"]
    hist_rate = float(quiet["unexplained"].mean()) if len(quiet) else np.nan
    recent = tl.tail(S["alarm_window"])
    rq = recent[recent["state"] == "quiet"]
    hits = int(rq["unexplained"].sum())
    rate = float(rq["unexplained"].mean()) if len(rq) else np.nan
    alarm = bool(hits >= S["alarm_min_hits"] and np.isfinite(hist_rate) and hist_rate > 0 and np.isfinite(rate) and rate >= S["alarm_x"] * hist_rate)
    return {"as_of": str(pd.Timestamp(last["date"]).date()), "state": last["state"], "good_pressure": float(last["good_p"]),
            "bad_pressure": float(last["bad_p"]), "quiet_days": int(len(quiet)),
            "unexplained_quiet_days_recent": hits, "unexplained_rate_recent": None if not np.isfinite(rate) else round(rate, 3),
            "unexplained_rate_history": None if not np.isfinite(hist_rate) else round(hist_rate, 3), "alarm": alarm}
