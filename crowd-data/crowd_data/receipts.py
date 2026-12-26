"""Past Results receipts (paper only, $0). Two engines, both counted from stored real data, never guessed, never graded Up or Down (Direction stays 50/50).
1. Stock move receipts (2024 on): for past calls (Big move likely / Quiet day likely from the stored guess log, Cheap / Mid / Expensive 6m IV Rank days, earnings / CPI / FOMC days):
   the expected move, the real stock move, hit or miss on SIZE. "Usual day" only uses sessions before the call.
2. Options contract receipts (live forward paper log): each pull day the reference Call and Put (two strikes, ~50 and ~30 day monthlies) are snapshotted at the ASK and graded at +1 / +5 / +10 sessions
   at the real BID from the same daily Yahoo pull. A quote that is not there is never invented: a late grade within the grace, else "missed".
"""
from __future__ import annotations

import json
from math import sqrt
from pathlib import Path

import numpy as np
import pandas as pd

from . import contract_ref as CR
from . import event_timing as ET
from . import iv30 as IV


def settings(cfg: dict) -> dict:
    return cfg["receipts"]


# ---------------------------------------------------------------- sessions
def sessions_after(day, n: int, holidays) -> pd.Timestamp:
    """The n-th NYSE session after `day` (weekdays minus the listed holidays)."""
    hol = {pd.Timestamp(h) for h in holidays}
    d, k = pd.Timestamp(day).normalize(), 0
    while k < n:
        d += pd.Timedelta(days=1)
        if d.weekday() < 5 and d not in hol:
            k += 1
    return d


def sessions_between(a, b, holidays) -> int:
    """How many sessions after `a` up to and including `b` (0 when b <= a)."""
    hol = {pd.Timestamp(h) for h in holidays}
    d, k, b = pd.Timestamp(a).normalize(), 0, pd.Timestamp(b).normalize()
    while d < b:
        d += pd.Timedelta(days=1)
        if d.weekday() < 5 and d not in hol:
            k += 1
    return k


def bucket_of(rank: float | None, R: dict) -> str | None:
    if rank is None or not np.isfinite(rank):
        return None
    B = R["iv_buckets"]
    return "cheap" if rank < B["cheap_below"] else ("expensive" if rank > B["expensive_above"] else "mid")


# ---------------------------------------------------------------- engine 1: stock move receipts
def _usual(d: pd.DataFrame, R: dict) -> pd.Series:
    """Mean |1-day move| over the usual_days sessions BEFORE each row, in %."""
    return d["r"].abs().rolling(int(R["usual_days"]), min_periods=int(R["usual_days"])).mean().shift(1) * 100


def _pct(x) -> float | None:
    return None if x is None or not np.isfinite(x) else round(float(x), 2)


def move_5(d: pd.DataFrame, i: int, n: int) -> float | None:
    if i + n >= len(d):
        return None
    return abs(float(d["c"].iloc[i + n] / d["c"].iloc[i] - 1)) * 100


def base_close(d: pd.DataFrame, i: int) -> float | None:
    """The close the % move is measured from, so the page can show dollars next to percent. None when unknown, never a guess."""
    if i < 0 or i >= len(d):
        return None
    x = d["c"].iloc[i]
    return round(float(x), 2) if np.isfinite(x) and x > 0 else None


def iv_rows(t: str, d: pd.DataFrame, iv: pd.DataFrame, S: dict, R: dict) -> list[dict]:
    """One reading every `move_sessions` sessions (so windows never overlap and n is not inflated). Rank at each day uses only that day and the 130 sessions before it."""
    n = int(R["move_sessions"])
    if iv is None or iv.empty:
        return []
    s = pd.Series(iv["iv30"].values, index=pd.DatetimeIndex(iv["date"]), dtype="float64").sort_index()
    lo = s.rolling(int(S["rank_days"]), min_periods=int(S["min_days"])).min()
    hi = s.rolling(int(S["rank_days"]), min_periods=int(S["min_days"])).max()
    rank = ((s - lo) / (hi - lo)).where(hi > lo) * 100
    pos = {pd.Timestamp(x): i for i, x in enumerate(d["date"])}
    out, last = [], -10**9
    for day, rk in rank.dropna().items():
        i = pos.get(pd.Timestamp(day))
        if i is None or day < pd.Timestamp(R["from"]) or i - last < n:
            continue
        act = move_5(d, i, n)
        if act is None:
            continue
        last = i
        b = bucket_of(float(rk), R)
        exp = float(s.loc[day]) * sqrt(n / 252.0) * 100        # the options' one-standard-deviation move over the same sessions
        hit = None if b == "mid" else bool(act >= exp) if b == "cheap" else bool(act < exp)
        lab = {"cheap": "Cheap IV (<%g)" % R["iv_buckets"]["cheap_below"], "mid": "Mid IV (%g\u2013%g)" % (R["iv_buckets"]["cheap_below"], R["iv_buckets"]["expensive_above"]),
               "expensive": "Expensive IV (>%g)" % R["iv_buckets"]["expensive_above"]}[b]
        out.append({"ticker": t, "date": str(pd.Timestamp(day).date()), "kind": "iv_" + b, "called": lab, "expected_pct": _pct(exp), "actual_pct": _pct(act), "hit": hit,
                    "horizon_days": n, "note": f"6m IV Rank {rk:.0f}; options priced {exp:.1f}% over {n} sessions"})
    return out


