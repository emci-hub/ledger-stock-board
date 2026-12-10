"""Event decay curves (emci 2026-12-10, "What's driving it"). Descriptive only, not a trial.

Every dated event that free data can give is placed on its Day 0 (the first session that could react to it):
  EARNINGS: reaction day (before-open report = report day; after-close = next session; unknown timing = skipped)
  CPI / JOBS / FOMC: release day (official Fed/BLS calendar, calendars/macro_us.csv)
  8-K by item code (RESTATEMENT, CYBER_INCIDENT, LEADER_CHANGE, ACQUISITION_DONE, DEAL_SIGNED, RESTRUCTURING,
    IMPAIRMENT, COMPANY_NEWS): first open after SEC acceptance; earnings 8-Ks (2.02) are not news
  LATE_FILING: NT 10-Q / NT 10-K (SEC Rule 12b-25), first open after acceptance
Then, for days -5..+20 around Day 0: |abnormal move| (stock minus SPY, %) divided by the ticker's average QUIET-day
|abnormal move| (1.0 = a normal day), cumulative abnormal return, and ATM IV / pre-event IV. "Back to normal" =
the first day from which the average curve stays within normal_ratio for normal_run days. Other events can overlap
a window (that is noted, not removed). Not available on free data yet: product launches, index adds, deal rumours.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .regimes import settings as reg_settings


def settings(cfg: dict) -> dict:
    return (cfg.get("driver_lab") or {}).get("decay") or {}


def _idx(days: pd.DatetimeIndex, d) -> int | None:
    i = days.searchsorted(pd.Timestamp(d))
    return int(i) if i < len(days) and (days[i] - pd.Timestamp(d)).days <= 4 else None


def _known_at_open(days: pd.DatetimeIndex, accepted, filed, open_hm: tuple[int, int]) -> int | None:
    acc = pd.to_datetime(accepted, utc=True, errors="coerce")
    if pd.notna(acc):
        et = acc.tz_convert("America/New_York")
        day, before = et.normalize().tz_localize(None), (et.hour, et.minute) < open_hm
    else:
        day, before = pd.Timestamp(filed).normalize(), False
    i = days.searchsorted(day)
    if i >= len(days):
        return None
    if days[i] == day and not before:
        i += 1
    return int(i) if i < len(days) else None


def events(days, earnings: pd.DataFrame | None, macro: pd.DataFrame | None, filings: pd.DataFrame | None,
           cfg: dict, timing=None) -> pd.DataFrame:
    """Day-0 index and type of every dateable event. Columns: i, date, type, detail."""
    D, R = settings(cfg), reg_settings(cfg)
    days = pd.DatetimeIndex(sorted(pd.to_datetime(pd.Series(days)).unique()))
    hm = tuple(int(x) for x in R["market_open_et"].split(":"))
    out = []
    if earnings is not None and len(earnings):
        for rd, when in earnings[["report_date", "when"]].itertuples(index=False) if "when" in earnings else \
                ((r, None) for r in earnings["report_date"]):
            w = str(when).lower() if isinstance(when, str) else ""
            t = "bmo" if any(s in w for s in ("before", "bmo", "pre")) else "amc" if any(
                s in w for s in ("after", "amc", "post")) else None
            i = _idx(days, rd)
            if t is None or i is None:
                continue
            i = i if t == "bmo" else i + 1
            if i < len(days):
                out.append((i, "EARNINGS", f"report {pd.Timestamp(rd).date()} ({t})"))
    if macro is not None:
        for d, ev in macro[["date", "event"]].itertuples(index=False):
            i = _idx(days, d)
            if i is not None:
                out.append((i, ev, str(pd.Timestamp(d).date())))
    if filings is not None and len(filings):
        late = {f.upper() for f in D["late_filing_forms"]}
        for r in filings.itertuples(index=False):
            form = str(r.form).upper()
            items = getattr(r, "items", None)
            typ = None
            if form in late:
                typ = "LATE_FILING"
            elif form in ("8-K", "8-K/A") and isinstance(items, str) and items.strip():
                codes = [c.strip() for c in items.split(",")]
                typ = next((v for k, v in D["eightk_types"].items() if k in codes), None)
            if typ is None:
                continue
            i = _known_at_open(days, getattr(r, "accepted", None), r.filed, hm)
            if i is not None:
                out.append((i, typ, f"{form} {items or ''} filed {pd.Timestamp(r.filed).date()}".strip()))
    df = pd.DataFrame(out, columns=["i", "type", "detail"])
    df["date"] = days[df["i"].to_numpy()] if len(df) else pd.Series(dtype="datetime64[ns]")
    return df.drop_duplicates(["i", "type"]).sort_values("i").reset_index(drop=True)


def paths(ticker: str, frame: pd.DataFrame, ev: pd.DataFrame, baseline_move: float, cfg: dict) -> pd.DataFrame:
    """frame: date, abn (stock - SPY daily %, NaN for SPY itself if no bench), iv_atm. One row per event x day k."""
    D = settings(cfg)
    lo, hi = D["window"]
    b0, b1 = D["baseline_skip"]
    abn = frame["abn"].to_numpy(dtype="float64")
    iv = frame["iv_atm"].to_numpy(dtype="float64") if "iv_atm" in frame else np.full(len(frame), np.nan)
    rows = []
    for e in ev.itertuples(index=False):
        if e.i + lo < 0 or e.i + hi >= len(frame):
            continue
        pre = iv[max(e.i + b0, 0):e.i + b1 + 1] if e.i + b1 >= 0 else np.array([])
        base_iv = float(np.mean(pre[np.isfinite(pre)])) if np.isfinite(pre).any() else np.nan
        car = 0.0
        for k in range(lo, hi + 1):
            a = abn[e.i + k]
            if k >= 0 and np.isfinite(a):
                car += a
            rows.append({"ticker": ticker, "type": e.type, "event_date": e.date, "k": k,
                         "abs_ratio": abs(a) / baseline_move if np.isfinite(a) and baseline_move > 0 else np.nan,
                         "abn": a, "car": car if k >= 0 else np.nan,
                         "iv_ratio": iv[e.i + k] / base_iv if np.isfinite(base_iv) and base_iv > 0 else np.nan})
    return pd.DataFrame(rows)


def back_to_normal(curve: pd.Series, limit: float, run: int) -> float:
    """First k >= 0 from which the curve stays <= limit for `run` days in a row. NaN if never inside the window."""
    c = curve[curve.index >= 0]
    ok = (c <= limit).to_numpy()
    for j in range(len(ok) - run + 1):
        if ok[j:j + run].all():
            return float(c.index[j])
    return np.nan


def summarize(allpaths: pd.DataFrame, cfg: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(summary per event type, average curve per type x k). Median across events, n shown everywhere."""
    D = settings(cfg)
    if allpaths.empty:
        return pd.DataFrame(), pd.DataFrame()
    curve = allpaths.groupby(["type", "k"]).agg(abs_ratio=("abs_ratio", "mean"), iv_ratio=("iv_ratio", "mean"),
                                                car=("car", "median"), n=("abs_ratio", "count")).reset_index()
    rows = []
    for typ, g in allpaths.groupby("type"):
        n = g.groupby(["ticker", "event_date"]).ngroups
        c = curve[curve["type"] == typ].set_index("k")
        day0 = g[g["k"] == 0]
        end = g[g["k"] == D["window"][1]]
        five = g[g["k"] == 5]
        rows.append({"type": typ, "events": n, "tickers": g["ticker"].nunique(),
                     "day0_x_normal": round(float(day0["abs_ratio"].mean()), 2),
                     "median_abs_day0_pct": round(float(day0["abn"].abs().median()), 2),
                     "days_to_normal_move": back_to_normal(c["abs_ratio"], D["normal_ratio"], D["normal_run"])
                     if n >= D["min_events"] else np.nan,
                     "iv_day0_vs_before": round(float(day0["iv_ratio"].mean()), 3) if day0["iv_ratio"].notna().any() else np.nan,
                     "days_to_normal_iv": back_to_normal(c["iv_ratio"], D["iv_normal"], D["normal_run"])
                     if n >= D["min_events"] and c["iv_ratio"].notna().any() else np.nan,
                     "median_car_5d": round(float(five["car"].median()), 2),
                     "median_abs_car_20d": round(float(end["car"].abs().median()), 2),
                     "share_up_20d": round(float((end["car"] > 0).mean() * 100), 0) if len(end) else np.nan})
    return pd.DataFrame(rows).sort_values("events", ascending=False), curve
