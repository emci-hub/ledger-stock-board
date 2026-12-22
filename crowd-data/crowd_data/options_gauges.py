"""Three $0 descriptive options gauges for /stock, plus the true IV Rank. Words and numbers from stored data only; no buy or sell advice, Direction stays 50/50.
1. IV Rank: (IV - 52-week low) / (52-week high - low), shown as Cheap / Middle / Expensive. IV Percentile (share of past days with lower IV) is a different number and is kept separate.
2. Priced move vs past event moves: what options price for an ordinary day, next to this stock's typical |move| on past earnings, CPI and FOMC days.
3. Buy/sell gap warning from the stored bid/ask of the at-the-money contracts.
Plus tfsa_tag(): a plain TFSA label for any options structure we name. Missing input gives None, never a default number (rule 4)."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from . import event_timing as ET
from .core.personality import iv_percentile_pct, iv_rank_pct
from .features import atm_iv_series

SOURCES = ("yahoo_chain", "dolthub")        # same priority order as options_schema_source_priority: the first source that has a day wins that day
COLS = ["date", "expiry", "strike", "type", "iv", "underlying_close", "dte"]
TFSA = {                                     # structure -> plain label (emci 2026-12-22); anything not listed is "unknown", never a guess
    "long_call": "TFSA OK: long call/put", "long_put": "TFSA OK: long call/put",
    "covered_call": "Needs 100 shares", "cash_secured_put": "Needs cash for 100 shares",
    "iron_condor": "Not allowed in TFSA", "naked_call": "Not allowed in TFSA", "naked_put": "Not allowed in TFSA", "short_straddle": "Not allowed in TFSA", "short_strangle": "Not allowed in TFSA",
}
TFSA_LIST = [("Long call or put", "long_call"), ("Covered call", "covered_call"), ("Cash-secured put", "cash_secured_put"), ("Iron condor", "iron_condor"), ("Naked short call or put", "naked_put")]
UNKNOWN_TFSA = "TFSA status unknown, check with your broker"


def tfsa_tag(structure: str | None) -> str:
    return TFSA.get(str(structure or "").strip().lower().replace(" ", "_").replace("-", "_"), UNKNOWN_TFSA)


def settings(cfg: dict) -> dict:
    return cfg["options_gauges"]


def rank_words(rank: float | None, S: dict) -> str | None:
    if rank is None:
        return None
    return "Cheap" if rank < S["cheap_below"] else ("Expensive" if rank > S["expensive_above"] else "Middle")


def iv_history(root: Path, t: str, cfg: dict, day: pd.Timestamp, S: dict) -> pd.Series:
    """Daily ~30-day at-the-money IV from the stored chains over the look-back, one value per day (the first source in SOURCES that has the day)."""
    start = pd.Timestamp(day) - pd.Timedelta(days=int(S["window_days"] * 365 / 252) + 7)
    out: dict = {}
    for src in SOURCES:
        d = Path(root) / "store" / "options" / src / t
        for f in sorted(d.glob("*.parquet")) if d.exists() else []:
            if int(f.stem) < start.year:
                continue
            df = pd.read_parquet(f, columns=COLS)
            df["date"] = pd.to_datetime(df["date"])
            df = df[(df["date"] >= start) & (df["date"] <= day)]
            if df.empty:
                continue
            und = df.groupby("date")["underlying_close"].first()
            ser = atm_iv_series(dict(tuple(df.groupby("date"))), lambda x: und.get(x), cfg["features"]["vol_set"]["target_dte"])
            for k, v in ser.dropna().items():
                out.setdefault(k, v)
    return pd.Series(out, dtype="float64").sort_index()


def iv_gauge(series: pd.Series, S: dict) -> dict:
    """True IV Rank and IV Percentile for the latest stored day, with the days counted. Not enough history = no number."""
    s = series.dropna()
    s = s.iloc[-int(S["window_days"]):]
    if len(s) < int(S["min_days"]):
        return {"available": False, "n_days": int(len(s)), "note": f"Only {len(s)} days of stored option prices so far; needs {int(S['min_days'])} before the past-year gauge shows."}
    today = float(s.iloc[-1])
    rank = iv_rank_pct(s, today)
    return {"available": rank is not None, "asof": str(pd.Timestamp(s.index[-1]).date()), "rank": rank, "percentile": iv_percentile_pct(s.iloc[:-1], today), "words": rank_words(rank, S),
            "low": round(float(s.min()), 4), "high": round(float(s.max()), 4), "iv": round(today, 4), "n_days": int(len(s)),
            "label": "Options price vs past year", "bands": f"Cheap (<{S['cheap_below']}) / Middle ({S['cheap_below']}\u2013{S['expensive_above']}) / Expensive (>{S['expensive_above']})"}


def spread_gauge(spread_pct: float | None, S: dict) -> dict:
    if spread_pct is None or not np.isfinite(spread_pct):
        return {"available": False}
    wide = bool(spread_pct > float(S["wide_spread_pct"]))
    return {"available": True, "spread_pct": round(float(spread_pct), 1), "wide": wide,
            "warning": f"Wide buy/sell gap: the gap is about {spread_pct:.0f}% of the option's price, so getting in and out costs a lot." if wide else None}


def macro_dates(path: Path) -> dict[str, list[pd.Timestamp]]:
    """CPI and FOMC decision days from the published calendar, kept apart (never pooled)."""
    if not Path(path).exists():
        return {"CPI": [], "FOMC": []}
    m = pd.read_csv(path, comment="#", parse_dates=["date"])
    return {k: sorted(m.loc[m["event"] == k, "date"]) for k in ("CPI", "FOMC")}


def _abs_stat(vals: list[float]) -> dict:
    v = [abs(x) * 100 for x in vals if x is not None and np.isfinite(x)]
    if len(v) < ET.MIN_N:
        return {"n": len(v), "too_few": True}
    return {"n": len(v), "typical_pct": round(float(np.median(v)), 1), "small": len(v) < ET.SMALL_N}


def move_gauge(bars: pd.DataFrame, earn: pd.DataFrame | None, macro: dict, iv: dict | None, S: dict) -> dict:
    """The options-priced ordinary day (IV / sqrt 252) next to the stock's typical |close-to-close move| on past earnings, CPI and FOMC days (2024 on).
    The priced move is a ~30-day reading with no event bump, so it is the ordinary-day yardstick, not a forecast for the event."""
    d = ET._prep(bars)
    d = d[d["date"] >= pd.Timestamp(S["event_from"])]
    r = d.set_index("date")["r"]
    ev = ET.events(bars, earn)
    out = {"implied_1d_pct": None, "implied_asof": None, "earnings": _abs_stat([x["move"] for x in ev["earn"]]),
           "cpi": _abs_stat([r.get(x) for x in macro.get("CPI", []) if x in r.index]), "fomc": _abs_stat([r.get(x) for x in macro.get("FOMC", []) if x in r.index])}
    if iv and iv.get("atm_iv"):
        out["implied_1d_pct"] = round(float(iv["atm_iv"]) / np.sqrt(252) * 100, 1)
        out["implied_asof"] = iv.get("asof")
    out["available"] = out["implied_1d_pct"] is not None or any(not out[k].get("too_few") for k in ("earnings", "cpi", "fomc"))
    return out


def build(root: Path, cfg: dict, t: str, day: pd.Timestamp, bars: pd.DataFrame | None, earn: pd.DataFrame | None, macro: dict, iv: dict | None) -> dict:
    """Everything the /stock gauges need for one ticker. Each part says why it is missing instead of guessing."""
    S = settings(cfg)
    hist = iv_history(root, t, cfg, day, S)
    return {"iv_rank": iv_gauge(hist, S), "spread": spread_gauge((iv or {}).get("spread_pct"), S),
            "moves": move_gauge(bars, earn, macro, iv, S) if bars is not None and len(bars) else {"available": False},
            "tfsa": [{"structure": n, "tag": tfsa_tag(k)} for n, k in TFSA_LIST], "source": "Stored option chains and prices ($0). Descriptive history, not advice. Direction stays 50/50."}
