"""Blind walk-forward over a longer window (BLIND-PREREG.md, frozen 2026-12-15 before any result). MEASUREMENT ONLY.
Re-uses the league walk-forward (horizon embargo, expanding refits) for DIRECTION, SIZE and TRUST with the test window starting at
`league.blind.start`. Adds per-period slices (descriptive) and a per-year missing-data audit (missing is flagged, never filled)."""
from __future__ import annotations

import copy
from pathlib import Path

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
    if settings(cfg).get("boost_impl"):
        c["league"]["boost_impl"] = settings(cfg)["boost_impl"]
    return c


MISSING_FLAGS = {"iv_missing": ["iv_pct"], "iv_runup_missing": ["iv_runup"], "surprise_missing": ["surprise"], "pcr_missing": ["pcr"],
                 "talk_missing": ["talk_n", "talk_only"], "reco_missing": ["buy_pct"], "size_missing": ["mcap_usd_b"],
                 "cone_missing": ["cone_p50_d5"]}


def mask_missing(table: pd.DataFrame) -> pd.DataFrame:
    """Unknown stays unknown (emci 2026-12-17). The day table fills defaults and sets a flag; here a value whose own flag says
    missing becomes NaN, so the histogram booster sees 'unknown', not 0 ('calm'). Present values are never touched.
    Regime has no flag: semis_up == 0.5 is the table's own 'no regime' fill (same rule as day_cells' integration audit)."""
    t = table.copy()
    for flag, cols in MISSING_FLAGS.items():                  # the table's own flag -> the columns it fills (names do not always match)
        if flag in t.columns:
            for c in cols:
                if c in t.columns and pd.api.types.is_numeric_dtype(t[c]):
                    t[c] = t[c].astype("float64").where(t[flag] != 1)
    if "semis_up" in t.columns:
        none = t["semis_up"] == 0.5
        for c in ("semis_up", "rel20"):
            if c in t.columns:
                t[c] = t[c].astype("float64").where(~none)
    return t


def frozen_universe(cfg: dict) -> pd.DataFrame:
    """The frozen AI-only list (calendars/universe_ai.csv, emci 2026-12-17). A `pending` name is NOT in the list until a live exchange check clears it."""
    from .regimes import REPO
    U = cfg["league"]["universe_ai"]
    d = pd.read_csv(REPO / U["file"], comment="#", dtype=str).fillna("")
    return d[d["status"] != "pending"].reset_index(drop=True)


def restrict_universe(table: pd.DataFrame, cfg: dict, start: str) -> tuple[pd.DataFrame, dict]:
    """Keep the frozen names; drop names with fewer than thin_sessions rows BEFORE the test start (reported, never silently)."""
    U = cfg["league"]["universe_ai"]
    f = frozen_universe(cfg)
    want = set(f["ticker"])
    t = table[table["ticker"].isin(want)]
    pre = t[pd.to_datetime(t["date"]) < pd.Timestamp(start)].groupby("ticker").size()
    thin = sorted(x for x in set(t["ticker"]) if int(pre.get(x, 0)) < int(U["thin_sessions"]))
    keep = t[~t["ticker"].isin(thin)]
    return keep, {"frozen": len(want), "in_table": int(t["ticker"].nunique()), "missing_from_table": sorted(want - set(table["ticker"])), "thin_excluded": thin,
                  "kept": int(keep["ticker"].nunique()), "dropped_rows_vs_input": int(len(table) - len(keep))}


def table_key(table: pd.DataFrame, cfg: dict) -> str:
    """Resume key: finished sections are reused only for the same settings and the same table."""
    import hashlib
    import json
    h = hashlib.sha256()
    h.update(json.dumps({"league": cfg["league"], "models": cfg["paper_desk"]["models"]}, sort_keys=True, default=str).encode())
    d = pd.to_datetime(table["date"])
    y = pd.to_numeric(table["y"], errors="coerce")
    h.update(f"{len(table)}|{d.min()}|{d.max()}|{round(float(y.sum()), 6)}|{round(float(y.abs().sum()), 6)}|{','.join(map(str, table.columns))}".encode())
    h.update(str(int(pd.util.hash_pandas_object(table.reset_index(drop=True), index=False).astype("uint64").sum() % (2 ** 62))).encode())   # every value of the feature matrix, not just its edges
    h.update(code_version().encode())                                                  # saved sections are never reused across a code change
    return h.hexdigest()[:20]


def code_version() -> str:
    import subprocess
    from .regimes import REPO
    try:
        return subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=10).stdout.strip() or "nogit"
    except Exception:
        return "nogit"


