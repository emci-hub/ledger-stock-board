"""Event timeline + two-door scenarios + stacked range (ANCHOR-PREREG Amendment 7). Counted from stored data, $0, no AI. NEVER picks a door.
Every number carries its case count; thin history is said, not hidden."""
from __future__ import annotations

import itertools
from pathlib import Path

import numpy as np
import pandas as pd

from . import league_anchor as LA


def settings(cfg: dict) -> dict:
    return cfg["league"]["anchor"]["timeline"]


def _ex(b: pd.DataFrame, spy: pd.DataFrame, a: str, c: str, i0: int, i1: int) -> float:
    try:
        return float((b[c].iloc[i1] / b[a].iloc[i0] - 1) - (spy[c].reindex(b.index).iloc[i1] / spy[a].reindex(b.index).iloc[i0] - 1)) * 100
    except Exception:
        return np.nan


def post_move(b: pd.DataFrame, spy: pd.DataFrame, day0, timing: str) -> float:
    """Market-adjusted % move measured only after the headline is public: before/after bell = day-0 open-to-close, intraday/unknown = next close-to-close."""
    if pd.Timestamp(day0) not in b.index:
        return np.nan
    i = b.index.get_loc(pd.Timestamp(day0))
    if timing in ("before bell", "after bell"):
        return _ex(b, spy, "open", "close", i, i)
    return _ex(b, spy, "close", "close", i, i + 1) if i + 1 < len(b) else np.nan


def close_loc(b: pd.DataFrame, day0) -> float:
    if pd.Timestamp(day0) not in b.index:
        return np.nan
    x = b.loc[pd.Timestamp(day0)]
    r = x["high"] - x["low"]
    return float((x["close"] - x["low"]) / r) if r > 0 else np.nan


def base_rates(bars: dict, cfg: dict, since: pd.Timestamp) -> dict:
    """Share of ALL ticker-days that close in the bottom / top third of their range (context for every close-location chance)."""
    lo = hi = n = 0
    for t, b in bars.items():
        if t == "SPY":
            continue
        r = (b["high"] - b["low"]).where(lambda s: s > 0)
        loc = ((b["close"] - b["low"]) / r)[b.index >= since].dropna()
        lo += int((loc < 1 / 3).sum())
        hi += int((loc > 2 / 3).sum())
        n += len(loc)
    return {"bottom_third": round(lo / n, 3) if n else None, "top_third": round(hi / n, 3) if n else None, "n_days": n}


def type_stats(tags: pd.DataFrame, bars: dict, cfg: dict) -> dict:
    """Per headline type, from stored tags (one row per ticker-day-type): n, after-publication move, close-location chances, doors for binary types."""
    T = settings(cfg)
    spy = bars.get("SPY")
    rows = []
    for r in tags.itertuples():
        b = bars.get(r.ticker)
        if b is None or spy is None:
            continue
        rows.append({"type": r.type, "sign": r.sign, "post": post_move(b, spy, r.day0, r.timing), "loc": close_loc(b, r.day0)})
    d = pd.DataFrame(rows)
    out = {}
    if d.empty:
        return out
    for k, g in d.groupby("type"):
        p = g["post"].dropna()
        loc = g["loc"].dropna()
        up, dn = p[p > 0], p[p < 0]
        out[k] = {"n": int(len(p)), "thin": len(p) < int(T["min_n"]), "mean": round(float(p.mean()), 2) if len(p) else None, "median": round(float(p.median()), 2) if len(p) else None,
                  "p25": round(float(p.quantile(.25)), 2) if len(p) else None, "p75": round(float(p.quantile(.75)), 2) if len(p) else None,
                  "p_down": round(float((p < 0).mean()), 3) if len(p) else None, "n_loc": int(len(loc)),
                  "p_bottom": round(float((loc < 1 / 3).mean()), 3) if len(loc) else None, "p_top": round(float((loc > 2 / 3).mean()), 3) if len(loc) else None,
                  "door_good": {"move": round(float(up.mean()), 2) if len(up) else None, "p": round(len(up) / len(p), 3) if len(p) else None, "n": int(len(up))},
                  "door_bad": {"move": round(float(dn.mean()), 2) if len(dn) else None, "p": round(len(dn) / len(p), 3) if len(p) else None, "n": int(len(dn))}}
    return out


