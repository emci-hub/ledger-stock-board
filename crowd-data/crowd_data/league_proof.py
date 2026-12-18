"""Read-only proof for the Dec 17 plan (emci): universe diff, per-ticker freshness, and a 5-day before/after sample on a few tickers
(headline/analyst rows with real coverage, a deduped event timeline in Calgary time, honest move odds with n, sourced relationship rows).
Reads stores and tables only. Writes one markdown report. Pulls nothing, spends nothing, changes no table."""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

from . import calgary as CAL

STOP = {"the", "a", "an", "of", "to", "in", "on", "for", "and", "at", "as", "by", "is", "with", "from", "says", "after", "before", "new", "inc", "corp"}
OPEN, CLOSE = (9, 30), (16, 0)
# Capitalised words that are not a person or company: they must never glue two different stories together (an "Earnings" headline matched an "Earnings (date not confirmed)" note).
GENERIC = {"earnings", "summary", "call", "report", "stock", "stocks", "market", "markets", "news", "update", "hearing", "testimony", "deadline", "conference", "response",
           "preservation", "window", "committee", "senate", "congress", "house", "chip", "chips", "shares", "price", "target", "analyst", "analysts", "quarter", "annual", "today", "week", "this", "that", "what", "when", "will", "have", "more", "than", "into", "over", "year", "first", "second", "third", "fourth"}


def settings(cfg: dict) -> dict:
    return cfg["league"]["proof"]


# ---- 1. universes -------------------------------------------------------------------------------------------------------------------
def universe_diff(sets: dict[str, list[str] | None]) -> dict:
    """{name: tickers or None (source not found)} -> sizes, every overlap, and what each list alone holds."""
    have = {k: set(v) for k, v in sets.items() if v}
    union = set().union(*have.values()) if have else set()
    inter = set.intersection(*have.values()) if have else set()
    return {"sizes": {k: (len(v) if v else None) for k, v in sets.items()}, "missing_source": [k for k, v in sets.items() if not v],
            "union": len(union), "in_all": sorted(inter), "only_in": {k: sorted(v - set().union(*(w for j, w in have.items() if j != k))) for k, v in have.items()},
            "not_in_all": sorted(union - inter)}


# ---- 2. freshness -------------------------------------------------------------------------------------------------------------------
def freshness(last_dates: dict[str, pd.Timestamp | None]) -> dict:
    """last stored session per ticker -> one as-of date (the newest any name has) and who lags it, in sessions."""
    ok = {t: pd.Timestamp(d) for t, d in last_dates.items() if d is not None and not pd.isna(d)}
    if not ok:
        return {"asof": None, "stale": [], "no_data": sorted(last_dates)}
    asof = max(ok.values())
    days = pd.bdate_range(min(ok.values()), asof)
    lag = {t: int(len(pd.bdate_range(d, asof)) - 1) for t, d in ok.items()}
    return {"asof": str(asof.date()), "n": len(ok), "fresh": sum(1 for v in lag.values() if v == 0), "stale": sorted(((t, v) for t, v in lag.items() if v > 0), key=lambda x: -x[1]),
            "no_data": sorted(t for t in last_dates if t not in ok), "label": "closes as stored (split-adjusted by the source; not dividend-adjusted unless the source says so)"}


# ---- 3. events: dedupe + landing + Calgary -------------------------------------------------------------------------------------------
def landing_day(ts: pd.Timestamp, sessions: pd.DatetimeIndex) -> pd.Timestamp | None:
    """Session a story lands in: before/at the open -> that day's session if it is one; after the bell, or a non-session day -> the NEXT session."""
    et = pd.Timestamp(ts).tz_convert(CAL.MARKET_ZONE) if pd.Timestamp(ts).tzinfo else pd.Timestamp(ts).tz_localize("UTC").tz_convert(CAL.MARKET_ZONE)
    d = et.normalize().tz_localize(None)
    after_bell = (et.hour, et.minute) >= CLOSE
    pos = sessions.searchsorted(d, side="right" if after_bell else "left")
    return sessions[pos] if pos < len(sessions) else None


def _names(text: str) -> set[str]:
    return {w.lower() for w in re.findall(r"\b[A-Z][a-z]{3,}\b", text or "") if w.lower() not in STOP and w.lower() not in GENERIC}


