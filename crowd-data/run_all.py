"""One command: download (optional), check, tier, report.

    python crowd-data/run_all.py                         download everything, then check and report
    python crowd-data/run_all.py --skip-download         check and report on what is already stored
    python crowd-data/run_all.py --clone-dir <folder>    use a local dolt clone for DoltHub options
"""
import argparse
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pandas as pd  # noqa: E402

from crowd_data import checks, report, vendor_check  # noqa: E402
import json  # noqa: E402
from crowd_data.config import data_root, load_config  # noqa: E402
from crowd_data.progress import Progress  # noqa: E402
from crowd_data.tickers import build_ticker_table  # noqa: E402
from crowd_data.tiers import apply_tiers  # noqa: E402


def check_and_report(cfg: dict, root: Path, as_of: date) -> Path:
    table, skipped = build_ticker_table(cfg)
    tickers = list(table["ticker"])
    results = checks.check_all(cfg, root, tickers)
    stats = [checks.ticker_stats(t, results[t]["stock"], results[t]["options"]) for t in tickers]
    store = root / "store"
    tiers_path, log_path = store / "tickers.parquet", store / "tier_log.parquet"
    previous = pd.read_parquet(tiers_path) if tiers_path.exists() else None
    tiers, log = apply_tiers(previous, stats, as_of, cfg)
    tiers = tiers.merge(table, on="ticker", how="left")
    store.mkdir(parents=True, exist_ok=True)
    tiers.to_parquet(tiers_path, index=False)
    old_log = pd.read_parquet(log_path) if log_path.exists() else None
    parts = [x for x in (old_log, log) if x is not None and not x.empty]
    (pd.concat(parts, ignore_index=True) if parts else log).to_parquet(log_path, index=False)
    cc_path = root / "reports" / "crosscheck_stocks.csv"
    cc = pd.read_csv(cc_path) if cc_path.exists() else None
    (store / "checks.json").write_text(json.dumps(results, default=str, indent=1), encoding="utf-8")
    vc = vendor_check.run(cfg, root, tickers)
    (root / "reports").mkdir(parents=True, exist_ok=True)
    (root / "reports" / "vendor_check.md").write_text(vendor_check.to_markdown(vc, cfg), encoding="utf-8")
    text = report.build(results, tiers, log, skipped, cfg, cc, as_of)
    out = root / "reports" / "data_report.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--skip-download", action="store_true")
    ap.add_argument("--clone-dir", help="folder of your `dolt clone post-no-preference/options`")
    ap.add_argument("--stocks-clone-dir", help="folder of your `dolt clone post-no-preference/stocks`")
    a = ap.parse_args()
    cfg = load_config()
    root = data_root(cfg)
    if not a.skip_download:
        import subprocess
        fetch = [sys.executable, str(Path(__file__).resolve().parent / "fetch.py")]
        steps = [["lambdaclass"], ["stocks"] + (["--clone-dir", a.stocks_clone_dir] if a.stocks_clone_dir else []),
                 ["earnings"],
                 ["options"] + (["--clone-dir", a.clone_dir] if a.clone_dir else []),
                 *([["extra"]] if cfg.get("extra_sources") else [])]
        prog = Progress(len(steps) + 1, "run_all")
        for step in steps:
            prog.starting(f"fetch {' '.join(step)}")
            if subprocess.run(fetch + step).returncode != 0:
                print(f"fetch {step[0]} failed; carrying on so the report shows what is missing")
    if a.skip_download:
        prog = Progress(1, "run_all")
    prog.starting("checks, tiers and data report")
    path = check_and_report(cfg, root, date.today())
    prog.finish()
    print(f"report: {path}")
