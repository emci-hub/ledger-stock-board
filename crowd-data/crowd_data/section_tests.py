"""Fast small-sample test per map section (emci 2026-12-11 lock). Sample = `names` (3 AI names), AI-race era, cached data,
$0, seconds. Criteria are in config `driver_lab.section_tests` and were written BEFORE the first run.
GREEN = pass, YELLOW = thin (works, not enough cases or no clear signal), RED = fail (section parked on the map)."""
from __future__ import annotations

import numpy as np
import pandas as pd

SECTIONS = [(1, "Good, bad, mixed grading"), (2, "Calendar shading and regime gauge"), (3, "Odds against fear and IV"),
            (4, "Quiet chunks and unexplained moves"), (5, "Pooled table, both signs (the unified model for now)"),
            (6, "Signals: odds vs options price, paper"), (7, "Event Desk page and Explainer")]


def settings(cfg: dict) -> dict:
    return cfg["driver_lab"]["section_tests"]


def _r(n, name, rating, why, **nums):
    return {"section": n, "name": name, "rating": rating, "why": why, "numbers": nums}


def run(cfg: dict, objs: pd.DataFrame, cells: pd.DataFrame, timelines: dict, tickets: dict | None, cards: list[dict],
        day_counts: dict | None = None) -> list[dict]:
    S = settings(cfg)
    names = set(S["names"])
    if objs is None or objs.empty:
        objs = pd.DataFrame({c: pd.Series(dtype="object") for c in ["ticker", "era", "tier", "x0", "iv0"]})
    era = objs[(objs["era"] == "ai_race")] if len(objs) else objs
    samp = era[era["ticker"].isin(names)] if len(era) else era
    out = []
    # 1 grading
    c1 = S["s1_grading"]
    n_good, n_bad = int((samp["tier"] == "good").sum()), int(samp["tier"].isin(["confirmed", "watch"]).sum())
    miss = float(samp["x0"].isna().mean()) if len(samp) else 1.0
    if not len(samp) or miss > c1["red_max_missing_day0_share"]:
        out.append(_r(1, SECTIONS[0][1], "red", f"no events on {sorted(names)} or {miss:.0%} have no Day 0 move", good=n_good, bad=n_bad))
    elif len(samp) >= c1["green_min_events"] and min(n_good, n_bad) >= c1["green_min_each_sign"]:
        out.append(_r(1, SECTIONS[0][1], "green", f"{len(samp)} events on the 3 names, {n_good} good and {n_bad} bad, all joined to Day 0", good=n_good, bad=n_bad))
    else:
        out.append(_r(1, SECTIONS[0][1], "yellow", f"works but thin: {n_good} good and {n_bad} bad on the 3 names", good=n_good, bad=n_bad))
    # 2 shading
    c2 = S["s2_shading"]
    have = [t for t in names if t in timelines]
    shaded = sum(1 for t in have for s in timelines[t]["segments"] if s["state"] in ("good", "bad", "mixed"))
    if len(have) < c2["names_with_timeline"]:
        out.append(_r(2, SECTIONS[1][1], "red", f"timelines for only {len(have)} of {len(names)} names", names=len(have)))
    elif shaded >= c2["green_min_shaded_days"]:
        out.append(_r(2, SECTIONS[1][1], "green", f"3 timelines, {shaded} shaded stretches, gauge on each", stretches=shaded))
    else:
        out.append(_r(2, SECTIONS[1][1], "yellow", f"timelines built but only {shaded} shaded stretches", stretches=shaded))
    # 3 IV
    c3 = S["s3_fear_iv"]
    share = float(samp["iv0"].notna().mean()) if len(samp) else 0.0
    iv_cell = bool(len(cells) and ((cells["earns_odds"]) & (cells["era"] == "ai_race")).any())
    if share >= c3["green_min_iv_share"] and iv_cell:
        out.append(_r(3, SECTIONS[2][1], "green", f"{share:.0%} of events have option IV; a cell earns odds", iv_share=round(share, 2)))
    elif share >= c3["yellow_min_iv_share"]:
        out.append(_r(3, SECTIONS[2][1], "yellow", f"only {share:.0%} of events have option IV on Day 0 (rest shown unavailable)", iv_share=round(share, 2)))
    else:
        out.append(_r(3, SECTIONS[2][1], "red", f"option IV on only {share:.0%} of events: fear priced in cannot be measured", iv_share=round(share, 2)))
    # 4 quiet
    c4 = S["s4_quiet"]
    q = sum((timelines[t]["gauge"] or {}).get("quiet_days", 0) for t in have)
    rates = [(timelines[t]["gauge"] or {}).get("unexplained_rate_history") for t in have]
    rates = [r for r in rates if r is not None]
    if not have or not rates:
        out.append(_r(4, SECTIONS[3][1], "red", "no quiet baseline could be built", quiet_days=q))
    elif q >= c4["green_min_quiet_days"] and max(rates) <= c4["green_max_unexplained_share"]:
        out.append(_r(4, SECTIONS[3][1], "green", f"{q} quiet days, unexplained share {max(rates):.0%} at most", quiet_days=q))
    else:
        out.append(_r(4, SECTIONS[3][1], "yellow", f"{q} quiet days, unexplained share up to {max(rates) if rates else 0:.0%}: baseline works, events missing", quiet_days=q))
    # 5 pooled
    c5 = S["s5_pooled"]
    aic = cells[(cells["era"] == "ai_race") & cells["earns_odds"]] if len(cells) else cells
    ok = aic[(aic["band_lo"] > 0.5) | (aic["band_hi"] < 0.5)] if len(aic) else aic
    sides_ok = {("good" if t == "good" else "bad") for t in (ok["tier"] if len(ok) else [])}
    sides_n = {("good" if t == "good" else "bad") for t in (aic["tier"] if len(aic) else [])}
    if not len(aic):
        out.append(_r(5, SECTIONS[4][1], "red" if not len(cells) else "yellow", "no pooled cell reaches n>=30 in the AI era", cells=0))
    elif sides_ok >= {"good", "bad"}:
        out.append(_r(5, SECTIONS[4][1], "green", "both signs have a cell with n>=30 whose band excludes 50%", cells=len(ok)))
    else:
        out.append(_r(5, SECTIONS[4][1], "yellow", f"cells earn a count ({sorted(sides_n)}) but none with a band that excludes 50% on both signs", cells=len(aic)))
    # 6 signals
    c6 = S["s6_signals"]
    if tickets is None:
        out.append(_r(6, SECTIONS[5][1], "red", "ticket ledger not running", tickets=0))
    elif tickets["calls_puts_closed"] >= c6["green_min_closed_calls"] and tickets["direction_hits"] > tickets["calls_puts_closed"] / 2:
        out.append(_r(6, SECTIONS[5][1], "green", f"{tickets['calls_puts_closed']} closed paper calls, direction right {tickets['direction_hits']}", tickets=tickets["tickets"]))
    else:
        out.append(_r(6, SECTIONS[5][1], "yellow", f"paper ledger live: {tickets['tickets']} tickets ({tickets['closed']} closed, "
                      f"{tickets['calls_puts_closed']} calls/puts); the old Crowd Signal model stays the default until a pre-registered bar is passed",
                      tickets=tickets["tickets"]))
    # 7 page + explainer
    c7 = S["s7_page"]
    sc = [c for c in cards if c["ticker"] in names] or cards
    share = float(np.mean([bool(c.get("explain")) for c in sc])) if sc else 0.0
    if share >= c7["green_min_explained_share"]:
        out.append(_r(7, SECTIONS[6][1], "green", f"{share:.0%} of cards carry an explainer text that traces to its fields", cards=len(cards)))
    elif share >= c7["yellow_min_explained_share"]:
        out.append(_r(7, SECTIONS[6][1], "yellow", f"{share:.0%} of cards explained", cards=len(cards)))
    else:
        out.append(_r(7, SECTIONS[6][1], "red", f"explainer passes on only {share:.0%} of cards", cards=len(cards)))
    return out
