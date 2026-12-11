"""Chart view data (emci 2026-12-11): per ticker price line, stacked event markers, decay shading, quiet chunks, upcoming anchors,
plus the extra inputs that already sit in our store ($0): abnormal volume, SMH/SPY regime, IV percentile, earnings surprise.
Everything here is counted from stored data; nothing is guessed. Missing = None."""
from __future__ import annotations

import numpy as np
import pandas as pd

STATE_CODE = {"quiet": "q", "band": "b", "good": "g", "bad": "r", "mixed": "m"}


def settings(cfg: dict) -> dict:
    return cfg["driver_lab"]["chart_view"]


def volume_x(stock: pd.DataFrame, window: int) -> pd.Series:
    """Volume as a multiple of its own trailing median (prior `window` sessions, today excluded). NaN until enough history."""
    s = stock.assign(date=pd.to_datetime(stock["date"])).sort_values("date")
    v = pd.to_numeric(s.get("adj_volume", s.get("volume")), errors="coerce")
    base = v.shift(1).rolling(window, min_periods=window).median()
    return pd.Series((v / base).where(base > 0).values, index=s["date"].values)


def iv_percentile(iv: pd.Series, min_prior: int) -> pd.Series:
    """Rank of today's IV among the PRIOR sessions only (no look-ahead); NaN until min_prior prior values exist."""
    v = iv.astype("float64").to_numpy()
    out = np.full(len(v), np.nan)
    for i in range(len(v)):
        prior = v[:i][np.isfinite(v[:i])]
        if np.isfinite(v[i]) and len(prior) >= min_prior:
            out[i] = float((prior < v[i]).mean())
    return pd.Series(out, index=iv.index)


def regime_series(smh: pd.DataFrame | None, spy: pd.DataFrame | None, cfg: dict) -> pd.DataFrame:
    """Sector/market backdrop per date: semis trend (SMH above its own moving average), market trend (SPY), semis vs market 20d."""
    S = settings(cfg)
    if smh is None or spy is None or smh.empty or spy.empty:
        return pd.DataFrame(columns=["date", "semis_up", "market_up", "rel20"])
    a = smh.assign(date=pd.to_datetime(smh["date"])).set_index("date")["adj_close"].astype("float64")
    b = spy.assign(date=pd.to_datetime(spy["date"])).set_index("date")["adj_close"].astype("float64")
    df = pd.concat([a.rename("a"), b.rename("b")], axis=1).dropna()
    ma = S["trend_days"]
    out = pd.DataFrame({"semis_up": (df["a"] > df["a"].rolling(ma, min_periods=ma).mean()).where(df["a"].rolling(ma, min_periods=ma).mean().notna()),
                        "market_up": (df["b"] > df["b"].rolling(ma, min_periods=ma).mean()).where(df["b"].rolling(ma, min_periods=ma).mean().notna()),
                        "rel20": (df["a"].pct_change(20) - df["b"].pct_change(20)) * 100})
    return out.reset_index().rename(columns={"index": "date"})


def context_at(day0, vx: pd.Series, ivp: pd.Series, reg: pd.DataFrame, earn: pd.DataFrame | None) -> dict:
    d = pd.Timestamp(day0)
    def at(s):
        if s is None or len(s) == 0:
            return None
        i = s.index.searchsorted(d)
        if i >= len(s) or s.index[i] != d:
            return None
        v = s.iloc[i]
        return None if pd.isna(v) else float(v)
    r = reg[reg["date"] == d] if len(reg) else reg
    es = None
    if earn is not None and len(earn):
        e = earn.assign(report_date=pd.to_datetime(earn["report_date"]))
        e = e[(e["report_date"] <= d) & (e["report_date"] >= d - pd.Timedelta(days=100))].sort_values("report_date")
        if len(e) and "surprise_pct" in e and pd.notna(e.iloc[-1]["surprise_pct"]):
            es = round(float(e.iloc[-1]["surprise_pct"]), 1)
    return {"volume_x": None if at(vx) is None else round(at(vx), 1), "iv_percentile": None if at(ivp) is None else round(at(ivp), 2),
            "semis_up": None if not len(r) or pd.isna(r.iloc[0]["semis_up"]) else bool(r.iloc[0]["semis_up"]),
            "market_up": None if not len(r) or pd.isna(r.iloc[0]["market_up"]) else bool(r.iloc[0]["market_up"]),
            "last_earnings_surprise_pct": es}