def asof_prop(root: Path, cfg: dict, table: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Pillar weights measured only from sessions before each month (minus the horizon embargo), applied only to that month's pillar headlines.
    The all-years weights in anchor_columns.parquet are replaced; every other joined column is untouched. No tags stored = nothing to replace."""
    from . import league_audit as AU
    from . import league_prop as LP
    src = Path(root) / cfg["league"]["out_dir"] / "anchor_tags.parquet"
    if not src.exists() or "prop_dose" not in table:
        return table, {"months": 0, "note": "no pillar headlines joined: nothing to re-measure"}
    S = cfg["league"]["anchor"]["pillars"]
    h = int(cfg["league"]["horizon"])
    abn, smh = AU._wide(root, sorted(set(table["ticker"]) | set(S["named"])), S["start"])
    pillars = [p for p in S["named"] if p in abn]
    layers = LP.layer_map(root, cfg)
    bars = {t: b for t in abn.columns if (b := AU.LA._bars(root, t)) is not None}
    tg = pd.read_parquet(src)
    a = tg[tg["ticker"].isin(pillars)][[c for c in ("ticker", "day0", "sign", "trust") if c in tg.columns]].copy()
    a["dose"] = float(cfg["league"]["anchor"]["news_tag_dose"]) * (a.pop("trust") if "trust" in a.columns else 1.0)
    a["day0"] = pd.to_datetime(a["day0"])
    got, used = [], 0
    for m, am in a.groupby(a["day0"].dt.to_period("M")):
        cut = int(abn.index.searchsorted(m.start_time)) - 1 - h
        if cut < 0:
            continue
        wts = LP.pair_weights(abn.iloc[:cut + 1], None if smh is None else smh.iloc[:cut + 1], pillars, cfg, layers)
        pr = LP.propagate(am, wts, bars)
        used += 1
        if len(pr):
            got.append(pr[["ticker", "day0", "prop_dose", "prop_binary"]].rename(columns={"day0": "date"}))
    t = table.copy()
    t["date"] = pd.to_datetime(t["date"])
    t = t.drop(columns=["prop_dose", "prop_binary"]).merge(pd.concat(got, ignore_index=True).groupby(["ticker", "date"], as_index=False).sum() if got else pd.DataFrame(columns=["ticker", "date", "prop_dose", "prop_binary"]),
                                                          on=["ticker", "date"], how="left")
    t[["prop_dose", "prop_binary"]] = t[["prop_dose", "prop_binary"]].fillna(0.0)
    return t, {"months": used, "rows_with_prop": int((t["prop_dose"] != 0).sum())}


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
        # the table fills a default and sets a flag: *_missing = 1 means absent, *_have = 0 means absent; the flag, not NaN, says the value was not there
        miss = (lambda g: (g[c] > 0).mean()) if c.endswith("_missing") else (lambda g: (g[c] == 0).mean()) if c.endswith("_have") else (lambda g: g[c].isna().mean())
        out[c] = {y: float(miss(g)) for y, g in df.groupby("_yr")}
    return {"missing_share": out, "no_column": absent}


def run(table: pd.DataFrame, cfg: dict, root: Path | None = None) -> dict:
    """root given = every finished section is saved under <root>/<out_dir>/sections and a restart resumes; status.json shows stage and section N of M."""
    c = blind_cfg(cfg)
    LG._gate(c["league"], True)
    asof = {}
    if root is not None and settings(cfg).get("asof_table", True):
        table, asof = asof_prop(Path(root), cfg, table)
    table, uni = restrict_universe(table, cfg, c["league"]["blind"]["start"]) if cfg["league"].get("universe_ai") else (table, {})
    table = mask_missing(table)
    A_ = cfg["league"].get("arms") or {}
    scored = None
    if settings(cfg).get("use_scored_arm") and A_.get("scored") and A_.get("frozen_hash"):         # the scored model reads only the frozen arm's columns (emci 2026-12-18: arm E, no full-history cellx)
        from . import league_arms as AR
        cols = AR.arm_columns(table, cfg)
        if AR.list_hash(cols) != A_["frozen_hash"]:
            raise RuntimeError("the frozen arm lists changed: a changed list is a new dated trial")
        table, scored = AR.narrowed(table, cols[A_["scored"]], cfg), {"arm": A_["scored"], "columns": cols[A_["scored"]]}
    ck = LG.Ckpt(Path(root) / settings(cfg)["out_dir"] / "sections", table_key(table, c)) if root is not None else None
    heads = list(settings(cfg).get("fit_heads") or ["direction", "size", "trust"])       # parked heads are not fitted (Amendment 4): their verdicts stay on record from PR 86/87
    empty = lambda k: {"task": k, "n_rows": 0, "table": [], "preds": pd.DataFrame(), "window": None}
    d = LG.run(table, c, require_enabled=True, ckpt=ck) if "direction" in heads else empty("direction")
    s = LG.run_size(table, c, require_enabled=True, ckpt=ck)
    if ck is not None:
        ck.status("trust", 0, 1)
    t = LG.run_trust(table, d["preds"], c, require_enabled=True) if (d["n_rows"] and "trust" in heads) else empty("trust")
    res = {"scored_arm": scored, "universe": uni, "asof_prop": asof, "direction": d, "size": s, "trust": t, "availability": availability(table, c),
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
    sa = res.get("scored_arm")
    if sa:
        out += [f"Scored feature list: arm {sa['arm']}, {len(sa['columns'])} columns (frozen): {', '.join(sa['columns'])}", ""]
    ap = res.get("asof_prop") or {}
    if ap:
        out += [f"Pillar weights re-measured per month from earlier sessions only: {ap.get('months')} months, {ap.get('rows_with_prop', 0)} rows with a pillar dose. {ap.get('note', '')}", ""]
    u = res.get("universe") or {}
    if u:
        out += [f"Frozen AI-only universe: {u['frozen']} names listed, {u['kept']} scored. Thin (under the session rule, shown on the board but not in this model): {', '.join(u['thin_excluded']) or 'none'}. In the list but not in the table: {', '.join(u['missing_from_table']) or 'none'}.", ""]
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
