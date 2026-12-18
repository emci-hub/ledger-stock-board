"""Phase 2 backtests (BLIND-PREREG Amendment 4). Measurement only, paper only, $0.
Row alignment: a table row dated j holds everything known at the close of session j. For the 1-session tests the row also holds the NEXT session's
open-time weather and scheduled-witness columns (read at 7:30 AM Calgary = the open, nothing later) and the label y1 = that next session's market-adjusted
open-to-close move, scaled by the ticker's trailing mean |move| (prior sessions only). Test 1 keeps the Phase 1 five-session label."""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import institution_calendar as IC
from . import league_arms as AR
from . import league_blind as LB
from . import market_weather as MW
from . import witness as WT


def settings(cfg: dict) -> dict:
    return cfg["league"]["phase2"]


def prev_session(dates: pd.Series, sessions: pd.DatetimeIndex) -> pd.Series:
    """The session strictly before each date (NaT for the first)."""
    pos = sessions.searchsorted(pd.DatetimeIndex(dates), side="left") - 1
    return pd.Series(np.where(pos >= 0, sessions.to_numpy()[np.clip(pos, 0, None)], np.datetime64("NaT")), index=dates.index)


def y1_label(table: pd.DataFrame, bars: dict[str, pd.DataFrame], cfg: dict) -> pd.Series:
    """Scaled market-adjusted open-to-close of the NEXT session, per table row. adj_t = o2c_t - beta_j * SMH_o2c_t with beta_j the table's as-of beta at row j;
    scale_j = mean |adj| over the previous scale_window sessions up to and including j. NaN when any piece is missing; never filled."""
    S = settings(cfg)
    smh = MW.open_to_close(bars[cfg["league"]["phase2"]["weather"]["smh"]])
    out = pd.Series(np.nan, index=table.index)
    for t, g in table.groupby("ticker"):
        if t not in bars:
            continue
        o2c = MW.open_to_close(bars[t])
        d = pd.DataFrame({"o2c": o2c, "smh": smh}).dropna(subset=["o2c"])
        beta = g.set_index("date")["beta_smh"].reindex(d.index) if "beta_smh" in g else pd.Series(np.nan, index=d.index)
        adj = d["o2c"] - beta.shift(1) * d["smh"]                        # the beta known at the close before that session
        scale = adj.abs().rolling(int(S["scale_window"]), min_periods=20).mean()
        nxt = adj.shift(-1) / scale                                       # row j: next session's move over the scale known at j
        out.loc[g.index] = nxt.reindex(g["date"]).to_numpy()
    return out


def build(table: pd.DataFrame, root: Path, cfg: dict, roster: pd.DataFrame | None = None, events: pd.DataFrame | None = None) -> tuple[pd.DataFrame, dict]:
    """Adds weather, calendar, witness columns and y1 to a copy of the as-of table. Returns (table, notes with every gap named)."""
    t = table.copy()
    t["date"] = pd.to_datetime(t["date"])
    sessions = pd.DatetimeIndex(sorted(t["date"].unique()))
    names = sorted(t["ticker"].unique())
    notes = {"gaps": []}
    need = {cfg["league"]["phase2"]["weather"][k] for k in ("spy", "qqq", "smh")} | set(names)
    bars = {n: b for n in need if (b := MW.load_bars(root, n)) is not None}
    for k in ("spy", "qqq", "smh"):
        if cfg["league"]["phase2"]["weather"][k] not in bars:
            notes["gaps"].append(f"no price file for {cfg['league']['phase2']['weather'][k]}")
    vix = MW.load_vix(root)
    if vix is None:
        notes["gaps"].append("no VIX file (store/macro/VIXCLS.csv): vix columns are missing, not filled")
    # weather of the NEXT session, read at its open, stored on the row of the session before it
    nxt_dates = pd.DatetimeIndex(sorted(set(sessions[1:])))
    w = MW.weather_table(bars, vix, names, nxt_dates, cfg)
    w["date"] = prev_session(w["date"], sessions).values
    w = w.dropna(subset=["date"])
    t = t.merge(w, on="date", how="left")
    cal = IC.calendar_table(sessions, bars[cfg["league"]["phase2"]["weather"]["spy"]].set_index("date")["close"] if cfg["league"]["phase2"]["weather"]["spy"] in bars else None, cfg)
    t = t.merge(cal, on="date", how="left")
    if events is not None and roster is not None and len(events):
        wf = WT.day_features(events, roster, nxt_dates, names)
        wf["date"] = prev_session(wf["date"], sessions).values
        t = t.merge(wf.dropna(subset=["date"]), on=["ticker", "date"], how="left")
    else:
        for c in WT.WITNESS_COLUMNS:
            t[c] = 0.0 if c in ("wit_event", "wit_n_events") else np.nan
        notes["gaps"].append("no usable speaker events yet (calendars/speaker_events.csv): witness columns are empty, so Test 3 cannot run")
    t["y1"] = y1_label(t, bars, cfg).to_numpy()
    return t, notes


