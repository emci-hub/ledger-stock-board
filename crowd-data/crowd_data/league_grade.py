"""Grade the morning read at the close (emci 2026-12-14: graded reads, not dry runs). Every flag the morning read logged is scored once its session has closed: was it a big day
(market-adjusted move, normalised by the name's own usual size, >= big_x), and how often is that on an ordinary day. A read made after the bell is kept but marked DRY RUN and is never counted."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import league_anchor as LA


def settings(cfg: dict) -> dict:
    return cfg["league"]["anchor"]["windows"]


def _day_stats(root: Path, cfg: dict, ticker: str, day: pd.Timestamp, spy: pd.DataFrame) -> dict | None:
    b = LA._bars(root, ticker)
    if b is None or day not in b.index or spy is None:
        return None
    ex = b["close"].pct_change() - spy["close"].pct_change().reindex(b.index)
    i = b.index.get_loc(day)
    base = ex.iloc[max(0, i - 250):i].abs().median() * 1.4826
    if not base or not np.isfinite(base) or not np.isfinite(ex.iloc[i]):
        return None
    x = float(ex.iloc[i] / base)
    rate = float((ex.iloc[max(0, i - 250):i].abs() / base >= float(settings(cfg)["grade"]["big_x"])).mean())
    return {"x": round(x, 2), "big": bool(abs(x) >= float(settings(cfg)["grade"]["big_x"])), "up": bool(x > 0), "base_big_rate": round(rate, 3)}


def grade(root: Path, cfg: dict) -> pd.DataFrame:
    """Score every logged flag whose session now has a closing bar; append new scores to league/grades/grades.parquet (each flag once). Returns all scores."""
    gp = root / cfg["league"]["out_dir"] / "grades"
    gp.mkdir(parents=True, exist_ok=True)
    f = gp / "grades.parquet"
    done = pd.read_parquet(f) if f.exists() else pd.DataFrame()
    key = lambda r: f"{r['made_at']}|{r['ticker']}|{r['date']}|{r['kind']}"
    have = set(done.apply(key, axis=1)) if len(done) else set()
    log = root / cfg["league"]["anchor"]["morning"]["out_dir"] / "morning_log.jsonl"
    rows = []
    spy = LA._bars(root, "SPY")
    if log.exists():
        for line in log.read_text(encoding="utf-8").splitlines():
            try:
                e = json.loads(line)
            except ValueError:
                continue
            for fl in e.get("flags", []) or []:
                rec = {"made_at": e["made_at"], "ticker": fl["ticker"], "date": fl["date"], "kind": fl["kind"], "made_before_bell": bool(e.get("before_bell"))}
                if key(rec) in have:
                    continue
                st = _day_stats(root, cfg, fl["ticker"], pd.Timestamp(fl["date"]), spy)
                if st is None:
                    continue                                      # the session has not closed in the stored bars yet: scored on a later run
                rows.append({**rec, **st, "graded": "READ" if rec["made_before_bell"] else "DRY RUN (made after the bell, not counted)"})
    new = pd.DataFrame(rows)
    allg = pd.concat([done, new], ignore_index=True) if len(new) else done
    if len(allg):
        allg.to_parquet(f, index=False)
    return allg


def report_md(g: pd.DataFrame) -> str:
    if g.empty:
        return "# Morning read grades\n\nNo flag has a closed session in the stored bars yet.\n"
    L = ["# Morning read graded at the close (size only, display-only flags; direction is not graded as a lean)", ""]
    real = g[g["graded"] == "READ"]
    L += [f"Graded reads (made before the bell): {len(real)} flag-days. Dry runs (made after the bell, not counted): {int((g['graded'] != 'READ').sum())}.", ""]
    for name, sub in (("READ", real), ("DRY RUN", g[g["graded"] != "READ"])):
        if sub.empty:
            continue
        t = sub.groupby("kind").agg(flag_days=("big", "size"), big_days=("big", "sum"), hit_rate=("big", "mean"), ordinary_day_rate=("base_big_rate", "mean"), avg_abs_x=("x", lambda v: float(np.abs(v).mean()))).reset_index()
        t["hit_rate"], t["ordinary_day_rate"] = t["hit_rate"].round(3), t["ordinary_day_rate"].round(3)
        L += [f"## {name}", "```", t.to_string(index=False), "```", ""]
    L += ["Rows:", "```", g.sort_values("date").tail(40)[["date", "ticker", "kind", "x", "big", "base_big_rate", "graded"]].to_string(index=False), "```",
          "A flag earns trust only when its big-day rate beats the ordinary-day rate over many graded reads; a handful of days proves nothing."]
    return "\n".join(L) + "\n"
