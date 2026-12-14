"""Keyword tags on stored Finnhub headlines + unified anchor columns (ANCHOR-PREREG Amendment 1). $0, no model calls, measurement only."""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd

from . import league_anchor as LA


def settings(cfg: dict) -> dict:
    return LA.settings(cfg)


_VETO: list = []                                                  # (types, [compiled patterns]) from config `veto`: a headline that only LOOKS like the type (forward-looking, product upgrade ...)
_LISTS: list = []


def compile_rules(cfg: dict) -> dict:
    _VETO[:] = [(set(v["types"]), [re.compile(p) for p in v["patterns"]]) for v in settings(cfg).get("veto", [])]
    _LISTS[:] = [re.compile(p) for p in settings(cfg).get("list_patterns", [])]
    kw = dict(settings(cfg)["keywords"])
    if settings(cfg).get("live", {}).get("extra_types"):          # dial: deal / results types so real good news gets a stamp
        kw.update(settings(cfg).get("keywords_extra", {}))
    return {k: (int(v["sign"]), [re.compile(p) for p in v["patterns"]]) for k, v in kw.items()}


def info_rules(cfg: dict) -> dict:
    """Dial `live.info_types`: material but unsigned headline kinds (analyst moves, offerings, exec changes, recaps ...). They get the stamp `info`: tagged, no dose, no wait flag."""
    if not settings(cfg).get("live", {}).get("info_types"):
        return {}
    return {k: [re.compile(p) for p in v] for k, v in settings(cfg).get("info_keywords", {}).items()}


def info_kind(text, irules: dict) -> str | None:
    t = str(text or "").lower()
    for k, pats in irules.items():
        if any(p.search(t) for p in pats):
            return k
    return None


def cap_types(types: dict, cfg: dict) -> dict:
    """Dial `live.cap_one_dose`: one headline carries ONE dose. Same-sign types keep the first (config order); opposite signs keep none (mixed); only binary keeps the binary type."""
    if not settings(cfg).get("live", {}).get("cap_one_dose") or len(types) <= 1:
        return types
    signs = {v for v in types.values() if v != 0}
    if len(signs) > 1:
        return types                                                    # mixed: all kept, the stamp says mixed and the dose is 0
    nz = [(k, v) for k, v in types.items() if v != 0]
    return dict(nz[:1]) if nz else dict(list(types.items())[:1])


def tag_headline(text, rules: dict) -> list[str]:
    t = str(text or "").lower()
    out = [k for k, (_, pats) in rules.items() if any(p.search(t) for p in pats)]
    for types, pats in _VETO:
        if any(p.search(t) for p in pats):
            out = [k for k in out if k not in types]
    return out


def is_list(text) -> bool:
    """Roundup headlines (upgrade/downgrade lists, rankings): one headline about many companies, never a dose for any single one."""
    t = str(text or "").lower()
    return any(p.search(t) for p in _LISTS)


def timing_of(ts: pd.Timestamp, cfg: dict) -> str:
    s = settings(cfg)
    et = pd.Timestamp(ts).tz_convert(s["market_tz"]) if pd.Timestamp(ts).tzinfo else pd.Timestamp(ts).tz_localize("UTC").tz_convert(s["market_tz"])
    hm = et.strftime("%H:%M")
    if et.weekday() >= 5 or hm >= s["bell_close"]:
        return "after bell"
    return "before bell" if hm < s["bell_open"] else "intraday"


def calendar_day(ts, cfg: dict) -> pd.Timestamp:
    """Landing session by the calendar alone (weekends rolled forward), for news newer than the stored price bars. After the bell or a weekend = next business day. Holidays are not known here."""
    s = settings(cfg)
    et = pd.Timestamp(ts).tz_convert(s["market_tz"])
    day = pd.Timestamp(et.date())
    after = timing_of(ts, cfg) == "after bell" and et.weekday() < 5
    d = day + pd.offsets.BDay(1) if after else (day if et.weekday() < 5 else day + pd.offsets.BDay(1))
    return pd.Timestamp(d)