def arm_lists(table: pd.DataFrame, cfg: dict) -> dict[str, list[str]]:
    """Computed on a table that already has the new columns: the Phase 1 arms are computed on the ORIGINAL columns only (new ones are excluded by name)."""
    new = set(MW.WEATHER_COLUMNS) | set(IC.CAL_COLUMNS) | set(WT.WITNESS_COLUMNS) | {"y1"}
    base = table[[c for c in table.columns if c not in new]]
    cols = AR.arm_columns(base, cfg)
    E, C = cols["E"], cols["C"]
    cal = [c for c in IC.CAL_COLUMNS if c in table.columns]
    return {"E": E, "C": C, "L": sorted(set(C) | set(cal)), "S": E, "SW": sorted(set(E) | set(MW.WEATHER_COLUMNS)), "SP": sorted(set(E) | set(WT.WITNESS_COLUMNS)),
            "SWP": sorted(set(E) | set(MW.WEATHER_COLUMNS) | set(WT.WITNESS_COLUMNS)), "_phase1_hash": AR.list_hash(cols)}


def list_hash(cols: dict) -> str:
    return hashlib.sha256(json.dumps({k: cols[k] for k in ("E", "C", "L", "S", "SW", "SP", "SWP")}, sort_keys=True).encode()).hexdigest()[:16]


def _cfg_1d(cfg: dict) -> dict:
    c = copy.deepcopy(cfg)
    c["league"]["label"], c["league"]["horizon"] = "y1", 1
    return c


