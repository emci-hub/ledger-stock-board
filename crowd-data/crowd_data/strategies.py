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
Coverage-gap setups (2026-12-10, after NVDA sat out a 10-Q shock; docs/plans/signals-tickers/DIAGNOSIS.md).
They start on trial (config strategies.trial): labelled and reported, never picked until they beat the luck bar.
  cp_near_52w_low, cp_trend_break   bear side (most setups above only ever say CALL)
  cp_news_shock                     big one-day move with an SEC filing behind it (needs fetch_filings.py)
  em_trend_continuation             emci's own "trend continuation" (PROJECT_CONTEXT section 2, Detector)
  cp_earnings_vol                   call + put before a report the options under-price (Event Desk pair)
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


def _filings(ctx: dict | None) -> pd.DataFrame:
    f = (ctx or {}).get("filings")
    return f if f is not None and len(f) else pd.DataFrame()


# ---------------- (a) bear side: mirrors of the call-only setups ----------------
@strategy("cp_near_52w_low")
def near_52w_low(stock: pd.DataFrame, p: dict, ctx: dict | None = None) -> pd.DataFrame:
    """First close within `within_pct` of the trailing 52-week low after at least `reset_days` away: puts.
    Mirror of b: stocks near their yearly low keep lagging (George & Hwang 2004 found the 52-week-low side
    of the anchor too)."""
    s = _sorted(stock)
    lo = s["adj_low"].rolling(p["lookback_days"], min_periods=p["lookback_days"]).min()
    near = s["adj_close"] <= lo * (1 + p["within_pct"] / 100)
    not_near = (~near & lo.notna()).astype(int)
    away = not_near.shift(1).rolling(p["reset_days"]).sum() >= p["reset_days"]
    hit = near & away & lo.notna()
    return _out(s.loc[hit, "date"], ["P"] * int(hit.sum()))


@strategy("cp_trend_break")
def trend_break(stock: pd.DataFrame, p: dict, ctx: dict | None = None) -> pd.DataFrame:
    """Close crosses below its `trend_days` average after at least `held_days` straight closes above it: puts
    (long-trend break, Brock, Lakonishok & LeBaron 1992). With `calls: true`, the cross back up gives calls."""
    s = _sorted(stock)
    ma = s["adj_close"].rolling(p["trend_days"], min_periods=p["trend_days"]).mean()
    above = (s["adj_close"] > ma) & ma.notna()
    below = (s["adj_close"] < ma) & ma.notna()
    held_up = above.astype(int).shift(1).rolling(p["held_days"]).sum() >= p["held_days"]
    held_dn = below.astype(int).shift(1).rolling(p["held_days"]).sum() >= p["held_days"]
    down = below & held_up
    up = above & held_dn if p.get("calls") else down & False
    hit = down | up
    return _out(s.loc[hit, "date"], np.where(down[hit], "P", "C"))


# ---------------- (b) shock move, anchored by a filing ----------------
def _earnings_reaction_set(ctx, days: pd.DatetimeIndex) -> set:
    earn = _earnings(ctx)
    if earn.empty:
        return set()
    e = _reaction_days(earn, days)
    return set(pd.to_datetime(e["reaction"]))


@strategy("cp_news_shock")
def news_shock(stock: pd.DataFrame, p: dict, ctx: dict | None = None) -> pd.DataFrame:
    """A one-day move of at least `shock_sd` x its normal daily swing (and `min_move_pct`), with an SEC filing
    of a listed form dated in the `filing_window_days` up to that day: follow the move. Moves that come with
    hard news keep drifting; moves with no news tend to reverse (Chan 2003). Earnings reaction days are left to
    d. With `require_filing: false` the move alone is enough."""
    s = _sorted(stock)
    ret = s["adj_close"].pct_change() * 100
    sd = ret.shift(1).rolling(p["vol_days"], min_periods=p["vol_days"]).std()
    big = (ret.abs() >= p["shock_sd"] * sd) & (ret.abs() >= p["min_move_pct"]) & sd.gt(0)
    if p.get("skip_earnings_days", True):
        rx = _earnings_reaction_set(ctx, pd.DatetimeIndex(s["date"]))
        big &= ~s["date"].isin(rx)
    if p.get("require_filing", True):
        f = _filings(ctx)
        if f.empty:
            return _empty()
        f = f[f["form"].isin(p["filing_forms"])]
        filed = pd.DatetimeIndex(pd.to_datetime(f["filed"]).sort_values().unique())
        if not len(filed):
            return _empty()
        win = pd.Timedelta(days=p["filing_window_days"])
        i = filed.searchsorted(s["date"], side="right") - 1          # newest filing dated on or before the day
        ok = pd.Series([j >= 0 and (d - filed[j]) <= win for j, d in zip(i, s["date"])], index=s.index)
        big &= ok
    return _out(s.loc[big, "date"], np.where(ret[big] > 0, "C", "P"))


