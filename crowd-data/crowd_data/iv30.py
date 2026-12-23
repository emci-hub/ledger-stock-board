"""One 30-day at-the-money implied vol (iv30) for every stock, every day, from one formula, and the 6-month IV Rank built on it.
emci 2026-12-23: constant maturity so it never jumps when the nearest expiry rolls; the same code reads DoltHub history and the daily Yahoo pull;
a day with no valid pair of expiries is left blank, never guessed (rule 4). Missing input gives None, never a default number.

iv30 for one day: for the expiries inside [min_dte, max_dte] (10..75 days, config iv30) take the ATM IV of the one just at/below 30 days and the one just above,
then interpolate TOTAL VARIANCE (iv^2 * years) to 30 days. ATM IV of one expiry = mean of the call and put at the strike nearest the stock price,
both quotes must pass the quote test (bid > 0, ask >= bid, gap <= max_spread_pct of mid; rows with no bid/ask pass on IV alone only when the source carries none).

6m IV Rank = (iv30 - low) / (high - low) over the last 130 trading days (config iv30.rank_days). Flag: fallback < 60 days, warming 60..129, full >= 130."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

METHOD = "cm30_v1"
SOURCE_ORDER = ("dolthub_options", "yahoo_close", "yahoo_chain")      # DoltHub is end of day, yahoo_close is the 3:35 PM ET pull, yahoo_chain is the 12:30 PM paper-desk pull (only fills a day nothing else has)
OPT_COLS = ["date", "expiry", "strike", "type", "bid", "ask", "iv", "underlying_close", "dte"]


def settings(cfg: dict) -> dict:
    return cfg["iv30"]


def quote_ok(bid, ask, S: dict) -> bool:
    """A usable quote: both sides real, not crossed, gap within the limit. No bid/ask at all (a source that carries none) passes on IV alone."""
    if pd.isna(bid) and pd.isna(ask):
        return True
    if pd.isna(bid) or pd.isna(ask) or bid <= 0 or ask < bid:
        return False
    return (ask - bid) / ((ask + bid) / 2) * 100 <= float(S["max_spread_pct"])


def _side_iv(g: pd.DataFrame, spot: float, S: dict) -> float | None:
    """IV of one side (all calls or all puts) of one expiry AT the stock price: linear in strike between the nearest valid strike at/below and at/above the price.
    Needs a valid quote on both sides of the price, and the two strikes no wider apart than max_strike_gap_pct (a gap that wide is a hole in the chain, not a measurement)."""
    g = g[(pd.to_numeric(g["iv"], errors="coerce") > 0)]
    g = g[[quote_ok(b, a, S) for b, a in zip(g["bid"] if "bid" in g else [np.nan] * len(g), g["ask"] if "ask" in g else [np.nan] * len(g))]]
    if g.empty:
        return None
    k = g.groupby("strike")["iv"].mean()
    lo, hi = k[k.index <= spot], k[k.index >= spot]
    if lo.empty or hi.empty:
        return None
    k0, k1 = float(lo.index.max()), float(hi.index.min())
    if k0 == k1:
        return float(k[k0])
    if (k1 / k0 - 1) * 100 > float(S["max_strike_gap_pct"]):
        return None
    w = (spot - k0) / (k1 - k0)
    return float(k[k0] * (1 - w) + k[k1] * w)


def expiry_atm_iv(g: pd.DataFrame, spot: float, S: dict) -> float | None:
    """ATM IV of ONE expiry: the mean of the call-side and put-side IV read at the stock price (each interpolated between the strikes just around it). None if either side can't be read."""
    c, p = _side_iv(g[g["type"] == "C"], spot, S), _side_iv(g[g["type"] == "P"], spot, S)
    return None if c is None or p is None else (c + p) / 2


