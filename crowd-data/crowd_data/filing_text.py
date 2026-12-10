"""8-K text -> keyword severity (-3..+3) and a driver hint. Driver Lab Part 7 step 1. Descriptive, not a trial.

Reads each relevant 8-K's documents from EDGAR (primary document + exhibits such as the EX-99 press release),
scores them with the rules in driver_lab.filing_text.rules, and stores ONLY the hits and the severity in
store/filings_text/<TICKER>.parquet. The text itself is never stored. Severity = the hit with the largest
|severity|; a tie goes to the negative side (bad news is not averaged away). No hit = null, never 0.
Known limit: no negation handling ("no going concern doubt" still hits); every hit is listed so it can be checked.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from .sources.sec_filings import filing_url, read_filings

COLS = ["ticker", "cik", "accession", "form", "items", "filed", "accepted", "severity", "driver", "hits",
        "docs_read", "docs_skipped", "chars_read", "url", "rules_id", "fetched_at"]


def settings(cfg: dict) -> dict:
    return (cfg.get("driver_lab") or {}).get("filing_text") or {}


def rules_id(cfg: dict) -> str:
    """Short hash of the rules (and boilerplate / negation lists), stored on every row so a change is never silent."""
    S = settings(cfg)
    keys = {k: S.get(k) for k in ("rules", "ignore_phrases", "negation_words", "negation_chars")}
    return hashlib.sha1(json.dumps(keys, sort_keys=True).encode()).hexdigest()[:10]


def _pattern(phrases: list[str]) -> re.Pattern | None:
    ps = [p for p in phrases or [] if str(p).strip()]
    if not ps:
        return None
    return re.compile(r"(?<![a-z0-9])(" + "|".join(re.escape(p.lower()) for p in ps) + r")(?![a-z0-9])")


def strip_html(raw: str) -> str:
    t = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", raw or "")
    t = re.sub(r"(?s)<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", html.unescape(t)).strip()


def score(text: str, items, cfg: dict) -> dict:
    """{severity (float or nan), driver (str or None), hits [(phrase, severity)]} for one filing's text."""
    S = settings(cfg)
    low = (text or "").lower()
    ign = _pattern(S.get("ignore_phrases") or [])
    if ign:
        low = ign.sub(" ", low)                                  # boilerplate never scores
    neg = _pattern(S.get("negation_words") or [])
    nchars = int(S.get("negation_chars") or 0)
    codes = {c.strip() for c in str(items).split(",")} if isinstance(items, str) else set()
    hits = []
    for r in S.get("rules") or []:
        if r.get("items") and not codes & set(r["items"]):
            continue
        if r.get("skip_items") and codes & set(r["skip_items"]):
            continue
        p = _pattern(r.get("any"))
        m = None
        for cand in (p.finditer(low) if p else []):
            before = low[max(0, cand.start() - nchars):cand.start()]
            if neg and nchars and neg.search(before):
                continue                                         # "no going concern doubt", "not a recall"
            m = cand
            break
        if not m:
            continue
        if r.get("with_any"):
            q = _pattern(r["with_any"])
            if not (q and q.search(low)):
                continue
        hits.append((m.group(1), int(r["severity"]), r.get("driver")))
    if not hits:
        return {"severity": np.nan, "driver": None, "hits": []}
    best = max(hits, key=lambda h: (abs(h[1]), -h[1]))      # largest |sev|; tie -> the negative one
    driver = best[2] or next((h[2] for h in sorted(hits, key=lambda h: -abs(h[1])) if h[2]), None)
    return {"severity": float(best[1]), "driver": driver, "hits": [(h[0], h[1]) for h in hits]}


def pick_docs(index: dict, accession: str, cfg: dict) -> tuple[list[str], int]:
    """Names of the documents worth reading from a filing folder's index.json, and how many were skipped for size.
    Keeps .htm/.html/.txt; drops XBRL viewer pages (R1.htm ...), the full-submission .txt and index pages."""
    S = settings(cfg)
    items = ((index or {}).get("directory") or {}).get("item") or []
    keep, skipped = [], 0
    full = f"{accession}.txt"
    for it in items:
        name = str(it.get("name", ""))
        low = name.lower()
        if not low.endswith((".htm", ".html", ".txt")) or low == full.lower() or "index" in low \
                or re.fullmatch(r"r\d+\.htm", low) or low.endswith("_htm.xml"):
            continue
        try:
            size = int(it.get("size") or 0)
        except (TypeError, ValueError):
            size = 0
        if size > S["max_doc_bytes"]:
            skipped += 1
            continue
        keep.append(name)
    return keep[:S["max_docs"]], skipped + max(0, len(keep) - S["max_docs"])


