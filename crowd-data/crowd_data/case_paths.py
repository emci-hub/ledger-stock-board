"""Case paths, projection cone, NVDA sample timeline and the small-sample proof (emci 2026-12-11). Descriptive, rules frozen in config
first, no AI, no tuning of the RED models. A path is the move versus the market (SPY, same as the event objects) from the close before Day 0:
offset k >= 0 = sum of abnormal % from Day 0 to Day k; offset k < 0 = minus the abnormal % between that day and Day -1."""
from __future__ import annotations

import numpy as np
import pandas as pd


def settings(cfg: dict) -> dict:
    return cfg["driver_lab"]["case_paths"]


def layer_of(ticker: str, cfg: dict) -> str:
    m = (((cfg["driver_lab"].get("filing_ai") or {}).get("layers") or {}).get("map")) or {}
    for layer, spec in m.items():
        names = list((spec or {}).get("tickers") or []) + list((spec or {}).get("tickers_ext") or []) if isinstance(spec, dict) else list(spec or [])
        if ticker in names:
            return layer
    return "unavailable"


def path_of(abn: np.ndarray, i: int, pre: int, post: int) -> list[float] | None:
    """Offsets -pre..post (inclusive). None when the window is not fully inside the data or has a gap."""
    if i - pre < 0 or i + post >= len(abn):
        return None
    w = abn[i - pre:i + post + 1]
    if not np.isfinite(w).all():
        return None
    out = []
    for k in range(-pre, post + 1):
        if k >= 0:
            out.append(float(abn[i:i + k + 1].sum()))
        else:
            out.append(float(-abn[i + k + 1:i].sum()))
    return out


def stats_of(path: list[float], pre: int) -> dict:
    after = path[pre:]                                  # offsets 0..post
    trough = int(np.argmin(after))
    rec = None
    for k in range(trough + 1, len(after)):
        if after[k] >= 0:
            rec = k - trough
            break
    return {"day0_pct": round(after[0], 2), "day5_pct": round(after[5], 2) if len(after) > 5 else None, "day20_pct": round(after[-1], 2),
            "max_drawdown_pct": round(min(0.0, min(after)), 2), "max_runup_pct": round(max(0.0, max(after)), 2),
            "recovery_days": rec if after[trough] < 0 else 0}


def event_paths(objs: pd.DataFrame, frames: dict, aux: dict, blocks: pd.DataFrame | None, cfg: dict) -> pd.DataFrame:
    S = settings(cfg)
    pre, post = S["pre_days"], S["post_days"]
    rows = []
    bl = blocks.set_index("date") if blocks is not None and len(blocks) else None
    names = [c for c in bl.columns] if bl is not None else []
    for r in objs.itertuples(index=False):
        if r.ticker not in frames or pd.isna(r.i):
            continue
        day, _ = frames[r.ticker]
        abn = day["abn"].to_numpy(dtype="float64")
        p = path_of(abn, int(r.i), pre, post)
        if p is None:
            continue
        st = stats_of(p, pre)
        iv = day["iv_atm"].to_numpy(dtype="float64") if "iv_atm" in day else np.full(len(day), np.nan)
        i = int(r.i)
        ivc = iv[i + 5] / iv[i - 1] if i >= 1 and i + 5 < len(iv) and np.isfinite(iv[i + 5]) and np.isfinite(iv[i - 1]) and iv[i - 1] > 0 else np.nan
        vx = aux[r.ticker][0] if r.ticker in aux else None
        vol = float(vx.reindex([pd.Timestamp(r.day0)]).iloc[0]) if vx is not None and len(vx) and pd.Timestamp(r.day0) in vx.index else np.nan
        reg = (",".join(n for n in names if pd.Timestamp(r.day0) in bl.index and bl.loc[pd.Timestamp(r.day0), n] > 0) or "none") if bl is not None else "unknown"
        rows.append({"ticker": r.ticker, "accession": r.accession, "day0": pd.Timestamp(r.day0), "pool": r.pool, "tier": r.tier, "era": r.era,
                     "category": r.category, "grade": r.grade, "path": p, "iv_ratio0": r.iv_ratio0, "iv_change_5d": ivc, "volume_x": vol,
                     "regime": reg, "layer": layer_of(r.ticker, cfg), "size": "unavailable (no market cap stored)", "i": int(r.i),
                     **{c: getattr(r, c) for c in ("role", "kind") if hasattr(r, c)}, **st})
    return pd.DataFrame(rows)


