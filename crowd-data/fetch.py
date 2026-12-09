"""Download + clean one source. Run from the repo root on Python 3.11, e.g.

    python crowd-data/fetch.py lambdaclass     (SPY, QQQ, IWM options, about 1.3 GB)
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from crowd_data.config import data_root, load_config  # noqa: E402
from crowd_data.download import http_fetcher  # noqa: E402
from crowd_data.sources import lambdaclass  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", choices=["lambdaclass"])
    ap.add_argument("--force", action="store_true", help="re-download files already in raw/")
    a = ap.parse_args()
    cfg = load_config()
    root = data_root(cfg)
    out = lambdaclass.run(cfg, root, http_fetcher(cfg), a.force)
    failed = [k for k, v in out["results"].items() if not v["ok"]]
    print(f"done: {len(out['results']) - len(failed)} ok, {len(failed)} failed {failed}")