def wanted(filings: pd.DataFrame | None, cfg: dict) -> pd.DataFrame:
    """The 8-Ks to score: form 8-K / 8-K/A, inside start..end, carrying one of the configured items, with an accession."""
    S = settings(cfg)
    if filings is None or filings.empty or "accession" not in filings:
        return pd.DataFrame(columns=list(filings.columns) if filings is not None else ["accession"])
    f = filings[filings["form"].astype(str).str.upper().isin(["8-K", "8-K/A"])].copy()
    f["filed"] = pd.to_datetime(f["filed"])
    f = f[(f["filed"] >= S["start"]) & (f["filed"] <= S["end"]) & f["accession"].notna()]
    want = set(S["items"])
    ok = f["items"].apply(lambda s: isinstance(s, str) and bool({c.strip() for c in s.split(",")} & want))
    return f[ok].reset_index(drop=True)


def read_text_scores(root: Path, ticker: str) -> pd.DataFrame | None:
    p = root / "store" / "filings_text" / f"{ticker}.parquet"
    return pd.read_parquet(p) if p.exists() else None


def run(cfg: dict, root: Path, get_json, get_text, tickers: list[str], limit: int | None = None, log=print) -> dict:
    """Score the not-yet-scored 8-Ks per ticker. get_json/get_text(url) -> parsed JSON / str, or None on 404.
    Already-scored accessions are skipped (rerun = only new filings). limit = at most this many per ticker (pilot)."""
    S = settings(cfg)
    out_dir = root / "store" / "filings_text"
    out_dir.mkdir(parents=True, exist_ok=True)
    rid = rules_id(cfg)
    results = {}
    for t in tickers:
        fil = read_filings(root, t)
        todo = wanted(fil, cfg)
        if "accession" not in todo:
            todo = todo.assign(accession=pd.Series(dtype=object))
        if fil is not None and "accession" not in fil:
            results[t] = {"ok": False, "error": "filings store has no accession numbers: re-run fetch_filings.py"}
            log(f"{t}: {results[t]['error']}")
            continue
        old = read_text_scores(root, t)
        done = set(old["accession"]) if old is not None and len(old) and (old["rules_id"] == rid).all() else set()
        todo = todo[~todo["accession"].isin(done)]
        if limit is not None:
            todo = todo.head(limit)
        rows, failed = [], 0
        for r in todo.itertuples(index=False):
            acc = str(r.accession)
            try:
                base = filing_url(r.cik, acc)
                idx = get_json(S["archive_index_url"].format(cik=int(r.cik), acc=acc.replace("-", "")))
                names, skipped = pick_docs(idx, acc, cfg)
                if r.primary_doc and r.primary_doc not in names:
                    names = [r.primary_doc] + names[:max(0, S["max_docs"] - 1)]
                text = " ".join(strip_html(get_text(base + n) or "") for n in names)
                sc = score(text, r.items, cfg)
                rows.append({"ticker": t, "cik": int(r.cik), "accession": acc, "form": r.form, "items": r.items,
                             "filed": r.filed, "accepted": r.accepted, "severity": sc["severity"],
                             "driver": sc["driver"], "hits": "; ".join(f"{p} ({s:+d})" for p, s in sc["hits"]) or None,
                             "docs_read": len(names), "docs_skipped": skipped, "chars_read": len(text), "url": base,
                             "rules_id": rid, "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
            except Exception as e:  # noqa: BLE001 - one filing failing never stops the rest; it is retried next run
                failed += 1
                log(f"{t} {acc}: FAILED {str(e)[:120]}")
        new = pd.DataFrame(rows, columns=COLS)
        keep = old[old["rules_id"] == rid] if old is not None and len(old) else None
        allr = (pd.concat([keep, new], ignore_index=True) if len(new) else keep) if keep is not None and len(keep) else new
        tmp = out_dir / f"{t}.parquet.tmp"
        allr.to_parquet(tmp, index=False)
        tmp.replace(out_dir / f"{t}.parquet")
        scored = int(allr["severity"].notna().sum()) if len(allr) else 0
        results[t] = {"ok": failed == 0, "new": len(new), "failed": failed, "total": len(allr), "with_hits": scored}
        log(f"{t}: {len(new)} new filings scored ({failed} failed), {len(allr)} total, {scored} with keyword hits")
    return {"results": results}
