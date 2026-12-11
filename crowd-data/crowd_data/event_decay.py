"""Event decay curves (emci 2026-12-10, "What's driving it"). Descriptive only, not a trial.

Every dated event that free data can give is placed on its Day 0 (the first session that could react to it):
  EARNINGS: reaction day (before-open report = report day; after-close = next session; unknown timing = skipped)
  CPI / JOBS / FOMC: release day (official Fed/BLS calendar, calendars/macro_us.csv)
  8-K by item code (RESTATEMENT, CYBER_INCIDENT, LEADER_CHANGE, ACQUISITION_DONE, DEAL_SIGNED, RESTRUCTURING,
    IMPAIRMENT, COMPANY_NEWS): first open after SEC acceptance; earnings 8-Ks (2.02) are not news
  LATE_FILING: NT 10-Q / NT 10-K (SEC Rule 12b-25), first open after acceptance
Then, for days -5..+20 around Day 0: |abnormal move| (stock minus SPY, %) divided by the ticker's average QUIET-day
|abnormal move| (1.0 = a normal day), cumulative abnormal return, and ATM IV / pre-event IV. "Back to normal" =
the first day from which the average curve stays within normal_ratio for normal_run days. IV is back to normal
when it is within iv_normal of its pre-event level in EITHER direction (an IV crush that stays down is not normal). Other events can overlap
a window (that is noted, not removed). Not available on free data yet: product launches, index adds, deal rumours.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .regimes import settings as reg_settings
from .sources.sec_filings import filing_url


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
           cfg: dict, timing=None, text: pd.DataFrame | None = None) -> pd.DataFrame:
    """Day-0 index and type of every dateable event. Columns: i, date, type, detail, severity, hint, evidence.
    text = keyword scores (filing_text); used for a filing's severity only when driver_lab.filing_text.use_severity
    is on. hint = the keyword driver hint (None without text). evidence = EDGAR link / calendar source / store."""
    D, R = settings(cfg), reg_settings(cfg)
    days = pd.DatetimeIndex(sorted(pd.to_datetime(pd.Series(days)).unique()))
    hm = tuple(int(x) for x in R["market_open_et"].split(":"))
    out = []
    S = D.get("severity") or {}
    sev_of = {}
    if earnings is not None and len(earnings) and "surprise_pct" in earnings:
        big = S.get("earnings_big_surprise_pct", 10)
        for rd, sp in earnings[["report_date", "surprise_pct"]].itertuples(index=False):
            if pd.notna(sp):
                sev_of[pd.Timestamp(rd)] = float(np.sign(sp) * (2 if abs(sp) >= big else 1)) if sp != 0 else 0.0
    by_type = S.get("by_type") or {}
    use_text = bool(((cfg.get("driver_lab") or {}).get("filing_text") or {}).get("use_severity"))
    tmap = {}
    if text is not None and len(text):
        tmap = {a: (sv, dr) for a, sv, dr in text[["accession", "severity", "driver"]].itertuples(index=False)}
    ev_src = {}
    if earnings is not None and len(earnings) and "evidence" in earnings:
        ev_src = {pd.Timestamp(a): b for a, b in earnings[["report_date", "evidence"]].itertuples(index=False)
                  if isinstance(b, str)}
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
                out.append((i, "EARNINGS", f"report {pd.Timestamp(rd).date()} ({t})", sev_of.get(pd.Timestamp(rd), np.nan),
                            None, ev_src.get(pd.Timestamp(rd), "earnings store")))
    if macro is not None:
        src = macro["source"] if "source" in macro else pd.Series([None] * len(macro))
        for d, ev, so in zip(macro["date"], macro["event"], src):
            i = _idx(days, d)
            if i is not None:
                out.append((i, ev, str(pd.Timestamp(d).date()), by_type.get(ev, np.nan), None,
                            so if isinstance(so, str) else "macro calendar"))
    fold = bool(D.get("fold_202_into_earnings"))      # dial (pilot 2026-12-10: 2.02 8-Ks double-counted earnings)
    md = int(((cfg.get("driver_lab") or {}).get("earnings_fallback") or {}).get("match_days", 5))
    rep_days = pd.DatetimeIndex(pd.to_datetime(earnings["report_date"])) if fold and earnings is not None and len(earnings) else None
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
                if rep_days is not None and "2.02" in codes and len(rep_days) and \
                        np.abs((rep_days - pd.Timestamp(r.filed).normalize()).days).min() <= md:
                    continue                               # the earnings release itself: already the EARNINGS event
                typ = next((v for k, v in D["eightk_types"].items() if k in codes), None)
            if typ is None:
                continue
            i = _known_at_open(days, getattr(r, "accepted", None), r.filed, hm)
            if i is not None:
                acc = getattr(r, "accession", None)
                tsev, hint = tmap.get(acc, (np.nan, None))
                sev = tsev if use_text and pd.notna(tsev) else by_type.get(typ, np.nan)
                url = filing_url(getattr(r, "cik", None), acc) or f"SEC {form} filed {pd.Timestamp(r.filed).date()}"
                out.append((i, typ, f"{form} {items or ''} filed {pd.Timestamp(r.filed).date()}".strip(), sev,
                            hint if isinstance(hint, str) else None, url))
    df = pd.DataFrame(out, columns=["i", "type", "detail", "severity", "hint", "evidence"])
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
                     "days_to_normal_iv": back_to_normal((c["iv_ratio"] - 1).abs() + 1, D["iv_normal"], D["normal_run"])
                     if n >= D["min_events"] and c["iv_ratio"].notna().any() else np.nan,
                     "median_car_5d": round(float(five["car"].median()), 2),
                     "median_abs_car_20d": round(float(end["car"].abs().median()), 2),
                     "share_up_20d": round(float((end["car"] > 0).mean() * 100), 0) if len(end) else np.nan})
    return pd.DataFrame(rows).sort_values("events", ascending=False), curve


# ---- stacking: do overlapping events add up, or multiply? ----

def event_moves(ticker: str, frame: pd.DataFrame, ev: pd.DataFrame, baseline_move: float, cfg: dict) -> pd.DataFrame:
    """Per event: day-0 move and the stack_move_days move, both in x-normal units (signed)."""
    D = settings(cfg)
    m = D["stack_move_days"]
    abn = frame["abn"].to_numpy(dtype="float64")
    rows = []
    for e in ev.itertuples(index=False):
        if e.i + m > len(abn) or not baseline_move > 0:
            continue
        rows.append({"ticker": ticker, "i": e.i, "type": e.type, "date": e.date,
                     "severity": getattr(e, "severity", np.nan),
                     "m0": abn[e.i] / baseline_move, "move": np.nansum(abn[e.i:e.i + m]) / baseline_move,
                     "abn_path": abn, "base": baseline_move})
    return pd.DataFrame(rows)


def stacking(moves: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Company events grouped into stacks (Day 0s within stack_days). Compares each stack's actual |move| with the
    sum of what each event type moves ALONE (average over single events), split same- vs opposite-direction.
    ratio > 1 = more than the sum (events amplify), < 1 = less (they overlap or cancel). Descriptive, n shown."""
    D = settings(cfg)
    if moves.empty:
        return pd.DataFrame()
    co = moves[~moves["type"].isin(D["macro_types"])].sort_values(["ticker", "i"]).copy()
    macro_days = {(t, i) for t, i in moves[moves["type"].isin(D["macro_types"])][["ticker", "i"]].itertuples(index=False)}
    stacks = []
    for t, g in co.groupby("ticker"):
        cur = []
        for r in g.itertuples(index=False):
            if cur and r.i - cur[-1].i > D["stack_days"]:
                stacks.append(cur)
                cur = []
            cur.append(r)
        if cur:
            stacks.append(cur)
    singles = pd.DataFrame([{"type": s[0].type, "abs_move": abs(s[0].move), "abs_m0": abs(s[0].m0)}
                            for s in stacks if len(s) == 1])
    alone = singles.groupby("type").mean() if len(singles) else pd.DataFrame(columns=["abs_move", "abs_m0"])
    rows = []
    m = D["stack_move_days"]
    for s in stacks:
        if len(s) == 1:
            rows.append({"kind": "single event", "actual": abs(s[0].move), "expected": alone["abs_move"].get(s[0].type),
                         "macro_day": (s[0].ticker, s[0].i) in macro_days})
            continue
        abn, base = s[0].abn_path, s[0].base
        actual = abs(np.nansum(abn[s[0].i:s[-1].i + m]) / base)
        exp = [alone["abs_move"].get(r.type) for r in s]
        signs = {np.sign(r.m0) for r in s if np.isfinite(r.m0) and r.m0 != 0}
        kind = "stack, same direction" if len(signs) == 1 else "stack, opposite directions"
        second = abs(s[1].m0) / alone["abs_m0"].get(s[1].type) if s[1].type in alone.index and alone["abs_m0"].get(s[1].type) else np.nan
        combo = "+".join(sorted({r.type for r in s}))
        rows.append({"kind": kind, "combo": combo, "actual": actual,
                     "expected": float(np.sum(exp)) if all(x is not None and np.isfinite(x) for x in exp) else np.nan,
                     "second_vs_alone": second, "types": "+".join(r.type for r in s)})
    df = pd.DataFrame(rows)
    df["ratio"] = df["actual"] / df["expected"]
    out = []
    for kind, g in df.groupby("kind"):
        ok = g.dropna(subset=["ratio"])
        out.append({"kind": kind, "n": int(len(g)), "n_with_baseline": int(len(ok)),
                    "avg_actual_x_normal": round(float(g["actual"].mean()), 2),
                    "avg_sum_of_singles": round(float(ok["expected"].mean()), 2) if len(ok) else np.nan,
                    "median_ratio": round(float(ok["ratio"].median()), 2) if len(ok) else np.nan,
                    "share_more_than_sum": round(float((ok["ratio"] > 1).mean() * 100), 0) if len(ok) else np.nan,
                    "second_event_vs_alone": round(float(g["second_vs_alone"].median()), 2)
                    if "second_vs_alone" in g and g["second_vs_alone"].notna().any() else np.nan})
    sg = df[df["kind"] == "single event"]
    single_ref = float(sg.dropna(subset=["ratio"])["ratio"].median()) if len(sg) else np.nan
    for flag, g in sg.groupby(sg["macro_day"].astype(bool)):
        out.append({"kind": "single event ON a macro day" if flag else "single event, no macro day",
                    "n": int(len(g)), "avg_actual_x_normal": round(float(g["actual"].mean()), 2)})
    res = pd.DataFrame(out)
    combos = []
    st = df[df["kind"] != "single event"]
    for combo, g in (st.groupby("combo") if len(st) else []):
        ok = g.dropna(subset=["ratio"])
        combos.append({"combo": combo, "n": int(len(g)), "same_direction": int((g["kind"] == "stack, same direction").sum()),
                       "avg_actual_x_normal": round(float(g["actual"].mean()), 2),
                       "avg_sum_of_singles": round(float(ok["expected"].mean()), 2) if len(ok) else np.nan,
                       "median_ratio": round(float(ok["ratio"].median()), 2) if len(ok) else np.nan,
                       "vs_single_ref": round(float(ok["ratio"].median() / single_ref), 2) if len(ok) and single_ref else np.nan})
    res.attrs["combos"] = pd.DataFrame(combos).sort_values("n", ascending=False) if combos else pd.DataFrame()
    return res


