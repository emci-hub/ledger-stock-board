"""Three $0 descriptive options gauges for /stock, plus the true IV Rank. Words and numbers from stored data only; no buy or sell advice, Direction stays 50/50.
1. 6m IV Rank on the one iv30 formula (crowd_data/iv30.py): (iv30 - low) / (high - low) over the last 130 sessions, Cheap / Fair / Expensive; warming up 60-129 days, options-vs-real-swings fallback under 60. IV Percentile is a different number and is kept separate.
2. Priced move vs past event moves: what options price for an ordinary day, next to this stock's typical |move| on past earnings, CPI and FOMC days.
3. Buy/sell gap warning from the stored bid/ask of the at-the-money contracts.
Plus tfsa_tag(): a plain TFSA label for any options structure we name. Missing input gives None, never a default number (rule 4)."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from . import event_timing as ET
from . import contract_ref as CR
from . import iv30 as IV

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


def iv_frame(root: Path, t: str, cfg: dict, day: pd.Timestamp) -> pd.DataFrame:
    """Daily iv30 rows up to `day` from the iv30 store; if the store has nothing for this stock yet, recomputed on the fly from the stored option files with the same formula."""
    d = IV.load(root, t)
    if d.empty:
        d = IV.history_from_store(root, t, cfg["iv30"])
    return d[d["date"] <= pd.Timestamp(day)]


def iv_history(root: Path, t: str, cfg: dict, day: pd.Timestamp, S: dict | None = None) -> pd.Series:
    d = iv_frame(root, t, cfg, day)
    return pd.Series(d["iv30"].values, index=pd.DatetimeIndex(d["date"]), dtype="float64")


def latest_chain(root: Path, t: str) -> pd.DataFrame | None:
    d = Path(root) / "store" / "options" / "yahoo_chain" / t
    fs = sorted(d.glob("*.parquet")) if d.exists() else []
    return pd.read_parquet(fs[-1]) if fs else None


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


def next_anchor(events: list[dict], today: pd.Timestamp) -> pd.Timestamp | None:
    """The next confirmed-day earnings date on the card's own events (the same words the Calendar calls "earnings": earn / results / quarter). A date marked approximate is not used:
    the contract expiry is picked a few weeks after the anchor, so a guessed date would pick a guessed expiry."""
    import re
    out = []
    for e in events or []:
        lab = str(e.get("label") or "").lower()
        if lab.startswith("news: ") or not re.search(r"earn|results|quarter", lab) or e.get("precision", "day") != "day" or not e.get("lands"):
            continue
        d = pd.Timestamp(e["lands"])
        if d >= pd.Timestamp(today):
            out.append(d)
    return min(out) if out else None


def build(root: Path, cfg: dict, t: str, day: pd.Timestamp, bars: pd.DataFrame | None, earn: pd.DataFrame | None, macro: dict, iv: dict | None, anchor: pd.Timestamp | None = None) -> dict:
    """Everything the /stock, Today and Calendar IV views need for one ticker. Each part says why it is missing instead of guessing."""
    S = settings(cfg)
    closes = None if bars is None or not len(bars) else bars.set_index("date")["close" if "close" in bars else "adj_close"]
    return {"iv_rank": IV.gauge_for(iv_frame(root, t, cfg, day), closes, cfg["iv30"]), "spread": spread_gauge((iv or {}).get("spread_pct"), S),
            "moves": move_gauge(bars, earn, macro, iv, S) if bars is not None and len(bars) else {"available": False},
            "contract_ref": CR.build(latest_chain(root, t), anchor, cfg["contract_ref"]),
            "tfsa": [{"structure": n, "tag": tfsa_tag(k)} for n, k in TFSA_LIST], "source": "Stored option chains and prices ($0). Descriptive history, not advice. Direction stays 50/50."}