def effective_day(ts, sessions: pd.DatetimeIndex, cfg: dict):
    """Session the headline's effect lands on: same session if before the close, else the next one; None if beyond the bars."""
    s = settings(cfg)
    et = pd.Timestamp(ts).tz_convert(s["market_tz"])
    day = pd.Timestamp(et.date())
    tm = timing_of(ts, cfg)
    i = sessions.searchsorted(day, side="left")
    if tm == "after bell":
        i = sessions.searchsorted(day, side="right")
    elif i < len(sessions) and sessions[i] != day:       # holiday: next session
        pass
    return sessions[i] if i < len(sessions) else None


def tag_news(news: pd.DataFrame, bars: dict, cfg: dict) -> pd.DataFrame:
    """One row per ticker-day-type: sign, timing, headline count, example headline."""
    rules = compile_rules(cfg)
    if settings(cfg).get("tiers", {}).get("dedup", {}).get("apply"):        # dial: one syndicated story counts once
        from . import league_tiers as _TI
        news = _TI.dedup(news, cfg)
    TI = TR = None
    if settings(cfg).get("tiers", {}).get("apply"):                          # dial: tag dose x trust knob of the headline's tier (hype/rumor = flag only)
        from . import league_tiers as TI
        TR = TI.compile_rules(cfg)
    rows = []
    for r in news.itertuples():
        b = bars.get(r.ticker)
        if b is None:
            continue
        types = tag_headline(r.headline, rules)
        if types and settings(cfg).get("live", {}).get("cap_one_dose"):
            capped = cap_types({k: rules[k][0] for k in types}, cfg)
            sg = {v for v in capped.values() if v != 0}
            types = [] if len(sg) > 1 else list(capped)                       # mixed headline: no dose row
        if not types:
            continue
        d0 = effective_day(r.time, b.index, cfg)
        if d0 is None:
            continue
        tm = timing_of(r.time, cfg)
        tier, w = "off", 1.0
        if TI is not None:
            tier = TI.tier_of(r.headline, getattr(r, "source", ""), getattr(r, "url", ""), TR)[0]
            w = TI.knob_weight(tier, cfg)
        for k in types:
            rows.append({"ticker": r.ticker, "day0": d0, "type": k, "sign": rules[k][0], "timing": tm, "trust": w, "tier": tier,
                         "filed": pd.Timestamp(r.time).tz_convert(settings(cfg)["market_tz"]).tz_localize(None).normalize(), "headline": r.headline})
    if not rows:
        return pd.DataFrame(columns=["ticker", "day0", "type", "sign", "timing", "filed", "headline", "n_headlines"])
    d = pd.DataFrame(rows)
    g = d.groupby(["ticker", "day0", "type"], as_index=False).agg(sign=("sign", "first"), timing=("timing", "first"), filed=("filed", "first"),
                                                                    headline=("headline", "first"), n_headlines=("headline", "size"), trust=("trust", "max"), tier=("tier", "first"))
    return g


def tags_as_events(tags: pd.DataFrame, bars: dict, cfg: dict) -> pd.DataFrame:
    """Shape tags like event objects so the same direction / type tables read them. Tape stats come from stored daily bars."""
    s = settings(cfg)
    spy = bars.get("SPY")
    rows = []
    for r in tags.itertuples():
        b = bars.get(r.ticker)
        if b is None or pd.Timestamp(r.day0) not in b.index:
            continue
        ex = b["close"].pct_change()
        if spy is not None:
            ex = ex - spy["close"].pct_change().reindex(b.index)
        i = b.index.get_loc(pd.Timestamp(r.day0))
        base = ex.iloc[max(0, i - 250):i].abs().median() * 1.4826
        a0 = ex.iloc[i]
        x0 = a0 / base if base and np.isfinite(base) else np.nan
        fwd = ex.iloc[i + 1:i + 6].sum() if i + 5 < len(b) else np.nan
        pre = ex.iloc[max(0, i - 5):i].sum() * 100
        tier = "binary" if r.sign == 0 else ("good" if r.sign > 0 else "confirmed")
        rows.append({"ticker": r.ticker, "accession": f"tag-{r.ticker}-{pd.Timestamp(r.day0).date()}-{r.type}", "tier": tier, "category": r.type,
                     "grade": float(s["news_tag_dose"]) * 10 * float(getattr(r, "trust", 1.0)), "filed": r.filed, "day0": pd.Timestamp(r.day0), "abn0": a0, "x0": x0,
                     "fwd_1_5": fwd, "pre_drift": pre, "source": "tag", "timing_tag": r.timing})
    ev = pd.DataFrame(rows)
    return ev


