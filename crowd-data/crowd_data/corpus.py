"""Filing corpus (emci 19:23Z 2026-12-10): every pulled 8-K is kept locally so exams score from disk and only NEW filings
cost SEC pulls. Three stores under <data_root>/store (never git):

- filings_text/raw/<TICKER>/<accession>.json.gz  the stripped text (filing_text.cache_text), written by `driver_lab text`
- corpus/manifest.parquet                        one row per cached filing: hash, size, docs, chars, cached time, status
- corpus/hand_labels.parquet                     every hand label from every exam sheet, versioned, never overwritten

Clean-up rule (emci): auto-remove ONLY duplicates and corrupt pulls. Borderline and disagreed rows are never removed:
they are flagged and tiered (contested / borderline / clear), because they are the valuable ones.
AI labels are already versioned in store/filings_ai (one row per accession per prompt_id, labelled_at)."""
from __future__ import annotations

import gzip
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

HAND_COLS = ["ticker", "filed", "items", "url", "real_bad", "grade", "buried", "borderline", "note", "labeller",
             "sheet", "label_version", "imported_at"]


def settings(cfg: dict) -> dict:
    return (cfg.get("driver_lab") or {}).get("corpus") or {}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def raw_dir(root: Path) -> Path:
    return root / "store" / "filings_text" / "raw"


def corpus_dir(root: Path) -> Path:
    d = root / "store" / "corpus"
    d.mkdir(parents=True, exist_ok=True)
    return d


def inspect_file(p: Path, min_chars: int) -> dict:
    """One cached filing -> manifest row. status: ok | thin (under min_chars, kept, flagged) | empty (no text at all:
    a failed pull) | corrupt (unreadable gzip / JSON / shape)."""
    row = {"ticker": p.parent.name, "accession": p.name.replace(".json.gz", ""), "path": str(p), "bytes": p.stat().st_size,
           "cached_at": datetime.fromtimestamp(p.stat().st_mtime, timezone.utc).isoformat(timespec="seconds"),
           "sha1": None, "n_docs": None, "chars": None, "status": "corrupt"}
    try:
        with gzip.open(p, "rt", encoding="utf-8") as fh:
            docs = json.load(fh)
        if not isinstance(docs, list) or not all(isinstance(d, list) and len(d) == 2 for d in docs):
            return row
        chars = sum(len(d[1] or "") for d in docs)
        row.update(sha1=hashlib.sha1(json.dumps(docs, sort_keys=True).encode()).hexdigest(), n_docs=len(docs),
                   chars=chars, status="empty" if chars == 0 else "thin" if chars < min_chars else "ok")
    except Exception:  # noqa: BLE001 - any read failure = corrupt pull
        pass
    return row


def scan(cfg: dict, root: Path) -> pd.DataFrame:
    """Manifest of every cached filing. Same accession cached under two tickers (predecessor CIKs) is flagged
    `dup_other_ticker`, never removed (both stores point at it)."""
    S = settings(cfg)
    rows = [inspect_file(p, int(S.get("min_chars", 200))) for p in sorted(raw_dir(root).glob("*/*.json.gz"))]
    df = pd.DataFrame(rows, columns=["ticker", "accession", "path", "bytes", "cached_at", "sha1", "n_docs", "chars", "status"])
    df["dup_other_ticker"] = df.duplicated("accession", keep=False)
    df["checked_at"] = _now()
    return df


def dedupe_store(df: pd.DataFrame, key: list[str], time_col: str) -> tuple[pd.DataFrame, int]:
    """Exact duplicates only: same key (e.g. accession + prompt_id) kept once, newest time_col wins. Returns (kept, n
    removed). Rows that differ in key are never touched."""
    if df is None or not len(df) or not set(key) <= set(df.columns):
        return df, 0
    d = df.sort_values(time_col, na_position="first") if time_col in df else df
    kept = d.drop_duplicates(key, keep="last").sort_index()
    return kept, len(df) - len(kept)