def _tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if w not in STOP and len(w) > 2}


def same_story(a: dict, b: dict, own: set[str] = frozenset()) -> bool:
    """Same ticker and landing session, and then:
    a manual note vs a headline: they share a specific proper name (Lutnick);
    two headlines: near-identical wording (syndicated copies), never just a shared name.
    The company's own name (own, e.g. nvidia for NVDA) is in every headline of that stock, so it never counts as a shared name."""
    if a["ticker"] != b["ticker"] or a["landing"] != b["landing"]:
        return False
    ta, tb = _tokens(a["text"]) - GENERIC - own, _tokens(b["text"]) - GENERIC - own
    if not a["real_time"] or not b["real_time"]:
        return bool((_names(a["text"]) - own) & (_names(b["text"]) - own))
    return bool(ta and tb) and len(ta & tb) / len(ta | tb) >= 0.7


def build_timeline(manual: pd.DataFrame, headlines: pd.DataFrame, sessions: pd.DatetimeIndex, ticker: str, own: set[str] = frozenset()) -> list[dict]:
    """manual: critical-dates rows (date, label, timing, source); headlines: ticker/time(UTC)/headline/source. One row per story, merged sources."""
    rows = []
    for r in manual[manual["ticker"] == ticker].itertuples():
        d = pd.Timestamp(r.date)
        pos = sessions.searchsorted(d, side="left")
        land = sessions[pos] if pos < len(sessions) else None
        after = str(getattr(r, "timing", "")).lower() == "after bell"
        if after and land is not None and land == d:
            nxt = sessions.searchsorted(d, side="right")
            land = sessions[nxt] if nxt < len(sessions) else None
        rows.append({"ticker": ticker, "text": r.label, "landing": land, "when": f"{d.date()} (start time {getattr(r, 'timing', 'unknown')})", "sources": [f"manual: {r.source}"], "real_time": False})
    for r in headlines[headlines["ticker"] == ticker].itertuples():
        t = pd.to_datetime(r.time, utc=True)
        rows.append({"ticker": ticker, "text": r.headline, "landing": landing_day(t, sessions), "when": CAL.show(t), "sources": [f"news: {getattr(r, 'source', '')}"], "real_time": True})
    out: list[dict] = []
    for r in sorted(rows, key=lambda x: (x["landing"] is None, x["landing"], not x["real_time"])):
        for o in out:
            if same_story(o, r, own):
                o["sources"] += r["sources"]
                o["text"] = o["text"] if len(o["text"]) >= len(r["text"]) else r["text"]
                o["merged"] = o.get("merged", 1) + 1
                break
        else:
            out.append(dict(r))
    return out


def compact_timeline(rows: list[dict], sessions: pd.DatetimeIndex, days: int, max_rows: int) -> list[dict]:
    """Keep what a person can read: the last `days` sessions and everything after, only stories that a manual anchor or 2+ news items back, newest-landing first up to max_rows.
    The full list stays in the store; nothing is deleted."""
    since = sessions[-days] if len(sessions) >= days else sessions[0]
    keep = [r for r in rows if (r["landing"] is None or r["landing"] >= since) and (r.get("merged", 1) >= 2 or not r["real_time"] or len(r["sources"]) >= 2)]
    return sorted(keep, key=lambda r: (r["landing"] is None, r["landing"]), reverse=False)[-max_rows:]


# ---- 4. honest odds -----------------------------------------------------------------------------------------------------------------
def pooled_cut(y_all: pd.Series, q: float = 0.75) -> float:
    """What counts as a big move: the q-quantile of |x-normal 5-day move| over EARLIER rows of ALL names (same rule the size model's label uses).
    One cut for everyone, so a name that moves more often than the pool shows a higher Big share; with a per-name cut every name is 25% by construction."""
    return float(pd.to_numeric(y_all, errors="coerce").dropna().abs().quantile(q))


def move_odds(y: pd.Series, cut_abs: float, min_n: int = 30) -> dict:
    """From EARLIER x-normal 5-day moves of this name only: P(big) = share above the pooled cut, split 50/50 up/down (no lean earned).
    Counted, not forecast. n is shown; under min_n it says so."""
    y = pd.to_numeric(y, errors="coerce").dropna()
    n = len(y)
    if n < 5:
        return {"n": n, "note": "too few cases"}
    big = float((y.abs() > cut_abs).mean())
    return {"n": n, "big_up": round(big / 2, 3), "steady": round(1 - big, 3), "big_down": round(big / 2, 3), "cut_abs_x": round(cut_abs, 2),
            "note": "base rate for this name vs the pooled big-move cut, up/down 50/50 until a blind test earns a lean" + ("; thin (n < %d)" % min_n if n < min_n else "")}


