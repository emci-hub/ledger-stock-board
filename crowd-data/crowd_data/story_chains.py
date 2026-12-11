"""Pattern transfer and story chains (emci 2026-12-11). Descriptive, rules frozen in config BEFORE counting, no AI, no tuning of trials 1-2.
  1 taxonomy: tech event classes mapped from reader categories + 8-K items.
  2 leader exit: every 8-K Item 5.02 departure (CEO / CFO / chair) in the cached text, split planned vs surprise by keyword rules.
  3 legal/government ladder: probe/hearing -> subpoena -> referral -> charges -> verdict/settlement, tagged from cached 8-K text; observed
    transitions and timing windows per company. Thin on purpose and said so.
Outcomes are measured against SMH (not SPY), in multiples of the ticker's quiet move, with the same Day 0 rule as the event objects."""
from __future__ import annotations

import re

import numpy as np
import pandas as pd

from . import event_objects as EO


def settings(cfg: dict) -> dict:
    return cfg["driver_lab"]["story_chains"]


def _has(text: str, words: list[str]) -> bool:
    return any(re.search(w, text) for w in words)


def classify_exit(text: str, cfg: dict) -> dict | None:
    """Role + planned/surprise from lower-cased filing text (no line breaks needed). None if no departure of a named role."""
    S = settings(cfg)
    w = int(S["text_window_chars"])
    dep = [m.start() for p in S["exit_departure"] for m in re.finditer(p, text)]
    if not dep:
        return None
    for role, pats in S["exit_roles"].items():
        for p in pats:
            for m in re.finditer(p, text):
                if any(abs(m.start() - d) <= w for d in dep):
                    sur = _has(text, S["exit_surprise"])
                    pla = _has(text, S["exit_planned"])
                    kind = "SURPRISE" if sur else ("PLANNED" if pla else "UNCLEAR")
                    return {"role": role, "kind": kind}
    return None


def legal_steps(text: str, cfg: dict) -> list[str]:
    return [s["step"] for s in settings(cfg)["legal_steps"] if _has(text, s["words"])]


def exit_events(root, tickers: list[str], cfg: dict, read_filings, read_docs) -> pd.DataFrame:
    """One row per 5.02 filing with a named-role departure. read_docs(root, ticker, accession) -> [(name, text)] or None (not cached)."""
    rows, no_text = [], 0
    for t in tickers:
        f = read_filings(root, t)
        if f is None or not len(f):
            continue
        for r in f.itertuples(index=False):
            if "5.02" not in str(r.items or ""):
                continue
            docs = read_docs(root, t, r.accession)
            if docs is None:
                no_text += 1
                continue
            c = classify_exit(" ".join(d[1] for d in docs).lower(), cfg)
            if c:
                rows.append({"ticker": t, "accession": r.accession, "day0": pd.Timestamp(r.filed), "accepted": getattr(r, "accepted", None), **c})
    out = pd.DataFrame(rows, columns=["ticker", "accession", "day0", "accepted", "role", "kind"])
    out.attrs["no_text"] = no_text
    return out


def legal_hits(root, tickers: list[str], cfg: dict, read_filings, read_docs) -> pd.DataFrame:
    S = settings(cfg)
    rows = []
    for t in tickers:
        f = read_filings(root, t)
        if f is None or not len(f):
            continue
        for r in f.itertuples(index=False):
            its = str(r.items or "")
            if not any(i in its for i in S["legal_items"]):
                continue
            docs = read_docs(root, t, r.accession)
            if docs is None:
                continue
            for st in legal_steps(" ".join(d[1] for d in docs).lower(), cfg):
                rows.append({"ticker": t, "accession": r.accession, "day0": pd.Timestamp(r.filed), "accepted": getattr(r, "accepted", None), "step": st})
    return pd.DataFrame(rows, columns=["ticker", "accession", "day0", "accepted", "step"])


def transitions(hits: pd.DataFrame, cfg: dict) -> dict:
    """Per company, order the detected steps by date; a transition = next DIFFERENT step within transition_max_days.
    Returns counts, days between (list), and the 'next step' distribution per state with n."""
    S = settings(cfg)
    steps = [s["step"] for s in S["legal_steps"]]
    pairs = []
    for t, g in hits.sort_values("day0").groupby("ticker"):
        seq = g.drop_duplicates(subset=["day0", "step"])[["day0", "step"]].to_records(index=False).tolist()
        for i, (d, s) in enumerate(seq):
            for d2, s2 in seq[i + 1:]:
                gap = (pd.Timestamp(d2) - pd.Timestamp(d)).days
                if gap < S.get("transition_min_days", 1):
                    continue                                   # same filing day: not a step forward in time
                if s2 != s:
                    if gap <= S["transition_max_days"]:
                        pairs.append((s, s2, gap))
                    break
    nxt = {}
    for s in steps:
        mine = [(b, g) for a, b, g in pairs if a == s]
        n = len(mine)
        dist = {b: sum(1 for x, _ in mine if x == b) for b in steps if any(x == b for x, _ in mine)}
        gaps = sorted(g for _, g in mine)
        nxt[s] = {"n": n, "next": dist if n else {}, "days_median": int(np.median(gaps)) if gaps else None,
                  "days_range": [gaps[0], gaps[-1]] if gaps else None,
                  "odds_shown": n >= S["min_n_odds"], "note": None if n >= S["min_n_odds"] else f"too few cases (n={n}, need {S['min_n_odds']})"}
    return {"by_step": nxt, "pairs": len(pairs)}


