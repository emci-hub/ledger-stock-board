"""Report card (edge-reset chunk B, dial `report_card`): an A-F grade on honesty, not on wins.

A grade answers one question: when the model says X%, does it happen about X% of the time, and is it at least as
sharp as plain counted odds? It reads numbers that already exist: walk-forward Brier skill and ECE from
model_suite.run (backtest), and the closed-ticket pairs from core/calibration.py (live). Cut-offs live in config
`report_card.grades` (first match wins). Too few cases = "too few to grade", never a default grade.
Report only: nothing here changes odds, picks or tiers.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .model_suite import ece


def settings(cfg: dict) -> dict:
    return cfg.get("report_card") or {}


def enabled(cfg: dict) -> bool:
    return bool(settings(cfg).get("enabled"))


def grade(ece_pct: float | None, skill: float | None, n: int, cfg: dict) -> str | None:
    """First grade whose limits all hold. A limit the row has no number for does not hold. None = too few cases."""
    s = settings(cfg)
    if n < s["min_cases"] or ece_pct is None or pd.isna(ece_pct):
        return None
    for g in s["grades"]:
        if "max_ece_pct" in g and ece_pct > g["max_ece_pct"]:
            continue
        if "min_skill" in g and (skill is None or pd.isna(skill) or skill < g["min_skill"]):
            continue
        return g["grade"]
    return None


def _sentence(stated: float, happened: float, ece_pct: float) -> str:
    return f"says {stated:.0f}% on average, happens {happened:.0f}%; typical gap {ece_pct:.1f} points"


def backtest(suite: dict | None, cfg: dict) -> list[dict]:
    """One row per bucket x engine from the model suite (unseen years only)."""
    rows = []
    for bucket, b in (suite or {}).items():
        for eng, sc in (b.get("engines") or {}).items():
            g = grade(sc.get("ece_pct"), sc.get("brier_skill_vs_counted"), int(sc.get("n") or 0), cfg)
            rows.append({"bucket": bucket, "engine": eng, "in_use": eng == b.get("winner"), "grade": g,
                         "n": int(sc.get("n") or 0), "ece_pct": sc.get("ece_pct"),
                         "brier_skill": sc.get("brier_skill_vs_counted"), "auc": sc.get("auc"),
                         "plain": _sentence(sc["stated_avg_pct"], sc["happened_pct"], sc["ece_pct"])
                         if sc.get("ece_pct") is not None else None})
    return rows


def live(pairs: pd.DataFrame, cfg: dict) -> list[dict]:
    """Closed tickets: one row per odds line (breakeven / double / lose_most). No Brier skill live, so grades
    with a min_skill limit can't be reached here."""
    rows = []
    if pairs is None or pairs.empty:
        return rows
    bins = cfg["model"]["suite"]["ece_bins"]
    for line, g in pairs.groupby("line"):
        p, y = g["stated"].to_numpy() / 100, g["happened"].to_numpy().astype(float)
        e = round(100 * ece(p, y, bins), 1)
        rows.append({"line": line, "n": int(len(g)), "ece_pct": e, "grade": grade(e, None, len(g), cfg),
                     "plain": _sentence(100 * p.mean(), 100 * y.mean(), e)})
    return rows


def _cuts(cfg: dict) -> str:
    out = []
    for g in settings(cfg)["grades"]:
        bits = ([f"gap <= {g['max_ece_pct']} pts"] if "max_ece_pct" in g else []) + \
               ([f"skill >= {g['min_skill']:+.0%}"] if "min_skill" in g else [])
        out.append(f"{g['grade']}: {' and '.join(bits) or 'anything else'}")
    return "; ".join(out)


def to_markdown(back: list[dict], live_rows: list[dict] | None, cfg: dict) -> str:
    lines = ["# Report card (honesty grade)", "",
             "Graded on whether the odds come true, not on wins. Gap = average distance between the stated % and "
             "what happened (ECE). Skill = how much sharper than plain counted odds (Brier), on unseen years.",
             f"Cut-offs (first match wins): {_cuts(cfg)}. Fewer than {settings(cfg)['min_cases']} cases: too few to grade.",
             "", "## Backtest (walk-forward, unseen years)", ""]
    if not back:
        lines.append("Model suite not run (dial model.suite.enabled), so nothing to grade yet.")
    else:
        lines += ["| bucket | engine | in use | grade | n | gap (pts) | skill | AUC | in plain words |",
                  "|---|---|---|---|---|---|---|---|---|"]
        for r in back:
            sk = "—" if r["brier_skill"] is None else f"{r['brier_skill']:+.1%}"
            lines.append(f"| {r['bucket']} | {r['engine']} | {'yes' if r['in_use'] else ''} | "
                         f"{r['grade'] or 'too few to grade'} | {r['n']} | {r['ece_pct']} | {sk} | "
                         f"{'—' if r['auc'] is None else r['auc']} | {r['plain'] or '—'} |")
    if live_rows is not None:
        lines += ["", "## Live paper tickets (closed)", ""]
        if not live_rows:
            lines.append("No closed tickets yet.")
        else:
            lines += ["| odds line | grade | n | gap (pts) | in plain words |", "|---|---|---|---|---|"]
            for r in live_rows:
                lines.append(f"| {r['line']} | {r['grade'] or 'too few to grade'} | {r['n']} | {r['ece_pct']} | {r['plain']} |")
    return "\n".join(lines) + "\n"


def block(back: list[dict]) -> list[dict] | None:
    """Scoreboard block: the in-use engine's grade per bucket. None when there is nothing to show."""
    rows = [{k: r[k] for k in ("bucket", "engine", "grade", "n", "ece_pct", "brier_skill", "plain")}
            for r in back if r["in_use"]]
    return rows or None