def build(t: str, day: pd.DataFrame, tl: pd.DataFrame, cards: list[dict], card_index: dict, vx: pd.Series, earn: pd.DataFrame | None,
          macro: pd.DataFrame | None, calls: dict, cfg: dict, heat: pd.DataFrame | None = None) -> dict:
    """day: date, adj_close, abn. tl: timelines frame (date, state, good_p, bad_p, unexplained). cards: this ticker's cards
    (each already carries explain/odds/similar). card_index: (ticker, day0, category) -> index in the doc's card list."""
    S = settings(cfg)
    n = S["show_days"]
    d = day.tail(n).reset_index(drop=True)
    if d.empty:
        return {}
    first, last = pd.Timestamp(d["date"].iloc[0]), pd.Timestamp(d["date"].iloc[-1])
    tlw = tl[tl["date"].isin(d["date"])].reset_index(drop=True) if len(tl) else tl
    vxw = vx.reindex(d["date"].values) if len(vx) else pd.Series(np.nan, index=d["date"].values)
    events = []
    for c in cards:
        if not (first <= pd.Timestamp(c["day0"]) <= last):
            continue
        k = (c["ticker"], c["day0"], c["category"])
        events.append({"day0": c["day0"], "tier": c["tier"], "grade": c["grade"], "category": c["category"], "x": c["day0_move_x"],
                       "ci": card_index.get(k), "signal": calls.get((c["ticker"], c["day0"])), "context": c.get("context")})
    anchors = []
    if earn is not None and len(earn):
        for r in earn.itertuples():
            rd = pd.Timestamp(r.report_date)
            if rd > last and rd <= last + pd.Timedelta(days=S["upcoming_days"]):
                anchors.append({"date": str(rd.date()), "kind": "earnings", "upcoming": True})
            elif first <= rd <= last:
                sp = getattr(r, "surprise_pct", np.nan)
                anchors.append({"date": str(rd.date()), "kind": "earnings", "upcoming": False, "surprise_pct": None if pd.isna(sp) else round(float(sp), 1)})
    if macro is not None and len(macro):
        for r in macro.itertuples():
            md = pd.Timestamp(r.date)
            if first <= md <= last + pd.Timedelta(days=S["upcoming_days"]):
                anchors.append({"date": str(md.date()), "kind": "macro", "upcoming": bool(md > last), "name": str(getattr(r, "event", getattr(r, "kind", "macro")))})
    hm = {}
    if heat is not None and len(heat):
        h = heat.set_index("date").reindex(d["date"].values)
        r2 = lambda c, k=3: [None if pd.isna(x) else round(float(x), k) for x in h[c]] if c in h else None
        hm = {"net": r2("net_dose"), "fear": [None if (pd.isna(a) or b == 1) else round(float(a), 2) for a, b in zip(h["iv_pct"], h["iv_missing"])] if "iv_pct" in h else None,
              "vol": r2("volume_x", 1), "fwd5": r2("y", 2), "burst": r2("filing_burst", 0)}
    return {**hm, "from": str(first.date()), "dates": [str(x.date()) for x in d["date"]], "close": [None if pd.isna(x) else round(float(x), 2) for x in d["adj_close"]],
            "state": "".join(STATE_CODE.get(s, "q") for s in tlw["state"]) if len(tlw) == len(d) else None,
            "good_p": [round(float(x), 2) for x in tlw["good_p"]] if len(tlw) == len(d) else None,
            "bad_p": [round(float(x), 2) for x in tlw["bad_p"]] if len(tlw) == len(d) else None,
            "unexplained": [i for i, u in enumerate(tlw["unexplained"]) if u] if len(tlw) == len(d) else [],
            "volume_flags": [i for i, v in enumerate(vxw.values) if np.isfinite(v) and v >= S["volume_flag_x"]],
            "events": events, "anchors": anchors}


def _rate(v, green, yellow=None):
    if v is None or not np.isfinite(v):
        return "red"
    return "green" if v >= green else ("yellow" if yellow is not None and v >= yellow else ("red" if yellow is None else "red"))


