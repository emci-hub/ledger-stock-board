"""The Today board document (Phase 3): one honest snapshot the site shows next to the Event Desk. Display only, paper only, $0, nothing here is a new model.
Rules from the locked spec: big move / quiet day with direction 50/50 (no up/down odds), weather as a labelled context strip (numbers, no combined score),
linked names = sourced facts only (no spillover %), speaker card = context on days that have sourced events (quiet when none), every number carries a source and a date.
Times are Calgary (America/Edmonton)."""
from __future__ import annotations

from pathlib import Path

import json

import numpy as np
import pandas as pd

from . import calgary as CAL
from . import headline_points as HP
from . import event_timing as ET
from . import iv30 as IVM
from . import options_gauges as OG
from . import league_blind as LB
from . import market_weather as MW
from . import relationships as RL
from . import witness as WT


def settings(cfg: dict) -> dict:
    return cfg["today"]


def _f(x, nd=4):
    return None if x is None or (isinstance(x, float) and not np.isfinite(x)) or pd.isna(x) else round(float(x), nd)


def _bars(root: Path, names: list[str]) -> dict[str, pd.DataFrame]:
    out = {}
    for n in names:
        p = Path(root) / "store" / "stocks" / f"{n}.parquet"
        if p.exists():
            d = pd.read_parquet(p)
            d["date"] = pd.to_datetime(d["date"])
            out[n] = d.sort_values("date").drop_duplicates("date", keep="last").reset_index(drop=True)
    return out


MAX_INSIDER_DAYS = 150


def timing_block(root: Path, bars: dict, names: list[str]) -> dict:
    """Event Timing (2024 to now): per-stock facts plus the all-names pool. Stock moves only; no options, no direction."""
    per, evs = {}, []
    for t in names:
        b = bars.get(t)
        if b is None or not len(b):
            continue
        p = Path(root) / "store" / "earnings" / f"{t}.parquet"
        earn = pd.read_parquet(p, columns=["report_date", "when"]) if p.exists() else None
        ev = ET.events(b, earn)
        if not ev["normal"]:
            continue
        evs.append(ev)
        per[t] = ET.card(ev)
    return {"per": per, "all": ET.pooled(evs) if evs else None, "from": str(ET.FROM.date()), "n_names": len(per)}


def day_groups(rows: list[dict], cap: int = MAX_INSIDER_DAYS) -> list[dict]:
    """One marker per (day, kind) per stock so a busy insider week is one point, not hundreds of rows (the snapshot has a 7 MB limit). The largest filer names the group; shares and value are summed; price is the value-weighted average. Newest `cap` groups kept."""
    g: dict = {}
    for r in rows:
        g.setdefault((r["date"], r["kind"]), []).append(r)
    out = []
    for (d, k), rs in g.items():
        top = max(rs, key=lambda r: (r.get("value") or 0, r.get("shares") or 0))
        sh = float(sum(r.get("shares") or 0 for r in rs))
        val = sum(r.get("value") or 0 for r in rs)
        n = len(rs)
        out.append({"date": d, "who": top["who"] + (f" +{n - 1} more" if n > 1 else ""), "title": top.get("title"), "kind": k, "shares": sh,
                    "price": round(val / sh, 2) if sh and val else top.get("price"), "value": int(val) if val else None, "n": n})
    out.sort(key=lambda r: r["date"] or "")
    return out[-cap:]