def iv30_one_day(chain: pd.DataFrame, spot: float | None, S: dict) -> dict | None:
    """The constant-maturity 30-day ATM IV for one day's chain (columns expiry, strike, type, iv, dte, optional bid/ask).
    Returns {iv30, dte_lo, dte_hi} or None when there is no valid pair of expiries around 30 days (or an exact 30-day expiry)."""
    if chain is None or chain.empty or spot is None or not np.isfinite(spot) or spot <= 0:
        return None
    t0 = float(S["target_dte"])
    c = chain.assign(dte=pd.to_numeric(chain["dte"], errors="coerce"))
    c = c[(c["dte"] >= S["min_dte"]) & (c["dte"] <= S["max_dte"])]
    atm = {}
    for dte, g in c.groupby("dte"):
        v = expiry_atm_iv(g, float(spot), S)
        if v is not None:
            atm[float(dte)] = v
    if t0 in atm:
        return {"iv30": round(atm[t0], 5), "dte_lo": t0, "dte_hi": t0}
    below = [d for d in atm if d < t0]
    above = [d for d in atm if d > t0]
    if not below or not above:
        return None
    lo, hi = max(below), min(above)
    t1, t2, tt = lo / 365.0, hi / 365.0, t0 / 365.0
    w1, w2 = atm[lo] ** 2 * t1, atm[hi] ** 2 * t2
    w = w1 + (w2 - w1) * (tt - t1) / (t2 - t1)
    return {"iv30": round(float(np.sqrt(w / tt)), 5), "dte_lo": lo, "dte_hi": hi}


def iv30_series(df: pd.DataFrame, S: dict) -> pd.DataFrame:
    """One row per day (date, iv30, dte_lo, dte_hi) from a many-day chain frame that carries underlying_close. Days with no valid pair are simply absent."""
    rows = []
    for day, g in df.groupby("date"):
        spot = pd.to_numeric(g["underlying_close"], errors="coerce").dropna()
        r = iv30_one_day(g, float(spot.iloc[0]) if len(spot) else None, S)
        if r:
            rows.append({"date": pd.Timestamp(day), **r})
    return pd.DataFrame(rows, columns=["date", "iv30", "dte_lo", "dte_hi"])


# ---------------------------------------------------------------- store: <data_root>/store/iv30/<T>.parquet
def path(root: Path, t: str) -> Path:
    return Path(root) / "store" / "iv30" / f"{t.upper()}.parquet"


def load(root: Path, t: str) -> pd.DataFrame:
    p = path(root, t)
    if not p.exists():
        return pd.DataFrame(columns=["date", "iv30", "source", "method", "dte_lo", "dte_hi", "pulled_at"])
    d = pd.read_parquet(p)
    d["date"] = pd.to_datetime(d["date"])
    return d.sort_values("date").reset_index(drop=True)


def write(root: Path, t: str, d: pd.DataFrame) -> None:
    p = path(root, t)
    p.parent.mkdir(parents=True, exist_ok=True)
    d.sort_values("date").to_parquet(p, index=False)


def upsert_day(root: Path, t: str, day, row: dict, source: str, pulled_at: str | None = None) -> None:
    """Add or replace one day. A yahoo_close day replaces a yahoo_chain day, never a dolthub_options day (end of day wins)."""
    d = load(root, t)
    day = pd.Timestamp(day)
    old = d[d["date"] == day]
    if len(old) and SOURCE_ORDER.index(old["source"].iloc[0]) < SOURCE_ORDER.index(source):
        return
    d = d[d["date"] != day]
    new = pd.DataFrame([{"date": day, "iv30": row["iv30"], "source": source, "method": METHOD, "dte_lo": row["dte_lo"], "dte_hi": row["dte_hi"], "pulled_at": pulled_at}])
    write(root, t, pd.concat([d, new], ignore_index=True) if len(d) else new)


def history_from_store(root: Path, t: str, S: dict) -> pd.DataFrame:
    return _history(root, t, S)[0]


def _history(root: Path, t: str, S: dict) -> tuple[pd.DataFrame, int]:
    """Recompute the whole history from the stored option files with the ONE formula. Priority by day: dolthub_options > yahoo_chain (older Yahoo pulls only fill days nothing else has).
    yahoo_close days come only from the daily 3:35 PM pull (upsert_day) and are kept as they are."""
    start = pd.Timestamp(S["start"])
    out: dict = {}
    seen: set = set()
    for src in ("dolthub_options", "yahoo_chain"):
        d = Path(root) / "store" / "options" / src / t.upper()
        for f in sorted(d.glob("*.parquet")) if d.exists() else []:
            if int(f.stem) < start.year:
                continue
            df = pd.read_parquet(f)
            df = df[[c for c in OPT_COLS if c in df.columns]]
            df["date"] = pd.to_datetime(df["date"])
            df = df[df["date"] >= start]
            if df.empty:
                continue
            seen |= set(df["date"].unique())
            for r in iv30_series(df, S).itertuples():
                out.setdefault(r.date, (r.iv30, src, r.dte_lo, r.dte_hi))
    rows = [{"date": k, "iv30": v[0], "source": v[1], "method": METHOD, "dte_lo": v[2], "dte_hi": v[3], "pulled_at": None} for k, v in sorted(out.items())]
    return pd.DataFrame(rows, columns=["date", "iv30", "source", "method", "dte_lo", "dte_hi", "pulled_at"]), len(seen)