def category_table(paths: pd.DataFrame, cfg: dict) -> list[dict]:
    S = settings(cfg)
    out = []
    if paths is None or paths.empty:
        return out
    for (pool, tier, era), g in paths.groupby(["pool", "tier", "era"]):
        med = lambda c: None if g[c].dropna().empty else round(float(g[c].median()), 2)
        n = len(g)
        out.append({"pool": pool, "tier": tier, "era": era, "n": n, "day0_pct": med("day0_pct"), "day5_pct": med("day5_pct"), "day20_pct": med("day20_pct"),
                    "max_drawdown_pct": med("max_drawdown_pct"), "max_runup_pct": med("max_runup_pct"), "recovery_days": med("recovery_days"),
                    "iv_change_5d": med("iv_change_5d"), "volume_x": med("volume_x"),
                    "in_a_regime_block_share": round(float((g["regime"].astype(str) != "none").mean()), 3),
                    "layers": sorted(set(g["layer"])), "note": None if n >= S["cone_thin_below"] else f"thin (n={n}, pooled view needs {S['cone_thin_below']})"})
    return out


def cone(paths: pd.DataFrame, ev_pool: str, ev_tier: str, ev_era: str, ev_ticker: str, ev_day0, cfg: dict) -> dict | None:
    """Percentile band of similar CLOSED cases (same pool, tier, era; other companies; 20-day path finished before this event)."""
    S = settings(cfg)
    if paths is None or paths.empty:
        return None
    d = paths[(paths["pool"] == ev_pool) & (paths["tier"] == ev_tier) & (paths["era"] == ev_era) & (paths["ticker"] != ev_ticker)
              & (paths["day0"] + pd.Timedelta(days=int(S["post_days"] * 1.5) + 2) < pd.Timestamp(ev_day0))]
    if len(d) < S["cone_min_cases"]:
        return {"n": int(len(d)), "note": f"too few cases for a cone (n={len(d)}, need {S['cone_min_cases']})", "cases": []}
    m = np.vstack([np.array(p[S["pre_days"]:]) for p in d["path"]])
    cases = d.sort_values("day0", ascending=False).head(S["cone_cases_listed"])
    return {"n": int(len(d)), "thin": bool(len(d) < S["cone_thin_below"]), "note": None if len(d) >= S["cone_thin_below"] else f"thin (n={len(d)}): a band of similar cases, not a forecast",
            "bands": {f"p{q}": [round(float(np.percentile(m[:, k], q)), 2) for k in range(m.shape[1])] for q in S["cone_percentiles"]},
            "cases": [{"ticker": c.ticker, "day0": str(c.day0.date()), "day5_pct": c.day5_pct, "day20_pct": c.day20_pct, "max_drawdown_pct": c.max_drawdown_pct} for c in cases.itertuples()]}


def sample_timeline(ticker: str, fil: pd.DataFrame | None, read_docs, root, objs: pd.DataFrame, exits: pd.DataFrame | None, earn: pd.DataFrame | None,
                    macro: pd.DataFrame | None, cfg: dict) -> dict:
    """Look each requested event up in OUR filings (form, items, words, role). Found = filing date/form/items + the event object's
    Day 0 numbers when one exists. Not found = 'not in data'. Nothing is invented."""
    import re
    S = settings(cfg)
    lo, hi = pd.Timestamp(S["sample_window"][0]), pd.Timestamp(S["sample_window"][1])
    out = []
    f = fil[(pd.to_datetime(fil["filed"]) >= lo) & (pd.to_datetime(fil["filed"]) <= hi)] if fil is not None and len(fil) else pd.DataFrame()
    ex_by = {} if exits is None or exits.empty else {r.accession: r for r in exits.itertuples()}
    ob = {} if objs is None or objs.empty else {r.accession: r for r in objs.itertuples()}
    for req in S["sample_requests"]:
        hits = []
        for r in f.itertuples(index=False):
            if str(r.form) not in req["forms"]:
                continue
            if req["items"] and not any(i in str(r.items or "") for i in req["items"]):
                continue
            if req["words"] or req.get("roles"):
                docs = read_docs(root, ticker, r.accession)
                if docs is None:
                    continue
                txt = " ".join(d[1] for d in docs).lower()
                if req["words"] and not any(re.search(w, txt) for w in req["words"]):
                    continue
                if req.get("roles") and not (r.accession in ex_by and ex_by[r.accession].role in req["roles"]):
                    continue
            o = ob.get(r.accession)
            hits.append({"date": str(pd.Timestamp(r.filed).date()), "form": str(r.form), "items": str(r.items or ""), "accession": r.accession,
                         "day0_move_x": None if o is None or pd.isna(o.x0) else round(float(o.x0), 2),
                         "iv_ratio": None if o is None or pd.isna(o.iv_ratio0) else round(float(o.iv_ratio0), 2),
                         "tier": None if o is None else o.tier, "grade": None if o is None else o.grade})
        out.append({"label": req["label"], "found": hits[:4], "status": "in data" if hits else "not in data (no matching filing; headlines would be needed)"})
    asked = []
    known = set()
    if earn is not None and len(earn):
        known |= {str(pd.Timestamp(x).date()) for x in pd.to_datetime(earn["report_date"]).dropna()}
    if macro is not None and len(macro):
        known |= {str(pd.Timestamp(x).date()) for x in macro["date"]}
    for d in S["anchor_dates_asked"]:
        asked.append({"date": d, "status": "known calendar date" if d in known else "not in our calendars (no earnings or macro date stored for it)"})
    return {"ticker": ticker, "events": out, "anchors_asked": asked}