def load_news(root: Path) -> pd.DataFrame:
    fs = sorted((root / "store" / "talk" / "finnhub_news").glob("*.parquet"))
    return pd.concat([pd.read_parquet(f) for f in fs], ignore_index=True) if fs else pd.DataFrame(columns=["ticker", "time", "headline"])


# ---------- coverage before / after ----------
def _anchor_sets(root: Path, ev: pd.DataFrame, bars: dict) -> dict:
    out = {}
    for r in ev.itertuples():
        out.setdefault(r.ticker, set()).add(pd.Timestamp(r.day0))
    for t in bars:
        p = root / "store" / "earnings" / f"{t}.parquet"
        if p.exists():
            e = pd.read_parquet(p)
            col = next((c for c in ("date", "report_date", "earnings_date") if c in e), None)
            if col:
                out.setdefault(t, set()).update(pd.to_datetime(e[col]))
    return out


def coverage_compare(root: Path, reader_ev: pd.DataFrame, tag_ev: pd.DataFrame, bars: dict, cfg: dict, window_start: pd.Timestamp) -> dict:
    s = settings(cfg)
    near = int(s["near_sessions"])
    before, after = _anchor_sets(root, reader_ev, bars), _anchor_sets(root, pd.concat([reader_ev, tag_ev[["ticker", "day0"]]], ignore_index=True), bars)
    by_type = {}
    tag_days = {}
    for r in tag_ev.itertuples():
        tag_days.setdefault(r.ticker, {}).setdefault(pd.Timestamp(r.day0), set()).add(r.category)
    big = hb = ha = 0
    alld = ab = aa = 0
    spy = bars.get("SPY")
    for t, b in bars.items():
        if t == "SPY":
            continue
        ex = b["close"].pct_change() - (spy["close"].pct_change().reindex(b.index) if spy is not None else 0)
        base = ex[:window_start].abs().tail(250).median() * 1.4826
        if not np.isfinite(base) or base == 0:
            continue
        allw = ex[window_start:].dropna()
        idx = b.index
        for d in allw.index:
            alld += 1
            win = set(idx[max(idx.get_loc(d) - near, 0):idx.get_loc(d) + near + 1])
            ab += bool(win & before.get(t, set()))
            aa += bool(win & after.get(t, set()))
        days = allw[allw.abs() >= float(s["big_x"]) * base]
        for d in days.index:
            big += 1
            lo, hi = idx.get_loc(d) - near, idx.get_loc(d) + near
            win = set(idx[max(lo, 0):hi + 1])
            if win & before.get(t, set()):
                hb += 1
            if win & after.get(t, set()):
                ha += 1
                for dd, cats in tag_days.get(t, {}).items():
                    if dd in win:
                        for c in cats:
                            by_type[c] = by_type.get(c, 0) + 1
    return {"window_start": str(window_start.date()), "big_move_days": big, "covered_before": hb, "covered_after": ha,
            "share_before": round(hb / big, 3) if big else np.nan, "share_after": round(ha / big, 3) if big else np.nan,
            "all_days": alld, "share_all_before": round(ab / alld, 3) if alld else np.nan, "share_all_after": round(aa / alld, 3) if alld else np.nan,
            "lift_before": round((hb / big) / (ab / alld), 2) if big and ab else np.nan, "lift_after": round((ha / big) / (aa / alld), 2) if big and aa else np.nan,
            "gate_20pct": "PASSES (>= 20%)" if big and ha / big >= 0.2 else "UNDER 20% -> park direction", "covered_by_tag_type": by_type}