def rebuild(root: Path, t: str, S: dict) -> dict:
    """Rewrite one ticker's history with the one formula. Keeps any yahoo_close days already pulled (they are not recomputable). Reports how many chain days had no valid pair (blanks)."""
    new, chain_days = _history(root, t, S)
    keep = load(root, t)
    keep = keep[keep["source"] == "yahoo_close"]
    if len(keep):
        new = new[~new["date"].isin(keep["date"])]
        new = pd.concat([new, keep], ignore_index=True)
    if len(new):
        write(root, t, new)
    n = int(len(new))
    return {"ticker": t, "iv30_days": n, "chain_days": int(chain_days), "blank_days": max(int(chain_days) - int((new["source"] != "yahoo_close").sum()), 0),
            "flag": flag_for(min(n, int(S["rank_days"])), S), "first": None if new.empty else str(new["date"].min().date()), "last": None if new.empty else str(new["date"].max().date())}


# ---------------------------------------------------------------- the 6m IV Rank ruler
def flag_for(n: int, S: dict) -> str:
    return "full" if n >= int(S["rank_days"]) else ("warming" if n >= int(S["min_days"]) else "fallback")


def rank_words(rank: float | None, S: dict) -> str | None:
    if rank is None:
        return None
    return "Cheap" if rank < S["cheap_below"] else ("Expensive" if rank > S["expensive_above"] else "Fair")


def rank_gauge(series: pd.Series, S: dict) -> dict:
    """6m IV Rank on the last rank_days trading days of iv30. fallback (< min_days): no rank, the count says so. warming: a rank with its exact day count. full: rank."""
    s = series.dropna().sort_index()
    s = s.iloc[-int(S["rank_days"]):]
    n = int(len(s))
    flag = flag_for(n, S)
    out = {"label": "6m IV Rank", "window_days": int(S["rank_days"]), "n_days": n, "flag": flag, "available": False}
    if n:
        out.update({"asof": str(pd.Timestamp(s.index[-1]).date()), "since": str(pd.Timestamp(s.index[0]).date()), "iv": round(float(s.iloc[-1]), 4)})
    if flag == "fallback":
        out["note"] = f"Only {n} day{'s' if n != 1 else ''} of the same-method history so far; the 6m rank starts at {int(S['min_days'])}."
        return out
    lo, hi = float(s.min()), float(s.max())
    if not hi > lo:
        out["note"] = "No range over the window yet."
        return out
    rank = round((float(s.iloc[-1]) - lo) / (hi - lo) * 100, 1)
    out.update({"available": True, "rank": rank, "words": rank_words(rank, S), "low": round(lo, 4), "high": round(hi, 4),
                "percentile": round(float((s.iloc[:-1] < s.iloc[-1]).mean() * 100), 1) if n > 1 else None,
                "bands": f"Cheap (<{S['cheap_below']}) / Fair ({S['cheap_below']}\u2013{S['expensive_above']}) / Expensive (>{S['expensive_above']})"})
    if flag == "warming":
        out["note"] = f"Warming up: {n} of {int(S['rank_days'])} days. The rank is real but the ruler is still short."
    return out


def realized_vol(closes: pd.Series, days: int) -> float | None:
    c = pd.to_numeric(closes, errors="coerce").dropna()
    if len(c) < days + 1:
        return None
    r = np.log(c / c.shift(1)).dropna().iloc[-days:]
    return float(r.std() * np.sqrt(252))


def swings_gauge(iv30_now: float | None, closes: pd.Series | None, S: dict) -> dict:
    """The fallback read while the ruler is short: options' iv30 vs the stock's own 30-day real swings. Descriptive; the two bands are plain config numbers, not tuned."""
    if iv30_now is None or closes is None:
        return {"available": False}
    rv = realized_vol(closes, int(S["realized_days"]))
    if rv is None or rv <= 0:
        return {"available": False}
    ratio = float(iv30_now) / rv
    words = "Cheap" if ratio < S["swings_cheap_below"] else ("Expensive" if ratio > S["swings_expensive_above"] else "Fair")
    return {"available": True, "label": "Options vs real swings", "words": words, "iv": round(float(iv30_now), 4), "realized": round(rv, 4), "ratio": round(ratio, 2),
            "text": f"Options price {iv30_now * 100:.0f}% a year; the stock really swung {rv * 100:.0f}% over the last {int(S['realized_days'])} days."}


