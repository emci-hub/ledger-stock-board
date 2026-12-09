"""Pluggable rule strategies (the Detector). Each turns a ticker's history into signals.

A strategy is a function (stock, params, ctx) -> DataFrame[date, direction]. direction is "C" (bullish:
buy a call) or "P" (bearish: buy a put). ctx carries the other Core facts for the same ticker:
  ctx["options"]  clean options rows (schema.py), may be empty
  ctx["earnings"] earnings rows (report_date, when, surprise_pct, ...), may be empty
Rule: a signal on day D may only use rows dated on or before D (signals are made after D's close).
The look-ahead test checks every registered strategy against changed future stock, options and earnings.
Register with @strategy("name") and enable it in config `strategies.enabled`; every number is in config.

THE SEVEN cp_ STRATEGIES ARE CLAUDE-PROPOSED (2026-12-09), not emci's original a–g. emci asked Claude to
go with its recommendation; swap in the originals any time by adding functions and editing `enabled`.
Each is a crowd-behaviour setup from published research, fitted to the free data we have:
  a cp_volume_breakout     crowd piles in: new N-day high on heavy volume
                           (Gervais, Kaniel & Mingelgrin 2001, high-volume return premium)
  b cp_near_52w_high       anchoring: crowd under-reacts near the 52-week high (George & Hwang 2004)
  c cp_capitulation        panic selling in an uptrend snaps back: short-term reversal on a volume
                           spike (Jegadeesh 1990; Lehmann 1990; Connors-style oversold pullback)
  d cp_post_earnings_drift crowd under-reacts to earnings news: follow a big reaction-day move that
                           agrees with the surprise (Bernard & Thomas 1989)
  e cp_pre_earnings_runup  attention before scheduled news: earnings-announcement premium
                           (Frazzini & Lamont 2007; Barber et al. 2013). Report dates are scheduled
                           weeks ahead, so knowing one N days early is not look-ahead.
  f cp_iv_spread           informed option buyers: call-minus-put implied vol spread at the money
                           predicts the stock (Cremers & Weinbaum 2010). Needs IV: lambdaclass
                           (SPY/QQQ/IWM) and DoltHub single-stock chains both carry it.
  g cp_put_call_extreme    crowd fear/greed: put/call volume ratio at an extreme, traded contrarian
                           (Pan & Poteshman 2006 on option volume; sentiment extremes). Needs option
                           volume, so only fires where it exists (SPY/QQQ/IWM on free data).
These are hypotheses to test, not claims. Expect most to show no edge after costs (PROJECT_CONTEXT
section 8: no rescue indicators).
"""
from __future__ import annotations

from typing import Callable

import numpy as np
import pandas as pd

Strategy = Callable[[pd.DataFrame, dict, dict], pd.DataFrame]
REGISTRY: dict[str, Strategy] = {}


def strategy(name: str):
    def wrap(fn):
        REGISTRY[name] = fn
        return fn
    return wrap


def _empty() -> pd.DataFrame:
    return pd.DataFrame({"date": pd.Series(dtype="datetime64[ns]"), "direction": pd.Series(dtype="string")})


def _out(dates: pd.Series, directions) -> pd.DataFrame:
    if len(dates) == 0:
        return _empty()
    out = pd.DataFrame({"date": pd.to_datetime(pd.Series(dates).values),
                        "direction": pd.Series(directions, dtype="string").values})
    return out.sort_values("date").reset_index(drop=True)


def _sorted(stock: pd.DataFrame) -> pd.DataFrame:
    return stock.assign(date=pd.to_datetime(stock["date"])).sort_values("date").reset_index(drop=True)


def _options(ctx: dict | None) -> pd.DataFrame:
    o = (ctx or {}).get("options")
    return o if o is not None and len(o) else pd.DataFrame()


def _earnings(ctx: dict | None) -> pd.DataFrame:
    e = (ctx or {}).get("earnings")
    return e if e is not None and len(e) else pd.DataFrame()


# ---------------- a ----------------
@strategy("cp_volume_breakout")
def volume_breakout(stock: pd.DataFrame, p: dict, ctx: dict | None = None) -> pd.DataFrame:
    """Close above the prior N-day high on volume >= ratio x the prior N-day average: calls.
    With `puts: true`, the mirror (close below the prior N-day low on heavy volume) gives puts."""
    s = _sorted(stock)
    n = p["lookback_days"]
    heavy = s["adj_volume"] >= p["volume_ratio"] * s["adj_volume"].shift(1).rolling(n).mean()
    up = (s["adj_close"] > s["adj_high"].shift(1).rolling(n).max()) & heavy
    down = (s["adj_close"] < s["adj_low"].shift(1).rolling(n).min()) & heavy if p.get("puts") else up & False
    hit = up | down
    return _out(s.loc[hit, "date"], np.where(up[hit], "C", "P"))


