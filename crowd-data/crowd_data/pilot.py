"""Calendar pilot (emci 2026-12-10): the event calendar end to end on a few names for ONE past year, DESCRIPTIVE ONLY.

Shows: events by class, the day calendar (quiet / event / stacked / transition band / unexplained), draft story chains,
how |abnormal move| fades after each class, and every visible tagging failure. Never a return sign, a P&L or odds.
Rules: nothing here tunes a rule; broken plumbing is fixed in its own module; anything that looks tradable goes on the
hypothesis list for pre-registration. The pilot year is spent (marked in PREREGISTRATION).

Draft chain rule (NOT the phase 2 decision tree, which does not exist yet): a story opens on an unscheduled company
event (8-K, late filing) or an UNEXPLAINED big quiet day; any company event within chain_gap_days trading days of the
story's last event joins it. Position: first = trigger; a scheduled event (earnings, a late-filing deadline) = anchor;
else extension. 'resolution' needs the reader's judgement and is left blank in the pilot.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

SCHEDULED = {"EARNINGS", "CPI", "JOBS", "FOMC"}
MACRO = {"CPI", "JOBS", "FOMC"}


def settings(cfg: dict) -> dict:
    return (cfg.get("driver_lab") or {}).get("pilot") or {}


def day_codes(tags: pd.DataFrame, band: tuple[float, float]) -> pd.DataFrame:
    """One code per trading day. tags: date, regime, reasons, move_x, unexplained (drivers.classify).
    S = 2+ events cover the day (stack); E = one event; ! = quiet day moving above the band (UNEXPLAINED-type);
    b = quiet day inside the transition band (draft band, not frozen); . = clean quiet."""
    t = tags.copy()
    n_ev = t["reasons"].fillna("").map(lambda s: len([x for x in s.split(";") if x]))
    lo, hi = band
    mx = t["move_x"]
    code = np.where(n_ev >= 2, "S", np.where(n_ev == 1, "E",
                    np.where(mx > hi, "!", np.where(mx >= lo, "b", "."))))
    t["n_events"] = n_ev
    t["code"] = code
    return t


def month_grid(codes: pd.DataFrame) -> list[str]:
    """Text calendar: one line per month, one character per trading day."""
    out = []
    for m, g in codes.groupby(codes["date"].dt.to_period("M")):
        out.append(f"{m}  {''.join(g['code'])}")
    return out


def chains(ev: pd.DataFrame, codes: pd.DataFrame, gap: int) -> pd.DataFrame:
    """Draft story chains on one ticker. ev: i, date, type, detail (+ reader columns if any), company events only.
    codes: day_codes output with a positional index matching ev['i'] numbering (whole-history day index)."""
    co = ev[~ev["type"].isin(MACRO)].sort_values("i")
    unex = codes[codes["code"] == "!"]
    rows = [(int(r.i), r.date, r.type, r.detail) for r in co.itertuples(index=False)]
    rows += [(int(i), d, "UNEXPLAINED_DAY", f"move {mx:.1f}x normal, no event on the calendar")
             for i, d, mx in zip(unex["i"], unex["date"], unex["move_x"])]
    rows.sort(key=lambda x: x[0])
    out, story, last = [], 0, None
    for i, d, typ, det in rows:
        opens = typ not in SCHEDULED
        if last is None or i - last > gap:
            if not opens:
                out.append({"story": None, "position": "lone scheduled", "i": i, "date": d, "type": typ, "detail": det})
                continue
            story += 1
            pos = "trigger"
        else:
            pos = "anchor" if typ in SCHEDULED or typ == "LATE_FILING" else "extension"
        out.append({"story": story, "position": pos, "i": i, "date": d, "type": typ, "detail": det})
        last = i
    df = pd.DataFrame(out, columns=["story", "position", "i", "date", "type", "detail"])
    return df


def fade(ev: pd.DataFrame, move_x: pd.Series, k_max: int = 5) -> pd.DataFrame:
    """Average |abnormal move| in x-normal units on days 0..k_max after each event class (size only, no sign)."""
    mx = move_x.to_numpy(dtype="float64")
    rows = []
    for typ, g in ev.groupby("type"):
        r = {"type": typ, "n": len(g)}
        for k in range(k_max + 1):
            v = [mx[i + k] for i in g["i"] if i + k < len(mx) and np.isfinite(mx[i + k])]
            r[f"d{k}"] = round(float(np.mean(v)), 2) if v else np.nan
        rows.append(r)
    return pd.DataFrame(rows)


def failures(codes: pd.DataFrame, ev: pd.DataFrame, labels: pd.DataFrame | None, gaps: list[str]) -> list[str]:
    """Every visible tagging problem, in plain words. Not judged: just listed for a person to read."""
    out = list(gaps)
    for r in codes[codes["code"] == "!"].itertuples(index=False):
        out.append(f"{r.date.date()}: quiet on the calendar but moved {r.move_x:.1f}x normal (missed event?)")
    co = ev[ev["type"].isin({"COMPANY_NEWS", "LEADER_CHANGE", "DEAL", "LATE_FILING"}) | ev["type"].str.startswith("8K")]
    if labels is None or not len(labels):
        if len(co):
            out.append(f"{len(co)} filing events have no reader label (filing-ai not run for this name/year)")
    return out


def event_rows(t: str, window: str, tags: pd.DataFrame, codes: pd.DataFrame, ev: pd.DataFrame,
               lo: pd.Timestamp, hi: pd.Timestamp, k_max: int = 5) -> tuple[pd.DataFrame, dict]:
    """Per-event sizes inside one window, normalised by THAT window's clean-quiet baseline (so a louder era does not
    hide inside a whole-history average). tags must carry abn (move vs SPY, %). Size only, never a sign.
    Returns (rows: ticker, window, type, stacked, d0_pct, x0..x{k_max}; window summary dict)."""
    abn = tags["abn"].to_numpy(dtype="float64") if "abn" in tags else np.full(len(tags), np.nan)
    inw = (tags["date"] >= lo) & (tags["date"] <= hi)
    quiet = inw & (codes["code"] == ".")
    base = float(np.nanmean(np.abs(abn[quiet.to_numpy()]))) if quiet.any() else np.nan
    rows = []
    for e in ev[(ev["date"] >= lo) & (ev["date"] <= hi)].itertuples(index=False):
        i = int(e.i)
        r = {"ticker": t, "window": window, "type": e.type, "stacked": bool(codes["code"].iat[i] == "S"),
             "d0_pct": abs(abn[i]) if np.isfinite(abn[i]) else np.nan}
        for k in range(k_max + 1):
            v = abn[i + k] if i + k < len(abn) else np.nan
            r[f"x{k}"] = abs(v) / base if np.isfinite(v) and base > 0 else np.nan
        rows.append(r)
    n = int(inw.sum())
    vc = codes.loc[inw, "code"].value_counts()
    summ = {"ticker": t, "window": window, "days": n, "quiet_base_pct": round(base, 2) if base == base else np.nan,
            "clean_quiet_share": round(float(vc.get(".", 0)) / n, 2) if n else np.nan,
            "unexplained_per_100d": round(100 * float(vc.get("!", 0)) / n, 1) if n else np.nan}
    return pd.DataFrame(rows), summ


def capture_rows(src: str, window: str, ev: pd.DataFrame, abn_by: dict[str, pd.Series], base_by: dict[str, float],
                 lo: pd.Timestamp, hi: pd.Timestamp) -> pd.DataFrame:
    """Neighbour capture on the source's company-event days: each other name's |move vs SPY| on that day in its own
    window-baseline units. Size only (the sign needs link types, phase 5)."""
    co = ev[(~ev["type"].isin(MACRO)) & (ev["date"] >= lo) & (ev["date"] <= hi)]
    rows = []
    for e in co.itertuples(index=False):
        for nb, s in abn_by.items():
            if nb == src or e.date not in s.index or not base_by.get(nb):
                continue
            v = s.get(e.date)
            if pd.notna(v):
                rows.append({"source": src, "neighbour": nb, "window": window, "type": e.type,
                             "capture_x": abs(float(v)) / base_by[nb]})
    return pd.DataFrame(rows)


def regime_table(rows: pd.DataFrame, k_max: int = 5, min_n: int = 5) -> pd.DataFrame:
    """Per class x window: n, median day-0 |move| %, mean x0..x{k_max}, first day back under 1.5x (fade speed),
    stacked vs single day-0 size. Cells under min_n are shown with a flag, never compared."""
    out = []
    for (typ, w), g in rows.groupby(["type", "window"]):
        r = {"type": typ, "window": w, "n": len(g), "d0_pct_median": round(float(g["d0_pct"].median()), 2)}
        curve = [float(g[f"x{k}"].mean()) for k in range(k_max + 1)]
        for k, v in enumerate(curve):
            r[f"x{k}"] = round(v, 2)
        r["back_under_1.5x_day"] = next((k for k, v in enumerate(curve) if v < 1.5), None)
        st, si = g[g["stacked"]], g[~g["stacked"]]
        r["stacked_x0"] = round(float(st["x0"].mean()), 2) if len(st) else np.nan
        r["single_x0"] = round(float(si["x0"].mean()), 2) if len(si) else np.nan
        r["note"] = "small n: describe only" if len(g) < min_n else ""
        out.append(r)
    return pd.DataFrame(out)
