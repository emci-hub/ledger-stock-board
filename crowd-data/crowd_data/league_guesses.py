"""Store every guess + paper loop (unify steps 4-5, ANCHOR-PREREG Amendment 18). Append-only guess log, graded when the 5-session answer is known. Paper only, display only, $0."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import league as LG


def settings(cfg: dict) -> dict:
    return cfg["league"]["guesses"]


def _file(root: Path, cfg: dict) -> Path:
    return root / cfg["league"]["out_dir"] / settings(cfg)["file"]


def record(root: Path, cfg: dict, table: pd.DataFrame, now: pd.Timestamp | None = None, before_bell: bool | None = None, stack: dict | None = None) -> pd.DataFrame:
    """Predict the newest feature row of every name with every engine and APPEND it (never edits an old row)."""
    now = pd.Timestamp.now(tz="UTC") if now is None else now
    if before_bell is None:
        A = cfg["league"]["anchor"]
        et = now.tz_convert(A["market_tz"])
        before_bell = bool(et.strftime("%H:%M") < A["bell_open"] and et.weekday() < 5)
    g = LG.live_size(table, cfg)
    if g.empty:
        return g
    g = g.drop(columns=[c for c in ("y", "abs_y", "big") if c in g], errors="ignore").rename(columns={"date": "feature_date"})
    g["made_at"], g["before_bell"] = str(now), bool(before_bell)
    day = now.tz_convert(cfg["league"]["anchor"]["market_tz"]).tz_localize(None).normalize()
    last_closed = day - pd.offsets.BDay(1) if before_bell else day                       # the session whose close the guess may use
    g["stale"] = pd.to_datetime(g["feature_date"]) < last_closed                           # features older than the last closed session = part of its 5-session window is already over
    g["stack_dose"] = [float((stack or {}).get(t, 0.0)) for t in g["ticker"]]
    for c in ("y", "big"):
        g[c] = np.nan
    g["graded_at"] = ""
    f = _file(root, cfg)
    f.parent.mkdir(parents=True, exist_ok=True)
    old = pd.read_parquet(f) if f.exists() else pd.DataFrame()
    allg = pd.concat([old, g], ignore_index=True) if len(old) else g
    allg.to_parquet(f, index=False)
    return g


def grade(root: Path, cfg: dict, table: pd.DataFrame, now: pd.Timestamp | None = None) -> pd.DataFrame:
    """Fill y/big on guesses whose answer is now in the table. Only those two columns and graded_at change; the guess itself is never rewritten."""
    now = pd.Timestamp.now(tz="UTC") if now is None else now
    f = _file(root, cfg)
    if not f.exists():
        return pd.DataFrame()
    g = pd.read_parquet(f)
    lab = cfg["league"]["label"]
    t = table[["ticker", "date", lab]].copy()
    t["date"] = pd.to_datetime(t["date"])
    t = t.dropna(subset=[lab]).rename(columns={"date": "feature_date", lab: "_y"})
    g["feature_date"] = pd.to_datetime(g["feature_date"])
    m = g.merge(t, on=["ticker", "feature_date"], how="left")
    todo = m["y"].isna() & m["_y"].notna()
    m.loc[todo, "y"] = m.loc[todo, "_y"]
    m.loc[todo, "big"] = (m.loc[todo, "_y"].abs() > m.loc[todo, "thr"]).astype(float)
    m.loc[todo, "graded_at"] = str(now)
    m = m.drop(columns="_y")
    m.to_parquet(f, index=False)
    return m


def board(g: pd.DataFrame, cfg: dict) -> dict:
    """Scoreboard on BEFORE-BELL guesses only: one (ticker, feature date) counts once (the last before-bell guess of that day)."""
    S = settings(cfg)
    if g.empty:
        return {"graded": 0, "pending": 0, "dry_run": 0, "rows": [], "verdict": "no guesses stored yet"}
    g = g.copy()
    made = pd.to_datetime(g["made_at"], utc=True).dt.tz_convert(cfg["league"]["anchor"]["market_tz"]).dt.tz_localize(None).dt.normalize()
    last_closed = made - pd.offsets.BDay(1)                                  # recomputed from the clock, so guesses stored before the stale flag existed are judged the same way
    fresh = pd.to_datetime(g["feature_date"]) >= last_closed.where(g["before_bell"].astype(bool), made)
    out_stale = int((g["before_bell"].astype(bool) & ~fresh).sum())
    real = g[g["before_bell"].astype(bool) & fresh].sort_values("made_at").drop_duplicates(["ticker", "feature_date"], keep="last")
    gr = real[real["big"].notna()]
    out = {"graded": int(len(gr)), "pending": int(real["big"].isna().sum()), "dry_run": int((~g["before_bell"].astype(bool)).sum()), "stale": out_stale, "rows": []}
    if len(gr) < int(S["min_graded"]):
        out["verdict"] = f"too few graded guesses ({len(gr)} of {int(S['min_graded'])} needed), no verdict"
        return out
    up = gr["big"].to_numpy(float)
    se_base = ((gr["p_base_rate"].to_numpy(float) - up) ** 2).sum()
    se_dumb = ((gr["p_dumb_vol"].to_numpy(float) - up) ** 2).sum() if "p_dumb_vol" in gr else None
    for e in S["engines"]:
        c = f"p_{e}"
        if c not in gr:
            continue
        se = ((gr[c].to_numpy(float) - up) ** 2).sum()
        out["rows"].append({"engine": e, "skill_vs_base": float(1 - se / se_base) if se_base > 0 else None, "skill_vs_dumb_vol": float(1 - se / se_dumb) if se_dumb else None})
    out["big_rate"] = float(up.mean())
    out["verdict"] = "scored (counts only; not a verdict until a pre-registered amendment says so)"
    return out


def report_md(b: dict) -> str:
    L = ["# Live guesses, paper loop (every morning guess stored, graded when its 5-session answer is known)", "",
         f"Graded before-bell guesses: {b['graded']}. Waiting for their answer: {b['pending']}. Dry runs (made after the bell, never counted): {b['dry_run']}. Stale (made on features older than the last closed session, never counted): {b.get('stale', 0)}.", f"Verdict: {b['verdict']}."]
    if b.get("rows"):
        L += ["", "| engine | skill vs base rate | skill vs dumb volatility |", "|---|---|---|"]
        for r in b["rows"]:
            L.append(f"| {r['engine']} | {r['skill_vs_base']:+.3f} | " + ("" if r["skill_vs_dumb_vol"] is None else f"{r['skill_vs_dumb_vol']:+.3f}") + " |")
        L.append(f"\nBig-move rate over the graded guesses: {b['big_rate']:.1%}.")
    return "\n".join(L) + "\n"


def run(root: Path, cfg: dict, table: pd.DataFrame, mode: str, now: pd.Timestamp | None = None) -> dict:
    """mode 'record' (morning) or 'grade' (close): both end by writing the scoreboard."""
    if mode == "record":
        record(root, cfg, table, now)
    g = grade(root, cfg, table, now)
    b = board(g if len(g) else (pd.read_parquet(_file(root, cfg)) if _file(root, cfg).exists() else pd.DataFrame()), cfg)
    md = report_md(b)
    (root / cfg["league"]["out_dir"] / "league_report_guesses.md").write_text(md, encoding="utf-8")
    (root / cfg["league"]["out_dir"] / "guess_board.json").write_text(json.dumps(b, default=str), encoding="utf-8")
    return {"board": b, "md": md}
