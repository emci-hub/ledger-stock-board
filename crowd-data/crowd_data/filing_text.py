"""8-K text -> keyword severity (-3..+3) and a driver hint. Driver Lab Part 7 step 1. Descriptive, not a trial.

Reads each relevant 8-K's documents from EDGAR (primary document + exhibits such as the EX-99 press release),
scores them with the rules in driver_lab.filing_text.rules, and stores ONLY the hits and the severity in
store/filings_text/<TICKER>.parquet. The text itself is never stored. Severity = the hit with the largest
|severity|; a tie goes to the negative side (bad news is not averaged away). No hit = null, never 0.
Negation, boilerplate phrases and (rule set 2) proximity limits cut false hits; every hit is listed so it can be checked.
"""
from __future__ import annotations

import gzip
import hashlib
import html
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from .sources.sec_filings import filing_url, read_filings

COLS = ["ticker", "cik", "accession", "form", "items", "filed", "accepted", "severity", "driver", "hits", "rule_hits",
        "docs_read", "docs_skipped", "chars_read", "url", "rules_id", "fetched_at"]


V2_KEYS = ("ignore_spans",)            # rule-set 2 only (sample check 2026-12-10); set 1's rules_id is unchanged


def settings(cfg: dict) -> dict:
    """driver_lab.filing_text, with rules_set 2 (dial, default 1) swapping in rules_v2 / ignore_phrases_v2."""
    S = dict((cfg.get("driver_lab") or {}).get("filing_text") or {})
    n = int(S.get("rules_set") or 1)
    if n >= 2:                                   # set N reads rules_vN, ignore_phrases_vN, ignore_spans_vN (if given)
        S["rules"] = S.get(f"rules_v{n}") or []
        S["ignore_phrases"] = S.get(f"ignore_phrases_v{n}") or S.get("ignore_phrases_v2") or S.get("ignore_phrases") or []
        if S.get(f"ignore_spans_v{n}") is not None:
            S["ignore_spans"] = S[f"ignore_spans_v{n}"]
    else:
        for k in V2_KEYS:
            S.pop(k, None)
    return S


def rules_id(cfg: dict) -> str:
    """Short hash of the rules (and boilerplate / negation lists), stored on every row so a change is never silent.
    Rule set 1 hashes exactly the keys it always did, so its id (fe1ae86d65 at E2 registration) never moves."""
    S = settings(cfg)
    names = ("rules", "ignore_phrases", "negation_words", "negation_chars")
    if int(S.get("rules_set") or 1) >= 2:
        names = names + V2_KEYS + ("rules_set",)
    keys = {k: S.get(k) for k in names}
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


def _drop_spans(low: str, spans) -> str:
    """Blank out `chars` characters after each `after` phrase (or before each `before` phrase) (risk-factor / forward-looking paragraphs: the text is
    whitespace-collapsed, so a paragraph is approximated by a fixed length)."""
    for sp in spans or []:
        p = _pattern(sp.get("after") or sp.get("before") or [])
        n = int(sp.get("chars") or 0)
        if not p or n <= 0:
            continue
        if sp.get("before"):                     # lists that END with a marker ("the foregoing list of factors ...")
            cuts = [(max(0, m.start() - n), m.end()) for m in p.finditer(low)]
        else:
            cuts = [(m.start(), m.end() + n) for m in p.finditer(low)]
        for a, b in reversed(cuts):
            low = low[:a] + " " * (min(b, len(low)) - a) + low[min(b, len(low)):]
    return low


def _prep(text: str, S: dict) -> str:
    low = (text or "").lower()
    low = _drop_spans(low, S.get("ignore_spans"))
    ign = _pattern(S.get("ignore_phrases") or [])
    return ign.sub(" ", low) if ign else low                     # boilerplate never scores