# ---------- unified columns ----------
def edge_weights(cfg: dict) -> tuple[list, list]:
    g = cfg["driver_lab"]["graph"]
    ok = set(settings(cfg)["spill_edge_status"])
    non = set(g.get("non_traded", []))
    sourced, allp = [], []
    for e in g["edges"]:
        if e["src"] in non or e["dst"] in non:
            continue
        allp.append((e["src"], e["dst"]))
        if e["status"] in ok:
            sourced.append((e["src"], e["dst"]))
    return sourced, allp


def build_columns(items: pd.DataFrame, bars: dict, cfg: dict, start: pd.Timestamp | None = None) -> pd.DataFrame:
    """items: ticker, day0, sign (+1/-1/0), dose (>=0 size). One row per ticker-day of the primary window, every column labelled."""
    s = settings(cfg)
    start = pd.Timestamp(start) if start is not None else pd.Timestamp(s["primary_start"])
    cap, w, win, rw = float(s["stack_cap"]), float(s["spill_weight_default"]), int(s["stack_window"]), int(s["range_window"])
    sourced, allp = edge_weights(cfg)

    def neighbours(pairs):
        n = {}
        for a, b in pairs:
            n.setdefault(a, set()).add(b)
            n.setdefault(b, set()).add(a)
        return n
    nb_s, nb_h = neighbours(sourced), neighbours(allp)
    it = items.copy()
    it["day0"] = pd.to_datetime(it["day0"])
    it["signed"] = it["sign"].fillna(0) * it["dose"]
    own = it.groupby(["ticker", "day0"]).agg(anchor_dose=("signed", "sum"), anchor_binary_n=("sign", lambda x: int((x == 0).sum()))).reset_index()
    own_ix = own.set_index(["ticker", "day0"])
    frames = []
    for t, b in bars.items():
        if t == "SPY":
            continue
        d = pd.DataFrame(index=b.index[b.index >= start])
        d["ticker"], d["date"] = t, d.index
        full = b
        rng = full["high"] - full["low"]
        loc = ((full["close"] - full["low"]) / rng.where(rng > 0)).reindex(d.index)
        d["close_loc_proxy"] = loc.values                          # PROXY from daily bars, never intraday tape
        d["close_loc_proxy_lag1"] = ((full["close"] - full["low"]) / rng.where(rng > 0)).shift(1).reindex(d.index).values
        hi, lo = full["high"].rolling(rw, min_periods=60).max(), full["low"].rolling(rw, min_periods=60).min()
        d["range_pos_252"] = ((full["close"] - lo) / (hi - lo).where(hi > lo)).reindex(d.index).values
        a = own_ix.reindex(pd.MultiIndex.from_product([[t], d.index])).droplevel(0)
        d["anchor_dose"] = a["anchor_dose"].fillna(0.0).values
        d["anchor_binary_n"] = a["anchor_binary_n"].fillna(0).astype(int).values
        # stacked dose: sum of own signed doses over the trailing window, saturating
        sm = d["anchor_dose"].rolling(win, min_periods=1).sum()
        d["stack_dose"] = cap * np.tanh(sm / cap)
        d["stack_n"] = (d["anchor_dose"] != 0).astype(int).rolling(win, min_periods=1).sum() + d["anchor_binary_n"].rolling(win, min_periods=1).sum()
        frames.append(d.reset_index(drop=True))
    cols = pd.concat(frames, ignore_index=True)
    sd = it.groupby(["ticker", "day0"])["signed"].sum()
    bn = it[it["sign"] == 0].groupby(["ticker", "day0"]).size()
    def spill(nb, src_series):
        out = np.zeros(len(cols))
        key = pd.MultiIndex.from_arrays([cols["ticker"], cols["date"]])
        ser = pd.Series(0.0, index=key)
        for (t, d0), v in src_series.items():
            for n in nb.get(t, ()):
                if (n, d0) in ser.index:
                    ser[(n, d0)] += w * v
        return ser.values
    cols["spill_dose"] = np.clip(spill(nb_s, sd), -cap, cap)
    cols["spill_dose_hyp"] = np.clip(spill(nb_h, sd), -cap, cap)
    cols["spill_binary_n_hyp"] = spill(nb_h, bn.astype(float) / w)
    cols["spill_binary_n_hyp"] = cols["spill_binary_n_hyp"].round().astype(int)
    return cols


