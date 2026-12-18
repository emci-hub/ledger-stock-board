"""Institution calendar (Amendment 4): dates the big holders are forced or likely to trade, all known in advance (so as-of by construction), plus the SPY
realized-volatility gauge (prior closes only, labelled an ESTIMATE of systematic-fund pressure, never "CTA positioning"). Nothing is guessed: a date without a
written rule or a sourced row in calendars/institution_calendar.csv is simply absent. Sessions come from the caller's own date index (real trading days)."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

CAL_COLUMNS = ["days_to_opex", "is_opex", "is_quad_witching", "days_to_rebalance", "is_month_end", "is_quarter_end", "days_to_13f", "spy_rv_pct", "cal_missing"]


def third_friday(year: int, month: int) -> pd.Timestamp:
    d = pd.Timestamp(year=year, month=month, day=1)
    first_fri = d + pd.Timedelta(days=(4 - d.weekday()) % 7)
    return first_fri + pd.Timedelta(days=14)


def opex_sessions(sessions: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """Monthly option expiry = the third Friday; if that day is not a session (holiday) the session before it."""
    sessions = pd.DatetimeIndex(sorted(sessions))
    out = []
    for y in range(sessions.min().year, sessions.max().year + 1):
        for m in range(1, 13):
            d = third_friday(y, m)
            if d < sessions.min() or d > sessions.max():
                continue
            pos = sessions.searchsorted(d, side="right") - 1
            if pos >= 0:
                out.append(sessions[pos])
    return pd.DatetimeIndex(sorted(set(out)))


def month_ends(sessions: pd.DatetimeIndex) -> pd.DatetimeIndex:
    s = pd.Series(sessions, index=sessions)
    return pd.DatetimeIndex(s.groupby(s.index.to_period("M")).max().to_numpy())


def thirteenf_deadlines(first_year: int, last_year: int) -> pd.DatetimeIndex:
    """Form 13F is due 45 days after each calendar quarter end (SEC rule); a weekend deadline moves to the next business day."""
    out = []
    for y in range(first_year, last_year + 1):
        for qe in (pd.Timestamp(y, 3, 31), pd.Timestamp(y, 6, 30), pd.Timestamp(y, 9, 30), pd.Timestamp(y, 12, 31)):
            d = qe + pd.Timedelta(days=45)
            while d.weekday() >= 5:
                d += pd.Timedelta(days=1)
            out.append(d)
    return pd.DatetimeIndex(out)


def _days_to(sessions: pd.DatetimeIndex, events: pd.DatetimeIndex, cap: int) -> np.ndarray:
    """Sessions from each session to the next event on or after it (0 = today); capped, NaN when no later event is listed."""
    idx = np.arange(len(sessions))
    ev_pos = np.unique(sessions.searchsorted(events, side="left"))
    ev_pos = ev_pos[ev_pos < len(sessions)]
    nxt = np.full(len(sessions), np.nan)
    for i in idx:
        k = ev_pos[ev_pos >= i]
        if len(k):
            nxt[i] = min(k[0] - i, cap)
    return nxt


def realized_vol_pct(spy_close: pd.Series, window: int, lookback: int) -> pd.Series:
    """Percentile of SPY's trailing realized vol among the previous `lookback` sessions, using closes up to the PRIOR session only."""
    r = np.log(spy_close).diff()
    rv = r.rolling(window).std() * np.sqrt(252)
    rv = rv.shift(1)
    return rv.rolling(lookback, min_periods=window).apply(lambda w: float((w[:-1] < w[-1]).mean()), raw=True)


def calendar_table(sessions: pd.DatetimeIndex, spy_close: pd.Series | None, cfg: dict, extra_rebalances: pd.DatetimeIndex | None = None) -> pd.DataFrame:
    S = cfg["league"]["phase2"]["calendar"]
    sess = pd.DatetimeIndex(sorted(set(pd.to_datetime(sessions))))
    op = opex_sessions(sess)
    quad = op[op.month.isin([3, 6, 9, 12])]
    ends = month_ends(sess)
    qends = ends[ends.month.isin([3, 6, 9, 12])]
    rebal = quad if extra_rebalances is None else quad.union(pd.DatetimeIndex(extra_rebalances))
    out = pd.DataFrame({"date": sess})
    out["days_to_opex"] = _days_to(sess, op, int(S["cap_days"]))
    out["is_opex"] = sess.isin(op).astype("float64")
    out["is_quad_witching"] = sess.isin(quad).astype("float64")
    out["days_to_rebalance"] = _days_to(sess, rebal, int(S["cap_days"]))
    out["is_month_end"] = sess.isin(ends).astype("float64")
    out["is_quarter_end"] = sess.isin(qends).astype("float64")
    out["days_to_13f"] = _days_to(sess, thirteenf_deadlines(sess.min().year, sess.max().year + 1), int(S["cap_days"]))
    if spy_close is not None and len(spy_close) > int(S["rv_window"]):
        pct = realized_vol_pct(spy_close.sort_index(), int(S["rv_window"]), int(S["rv_lookback"]))
        out["spy_rv_pct"] = pct.reindex(sess).to_numpy()
    else:
        out["spy_rv_pct"] = np.nan
    out["cal_missing"] = out["spy_rv_pct"].isna().astype("float64")
    return out


def load_sourced(path: Path) -> pd.DataFrame:
    """calendars/institution_calendar.csv: kind,date,source,retrieved. A row with no source or retrieval date is ignored (unsourced dates feed nothing)."""
    if not Path(path).exists():
        return pd.DataFrame(columns=["kind", "date", "source", "retrieved"])
    d = pd.read_csv(path, comment="#", dtype=str).fillna("")
    d = d[(d["source"].str.strip() != "") & (d["retrieved"].str.strip() != "")]
    d["date"] = pd.to_datetime(d["date"], errors="coerce")
    return d.dropna(subset=["date"]).reset_index(drop=True)
