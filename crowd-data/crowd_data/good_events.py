"""Good-news events (unified app, emci 2026-12-11), RULE-BASED and NOT reader-validated: no exam ever covered positives.
Free, no AI. Three sources, one frozen mapping (config `driver_lab.good_events`, written before any result):
  (a) reader stage-1 `tone == good` on already-labelled filings (any version), class READER_GOOD;
  (b) EPS surprise from the earnings store (real reported vs estimate), class EARNINGS_BEAT; a beat on the same Day 0 as a
      guidance raise becomes BEAT_AND_RAISE;
  (c) positive keyword hits already scored on cached 8-K text (guidance raise, record results, buyback, dividend raise,
      contract, index add, FDA approval, partnership).
Grades are 0-10 from the config table. Rows look like reader-feed rows (tier "good") so they join to price the same way.
"""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd

from . import filing_ai as FA, filing_text as FT

LABEL = "GOOD: rule-based grade, not reader-validated (no exam covered positives)"
COLS = ["ticker", "accession", "day0", "accepted", "items", "category", "tier", "grade", "quote", "reason", "label",
        "prompt_id", "model", "current_version"]
_HIT = re.compile(r"^(.*?) \(\+(\d)\)$")


def settings(cfg: dict) -> dict:
    return cfg["driver_lab"]["good_events"]


def class_of_phrase(phrase: str, cfg: dict) -> str | None:
    p = phrase.lower()
    for cls, spec in settings(cfg)["phrase_classes"].items():
        if p in [x.lower() for x in spec["phrases"]]:
            return cls
    return None


def eps_grade(surprise_pct, cfg: dict) -> int | None:
    """Frozen bands: below the first band's floor = not a beat; None when the surprise is unknown (never a default)."""
    if surprise_pct is None or not np.isfinite(surprise_pct):
        return None
    g = None
    for floor, grade in settings(cfg)["eps_bands"]:
        if surprise_pct >= floor:
            g = grade
    return g


def _row(t, acc, day, accepted, items, cls, grade, quote, reason):
    return {"ticker": t, "accession": acc, "day0": pd.Timestamp(day), "accepted": accepted, "items": items, "category": cls,
            "tier": "good", "grade": grade, "quote": quote, "reason": reason, "label": LABEL, "prompt_id": None,
            "model": None, "current_version": True}


def from_text(scores: pd.DataFrame | None, cfg: dict, ticker: str) -> list[dict]:
    out = []
    if scores is None or not len(scores) or "hits" not in scores:
        return out
    for r in scores.itertuples(index=False):
        if not isinstance(r.hits, str):
            continue
        best = None
        for h in r.hits.split("; "):
            m = _HIT.match(h.strip())
            if not m:
                continue
            cls = class_of_phrase(m.group(1), cfg)
            if cls:
                g = settings(cfg)["phrase_classes"][cls]["grade"]
                if best is None or g > best[1]:
                    best = (cls, g, m.group(1))
        if best:
            out.append(_row(ticker, r.accession, r.filed, getattr(r, "accepted", None), r.items, best[0], best[1], best[2],
                            f"keyword rule hit: {best[2]}"))
    return out


def from_earnings(earn: pd.DataFrame | None, cfg: dict, ticker: str) -> list[dict]:
    out = []
    if earn is None or not len(earn) or "surprise_pct" not in earn:
        return out
    for r in earn.itertuples(index=False):
        g = eps_grade(getattr(r, "surprise_pct", np.nan), cfg)
        if g is None:
            continue
        w = str(getattr(r, "when", "") or "").lower()
        bmo = any(s in w for s in ("before", "bmo", "pre"))
        amc = any(s in w for s in ("after", "amc", "post"))
        if not (bmo or amc):
            continue                                            # unknown timing: skipped, never guessed
        day = pd.Timestamp(r.report_date)
        acc_at = pd.Timestamp(f"{day.date()} {'12:00' if bmo else '22:00'}", tz="UTC")     # 07:00 / 17:00 ET
        out.append(_row(ticker, f"EPS-{ticker}-{day.date()}", day, acc_at, "EPS", "EARNINGS_BEAT", g,
                        f"surprise {r.surprise_pct:+.1f}%", "reported EPS above estimate"))
    return out


def from_reader_tone(labels: pd.DataFrame | None, cfg: dict, ticker: str) -> list[dict]:
    out = []
    if labels is None or not len(labels) or "tone" not in labels:
        return out
    d = labels[(labels["tone"] == "good") & labels["new_info"].fillna(False).astype(bool)]
    d = d.drop_duplicates("accession", keep="last")
    for r in d.itertuples(index=False):
        out.append(_row(ticker, r.accession, r.filed, None, getattr(r, "items", None), "READER_GOOD",
                        settings(cfg)["reader_good_grade"], (r.quote or "")[:200], "reader read the 8-K as good news (tone only)"))
    return out


def merge_beat_and_raise(rows: list[dict], cfg: dict) -> list[dict]:
    """A beat and a guidance raise on the same Day 0 (or the filing day itself) become one BEAT_AND_RAISE."""
    S = settings(cfg)
    df = pd.DataFrame(rows)
    if df.empty:
        return rows
    drop = set()
    add = []
    beats = df[df["category"] == "EARNINGS_BEAT"]
    raises = df[df["category"] == "GUIDANCE_RAISE"]
    for b in beats.itertuples():
        near = raises[(raises["ticker"] == b.ticker) & ((pd.to_datetime(raises["day0"]) - b.day0).abs() <= pd.Timedelta(days=S["beat_raise_days"]))]
        if len(near):
            drop.add(b.Index)
            drop.update(near.index)
            add.append(_row(b.ticker, b.accession, b.day0, b.accepted, "EPS+raise", "BEAT_AND_RAISE", S["beat_and_raise_grade"],
                            f"{b.quote}; {near.iloc[0]['quote']}", "EPS beat and guidance raise within the window"))
    keep = [r for i, r in enumerate(rows) if i not in drop]
    return keep + add


def build(cfg: dict, root: Path, tickers: list[str]) -> pd.DataFrame:
    rows = []
    store = root / "store"
    for t in tickers:
        ep = store / "earnings" / f"{t}.parquet"
        rows += from_earnings(pd.read_parquet(ep) if ep.exists() else None, cfg, t)
        rows += from_text(FT.read_text_scores(root, t), cfg, t)
        rows += from_reader_tone(FA.read_labels(root, t), cfg, t)
    rows = merge_beat_and_raise(rows, cfg)
    if not rows:
        return pd.DataFrame({c: pd.Series(dtype="object") for c in COLS})
    df = pd.DataFrame(rows)[COLS]
    return df.drop_duplicates(["ticker", "accession"]).reset_index(drop=True)