def earnings_days(root: Path, ticker: str, bars: dict, lookback: int) -> pd.DataFrame:
    """The stock's own earnings landing days (bmo = same session, amc = next) with the market-adjusted day move in %."""
    p = root / "store" / "earnings" / f"{ticker}.parquet"
    b, spy = bars.get(ticker), bars.get("SPY")
    if not p.exists() or b is None or spy is None:
        return pd.DataFrame(columns=["landing", "move", "loc"])
    e = pd.read_parquet(p)
    rows = []
    for r in e.itertuples():
        w = str(getattr(r, "when", "") or "").lower()
        t = "bmo" if any(s in w for s in ("before", "bmo", "pre")) else "amc" if any(s in w for s in ("after", "amc", "post")) else None
        if t is None:
            continue
        i = b.index.searchsorted(pd.Timestamp(r.report_date))
        i = i + (1 if t == "amc" else 0)
        if i >= len(b) or i == 0:
            continue
        rows.append({"landing": b.index[i], "move": _ex(b, spy, "close", "close", i - 1, i), "loc": close_loc(b, b.index[i])})
    return pd.DataFrame(rows).sort_values("landing").tail(lookback).reset_index(drop=True) if rows else pd.DataFrame(columns=["landing", "move", "loc"])


def doors(moves: pd.Series, min_n: int) -> dict:
    m = moves.dropna()
    up, dn = m[m > 0], m[m < 0]
    if len(m) < min_n:
        return {"n": int(len(m)), "thin": True}
    return {"n": int(len(m)), "thin": False, "good": {"move": round(float(up.mean()), 2) if len(up) else None, "p": round(len(up) / len(m), 3), "n": int(len(up))},
            "bad": {"move": round(float(dn.mean()), 2) if len(dn) else None, "p": round(len(dn) / len(m), 3), "n": int(len(dn))}, "abs_mean": round(float(m.abs().mean()), 2)}


def shrink_doors(dd: dict, cfg: dict) -> dict:
    """Dial `timeline.door_shrink`: stated door chance = 0.5 + k * (counted share - 0.5). Move sizes stay as counted. Raw share kept as p_raw."""
    sh = settings(cfg)["door_shrink"]
    if not sh.get("apply") or not dd or dd.get("thin") or not dd.get("good") or not dd.get("bad"):
        return dd
    k = float(sh["k"])
    pg = 0.5 + k * (float(dd["good"]["p"]) - 0.5)
    out = dict(dd)
    out["good"] = {**dd["good"], "p_raw": dd["good"]["p"], "p": round(pg, 3)}
    out["bad"] = {**dd["bad"], "p_raw": dd["bad"]["p"], "p": round(1 - pg, 3)}
    out["shrink_k"] = k
    return out


