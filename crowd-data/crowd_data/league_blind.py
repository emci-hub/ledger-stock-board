"""Blind walk-forward over a longer window (BLIND-PREREG.md, frozen 2026-12-15 before any result). MEASUREMENT ONLY.
Re-uses the league walk-forward (horizon embargo, expanding refits) for DIRECTION, SIZE and TRUST with the test window starting at
`league.blind.start`. Adds per-period slices (descriptive) and a per-year missing-data audit (missing is flagged, never filled)."""
from __future__ import annotations

import copy

import numpy as np
import pandas as pd

from . import league as LG


def settings(cfg: dict) -> dict:
    return cfg["league"]["blind"]


def blind_cfg(cfg: dict) -> dict:
    """The league config with the test window moved to the blind start. Nothing else changes (same engines, refits, embargo, bars)."""
    c = copy.deepcopy(cfg)
    c["league"]["start"] = settings(cfg)["start"]
    c["league"]["out_dir"] = settings(cfg)["out_dir"]
    return c


def _period(dates: pd.Series, how: str) -> pd.Series:
    d = pd.to_datetime(dates)
    if how == "year":
        return d.dt.year.astype(str)
    if how == "half":
        return d.dt.year.astype(str) + "H" + ((d.dt.month > 6).astype(int) + 1).astype(str)
    raise ValueError(f"unknown slice '{how}'")


def slices(preds: pd.DataFrame, cfg: dict, kind: str) -> list[dict]:
    """Brier skill vs the base-rate column per period, every engine. Descriptive only: no verdict, no ranking, no picking a good slice."""
    B = settings(cfg)
    truth = (preds["y"] > 0).astype(float) if kind == "direction" else preds["big"].astype(float)
    eng = [c for c in preds.columns if c.startswith("p_") and c != "p_base_rate"]
    rows = []
    for how in B["slices"]:
        per = _period(preds["date"], how)
        for lab in sorted(per.unique()):
            m = (per == lab).to_numpy()
            n = int(m.sum())
            row = {"by": how, "period": lab, "n": n}
            if n < int(B["min_slice_rows"]):
                row["note"] = "too few, no verdict"
                rows.append(row)
                continue
            bb = float(((preds.loc[m, "p_base_rate"] - truth[m]) ** 2).mean())
            for e in eng:
                row[e[2:]] = None if bb == 0 else float(1 - ((preds.loc[m, e] - truth[m]) ** 2).mean() / bb)
            rows.append(row)
    return rows


def availability(table: pd.DataFrame, cfg: dict) -> dict:
    """Share of rows with the column missing (NaN), per calendar year. A column absent from the table is listed as 'no column'."""
    B = settings(cfg)
    df = table.copy()
    df["_yr"] = pd.to_datetime(df["date"]).dt.year.astype(str)
    out, absent = {}, []
    for c in B["audit_columns"]:
        if c not in df:
            absent.append(c)
            continue
        out[c] = {y: float(g[c].isna().mean()) for y, g in df.groupby("_yr")}
    return {"missing_share": out, "no_column": absent}


def run(table: pd.DataFrame, cfg: dict) -> dict:
    c = blind_cfg(cfg)
    LG._gate(c["league"], True)
    d = LG.run(table, c, require_enabled=True)
    s = LG.run_size(table, c, require_enabled=True)
    t = LG.run_trust(table, d["preds"], c, require_enabled=True) if d["n_rows"] else {"task": "trust", "n_rows": 0, "table": [], "preds": pd.DataFrame(), "window": None}
    res = {"direction": d, "size": s, "trust": t, "availability": availability(table, c),
           "slices": {"direction": slices(d["preds"], c, "direction") if d["n_rows"] else [], "size": slices(s["preds"], c, "size") if s["n_rows"] else []}}
    res["md"] = report_md(res, c)
    return res


def _fmt(x) -> str:
    return "n/a" if x is None or x != x else f"{x:+.3f}"


def report_md(res: dict, cfg: dict) -> str:
    B = settings(cfg)
    out = [f"# Blind walk-forward (test window from {B['start']}), measurement only", "",
           "Pooled verdicts below come from the whole window. Period slices are descriptive: no verdict, no picking a good slice.", ""]
    for k in ("direction", "size", "trust"):
        r = res[k]
        out += [f"## {k.upper()}", "", LG.report_md(r) if r.get("n_rows") else "No scored rows.", ""]
        sl = res["slices"].get(k)
        if sl:
            engs = [c for c in sl[0] if c not in ("by", "period", "n", "note")] if any("note" not in x for x in sl) else []
            engs = sorted({c for x in sl for c in x if c not in ("by", "period", "n", "note")})
            out += [f"### {k} Brier skill vs base rate by period", "", "| slice | n | " + " | ".join(engs) + " |", "|---|---|" + "---|" * len(engs)]
            for x in sl:
                if "note" in x:
                    out.append(f"| {x['period']} | {x['n']} | " + " | ".join("too few" for _ in engs) + " |")
                else:
                    out.append(f"| {x['period']} | {x['n']} | " + " | ".join(_fmt(x.get(e)) for e in engs) + " |")
            out.append("")
    av = res["availability"]
    out += ["## Missing-data audit (share of rows missing, per year; missing is flagged, never filled)", ""]
    years = sorted({y for v in av["missing_share"].values() for y in v})
    out += ["| column | " + " | ".join(years) + " |", "|---|" + "---|" * len(years)]
    for c, v in av["missing_share"].items():
        out.append(f"| {c} | " + " | ".join(f"{v.get(y, float('nan')):.0%}" for y in years) + " |")
    if av["no_column"]:
        out += ["", "Not in the table at all: " + ", ".join(av["no_column"])]
    out += ["", "Measurement only. Nothing is blended, gated or wired here."]
    return "\n".join(out)