def iv_block(root: Path, t: str) -> dict | None:
    """Latest stored Yahoo option-chain IV for one stock: ATM implied vol (mean of call and put at the strike nearest the underlying close) at the expiry closest to 30 days out.
    Source, date and expiry travel with it; the site scales it to 5 sessions itself. None when no chain is stored (never a guess)."""
    d = Path(root) / "store" / "options" / "yahoo_chain" / t
    files = sorted(d.glob("*.parquet")) if d.exists() else []
    if not files:
        return None
    df = pd.concat([pd.read_parquet(f) for f in files[-2:]], ignore_index=True)
    df = df[pd.to_numeric(df["iv"], errors="coerce") > 0]
    if df.empty:
        return None
    day = df["date"].max()
    df = df[df["date"] == day]
    df = df.assign(_g=(pd.to_numeric(df["dte"], errors="coerce") - 30).abs())
    exp = df.sort_values("_g")["expiry"].iloc[0]
    e = df[df["expiry"] == exp]
    spot = float(e["underlying_close"].dropna().iloc[0]) if e["underlying_close"].notna().any() else None
    if spot is None or not spot > 0:
        return None
    k = e.iloc[(pd.to_numeric(e["strike"], errors="coerce") - spot).abs().argsort()[:1]]["strike"].iloc[0]
    atm = e[pd.to_numeric(e["strike"], errors="coerce") == k]
    iv = float(pd.to_numeric(atm["iv"], errors="coerce").mean())
    if not np.isfinite(iv) or iv <= 0:
        return None
    gaps = []                                                     # buy/sell gap of each at-the-money contract, % of its mid; the wider one is shown
    for _, x in atm.iterrows():
        b, a = pd.to_numeric(x.get("bid"), errors="coerce"), pd.to_numeric(x.get("ask"), errors="coerce")
        if pd.notna(b) and pd.notna(a) and b >= 0 and a > 0 and a >= b and (a + b) > 0:
            gaps.append((a - b) / ((a + b) / 2) * 100)
    return {"atm_iv": round(iv, 4), "strike": float(k), "expiry": str(pd.Timestamp(exp).date()), "asof": str(pd.Timestamp(day).date()), "dte": int(pd.to_numeric(e["dte"], errors="coerce").median()),
            "spread_pct": round(float(max(gaps)), 1) if gaps else None, "source": "Yahoo options chain (free), a mid-day reading, not the close"}


def weather_block(bars: dict, vix, names: list[str], cfg: dict) -> dict:
    W = cfg["league"]["phase2"]["weather"]
    spy = bars.get(W["spy"])
    if spy is None or spy.empty:
        return {"available": False, "note": "no SPY price file"}
    last = pd.Timestamp(spy["date"].max())
    t = MW.weather_table(bars, vix, names, pd.DatetimeIndex([last]), cfg).iloc[0]
    o2c = {k: _f(MW.open_to_close(bars[W[k]]).reindex([last]).iloc[0]) if W[k] in bars else None for k in ("spy", "qqq", "smh")}
    vix_last = None if vix is None or not len(vix) else {"date": str(vix.index.max().date()), "close": _f(float(vix.iloc[-1]), 2), "chg1": _f(float(vix.iloc[-1] / vix.iloc[-2] - 1) if len(vix) > 1 else None)}
    return {"available": True, "session": str(last.date()), "label": "Context, not a forecast. Weather did not beat the size model in testing (BLIND-PREREG Amendment 4).",
            "gaps_at_open": {"SPY": _f(t["spy_gap"]), "QQQ": _f(t["qqq_gap"]), "SMH": _f(t["smh_gap"])}, "open_to_close": {"SPY": o2c["spy"], "QQQ": o2c["qqq"], "SMH": o2c["smh"]},
            "vix_prior_close": _f(t["vix_prev"], 2), "vix_chg1_prior": _f(t["vix_chg1"]), "vix_latest": vix_last,
            "breadth_above20_prior_close": _f(t["breadth_above20"], 3), "breadth_gap_up": _f(t["breadth_gap_up"], 3),
            "names_in_breadth": len([n for n in names if n in bars]), "price_files_end": str(last.date()),
            "note": "Gaps are for the session shown (open vs the close before it). A live 7:30 AM read needs a price pull after the open; this snapshot does not have one."}


def _guesses(root: Path, cfg: dict) -> pd.DataFrame:
    f = Path(root) / cfg["league"]["out_dir"] / cfg["league"]["guesses"]["file"]
    if not f.exists():
        return pd.DataFrame()
    g = pd.read_parquet(f)
    if g.empty:
        return g
    g["made_at"] = pd.to_datetime(g["made_at"], utc=True, errors="coerce")
    return g.sort_values("made_at").groupby("ticker").tail(1).set_index("ticker")


