"""Morning board read + structure document (Phase 1, emci 2026-12-14). Understanding first: who is doing what to whom, before the bell, in plain English.
No trade call, no model call, $0. Inputs are stored data only (stored prices, stored Finnhub headlines, the earnings calendar, manual anchors).
Logged: markdown + one JSON line per run with made_at, so a read can be checked against what happened."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import league_anchor as LA
from . import league_live as LV
from . import league_audit as AU
from . import league_calendar as LC
from . import league_prop as LP
from . import league_tags as LT


def land(day: pd.Timestamp, timing: str, idx: pd.DatetimeIndex) -> pd.Timestamp:
    """Session the effect lands on. After the bell / weekend = next session; a day beyond the stored bars uses the business-day calendar."""
    day = pd.Timestamp(day).normalize()
    after = timing == "after bell"
    i = idx.searchsorted(day, side="right" if after else "left")
    if i < len(idx):
        return idx[i]
    d = day + pd.offsets.BDay(1 if after else 0)
    return pd.Timestamp(d)


def roles(wts: pd.DataFrame, pillars: list[str], rank: pd.DataFrame, edges: list[dict], cfg: dict, thin: list[str]) -> list[dict]:
    S = cfg["league"]["anchor"]["pillars"]["roles"]
    hub, clu = int(S["hub_min_names"]), int(S["cluster_min_names"])
    deg = {}
    for e in edges:
        for k in (e["src"], e["dst"]):
            deg[k] = deg.get(k, 0) + 1
    out = []
    rk = rank.set_index("ticker") if len(rank) else pd.DataFrame()
    for p in pillars:
        if p in thin or p not in set(wts["pillar"]) if len(wts) else True:
            out.append({"ticker": p, "role": "watchlist (too few big days)", "names_reached": 0, "edges": deg.get(p, 0)})
            continue
        w = wts[(wts["pillar"] == p) & (wts["weight"] != 0)].sort_values("weight", ascending=False)
        n = len(w)
        role = "complex hub" if n >= hub else ("cluster driver" if n >= clu else "watch (little measurable reach)")
        allp = wts[wts["pillar"] == p]
        out.append({"ticker": p, "role": role, "names_reached": n, "names_reached_raw": int((allp["same_lo_raw"] > 0.5).sum()) if "same_lo_raw" in allp else None, "names_reached_smh": int((allp["same_lo_smh"].fillna(0) > 0.5).sum()) if "same_lo_smh" in allp else None, "edges": deg.get(p, 0), "complex_move_on_big_days": None if p not in rk.index else float(rk.loc[p, "complex_signed_on_big"]),
                    "big_days": None if p not in rk.index else int(rk.loc[p, "big_days"]),
                    "top_names": [{"name": r.name, "weight": round(float(r.weight), 2)} for r in w.head(6).itertuples()]})
    return out


def items_today(cal: pd.DataFrame, tags: pd.DataFrame, idx_by: dict, cfg: dict) -> pd.DataFrame:
    s = cfg["league"]["anchor"]
    rows = []
    for r in cal.itertuples():
        idx = idx_by.get(r.ticker, pd.DatetimeIndex([]))
        rows.append({"ticker": r.ticker, "day0": land(r.date, r.timing, idx), "sign": float(r.sign), "dose": 0.5, "kind": "earnings" if r.source != "manual" else "manual anchor",
                     "timing": r.timing, "note": r.note, "source": r.source})
    for r in tags.itertuples():
        rows.append({"ticker": r.ticker, "day0": pd.Timestamp(r.day0), "sign": float(r.sign), "dose": float(s["news_tag_dose"]) * float(getattr(r, "trust", 1.0)), "kind": r.type, "timing": r.timing, "note": r.headline[:140], "source": "finnhub headline"})
    return pd.DataFrame(rows, columns=["ticker", "day0", "sign", "dose", "kind", "timing", "note", "source"])


def recent_tags(root: Path, cfg: dict, bars: dict, now: pd.Timestamp, keep: set[str]) -> pd.DataFrame:
    s = cfg["league"]["anchor"]
    news = LV.load_news_all(root, cfg)
    if news.empty:
        return pd.DataFrame(columns=["ticker", "day0", "type", "sign", "timing", "headline"])
    news = news[news["ticker"].isin(keep)]
    news = news[pd.to_datetime(news["time"], utc=True) >= now - pd.Timedelta(hours=int(cfg["league"]["anchor"]["morning"]["look_back_hours"]))]
    rules = LT.compile_rules(cfg)
    al = LV.aliases(root, cfg)                                    # None unless live.relevance (dial): then a headline that never names the company is dropped
    wt = set(s["live"].get("word_tickers", []))
    rows = []
    for r in news.itertuples():
        types = LT.tag_headline(r.headline, rules)
        if not types or not LV.relevance(r.ticker, r.headline, al, wt):
            continue
        tm = LT.timing_of(pd.Timestamp(r.time), cfg)
        et = pd.Timestamp(r.time).tz_convert(s["market_tz"]).tz_localize(None)
        d0 = land(et.normalize(), tm, bars[r.ticker].index if r.ticker in bars else pd.DatetimeIndex([]))
        for k in types:
            rows.append({"ticker": r.ticker, "day0": d0, "type": k, "sign": rules[k][0], "timing": tm, "headline": r.headline})
    d = pd.DataFrame(rows, columns=["ticker", "day0", "type", "sign", "timing", "headline"])
    return d.drop_duplicates(["ticker", "day0", "type"]) if len(d) else d


def sentence(name: str, r: dict) -> str:
    bits = []
    if r["own"]:
        bits.append("own news: " + "; ".join(r["own"]))
    if r["from_pillars"]:
        what = "signed dose" if abs(r["prop_dose"]) > 0 else "size flag only, direction abstains"
        bits.append(f"{what} from {', '.join(r['from_pillars'])} (signed {r['prop_dose']:+.2f}, size flag {r['prop_binary']:.2f})")
    if r["stack"] is not None and abs(r["stack"]) > 0:
        bits.append(f"stacked dose {r['stack']:+.2f}")
    if r["range_pos"] is not None:
        bits.append(f"sits at {r['range_pos']:.0%} of its 52-week range" + (" (near the bottom)" if r["range_pos"] <= 0.1 else (" (near the top)" if r["range_pos"] >= 0.9 else "")))
    bits.append(f"IV percentile {r['iv_pct']:.0%} (as of {r['iv_date']})" if r["iv_pct"] is not None else "IV percentile not stored")
    return f"**{name}**: " + "; ".join(bits) + "."


def _guess_board(root: Path, cfg: dict) -> dict | None:
    f = root / cfg["league"]["out_dir"] / "guess_board.json"
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
    except ValueError:
        return None


def build(root: Path, cfg: dict, now: pd.Timestamp | None = None) -> dict:
    from . import universe as UNI
    now = now if now is not None else pd.Timestamp.now(tz="UTC")
    S = cfg["league"]["anchor"]
    P, M = S["pillars"], S["morning"]
    tab = root / cfg["paper_desk"]["day"]["table_file"]
    tdf = pd.read_parquet(tab, columns=["ticker", "date", "iv_pct", "iv_missing"])
    keep = (set(tdf["ticker"]) | set(P["named"])) & (UNI.shown(cfg) | set(P["named"]) | set(tdf["ticker"]))
    abn, smh = AU._wide(root, sorted(keep), P["start"])
    layers = LP.layer_map(root, cfg)
    pillars = [p for p in P["named"] if p in abn]
    wts = LP.pair_weights(abn, smh, pillars, cfg, layers)
    bars = {t: b for t in abn.columns if (b := LA._bars(root, t)) is not None}
    idx_by = {t: b.index for t, b in bars.items()}
    today_et = pd.Timestamp(now.tz_convert(S["market_tz"]).date())
    cal = LC.upcoming(root, cfg, keep, today_et, days=2)
    tags = recent_tags(root, cfg, bars, now, keep)
    items = items_today(cal, tags, idx_by, cfg)
    from . import league_decay as LD
    dec = LD.load(root, cfg)                                       # measured per-type fade (league --task decay); no file or too few cases = factor 1.0
    if dec and len(items):
        ages = [max(int(np.busday_count(pd.Timestamp(d).date(), today_et.date())), 0) for d in items["day0"]]
        items["dose"] = [float(dose) * LD.weight(dec, k, a) for dose, k, a in zip(items["dose"], items["kind"], ages)]
    prop = LP.propagate(items[items["ticker"].isin(pillars)][["ticker", "day0", "sign", "dose"]], wts, bars)
    cap = float(S["stack_cap"])
    iv = tdf[tdf["iv_missing"] == 0].sort_values("date").groupby("ticker").last()
    names = {}

    def row(t):
        return names.setdefault(t, {"own": [], "own_signed": 0.0, "from_pillars": [], "prop_dose": 0.0, "prop_binary": 0.0, "lands": set()})
    for r in items.itertuples():
        x = row(r.ticker)
        x["own"].append(f"{r.kind.replace('_', ' ')} ({'binary, direction unknown' if r.sign == 0 else ('good' if r.sign > 0 else 'bad')}, {r.timing}, lands {pd.Timestamp(r.day0).date()})")
        x["own_signed"] += r.sign * r.dose
        x["lands"].add(str(pd.Timestamp(r.day0).date()))
    for r in prop.itertuples():
        x = row(r.ticker)
        x["prop_dose"] += r.prop_dose
        x["prop_binary"] += r.prop_binary
        x["from_pillars"] += [p for p in r.from_pillars.split(",") if p not in x["from_pillars"]]
        x["lands"].add(str(pd.Timestamp(r.day0).date()))
    extremes: dict[str, float] = {}
    for t, b in bars.items():
        hi, lo = b["high"].rolling(int(S["range_window"]), min_periods=60).max().iloc[-1], b["low"].rolling(int(S["range_window"]), min_periods=60).min().iloc[-1]
        pos = float((b["close"].iloc[-1] - lo) / (hi - lo)) if hi > lo else None
        ext = pos is not None and (pos <= float(M["range_extreme"]) or pos >= 1 - float(M["range_extreme"]))
        if ext:
            extremes[t] = pos
        if t in names:
            x = row(t)
            x["range_pos"], x["last_bar"] = pos, str(b.index[-1].date())
    show = sorted(extremes, key=lambda t: min(extremes[t], 1 - extremes[t]))[:int(M["range_extreme_show"])]
    for t in show:
        row(t)["range_pos"] = extremes[t]
    lows = sum(v <= float(M["range_extreme"]) for v in extremes.values())
    highs = sum(v >= 1 - float(M["range_extreme"]) for v in extremes.values())
    out = {}
    for t, x in names.items():
        x.setdefault("range_pos", None)
        stack = cap * np.tanh((x["own_signed"] + x["prop_dose"]) / cap) if (x["own_signed"] or x["prop_dose"]) else 0.0
        out[t] = {**x, "stack": float(stack), "lands": sorted(x["lands"]), "iv_pct": float(iv.loc[t, "iv_pct"]) if t in iv.index else None,
                  "iv_date": str(pd.Timestamp(iv.loc[t, "date"]).date()) if t in iv.index else None}
        out[t]["text"] = sentence(t, out[t])
    order = sorted(out, key=lambda t: (-(t in pillars), -(abs(out[t]["prop_dose"]) + out[t]["prop_binary"] + abs(out[t]["own_signed"])), t))
    rk = AU.pillar_ranking(abn, smh, [], cfg, named=pillars)["ranking"] if len(abn) else pd.DataFrame()
    cards = {}
    try:
        cp = root / "reports" / "event_cards.json"
        cards = json.loads(cp.read_text()) if cp.exists() else {}
    except Exception:
        cards = {}
    edges = ((cards or {}).get("graph") or {}).get("edges", [])
    thin = [p for p in pillars if p not in set(wts["pillar"])] if len(wts) else list(pillars)
    ro = roles(wts, pillars, rk, edges, cfg, thin)
    anchors = [{"ticker": r.ticker, "date": str(pd.Timestamp(r.date).date()), "timing": r.timing, "source": r.source, "note": r.note, "binary": r.sign == 0} for r in cal.itertuples()]
    timeline = None
    calendar = None
    try:
        from . import league_timeline as TL
        from .clean_options import read_options
        news_all0 = LV.load_news_all(root, cfg)
        tags_all = LT.tag_news(news_all0, bars, cfg) if len(news_all0) else pd.DataFrame(columns=["ticker", "day0", "type", "sign", "timing"])
        spy_b = LA._bars(root, "SPY")
        timeline = TL.build_timeline(root, cfg, now, {**bars, **({"SPY": spy_b} if spy_b is not None else {})}, wts, pillars, cal, tags_all, tags, read_options)
        try:
            from . import league_critical as CR
            calendar = CR.build(root, cfg, now, {**bars, **({"SPY": spy_b} if spy_b is not None else {})}, wts, pillars, keep, tags_all, read_options, today_et)
        except Exception as e:                    # the critical-dates board never takes the morning read down; the reason is printed on the page
            calendar = {"error": f"{type(e).__name__}: {e}"}
    except Exception as e:                        # the board never fails because the scenario layer could not be built; the reason is printed on the page
        timeline = {"error": f"{type(e).__name__}: {e}"}
    state_lines, window_flags = {}, []
    if S.get("windows", {}).get("enabled", False):                       # dial (off): state line + display-only window flags per stock
        from . import league_windows as LW
        for t in sorted(set(out) | (set(bars) & UNI.shown(cfg))):          # EVERY name on the board gets a state line, with or without news today
            x = out.get(t)
            if x is None:
                b = bars[t]
                hi, lo = b["high"].rolling(int(S["range_window"]), min_periods=60).max().iloc[-1], b["low"].rolling(int(S["range_window"]), min_periods=60).min().iloc[-1]
                x = {"stack": 0.0, "range_pos": float((b["close"].iloc[-1] - lo) / (hi - lo)) if hi > lo else None,
                     "iv_pct": float(iv.loc[t, "iv_pct"]) if t in iv.index else None, "iv_date": str(pd.Timestamp(iv.loc[t, "date"]).date()) if t in iv.index else None}
            state_lines[t] = LW.state_line(t, x, LW.size_row(root, cfg, t), cfg)
            if t in out:
                window_flags += LW.flags(t, x, ((timeline or {}).get("by_ticker") or {}).get(t), cfg, str(today_et.date()))
    last_bar = max((b.index[-1] for b in bars.values()), default=None)
    news_all = LV.load_news_all(root, cfg)
    news_end = pd.to_datetime(news_all["time"], utc=True).max() if len(news_all) else None
    et_now = now.tz_convert(S["market_tz"])
    before_bell = et_now.strftime("%H:%M") < S["bell_open"] and et_now.weekday() < 5
    fresh = [f"Prices, 52-week position and IV are as of {last_bar.date() if last_bar is not None else 'unknown'}.",
             f"Newest stored headline: {str(news_end)[:16] if news_end is not None else 'none'} UTC" + (" (STALE: today's headlines are not in this read, so a quiet tag list means nothing)" if news_end is None or (now - news_end) > pd.Timedelta(hours=int(M["look_back_hours"]) + 24) else "") + "."]
    return {"made_at": str(now), "made_et": et_now.strftime("%H:%M"), "before_bell": bool(before_bell), "freshness": fresh,
            "breadth": {"names_checked": len(bars), "near_52w_low": int(lows), "near_52w_high": int(highs)}, "other_extremes_not_listed": max(len(extremes) - len(show), 0), "board_date": str(today_et.date()), "universe": len(keep), "pillars": ro, "anchors": anchors, "headline_tags_24h": len(tags),
            "timeline": timeline, "calendar": calendar, "pipes": __import__("crowd_data.league_live", fromlist=["health"]).health(root, cfg, now), "knobs": __import__("crowd_data.league_tiers", fromlist=["knobs"]).knobs(cfg), "names": {t: out[t] for t in order}, "order": order, "no_trade_call": True, "state_lines": state_lines, "flags": window_flags, "guess_board": _guess_board(root, cfg),
            "read": [out[t]["text"] for t in order][:40],
            "notes": ["Binary anchors dose SIZE; direction abstains (never forced to a sign).", "Weights are measured on each pillar's big days, adjusted against the name's layer peers excluding the pillar.",
                      "Manual anchors are typed by hand and labelled; the Finnhub earnings calendar fills in once its key is set."]}


def to_md(doc: dict) -> str:
    L = [f"# Morning board read for {doc['board_date']} (made {doc['made_at'][:16]} UTC = {doc['made_et']} ET, " + ("before the bell" if doc["before_bell"] else "NOT before the bell: made during or after the session") + ", paper only, no trade call)", ""]
    L += ["## Freshness", ""] + ["- " + f for f in doc["freshness"]]
    L += [f"- Breadth: {doc['breadth']['near_52w_low']} of {doc['breadth']['names_checked']} names within the bottom 10% of their 52-week range, {doc['breadth']['near_52w_high']} within the top 10% (most extreme listed below, {doc['other_extremes_not_listed']} more not listed).", ""]
    L += ["## Pillars as measured", ""] + [f"- **{p['ticker']}**: {p['role']}, reaches {p['names_reached']} names (leave-one-out peers; raw {p.get('names_reached_raw', '?')}, vs SMH {p.get('names_reached_smh', '?')}); edges in the graph {p['edges']}" + (f"; top: {', '.join(n['name'] + ' ' + str(n['weight']) for n in p.get('top_names', []))}" if p.get("top_names") else "") for p in doc["pillars"]]
    L += ["", "## Today's and tonight's anchors", ""] + ([f"- {a['ticker']} {a['date']} {a['timing']} ({'binary' if a['binary'] else 'signed'}, {a['source']}): {a['note']}" for a in doc["anchors"]] or ["- none stored for the next two days"])
    if doc.get("state_lines"):
        L += ["", "## State of each stock (display only; size first, direction 50/50)", ""] + ["- " + v for v in doc["state_lines"].values()]
    if doc.get("flags"):
        L += ["", "## Window flags (display only, paper only, graded at the close; no call/put lean)", ""] + ["- " + f["ticker"] + " " + f["text"] for f in doc["flags"]]
    L += ["", f"Headline tags in the last 24 hours: {doc['headline_tags_24h']}.", "", "## The board, name by name", ""] + (["- " + t for t in doc["read"]] or ["- nothing flagged"])
    tl = doc.get("timeline") or {}
    if tl.get("by_ticker"):
        L += ["", "## Timelines and scenarios (good / bad / wait; both doors always shown, the call is yours)", ""]
        for t, v in tl["by_ticker"].items():
            L += [f"### {t}" + (f"  WAIT DAYS: {', '.join(v['wait_days'])}" if v.get("wait_days") else "")] + ["- " + e["text"] for e in v["events"]]
            if v["stack"]:
                k = v["stack"]
                L += [f"- **Stacked, next {tl['window_sessions']} sessions ({k['events']} events):** expected {k['expected']:+.1f}%, middle half {k['p25']:+.1f}% to {k['p75']:+.1f}%, worst {k['worst']:+.1f}%, best {k['best']:+.1f}% ({k['combinations']} door combinations; {k['assumes']})."]
            L += [""]
    elif tl.get("error"):
        L += ["", f"## Timelines: not built ({tl['error']})"]
    L += ["", "## Notes", ""] + ["- " + n for n in doc["notes"]]
    return "\n".join(L) + "\n"


def cli(root: Path, cfg: dict) -> str:
    doc = build(root, cfg)
    out = root / cfg["league"]["anchor"]["morning"]["out_dir"]
    out.mkdir(parents=True, exist_ok=True)
    md = to_md(doc)
    (out / f"{doc['board_date']}.md").write_text(md, encoding="utf-8")
    with open(out / "morning_log.jsonl", "a", encoding="utf-8") as f:           # append-only log: what the board said before the bell
        f.write(json.dumps({k: doc[k] for k in ("made_at", "board_date", "before_bell", "pillars", "anchors", "headline_tags_24h", "names", "flags")}, default=str) + "\n")
    rep = root / "reports"
    rep.mkdir(exist_ok=True)
    (rep / "league_structure.json").write_text(json.dumps(doc, default=str))   # picked up by the Event Desk page
    return md