# ---- chunk view: windows sized by each event type's own measured decay ----

def measured_windows(summary: pd.DataFrame, curve: pd.DataFrame, cfg: dict) -> dict[str, tuple[int, int]]:
    """Per event type: (start, end) in trading days around Day 0. end = measured days back to normal (0 = the day
    itself); start = -1 when the day before already moves more than normal_ratio, else 0. Types with too few events
    get chunk_fallback. NOTE: measured on the same history it describes, so fine for a description; any pass/fail
    test must freeze these windows from earlier years first (pre-registration)."""
    D = settings(cfg)
    out = {}
    for r in summary.itertuples(index=False):
        c = curve[curve["type"] == r.type].set_index("k")["abs_ratio"]
        if np.isfinite(r.days_to_normal_move):
            pre = -1 if c.get(-1, 0) > D["normal_ratio"] else 0
            out[r.type] = (pre, int(r.days_to_normal_move))
        else:
            out[r.type] = tuple(D["chunk_fallback"])
    return out


def chunk_tags(days, ev: pd.DataFrame, windows: dict[str, tuple[int, int]], cfg: dict) -> pd.DataFrame:
    """EVENT/QUIET per trading day from the events' own windows. Columns date, regime, reasons."""
    days = pd.DatetimeIndex(sorted(pd.to_datetime(pd.Series(days)).unique()))
    reasons: list[list[str]] = [[] for _ in days]
    fb = tuple(settings(cfg)["chunk_fallback"])
    for e in ev.itertuples(index=False):
        a, b = windows.get(e.type, fb)
        for j in range(max(e.i + a, 0), min(e.i + b, len(days) - 1) + 1):
            reasons[j].append(f"{e.type} {pd.Timestamp(e.date).date()} d{j - e.i:+d}")
    return pd.DataFrame({"date": days, "regime": ["EVENT" if r else "QUIET" for r in reasons],
                         "reasons": ["; ".join(r) for r in reasons]})