def _stale_at_making(g: pd.DataFrame, cfg: dict) -> pd.Series:
    """Same rule as league_guesses.board: recomputed from made_at, so it never depends on a stored 'stale' column (older files have none)."""
    made = pd.to_datetime(g["made_at"], utc=True).dt.tz_convert(cfg["league"]["anchor"]["market_tz"]).dt.tz_localize(None).dt.normalize()
    last_closed = (made - pd.offsets.BDay(1)).where(g["before_bell"].astype(bool), made)
    return pd.to_datetime(g["feature_date"]) < last_closed


def record_block(root: Path, cfg: dict) -> dict:
    """Honest scoreboard: what the guesses did once graded. Counts only; no streaks, no badges that move on engagement."""
    f = Path(root) / cfg["league"]["out_dir"] / cfg["league"]["guesses"]["file"]
    if not f.exists():
        return {"graded": 0, "need": int(settings(cfg)["record_min_n"]), "note": "No guesses stored yet."}
    g = pd.read_parquet(f)
    if len(g):
        g = g.copy()
        g["stale"] = _stale_at_making(g, cfg)
    gg = g[g["big"].notna() & g["before_bell"].astype(bool) & ~g["stale"].astype(bool)] if len(g) else g
    n = int(len(gg))
    if n < int(settings(cfg)["record_min_n"]):
        return {"graded": n, "need": int(settings(cfg)["record_min_n"]), "pending": int(g["big"].isna().sum()) if len(g) else 0, "note": f"Too few graded guesses to say anything (n={n}, need {settings(cfg)['record_min_n']})."}
    top = gg["p_boost"] >= gg["p_boost"].quantile(0.8)
    return {"graded": n, "need": int(settings(cfg)["record_min_n"]), "top_fifth_big_share": _f(float(gg.loc[top, "big"].mean()), 3), "n_top": int(top.sum()), "others_big_share": _f(float(gg.loc[~top, "big"].mean()), 3), "n_others": int((~top).sum()),
            "note": "Share of graded days that were big, for the guesses in the top fifth vs the rest. Before-bell, non-stale guesses only."}


def forward_earnings(root: Path, cfg: dict, names: set, today: pd.Timestamp) -> dict:
    """Stored Finnhub forward earnings dates (store/calendar/finnhub_earnings.parquet, days_ahead window) as card events, per ticker.
    The morning structure file only carries the next two days, so without this no card sees an anchor weeks out. Source and fetch date stay on each row; nothing is guessed."""
    from . import league_calendar as LC
    try:
        up = LC.upcoming(root, cfg, set(names), today, days=int(LC.settings(cfg)["days_ahead"]))
    except Exception:
        return {}
    out: dict = {}
    for r in up.itertuples():
        if str(r.source) != "finnhub":
            continue                                   # manual rows already come through the structure file
        d = str(pd.Timestamp(r.date).date())
        out.setdefault(r.ticker, []).append({"lands": d, "label": f"earnings ({r.timing})", "source": "finnhub earnings calendar, as stored", "kind": "binary", "merged": 1, "precision": "day"})
    return out


