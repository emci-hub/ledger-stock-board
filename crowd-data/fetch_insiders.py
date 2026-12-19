"""Insider open-market buys and sales (SEC Form 4, free). The list lives in config insiders.tickers ('frozen' = all 39 names).

    $env:SEC_USER_AGENT = "Ledger research you@example.com"
    python crowd-data/fetch_insiders.py
    python crowd-data/fetch_insiders.py --tickers NVDA
Reads each Form 4 once (cached in store/insiders/raw), at filings.max_per_second (5/s, SEC allows 10/s)."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from crowd_data import insiders  # noqa: E402
from crowd_data.config import data_root, load_config  # noqa: E402
from crowd_data.sources import sec_filings  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tickers", nargs="*")
    a = ap.parse_args()
    cfg = load_config()
    gj, gt = sec_filings.http_pair(cfg)
    for t, r in insiders.run(cfg, data_root(cfg), gj, gt, a.tickers).items():
        print(t, r)
