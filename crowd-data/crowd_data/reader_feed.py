"""Reader feed (app build piece 1): the graduated filings reader's stored labels as a labelled Driver Lab / Event Desk
input. Read-only: it never calls the model and never reads a filing, only `store/filings_ai/<ticker>.parquet`.

    CONFIRMED = trusted (exam 10: 22 of 23 anchors, 0 of 547 false alarms).
    WATCH     = soft list, not graded (exam 10: junk 29.8%, over the 20% bar); graded on new days, see watch_grade.
    anything else (clean, unreviewed, missing tier) is dropped: a missing tier never defaults to CONFIRMED.

    python crowd-data/driver_lab.py reader-feed   (dial driver_lab.reader_feed.enabled, default off)
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from . import filing_ai as FA

CONFIRMED_LABEL = "CONFIRMED: trusted reader label (exam 10: 22 of 23 anchors, 0 of 547 false alarms)"
WATCH_LABEL = "WATCH: soft list, not graded (exam 10 junk share 29.8%)"
COLS = ["ticker", "accession", "day0", "items", "category", "tier", "grade", "quote", "reason", "label",
        "prompt_id", "model", "current_version"]


def settings(cfg: dict) -> dict:
    return cfg["driver_lab"]["reader_feed"]


def build(cfg: dict, root: Path) -> pd.DataFrame:
    s = settings(cfg)
    keep = {"confirmed": CONFIRMED_LABEL}
    if s.get("include_watch", True):
        keep["watch"] = WATCH_LABEL
    pid = FA.prompt_id(cfg)
    older = bool(s.get("include_older_versions", True))
    frames = []
    for p in sorted((root / "store" / "filings_ai").glob("*.parquet")):
        d = pd.read_parquet(p)
        if "cascade_tier" not in d:
            continue
        d = d[d["cascade_tier"].isin(keep)].copy()
        if not older and "prompt_id" in d:
            d = d[d["prompt_id"] == pid]
        if d.empty:
            continue
        d["current_version"] = (d["prompt_id"] == pid) if "prompt_id" in d else False
        d["tier"] = d["cascade_tier"]
        d["label"] = d["tier"].map(keep)
        if older:
            d.loc[~d["current_version"], "label"] += "; older reader version (tiered, quote check/redaction differ)"
        d["day0"] = pd.to_datetime(d["filed"])
        for c in COLS:
            if c not in d:
                d[c] = None
        frames.append(d[COLS])
    if not frames:
        return pd.DataFrame({c: pd.Series(dtype="object") for c in COLS})
    out = pd.concat(frames, ignore_index=True)
    out = out.sort_values("current_version", ascending=False, kind="stable")      # the current reader wins a duplicate
    out = out.drop_duplicates(["ticker", "accession"], keep="first")
    return out.sort_values(["day0", "ticker"]).reset_index(drop=True)


def write(cfg: dict, root: Path) -> Path | None:
    """Rebuilds the feed table from the stored labels (a pure function of them, so reruns change nothing)."""
    if not settings(cfg).get("enabled"):
        return None
    d = root / "store" / "driver_lab" / "events"
    d.mkdir(parents=True, exist_ok=True)
    p = d / "filing_reader_feed.parquet"
    build(cfg, root).to_parquet(p, index=False)
    return p
