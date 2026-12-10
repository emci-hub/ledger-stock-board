"""Relationship map from 10-K text (emci 2026-12-10 13:16Z: "how tightly entwined they are"). Part 7 step 1b.

For each 10-K a universe company filed, count where it names another universe company and which relation word sits
nearest the name (competitor / customer / supplier / partner) plus any "% of revenue" figure nearby.
Each link is dated by the filing (known from then on, never earlier) and keeps the filing's EDGAR link.
Only the links are stored (store/driver_lab/relations.parquet), never the text. Descriptive context: a moat or
"can't switch off NVDA" is NOT inferred from this; those stay human-judgment notes (context_notes table).
"""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd

from .filing_text import strip_html
from .sources.sec_filings import filing_url, read_filings

COLS = ["filer", "mentioned", "filed", "accepted", "relation", "mentions", "share_pct", "url"]


def settings(cfg: dict) -> dict:
    return (cfg.get("driver_lab") or {}).get("relations") or {}


def links(text: str, filer: str, cfg: dict) -> list[dict]:
    """Links found in one filing's text: mentioned ticker, relation word (or 'mention'), count, share_pct."""
    S = settings(cfg)
    low = (text or "").lower()
    share_re = re.compile(S["share_pattern"])
    win = S["context_chars"]
    out = []
    for t, names in (S.get("aliases") or {}).items():
        if t == filer:
            continue
        pat = re.compile(r"(?<![a-z0-9])(" + "|".join(re.escape(n) for n in names) + r")(?![a-z0-9])")
        hits = [m.start() for m in pat.finditer(low)]
        if not hits:
            continue
        counts, shares = {}, []
        for h in hits:
            lo = max(0, h - win)
            ctx = low[lo:h + win]
            best = None
            for r, words in S["relation_words"].items():
                for m in re.finditer(r"(?<![a-z0-9])(" + "|".join(re.escape(w) for w in words) + r")(?![a-z0-9])", ctx):
                    dist = abs(lo + m.start() - h)
                    if best is None or dist < best[0]:
                        best = (dist, r)
            rel = best[1] if best else "mention"                # nearest relation word to the name wins
            counts[rel] = counts.get(rel, 0) + 1
            a, b = low.rfind(". ", 0, h), low.find(". ", h)
            sentence = low[a + 1 if a >= 0 else 0:b if b >= 0 else len(low)]
            shares += [float(x) for x in share_re.findall(sentence)]   # a revenue share counts only in the same sentence
        top = max(counts, key=lambda r: (counts[r], r != "mention"))
        out.append({"mentioned": t, "relation": top, "mentions": len(hits),
                    "share_pct": max(shares) if shares else np.nan})
    return out


def read_relations(root: Path) -> pd.DataFrame | None:
    p = root / "store" / "driver_lab" / "relations.parquet"
    return pd.read_parquet(p) if p.exists() else None


def run(cfg: dict, root: Path, get_text, tickers: list[str], log=print) -> dict:
    S = settings(cfg)
    old = read_relations(root)
    seen = set(old["url"]) if old is not None and len(old) else set()
    rows, results = [], {}
    for t in tickers:
        fil = read_filings(root, t)
        if fil is None or "accession" not in fil:
            results[t] = {"ok": False, "error": "no filings with accession numbers: run fetch_filings.py"}
            log(f"{t}: {results[t]['error']}")
            continue
        f = fil[fil["form"].astype(str).str.upper().isin([x.upper() for x in S["forms"]])].copy()
        f["filed"] = pd.to_datetime(f["filed"])
        f = f[(f["filed"] >= S["start"]) & (f["filed"] <= S["end"]) & f["primary_doc"].notna()]
        n, failed = 0, 0
        for r in f.itertuples(index=False):
            url = filing_url(r.cik, r.accession)
            if url in seen:
                continue
            try:
                raw = get_text(url + str(r.primary_doc)) or ""
                if len(raw) > S["max_doc_bytes"]:
                    log(f"{t} {r.accession}: skipped, {len(raw)} bytes")
                    continue
                found = links(strip_html(raw), t, cfg)
                rows += [{"filer": t, "filed": r.filed, "accepted": r.accepted, "url": url, **x} for x in found]
                if not found:                                   # keep a marker row so it is not re-read
                    rows.append({"filer": t, "mentioned": None, "filed": r.filed, "accepted": r.accepted,
                                 "relation": None, "mentions": 0, "share_pct": np.nan, "url": url})
                n += 1
            except Exception as e:  # noqa: BLE001 - one filing failing never stops the rest
                failed += 1
                log(f"{t} {r.accession}: FAILED {str(e)[:120]}")
        results[t] = {"ok": failed == 0, "read": n, "failed": failed}
        log(f"{t}: {n} 10-K(s) read, {failed} failed")
    new = pd.DataFrame(rows, columns=COLS)
    allr = pd.concat([old, new], ignore_index=True) if old is not None and len(old) and len(new) else (
        new if old is None or not len(old) else old)
    out = root / "store" / "driver_lab"
    out.mkdir(parents=True, exist_ok=True)
    allr.to_parquet(out / "relations.parquet", index=False)
    return {"results": results, "links": int(allr["mentioned"].notna().sum()) if len(allr) else 0}


def link_before(rel: pd.DataFrame | None, a: str, b: str, day0) -> dict | None:
    """Newest 10-K link between a and b (either direction) filed BEFORE day0. None if none known then."""
    if rel is None or rel.empty:
        return None
    m = rel[(((rel["filer"] == a) & (rel["mentioned"] == b)) | ((rel["filer"] == b) & (rel["mentioned"] == a)))
            & (pd.to_datetime(rel["filed"]) < pd.Timestamp(day0))]
    if m.empty:
        return None
    r = m.sort_values("filed").iloc[-1]
    return {"relation": r["relation"], "share_pct": r["share_pct"], "by": r["filer"], "url": r["url"],
            "filed": pd.Timestamp(r["filed"])}