def implied_move(root: Path, cfg: dict, ticker: str, event_day: pd.Timestamp, read_options, asof: pd.Timestamp | None = None) -> dict | None:
    """Nearest expiry on or after the event, ATM straddle mid / spot, from the newest stored quote date. Includes non-event days; as-of date shown."""
    try:
        o = read_options(root / "store", ticker, cfg, years=[event_day.year, event_day.year - 1])
    except Exception:
        return None
    if o is None or o.empty:
        return None
    if asof is not None:
        o = o[pd.to_datetime(o["date"]) <= asof]                 # data freeze: no quote dated after the as-of day can be read
        if o.empty:
            return None
    last = pd.to_datetime(o["date"]).max()
    d = o[pd.to_datetime(o["date"]) == last]
    exp = sorted(e for e in pd.to_datetime(d["expiry"]).unique() if pd.Timestamp(e) >= event_day)
    if not exp:
        return None
    d = d[pd.to_datetime(d["expiry"]) == exp[0]]
    u = pd.to_numeric(d["underlying_close"], errors="coerce").dropna()
    if u.empty:
        return None
    spot = float(u.median())
    k = d.iloc[(d["strike"] - spot).abs().argsort()[:1]]["strike"].iloc[0]
    q = d[d["strike"] == k]
    mid = lambda t: float(((q[q["type"] == t]["bid"] + q[q["type"] == t]["ask"]) / 2).iloc[0]) if (q["type"] == t).any() else np.nan
    c, p = mid("C"), mid("P")
    if not np.isfinite(c + p):
        return None
    return {"pct": round((c + p) / spot * 100, 2), "expiry": str(pd.Timestamp(exp[0]).date()), "asof": str(last.date()), "note": "straddle to expiry; includes non-event days"}


def dedupe_events(evs: list[dict]) -> list[dict]:
    """One row per (ticker, story, landing session): the same earnings date from the calendar and a manual list, or the same story from two headlines, count ONCE in the stack.
    Same ticker, same landing day and same kind, then: both are earnings; or the wording matches (league_proof.same_story: manual vs headline share a specific name,
    two headlines are near-identical). Sources are merged and the count kept; nothing is dropped silently."""
    from .league_proof import same_story
    out: list[dict] = []
    for e in evs:
        a = {"ticker": e["ticker"], "landing": e["lands"], "text": e["label"], "real_time": str(e["label"]).startswith("headline")}
        for o in out:
            b = {"ticker": o["ticker"], "landing": o["lands"], "text": o["label"], "real_time": str(o["label"]).startswith("headline")}
            both_earn = "earnings" in str(e["label"]).lower() and "earnings" in str(o["label"]).lower() and "headline" not in str(e["label"]).lower() and "headline" not in str(o["label"]).lower()
            if "pillar event" in str(e["label"]) or "pillar event" in str(o["label"]) or e["kind"] == "linked" or o["kind"] == "linked":
                continue                                                  # another company's event on this timeline is a different story, never merged
            if o["kind"] == e["kind"] and (both_earn and o["lands"] == e["lands"] and o["ticker"] == e["ticker"] or same_story(b, a)):
                o["source"] = o["source"] if e["source"] in o["source"] else f"{o['source']}; {e['source']}"
                o["merged"] = o.get("merged", 1) + 1
                break
        else:
            out.append(e)
    return out


def stack_range(events: list[dict], cfg: dict) -> dict | None:
    """Combine the events landing in the window. Signed events are one fixed outcome (their type average); binary events have two doors. Door combinations are enumerated
    (independent, stated). Same-direction components are sub-additive: largest + stack_factor x rest. Opposite signs add and cancel."""
    T = settings(cfg)
    fixed, binary = [], []
    for e in events:
        if e.get("kind") == "signed" and e.get("move") is not None:
            fixed.append(e["move"])
        elif e.get("kind") == "binary" and e.get("good") and e.get("bad") and e["good"].get("move") is not None and e["bad"].get("move") is not None:
            binary.append(e)
    binary = sorted(binary, key=lambda e: -(abs(e["good"]["move"]) + abs(e["bad"]["move"])))[:int(T["max_binary_in_stack"])]
    if not fixed and not binary:
        return None
    f = float(T["stack_factor"])

    def combine(moves):
        pos, neg = [m for m in moves if m > 0], [m for m in moves if m < 0]
        tot = 0.0
        for g, sgn in ((pos, 1), (neg, -1)):
            if g:
                big = max(g, key=abs)
                tot += big + f * (sum(g) - big)
        return tot
    res = []
    for combo in itertools.product(*[[(e["good"]["move"], e["good"]["p"]), (e["bad"]["move"], e["bad"]["p"])] for e in binary]) if binary else [()]:
        p = float(np.prod([c[1] for c in combo])) if combo else 1.0
        res.append((combine(fixed + [c[0] for c in combo]), p))
    res.sort()
    mv = np.array([r[0] for r in res])
    pr = np.array([r[1] for r in res])
    pr = pr / pr.sum()
    cum = np.cumsum(pr)
    q = lambda x: float(mv[min(int(np.searchsorted(cum, x)), len(mv) - 1)])
    return {"events": len(fixed) + len(binary), "expected": round(float((mv * pr).sum()), 2), "p25": round(q(0.25), 2), "p75": round(q(0.75), 2), "worst": round(float(mv.min()), 2),
            "best": round(float(mv.max()), 2), "worst_chance": round(float(pr[mv == mv.min()].sum()), 4), "best_chance": round(float(pr[mv == mv.max()].sum()), 4),
            "range_note": "p25-p75 holds half of the door combinations; worst and best are single corners and carry their own (small) chance", "combinations": len(res), "assumes": "door outcomes independent; same-direction stacks sub-additive (x%.2f)" % f}