# ---------------- b ----------------
@strategy("cp_near_52w_high")
def near_52w_high(stock: pd.DataFrame, p: dict, ctx: dict | None = None) -> pd.DataFrame:
    """First close within `within_pct` of the trailing 52-week high after at least `reset_days` away: calls."""
    s = _sorted(stock)
    hi = s["adj_high"].rolling(p["lookback_days"], min_periods=p["lookback_days"]).max()
    near = s["adj_close"] >= hi * (1 - p["within_pct"] / 100)
    not_near = (~near & hi.notna()).astype(int)            # warm-up days (no 52-week high yet) never count as away
    away = not_near.shift(1).rolling(p["reset_days"]).sum() >= p["reset_days"]
    hit = near & away & hi.notna()
    return _out(s.loc[hit, "date"], ["C"] * int(hit.sum()))


# ---------------- c ----------------
@strategy("cp_capitulation")
def capitulation(stock: pd.DataFrame, p: dict, ctx: dict | None = None) -> pd.DataFrame:
    """In a long uptrend (close > N-day average), a sharp `drop_days` fall of at least `drop_atr` x the
    average daily range, on volume >= `volume_ratio` x normal: calls (bet on the snap-back)."""
    s = _sorted(stock)
    trend = s["adj_close"] > s["adj_close"].rolling(p["trend_days"]).mean()
    rng = (s["adj_high"] - s["adj_low"]).rolling(p["atr_days"]).mean()
    drop = s["adj_close"].shift(p["drop_days"]) - s["adj_close"]
    heavy = s["adj_volume"] >= p["volume_ratio"] * s["adj_volume"].shift(1).rolling(p["atr_days"]).mean()
    hit = trend & (drop >= p["drop_atr"] * rng) & heavy & rng.gt(0)
    return _out(s.loc[hit, "date"], ["C"] * int(hit.sum()))


def _reaction_days(earn: pd.DataFrame, days: pd.DatetimeIndex) -> pd.DataFrame:
    """The first trading day whose close reflects each report: same day if before the open, else next."""
    e = earn.copy()
    e["report_date"] = pd.to_datetime(e["report_date"])
    after = e["when"].astype("string").str.lower().str.contains("after", na=False) if "when" in e else False
    idx = days.searchsorted(e["report_date"], side="left")
    idx = np.where(after & (idx < len(days)) & (days[np.minimum(idx, len(days) - 1)] == e["report_date"]), idx + 1, idx)
    e["reaction"] = [days[i] if i < len(days) else pd.NaT for i in idx]
    return e.dropna(subset=["reaction"])


# ---------------- d ----------------
@strategy("cp_post_earnings_drift")
def post_earnings_drift(stock: pd.DataFrame, p: dict, ctx: dict | None = None) -> pd.DataFrame:
    """Reaction-day move of at least `min_move_pct` that agrees with the EPS surprise sign: follow it.
    With `require_surprise: false`, the move alone is enough when the surprise is missing."""
    earn = _earnings(ctx)
    if earn.empty:
        return _empty()
    s = _sorted(stock).set_index("date")
    move = (s["adj_close"] / s["adj_close"].shift(1) - 1) * 100
    e = _reaction_days(earn, s.index)
    sp = pd.to_numeric(e["surprise_pct"], errors="coerce") if "surprise_pct" in e else pd.Series(np.nan, index=e.index)
    dates, dirs = [], []
    for (_, r), surprise in zip(e.iterrows(), sp):
        m = move.get(r["reaction"], np.nan)
        if pd.isna(m) or abs(m) < p["min_move_pct"]:
            continue
        if pd.isna(surprise):
            if p["require_surprise"]:
                continue
        elif np.sign(surprise) != np.sign(m):
            continue
        dates.append(r["reaction"])
        dirs.append("C" if m > 0 else "P")
    return _out(pd.Series(dates), dirs)


# ---------------- e ----------------
@strategy("cp_pre_earnings_runup")
def pre_earnings_runup(stock: pd.DataFrame, p: dict, ctx: dict | None = None) -> pd.DataFrame:
    """`days_before` trading days before a scheduled report, if the stock is up over the last
    `trend_days`: calls (attention run-up into the print)."""
    earn = _earnings(ctx)
    if earn.empty:
        return _empty()
    s = _sorted(stock).set_index("date")
    days = s.index
    ret = s["adj_close"] / s["adj_close"].shift(p["trend_days"]) - 1
    report = pd.to_datetime(earn["report_date"])
    idx = days.searchsorted(report, side="left") - p["days_before"]
    dates = sorted({days[i] for i in idx if 0 <= i < len(days) and ret.iloc[i] > p["min_trend_pct"] / 100})
    return _out(pd.Series(dates), ["C"] * len(dates))


