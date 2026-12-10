"""The lab: quick tries on a small sample (crowd_data/lab.py). Validation years only unless --final.

    python crowd-data/lab.py build            rows for lab.dev_tickers (cached; first time takes minutes)
    python crowd-data/lab.py build --all      rows for every FULL ticker (slow)
    python crowd-data/lab.py list             the ideas
    python crowd-data/lab.py run [ideas...]   score ideas (default: all) -> reports/lab_results.md, lab_log.csv
    python crowd-data/lab.py run --final ...  ONE look at the test years for the ideas that cleared the bar
"""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pandas as pd  # noqa: E402

from crowd_data import lab, vol_target  # noqa: E402
from crowd_data.config import data_root, load_config  # noqa: E402


def tickers_for(cfg, root, all_):
    tiers = pd.read_parquet(root / "store" / "tickers.parquet")
    full = list(tiers[tiers["tier"] == "FULL"]["ticker"])
    if all_:
        return full
    want = cfg["lab"]["dev_tickers"]
    missing = [t for t in want if t not in full]
    if missing:
        print("not FULL in the tier table, skipped: " + ", ".join(missing))
    return [t for t in want if t in full]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["build", "list", "run"])
    ap.add_argument("ideas", nargs="*")
    ap.add_argument("--all", action="store_true", help="every FULL ticker, not the dev sample")
    ap.add_argument("--final", action="store_true", help="also open the test years (never the holdout)")
    ap.add_argument("--expiry", default="medium", help="short / medium / long (config lab.expiries)")
    a = ap.parse_args()
    cfg = lab.with_expiry(load_config(), a.expiry)
    if a.cmd == "list":
        for n, e in lab.EXPERIMENTS.items():
            print(f"{n}: {e['why']}")
        return
    root = data_root(cfg)
    tick = tickers_for(cfg, root, a.all)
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
