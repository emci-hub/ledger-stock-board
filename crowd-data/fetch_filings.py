"""SEC filing dates for the watch list (free; see crowd_data/sources/sec_filings.py). Paper research only.

    $env:SEC_USER_AGENT = "Ledger research you@example.com"   (PowerShell, once per window)
    python crowd-data/fetch_filings.py
    python crowd-data/fetch_filings.py --tickers NVDA AMD
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from crowd_data.config import data_root, load_config  # noqa: E402
from crowd_data.sources import sec_filings  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tickers", nargs="*")
    a = ap.parse_args()
    cfg = load_config()
    out = sec_filings.run(cfg, data_root(cfg), sec_filings.http_json(cfg), a.tickers)
    failed = [k for k, v in out["results"].items() if not v["ok"]]
    skipped = [k for k, v in out["results"].items() if v.get("skipped")]
    print(f"done: {len(out['results']) - len(failed) - len(skipped)} ok, {len(skipped)} skipped, {len(failed)} failed {failed}")
    if failed:
        print("rerun just those: add  --tickers " + " ".join(failed))