def check(cfg: dict, root: Path, fix: bool = False, log=print) -> dict:
    """Scan the corpus; with fix=True remove corrupt / empty cached files (re-pulled by the next `text` run) and exact
    duplicate rows in the AI-label and text-score stores. Every removal is appended to corpus/removed.csv."""
    man = scan(cfg, root)
    removed = []
    if fix:
        for r in man[man["status"].isin(["corrupt", "empty"])].itertuples(index=False):
            Path(r.path).unlink(missing_ok=True)
            removed.append({"what": "cache_file", "ticker": r.ticker, "accession": r.accession, "reason": r.status})
        man = man[~man["status"].isin(["corrupt", "empty"]) ]
    dups = {}
    for name, sub, key, tcol in (("filings_ai", "filings_ai", ["accession", "prompt_id"], "labelled_at"),
                                 ("filings_text", "filings_text", ["accession", "rules_id"], "fetched_at")):
        n_all = 0
        for p in sorted((root / "store" / sub).glob("*.parquet")):
            df = pd.read_parquet(p)
            kept, n = dedupe_store(df, key, tcol)
            n_all += n
            if fix and n:
                tmp = p.with_suffix(".parquet.tmp")
                kept.to_parquet(tmp, index=False)
                tmp.replace(p)
                removed.append({"what": f"{name}_rows", "ticker": p.stem, "accession": None, "reason": f"{n} exact duplicates"})
        dups[name] = n_all
    out = corpus_dir(root)
    man.to_parquet(out / "manifest.parquet", index=False)
    if removed:
        rm = pd.DataFrame(removed).assign(removed_at=_now())
        f = out / "removed.csv"
        rm.to_csv(f, mode="a", header=not f.exists(), index=False)
    st = man["status"].value_counts().to_dict()
    res = {"files": len(man), "status": st, "dup_other_ticker": int(man["dup_other_ticker"].sum()),
           "duplicate_rows": dups, "removed": len(removed), "tickers": int(man["ticker"].nunique()) if len(man) else 0,
           "bytes": int(man["bytes"].sum()) if len(man) else 0}
    log(f"corpus: {res['files']} cached filings on {res['tickers']} tickers ({res['bytes'] / 1e6:.1f} MB), status {st}, "
        f"duplicate rows {dups}, {'removed ' + str(len(removed)) if fix else 'nothing removed (report only)'}")
    return res


# ---- hand labels: every exam sheet, versioned, flagged and tiered (never removed) ----
def _read_sheet(p: Path, labeller: str) -> pd.DataFrame:
    df = pd.read_csv(p)
    if not {"ticker", "filed"} <= set(df.columns):
        return pd.DataFrame(columns=HAND_COLS)
    df["filed"] = pd.to_datetime(df["filed"]).dt.date.astype(str)
    for c in HAND_COLS:
        if c not in df:
            df[c] = np.nan
    df["labeller"] = df["labeller"].fillna(labeller)
    df["sheet"] = p.stem
    lab = pd.to_numeric(df["real_bad"], errors="coerce").notna() | pd.to_numeric(df["grade"], errors="coerce").notna()
    return df.loc[lab, HAND_COLS[:-2]]


def import_hand(cfg: dict, root: Path, files: list[Path], labeller: str = "claude_hand") -> pd.DataFrame:
    """Add labelled rows from exam sheets to corpus/hand_labels.parquet. A row already stored with the same labels is
    skipped; a CHANGED label for the same (sheet, ticker, filed, labeller) is added as a new label_version (the old one
    stays). Nothing is ever deleted."""
    f = corpus_dir(root) / "hand_labels.parquet"
    old = pd.read_parquet(f) if f.exists() else pd.DataFrame(columns=HAND_COLS)
    new = pd.concat([_read_sheet(Path(p), labeller) for p in files], ignore_index=True) if files else pd.DataFrame(columns=HAND_COLS)
    key = ["sheet", "ticker", "filed", "labeller"]
    sig = lambda d: d[["real_bad", "grade", "buried", "borderline"]].apply(pd.to_numeric, errors="coerce").astype(  # noqa: E731
        float).astype(str).agg("|".join, axis=1)
    rows = []
    for r in new.assign(lab_sig=sig(new) if len(new) else []).itertuples(index=False):   # no leading _ (itertuples)
        prev = old[(old["sheet"] == r.sheet) & (old["ticker"] == r.ticker) & (old["filed"] == r.filed)
                   & (old["labeller"] == r.labeller)] if len(old) else old
        if len(prev) and sig(prev.tail(1)).iloc[0] == r.lab_sig:
            continue
        d = {c: getattr(r, c) for c in HAND_COLS[:-2]}
        d.update(label_version=int(prev["label_version"].max()) + 1 if len(prev) else 1, imported_at=_now())
        rows.append(d)
    add = pd.DataFrame(rows, columns=HAND_COLS)
    allr = (pd.concat([old, add], ignore_index=True) if len(old) else add) if rows else old
    for c in ("real_bad", "grade", "buried", "borderline"):
        allr[c] = pd.to_numeric(allr[c], errors="coerce")
    allr["note"] = allr["note"].astype("string")
    tmp = f.with_suffix(".parquet.tmp")
    allr.to_parquet(tmp, index=False)
    tmp.replace(f)
    return allr