def critical_rows(cfg: dict) -> list[dict]:
    """Seeded critical dates from the repo CSV (manual, labelled; source + added are required, a row without them is skipped, never guessed)."""
    from .regimes import REPO
    f = settings(cfg).get("critical", {}).get("file")
    p = REPO / f if f else None
    if not p or not p.exists():
        return []
    d = pd.read_csv(p, comment="#", dtype=str).fillna("")
    out = []
    for r in d.to_dict("records"):
        if not r.get("source") or not r.get("added") or not r.get("date") or not r.get("ticker"):
            continue
        out.append({"tickers": [r["ticker"]], "date": r["date"], "date_end": r.get("date_end") or None, "precision": r.get("precision") or "day", "when_text": r.get("when_text") or r["date"],
                    "type": r["type"], "label": r["label"], "timing": r.get("timing") or "unknown", "sign": float(r.get("sign") or 0), "source_text": f"{r['source']}, added {r['added']}"})
    return out


def fmt_move(x) -> str:
    return "n/a" if x is None else f"{x:+.1f}%"


def lean(d: dict, cfg: dict) -> str:
    """A statement of the counted split, never an instruction. Silent when the history is thin."""
    if not d or d.get('thin') or not d.get('good') or not d.get('bad'):
        return ''
    th = float(settings(cfg)['lean_threshold'])
    g, b = d['good']['p'], d['bad']['p']
    if g >= th:
        return f" On history it leans good ({g:.0%} vs {b:.0%}); that is a count, not a call."
    if b >= th:
        return f" On history it leans bad ({b:.0%} vs {g:.0%}); that is a count, not a call."
    return ' No lean: history is close to even.'


