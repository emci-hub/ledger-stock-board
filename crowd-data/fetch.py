"""Download + clean one source. Run from the repo root on Python 3.11, e.g.

    python crowd-data/fetch.py philippdubach --tickers NVDA
    python crowd-data/fetch.py philippdubach            (all our tickers + control candidates; large)
    python crowd-data/fetch.py lambdaclass
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from crowd_data.config import data_root, load_config  # noqa: E402
from crowd_data.download import http_fetcher  # noqa: E402
from crowd_data.sources import lambdaclass, philippdubach  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", choices=["philippdubach", "lambdaclass"])
    ap.add_argument("--tickers", nargs="*", help="philippdubach only: just these tickers")
    ap.add_argument("--force", action="store_true", help="re-download files already in raw/")
    a = ap.parse_args()
    cfg = load_config()
    root = data_root(cfg)
    if a.source == "philippdubach":
        out = philippdubach.run(cfg, root, http_fetcher(cfg), a.tickers, a.force)
    else:
        out = lambdaclass.run(cfg, root, http_fetcher(cfg), a.force)
    failed = [k for k, v in out["results"].items() if not v["ok"]]
    print(f"done: {len(out['results']) - len(failed)} ok, {len(failed)} failed {failed}")