def tiers(cfg: dict, hand: pd.DataFrame, ai: pd.DataFrame | None = None, min_grade: float = 7) -> pd.DataFrame:
    """One row per (ticker, filed): human votes (latest version per labeller and sheet), AI disagreement across prompt
    versions, and a tier: contested (humans disagree, or a human and an AI label disagree), borderline (a labeller
    marked it), clear. Report only: nothing is removed."""
    if hand is None or not len(hand):
        return pd.DataFrame()
    h = hand.sort_values("label_version").drop_duplicates(["sheet", "ticker", "filed", "labeller"], keep="last").copy()
    rb = pd.to_numeric(h["real_bad"], errors="coerce")
    gr = pd.to_numeric(h["grade"], errors="coerce")
    h["bad"] = rb.where(rb.notna(), np.where(gr.notna(), (gr >= min_grade).astype(float), np.nan))
    g = h.groupby(["ticker", "filed"]).agg(votes=("bad", "count"), bad_votes=("bad", "sum"),
                                            labellers=("labeller", lambda x: ",".join(sorted(set(x)))),
                                            sheets=("sheet", lambda x: ",".join(sorted(set(x)))),
                                            borderline=("borderline", "max"), grade_min=("grade", "min"),
                                            grade_max=("grade", "max")).reset_index()
    g["human_split"] = (g["bad_votes"] > 0) & (g["bad_votes"] < g["votes"])
    g["ai_disagree"] = 0
    if ai is not None and len(ai):
        a = ai.copy()
        a["filed"] = pd.to_datetime(a["filed"]).dt.date.astype(str)
        a["ai_bad"] = (pd.to_numeric(a["severity"], errors="coerce") < 0).astype(int)
        a = a.groupby(["ticker", "filed", "prompt_id"])["ai_bad"].max().reset_index()
        m = a.merge(g[["ticker", "filed", "bad_votes", "votes"]], on=["ticker", "filed"])
        m["dis"] = (m["ai_bad"] == 1) != (m["bad_votes"] * 2 > m["votes"])
        dis = m.groupby(["ticker", "filed"])["dis"].sum()
        g["ai_disagree"] = [int(dis.get((t, d), 0)) for t, d in zip(g["ticker"], g["filed"])]
    g["tier"] = np.where(g["human_split"] | (g["ai_disagree"] > 0), "contested",
                         np.where(g["borderline"].fillna(0) >= 1, "borderline", "clear"))
    return g


# ---- burned questions + the locked AI-race holdout (emci 19:27Z) ----
def ai_race(cfg: dict) -> dict:
    return (cfg.get("driver_lab") or {}).get("ai_race") or {}


def ai_race_tickers(cfg: dict) -> list[str]:
    """AI-race universe: tickers, plus tickers_ext when dial use_ext is on (exam 9 refill, EXAM9 Amendment 2), minus
    any reserved branch-out name (those never enter a home-exam sheet)."""
    A = ai_race(cfg)
    names = list(A.get("tickers") or []) + (list(A.get("tickers_ext") or []) if A.get("use_ext") else [])
    res = set(A.get("reserved_branch_out") or [])
    out = []
    for t in names:
        if t not in res and t not in out:
            out.append(t)
    return out


def is_holdout(ticker: str, day: str, cfg: dict) -> bool:
    """Locked AI-race holdout: a fixed share of AI-race filing DAYS, chosen by a seeded hash of (ticker, day) so the
    split never moves when new filings arrive. Holdout days never enter an exam sheet until the final pre-paper test."""
    A = ai_race(cfg)
    if not A.get("enabled") or ticker not in set(ai_race_tickers(cfg)):
        return False
    h = hashlib.sha1(f"{A['holdout_seed']}|{ticker}|{day}".encode()).hexdigest()
    return int(h[:8], 16) / 0xFFFFFFFF < float(A["holdout_share"])


def burned(root: Path, reports: Path) -> pd.DataFrame:
    """Every filing day any exam sheet has ever drawn (graded or not, void folders included) = burned: it never
    re-enters a test. Rebuilt from the sheets each time and saved to corpus/burned.parquet (first sheet that drew it)."""
    rows = []
    pats = ("*_gold.csv", "*_all.csv", "*spotcheck*.csv", "fresh_gold*.csv")
    seen_files = sorted({p for pat in pats for p in reports.rglob(pat)})
    for p in seen_files:
        try:
            df = pd.read_csv(p, usecols=lambda c: c in ("ticker", "filed"))
        except Exception:  # noqa: BLE001 - a sheet that cannot be read burns nothing, it is reported by the caller
            continue
        if not {"ticker", "filed"} <= set(df.columns):
            continue
        df["filed"] = pd.to_datetime(df["filed"]).dt.date.astype(str)
        df["sheet"] = str(p.relative_to(reports))
        df["sheet_time"] = datetime.fromtimestamp(p.stat().st_mtime, timezone.utc).isoformat(timespec="seconds")
        rows.append(df)
    b = (pd.concat(rows, ignore_index=True).sort_values("sheet_time").drop_duplicates(["ticker", "filed"])
         if rows else pd.DataFrame(columns=["ticker", "filed", "sheet", "sheet_time"]))
    b.to_parquet(corpus_dir(root) / "burned.parquet", index=False)
    return b