def _daily_option_frame(opts: pd.DataFrame, stock: pd.DataFrame, p: dict) -> pd.DataFrame:
    """Per day: ATM call IV minus ATM put IV (same expiry nearest `target_dte`), and put/call volume ratio."""
    o = opts.copy()
    o["date"] = pd.to_datetime(o["date"])
    o["expiry"] = pd.to_datetime(o["expiry"])
    close = _sorted(stock).set_index("date")["close"]
    if "underlying_close" not in o or o["underlying_close"].isna().all():
        o["underlying_close"] = o["date"].map(close)
    o = o.dropna(subset=["underlying_close"])
    o["dte"] = (o["expiry"] - o["date"]).dt.days
    rows = []
    for d, g in o.groupby("date"):
        rec = {"date": d, "iv_spread": np.nan, "pc_ratio": np.nan}
        win = g[(g["dte"] >= p["min_dte"]) & (g["dte"] <= p["max_dte"])]
        if len(win) and "iv" in win:
            exp = win.loc[(win["dte"] - p["target_dte"]).abs().idxmin(), "expiry"]
            e = win[(win["expiry"] == exp) & win["iv"].notna()]
            und = e["underlying_close"].iloc[0] if len(e) else np.nan
            calls, puts = e[e["type"] == "C"], e[e["type"] == "P"]
            if len(calls) and len(puts):
                k = (calls["strike"] - und).abs().idxmin()
                strike = calls.loc[k, "strike"]
                pm = puts[puts["strike"] == strike]
                if len(pm):
                    rec["iv_spread"] = calls.loc[k, "iv"] - pm["iv"].iloc[0]
        if "volume" in g and g["volume"].notna().any():
            cv = g.loc[g["type"] == "C", "volume"].sum()
            pv = g.loc[g["type"] == "P", "volume"].sum()
            rec["pc_ratio"] = pv / cv if cv > 0 else np.nan
        rows.append(rec)
    return pd.DataFrame(rows).sort_values("date").reset_index(drop=True) if rows else pd.DataFrame()


def _zscore(x: pd.Series, n: int, min_periods: int) -> pd.Series:
    """Today's value against the PRIOR n days (today excluded from the baseline)."""
    base = x.shift(1).rolling(n, min_periods=min_periods)
    return (x - base.mean()) / base.std()


# ---------------- f ----------------
@strategy("cp_iv_spread")
def iv_spread(stock: pd.DataFrame, p: dict, ctx: dict | None = None) -> pd.DataFrame:
    """ATM call IV minus put IV unusually high vs its own history (z >= z_entry): calls; unusually low: puts."""
    opts = _options(ctx)
    if opts.empty:
        return _empty()
    d = _daily_option_frame(opts, stock, p)
    if d.empty or d["iv_spread"].notna().sum() < p["min_history_days"]:
        return _empty()
    z = _zscore(d["iv_spread"], p["history_days"], p["min_history_days"])
    up, down = z >= p["z_entry"], z <= -p["z_entry"]
    hit = up | down
    return _out(d.loc[hit, "date"], np.where(up[hit], "C", "P"))


# ---------------- g ----------------
@strategy("cp_put_call_extreme")
def put_call_extreme(stock: pd.DataFrame, p: dict, ctx: dict | None = None) -> pd.DataFrame:
    """Contrarian: put/call volume ratio far above its normal (fear, z >= z_entry): calls.
    With `puts: true`, far below normal (greed): puts. Only where option volume exists."""
    opts = _options(ctx)
    if opts.empty or "volume" not in opts or opts["volume"].isna().all():
        return _empty()
    d = _daily_option_frame(opts, stock, p)
    if d.empty or d["pc_ratio"].notna().sum() < p["min_history_days"]:
        return _empty()
    z = _zscore(np.log(d["pc_ratio"].where(d["pc_ratio"] > 0)), p["history_days"], p["min_history_days"])
    fear = z >= p["z_entry"]
    greed = (z <= -p["z_entry"]) if p.get("puts") else fear & False
    hit = fear | greed
    return _out(d.loc[hit, "date"], np.where(fear[hit], "C", "P"))


def run_strategies(stock: pd.DataFrame, cfg: dict, ctx: dict | None = None) -> pd.DataFrame:
    frames = []
    for name in cfg["strategies"]["enabled"]:
        if name not in REGISTRY:
            raise KeyError(f"strategy {name!r} is enabled in config but not registered")
        sig = REGISTRY[name](stock, cfg["strategies"].get(name, {}), ctx or {})
        if len(sig):
            frames.append(sig.assign(strategy=name))
    if not frames:
        return pd.DataFrame(columns=["date", "direction", "strategy"])
    return pd.concat(frames, ignore_index=True)