def score(text, items, cfg: dict) -> dict:
    """{severity (float or nan), driver (str or None), hits [(phrase, severity)]} for one filing.
    text = one string, or a list of (document name, text) so a rule can skip documents by name (skip_docs regex).
    Rule keys: any, with_any, items, skip_items; set 2 adds near (with_any must sit within this many characters of
    the hit; same_sentence: also inside the hit's sentence), unless_near (a hit with one of these phrases within
    `near` characters is dropped) and skip_docs."""
    S = settings(cfg)
    docs = [("", text)] if isinstance(text, str) or text is None else list(text)
    full = _prep(" ".join(t or "" for _, t in docs), S)
    neg = _pattern(S.get("negation_words") or [])
    nchars = int(S.get("negation_chars") or 0)
    codes = {c.strip() for c in str(items).split(",")} if isinstance(items, str) else set()
    hits = []
    for ri, r in enumerate(S.get("rules") or []):
        if r.get("items") and not codes & set(r["items"]):
            continue
        if r.get("skip_items") and codes & set(r["skip_items"]):
            continue
        low = full
        if r.get("skip_docs"):
            rx = re.compile(r["skip_docs"], re.I)
            low = _prep(" ".join(t or "" for n, t in docs if not rx.search(n or "")), S)
        p = _pattern(r.get("any"))
        q = _pattern(r.get("with_any"))
        u = _pattern(r.get("unless_near"))
        near = int(r.get("near") or 0)
        if r.get("with_any") and not near and not (q and q.search(low)):
            continue
        m = None
        for cand in (p.finditer(low) if p else []):
            before = low[max(0, cand.start() - nchars):cand.start()]
            if neg and nchars and neg.search(before):
                continue                                         # "no going concern doubt", "not a recall"
            if near:
                a, b = max(0, cand.start() - near), cand.end() + near
                if r.get("same_sentence"):                       # "CEO said ... . A director resigned" = 2 sentences
                    a = max(a, low.rfind(". ", 0, cand.start()) + 1)
                    e = low.find(". ", cand.end())
                    b = min(b, e if e >= 0 else len(low))
                win = low[a:b]
                if q and not q.search(win):
                    continue                                     # "CEO" far from "resigned" = not a CEO exit
                if u and u.search(win):
                    continue                                     # "CEO pay ratio", "cause ... fraud"
            m = cand
            break
        if not m:
            continue
        hits.append((m.group(1), int(r["severity"]), r.get("driver"), ri))
    return _summarize(hits)


def _summarize(hits) -> dict:
    """hits = [(phrase, severity, driver, rule index)] -> severity (largest |sev|, tie negative), driver, hits."""
    if not hits:
        return {"severity": np.nan, "driver": None, "hits": [], "rule_hits": []}
    best = max(hits, key=lambda h: (abs(h[1]), -h[1]))      # largest |sev|; tie -> the negative one
    driver = best[2] or next((h[2] for h in sorted(hits, key=lambda h: -abs(h[1])) if h[2]), None)
    return {"severity": float(best[1]), "driver": driver, "hits": [(h[0], h[1]) for h in hits],
            "rule_hits": [list(h) for h in hits]}