def gauge_for(d: pd.DataFrame, closes: pd.Series | None, S: dict) -> dict:
    """Everything the cards need about IV for one ticker, from its iv30 frame (date, iv30, source): the 6m ruler, and the swings fallback while the ruler is short."""
    ser = pd.Series(d["iv30"].values, index=pd.DatetimeIndex(d["date"]), dtype="float64") if len(d) else pd.Series(dtype=float)
    g = rank_gauge(ser, S)
    g["method"] = METHOD
    if g["flag"] != "full":
        g["swings"] = swings_gauge(float(ser.iloc[-1]) if len(ser) else None, closes, S)
    has_dh = len(d) > 0 and bool((d["source"] == "dolthub_options").any())
    j = d[d["source"] != "dolthub_options"] if len(d) else d
    g["joined"] = str(pd.Timestamp(j["date"].min()).date()) if has_dh and len(j) else None      # the first day that is not DoltHub end-of-day data: shown as a quiet "history joined" note
    return g


# ---------------------------------------------------------------- the daily pull and its health check
def pull_day(tickers: list[str], fetcher, S: dict, day, sleep=None, gap_seconds: float = 2.0) -> dict:
    """One pass over the tickers. fetcher(t) -> (spot, chain). Returns {t: ('ok', row) | ('blank', why) | ('failed', why)}. One failure never stops the pass."""
    import time as _t
    sleep = sleep or _t.sleep
    out, first = {}, True
    for t in tickers:
        if not first:
            sleep(gap_seconds)
        first = False
        try:
            spot, chain = fetcher(t)
            if chain is None or chain.empty:
                out[t] = ("failed", "no chain returned")
                continue
            c = chain.copy()
            c["dte"] = (pd.to_datetime(c["expiry"]) - pd.Timestamp(day)).dt.days
            r = iv30_one_day(c, spot, S)
            out[t] = ("ok", r) if r else ("blank", "no valid pair of expiries around 30 days")
        except Exception as e:                              # noqa: BLE001
            out[t] = ("failed", f"{type(e).__name__}: {str(e)[:160]}")
    return out


def pull_with_retries(tickers: list[str], fetcher, S: dict, day, sleep=None, gap_seconds: float = 2.0) -> dict:
    """First pass, then up to `retries` more passes over only the tickers that FAILED (a blank is a real answer, not retried), waiting retry_gap_seconds between passes."""
    import time as _t
    sleep = sleep or _t.sleep
    P = S.get("close_pull", S)
    res = pull_day(tickers, fetcher, S, day, sleep=sleep, gap_seconds=gap_seconds)
    tries = 1
    for _ in range(int(P["retries"])):
        todo = [t for t, v in res.items() if v[0] == "failed"]
        if not todo:
            break
        sleep(float(P["retry_gap_seconds"]))
        res.update(pull_day(todo, fetcher, S, day, sleep=sleep, gap_seconds=gap_seconds))
        tries += 1
    return {"results": res, "passes": tries}


def health(expected: list[str], results: dict, day, passes: int, flags: dict | None = None) -> dict:
    """The one health record: every expected ticker is either ok, blank (pulled but no valid pair) or missing (never got a chain). Anything not ok is listed by name."""
    ok = sorted(t for t in expected if results.get(t, ("failed",))[0] == "ok")
    blank = {t: results[t][1] for t in expected if t in results and results[t][0] == "blank"}
    missing = {t: (results[t][1] if t in results else "not attempted") for t in expected if t not in ok and t not in blank}
    return {"day": str(pd.Timestamp(day).date()), "expected": len(expected), "ok": len(ok), "blank": blank, "missing": missing, "passes": passes,
            "all_ok": not blank and not missing, "flags": flags or {}, "written_at": pd.Timestamp.now(tz="UTC").isoformat()}


def write_health(root: Path, h: dict, name: str = "iv30_health.json") -> Path:
    p = Path(root) / "reports" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(h, indent=1, default=str), encoding="utf-8")
    return p
