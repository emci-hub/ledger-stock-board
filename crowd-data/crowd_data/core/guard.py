"""Auto-pause (PROJECT_CONTEXT 8b.4): picks stop after N straight losing picks, or when calibration drifts,
until emci reviews and writes <data_root>/signals/resume.json ({"after": "YYYY-MM-DD", "note": "..."}).

While paused, tickets are still written and graded (rule 11) but the judge picks none of them.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from .calibration import drift, pairs_from_tickets


def resume_after(root: Path) -> pd.Timestamp | None:
    p = root / "signals" / "resume.json"
    if not p.exists():
        return None
    return pd.Timestamp(json.loads(p.read_text(encoding="utf-8"))["after"])


def pause_state(ledger: dict[str, dict], cfg: dict, resume: pd.Timestamp | None = None) -> dict:
    g = cfg["signals"]["guard"]
    closed = [t for t in ledger.values() if t.get("call") in ("CALL", "PUT") and (t.get("judge") or {}).get("picked")
              and t.get("status") != "open" and (t.get("outcome") or {}).get("return_pct") is not None]
    if resume is not None:
        closed = [t for t in closed if pd.Timestamp(t["signal_date"]) > resume]
    closed.sort(key=lambda t: ((t["outcome"].get("exit_date") or t["signal_date"]), t["signal_date"]))
    streak = 0
    for t in reversed(closed):
        if t["outcome"]["return_pct"] > 0:
            break
        streak += 1
    reasons = []
    if streak >= g["max_losing_streak"]:
        reasons.append(f"{streak} losing picks in a row")
    dr = drift(pairs_from_tickets(closed, cfg), cfg)
    reasons += [f"{line} chances drifted (said {d['stated']}%, happened {d['actual']}%)" for line, d in dr.items()
                if d["drift"]]
    return {"paused": bool(reasons), "reasons": reasons, "losing_streak": streak, "calibration": dr,
            "resume_after": None if resume is None else str(resume.date())}


def apply_pause(tickets: list[dict], state: dict) -> None:
    if not state["paused"]:
        return
    why = "auto-paused: " + "; ".join(state["reasons"]) + " (shadow trade until emci reviews)"
    for t in tickets:
        if t["judge"]["picked"]:
            t["judge"]["picked"] = False
            t["judge"]["reason"] = why
