"""Universe cut + live-sourced background facts (emci 2026-12-11). The app shows only the AI tech complex; everything else is HIDDEN, never deleted
(data, pools and exam anchors stay). Background facts carry a source and a retrieval date or say 'unverified'."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

REPO = Path(__file__).resolve().parent.parent


def settings(cfg: dict) -> dict:
    return cfg["driver_lab"]["universe"]


def frozen(cfg: dict) -> set[str]:
    """The ONE AI-only list (calendars/universe_ai.csv, emci 2026-12-17/18). Live board, Event Desk, /signals, daily tasks and the blind model all read it."""
    from crowd_data import league_blind as LB
    return set(LB.frozen_universe(cfg)["ticker"])


def live_prices(cfg: dict) -> list[str]:
    """What the daily price fetch asks Twelve Data for (8 calls a minute): the frozen names, the three benchmarks, and the pillar names the news propagation reads.
    The old 119-name list took about 15 minutes of rate limit alone and blew the 7:15 AM 20-minute limit."""
    L = cfg["league"]
    return sorted(frozen(cfg) | set(L["universe_ai"]["benchmarks"]) | set(L["anchor"]["pillars"]["named"]))


def shown(cfg: dict) -> set[str]:
    S = settings(cfg)
    if (cfg.get("league") or {}).get("universe_ai"):
        return frozen(cfg)                            # one list: nothing outside it is shown, fetched or exported (data already stored stays on disk)
    out = set(S["core"])
    if S.get("show_layer_map"):
        m = (((cfg["driver_lab"].get("filing_ai") or {}).get("layers") or {}).get("map")) or {}
        for spec in m.values():
            if isinstance(spec, dict):
                out |= set(spec.get("tickers") or []) | set(spec.get("tickers_ext") or [])
    if (cfg.get("league") or {}).get("universe_ai"):      # the frozen AI-only list is always shown (ARM and ASML were being cut here: not in core, not in the filing-layer map)
        from crowd_data import league_blind as _LB
        out |= set(_LB.frozen_universe(cfg)["ticker"])
    return out


def hide_doc(doc: dict, cfg: dict) -> list[str]:
    """Drop hidden tickers from the page document (cards, charts, timelines, recent tickets). Returns the sorted hidden list."""
    keep = shown(cfg)
    hidden = set()
    for c in doc.get("cards") or []:
        if c["ticker"] not in keep:
            hidden.add(c["ticker"])
    for k in ("charts", "timelines"):
        for t in list((doc.get(k) or {}).keys()):
            if t not in keep:
                hidden.add(t)
    keepc = [c for c in doc.get("cards") or [] if c["ticker"] in keep]
    remap = {i: j for j, i in enumerate(i for i, c in enumerate(doc.get("cards") or []) if c["ticker"] in keep)}
    doc["cards"] = keepc
    for k in ("charts", "timelines"):
        if doc.get(k):
            doc[k] = {t: v for t, v in doc[k].items() if t in keep}
    for ch in (doc.get("charts") or {}).values():                       # chart events point at card positions: renumber
        for e in ch.get("events") or []:
            e["ci"] = remap.get(e.get("ci")) if e.get("ci") is not None else None
    tk = doc.get("tickets")
    if tk and tk.get("recent"):
        tk["recent"] = [r for r in tk["recent"] if r["ticker"] in keep]
    return sorted(hidden)


def read_csv(cfg: dict, key: str) -> pd.DataFrame:
    p = REPO / settings(cfg)[key]
    return pd.read_csv(p, comment="#") if p.exists() else pd.DataFrame()


def anchors(cfg: dict) -> pd.DataFrame:
    a = read_csv(cfg, "anchors_file")
    return a.assign(date=pd.to_datetime(a["date"])) if len(a) else a


def audit_sec(cfg: dict, get_json, tickers: list[str], now: str) -> dict:
    """One SEC call for exchange + name + CIK of every listed ticker (company_tickers_exchange.json), then submissions for the new names (first
    filing date and the first S-1 / 424B4 date = IPO anchor check). Rate limit is the shared SEC limiter (5/s)."""
    S = settings(cfg)
    raw = get_json(S["sec_exchange_url"]) or {}
    fields, rows = raw.get("fields") or [], raw.get("data") or []
    by = {}
    for r in rows:
        d = dict(zip(fields, r))
        by.setdefault(str(d.get("ticker", "")).upper(), d)
    out = {"made": now, "source": S["sec_exchange_url"], "tickers": {}, "new_names": {}}
    for t in tickers:
        d = by.get(t.upper())
        out["tickers"][t] = {"in_sec_list": d is not None, "name": d and d.get("name"), "exchange": d and d.get("exchange"), "cik": d and d.get("cik")}
    for t in S["audit_new_names"]:
        d = by.get(t.upper())
        if not d:
            out["new_names"][t] = {"status": "not in the SEC ticker list"}
            continue
        sub = get_json(f"https://data.sec.gov/submissions/CIK{int(d['cik']):010d}.json") or {}
        rec = (sub.get("filings") or {}).get("recent") or {}
        forms, dates = rec.get("form") or [], rec.get("filingDate") or []
        first = lambda wanted: next((dt for f, dt in sorted(zip(forms, dates), key=lambda z: z[1]) if f in wanted), None)
        out["new_names"][t] = {"name": d.get("name"), "exchange": d.get("exchange"), "former_names": [x.get("name") for x in sub.get("formerNames") or []],
                               "first_s1": first({"S-1", "S-1/A", "F-1"}), "first_424b4": first({"424B4"}), "first_10q": first({"10-Q"}),
                               "recent_forms": len(forms)}
    return out


def read_audit(root: Path, cfg: dict) -> dict | None:
    p = root / settings(cfg)["audit_report"]
    return json.loads(p.read_text()) if p.exists() else None


def table(cfg: dict, root: Path, tickers: list[str]) -> dict:
    """What the page shows: the corrections table, anchors (upcoming and recent), and the SEC check against what we hold."""
    cor = read_csv(cfg, "corrections_file")
    an = anchors(cfg)
    au = read_audit(root, cfg)
    issues = []
    if au:
        for t in tickers:
            a = (au["tickers"].get(t) or {})
            if not a.get("in_sec_list"):
                issues.append({"ticker": t, "issue": "not in the SEC ticker list (foreign or delisted?)"})
    return {"corrections": json.loads(cor.fillna("").to_json(orient="records")),
            "anchors": json.loads(an.assign(date=an["date"].dt.strftime("%Y-%m-%d")).fillna("").to_json(orient="records")) if len(an) else [],
            "audit": au, "audit_issues": issues,
            "unverified": int((cor["status"] == "unverified").sum()) if len(cor) else 0,
            "rule": settings(cfg)["rule"]}