def fixture(cols: pd.DataFrame, ticker: str = "NVDA", date: str | None = None) -> dict:
    """The NVDA worked example: which of the recipe's columns exist for that ticker-day, which are missing (the disagreement is the diagnosis)."""
    d = cols[cols["ticker"] == ticker]
    if d.empty:
        return {"ticker": ticker, "status": "no rows"}
    r = d[d["date"] == pd.Timestamp(date)] if date else d.tail(1)
    if r.empty:
        return {"ticker": ticker, "status": f"no row for {date}; last stored date {d['date'].max().date()}"}
    r = r.iloc[0]
    return {"ticker": ticker, "date": str(r["date"].date()), "signed_headlines": float(r["anchor_dose"]), "stack_dose": round(float(r["stack_dose"]), 2),
            "binary_anchors": int(r["anchor_binary_n"]), "spill_dose_sourced": float(r["spill_dose"]), "spill_dose_hypothesis": float(r["spill_dose_hyp"]),
            "range_pos_252": None if pd.isna(r["range_pos_252"]) else round(float(r["range_pos_252"]), 2),
            "close_loc_proxy_yesterday": None if pd.isna(r["close_loc_proxy_lag1"]) else round(float(r["close_loc_proxy_lag1"]), 2),
            "not_stored": ["intraday tape shape (daily bars only)", "hearing / demand-letter dates unless a headline carried them", "lock-up dates unless a headline carried them"]}


# ---------- Amendment 2: after-publication direction on distinct ticker-days ----------
def post_targets(tags: pd.DataFrame, bars: dict, cfg: dict) -> pd.DataFrame:
    """One row per ticker-day: net sign (mixed/binary-only dropped) and the market-adjusted move measured only AFTER the headline is public."""
    spy = bars.get("SPY")
    rows = []
    d = tags[tags["sign"] != 0].groupby(["ticker", "day0"]).agg(net=("sign", "sum"), timing=("timing", "first"), types=("type", lambda x: sorted(set(x)))).reset_index()
    for r in d.itertuples():
        b = bars.get(r.ticker)
        if b is None or r.net == 0 or pd.Timestamp(r.day0) not in b.index:
            continue
        i = b.index.get_loc(pd.Timestamp(r.day0))

        def ex(a, c, i0, i1):               # stock minus SPY, from price a at i0 to price c at i1
            try:
                st = b[c].iloc[i1] / b[a].iloc[i0] - 1
                mk = spy[c].reindex(b.index).iloc[i1] / spy[a].reindex(b.index).iloc[i0] - 1
                return st - mk
            except Exception:
                return np.nan
        oc = ex("open", "close", i, i)
        nx = ex("close", "close", i, i + 1) if i + 1 < len(b) else np.nan
        post = oc if r.timing in ("before bell", "after bell") else nx          # first clean span from daily bars
        rows.append({"ticker": r.ticker, "day0": r.day0, "sign": float(np.sign(r.net)), "timing": r.timing, "types": r.types, "post": post, "next_close": nx})
    return pd.DataFrame(rows)