def day_rows(t: str, d: pd.DataFrame, dates: list[tuple[str, pd.Timestamp]], R: dict) -> list[dict]:
    """Earnings / CPI / FOMC days: a bigger-than-usual day. Expected = the 'big move' line (big_x usual days, usual measured before the day); hit = the real move reached it."""
    usual = _usual(d, R)
    pos = {pd.Timestamp(x): i for i, x in enumerate(d["date"])}
    lab = {"earnings": "Earnings", "cpi": "CPI day", "fomc": "FOMC day"}
    out = []
    for kind, day in dates:
        i = pos.get(pd.Timestamp(day))
        if i is None or day < pd.Timestamp(R["from"]) or not np.isfinite(usual.iloc[i]) or not np.isfinite(d["r"].iloc[i]):
            continue
        line, act = float(usual.iloc[i]) * float(R["big_x"]), abs(float(d["r"].iloc[i])) * 100
        out.append({"ticker": t, "date": str(pd.Timestamp(day).date()), "kind": kind, "called": lab[kind] + " \u2014 bigger than a usual day", "expected_pct": _pct(line), "actual_pct": _pct(act),
                    "hit": bool(act >= line), "horizon_days": 1, "base_close": base_close(d, i - 1), "note": f"usual day {usual.iloc[i]:.1f}%; line = {R['big_x']:g} usual days"})
    return out


def guess_rows(t: str, d: pd.DataFrame, g: pd.DataFrame, R: dict) -> list[dict]:
    """Big move likely / Quiet day likely from the stored guess log, only guesses graded by the log itself, made before the bell and not stale (the same filter as the Today record).
    Big call = the guess beat the stock's usual chance; hit = the log's own big flag. Expected = the guess's own big line in usual days."""
    if g is None or g.empty:
        return []
    usual = _usual(d, R)
    pos = {pd.Timestamp(x): i for i, x in enumerate(d["date"])}
    out = []
    for r in g.itertuples():
        if t != r.ticker or not np.isfinite(r.big) or not bool(r.before_bell) or bool(r.stale):
            continue
        i = pos.get(pd.Timestamp(r.feature_date))
        if i is None or not np.isfinite(r.p_boost) or not np.isfinite(r.p_base_rate):
            continue
        big_call = bool(r.p_boost > r.p_base_rate)
        thr = getattr(r, "thr", np.nan)
        n = int(R["move_sessions"])
        exp = float(thr) * float(usual.iloc[i]) if np.isfinite(thr) and np.isfinite(usual.iloc[i]) else None
        out.append({"ticker": t, "date": str(pd.Timestamp(r.feature_date).date()), "kind": "big" if big_call else "quiet", "called": "Big move likely" if big_call else "Quiet day likely",
                    "expected_pct": _pct(exp), "actual_pct": _pct(move_5(d, i, n)), "hit": bool(r.big) if big_call else (not bool(r.big)), "horizon_days": n, "base_close": base_close(d, i),
                    "note": f"chance {r.p_boost * 100:.0f}% vs usual {r.p_base_rate * 100:.0f}%"})
    return out


def move_rows(root: Path, cfg: dict, tickers: list[str], bars: dict, earn: dict, macro: dict, guesses: pd.DataFrame | None) -> list[dict]:
    R, S = settings(cfg), cfg["iv30"]
    out = []
    for t in tickers:
        b = bars.get(t)
        if b is None or len(b) < int(R["usual_days"]) + 10:
            continue
        d = ET._prep(b)
        ev = ET.events(b, earn.get(t))
        dates = [("earnings", pd.Timestamp(x["date"])) for x in ev["earn"]]
        dates += [("cpi", pd.Timestamp(x)) for x in macro.get("CPI", [])] + [("fomc", pd.Timestamp(x)) for x in macro.get("FOMC", [])]
        out += day_rows(t, d, dates, R)
        out += iv_rows(t, d, IV.load(root, t), S, R)
        out += guess_rows(t, d, guesses, R)
    return out