def build(root: Path, cfg: dict, now: pd.Timestamp | None = None) -> dict:
    S = settings(cfg)
    now = pd.Timestamp.now(tz="UTC") if now is None else now
    frozen = LB.frozen_universe(cfg)
    names = list(frozen["ticker"])
    W = cfg["league"]["phase2"]["weather"]
    bars = _bars(root, sorted(set(names + [W["spy"], W["qqq"], W["smh"]] + list(cfg["iv30"]["extra_names"]))))
    vix = MW.load_vix(Path(root))
    guesses = _guesses(root, cfg)
    A = cfg["league"]["anchor"]
    et = now.tz_convert(A["market_tz"])
    day_et = et.tz_localize(None).normalize()
    last_closed_now = day_et - pd.offsets.BDay(1) if (et.strftime("%H:%M") < A["bell_open"] and et.weekday() < 5) else day_et   # a guess is stale for today if its features predate the last closed session
    cal = Path(__file__).resolve().parent.parent / "calendars"
    rel, rel_why = RL.load(cal / "relationships.csv")
    roster = WT.load_roster(cal / "speakers.csv")
    ev_all, ev_why = WT.load_events(cal / "speaker_events.csv")
    today = now.tz_convert(CAL.MARKET_ZONE).tz_localize(None).normalize()
    lo, hi = today - pd.Timedelta(days=int(S["speaker_days_back"])), today + pd.Timedelta(days=int(S["speaker_days_ahead"]))
    near = ev_all[(ev_all["event_date"] >= lo) & (ev_all["event_date"] <= hi)]
    power = dict(zip(roster["speaker"], roster["power_level"]))
    style = dict(zip(roster["speaker"], roster["style"]))
    structure = {}
    sp = Path(root) / "reports" / "league_structure.json"
    if sp.exists():
        import json
        structure = ((json.loads(sp.read_text()).get("timeline") or {}).get("by_ticker")) or {}
    macro = OG.macro_dates(cal / "macro_us.csv")
    fwd_earn = forward_earnings(root, cfg, set(names), today)
    cards = []
    for r in frozen.itertuples():
        t = r.ticker
        b = bars.get(t)
        g = guesses.loc[t] if len(guesses) and t in guesses.index else None
        px = None
        if b is not None and len(b):
            last = b.iloc[-1]
            adj = "adj_close" in b and pd.notna(last.get("adj_close"))
            px = {"date": str(pd.Timestamp(last["date"]).date()), "close": _f(last["adj_close"] if adj else last["close"], 2),
                  "basis": "split and dividend adjusted" if adj else "raw close, not adjusted"}
        big = None
        if g is not None:
            big = {"p_big": _f(g.get("p_boost"), 3), "base_rate": _f(g.get("p_base_rate"), 3), "feature_date": str(pd.Timestamp(g["feature_date"]).date()), "made_at": CAL.show(g["made_at"]),
                   "stale": bool(pd.Timestamp(g["feature_date"]) < last_closed_now), "before_bell": bool(g.get("before_bell", False)),
                   "thr": _f(g.get("thr"), 4)}   # the guess's own "big move" line: the 5-session abnormal move in TIMES A NORMAL DAY (e.g. 3.75), not a fraction; None on older guess files
        allev = [{"lands": e.get("lands"), "label": e.get("label"), "source": e.get("source"), "kind": e.get("kind"), "merged": e.get("merged", 1), "precision": e.get("precision", "day")} for e in (structure.get(t, {}).get("events") or [])]
        # emci 2026-12-19: a pillar's headline linked onto this name (kind "linked") is news, never this name's own dated event, so it can't show up as "Next:".
        have = {e["lands"] for e in allev if "earn" in str(e["label"]).lower() and e["kind"] != "linked"}
        evs = [e for e in allev if e["kind"] != "linked"][:int(S["max_events"])] + [e for e in fwd_earn.get(t, []) if e["lands"] not in have]   # forward earnings ride after the cap
        news = [e for e in allev if e["kind"] == "linked"][:int(S["max_events"])]
        spk = []
        for e in near[(near["ticker"].str.upper() == t.upper()) | (near["ticker"].str.lower() == "macro")].itertuples():
            prior = int(((ev_all["speaker"] == e.speaker) & (ev_all["event_date"] < e.event_date)).sum())
            spk.append({"speaker": e.speaker, "date": str(e.event_date.date()), "kind": e.event_kind, "power": int(power.get(e.speaker, 0)), "power_basis": "judged by Claude, not measured",
                        "style": style.get(e.speaker, ""), "prior_stance": e.prior_stance, "earlier_events": prior, "track": "too few cases" if prior < int(cfg["league"]["phase2"]["witness"]["min_cases"]) else "track record not wired", "source": e.source_url})
        links = [{"other": x.to_ticker if x.from_ticker == t else x.from_ticker, "relation": x.relation, "direction": "from" if x.from_ticker == t else "to", "status": x.status, "source": x.source_url, "retrieved": x.retrieved}
                 for x in rel.itertuples() if t in (x.from_ticker, x.to_ticker)]
        ivb = iv_block(root, t)
        ep = Path(root) / "store" / "earnings" / f"{t}.parquet"
        try:
            nxt_anchor = OG.next_anchor(evs, today)                    # next dated earnings, from the card's own events
            gauges = OG.build(root, cfg, t, today, b, pd.read_parquet(ep, columns=["report_date", "when"]) if ep.exists() else None, macro, ivb, nxt_anchor)
        except Exception as e:                                    # one bad file must not stop the whole board; the card says why it has no gauges
            gauges = {"error": f"{type(e).__name__}: {e}"}
        cards.append({"ticker": t, "layer": r.layer, "thin": r.status == "thin", "price": px, "big_move": big, "direction": "50/50, no lean (no test has earned one)", "iv": ivb, "options_gauges": gauges, "events": evs, "news": news, "speakers": spk, "links": links})
    ev = dict(S["evidence"])
    from . import insiders as INS
    ins = {t: INS.load(root, t) for t in names}
    ins = {t: day_groups(rows) for t, rows in ins.items() if rows}   # Form 4 buys and sales, pilot names only
    keep = int(S.get("history_sessions", 500))
    bench = {k: {"dates": [str(x.date()) for x in bars[W[k]]["date"].tail(keep)], "close": [_f(x, 2) for x in bars[W[k]]["adj_close" if "adj_close" in bars[W[k]] else "close"].tail(keep)]} for k in ("spy", "smh") if W[k] in bars}
    vix_hist = None if vix is None or not len(vix) else {"source": "FRED VIXCLS", "dates": [str(x.date()) for x in vix.index[-keep:]], "close": [_f(float(x), 2) for x in vix.iloc[-keep:]]}
    vxn = MW.load_vix(Path(root), "VXNCLS")
    vxn_hist = None if vxn is None or not len(vxn) else {"source": "FRED VXNCLS (CBOE, citation required)", "dates": [str(x.date()) for x in vxn.index[-keep:]], "close": [_f(float(x), 2) for x in vxn.iloc[-keep:]]}
    try:
        heads = HP.load(Path(root), cfg, names, now)
    except Exception as e:                                        # noqa: BLE001  (headlines are extra; a failure here never blocks the board)
        heads, notes_h = {}, f"headlines not built: {type(e).__name__}: {str(e)[:120]}"
    else:
        notes_h = None
    etf_iv = {}
    for x in cfg["iv30"]["extra_names"]:
        xb = bars.get(x)
        etf_iv[x] = IVM.gauge_for(OG.iv_frame(root, x, cfg, today), None if xb is None or xb.empty else xb.set_index("date")["close" if "close" in xb else "adj_close"], cfg["iv30"])
    hp = Path(root) / "reports" / cfg["iv30"]["close_pull"]["health_file"]
    iv_health = json.loads(hp.read_text(encoding="utf-8")) if hp.exists() else None            # the daily 3:35 PM ET pull's own check: which of the 42 names are missing
    return {"iv_etfs": etf_iv, "iv_health": iv_health, "bench": bench, "vix_history": vix_hist, "headlines": heads, "headlines_note": notes_h or "Each stock's own headlines from the Finnhub company-news cache (free), only ones that name the company; a headline after the 4 PM ET close lands on the next session.", "vxn_history": vxn_hist, "insiders": ins, "schema": "today-board/1", "made_at": CAL.show(now), "timezone": "America/Edmonton (Calgary)", "paper_only": True,
            "timing": timing_block(root, bars, names), "weather": weather_block(bars, vix, names, cfg), "record": record_block(root, cfg), "cards": cards, "evidence": ev,
            "notes": [f"relationship rows left out: {w}" for w in rel_why] + [f"speaker events left out: {w}" for w in ev_why]}