def run(table: pd.DataFrame, root: Path, cfg: dict, roster=None, events=None) -> dict:
    S = settings(cfg)
    A = cfg["league"]["arms"]
    if A.get("frozen_hash") and A["frozen_hash"] != "":
        pass
    t0 = LB.mask_missing(LB.restrict_universe(table, cfg, cfg["league"]["blind"]["start"])[0])
    t, notes = build(t0, root, cfg, roster, events)
    cols = arm_lists(t, cfg)
    h = list_hash(cols)
    if not S.get("frozen_hash"):
        raise RuntimeError(f"phase 2 lists are not frozen: write frozen_hash: {h} into config league.phase2 (commit it) before any run")
    if S["frozen_hash"] != h:
        raise RuntimeError(f"the phase 2 lists changed since they were frozen ({S['frozen_hash']} vs {h}): a new dated trial, not a rerun")
    if cols["_phase1_hash"] != A["frozen_hash"]:
        raise RuntimeError("the Phase 1 arm lists changed: a new dated trial")
    leak = AR.leak_screen(t, sorted(set(cols["SWP"]) | set(cols["L"])), _cfg_1d(cfg))
    if not leak["passed"]:
        raise RuntimeError(f"leak screen failed: {leak['failed']}")
    out_root = Path(root) / S["out_dir"]
    c1, c5 = _cfg_1d(cfg), cfg
    arms = {k: AR.run_arm(t, c5, f"p2_{k}", cols[k], root) for k in ("E", "C", "L")}
    arms.update({k: AR.run_arm(t, c1, f"p2_{k}", cols[k], root) for k in ("S", "SW", "SP", "SWP")})
    end = pd.Timestamp(A["confirmatory_end"])
    pick = lambda p, conf: p[(pd.to_datetime(p["date"]) <= end) if conf else (pd.to_datetime(p["date"]) > end)]
    comps = {"L_vs_E": ("L", "E", 3, c5), "L_vs_C": ("L", "C", 3, c5), "SW_vs_S": ("SW", "S", 3, c1), "SP_vs_S": ("SP", "S", 3, c1), "SWP_vs_S": ("SWP", "S", 3, c1)}
    res = {"tests": {}, "seen": {}}
    for scope, conf in (("tests", True), ("seen", False)):
        for name, (a, b, k, cc) in comps.items():
            res[scope][name] = AR.paired(pick(arms[a]["preds"], conf), pick(arms[b]["preds"], conf), AR.arm_cfg(cc), float(cfg["league"]["alpha"]) / k, 1)
        better = max(("SW", "SP"), key=lambda x: res["tests"]["%s_vs_S" % x].get("skill_gain", -9))
        res[scope]["SWP_vs_best_single"] = AR.paired(pick(arms["SWP"]["preds"], conf), pick(arms[better]["preds"], conf), AR.arm_cfg(c1), float(cfg["league"]["alpha"]) / k, 1)
    T = res["tests"]
    margin = 0.002
    res["verdict"] = {"lean_not_worse_than_E": bool(T["L_vs_E"].get("lo", -9) > -margin), "lean_beats_C": bool(T["L_vs_C"].get("a_beats_b")),
                      "weather_earns": bool(T["SW_vs_S"].get("a_beats_b")), "witness_earns": bool(T["SP_vs_S"].get("a_beats_b")),
                      "both_earn_it": bool(T["SWP_vs_S"].get("a_beats_b") and T["SWP_vs_best_single"].get("a_beats_b"))}
    res["verdict"]["adopt_lean"] = res["verdict"]["lean_not_worse_than_E"] and res["verdict"]["lean_beats_C"]
    res.update({"columns": cols, "hash": h, "leak": leak, "notes": notes, "preds": {k: v["preds"] for k, v in arms.items()}})
    res["md"] = report_md(res)
    return res


def report_md(r: dict) -> str:
    f = lambda x: "n/a" if x is None or x != x else f"{x:+.4f}"
    o = [f"# Phase 2 backtests (Amendment 4). Measurement only. Lists frozen as {r['hash']}", "",
         "Confirmatory = 2025; 2026 is seen and descriptive. Gain = paired Brier skill gain of the first arm over the second; lower = Bonferroni bound of a weekly block bootstrap.", ""]
    o += [f"- {k}: {len(r['columns'][k])} columns" for k in ("E", "C", "L", "S", "SW", "SP", "SWP")]
    o += ["", f"Leak screen: {r['leak']['checked']} columns checked, failed: {r['leak']['failed'] or 'none'}", ""]
    o += [f"GAP: {g}" for g in r["notes"]["gaps"]] + [""]
    for title, key in (("Confirmatory 2025", "tests"), ("Seen 2026 (descriptive)", "seen")):
        o += [f"## {title}", "", "| comparison | n | weeks | gain | lower bound | first beats |", "|---|---|---|---|---|---|"]
        for k, v in r[key].items():
            o.append(f"| {k} | {v.get('n', 0)} | {v.get('weeks', '')} | {f(v.get('skill_gain'))} | {f(v.get('lo'))} | {'YES' if v.get('a_beats_b') else 'no'} |")
        o.append("")
    o += ["## Verdict", ""] + [f"- {k}: {'YES' if v else 'no'}" for k, v in r["verdict"].items()]
    return "\n".join(o)