# ---------------------------------------------------------------- engine 2: options contract paper log
def log_path(root: Path, R: dict) -> Path:
    return Path(root) / R["log_file"]


def load_log(root: Path, R: dict) -> pd.DataFrame:
    p = log_path(root, R)
    return pd.read_parquet(p) if p.exists() else pd.DataFrame()


def save_log(root: Path, R: dict, df: pd.DataFrame) -> None:
    p = log_path(root, R)
    p.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(p, index=False)


def pick_horizon_expiry(expiries, day: pd.Timestamp, H: dict):
    mons = sorted(pd.Timestamp(e) for e in expiries if CR.is_monthly(pd.Timestamp(e)))
    c = [m for m in mons if int(H["min_dte"]) <= (m - day).days <= int(H["max_dte"])]
    return min(c, key=lambda m: abs((m - day).days - int(H["target_dte"]))) if c else None


def _good(v) -> bool:
    return v is not None and np.isfinite(v)


def snapshot(t: str, spot: float | None, chain: pd.DataFrame | None, day, rank: float | None, cfg: dict) -> tuple[list[dict], list[str]]:
    """The reference Call and Put at two strikes (delta ~0.50 and ~0.27) for each horizon's monthly expiry, entry = the ask. Returns (trades, skipped reasons). No usable quote = skipped, never filled."""
    R, C = settings(cfg), cfg["contract_ref"]
    day = pd.Timestamp(day).normalize()
    if chain is None or chain.empty or not _good(spot) or spot <= 0:
        return [], [f"{t}: no chain or no stock price"]
    ch = chain.copy()
    ch["expiry"] = pd.to_datetime(ch["expiry"])
    trades, skipped, used = [], [], set()
    for H in R["option_horizons"]:
        exp = pick_horizon_expiry(ch["expiry"].dropna().unique(), day, H)
        if exp is None or exp in used:
            if exp is None:
                skipped.append(f"{t} {H['key']}: no monthly expiry in the window")
            continue
        used.add(exp)
        dte = int((exp - day).days)
        e = ch[ch["expiry"] == exp]
        for typ in ("C", "P"):
            z = e[e["type"] == typ].copy()
            z["d"] = [CR.delta(typ, float(spot), float(k), float(i) if _good(i) else 0.0, dte, float(C["rate"])) for k, i in zip(z["strike"], z["iv"])]
            z = z.dropna(subset=["d"])
            for key, tgt in (("near", float(C["delta_near"])), ("further", float(C["delta_far"]))):
                if z.empty:
                    skipped.append(f"{t} {H['key']} {typ} {key}: no usable IV")
                    continue
                row = z.iloc[(z["d"].abs() - tgt).abs().argsort().iloc[0]]
                bid, ask = row["bid"], row["ask"]
                if not (_good(bid) and _good(ask) and ask > 0 and bid >= 0 and ask >= bid):
                    skipped.append(f"{t} {H['key']} {typ} {key}: no real quote")
                    continue
                trades.append({"id": f"{t}|{day.date()}|{H['key']}|{typ}|{key}", "ticker": t, "entry_date": str(day.date()), "horizon": H["key"], "type": typ, "strike_key": key,
                               "strike": float(row["strike"]), "expiry": str(exp.date()), "dte": dte, "spot": round(float(spot), 2), "entry_ask": round(float(ask), 2), "entry_bid": round(float(bid), 2),
                               "iv_rank": None if rank is None else round(float(rank), 1), "bucket": bucket_of(rank, R), "grades": {}})
    return trades, skipped