def mismatch(net: float | None, fear: float | None) -> str:
    """Plain rule, frozen: compare the news dose with the options market's fear percentile."""
    if fear is None or (isinstance(fear, float) and np.isnan(fear)):
        return "options fear unknown (no IV history), so no comparison"
    if net is None or (isinstance(net, float) and np.isnan(net)):
        return "dose unknown"
    if net < -0.15 and fear < 0.33:
        return "news is bad but options fear is low: the market looks calmer than the news"
    if net < -0.15 and fear >= 0.66:
        return "news is bad and fear is already high: much of it may be priced in"
    if net > 0.15 and fear >= 0.66:
        return "news is good but options fear is high: the market is not trusting it"
    if net > 0.15 and fear < 0.33:
        return "news is good and options are calm: complacent, little fear to unwind"
    return "no clear mismatch between the news dose and options fear"


def proof(paths: pd.DataFrame, exit_paths: pd.DataFrame | None, cfg: dict) -> dict:
    """Small-sample proof, rules frozen in config: N most recent CEO SURPRISE exits (AI-race era, 20-day path closed) + one clearly good + one
    clearly bad event. Answer: same pattern or wide spread, by two frozen tests."""
    S = settings(cfg)["proof"]
    if paths is None or paths.empty or exit_paths is None or exit_paths.empty or "role" not in exit_paths:
        return {"status": "no cases available"}
    ex = exit_paths[(exit_paths["role"] == "CEO") & (exit_paths["kind"] == "SURPRISE") & (exit_paths["era"] == "ai_race")].sort_values("day0", ascending=False).head(S["exit_cases"])
    good = paths[(paths["tier"] == "good") & (paths["grade"] >= S["good_min_grade"]) & (paths["era"] == "ai_race")].sort_values("day0", ascending=False).head(1)
    bad = paths[(paths["tier"] == "confirmed") & (paths["grade"] >= S["bad_min_grade"]) & (paths["era"] == "ai_race")].sort_values("day0", ascending=False).head(1)
    def row(r, kind):
        return {"kind": kind, "ticker": r.ticker, "day0": str(r.day0.date()), "category": r.category, "grade": r.grade, "path": [round(x, 2) for x in r.path],
                "day0_pct": r.day0_pct, "day5_pct": r.day5_pct, "day20_pct": r.day20_pct, "max_drawdown_pct": r.max_drawdown_pct,
                "iv_change_5d": None if pd.isna(r.iv_change_5d) else round(float(r.iv_change_5d), 2), "volume_x": None if pd.isna(r.volume_x) else round(float(r.volume_x), 1), "regime": r.regime}
    cases = [row(r, "CEO surprise exit") for r in ex.itertuples()] + [row(r, "clearly good") for r in good.itertuples()] + [row(r, "clearly bad") for r in bad.itertuples()]
    d5 = np.array([r.day5_pct for r in ex.itertuples() if r.day5_pct is not None])
    verdict = "too few exits to say"
    if len(d5) >= 3:
        med = float(np.median(d5))
        same = float((np.sign(d5) == np.sign(med)).mean()) if med != 0 else 0.0
        iqr = float(np.percentile(d5, 75) - np.percentile(d5, 25))
        tight = abs(med) > 0 and iqr <= S["max_iqr_over_median"] * abs(med)
        verdict = ("SAME pattern" if same >= S["same_sign_share"] and tight else "WIDE spread") + f": day-5 median {med:+.2f}%, {same:.0%} share the same sign, IQR {iqr:.2f} pts (needs {S['same_sign_share']:.0%} and IQR <= {S['max_iqr_over_median']}x |median|)"
    return {"status": "ok", "cases": cases, "verdict": verdict, "exit_cases": int(len(ex))}
