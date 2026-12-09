"""Honesty check (PROJECT_CONTEXT 5.3 and 8b.4): when a ticket says 30%, it should happen about 30% of the time.

Works on any list of (stated chance %, did it happen) pairs: live closed tickets, or a backtest where the
odds come from earlier cases only. Bins and the drift threshold are in config `signals.calibration`.
"""
from __future__ import annotations

import pandas as pd

LINES = {"breakeven": lambda o: o.get("return_pct") is not None and o["return_pct"] > 0,
         "double": lambda o: o.get("result") == "target",
         "lose_most": None}   # needs the entry multiple; filled in by pairs_from_tickets


def pairs_from_tickets(tickets: list[dict], cfg: dict) -> pd.DataFrame:
    """One row per closed CALL/PUT ticket per odds line: stated %, happened (bool), picked."""
    lose_cut = (cfg["signals"]["odds"]["lose_most_multiple"] - 1) * 100
    rows = []
    for t in tickets:
        o, out = t.get("odds") or {}, t.get("outcome") or {}
        if t.get("call") not in ("CALL", "PUT") or t.get("status") == "open" or out.get("return_pct") is None:
            continue
        happened = {"breakeven": out["return_pct"] > 0, "double": out.get("result") == "target",
                    "lose_most": out["return_pct"] <= lose_cut}
        for line, hit in happened.items():
            if o.get(line) is not None:
                rows.append({"line": line, "stated": float(o[line]), "happened": bool(hit),
                             "picked": bool((t.get("judge") or {}).get("picked")), "date": t.get("signal_date")})
    return pd.DataFrame(rows, columns=["line", "stated", "happened", "picked", "date"])


def table(pairs: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    edges = cfg["signals"]["calibration"]["bin_edges"]
    if pairs.empty:
        return pd.DataFrame(columns=["line", "bin", "n", "stated_avg", "actual", "gap"])
    p = pairs.assign(bin=pd.cut(pairs["stated"], edges, include_lowest=True).astype(str))
    g = p.groupby(["line", "bin"], observed=True).agg(n=("happened", "size"), stated_avg=("stated", "mean"),
                                                      actual=("happened", "mean")).reset_index()
    g["actual"] = g["actual"] * 100
    g["gap"] = g["actual"] - g["stated_avg"]
    return g.round(1)


def drift(pairs: pd.DataFrame, cfg: dict) -> dict:
    """Over the most recent `window` picked cases per line: average stated vs actual. Drift when the gap is
    bigger than `max_gap_pct` with at least `min_cases` behind it."""
    c = cfg["signals"]["calibration"]
    out = {}
    for line, g in (pairs[pairs["picked"]].groupby("line") if len(pairs) else []):
        g = g.sort_values("date").tail(c["window"])
        n = len(g)
        stated, actual = g["stated"].mean(), g["happened"].mean() * 100
        out[line] = {"n": n, "stated": round(stated, 1), "actual": round(actual, 1),
                     "drift": n >= c["min_cases"] and abs(actual - stated) > c["max_gap_pct"]}
    return out


def to_markdown(tab: pd.DataFrame, dr: dict) -> str:
    lines = ["# Calibration (honesty check)", "",
             "When a ticket says X%, it should happen about X% of the time. Gap = actual minus stated.", ""]
    for line, d in dr.items():
        flag = " **DRIFT: auto-pause**" if d["drift"] else ""
        lines.append(f"- {line}: recent {d['n']} picked cases said {d['stated']}%, happened {d['actual']}%{flag}")
    lines += ["", "| line | stated bin | n | stated avg % | actual % | gap |", "|---|---|---|---|---|---|"]
    for r in tab.itertuples():
        lines.append(f"| {r.line} | {r.bin} | {r.n} | {r.stated_avg} | {r.actual} | {r.gap:+} |")
    if tab.empty:
        lines.append("| no closed cases yet | | | | | |")
    return "\n".join(lines) + "\n"