# ---- 5. relationships ---------------------------------------------------------------------------------------------------------------
def relation_rows(edges: list[dict], tickers: list[str]) -> tuple[list[dict], list[str]]:
    """Edges touching the named tickers, duplicates removed, fact kept apart from hypothesis. A SEC-mined type (nearest keyword in a 10-K) that
    contradicts a hand-mapped one for the same pair is HELD BACK (listed under conflicts, not as a row): a name sitting near the word 'supplier' in
    a competitor list is not a supplier."""
    ts = set(tickers)
    seen, rows = set(), []
    for e in edges:
        if e.get("src") not in ts and e.get("dst") not in ts:
            continue
        k = (e.get("src"), e.get("dst"), e.get("type"), e.get("source") or e.get("note"))
        if k in seen:
            continue
        seen.add(k)
        rows.append({"src": e.get("src"), "dst": e.get("dst"), "type": e.get("type"), "kind": "documented link (fact)" if e.get("status") in ("verified", "reported") else "unverified hypothesis",
                     "status": e.get("status", "?"), "source": e.get("source") or e.get("note") or "no source stored", "mined": str(e.get("source", "")).startswith("https://www.sec.gov/Archives")})
    by: dict[frozenset, dict] = {}
    for r in rows:
        by.setdefault(frozenset((r["src"], r["dst"])), {}).setdefault(r["type"], []).append(r)
    conflicts, held = [], set()
    for pair, types in by.items():
        if "competitor" in types and set(types) & {"supplier", "customer"}:
            hand = [r for r in types["competitor"] if not r["mined"]]
            mined_other = [r for t, rs in types.items() if t != "competitor" for r in rs if r["mined"]]
            conflicts.append(f"{'/'.join(sorted(pair))}: typed {sorted(types)}" + ("; the hand-mapped competitor stands, the keyword-mined type is held back" if hand and mined_other else "; needs a person to decide"))
            if hand:
                held |= {id(r) for r in mined_other}
    return [r for r in rows if id(r) not in held], conflicts


def rule_table(cfg: dict) -> list[dict]:
    """Config edges (hand-mapped); stored graph edges are read by the caller and passed in alongside."""
    return list(cfg["driver_lab"]["graph"].get("edges", []))


# ---- run + report -------------------------------------------------------------------------------------------------------------------
def _read_names(path: Path, key: str) -> list[str] | None:
    try:
        d = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    if key == "specialists.tickers":                       # the scoreboard lists tickers per specialist: the union is the signals universe
        names = {t for sp in d.get("specialists", []) for t in sp.get("tickers", [])}
        return sorted(names) or None
    d = d.get(key) if key else d
    return sorted(d) if isinstance(d, (dict, list)) and d else None


def _mtime(root: Path, files: list[str]) -> str:
    for f in files:
        p = root / f
        if p.exists():
            return pd.Timestamp(p.stat().st_mtime, unit="s", tz="UTC").tz_convert(CAL.ZONE).strftime("%Y-%m-%d")
    return "not found"