def line_for(e: dict, cfg: dict | None = None) -> str:
    when = f"{e['date']} {e['timing']}"
    head = f"{when}: {e['label']} [{e['source']}]"
    if e["kind"] == "signed":
        s = e.get("stats")
        tag = "BAD" if e["sign"] < 0 else "GOOD"
        if not s or s["n"] == 0:
            return f"{head}: {tag}. No stored history for this headline type, so no averages (never invented)."
        return (f"{head}: {tag}. Same-type history (n={s['n']}{', thin' if s['thin'] else ''}): avg {fmt_move(s['mean'])} after publication (middle half {fmt_move(s['p25'])} to {fmt_move(s['p75'])}); "
                f"closed in the bottom third {s['p_bottom']:.0%} and top third {s['p_top']:.0%} of cases (n={s['n_loc']}; any ordinary day is about {e['base_bottom']:.0%} bottom / {e['base_top']:.0%} top).")
    if e["kind"] == "linked":
        return (f"{e['date']} {e['timing']}: {e['label']} [{e['source']}]: {'GOOD' if e['sign'] > 0 else ('BAD' if e['sign'] < 0 else 'WAIT')} news on a linked name. Size flag only (expect a bigger day than usual); "
                f"direction is 50/50, no sign is carried over. Weight {e['weight']:.2f} measured on the pillar's big days.")
    d = e.get("doors")
    if not d or d.get("thin"):
        tail = f"Two doors not shown: only {d['n'] if d else 0} cases in history (need more)."
    else:
        g, b = d["good"], d["bad"]
        tail = f"Two doors from history (n={d['n']}): good {fmt_move(g['move'])} in {g['p']:.0%} of cases, bad {fmt_move(b['move'])} in {b['p']:.0%}. Both doors are shown; the call is yours."
    imp = e.get("implied")
    tail += f" Option-implied move {imp['pct']}% (to {imp['expiry']}, as of {imp['asof']}; includes non-event days)." if imp else " Implied move not stored."
    return f"{head}: WAIT (binary, direction unknown). " + tail + (lean(d, cfg) if cfg is not None else "") + (f" {e['note']}" if e.get("note") else "")


