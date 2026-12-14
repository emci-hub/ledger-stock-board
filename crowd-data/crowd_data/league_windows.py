"""State line and display-only window flags per stock (emci 2026-12-14: size first, direction 50/50 until the anchor-day test earns a lean). The flags say WHAT to expect about the SIZE of a day
(big day, strangle-window candidate, bad-stack caution), never call or put. They are logged before the bell and graded at the close by league_grade. Paper only, display only."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd


def settings(cfg: dict) -> dict:
    return cfg["league"]["anchor"]["windows"]


def size_row(root: Path, cfg: dict, ticker: str) -> dict | None:
    """Newest walk-forward size prediction of the offline league run for this name (labelled with its date; it is NOT a live score)."""
    p = root / cfg["league"]["out_dir"] / "league_size_preds.parquet"
    if not p.exists():
        return None
    d = pd.read_parquet(p)
    d = d[d["ticker"] == ticker]
    if d.empty:
        return None
    r = d.sort_values("date").iloc[-1]
    col = settings(cfg)["size_engine_col"]
    if col not in d.columns:
        return None
    return {"date": str(pd.Timestamp(r["date"]).date()), "p": float(r[col]), "base": float(r["p_base_rate"]) if "p_base_rate" in d.columns else None}


def iv_word(p: float | None, cfg: dict) -> str:
    if p is None:
        return "IV percentile not stored"
    W = settings(cfg)
    lab = "cheap" if p <= float(W["iv_cheap_max"]) else ("rich" if p >= float(W["iv_rich_min"]) else "middle")
    return f"IV percentile {p:.0%} ({lab})"


def state_line(t: str, r: dict, size: dict | None, cfg: dict) -> str:
    """One line per stock: stacked dose, range position, IV fear, size model, trust. Every piece says what it is or says it is missing."""
    bits = [f"stacked dose {r.get('stack', 0.0):+.2f}"]
    rp = r.get("range_pos")
    bits.append("52-week range position not stored" if rp is None else f"{rp:.0%} of its 52-week range" + (" (near the bottom)" if rp <= 0.1 else (" (near the top)" if rp >= 0.9 else "")))
    bits.append(iv_word(r.get("iv_pct"), cfg) + (f" as of {r['iv_date']}" if r.get("iv_date") else ""))
    if size:
        bits.append(f"size model (Boost, offline walk-forward as of {size['date']}): chance of a big day {size['p']:.0%}" + (f" vs usual {size['base']:.0%}" if size["base"] is not None else ""))
    else:
        bits.append("size model: no stored prediction for this name")
    bits.append("trust: no engine has earned a lean, direction stays 50/50")
    return f"{t} state: " + "; ".join(bits) + "."


def flags(t: str, r: dict, tl: dict | None, cfg: dict, board_date: str) -> list[dict]:
    """Display-only flags for the next sessions. Each carries the landing date, a kind and plain words. Never a call/put lean."""
    W = settings(cfg)
    out = []
    waits = set((tl or {}).get("wait_days", []))
    bigs = float(W["big_stack"])
    stack = float(r.get("stack", 0.0))
    ivp = r.get("iv_pct")
    for d in sorted(waits):
        if d < board_date:
            continue
        out.append({"ticker": t, "date": d, "kind": "strangle_window", "text": f"{d}: WAIT day, a binary event lands. Expect a big day (size flag); direction is 50/50. Strangle-window candidate, display only, paper only. {iv_word(ivp, cfg)}."})
    for d in r.get("lands", []):
        if d < board_date or d in waits:
            continue
        if abs(stack) >= bigs:
            out.append({"ticker": t, "date": d, "kind": "big_day", "text": f"{d}: stacked dose {stack:+.2f} lands. Expect a big day (size flag); direction is 50/50."})
    if stack <= -float(W["caution_stack"]):
        out.append({"ticker": t, "date": (sorted(r.get("lands", [])) or [board_date])[0], "kind": "bad_stack_caution",
                    "text": f"Bad stack {stack:+.2f}: caution flag (several bad doses piled up). Not a put lean; the anchor-day test has not earned a direction."})
    return out