def summarize(objs: pd.DataFrame, keys: list[str], cfg: dict) -> list[dict]:
    """Group event objects (EO.build output with extra columns) and report counts, honest odds, medians. Odds only at n >= min_n_odds closed outcomes."""
    S = settings(cfg)
    out = []
    if objs is None or objs.empty:
        return out
    for k, g in objs.groupby(keys):
        k = k if isinstance(k, tuple) else (k,)
        cl = g[g["fwd_1_5"].notna()]
        row = dict(zip(keys, k))
        row.update({"events": int(len(g)), "closed": int(len(cl)),
                    "median_day0_x": None if g["x0"].dropna().empty else round(float(g["x0"].median()), 2),
                    "median_5d_pct": None if cl.empty else round(float(cl["fwd_1_5"].median()), 2),
                    "median_6_20d_pct": None if g["fwd_6_20"].dropna().empty else round(float(g["fwd_6_20"].median()), 2),
                    "median_iv_ratio": None if g["iv_ratio0"].dropna().empty else round(float(g["iv_ratio0"].median()), 2),
                    "median_volume_x": None if "volume_x" not in g or g["volume_x"].dropna().empty else round(float(g["volume_x"].median()), 1)})
        if len(cl) >= S["min_n_odds"]:
            ups = int((cl["fwd_1_5"] > 0).sum())
            lo, hi = EO.wilson(ups, len(cl))
            row.update({"p_up": round(ups / len(cl), 3), "band": [round(lo, 3), round(hi, 3)], "note": None})
        else:
            row.update({"p_up": None, "band": None, "note": f"too few cases (n={len(cl)}, need {S['min_n_odds']})"})
        out.append(row)
    return out


def analogs(event: pd.Series, objs: pd.DataFrame, top: int = 5, same_era: bool = True) -> list[dict]:
    """Same role and kind at OTHER companies, earlier than this event with its 5-day outcome closed (no look-ahead)."""
    d = objs[(objs["role"] == event["role"]) & (objs["kind"] == event["kind"]) & (objs["ticker"] != event["ticker"])
             & ((objs["era"] == event["era"]) if same_era else True)
             & objs["fwd_1_5"].notna() & (pd.to_datetime(objs["day0"]) + pd.Timedelta(days=10) < pd.Timestamp(event["day0"]))]
    d = d.sort_values("day0", ascending=False).head(top)
    return [{"ticker": r.ticker, "day0": str(pd.Timestamp(r.day0).date()), "x0": None if pd.isna(r.x0) else round(float(r.x0), 2),
             "fwd_1_5": round(float(r.fwd_1_5), 2)} for r in d.itertuples()]


def build_objects(rows: pd.DataFrame, extra_cols: list[str], frames: dict, aux: dict, smh: pd.Series | None, blocks: pd.DataFrame | None,
                  fil_by_t: dict, cfg: dict, category_of) -> pd.DataFrame:
    """Day 0 objects for story rows, measured against SMH. category_of(row) -> reader-style category (for pool/era only).
    The quiet baseline is the ticker's own (vs SPY), rescaled by mean |move vs SMH| over mean |move vs SPY| on the same days."""
    out = []
    if rows is None or rows.empty:
        return pd.DataFrame(columns=EO.COLS + extra_cols + ["volume_x", "blocks"])
    for t, g in rows.groupby("ticker"):
        if t not in frames or smh is None:
            continue
        day, base = frames[t]
        a_smh = day["ret"] - day["date"].map(smh)
        mean_spy, mean_smh = float(day["abn"].abs().mean()), float(a_smh.abs().mean())
        if not base or not np.isfinite(mean_spy) or mean_spy <= 0 or not np.isfinite(mean_smh):
            continue
        rd = pd.DataFrame({"accession": g["accession"], "day0": g["day0"], "tier": "confirmed", "category": [category_of(r) for r in g.itertuples()],
                           "grade": 5.0, "reason": "story chain rule", "label": "story chain (rule-based, descriptive)", "accepted": g["accepted"]})
        o = EO.build(rd, day.assign(abn=a_smh), base * mean_smh / mean_spy, fil_by_t.get(t), cfg, t)
        if o.empty:
            continue
        o = o.merge(g[["accession"] + extra_cols], on="accession", how="left")
        vx = aux[t][0] if t in aux else None
        o["volume_x"] = [float(vx.reindex([d]).iloc[0]) if vx is not None and len(vx) and d in vx.index else np.nan for d in o["day0"]]
        if blocks is not None and len(blocks):
            names = [c for c in blocks.columns if c != "date"]
            bl = blocks.set_index("date")
            o["blocks"] = [",".join(n for n in names if d in bl.index and bl.loc[d, n] > 0) or "none" for d in o["day0"]]
        else:
            o["blocks"] = "unknown"
        out.append(o)
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame(columns=EO.COLS + extra_cols + ["volume_x", "blocks"])


def taxonomy_table(objs: pd.DataFrame, cfg: dict) -> list[dict]:
    """The frozen class list with how many labelled events each has (reader objects, AI-race era, current reader)."""
    S = settings(cfg)
    rows = []
    for c in S["taxonomy"]:
        n = 0
        if objs is not None and len(objs):
            m = objs["category"].isin(c["reader"]) & (objs["era"] == "ai_race")
            n = int(m.sum())
        rows.append({"cls": c["cls"], "reader_categories": c["reader"], "items_8k": c["items"], "events_ai_race": n})
    return rows
