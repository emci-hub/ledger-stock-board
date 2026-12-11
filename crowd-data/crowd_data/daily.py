"""Daily path (app build piece 2). Two steps, neither scheduled by this code:

  daily-list  FREE, no AI, no network: lists 8-Ks (already fetched by fetch_filings.py + `text`) filed in the last
              `lookback_days` that are not yet labelled under the current reader version.
  daily-ai    ONE capped AI run per UTC day on exactly that list. Same gates as filing-ai (dry run unless --confirm,
              --reason required, no re-reads without reason) plus: `cap_usd` must be set (null = refused, emci sets it),
              the list may not exceed `max_filings` (refused, never silently truncated), and a second run the same
              UTC day is refused.
"""
from __future__ import annotations

import contextlib
import copy
import os
import time
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from . import filing_ai as FA


def settings(cfg: dict) -> dict:
    return cfg["driver_lab"]["daily"]


def _start(cfg: dict, today) -> str:
    return str((pd.Timestamp(today) - timedelta(days=int(settings(cfg)["lookback_days"]))).date())


def new_filings(cfg: dict, root: Path, tickers: list[str], today=None) -> pd.DataFrame:
    today = today or date.today().isoformat()
    start = pd.Timestamp(_start(cfg, today))
    pid = FA.prompt_id(cfg)
    rows = []
    for t in tickers:
        c = FA.candidates(cfg, root, t)
        c = c[pd.to_datetime(c["filed"]) >= start] if len(c) else c
        old = FA.read_labels(root, t)
        have = set(old.loc[old["prompt_id"] == pid, "accession"]) if old is not None and len(old) else set()
        c = c[~c["accession"].isin(have)]
        if len(c):
            rows.append(c.assign(ticker=t)[["ticker", "accession", "filed", "items"]])
    if not rows:
        return pd.DataFrame({c: pd.Series(dtype="object") for c in ["ticker", "accession", "filed", "items"]})
    return pd.concat(rows, ignore_index=True).sort_values(["filed", "ticker"]).reset_index(drop=True)


def ai_cfg(cfg: dict) -> dict:
    """filing-ai config with the daily cap as its hard cap (null stays null = refused)."""
    c = copy.deepcopy(cfg)
    c["driver_lab"]["filing_ai"]["budget"]["cap_usd"] = settings(cfg).get("cap_usd")
    return c


def ran_today(root: Path, today: str) -> bool:
    return any(str(r.get("at", ""))[:10] == today and str(r.get("reason") or "").startswith("daily")
               for r in FA._read_manifest(root).get("runs", []))              # backfill / exam runs do not use up the day


def gate(cfg: dict, root: Path, tickers: list[str], reason: str | None, confirm: bool, today=None) -> tuple[bool, list[str]]:
    today = today or date.today().isoformat()
    S = settings(cfg)
    plan = FA.plan_run(ai_cfg(cfg), root, tickers, start=_start(cfg, today))
    ok, lines = FA.gate_check(plan, reason, confirm)
    extra = []
    if plan["to_read"] > int(S["max_filings"]):
        extra.append(f"REFUSED: {plan['to_read']} new filings is over daily.max_filings {S['max_filings']} (not truncated).")
    want = S.get("expect_prompt_id")
    if want and FA.prompt_id(cfg) != want:
        extra.append(f"REFUSED: reader version {FA.prompt_id(cfg)} is not the expected {want} (check config.local.yaml dials).")
    if ran_today(root, today):
        extra.append(f"REFUSED: a run already ran today ({today} UTC); one AI run per day.")
    if not (reason or "").strip():
        extra.append("REFUSED: --reason is required for the daily run.")
    if extra:
        ok = False
        lines = [l for l in lines if not l.startswith("DRY RUN")] + extra
    return ok, lines


class Busy(Exception):
    pass


@contextlib.contextmanager
def run_lock(root: Path, max_age_hours: float = 14.0):
    """One label writer at a time. A lock older than max_age_hours is a crashed run and is replaced."""
    p = root / "store" / "filings_ai" / "_run.lock"
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists() and time.time() - p.stat().st_mtime > max_age_hours * 3600:
        p.unlink()
    try:
        fd = os.open(str(p), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise Busy(f"another label run holds {p}")
    try:
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        yield
    finally:
        with contextlib.suppress(FileNotFoundError):
            p.unlink()
