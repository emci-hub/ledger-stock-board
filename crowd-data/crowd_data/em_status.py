"""Em Station status file: one small read-only summary of the daily run, written to <data_root>/em-status.json
(never served by the website, no private data). Format em-feed/1. Facts we do not really have are left out.

status (from the run file's own health block, not the exit code):
  down      no ticker had usable data (or the run errored out)
  degraded  under 90% of tickers had usable data
  ok        90% or more had usable data
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pandas as pd

OK_SHARE = 0.9
MAX_BYTES = 32 * 1024
FILE_NAME = "em-status.json"


def decide(checked: int, usable: int) -> str:
    if checked <= 0 or usable <= 0:
        return "down"
    return "ok" if usable / checked >= OK_SHARE else "degraded"


def _z(ts) -> str:
    t = pd.Timestamp(ts)
    t = t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def _latest_run(root: Path) -> dict | None:
    files = sorted((Path(root) / "signals" / "runs").glob("*.json"))
    if not files:
        return None
    return json.loads(files[-1].read_text(encoding="utf-8"))


def _market(root: Path) -> str | None:
    p = Path(root) / "store" / "stocks" / "SPY.parquet"
    if not p.exists():
        return None
    cols = ["date", "close", "split_factor"]
    df = pd.read_parquet(p)
    df = df[[c for c in cols if c in df.columns]].dropna(subset=["close"]).sort_values("date").tail(2)
    if len(df) < 2:
        return None
    if "split_factor" in df and df["split_factor"].nunique(dropna=False) > 1:
        return None                                    # a split between the two closes: no honest day change
    prev, last = float(df["close"].iloc[0]), float(df["close"].iloc[1])
    if prev <= 0:
        return None
    day = pd.Timestamp(df["date"].iloc[1]).date()
    return f"SPY {(last / prev - 1) * 100:+.1f}% to {last:.2f} ({day} close)"


def _headline(status: str, day: str, checked: int, usable: int, picked: int) -> str:
    if status == "down":
        s = f"Daily run for {day} had no usable data for any of {checked} names, so no picks."
    else:
        s = f"Daily run for {day}: {usable} of {checked} names usable, {picked} pick{'s' if picked != 1 else ''}."
        if status == "degraded":
            s = f"Daily run for {day}: only {usable} of {checked} names had usable data, {picked} pick{'s' if picked != 1 else ''}."
    return s[:140]


def build(root: Path) -> dict | None:
    doc = _latest_run(root)
    if doc is None:
        return None
    h = doc["health"]
    checked = int(h["tickers_checked"])
    usable = checked - len(h.get("data_problems") or {})
    status = decide(checked, usable)
    picked = sum(1 for t in doc.get("tickets", []) if (t.get("judge") or {}).get("picked"))
    gen = _z(doc["created_at"])
    facts = [{"key": "lastRun", "value": gen}]
    m = _market(root)
    if m:
        facts.append({"key": "market", "value": m})
    facts.append({"key": "tickersWithData", "value": f"{usable} of {checked}"})
    return {"format": "em-feed/1", "app": "crowd-signal", "mode": "live", "generatedAt": gen, "status": status,
            "headline": _headline(status, doc["as_of"], checked, usable, picked), "facts": facts, "milestones": []}


def build_failed(now) -> dict:
    gen = _z(now)
    return {"format": "em-feed/1", "app": "crowd-signal", "mode": "live", "generatedAt": gen, "status": "down",
            "headline": "Daily run failed, so there are no new picks today.",
            "facts": [{"key": "lastRun", "value": gen}], "milestones": []}


def write(root: Path, doc: dict) -> Path:
    data = json.dumps(doc, ensure_ascii=False, indent=2).encode("utf-8")
    if len(data) >= MAX_BYTES:
        raise ValueError("status file over 32 KB")
    dest = Path(root) / FILE_NAME
    tmp = dest.with_name(FILE_NAME + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, dest)
    return dest
