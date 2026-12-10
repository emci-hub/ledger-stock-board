"""The lab: quick tries on a small sample (crowd_data/lab.py). Validation years only unless --final.

    python crowd-data/lab.py build            rows for lab.dev_tickers (cached; first time takes minutes)
    python crowd-data/lab.py build --all      rows for every FULL ticker (slow)
    python crowd-data/lab.py list             the ideas
    python crowd-data/lab.py run [ideas...]   score ideas (default: all) -> reports/lab_results.md, lab_log.csv
    python crowd-data/lab.py run --final ...  ONE look at the test years for the ideas that cleared the bar
    python crowd-data/lab.py need --wide      which wide names still need data, and the fetch commands for them
    python crowd-data/lab.py build --wide     rows for the dev names + the wide stage's names that have data
    python crowd-data/lab.py clean --wide     delete the wide stage's raw files (keeps the lab rows; refetch to undo)
"""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pandas as pd  # noqa: E402

from crowd_data import lab, vol_target  # noqa: E402
from crowd_data.config import data_root, load_config  # noqa: E402


def has_data(root, t):
    return (root / "store" / "stocks" / f"{t}.parquet").exists() and any(
        (root / "store" / "options").glob(f"*/{t}/*.parquet"))


def wide_names(cfg):
    L = cfg["lab"]
    st = L.get("wide_stage")
    names = L["wide_stages"][st] if st is not None else L["wide_tickers"]
    return [t for t in names if t in set(L["wide_tickers"])]


def clean_wide(cfg, root):
    """Delete the wide stage's raw store files. Never a watch-list name's. Returns (files, bytes)."""
    watch = set(pd.read_parquet(root / "store" / "tickers.parquet")["ticker"])
    freed, n = 0, 0
    for t in wide_names(cfg):
        if t in watch:
            continue
        files = [root / "store" / d / f"{t}.parquet" for d in ("stocks", "earnings")]
        files += list((root / "store" / "options").glob(f"*/{t}/*.parquet"))
        files += list((root / "store" / "stocks_backup").glob(f"*/{t}.parquet"))
        for f in files:
            if f.exists():
                freed += f.stat().st_size
                f.unlink()
                n += 1
    return n, freed


def tickers_for(cfg, root, all_, wide=False):
    tiers = pd.read_parquet(root / "store" / "tickers.parquet")
    full = list(tiers[tiers["tier"] == "FULL"]["ticker"])
    if wide:                      # research names: no tier table, so "has stock prices and options" is the gate
        base = full if all_ else [t for t in cfg["lab"]["dev_tickers"] if t in full]
        extra = [t for t in wide_names(cfg) if t not in base and has_data(root, t)]
        return base + extra
    if all_:
        return full
    want = cfg["lab"]["dev_tickers"]
    missing = [t for t in want if t not in full]
    if missing:
        print("not FULL in the tier table, skipped: " + ", ".join(missing))
    return [t for t in want if t in full]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["build", "list", "run", "need", "clean"])
    ap.add_argument("ideas", nargs="*")
    ap.add_argument("--all", action="store_true", help="every FULL ticker, not the dev sample")
    ap.add_argument("--final", action="store_true", help="also open the test years (never the holdout)")
    ap.add_argument("--wide", action="store_true", help="add lab.wide_tickers that have data (research only)")
    ap.add_argument("--expiry", default="medium", help="short / medium / long (config lab.expiries)")
    a = ap.parse_args()
    cfg = lab.with_expiry(load_config(), a.expiry)
    if a.cmd == "list":
        for n, e in lab.EXPERIMENTS.items():
            print(f"{n}: {e['why']}")
        return
    root = data_root(cfg)
    if a.cmd == "clean":
        n, freed = clean_wide(cfg, root)
        print(f"deleted {n} files, {freed / 1e6:.0f} MB freed. The lab rows in data\\lab stay; refetch to rebuild.")
        return
    if a.cmd == "need":
        names = wide_names(cfg)
        miss = [t for t in names if not has_data(root, t)]
        print(f"{len(names) - len(miss)} of {len(names)} wide names (stage {cfg['lab'].get('wide_stage')}) have data.")
        if miss:
            j = " ".join(miss)
            print("Fetch the rest once (local dolt clones; no Twelve Data credits). One per line in PowerShell:")
            print(f"python crowd-data\\fetch.py stocks --clone-dir <your dolt stocks clone> --tickers {j}")
            print("  (no stocks clone? use instead: python crowd-data\\fetch.py stocks-dolthub --tickers ... : slower, "
                  "still no Twelve Data credits)")
            print(f"python crowd-data\\fetch.py options --clone-dir <your dolt-options-full folder> --tickers {j}")
            print(f"python crowd-data\\fetch.py earnings --tickers {j}")
        return
    tick = tickers_for(cfg, root, a.all, a.wide)
    path = lab.cache_path(cfg, root, tick)
    t0 = time.monotonic()
    if a.cmd == "build" or not path.exists():
        rows = vol_target.build_rows(cfg, root, tick)
        path.parent.mkdir(parents=True, exist_ok=True)
        rows.to_parquet(path, index=False)
        print(f"{len(rows)} rows for {len(tick)} tickers -> {path} ({time.monotonic() - t0:.0f}s)")
        if a.cmd == "build":
            return
    rows = pd.read_parquet(path)
    names = a.ideas or list(lab.EXPERIMENTS)
    bad = [n for n in names if n not in lab.EXPERIMENTS]
    if bad:
        sys.exit("unknown idea(s): " + ", ".join(bad) + " (see: lab.py list)")
    res = lab.run(rows, cfg, names, a.final)
    log = root / "reports" / "lab_log.csv"
    for n in names:
        lab.log_run(log, n, res[n], cfg, tick, a.final, a.expiry)
    out = root / "reports" / f"lab_results_{a.expiry}{'_final' if a.final else ''}.md"
    out.write_text(lab.to_markdown(res, cfg, lab.trials(log), a.final, tick), encoding="utf-8")
    print(out.read_text(encoding="utf-8"))
    print(f"({time.monotonic() - t0:.0f}s)")


if __name__ == "__main__":
    main()