def run(root: Path, cfg: dict, table: pd.DataFrame | None = None) -> dict:
    P = settings(cfg)
    root = Path(root)
    if table is None:
        table = pd.read_parquet(root / cfg["paper_desk"]["day"]["table_file"])
    table = table.assign(date=pd.to_datetime(table["date"]))
    sig = None
    for f in P["signals_files"]:
        sig = _read_names(root / f, P.get("signals_key", "")) or sig
    uni = universe_diff({"training table": sorted(table["ticker"].unique()), "board (league_structure.json names)": _read_names(root / P["board_file"], "names"),
                         f"signals (reports/scoreboard.json, written {_mtime(root, P['signals_files'])})": sig})
    last = {}
    for t in sorted(table["ticker"].unique()):
        p = root / "store" / "stocks" / f"{t}.parquet"
        last[t] = pd.to_datetime(pd.read_parquet(p, columns=["date"])["date"]).max() if p.exists() else None
    fresh = freshness(last)
    names = list(P["tickers"])
    win = int(P["window_days"])
    cover, odds = {}, {}
    for t in names:
        d = table[table["ticker"] == t].sort_values("date")
        recent = d.tail(win)
        cols = [c for c in ("date", "talk_n", "talk_missing", "buy_pct", "reco_missing", "iv_pct", "iv_missing") if c in d.columns]
        by_year = {int(y): {"headline": round(float((g["talk_missing"] == 0).mean()), 3) if "talk_missing" in g else None,
                            "analyst": round(float((g["reco_missing"] == 0).mean()), 3) if "reco_missing" in g else None,
                            "iv": round(float((g["iv_missing"] == 0).mean()), 3) if "iv_missing" in g else None} for y, g in d.groupby(d["date"].dt.year)}
        cover[t] = {"rows": recent[cols].assign(date=recent["date"].dt.date.astype(str)).to_dict("records"), "coverage_real_values_by_year": by_year}
        cutoff = recent["date"].min() if len(recent) else None
        earlier = d[d["date"] < cutoff] if cutoff is not None else d.iloc[0:0]
        if "y" in earlier and cutoff is not None:
            odds[t] = move_odds(earlier["y"], pooled_cut(table.loc[table["date"] < cutoff, "y"]))
        else:
            odds[t] = {"n": 0, "note": "no rows in the table for this name" if not len(d) else "no y column"}
    sessions = pd.DatetimeIndex(sorted(table["date"].unique()))
    real_sessions = sessions                                  # the stored sessions only: "the last 10 sessions" is counted on these, not on the weekdays added after them
    sessions = sessions.append(pd.bdate_range(sessions[-1] + pd.Timedelta(days=1), periods=int(P.get("future_sessions", 130))))   # weekdays after the data end: a landing day is a date, not "beyond data" (holidays not known)
    from .regimes import REPO
    man = pd.read_csv(REPO / P["critical_file"], comment="#", dtype=str).fillna("")
    hl = []
    nd = root / cfg["league"]["coverage"]["news_dir"]
    for t in names:
        f = nd / f"{t}.parquet"
        if f.exists():
            hl.append(pd.read_parquet(f))
    hl = pd.concat(hl, ignore_index=True) if hl else pd.DataFrame(columns=["ticker", "time", "headline", "source"])
    own = {t: {w.lower() for w in P.get("own_names", {}).get(t, [])} | {t.lower()} for t in P.get("timeline_tickers", [])}
    tl = {t: compact_timeline(build_timeline(man, hl, sessions, t, own[t]), real_sessions, int(P["timeline_days"]), int(P["timeline_max_rows"])) for t in P.get("timeline_tickers", [])}
    edges = rule_table(cfg)
    for g in sorted((root / "store" / "graph").glob("graph_v*.json")) if (root / "store" / "graph").exists() else []:
        edges = edges + json.loads(g.read_text()).get("edges", [])
    rel, conflicts = relation_rows(edges, names)
    from .league_blind import frozen_universe
    frz = frozen_universe(cfg)
    in_table = set(table["ticker"])
    frozen_check = [{"ticker": r.ticker, "layer": r.layer, "status": r.status, "in_table": r.ticker in in_table, "rows": int((table["ticker"] == r.ticker).sum()),
                     "price_file": (root / "store" / "stocks" / f"{r.ticker}.parquet").exists()} for r in frz.itertuples()]
    res = {"frozen": frozen_check, "universe": uni, "freshness": fresh, "coverage": cover, "odds": odds, "timeline": tl, "relations": rel, "relation_conflicts": conflicts}
    res["md"] = report_md(res, cfg)
    return res


def _src(sources: list[str]) -> str:
    from collections import Counter
    return "; ".join(f"{k} x{v}" if v > 1 else k for k, v in Counter(x.replace("news: ", "").replace("manual: emci desk note (manual; not source-verified)", "your note (manual)") for x in sources).items())


def _num(v, missing) -> str:
    """A value flagged missing prints as a dash, never as the table's 0.0 fill."""
    return "—" if missing == 1 or v is None or v != v else (f"{v:.0f}" if isinstance(v, float) and v >= 1 else f"{v:.2f}")