def _block_ci(hit: np.ndarray, weeks: np.ndarray, reps: int, seed: int, alpha: float) -> tuple[float, float]:
    rng = np.random.default_rng(seed)
    uw = np.unique(weeks)
    idx = {w: np.where(weeks == w)[0] for w in uw}
    est = np.empty(reps)
    for k in range(reps):
        pick = rng.choice(uw, size=len(uw), replace=True)
        sel = np.concatenate([idx[w] for w in pick])
        est[k] = hit[sel].mean()
    return float(np.quantile(est, alpha / 2)), float(np.quantile(est, 1 - alpha / 2))


def direction_post(pt: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    s = settings(cfg)
    sel = s["selectivity"]
    start = pd.Timestamp(s["primary_start"])
    d = pt[(pd.to_datetime(pt["day0"]) >= start)].copy()
    alpha = float(s["alpha"]) / int(sel["alpha_rows"])
    seed = int(cfg["league"]["bootstrap"]["seed"])
    reps = int(sel["bootstrap_reps"])
    rows = []
    groups = [("pooled", d)] + [(t, d[d["types"].apply(lambda x, t=t: t in x and len(x) == 1)]) for t in sorted({t for ts in d["types"] for t in ts})]
    for name, g in groups:
        for target in ("post", "next_close"):
            x = g[g[target].notna() & (g[target] != 0)]
            n = len(x)
            if n == 0:
                rows.append({"group": name, "target": target, "n_days": 0, "hit": np.nan, "bar": 0.5, "lo": np.nan, "hi": np.nan, "verdict": "THIN"})
                continue
            hit = (np.sign(x[target]) == x["sign"]).to_numpy().astype(float)
            maj = max((np.sign(x[target]) > 0).mean(), (np.sign(x[target]) < 0).mean(), 0.5)
            wk = pd.to_datetime(x["day0"]).dt.to_period("W").astype(str).to_numpy()
            lo, hi = _block_ci(hit, wk, reps, seed, alpha) if n >= 2 else (np.nan, np.nan)
            thin = n < int(s["min_n"])
            v = "THIN" if thin else ("GREEN" if lo > maj else ("RED" if hi < maj or hit.mean() <= maj else "YELLOW"))
            rows.append({"group": name, "target": target, "n_days": n, "hit": round(hit.mean(), 3), "bar": round(float(maj), 3),
                         "lo": round(lo, 3), "hi": round(hi, 3), "verdict": v})
    return pd.DataFrame(rows)


def gate(cov: dict, dp: pd.DataFrame, cfg: dict) -> dict:
    ml = float(settings(cfg)["selectivity"]["min_lift"])
    pooled = dp[(dp["group"] == "pooled") & (dp["target"] == "post")]
    green = bool(len(pooled) and pooled.iloc[0]["verdict"] == "GREEN")
    lift = cov.get("lift_after")
    ok_lift = bool(lift is not None and np.isfinite(lift) and lift >= ml)
    return {"lift_after": lift, "min_lift": ml, "pooled_after_publication_green": green, "lift_ok": ok_lift,
            "verdict": "DIRECTION STAYS ALIVE (both pass)" if green and ok_lift else "PARK DIRECTION (needs GREEN after-publication AND lift >= min)"}


def run(root: Path, cfg: dict) -> dict:
    ev_path = root / "store" / "driver_lab" / "events" / "event_objects.parquet"
    reader = pd.read_parquet(ev_path) if ev_path.exists() else pd.DataFrame(columns=["ticker", "day0"])
    news = load_news(root)
    names = set(news["ticker"]) | set(reader["ticker"]) | {"SPY"}
    sourced, allp = edge_weights(cfg)
    names |= {x for p in allp for x in p}
    bars = {t: b for t in names if (b := LA._bars(root, t)) is not None}
    tags = tag_news(news, bars, cfg)
    tev = tags_as_events(tags, bars, cfg)
    tev = LA.add_tape(LA.sign_dose(tev, cfg), bars) if len(tev) else tev
    s = settings(cfg)
    window_start = max(pd.Timestamp(s["primary_start"]), pd.to_datetime(news["time"]).min().tz_localize(None).normalize()) if len(news) else pd.Timestamp(s["primary_start"])
    reader_t = LA.add_tape(LA.sign_dose(reader, cfg), bars) if len(reader) else reader
    cov = coverage_compare(root, reader[["ticker", "day0"]], tev, bars, cfg, window_start)
    both = pd.concat([reader_t, tev], ignore_index=True)
    items = pd.concat([
        reader_t[reader_t["sign"].notna()].assign(dose=lambda d: d["dose"].abs())[["ticker", "day0", "sign", "dose"]] if len(reader_t) else None,
        tev.assign(dose=lambda d: d["dose"].abs())[["ticker", "day0", "sign", "dose"]] if len(tev) else None], ignore_index=True)
    jc = s["join_columns"]
    cols = build_columns(items.assign(sign=items["sign"].fillna(0)), bars, cfg, start=pd.Timestamp(jc["from"]))
    tab = root / cfg["paper_desk"]["day"]["table_file"]
    if tab.exists():                                   # AI-only: the joined row covers the day-cell table's names (plus the named pillars), nothing else
        keep = set(pd.read_parquet(tab, columns=["ticker"])["ticker"].unique()) | set(s["pillars"]["named"])
        cols = cols[cols["ticker"].isin(keep)].reset_index(drop=True)
    first = pd.to_datetime(news["time"]).min().tz_localize(None).normalize() if len(news) else pd.Timestamp.max
    cols["tag_missing"] = (pd.to_datetime(cols["date"]) < first).astype(int)       # headlines only start here; before that the tag part is missing, not zero
    pt = post_targets(tags, bars, cfg)
    dpost = direction_post(pt, cfg) if len(pt) else pd.DataFrame()
    return {"post_days": pt, "direction_post": dpost, "gate": gate(cov, dpost, cfg) if len(dpost) else {}, "tags": tags, "tag_events": tev, "coverage": cov, "direction_tags": LA.direction(tev, cfg, "2026") if len(tev) else pd.DataFrame(),
            "direction_both": LA.direction(both, cfg, "2026") if len(both) else pd.DataFrame(),
            "types": LA.headline_types(tev, cfg) if len(tev) else pd.DataFrame(), "columns": cols, "fixture": fixture(cols, "NVDA"),
            "news": {"files": int(news["ticker"].nunique()) if len(news) else 0, "headlines": len(news),
                     "first": str(pd.to_datetime(news["time"]).min()) if len(news) else None, "last": str(pd.to_datetime(news["time"]).max()) if len(news) else None}}


def report_md(res: dict) -> str:
    f = lambda d: "```\n" + d.to_string(index=False) + "\n```" if len(d) else "(none)"
    c = res["coverage"]
    tagc = res["tags"].groupby(["type", "sign"]).agg(ticker_days=("ticker", "size"), headlines=("n_headlines", "sum")).reset_index() if len(res["tags"]) else pd.DataFrame()
    return "\n".join(["# Keyword tags + unified anchor columns (measurement only, $0)", "", f"News read: {res['news']}", "",
                      "## Tags found", f(tagc), "", "## Anchor coverage (same window before and after)", str(c), "",
                      "## Amendment 2: direction after the headline is public, one row per ticker-day, weekly-block bootstrap", f(res["direction_post"]), "", "## Gate", str(res["gate"]), "",
                      "## (b) Amendment 1 as run (first trial; rows are not distinct days, moves may pre-date the headline)", f(res["direction_tags"]), "",
                      "## (b) Direction, reader events + tags, 2026", f(res["direction_both"]), "",
                      "## (c) Headline types from tags", f(res["types"]), "",
                      "## NVDA fixture (columns the app has vs the desk recipe)", str(res["fixture"]), ""])
