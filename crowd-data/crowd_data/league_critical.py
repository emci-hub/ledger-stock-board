"""Critical-dates board (emci 2026-12-15): per stock the next critical date, days away, good / bad / wait stamp, both doors % and expected move each way, stacked-anchor
warning when dates cluster, and ONE combined calendar sorted by date across the watch list. Display only: it never picks a door and never states a trade.
Sources: Finnhub earnings calendar (stored, free), the seeded manual CSV (labelled manual with source + date added), market-wide dates stay on the macro calendar.
Hearings, court dates, lock-ups and conferences have no free structured source stored yet, so they come from the manual CSV until one does."""
from __future__ import annotations

import copy
from pathlib import Path

import pandas as pd

from . import league_calendar as LC
from . import league_timeline as TL


def settings(cfg: dict) -> dict:
    return cfg["league"]["anchor"]["timeline"]["critical"]


def _door(d: dict | None) -> dict | None:
    return None if not d else {"p": d.get("p"), "move": d.get("move"), "n": d.get("n")}


def summarise(e: dict, today: pd.Timestamp) -> dict:
    lands = pd.Timestamp(e["lands"])
    end = pd.Timestamp(e["date_end"]) if e.get("date_end") else None
    days = int((lands - today).days)
    if end is not None and lands <= today <= end:
        days = 0
    src = str(e.get("source", ""))
    return {"ticker": e["ticker"], "lands": e["lands"], "date": e["date"], "date_end": e.get("date_end"), "when_text": e.get("when_text") or e["date"], "approx": e.get("precision", "day") != "day",
            "days_away": days, "label": e["label"], "kind": e["kind"], "state": e["state"], "timing": e.get("timing"),
            "good": _door(e.get("good")), "bad": _door(e.get("bad")), "thin": bool(e.get("doors", {}).get("thin", True)) if e["kind"] == "binary" else None,
            "implied_pct": (e.get("implied") or {}).get("pct"), "implied_to": (e.get("implied") or {}).get("expiry"), "implied_asof": (e.get("implied") or {}).get("asof"), "source": src, "manual": "manual" in src, "note": e.get("note", "")}


def clusters(items: list[dict], cfg: dict) -> list[dict]:
    """Sliding window: cluster_min or more dated (day-precision) items inside cluster_days = a stacked-anchor warning (display only, no direction)."""
    C = settings(cfg)
    day = sorted([i for i in items if not i["approx"]], key=lambda i: i["lands"])
    out, last_end = [], None
    for k, a in enumerate(day):
        a0 = pd.Timestamp(a["lands"])
        grp = [b for b in day[k:] if (pd.Timestamp(b["lands"]) - a0).days < int(C["cluster_days"])]
        if len(grp) >= int(C["cluster_min"]) and (last_end is None or a0 > last_end):
            last_end = pd.Timestamp(grp[-1]["lands"])
            out.append({"from": a["lands"], "to": grp[-1]["lands"], "items": len(grp), "labels": [g["label"] for g in grp],
                        "text": f"{len(grp)} dated items from {a['lands']} to {grp[-1]['lands']}: stacked anchors, expect a bigger-than-usual stretch (size flag only, no direction)."})
    return out


def board(tl: dict, cfg: dict, today: pd.Timestamp, pillars: list[str]) -> dict:
    C = settings(cfg)
    watch = list(dict.fromkeys(list(C["watch"]) + list(pillars)))
    by, allrows = {}, []
    for t, x in (tl.get("by_ticker") or {}).items():
        its = []
        for e in x["events"]:
            if e["kind"] == "linked":
                continue
            s = summarise(e, today)
            end = pd.Timestamp(s["date_end"]) if s["date_end"] else pd.Timestamp(s["lands"])
            if end < today or (pd.Timestamp(s["lands"]) - today).days > int(C["show_days"]):
                continue
            its.append(s)
        if not its:
            continue
        its.sort(key=lambda s: (s["lands"], s["label"]))
        cl = clusters(its, cfg)
        by[t] = {"next": next((i for i in its if i["days_away"] >= 0), its[0]), "items": its, "clusters": cl}
        if t in watch or any(not i["manual"] for i in its):
            allrows += its
    allrows.sort(key=lambda s: (s["lands"], s["ticker"], s["label"]))
    return {"today": str(today.date()), "watch": watch, "by_ticker": by, "all": allrows,
            "rules": ["Dates with 'manual' are typed from desk notes: source and date added are shown, nothing is verified. Earnings dates marked from the Finnhub calendar are stored facts.",
                      "Each date is a state, never a call: good, bad or wait. Both doors always show with their counted chance and expected move; 'too few' means the history is thin and no percentage is stated.",
                      "Approximate dates ('late Feb', 'March', a period) are shown as the user wrote them and never get a day-count door or an implied move."]}


def build(root: Path, cfg: dict, now: pd.Timestamp, bars: dict, wts: pd.DataFrame, pillars: list[str], keep: set[str], tags_all: pd.DataFrame, read_options, today: pd.Timestamp) -> dict:
    """Its own timeline pass over the full forward window so the morning read's two-day timeline is untouched."""
    c = copy.deepcopy(cfg)
    c["league"]["anchor"]["timeline"]["show_names"] = 10 ** 6
    c["league"]["anchor"]["timeline"]["linked_events"] = {"enabled": False}
    cal = LC.upcoming(root, c, keep, today, days=int(c["league"]["anchor"]["calendar"]["days_ahead"]))
    empty = pd.DataFrame(columns=["ticker", "day0", "type", "sign", "timing", "headline"])
    tl = TL.build_timeline(root, c, now, bars, wts, pillars, cal, tags_all, empty, read_options, seeded_dates=True)
    return board(tl, c, today, pillars)
