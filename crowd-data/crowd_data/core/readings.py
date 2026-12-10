"""How close each setup came on the run day, per ticker (dial signals.ticker_board). Display only.

Every reading is the same number the setup's own rule compares against its config trigger, reported as is:
no new maths, no scoring, never a guess. Where a setup can't run or is switched off by its own rule, the
reading says why in plain words (`off`). /signals shows these on each stock's page ("Every stock we watch").
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .. import strategies as S


def _f(x):
    return None if x is None or (isinstance(x, float) and not np.isfinite(x)) or pd.isna(x) else round(float(x), 2)


def _r(value=None, trigger=None, unit=None, better="higher", off=None):
    return {"value": _f(value), "trigger": _f(trigger), "unit": unit, "better": better, "off": off}


def _next_report(ctx, as_of):
    e = S._earnings(ctx)
    if e.empty:
        return None
    d = pd.to_datetime(e["report_date"])
    d = d[d > as_of]
    return None if d.empty else d.min()


def near_52w_high(s, p, ctx, as_of):
    hi = s["adj_high"].rolling(p["lookback_days"], min_periods=p["lookback_days"]).max().iloc[-1]
    if pd.isna(hi):
        return _r(off="less than a year of prices")
    return _r((1 - s["adj_close"].iloc[-1] / hi) * 100, p["within_pct"], "% below the year's high", "lower")


def near_52w_low(s, p, ctx, as_of):
    lo = s["adj_low"].rolling(p["lookback_days"], min_periods=p["lookback_days"]).min().iloc[-1]
    if pd.isna(lo):
        return _r(off="less than a year of prices")
    return _r((s["adj_close"].iloc[-1] / lo - 1) * 100, p["within_pct"], "% above the year's low", "lower")


def capitulation(s, p, ctx, as_of):
    ma = s["adj_close"].rolling(p["trend_days"]).mean().iloc[-1]
    if pd.isna(ma) or s["adj_close"].iloc[-1] <= ma:
        return _r(off=f"not in an uptrend (below its {p['trend_days']}-day average)")
    rng = (s["adj_high"] - s["adj_low"]).rolling(p["atr_days"]).mean().iloc[-1]
    drop = s["adj_close"].shift(p["drop_days"]).iloc[-1] - s["adj_close"].iloc[-1]
    return _r(drop / rng if rng else np.nan, p["drop_atr"], "x a normal day's range, dropped in 3 days")


def post_earnings_drift(s, p, ctx, as_of):
    e = S._earnings(ctx)
    if e.empty:
        return _r(off="no earnings dates in the data")
    rx = S._reaction_days(e, pd.DatetimeIndex(s["date"]))
    if not (pd.to_datetime(rx["reaction"]) == as_of).any():
        last = pd.to_datetime(rx["reaction"])
        last = last[last <= as_of]
        when = f" (last one {last.max().date()})" if len(last) else ""
        return _r(off=f"only fires the day after an earnings report{when}")
    move = abs(s["adj_close"].iloc[-1] / s["adj_close"].iloc[-2] - 1) * 100
    return _r(move, p["min_move_pct"], "% move on the report")


def pre_earnings_runup(s, p, ctx, as_of):
    nxt = _next_report(ctx, as_of)
    if nxt is None:
        return _r(off="no upcoming report date in the data")
    return _r(off=f"fires {p['days_before']} trading days before the next report ({nxt.date()})")


def _opt_z(s, p, ctx, col, log=False):
    o = S._options(ctx)
    if o.empty:
        return None
    d = S._daily_option_frame(o, s, p)
    if d.empty or d[col].notna().sum() < p["min_history_days"]:
        return None
    x = np.log(d[col].where(d[col] > 0)) if log else d[col]
    z = S._zscore(x, p["history_days"], p["min_history_days"])
    return z.iloc[-1] if pd.Timestamp(d["date"].iloc[-1]) == as_of_of(s) else np.nan


def as_of_of(s):
    return pd.Timestamp(s["date"].iloc[-1])


def iv_spread(s, p, ctx, as_of):
    z = _opt_z(s, p, ctx, "iv_spread")
    if z is None:
        return _r(off="not enough option history")
    return _r(abs(z) if pd.notna(z) else np.nan, p["z_entry"], "how unusual (z), either way")


def put_call_extreme(s, p, ctx, as_of):
    o = S._options(ctx)
    if o.empty or "volume" not in o or o["volume"].isna().all():
        return _r(off="no option volume in the data (free data has it for SPY/QQQ/IWM only)")
    z = _opt_z(s, p, ctx, "pc_ratio", log=True)
    if z is None:
        return _r(off="not enough option history")
    return _r(z, p["z_entry"], "how unusual the fear is (z)")


def trend_break(s, p, ctx, as_of):
    ma = s["adj_close"].rolling(p["trend_days"], min_periods=p["trend_days"]).mean().iloc[-1]
    if pd.isna(ma):
        return _r(off="not enough price history")
    gap = (s["adj_close"].iloc[-1] / ma - 1) * 100
    if gap < 0:
        return _r(off=f"already below its {p['trend_days']}-day average ({gap:.0f}%): the break came earlier")
    return _r(gap, 0, f"% above the {p['trend_days']}-day average", "lower")


def news_shock(s, p, ctx, as_of):
    ret = s["adj_close"].pct_change() * 100
    sd = ret.shift(1).rolling(p["vol_days"], min_periods=p["vol_days"]).std().iloc[-1]
    if pd.isna(sd) or not sd:
        return _r(off="not enough price history")
    if p.get("require_filing", True) and S._filings(ctx).empty:
        return _r(abs(ret.iloc[-1]) / sd, p["shock_sd"], "x a normal day's move",
                  off="no SEC filing data yet (run fetch_filings.py)")
    return _r(abs(ret.iloc[-1]) / sd, p["shock_sd"], "x a normal day's move")


def trend_continuation(s, p, ctx, as_of):
    mid = s["adj_close"].rolling(p["mid_days"]).mean()
    slow = s["adj_close"].rolling(p["slow_days"]).mean().iloc[-1]
    c, m = s["adj_close"].iloc[-1], mid.iloc[-1]
    if pd.isna(slow) or pd.isna(m):
        return _r(off="not enough price history")
    if c > m > slow and m > mid.iloc[-1 - p["slope_days"]]:
        return _r(off="up-trend: waiting for a dip to the 20-day average and a turn back up")
    if c < m < slow and m < mid.iloc[-1 - p["slope_days"]]:
        return _r(off="down-trend: waiting for a bounce to the 20-day average and a turn back down")
    return _r(off="no clear trend (its 50-day and 200-day averages disagree)")


def earnings_vol(s, p, ctx, as_of):
    nxt = _next_report(ctx, as_of)
    if nxt is None:
        return _r(off="no upcoming report date in the data")
    return _r(off=f"fires {p['days_before']} trading days before the next report ({nxt.date()}) if options price in "
                  f"a smaller move than its past reports")


READERS = {"cp_near_52w_high": near_52w_high, "cp_near_52w_low": near_52w_low, "cp_capitulation": capitulation,
           "cp_post_earnings_drift": post_earnings_drift, "cp_pre_earnings_runup": pre_earnings_runup,
           "cp_iv_spread": iv_spread, "cp_put_call_extreme": put_call_extreme, "cp_trend_break": trend_break,
           "cp_news_shock": news_shock, "em_trend_continuation": trend_continuation, "cp_earnings_vol": earnings_vol}


def readings(stock: pd.DataFrame, ctx: dict, as_of, cfg: dict, fired: set) -> list[dict]:
    as_of = pd.Timestamp(as_of)
    s = S._sorted(stock)
    s = s[s["date"] <= as_of].reset_index(drop=True)
    trial = set(cfg["strategies"].get("trial") or [])
    out = []
    for name in cfg["strategies"]["enabled"]:
        p = cfg["strategies"].get(name, {})
        fn = READERS.get(name)
        if s.empty:
            r = _r(off="no prices")
        elif fn is None:
            r = _r(off=None)
        else:
            try:
                r = fn(s, p, ctx or {}, as_of)
            except Exception as e:  # noqa: BLE001 - a reading never breaks the run
                r = _r(off=f"couldn't read ({type(e).__name__})")
        out.append({"setup": name, "fired": name in fired, "trial": name in trial, **r})
    return out
