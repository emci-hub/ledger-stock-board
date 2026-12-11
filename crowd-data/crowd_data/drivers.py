"""Driver classifier ("What's driving it" Part 2 / Part 7 step 1). A rules table, not ML. Descriptive, not a trial.

Each ticker-day gets 0..n driver tags from dated events only (earnings calendar, macro calendar, 8-Ks, spillover):
  driver = the filing's keyword hint (filing_text) if any, else driver_lab.classifier.driver_of_type
  scope  = WORLD (whole market: CPI, jobs, FOMC) / SECTOR (spillover from a related pillar name) / COMPANY (its own)
  window = the event type's decay window (frozen from early years when driver_lab.freeze is on). Only scheduled types
           (known in advance) may tag days before Day 0; an unscheduled 8-K never tags a day before it was public.
Every tag keeps its evidence (EDGAR link, calendar source URL, store name). A QUIET day moving more than big_move_x
times the ticker's average QUIET-day move is UNEXPLAINED (a missed event or real noise: check it).

Spillover (emci 2026-12-10 13:10Z): a pillar name's own event (e.g. NVDA leader change) is also an EVENT for names
whose daily moves were correlated with it over the corr_days ENDING THE DAY BEFORE Day 0 (dated, no look-ahead).
The relation used (correlation, period) is stored with the tag. Unrelated names on the same days are kept as the
comparison group.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def settings(cfg: dict) -> dict:
    return (cfg.get("driver_lab") or {}).get("classifier") or {}


def driver_of(typ: str, hint, cfg: dict) -> str:
    if isinstance(hint, str) and hint:
        return hint
    return (settings(cfg).get("driver_of_type") or {}).get(typ, "NEWS")


def scope_of(typ: str, cfg: dict) -> str:
    m = settings(cfg).get("scope_of_type") or {}
    return m.get(typ, m.get("default", "COMPANY"))


def _days(days) -> pd.DatetimeIndex:
    return pd.DatetimeIndex(sorted(pd.to_datetime(pd.Series(days)).unique()))


def tag_days(days, ev: pd.DataFrame, windows: dict, cfg: dict) -> pd.DataFrame:
    """date, regime, drivers, scopes, reasons, evidence (each ';'-joined, one entry per covering event)."""
    C = settings(cfg)
    fb = tuple(((cfg.get("driver_lab") or {}).get("decay") or {}).get("chunk_fallback", [0, 3]))
    sched = set(C.get("scheduled_types") or [])
    days = _days(days)
    n = len(days)
    drv, scp, why, evd = ([set() for _ in range(n)] for _ in range(4))
    for e in ev.itertuples(index=False):
        wtype = getattr(e, "window_type", None)
        wtype = wtype if isinstance(wtype, str) and wtype else e.type      # NaN after a concat is not a type
        a, b = windows.get(wtype, fb)
        if e.type not in sched and not (e.type == "SPILLOVER" and wtype in sched):
            a = max(a, 0)                                  # unscheduled: never before it was public
        d = driver_of(e.type, getattr(e, "hint", None), cfg)
        s = getattr(e, "scope", None)
        s = s if isinstance(s, str) and s else scope_of(e.type, cfg)
        for j in range(max(e.i + a, 0), min(e.i + b, n - 1) + 1):
            drv[j].add(d)
            scp[j].add(s)
            why[j].add(f"{e.type} {pd.Timestamp(e.date).date()} d{j - e.i:+d}" +
                       (f" [{e.detail}]" if e.type == "SPILLOVER" else ""))
            src = getattr(e, "evidence", None)
            if isinstance(src, str):
                evd[j].add(src)
    j = lambda xs: [";".join(sorted(x)) for x in xs]  # noqa: E731
    return pd.DataFrame({"date": days, "regime": ["EVENT" if x else "QUIET" for x in drv],
                         "drivers": j(drv), "scopes": j(scp), "reasons": j(why), "evidence": j(evd)})


def classify(frame: pd.DataFrame, ev: pd.DataFrame, windows: dict, cfg: dict) -> tuple[pd.DataFrame, float]:
    """frame: date, abn (move vs benchmark, %). Returns (tags + move_x + unexplained, average QUIET |abn|)."""
    t = tag_days(frame["date"], ev, windows, cfg)
    abn = frame.set_index(pd.to_datetime(frame["date"]))["abn"].reindex(t["date"]).to_numpy(dtype="float64")
    q = np.abs(abn[(t["regime"] == "QUIET").to_numpy() & np.isfinite(abn)])
    base = float(q.mean()) if len(q) else np.nan
    t["move_x"] = np.abs(abn) / base if base and base > 0 else np.nan
    t["unexplained"] = (t["regime"] == "QUIET") & (t["move_x"] > settings(cfg)["big_move_x"])
    return t, base


def spillover(src_events: dict[str, pd.DataFrame], rets: dict[str, pd.Series], cfg: dict,
              relations: pd.DataFrame | None = None) -> pd.DataFrame:
    """One row per (pillar event, other ticker): corr over the corr_days sessions before Day 0, related flag, and
    (step 1b) the newest 10-K link between the two filed BEFORE Day 0 (link, share_pct, link_url; None = no link).
    rets: ticker -> daily % move Series indexed by date."""
    from .relations import link_before
    S = settings(cfg).get("spillover") or {}
    rows = []
    for p in S.get("pillars") or []:
        ev, rp = src_events.get(p), rets.get(p)
        if ev is None or rp is None or ev.empty:
            continue
        ev = ev[ev["type"].isin(S["source_types"])]
        for e in ev.itertuples(index=False):
            d0 = pd.Timestamp(e.date)
            for o, ro in rets.items():
                if o == p:
                    continue
                both = pd.concat([rp, ro], axis=1, join="inner").dropna()
                both = both[both.index < d0].tail(S["corr_days"])
                c = float(both.iloc[:, 0].corr(both.iloc[:, 1])) if len(both) >= max(20, S["corr_days"] // 2) else np.nan
                rows.append({"pillar": p, "type": e.type, "date": d0, "ticker": o, "corr": c,
                             "corr_from": both.index.min() if len(both) else pd.NaT,
                             "corr_to": both.index.max() if len(both) else pd.NaT,
                             "related": bool(np.isfinite(c) and c >= S["min_corr"]),
                             "evidence": getattr(e, "evidence", None)})
                lk = link_before(relations, p, o, d0)
                rows[-1].update({"link": lk["relation"] if lk else None, "share_pct": lk["share_pct"] if lk else np.nan,
                                 "link_url": lk["url"] if lk else None})
    return pd.DataFrame(rows, columns=["pillar", "type", "date", "ticker", "corr", "corr_from", "corr_to", "related",
                                       "evidence", "link", "share_pct", "link_url"])


def spill_events(pairs: pd.DataFrame, ticker: str, days) -> pd.DataFrame:
    """Related pairs for one ticker -> events (i, type SPILLOVER, window_type = the pillar event's type)."""
    days = _days(days)
    rows = []
    for r in pairs[(pairs["ticker"] == ticker) & pairs["related"]].itertuples(index=False):
        i = int(days.searchsorted(r.date))
        if i >= len(days) or (days[i] - r.date).days > 4:
            continue
        rows.append({"i": i, "type": "SPILLOVER", "date": days[i], "window_type": r.type, "hint": None,
                     "severity": np.nan, "evidence": r.evidence,
                     "detail": f"{r.pillar} {r.type}, corr {r.corr:.2f} over "
                               f"{pd.Timestamp(r.corr_from).date()}..{pd.Timestamp(r.corr_to).date()}"})
    return pd.DataFrame(rows, columns=["i", "type", "date", "window_type", "hint", "severity", "evidence", "detail"])


def spill_effect(pairs: pd.DataFrame, abn_x: dict[str, pd.Series], by_link: bool = False) -> pd.DataFrame:
    """Day-0 |move| (x normal) of related vs unrelated names on pillar event days. abn_x: ticker -> Series date->x.
    by_link: also split by the 10-K link known before Day 0 ('none' = no link)."""
    if pairs.empty:
        return pd.DataFrame()
    p = pairs.copy()
    p["day0_x"] = [abn_x.get(t, pd.Series(dtype=float)).get(d, np.nan) for t, d in zip(p["ticker"], p["date"])]
    keys = ["pillar", "type", "related"]
    if by_link:
        p["link"] = p["link"].fillna("none") if "link" in p else "none"
        keys.append("link")
    g = p.groupby(keys)
    out = g.agg(n=("day0_x", lambda s: int(s.notna().sum())), avg_corr=("corr", "mean"),
                day0_x_normal=("day0_x", "mean")).reset_index()
    return out.round({"avg_corr": 2, "day0_x_normal": 2})