# ---------------- (c) emci's named setup: trend continuation ----------------
@strategy("em_trend_continuation")
def trend_continuation(stock: pd.DataFrame, p: dict, ctx: dict | None = None) -> pd.DataFrame:
    """emci's "trend continuation" (PROJECT_CONTEXT section 2, Detector). In an up-trend (close above the
    `mid_days` average, which is above the `slow_days` average and rising), a pullback that touched the
    `fast_days` average in the last `touch_days` days, then a close above the day before's high: calls.
    With `puts: true`, the mirror in a down-trend (bounce to the fast average, then a close below the day
    before's low): puts. Time-series momentum (Moskowitz, Ooi & Pedersen 2012)."""
    s = _sorted(stock)
    fast = s["adj_close"].rolling(p["fast_days"]).mean()
    mid = s["adj_close"].rolling(p["mid_days"]).mean()
    slow = s["adj_close"].rolling(p["slow_days"]).mean()
    rising, falling = mid > mid.shift(p["slope_days"]), mid < mid.shift(p["slope_days"])
    touched_lo = (s["adj_low"] <= fast).astype(int).rolling(p["touch_days"]).max() > 0
    touched_hi = (s["adj_high"] >= fast).astype(int).rolling(p["touch_days"]).max() > 0
    up = (s["adj_close"] > mid) & (mid > slow) & rising & touched_lo & (s["adj_close"] > s["adj_high"].shift(1))
    dn = (s["adj_close"] < mid) & (mid < slow) & falling & touched_hi & (s["adj_close"] < s["adj_low"].shift(1))
    dn = dn if p.get("puts") else dn & False
    hit = (up | dn) & ~(up | dn).shift(1, fill_value=False)       # first day only
    return _out(s.loc[hit, "date"], np.where(up[hit], "C", "P"))


# ---------------- (d) earnings: big move either way ----------------
def _implied_move(chain: pd.DataFrame, und: float, after: pd.Timestamp) -> float:
    """At-the-money call + put mid for the first expiry on or after `after`, as a share of the stock price."""
    if chain.empty or not und or pd.isna(und):
        return np.nan
    c = chain[pd.to_datetime(chain["expiry"]) >= after]
    if c.empty:
        return np.nan
    c = c[pd.to_datetime(c["expiry"]) == pd.to_datetime(c["expiry"]).min()]
    mid = c["mid"] if "mid" in c and c["mid"].notna().any() else (c["bid"] + c["ask"]) / 2
    c = c.assign(_mid=mid, _k=(c["strike"] - und).abs())
    calls, puts = c[c["type"] == "C"], c[c["type"] == "P"]
    if calls.empty or puts.empty:
        return np.nan
    k = calls.loc[calls["_k"].idxmin(), "strike"]
    pm = puts[puts["strike"] == k]
    if pm.empty or pd.isna(pm["_mid"].iloc[0]):
        return np.nan
    return float((calls.loc[calls["_k"].idxmin(), "_mid"] + pm["_mid"].iloc[0]) / und)


@strategy("cp_earnings_vol")
def earnings_vol(stock: pd.DataFrame, p: dict, ctx: dict | None = None) -> pd.DataFrame:
    """`days_before` trading days before a scheduled report, when this stock's own past report-day moves
    (average of the last `past_events`, at least `min_past_events`) are at least `move_ratio` x the move the
    options price in (at-the-money call + put): a call AND a put (a big move either way; the Event Desk's
    two-sided pair). Options often under-price the report move of names that jump on news (Dubinsky,
    Johannes, Kaeck & Seeger 2019 measure the priced-in jump). Report dates are scheduled weeks ahead."""
    earn, opts = _earnings(ctx), _options(ctx)
    if earn.empty or opts.empty:
        return _empty()
    s = _sorted(stock).set_index("date")
    days = s.index
    rx = _reaction_days(earn, days).sort_values("reaction")
    move = (s["adj_close"] / s["adj_close"].shift(1) - 1).abs()
    o = opts.assign(date=pd.to_datetime(opts["date"]))
    dates, dirs = [], []
    for rep in sorted(pd.to_datetime(earn["report_date"]).dropna().unique()):
        i = days.searchsorted(rep, side="left") - p["days_before"]      # scheduled date only, like e
        if i < 1:
            continue
        d = days[i]
        past = rx[rx["reaction"] < d]["reaction"].tail(p["past_events"])
        pm = move.reindex(past).dropna()
        if len(pm) < p["min_past_events"]:
            continue
        chain = o[o["date"] == d]
        im = _implied_move(chain, float(s["close"].iloc[i]), pd.Timestamp(rep) + pd.Timedelta(days=1))
        if pd.isna(im) or im <= 0 or pm.mean() < p["move_ratio"] * im:
            continue
        dates += [d, d]
        dirs += ["C", "P"]
    return _out(pd.Series(dates), dirs)


def freeze_violations(cfg: dict) -> list[str]:
    """Dial strategies.freeze: setups that would run (enabled + trial) but are not on the frozen list."""
    fz = (cfg.get("strategies") or {}).get("freeze") or {}
    if not fz.get("enabled"):
        return []
    allowed = set(fz.get("list") or [])
    return [s for s in cfg["strategies"].get("enabled", []) if s not in allowed]


def check_freeze(cfg: dict) -> None:
    """Stop with a plain message when the freeze dial is on and a setup is not on the list."""
    bad = freeze_violations(cfg)
    if bad:
        raise SystemExit("setup list is frozen (strategies.freeze): " + ", ".join(bad) + " not on strategies.freeze.list. "
                         "Add it there on purpose (it spends the luck budget), or take it out of enabled/trial.")


def tried_setups(cfg: dict) -> list[str]:
    """Every setup ever tried and still on record: enabled (incl. trial) + retired."""
    st = cfg.get("strategies") or {}
    return sorted(set(st.get("enabled") or []) | set(st.get("trial") or []) | set(st.get("retired") or []))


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
