"""Timing Card for /stock (display only, direction-neutral). Every number is read from the stored study result and the stored chain/bars; nothing is
computed from a model and nothing is guessed. Badge = the LOWEST state among the frozen earnings entry-window claims (conservative). No call/put, no lean,
no grade, no size. Losing windows and 'No clear pattern yet' detail sit in the evidence drawer."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from . import timing_study as TS
from .clean_options import read_options

RANK = {"proven": 3, "early": 2, "too_few": 1, "no_edge": 0}
ICON = {"proven": "[###]", "early": "[##.]", "too_few": "[#..]", "no_edge": "[...]"}

HIGH_RV_RATIO = 0.5      # display note only: options price under half of recent realized movement


def iv_vs_realized(chain: TS.Chain, bars: pd.DataFrame, S: dict) -> dict:
    d = chain.last_date()
    if d is None:
        return {"available": False}
    g = chain.by_day[d]
    und = chain.und(d)
    g = g[(g["dte"] >= 20) & (g["dte"] <= 45) & g["iv"].notna() & (g["iv"] > 0)] if "dte" in g else g.iloc[0:0]
    if g.empty or pd.isna(und):
        return {"available": False, "chain_day": str(d.date())}
    E = g.iloc[(g["dte"] - 30).abs().argsort()]["expiry"].iloc[0]
    e = g[g["expiry"] == E]
    k = e.iloc[(e["strike"] - und).abs().argsort()]["strike"].iloc[0]
    iv = float(e[e["strike"] == k]["iv"].mean())
    r = np.log(bars["adj_close"]).diff().loc[:d].dropna().tail(20)      # the chain may be newer than the stored bars: realized vol uses the newest bars we have
    rv = float(r.std() * np.sqrt(252))
    return {"available": True, "chain_day": str(d.date()), "iv": round(iv, 3), "rv20": round(rv, 3), "ratio": round(iv / rv, 2) if rv > 0 else None, "expiry": str(pd.Timestamp(E).date())}


def state(bars: pd.DataFrame, vix: pd.Series, S: dict) -> dict:
    day = bars.index[-1]
    if not vix.empty:
        day = min(day, vix.index[-1])
    f = TS.stable_flag(bars, vix, day, S)
    word = "unknown (not enough history or fear-gauge data for this day)" if pd.isna(f) else ("Quiet week: range-bound and the fear gauge is calm" if f == 1 else "Not a quiet week")
    return {"as_of": str(pd.Timestamp(day).date()), "quiet": None if pd.isna(f) else bool(f), "words": word}


def past_anchors(trades: pd.DataFrame, t: str, last: int = 8) -> list[dict]:
    """Real earnings-day move per event (always shown) and the straddle price on the day before when a real two-sided quote exists (else None: said, not filled)."""
    if trades is None or trades.empty:
        return []
    e = trades[(trades["ticker"] == t) & (trades["anchor"] == "earnings")]
    mv = e.drop_duplicates("landing").set_index("landing")["move_pct"]
    mid = e[(e["k"] == 1) & (e["exit"] == "X2") & e["mid_over_und"].notna()].sort_values("ref", ascending=False).drop_duplicates("landing").set_index("landing")["mid_over_und"]
    return [{"day": str(pd.Timestamp(d).date()), "move_pct": round(float(m), 1), "straddle_pct": round(float(mid[d]) * 100, 1) if d in mid.index else None}
            for d, m in mv.sort_index().tail(last).items()]


def badge(res: dict) -> dict:
    cs = [c for c in res["claims"] if c["class"] == "earnings" and c["id"].startswith("P3_earnings_k") and c["id"].endswith("X2_vs_control")]
    if not cs:
        return {"state": "too_few", "label": "Too few cases, info only", "words": "No earnings entry-window result yet.", "icon": ICON["too_few"], "claims": []}
    worst = min(cs, key=lambda c: RANK[c["rating"]["state"]])["rating"]
    return {"state": worst["state"], "label": worst["label"], "words": worst["words"], "icon": ICON[worst["state"]], "why": worst["reasons"],
            "claims": [{"id": c["id"], "state": c["rating"]["label"], "n_2025": c["confirm"]["n"], "avg_2025": c["confirm"]["mean"], "lower_2025": c["confirm"]["lower"], "verdict": c["confirm"]["verdict"]} for c in cs]}


def drawer(res: dict, trades: pd.DataFrame) -> dict:
    """Both the relative number (vs buying 1 session before) and the absolute number (average result after costs) for every entry window, losing ones included."""
    by = {c["id"]: c for c in res["claims"]}
    rows = []
    for k in (14, 10, 5):
        rel, ab = by.get(f"P3_earnings_k{k}_X2_vs_control"), by.get(f"P3_earnings_k{k}_X1_abs")
        rows.append({"entry": f"{k} sessions before", "vs_1_session_before_avg_2025": rel and rel["confirm"]["mean"], "n": rel and rel["confirm"]["n"],
                     "sell_before_anchor_avg_2025": ab and ab["confirm"]["mean"], "n_sell_before": ab and ab["confirm"]["n"], "rating": rel and rel["rating"]["label"]})
    ctl = trades[(trades["anchor"] == "earnings") & (trades["k"] == 1) & (trades["ref"] == 10) & (trades["exit"] == "X2")] if trades is not None and not trades.empty else None
    c25 = None if ctl is None or ctl.empty else ctl[ctl["landing"].dt.year == 2025]["ret"].mean()
    return {"windows": rows, "control_1_session_before_avg_2025": None if c25 is None or pd.isna(c25) else round(float(c25), 2)}


def build(root: Path, cfg: dict, t: str, res: dict, trades: pd.DataFrame | None) -> dict:
    S = TS.settings(cfg)
    bars = TS.load_bars(root, t)
    chain = TS.Chain(read_options(Path(root) / "store", t, cfg, years=S["years"]))
    vix = TS.load_vix(Path(root))
    return {"ticker": t, "state": state(bars, vix, S), "iv_vs_realized": iv_vs_realized(chain, bars, S), "past_anchors": past_anchors(trades, t),
            "badge": badge(res), "drawer": drawer(res, trades), "freshness": {"as_of": res["as_of"], "newest_chain": res["last_chain"], "fresh": res["fresh"]}}


def render(card: dict) -> str:
    s, v, b = card["state"], card["iv_vs_realized"], card["badge"]
    L = [f"TIMING  {card['ticker']}   (as of {s['as_of']})", "-" * 64, f"STATE   {s['words']}"]
    if v.get("available"):
        L += ["OPTIONS vs REAL MOVES", f"   Options price {v['iv']:.0%} yearly movement (expiry {v['expiry']}, chain {v['chain_day']}); the stock actually ran {v['rv20']:.0%} over the last 20 sessions",
              f"   -> options cost {v['ratio']:.2f}x recent movement"]
        if v.get("ratio") is not None and v["ratio"] < HIGH_RV_RATIO:
            L.append("   NOTE: recent movement is unusually high versus what options price. The stored prices match a second source, so it is real, but a spike like this rarely repeats; read the gap with care.")
    else:
        L += ["OPTIONS vs REAL MOVES", "   unavailable (no usable chain today)"]
    L.append("PAST EARNINGS (real move vs the options' guess; guess = straddle price, an upper bound that includes ordinary days)")
    pa = card["past_anchors"]
    for a in pa:
        bar = "#" * max(1, int(round(a["move_pct"])))
        L.append(f"   {a['day']}  real {a['move_pct']:>5.1f}% {bar}   straddle " + (f"{a['straddle_pct']}%" if a["straddle_pct"] is not None else "no usable quote"))
    if pa:
        priced = [a for a in pa if a["straddle_pct"] is not None]
        beat = sum(1 for a in priced if a["move_pct"] > a["straddle_pct"])
        L.append(f"   beat the straddle price in {beat} of {len(priced)} priced events   n = {len(priced)} of {len(pa)}" + ("   SMALL SAMPLE (n < 30)" if len(pa) < 30 else ""))
    else:
        L.append("   none stored with a chain")
    L += ["EARNED EVIDENCE  " + f"{b['icon']} {b['label']}", f"   \"{b['words']}\"", "   why: " + "; ".join(b.get("why", [])[:4]), "   [evidence drawer below]"]
    d = card["drawer"]
    L += ["", "EVIDENCE DRAWER (tested claim: buying earlier vs 1 session before, same contract, ask in / bid out, fees in; 2025 = blind confirmatory)",
          f"   control (buy 1 session before, sell at the anchor close; the 10-sessions-before pairing): average {d['control_1_session_before_avg_2025']}% in 2025"]
    for w in d["windows"]:
        L.append(f"   {w['entry']}: vs control {w['vs_1_session_before_avg_2025']} (n {w['n']}) | sell before anchor, average {w['sell_before_anchor_avg_2025']} (n {w['n_sell_before']}) | {w['rating']}")
    return "\n".join(L)