def report_md(res: dict, cfg: dict) -> str:
    P = settings(cfg)
    u, f = res["universe"], res["freshness"]
    out = ["# Proof report (read only; nothing pulled, nothing changed)", "",
           f"Time database check (Alberta is UTC-6 all year since 2026-11-01): {'OK' if CAL.tz_is_current() else 'OLD DATABASE, shown times are an hour off: run pip install -U tzdata'}", "", "## Universes", ""]
    out += [f"- {k}: {v if v is not None else 'SOURCE NOT FOUND (give the path)'}" for k, v in u["sizes"].items()]
    out += [f"- union {u['union']} names; in all lists: {len(u['in_all'])}", ""]
    for k, v in u["only_in"].items():
        out.append(f"- only in {k}: {', '.join(v) if v else 'none'}")
    fz = res.get("frozen") or []
    if fz:
        miss = [x for x in fz if not x["in_table"]]
        out += ["", f"Frozen AI-only list: {len(fz)} names, {len(fz) - len(miss)} have rows in the table, {len(miss)} do not.",
                "Missing from the table (price file on disk?): " + (", ".join(f"{x['ticker']} ({'yes' if x['price_file'] else 'NO'})" for x in miss) or "none"),
                "Rows per frozen name: " + ", ".join(f"{x['ticker']} {x['rows']}" for x in fz if x["in_table"] and x["rows"] < 900) + " (only names under 900 rows are listed)"]
    out += ["", "## Freshness (one as-of date)", ""]
    if f.get("asof"):
        out += [f"As-of {f['asof']}: {f['fresh']} of {f['n']} names are current; {len(f['stale'])} lag.", f"Lagging (name, sessions behind): {f['stale'][:60]}", f"No price file: {f['no_data']}", f"Note: {f['label']}", ""]
    else:
        out += ["No price data found.", ""]
    out += ["## Headline / analyst / IV: real values only (a blank is never counted as a value)", ""]
    for t, c in res["coverage"].items():
        out += [f"### {t}", "", "| date | headlines (last 3 sessions) | headline missing | analyst Buy % | analyst missing | IV pct | IV missing |", "|---|---|---|---|---|---|---|"]
        for r in c["rows"]:
            out.append(f"| {r.get('date')} | {_num(r.get('talk_n'), r.get('talk_missing'))} | {'yes' if r.get('talk_missing') == 1 else 'no'} | {_num(r.get('buy_pct'), r.get('reco_missing'))} | {'yes' if r.get('reco_missing') == 1 else 'no'} | {_num(r.get('iv_pct'), r.get('iv_missing'))} | {'yes' if r.get('iv_missing') == 1 else 'no'} |")
        out += ["", "Share of days with a real value, by year: " + "; ".join(f"{y}: " + ", ".join(f"{k} {v:.0%}" if v is not None else f"{k} n/a" for k, v in d.items()) for y, d in c["coverage_real_values_by_year"].items()), ""]
    out += ["## Deduped event timeline (Calgary time, MT)", ""]
    for t, rows in res["timeline"].items():
        out += [f"### {t}", "", "| lands (session) | when | story | sources |", "|---|---|---|---|"]
        for r in rows:
            out.append(f"| {r['landing'].date() if r['landing'] is not None else 'beyond data'} | {r['when']} | {r['text']} | {_src(r['sources'])}{' (%d items)' % r['merged'] if r.get('merged') else ''} |")
        out.append("")
    out += ["## Move odds (counted from earlier days of each name; no direction call)", "", "| name | Big Up | Steady | Big Down | n | note |", "|---|---|---|---|---|---|"]
    for t, o in res["odds"].items():
        out.append(f"| {t} | {o.get('big_up', 'n/a')} | {o.get('steady', 'n/a')} | {o.get('big_down', 'n/a')} | {o['n']} | {o['note']} |")
    out += ["", "## Relationships (documented fact kept apart from measured co-move)", "", "| from | to | type | kind | source |", "|---|---|---|---|---|"]
    out += [f"| {r['src']} | {r['dst']} | {r['type']} | {r['kind']} | {r['source']} |" for r in res["relations"]]
    out += ["", "Conflicts: " + ("; ".join(res["relation_conflicts"]) if res["relation_conflicts"] else "none found among these names"), ""]
    return "\n".join(out)