def grade_trade(tr: dict, chain: pd.DataFrame | None, day, cfg: dict) -> bool:
    """Fill any due grades on one trade from today's chain. Returns True when something changed. A grade, once set (graded or missed), is never touched again."""
    R = settings(cfg)
    day = pd.Timestamp(day).normalize()
    changed = False
    for n in R["grade_after_sessions"]:
        if str(n) in tr["grades"]:
            continue
        due = sessions_after(tr["entry_date"], int(n), R["market_holidays"])
        if day < due:
            continue
        late = sessions_between(due, day, R["market_holidays"])
        quote = None
        if chain is not None and not chain.empty and day <= pd.Timestamp(tr["expiry"]):
            c = chain[(pd.to_datetime(chain["expiry"]) == pd.Timestamp(tr["expiry"])) & (chain["type"] == tr["type"]) & ((chain["strike"] - tr["strike"]).abs() < 1e-6)]
            if len(c) and _good(c["bid"].iloc[0]):
                quote = float(c["bid"].iloc[0])
        if quote is not None:
            tr["grades"][str(n)] = {"status": "graded", "date": str(day.date()), "bid": round(quote, 2), "ret_pct": round((quote / tr["entry_ask"] - 1) * 100, 1), "late_sessions": late}
            changed = True
        elif late > int(R["grade_grace_sessions"]) or day > pd.Timestamp(tr["expiry"]):
            tr["grades"][str(n)] = {"status": "missed", "date": str(day.date()), "note": "no real bid quote on or near the due day"}
            changed = True
    return changed


def to_frame(trades: list[dict]) -> pd.DataFrame:
    return pd.DataFrame([{**{k: v for k, v in t.items() if k != "grades"}, "grades_json": json.dumps(t["grades"]), "dirty": bool(t.get("dirty", True))} for t in trades])


def from_frame(df: pd.DataFrame) -> list[dict]:
    out = []
    for r in df.to_dict("records"):
        r["grades"] = json.loads(r.pop("grades_json") or "{}")
        for k in ("iv_rank", "entry_bid", "spot"):
            if r.get(k) is not None and not np.isfinite(r[k]):
                r[k] = None
        if r.get("bucket") is None or r["bucket"] != r["bucket"]:
            r["bucket"] = None
        out.append(r)
    return out


def after_pull(root: Path, cfg: dict, pulled: dict, day, ranks: dict) -> dict:
    """pulled = {ticker: (spot, chain)} from today's daily Yahoo pull. Grades every open trade for those tickers, then snapshots today's reference contracts (once per id).
    Rows touched are marked dirty until the site has them."""
    R = settings(cfg)
    trades = from_frame(load_log(root, R)) if len(load_log(root, R)) else []
    have = {t["id"] for t in trades}
    graded = added = 0
    for tr in trades:
        if tr["ticker"] in pulled and grade_trade(tr, pulled[tr["ticker"]][1], day, cfg):
            tr["dirty"] = True
            graded += 1
    skipped = []
    for t, (spot, chain) in pulled.items():
        new, sk = snapshot(t, spot, chain, day, ranks.get(t), cfg)
        skipped += sk
        for x in new:
            if x["id"] not in have:
                x["dirty"] = True
                trades.append(x)
                have.add(x["id"])
                added += 1
    if trades:
        save_log(root, R, to_frame(trades))
    return {"added": added, "graded": graded, "skipped": skipped, "total": len(trades)}


def dirty_trades(root: Path, cfg: dict, everything: bool = False) -> list[dict]:
    df = load_log(root, settings(cfg))
    return [t for t in from_frame(df) if everything or t.get("dirty")] if len(df) else []


def mark_clean(root: Path, cfg: dict, ids: set) -> None:
    R = settings(cfg)
    df = load_log(root, R)
    if df.empty:
        return
    df.loc[df["id"].isin(ids), "dirty"] = False
    save_log(root, R, df)


# ---------------------------------------------------------------- push
def push(cfg: dict, moves: list[dict], trades: list[dict], post=None) -> tuple[bool, str]:
    """POST in chunks to /api/receipts/sync (bearer from the environment, never stored). Returns (all ok, message)."""
    import os
    P, R = cfg["signals"]["push"], settings(cfg)
    token = os.environ.get(P["token_env"], "")
    if not token:
        return False, f"{P['token_env']} is not set."
    if post is None:
        import requests
        post = requests.post
    size = int(R["push_chunk"])
    chunks = [{"moves": moves[i:i + size], "trades": []} for i in range(0, len(moves), size)] + [{"moves": [], "trades": trades[i:i + size]} for i in range(0, len(trades), size)]
    for c in chunks or [{"moves": [], "trades": []}]:
        r = post(P["site"].rstrip("/") + "/api/receipts/sync", json={"schema": "ledger-receipts/1", **c}, timeout=P["timeout_seconds"], headers={"Authorization": f"Bearer {token}"})
        if r.status_code != 201:
            return False, f"{r.status_code} {r.text[:200]}"
    return True, f"{len(moves)} move rows, {len(trades)} option rows"