def build_timeline(root: Path, cfg: dict, now: pd.Timestamp, bars: dict, wts: pd.DataFrame, pillars: list[str], cal: pd.DataFrame, tags_all: pd.DataFrame,
                   tags_recent: pd.DataFrame, read_options=None, seeded_dates: bool = False) -> dict:
    T = settings(cfg)
    S = cfg["league"]["anchor"]
    spy = bars.get("SPY")
    since = pd.Timestamp(S["primary_start"])
    stats = type_stats(tags_all, bars, cfg)
    base = base_rates(bars, cfg, since)
    idx = {t: b.index for t, b in bars.items()}
    from .league_morning import land
    today = pd.Timestamp(now.tz_convert(S["market_tz"]).date())
    horizon = today + pd.offsets.BDay(int(T["window_sessions"]))
    per: dict[str, list[dict]] = {}

    def add(t, e):
        per.setdefault(t, []).append(e)

    def type_info(k):
        return stats.get(k)
    ed_cache: dict[str, pd.DataFrame] = {}

    def eday(t):
        if t not in ed_cache:
            ed_cache[t] = earnings_days(root, t, bars, int(T["earnings_lookback"]))
        return ed_cache[t]

    def implied(t, d0):
        return implied_move(root, cfg, t, d0, read_options) if read_options else None
    for r in cal.itertuples():
        d0 = land(r.date, r.timing, idx.get(r.ticker, pd.DatetimeIndex([])))
        e = {"ticker": r.ticker, "date": str(pd.Timestamp(r.date).date()), "lands": str(d0.date()), "timing": r.timing, "kind": "binary", "sign": 0.0, "label": "earnings" if r.source != "manual" else (r.note or "earnings"),
             "source": r.source if r.source != "manual" else "manual, not source-verified", "doors": doors(eday(r.ticker)["move"], int(T["min_n_doors"])), "implied": implied(r.ticker, d0), "note": ""}
        add(r.ticker, e)
        for rr in wts[(wts["pillar"] == r.ticker) & (wts["weight"] != 0)].itertuples():       # the pillar's event on the follower's timeline
            m = eday(r.ticker)
            fb = bars.get(rr.name)
            if fb is None or spy is None:
                continue
            mv = pd.Series([_ex(fb, spy, "close", "close", fb.index.get_loc(d) - 1, fb.index.get_loc(d)) for d in m["landing"] if d in fb.index and fb.index.get_loc(d) > 0], dtype=float)
            add(rr.name, {"ticker": rr.name, "date": e["date"], "lands": e["lands"], "timing": r.timing, "kind": "binary", "sign": 0.0, "label": f"{r.ticker} earnings (pillar event)",
                          "source": f"pillar event via measured weight {rr.weight:.2f} (n={int(rr.n)} big days)", "doors": doors(mv, int(T["min_n_doors"])), "implied": implied(rr.name, d0),
                          "note": f"Doors are {rr.name}'s own moves on {r.ticker}'s past earnings days; the weight is the size flag, not a sign."})
    seeded = critical_rows(cfg) if seeded_dates else []        # the seeded long-range dates feed the critical-dates board only, never the two-day morning read
    seen_m = {(t, m["date"], m["type"]) for m in seeded for t in m["tickers"]}
    manual = seeded + [m for m in (T.get("manual_events", []) or []) if not any((t, m["date"], m["type"]) in seen_m for t in m["tickers"])]
    for m in manual:
        for t in m["tickers"]:
            tp = m["type"]
            d0 = land(pd.Timestamp(m["date"]), m["timing"], idx.get(t, pd.DatetimeIndex([])))
            st = type_info(tp)
            src = m.get("source_text") or "manual, not source-verified"
            meta = {"when_text": m.get("when_text"), "precision": m.get("precision", "day"), "date_end": m.get("date_end")}
            if tp == "earnings":                                              # a company's own earnings doors come from its own past reports
                ed = eday(t)["move"]
                dd = doors(ed, int(T["min_n_doors"]))
                add(t, {"ticker": t, "date": m["date"], "lands": str(d0.date()), "timing": m["timing"], "kind": "binary", "sign": 0.0, "label": m["label"], "source": src,
                        "doors": dd, "implied": implied(t, d0) if meta["precision"] == "day" else None, "note": "Doors from this stock's own past earnings days.", **meta})
                continue
            if float(m["sign"]) == 0:
                dd = {"n": st["n"], "thin": st["thin"] or st["door_good"]["move"] is None, "good": {"move": st["door_good"]["move"], "p": st["door_good"]["p"], "n": st["door_good"]["n"]},
                      "bad": {"move": st["door_bad"]["move"], "p": st["door_bad"]["p"], "n": st["door_bad"]["n"]}} if st else {"n": 0, "thin": True}
                add(t, {"ticker": t, "date": m["date"], "lands": str(d0.date()), "timing": m["timing"], "kind": "binary", "sign": 0.0, "label": m["label"], "source": src, "doors": dd,
                        "implied": implied(t, d0) if meta["precision"] == "day" else None, "note": f"Doors from stored '{tp}' headline history." if st else f"No stored '{tp}' history.", **meta})
            else:
                add(t, {"ticker": t, "date": m["date"], "lands": str(d0.date()), "timing": m["timing"], "kind": "signed", "sign": float(m["sign"]), "label": m["label"], "source": src,
                        "stats": st, "move": None if not st else st["mean"], "base_bottom": base["bottom_third"] or 0.0, "base_top": base["top_third"] or 0.0, "note": "", **meta})
    for r in tags_recent.itertuples():
        st = type_info(r.type)
        d0 = pd.Timestamp(r.day0)
        if float(r.sign) == 0:
            dd = {"n": st["n"], "thin": st["thin"] or st["door_good"]["move"] is None, "good": st["door_good"], "bad": st["door_bad"]} if st else {"n": 0, "thin": True}
            add(r.ticker, {"ticker": r.ticker, "date": str(d0.date()), "lands": str(d0.date()), "timing": r.timing, "kind": "binary", "sign": 0.0, "label": f"headline: {r.headline[:90]}", "source": "stored Finnhub headline",
                           "doors": dd, "implied": implied(r.ticker, d0), "note": ""})
        else:
            add(r.ticker, {"ticker": r.ticker, "date": str(d0.date()), "lands": str(d0.date()), "timing": r.timing, "kind": "signed", "sign": float(r.sign), "label": f"headline: {r.headline[:90]}", "source": "stored Finnhub headline",
                           "stats": st, "move": None if not st else st["mean"], "base_bottom": base["bottom_third"] or 0.0, "base_top": base["top_third"] or 0.0, "note": ""})
    if T.get("linked_events", {}).get("enabled") and len(wts):                       # dial: a pillar's own headline lands on every linked name's timeline as a size flag
        import re as _re
        skip = [_re.compile(p) for k in T["linked_events"].get("skip_info_kinds", []) for p in S["live"].get("info_keywords", S.get("info_keywords", {})).get(k, [])]
        seen_l = set()
        for r in tags_recent.itertuples():
            if any(p.search(str(r.headline).lower()) for p in skip):
                continue                                                              # recaps / analyst lists are not news about the pillar
            for rr in wts[(wts["pillar"] == r.ticker) & (wts["weight"] != 0)].itertuples():
                if rr.name == r.ticker or (rr.name, str(r.headline)[:60]) in seen_l:
                    continue
                seen_l.add((rr.name, str(r.headline)[:60]))
                add(rr.name, {"ticker": rr.name, "date": str(pd.Timestamp(r.day0).date()), "lands": str(pd.Timestamp(r.day0).date()), "timing": r.timing, "kind": "linked", "sign": float(r.sign),
                              "label": f"{r.ticker} headline: {r.headline[:80]}", "source": f"linked via {r.ticker}", "weight": float(rr.weight), "note": ""})
    out = {}
    shadow = bool(cfg["league"]["anchor"]["tiers"].get("shadow"))
    if shadow:
        from . import league_tiers as TI
        TR = TI.compile_rules(cfg)
    order = sorted(per, key=lambda t: (-(t in pillars), -len(per[t]), t))[:int(T["show_names"])]
    for t in order:
        evs = dedupe_events(sorted(per[t], key=lambda e: (e["lands"], e["label"])))
        for e in evs:
            if e["kind"] == "binary":
                e["doors"] = shrink_doors(e["doors"], cfg)
                dd = e["doors"]
                e["good"], e["bad"] = (dd.get("good"), dd.get("bad")) if not dd.get("thin") else (None, None)
            e["state"] = "wait" if e["kind"] == "binary" or (e["kind"] == "linked" and e["sign"] == 0) else ("bad" if e["sign"] < 0 else "good")
            if shadow:
                lab = e["label"] + (" earnings date" if "earnings" in e["label"].lower() else "")
                e["tier"], e["tier_why"] = TI.tier_of(lab, e["source"] if "Finnhub" in e["source"] else "", "", TR)
                e["tier_dose"] = TI.shadow_weight(e["tier"], cfg)
            e["text"] = line_for(e, cfg)
            if shadow:
                e["text"] += f" [SHADOW tier {e['tier']}: {e['tier_why']}; dose weight if tiers were on {e['tier_dose']}]"
        win = [e for e in evs if pd.Timestamp(e["lands"]) <= horizon]
        out[t] = {"events": evs, "stack": stack_range(win, cfg), "stack_events_in_window": len(win),
                  **({"stack_shadow": stack_range([e for e in win if e["tier_dose"] > 0], cfg), "stack_shadow_note": "events with tier dose weight 0 (rumor / untiered) removed; tier 2 not half-weighted in the range"} if shadow else {}),
                  "wait_days": sorted({e["lands"] for e in evs if e["state"] == "wait" and e["kind"] != "linked"})}
    return {"type_history": {k: {kk: v for kk, v in s.items() if kk in ("n", "thin", "mean", "median", "p_bottom", "p_top")} for k, s in stats.items()}, "base_rates": base, "by_ticker": out,
            "window_sessions": int(T["window_sessions"]), "stack_factor": float(T["stack_factor"]),
            "rules": ["Three states per event: good, bad, wait. The app shows what could happen from counted history and always shows both doors; the call is the user's.", "Averages are counted from stored headlines (about one year) and about 12 earnings per name; case counts sit beside every number.",
                      "Manual events are typed from desk notes and not source-verified; they carry statistics only if their headline type exists in stored history."]}
