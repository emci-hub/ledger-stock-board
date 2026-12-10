"""Government POLICY events (emci 2026-12-10 13:16Z: the US AI race, export rules, tariffs). Part 7 step 1b.

Dated US policy documents from the Federal Register API (free, no key): BIS export-control rules on chips and
advanced computing, executive orders on AI / semiconductors / tariffs, tariff proclamations. Each document gets
sectors (keyword rules on title + abstract; none = WORLD, market-wide) and a sign (tailwind +1 / headwind -1;
both or neither = unknown, null, never guessed). Day 0 = the first session after the signing date for presidential
documents (time of day unknown -> next session, the safe side), else the publication date (published before the open).
Stored in store/driver_lab/policy_events.parquet. Not covered yet: CHIPS Act awards (no clean dated API),
presidential social-media posts (news layer, later).
"""
from __future__ import annotations

import re
import time
from pathlib import Path

import numpy as np
import pandas as pd

COLS = ["doc", "title", "type", "subtype", "publication_date", "signing_date", "sectors", "scope", "sign", "url", "query"]
FIELDS = ["document_number", "title", "type", "subtype", "publication_date", "signing_date", "abstract", "html_url"]


def settings(cfg: dict) -> dict:
    return (cfg.get("driver_lab") or {}).get("policy") or {}


def _has(text: str, words: list[str]) -> bool:
    return bool(words) and re.search(r"(?<![a-z0-9])(" + "|".join(re.escape(w) for w in words) + r")", text) is not None


def classify(title: str, abstract: str, cfg: dict) -> dict:
    S = settings(cfg)
    low = f"{title or ''} {abstract or ''}".lower()
    sectors = sorted(s for s, ws in S["sector_words"].items() if _has(low, ws))
    world = _has(low, S["world_words"])
    tail, head = _has(low, S["sign_words"]["tailwind"]), _has(low, S["sign_words"]["headwind"])
    sign = 1.0 if tail and not head else -1.0 if head and not tail else np.nan
    return {"sectors": ",".join(sectors) or None, "scope": "WORLD" if world or not sectors else "SECTOR", "sign": sign}


def parse(pages: list[dict], query: str, cfg: dict) -> list[dict]:
    rows = []
    for p in pages:
        for d in (p or {}).get("results") or []:
            c = classify(d.get("title"), d.get("abstract"), cfg)
            rows.append({"doc": d.get("document_number"), "title": d.get("title"), "type": d.get("type"),
                         "subtype": d.get("subtype"), "publication_date": d.get("publication_date"),
                         "signing_date": d.get("signing_date"), "url": d.get("html_url"), "query": query, **c})
    return rows


def run(cfg: dict, root: Path, get_json, log=print) -> dict:
    S = settings(cfg)
    gap = 1.0 / max(1, S["max_per_second"])
    rows = []
    for q in S["queries"]:
        params = {k: v for k, v in q.items() if k != "name"}
        params.update({"per_page": 1000, "order": "oldest", "conditions[publication_date][gte]": S["start"],
                       "conditions[publication_date][lte]": S["end"], "fields[]": FIELDS})
        pages, url, first = [], S["api_url"], True
        while url:
            time.sleep(gap)
            page = get_json(url, params if first else None)
            first = False
            pages.append(page)
            url = (page or {}).get("next_page_url")
        got = parse(pages, q["name"], cfg)
        rows += got
        log(f"{q['name']}: {len(got)} documents")
    df = pd.DataFrame(rows, columns=COLS).drop_duplicates("doc")
    for c in ("publication_date", "signing_date"):
        df[c] = pd.to_datetime(df[c], errors="coerce")
    out = root / "store" / "driver_lab"
    out.mkdir(parents=True, exist_ok=True)
    df.sort_values("publication_date").to_parquet(out / "policy_events.parquet", index=False)
    return {"documents": len(df), "signed": int(df["sign"].notna().sum())}


def read_policy(root: Path) -> pd.DataFrame | None:
    p = root / "store" / "driver_lab" / "policy_events.parquet"
    return pd.read_parquet(p) if p.exists() else None


def events_for(ticker: str, days, pol: pd.DataFrame | None, cfg: dict) -> pd.DataFrame:
    """POLICY events that touch this ticker: WORLD ones always, SECTOR ones when a sector matches ticker_sectors."""
    cols = ["i", "type", "date", "detail", "severity", "hint", "evidence", "scope"]
    if pol is None or pol.empty:
        return pd.DataFrame(columns=cols)
    mine = set((settings(cfg).get("ticker_sectors") or {}).get(ticker) or [])
    days = pd.DatetimeIndex(sorted(pd.to_datetime(pd.Series(days)).unique()))
    rows = []
    for r in pol.itertuples(index=False):
        secs = set(str(r.sectors).split(",")) if isinstance(r.sectors, str) else set()
        if r.scope != "WORLD" and not secs & mine:
            continue
        intraday = False
        if pd.notna(r.signing_date):
            if settings(cfg).get("signing_day_is_day0"):
                i = int(days.searchsorted(pd.Timestamp(r.signing_date)))            # signing day (or next session)
                intraday = i < len(days) and days[i] == pd.Timestamp(r.signing_date).normalize()
            else:
                i = int(days.searchsorted(pd.Timestamp(r.signing_date), side="right"))   # next session after signing
        else:
            i = int(days.searchsorted(pd.Timestamp(r.publication_date)))
        if i >= len(days):
            continue
        rows.append({"i": i, "type": "POLICY", "date": days[i],
                     "detail": str(r.title)[:120] + (" (intraday: not known at the open)" if intraday else ""),
                     "severity": r.sign,
                     "hint": None, "evidence": r.url, "scope": r.scope})
    return pd.DataFrame(rows, columns=cols)


def world_events_for(ticker: str, days, cfg: dict) -> pd.DataFrame:
    """Rows of calendars/world_events.csv that touch this ticker (WORLD rows always; SECTOR rows by sector)."""
    from .regimes import REPO
    W = (cfg.get("driver_lab") or {}).get("world_events") or {}
    cols = ["i", "type", "date", "detail", "severity", "hint", "evidence", "scope"]
    p = REPO / W.get("calendar", "calendars/world_events.csv")
    if not p.exists():
        return pd.DataFrame(columns=cols)
    w = pd.read_csv(p, comment="#")
    mine = set((settings(cfg).get("ticker_sectors") or {}).get(ticker) or [])
    days = pd.DatetimeIndex(sorted(pd.to_datetime(pd.Series(days)).unique()))
    rows = []
    for r in w.itertuples(index=False):
        secs = set(str(r.sectors).split(",")) if isinstance(r.sectors, str) else set()
        if r.scope != "WORLD" and not secs & mine:
            continue
        i = int(days.searchsorted(pd.Timestamp(r.date)))
        if i >= len(days):
            continue
        rows.append({"i": i, "type": "WORLD_EVENT", "date": days[i], "detail": r.name, "severity": np.nan,
                     "hint": None, "evidence": r.source, "scope": r.scope})
    return pd.DataFrame(rows, columns=cols)
