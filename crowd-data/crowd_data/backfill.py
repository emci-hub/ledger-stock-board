"""Backfill (emci 2026-12-11 18:05Z): read every cached 8-K the reader has not labelled yet, under the SAME reader version
as exam 10. Budget is its own total cap (`backfill.total_cap_usd`, default $114) summed over every run whose reason starts
with "backfill", never mixed with the $1/day daily cap. Cached text only, resumable (labels are keyed by accession +
prompt_id, so nothing is silently re-read), stops at the cap and says what it spent.
"""
from __future__ import annotations

import contextlib
import copy
import os
import time
from pathlib import Path

from . import filing_ai as FA

REASON_PREFIX = "backfill"


def settings(cfg: dict) -> dict:
    return cfg["driver_lab"]["backfill"]


def spent_so_far(root: Path) -> float:
    return round(sum(float(r.get("spent_usd") or 0) for r in FA._read_manifest(root).get("runs", [])
                     if str(r.get("reason") or "").startswith(REASON_PREFIX)), 4)


def remaining(cfg: dict, root: Path) -> float:
    return round(max(0.0, float(settings(cfg)["total_cap_usd"]) - spent_so_far(root)), 4)


def all_tickers(root: Path) -> list[str]:
    d = root / "store" / "filings_text"
    return sorted(p.stem for p in d.glob("*.parquet")) if d.exists() else []


def ai_cfg(cfg: dict, root: Path) -> dict:
    c = copy.deepcopy(cfg)
    c["driver_lab"]["filing_ai"]["budget"]["cap_usd"] = remaining(cfg, root)
    return c


def gate(cfg: dict, root: Path, tickers: list[str], reason: str | None, confirm: bool, limit=None) -> tuple[bool, list[str], dict]:
    S = settings(cfg)
    plan = FA.plan_run(ai_cfg(cfg, root), root, tickers, limit=limit)
    ok, lines = FA.gate_check(plan, reason, confirm)
    extra = []
    if (S.get("expect_prompt_id") or "") and FA.prompt_id(cfg) != S["expect_prompt_id"]:
        extra.append(f"REFUSED: reader version {FA.prompt_id(cfg)} is not the expected {S['expect_prompt_id']}.")
    if not str(reason or "").startswith(REASON_PREFIX):
        extra.append(f"REFUSED: --reason must start with '{REASON_PREFIX}' so the spend is counted against the backfill cap.")
    lines.insert(0, f"backfill budget: ${spent_so_far(root)} spent of ${S['total_cap_usd']}; ${remaining(cfg, root)} left.")
    if extra:
        ok = False
        lines = [l for l in lines if not l.startswith("DRY RUN")] + extra
    return ok, lines, plan


class Busy(Exception):
    pass


@contextlib.contextmanager
def run_lock(root: Path, max_age_hours: float = 14.0):
    """One label writer at a time (backfill and the daily run write the same per-ticker files). A lock older than
    max_age_hours is treated as dead (crashed run) and replaced."""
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
