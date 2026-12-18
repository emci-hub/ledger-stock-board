"""Coverage gate (BLIND-PREREG step 1c, emci 2026-12-16). For every audited input: per calendar year, does the SOURCE have data, and does the TABLE carry it?
FAIL = the source has data in that year but the table column is empty (a wiring break: the run refuses to start). NO SOURCE = the source has nothing that year (not a failure, never imputed).
DROPPED = a source with no free history at all (e.g. put/call when stored options carry no volume): listed, not imputed, not used."""
from __future__ import annotations

from pathlib import Path

import pandas as pd


def settings(cfg: dict) -> dict:
    return cfg["league"]["coverage"]


def source_years(root: Path, cfg: dict) -> dict:
    """{'news': {year: rows}, 'reco': {year: rows}, 'options_volume': {year: non-null volume share}} read from the stores (no pulls)."""
    C = settings(cfg)
    out: dict = {"news": {}, "reco": {}, "options_volume": {}}
    nd = root / C["news_dir"]
    for f in sorted(nd.glob("*.parquet")) if nd.exists() else []:
        t = pd.to_datetime(pd.read_parquet(f, columns=["time"])["time"], utc=True)
        for y, n in t.dt.year.value_counts().items():
            out["news"][int(y)] = out["news"].get(int(y), 0) + int(n)
    rd = root / C["reco_dir"]
    for f in sorted(rd.glob("*.parquet")) if rd.exists() else []:
        r = pd.read_parquet(f)
        if "period" in r:
            t = pd.to_datetime(r["period"]) + pd.Timedelta(days=int(C["reco_lag_days"]))
            for y, n in t.dt.year.value_counts().items():
                out["reco"][int(y)] = out["reco"].get(int(y), 0) + int(n)
    from .clean_options import read_options
    for y in C["options_years"]:
        have = tot = 0
        for t in C["options_sample"]:
            o = read_options(root / "store", t, cfg, years=[int(y)])
            if len(o) and "volume" in o:
                have += int(pd.to_numeric(o["volume"], errors="coerce").notna().sum())
                tot += len(o)
        out["options_volume"][int(y)] = (have / tot) if tot else None
    return out


def check(table: pd.DataFrame, src: dict, cfg: dict) -> dict:
    C = settings(cfg)
    df = table.copy()
    df["_y"] = pd.to_datetime(df["date"]).dt.year
    rows, failed, dropped = [], [], []
    for name, spec in C["inputs"].items():
        col, source = spec["column"], spec["source"]
        for y, g in df.groupby("_y"):
            cov = float((g[col] == 0).mean()) if col in g else None          # share of rows where the input is present
            sy = src.get(source, {}).get(int(y)) if source != "none" else None
            if source == "none":
                status = "report only"
            elif source == "options_volume":
                status = "has data" if (sy or 0) > 0 else "NO SOURCE"
            else:
                status = "has data" if (sy or 0) > 0 else "NO SOURCE"
            if status == "has data" and (cov is None or cov <= 0):
                status = "FAIL"
                if name in C["gate"]:
                    failed.append((name, int(y)))
            rows.append({"input": name, "year": int(y), "table_coverage": cov, "source": source, "source_has_data": status, "source_value": sy})
        if source == "options_volume" and not any((v or 0) > 0 for v in src.get("options_volume", {}).values()):
            dropped.append(name)
    return {"rows": rows, "failed": failed, "dropped": dropped, "pass": not failed}


def report_md(res: dict) -> str:
    out = ["# Input coverage gate (table coverage = share of rows where the input is present)", "",
           "| input | year | table coverage | source | source status |", "|---|---|---|---|---|"]
    for r in res["rows"]:
        c = "n/a" if r["table_coverage"] is None else f"{r['table_coverage']:.0%}"
        out.append(f"| {r['input']} | {r['year']} | {c} | {r['source']} | {r['source_has_data']} |")
    out += ["", f"**Gate: {'PASS' if res['pass'] else 'FAIL ' + str(res['failed'])}.** " + (f"Dropped, no free history (listed, not imputed, not used): {', '.join(res['dropped'])}." if res["dropped"] else "")]
    return "\n".join(out)


def run(root: Path, cfg: dict, table: pd.DataFrame) -> dict:
    res = check(table, source_years(root, cfg), cfg)
    res["md"] = report_md(res)
    return res