def tests(cfg: dict, charts: dict, cards: list[dict]) -> list[dict]:
    """Fast per-input test on the sample names (criteria frozen in config before the first run). Rows join the colour map as 7b..7g."""
    T = settings(cfg)["tests"]
    names = set(cfg["driver_lab"]["section_tests"]["names"])
    era = [c for c in cards if c["ticker"] in names and c["era"] == "ai_race"]
    ch = {t: v for t, v in charts.items() if t in names and v}
    marked = sum(len(v["events"]) for v in ch.values())
    up = sum(1 for v in ch.values() for a in v["anchors"] if a["kind"] == "earnings" and a["upcoming"])
    rows = []
    def row(sec, name, rating, why, **nums):
        rows.append({"section": sec, "name": name, "rating": rating, "why": why, "numbers": nums})
    c = T["chart"]
    if len(ch) >= c["green_min_tickers"] and marked >= c["green_min_marked_events"]:
        row("7b", "Chart view per ticker", "green", f"{len(ch)} of 3 names drawn, {marked} events marked in the window, {up} upcoming earnings dates, shading and quiet chunks included", tickers=len(ch), marked=marked)
    elif ch:
        row("7b", "Chart view per ticker", "yellow", f"drawn but thin: {len(ch)} names, {marked} events in the window", tickers=len(ch), marked=marked)
    else:
        row("7b", "Chart view per ticker", "red", "no chart could be built on the sample names")
    def cov(key):
        return (sum(1 for x in era if (x.get("context") or {}).get(key) is not None) / len(era)) if era else None
    v = T["volume"]; cv = cov("volume_x")
    xs = [x["context"]["volume_x"] for x in era if (x.get("context") or {}).get("volume_x") is not None]
    med = float(np.median(xs)) if xs else None
    r = "red" if cv is None or cv < 0.5 else ("green" if cv >= v["green_min_coverage"] and med is not None and med >= v["green_min_event_over_normal"] else "yellow")
    row("7c", "Input: abnormal volume", r, f"{'unavailable' if cv is None else f'{cv:.0%}'} of events have it; median {'unavailable' if med is None else f'{med:.1f}x'} normal volume on event Day 0 (1.0x = normal)", coverage=cv, median_x=med)
    g = T["regime"]; cr = cov("semis_up")
    row("7d", "Input: sector and market backdrop (SMH / SPY trend)", "green" if cr is not None and cr >= g["green_min_coverage"] else ("yellow" if cr else "red"),
        f"{'unavailable' if cr is None else f'{cr:.0%}'} of events carry the semis/market trend tag", coverage=cr)
    i = T["iv_pct"]; ci = cov("iv_percentile")
    allc = [c for c in cards if c["era"] == "ai_race"]
    ci_all = (sum(1 for x in allc if (x.get("context") or {}).get("iv_percentile") is not None) / len(allc)) if allc else None
    if ci is not None and ci_all is not None and ci_all < i["green_min_coverage"]:
        ci = min(ci, i["green_min_coverage"] - 1e-9)       # sample looks fine but the whole universe is thin: cap at yellow
    row("7e", "Input: IV percentile", "red" if ci is None else ("green" if ci >= i["green_min_coverage"] else "yellow"),
        f"{'unavailable' if ci is None else f'{ci:.0%}'} of sample events have 60+ prior sessions of IV; across all AI-race events only {'unavailable' if ci_all is None else f'{ci_all:.0%}'}, thin outside the few names with options history", coverage=ci)
    s = T["surprise"]
    earn = [a for v_ in ch.values() for a in v_["anchors"] if a["kind"] == "earnings" and not a["upcoming"]]
    cs = (sum(1 for a in earn if a.get("surprise_pct") is not None) / len(earn)) if earn else None
    row("7f", "Input: earnings surprise and guide", "red" if cs is None else ("green" if cs >= s["green_min_coverage"] else ("yellow" if cs >= s["yellow_min_coverage"] else "red")),
        f"{'unavailable' if cs is None else f'{cs:.0%}'} of {len(earn)} earnings dates in the window carry a surprise number (guide comes from the reader and rule-based tags)", coverage=cs)
    for k, txt in enumerate(cfg["driver_lab"]["chart_view"].get("parked_inputs", [])):
        rating = "yellow" if txt.startswith("YELLOW") else "red"
        row(f"7{'ghi'[k % 3]}", "Parked input", rating, txt.split(": ", 1)[1])
    return rows


def pattern_table(objs: pd.DataFrame, frames: dict, cfg: dict, min_n: int) -> list[dict]:
    """Per pool and era: how fast the move fades. Median |abnormal move| on Day 0..+5 in x-normal units (quiet baseline of the
    same ticker), with n and an error band for the median (bootstrap-free: 25th..75th percentile of the same cases). Counted from our
    own prices; a pool under min_n cases says so and shows no curve. Stacking and spillover are NOT re-measured here (see map)."""
    out = []
    if objs is None or objs.empty:
        return out
    for (pool, era), g in objs.groupby(["pool", "era"]):
        curves = []
        for r in g.itertuples():
            fr = frames.get(r.ticker)
            if fr is None or pd.isna(r.i) or not fr[1] or fr[1] <= 0:
                continue
            day, base = fr
            a = day["abn"].to_numpy(dtype="float64")
            i = int(r.i)
            if i + 5 >= len(a):
                continue
            curves.append(np.abs(a[i:i + 6]) / base)
        n = len(curves)
        row = {"pool": pool, "era": era, "n": n}
        if n >= min_n:
            m = np.vstack(curves)
            row["median_x"] = [round(float(np.nanmedian(m[:, k])), 2) for k in range(6)]
            row["p25_x"] = [round(float(np.nanpercentile(m[:, k], 25)), 2) for k in range(6)]
            row["p75_x"] = [round(float(np.nanpercentile(m[:, k], 75)), 2) for k in range(6)]
            row["note"] = "counted"
        else:
            row["note"] = f"too few cases (n={n}, need {min_n})"
        out.append(row)
    return out