def chunks(tags: pd.DataFrame) -> pd.DataFrame:
    """Runs of consecutive same-regime days: regime, start, end, days."""
    r = tags["regime"].to_numpy()
    if not len(r):
        return pd.DataFrame(columns=["regime", "start", "end", "days"])
    brk = np.r_[0, np.flatnonzero(r[1:] != r[:-1]) + 1, len(r)]
    return pd.DataFrame([{"regime": r[a], "start": tags["date"].iloc[a], "end": tags["date"].iloc[b - 1], "days": b - a}
                         for a, b in zip(brk[:-1], brk[1:])])


# ---- severity: does the kind of news predict the move, and the drift AFTER day 0? ----

def severity_table(moves: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Per signed severity bucket (-3..+3, known at the Day-0 open): mean signed Day-0 move vs SPY (%) and the drift
    AFTER Day 0 (days +1..+5 and +1..+20, %). Day 0 itself is not tradable on daily closes (the jump happens at
    the open); the drift is. t = mean / (sd / sqrt(n)), descriptive (no clustering), never a pass/fail."""
    D = settings(cfg)
    if moves.empty or "severity" not in moves:
        return pd.DataFrame()
    co = moves[~moves["type"].isin(D["macro_types"])].dropna(subset=["severity"])
    rows = []
    for r in co.itertuples(index=False):
        a = r.abn_path
        if r.i + 20 >= len(a):
            continue
        rows.append({"severity": int(r.severity), "type": r.type, "day0": a[r.i],
                     "drift5": float(np.nansum(a[r.i + 1:r.i + 6])), "drift20": float(np.nansum(a[r.i + 1:r.i + 21]))})
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    def t(x):
        x = x.dropna()
        return round(float(x.mean() / (x.std(ddof=1) / np.sqrt(len(x)))), 2) if len(x) > 2 and x.std() > 0 else np.nan
    out = []
    for sev, g in df.groupby("severity"):
        out.append({"severity": f"{sev:+d}", "n": int(len(g)), "types": ", ".join(sorted(g["type"].unique())),
                    "day0_mean_pct": round(float(g["day0"].mean()), 2), "share_day0_up": round(float((g["day0"] > 0).mean() * 100)),
                    "drift_1_5_pct": round(float(g["drift5"].mean()), 2), "t_1_5": t(g["drift5"]),
                    "drift_1_20_pct": round(float(g["drift20"].mean()), 2), "t_1_20": t(g["drift20"])})
    return pd.DataFrame(out)


# ---- full cycle: quiet before -> event -> fade -> quiet after. Did the baseline shift? ----

def new_baseline(moves: pd.DataFrame, windows: dict, cfg: dict) -> pd.DataFrame:
    """Per company event type: the baseline_days before the event window vs the baseline_days after the fade
    (window end from the measured decay). Mean daily move vs SPY (drift, %/day) and daily volatility (sd, %), before
    and after. A lasting shift = the event changed the stock's normal, not just a spike. Other events can sit inside
    either stretch (not removed). Descriptive only."""
    D = settings(cfg)
    n = D["baseline_days"]
    fb = tuple(D["chunk_fallback"])
    if moves.empty:
        return pd.DataFrame()
    co = moves[~moves["type"].isin(D["macro_types"])]
    rows = []
    for r in co.itertuples(index=False):
        a, b = windows.get(r.type, fb)
        pre = r.abn_path[max(r.i + a - n, 0):r.i + a]
        lo = r.i + b + 1
        post = r.abn_path[lo:lo + n]
        if len(pre) < n or len(post) < n:
            continue
        rows.append({"type": r.type, "severity": r.severity, "pre_drift": np.nanmean(pre), "post_drift": np.nanmean(post),
                     "pre_vol": np.nanstd(pre, ddof=1), "post_vol": np.nanstd(post, ddof=1)})
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    out = []
    for key, g in list(df.groupby("type")) + [("ALL company events", df)]:
        out.append({"type": key, "n": int(len(g)),
                    "drift_before_pct_day": round(float(g["pre_drift"].mean()), 3),
                    "drift_after_pct_day": round(float(g["post_drift"].mean()), 3),
                    "vol_before_pct": round(float(g["pre_vol"].mean()), 2), "vol_after_pct": round(float(g["post_vol"].mean()), 2),
                    "vol_after_vs_before": round(float((g["post_vol"] / g["pre_vol"]).median()), 2)})
    return pd.DataFrame(out)


def quiet_only(ret: pd.Series, regime: pd.Series) -> dict:
    """How much steadier the stitched QUIET-only series is than the full series (daily % moves)."""
    r = ret.dropna()
    q = r[regime.reindex(r.index) == "QUIET"]
    def stats(x):
        if len(x) < 30:
            return np.nan, np.nan, np.nan
        sd = x.std(ddof=1)
        z = (x - x.mean()) / sd
        return float(sd), float((z ** 4).mean() - 3), float((z.abs() > 3).mean() * 100)
    fv, fk, fb = stats(r)
    qv, qk, qb = stats(q)
    return {"vol_full": round(fv, 2), "vol_quiet": round(qv, 2), "steadier_x": round(fv / qv, 2) if qv else np.nan,
            "fat_tails_full": round(fk, 1), "fat_tails_quiet": round(qk, 1),
            "pct_3sd_days_full": round(fb, 2), "pct_3sd_days_quiet": round(qb, 2)}


# ---- frozen windows (Part 7 step 1): measure on early years, apply to later years, never re-measure silently ----
def freeze_settings(cfg: dict) -> dict:
    return (cfg.get("driver_lab") or {}).get("freeze") or {}


def frozen_record(windows: dict, summary: pd.DataFrame, cfg: dict, as_of: str) -> dict:
    F, D = freeze_settings(cfg), settings(cfg)
    n = dict(zip(summary["type"], summary["events"].astype(int))) if len(summary) else {}
    return {"as_of": as_of, "measured_on": [F["measure_start"], F["measure_end"]],
            "rule": f"back to normal = <= {D['normal_ratio']}x for {D['normal_run']} days; fewer than "
                    f"{D['min_events']} events = fallback {list(D['chunk_fallback'])}",
            "windows": {k: [int(a), int(b)] for k, (a, b) in windows.items()}, "events": n}


def save_frozen(path, record: dict, refreeze: bool = False) -> str:
    """Writes the frozen windows. An existing file is never replaced unless refreeze; then the old one is kept as
    windows_<old as_of>.json beside it. Returns what happened."""
    import json
    from pathlib import Path
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists():
        if not refreeze:
            return f"kept existing {p.name} (use --refreeze to replace it)"
        old = json.loads(p.read_text(encoding="utf-8"))
        stamp = str(old.get("as_of", "old")).replace(":", "").replace(" ", "_")
        p.replace(p.with_name(f"{p.stem}_{stamp}.json"))
    p.write_text(json.dumps(record, indent=2), encoding="utf-8")
    return f"wrote {p.name}"


def load_frozen(path) -> dict[str, tuple[int, int]] | None:
    import json
    from pathlib import Path
    p = Path(path)
    if not p.exists():
        return None
    return {k: (int(a), int(b)) for k, (a, b) in json.loads(p.read_text(encoding="utf-8"))["windows"].items()}