def first_only(df: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Rules with first_only_days: the same rule hitting the same ticker again within that many days of its previous
    hit is dropped (repeated wording such as the same export-restriction line in every quarter's guidance is not new
    news). The window runs from the last hit, dropped or not, so a sentence repeated every quarter stays dropped.
    Severity / driver / hits are recomputed from the raw rule_hits column, so this is idempotent."""
    S = settings(cfg)
    rules = S.get("rules") or []
    win = {i: int(r["first_only_days"]) for i, r in enumerate(rules) if r.get("first_only_days")}
    if df is None or not len(df) or not win or "rule_hits" not in df:
        return df
    df = df.sort_values("filed", kind="stable").reset_index(drop=True)
    last: dict[tuple, pd.Timestamp] = {}
    for i, r in df.iterrows():
        if not isinstance(r["rule_hits"], str):
            continue                                             # row from before rule_hits existed: left as is
        raw = json.loads(r["rule_hits"]) if r["rule_hits"] else []
        keep = []
        day = pd.Timestamp(r["filed"])
        for h in raw:
            ri = int(h[3])
            if ri in win:
                prev = last.get((r["ticker"], ri))
                last[(r["ticker"], ri)] = day
                if prev is not None and (day - prev).days <= win[ri]:
                    continue
            keep.append(tuple(h))
        sc = _summarize(keep)
        df.at[i, "severity"] = sc["severity"]
        df.at[i, "driver"] = sc["driver"]
        df.at[i, "hits"] = "; ".join(f"{p} ({s:+d})" for p, s in sc["hits"]) or None
    return df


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


def _cache_path(root: Path, ticker: str, acc: str) -> Path:
    return root / "store" / "filings_text" / "raw" / ticker / f"{acc}.json.gz"


def _read_cache(root: Path, ticker: str, acc: str):
    p = _cache_path(root, ticker, acc)
    if not p.exists():
        return None
    with gzip.open(p, "rt", encoding="utf-8") as fh:
        return [tuple(x) for x in json.load(fh)]


def _write_cache(root: Path, ticker: str, acc: str, docs) -> None:
    p = _cache_path(root, ticker, acc)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    with gzip.open(tmp, "wt", encoding="utf-8") as fh:
        json.dump([list(d) for d in docs], fh)
    tmp.replace(p)


def _save(out_dir: Path, t: str, keep, rows, cfg: dict | None = None) -> pd.DataFrame:
    new = pd.DataFrame(rows, columns=COLS)
    allr = (pd.concat([keep, new], ignore_index=True) if len(new) else keep) if keep is not None and len(keep) else new
    if cfg is not None:
        allr = first_only(allr, cfg)
    tmp = out_dir / f"{t}.parquet.tmp"
    allr.to_parquet(tmp, index=False)
    tmp.replace(out_dir / f"{t}.parquet")
    return allr


def run(cfg: dict, root: Path, get_json, get_text, tickers: list[str], limit: int | None = None, log=print,
        cache_only: bool = False) -> dict:
    """Score the not-yet-scored 8-Ks per ticker. get_json/get_text(url) -> parsed JSON / str, or None on 404.
    Already-scored accessions are skipped (rerun = only new filings). limit = at most this many per ticker (pilot).
    cache_text (config, default off): keep each filing's stripped text gzipped under store/filings_text/raw/ (data
    root, never git) so a rules change re-scores from disk with no SEC requests. cache_only = never fetch: filings
    with no cached text are left unscored (rescore). save_every: progress is saved every N filings, so a stop
    mid-ticker keeps the work already done."""
    S = settings(cfg)
    out_dir = root / "store" / "filings_text"
    out_dir.mkdir(parents=True, exist_ok=True)
    rid = rules_id(cfg)
    use_cache = bool(S.get("cache_text"))
    every = int(S.get("save_every") or 0)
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
        keep = old[old["rules_id"] == rid].reset_index(drop=True) if old is not None and len(old) else None
        done = set(keep["accession"]) if keep is not None else set()
        todo = todo[~todo["accession"].isin(done)]
        if limit is not None:
            todo = todo.head(limit)
        rows, failed, missing = [], 0, 0
        for r in todo.itertuples(index=False):
            acc = str(r.accession)
            try:
                base = filing_url(r.cik, acc)
                docs = _read_cache(root, t, acc) if (use_cache or cache_only) else None
                skipped = 0
                if docs is None:
                    if cache_only:
                        missing += 1
                        continue
                    idx = get_json(S["archive_index_url"].format(cik=int(r.cik), acc=acc.replace("-", "")))
                    names, skipped = pick_docs(idx, acc, cfg)
                    if r.primary_doc and r.primary_doc not in names:
                        names = [r.primary_doc] + names[:max(0, S["max_docs"] - 1)]
                    docs = [(n, strip_html(get_text(base + n) or "")) for n in names]
                    if use_cache:
                        _write_cache(root, t, acc, docs)
                sc = score(docs, r.items, cfg)
                rows.append({"ticker": t, "cik": int(r.cik), "accession": acc, "form": r.form, "items": r.items,
                             "filed": r.filed, "accepted": r.accepted, "severity": sc["severity"],
                             "driver": sc["driver"], "hits": "; ".join(f"{p} ({s:+d})" for p, s in sc["hits"]) or None,
                             "rule_hits": json.dumps(sc["rule_hits"]),
                             "docs_read": len(docs), "docs_skipped": skipped,
                             "chars_read": sum(len(x or "") for _, x in docs), "url": base,
                             "rules_id": rid, "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
            except Exception as e:  # noqa: BLE001 - one filing failing never stops the rest; it is retried next run
                failed += 1
                log(f"{t} {acc}: FAILED {str(e)[:120]}")
            if every and len(rows) and len(rows) % every == 0:
                _save(out_dir, t, keep, rows, cfg)                # checkpoint: a stop keeps what is done
        allr = _save(out_dir, t, keep, rows, cfg)
        new = len(rows)
        scored = int(allr["severity"].notna().sum()) if len(allr) else 0
        results[t] = {"ok": failed == 0, "new": new, "failed": failed, "total": len(allr), "with_hits": scored,
                      "no_cache": missing}
        log(f"{t}: {new} new filings scored ({failed} failed{f', {missing} not cached' if missing else ''}), "
            f"{len(allr)} total, {scored} with keyword hits")
    return {"results": results}


def examples(cfg: dict, root: Path, tickers: list[str], per_bucket: int = 12, seed: int = 20261210,
             buckets=(-3, -2), chars: int = 150) -> list[dict]:
    """Random scored filings per severity bucket, with the text around the hit, for a hand check of the labels.
    Text only (cached by cache_text): never prices, returns or anything that peeks at an outcome."""
    rid = rules_id(cfg)
    S = settings(cfg)
    frames = [f for f in (read_text_scores(root, t) for t in tickers) if f is not None and len(f)]
    if not frames:
        return []
    df = pd.concat(frames, ignore_index=True)
    df = df[df["rules_id"] == rid]
    out = []
    for b in buckets:
        sub = df[df["severity"] == b]
        sub = sub.sample(min(per_bucket, len(sub)), random_state=seed) if len(sub) else sub
        for r in sub.sort_values(["ticker", "filed"]).itertuples(index=False):
            phrase = str(r.hits or "").split(" (")[0]
            snip = None
            docs = _read_cache(root, r.ticker, r.accession)
            if docs is not None and phrase:
                low = _prep(" ".join(t or "" for _, t in docs), S)
                m = _pattern([phrase]).search(low)
                if m:
                    snip = re.sub(r"\s+", " ", low[max(0, m.start() - chars // 2):m.end() + chars // 2]).strip()
            out.append({"bucket": b, "ticker": r.ticker, "filed": str(pd.Timestamp(r.filed).date()),
                        "items": r.items, "hits": r.hits, "evidence": snip, "url": r.url})
    return out
