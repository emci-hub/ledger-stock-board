"""Download + clean one source. Run from the repo root on Python 3.11, e.g.

    python crowd-data/fetch.py lambdaclass     (SPY, QQQ, IWM options, about 1.3 GB)
    python crowd-data/fetch.py stocks --tickers NVDA
    python crowd-data/fetch.py stocks          (Twelve Data, one request per ticker, ~8 a minute; needs TWELVE_DATA_API_KEY)
    python crowd-data/fetch.py stocks-dolthub  (backup: DoltHub SQL API, slow)
    python crowd-data/fetch.py stocks --clone-dir <folder>   (backup: from a local `dolt clone` of DoltHub stocks)
    python crowd-data/fetch.py earnings        (DoltHub; add --clone-dir <folder> for a local clone)
    python crowd-data/fetch.py earnings-av     (backup: Alpha Vantage, 10 tickers a day, reruns continue)
    python crowd-data/fetch.py options         (single stocks from DoltHub; run after `stocks`)
    python crowd-data/fetch.py extra           (every source listed under extra_sources in config)
    python crowd-data/fetch.py thetadata       (free ThetaData EOD options for SPY/QQQ/IWM; Theta Terminal must be running)
    python crowd-data/fetch.py freshness       (newest options date per ticker and source; flags STALE)
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from crowd_data.config import data_root, load_config  # noqa: E402
from crowd_data.download import http_fetcher  # noqa: E402
from crowd_data.crosscheck import (backup_reference, check_ticker, lambdaclass_reference,  # noqa: E402
                                   yfinance_reference)
from crowd_data.dolthub import http_json, local_json  # noqa: E402
from crowd_data.sources import (alphavantage_earnings, dolthub_earnings, dolthub_options, dolthub_stocks, fmp_stocks, generic, lambdaclass,  # noqa: E402
                                thetadata_options, twelvedata_stocks)
from crowd_data.clean_options import freshness  # noqa: E402

import pandas as pd  # noqa: E402


def crosscheck(cfg, root, tickers, first=None):
    refs = [("dolthub_stocks", backup_reference(root, "dolthub_stocks")), ("fmp", backup_reference(root, "fmp")),
            ("lambdaclass", lambdaclass_reference(root))]
    refs.sort(key=lambda r: r[0] != first)             # the vendor being tested goes first; otherwise order as listed
    yf = yfinance_reference()
    if yf:
        refs.append(("yfinance", yf))
    else:
        print("yfinance not installed: cross-check uses lambdaclass only")
    rows = []
    for t in tickers:
        p = root / "store" / "stocks" / f"{t}.parquet"
        if p.exists():
            try:
                df = pd.read_parquet(p)
                own = set(df["source"]) if "source" in df else set()
                rows += check_ticker(df, t, [r for r in refs if r[0] not in own], cfg)   # never check a vendor against itself
            except Exception as exc:
                rows.append({"ticker": t, "reference_name": "error", "flag": True, "gap_pct": None,
                             "date": None, "ours": None, "reference": str(exc)})
    rep = root / "reports"
    rep.mkdir(parents=True, exist_ok=True)
    out = pd.DataFrame(rows)
    out.to_csv(rep / "crosscheck_stocks.csv", index=False)
    flagged = out[out["flag"]] if not out.empty else out
    print(f"cross-check: {len(out)} rows, {len(flagged)} over {cfg['crosscheck']['max_gap_pct']}% "
          f"-> {rep / 'crosscheck_stocks.csv'}")
    for _, r in flagged.iterrows():
        print(f"  FLAG {r['ticker']} {r['date']}: ours {r['ours']} vs {r['reference_name']} {r['reference']}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", choices=["lambdaclass", "stocks", "stocks-fmp", "stocks-dolthub", "earnings", "earnings-av", "options", "extra",
                                       "thetadata", "freshness"])
    ap.add_argument("--tickers", nargs="*", help="just these tickers (default: whole watch list)")
    ap.add_argument("--clone-dir", help="stocks, earnings or options: folder of your local `dolt clone` of that DoltHub "
                                        "database (post-no-preference/stocks, /earnings or /options)")
    ap.add_argument("--force", action="store_true", help="re-download files already in raw/")
    a = ap.parse_args()
    cfg = load_config()
    root = data_root(cfg)
    if a.clone_dir and a.source in ("stocks", "options"):
        cfg["dolthub"]["stocks_clone_dir" if a.source == "stocks" else "options_clone_dir"] = a.clone_dir
    if a.source == "freshness":
        tks = a.tickers or cfg["tickers"]["etf_base"]
        rows = freshness(root / "store", tks, cfg["freshness"]["max_age_days"])
        for r in rows:
            print(f"{r['status']:7} {r['ticker']:6} {r['source'] or '-':18} last {r['last']} ({r['age_days']} days)")
        raise SystemExit(0)
    if a.source == "lambdaclass":
        out = lambdaclass.run(cfg, root, http_fetcher(cfg), a.force)
    elif a.source == "thetadata":
        out = thetadata_options.run(cfg, root, thetadata_options.http_csv(cfg), a.tickers)
    elif a.source == "stocks" and not a.clone_dir:
        fb = fmp_stocks.vendor(cfg, root)
        if fb is None:
            print("FMP_API_KEY not set: no fallback when Twelve Data's budget runs out")
        out = twelvedata_stocks.run(cfg, root, twelvedata_stocks.http_series(cfg), a.tickers, force=a.force,
                                    fallbacks=[fb] if fb else [])
        crosscheck(cfg, root, [t for t, v in out["results"].items() if v["ok"] and not v.get("skipped")])
    elif a.source == "stocks-fmp":                    # FMP only: to test what the free plan covers
        fb = fmp_stocks.vendor(cfg, root)
        if fb is None:
            raise SystemExit("set FMP_API_KEY first (the site's FMP key)")
        # Written beside the library (store/stocks_backup/fmp/), never over it, and cross-checked against it.
        out = twelvedata_stocks.run(cfg, root, None, a.tickers, force=a.force, fallbacks=[fb],
                                    out_dir=root / "store" / "stocks_backup" / "fmp")
        crosscheck(cfg, root, [t for t, v in out["results"].items() if v["ok"] and not v.get("skipped")], first="fmp")
    elif a.source in ("stocks", "stocks-dolthub"):
        clone = cfg["dolthub"].get("stocks_clone_dir")
        if clone:
            print(f"reading stock prices from the local clone at {clone}")
        out = dolthub_stocks.run(cfg, root, local_json(cfg, clone) if clone else http_json(cfg), a.tickers)
        crosscheck(cfg, root, [t for t, v in out["results"].items() if v["ok"]])   # Twelve Data vs DoltHub, ticker by ticker
    elif a.source == "extra":
        out = generic.run(cfg, root, http_fetcher(cfg))
    elif a.source == "earnings":
        if a.clone_dir:
            print(f"reading earnings from the local clone at {a.clone_dir}")
        out = dolthub_earnings.run(cfg, root, local_json(cfg, a.clone_dir) if a.clone_dir else http_json(cfg), a.tickers)
    elif a.source == "earnings-av":
        out = alphavantage_earnings.run(cfg, root, alphavantage_earnings.http_earnings(cfg), a.tickers, force=a.force)
    else:
        if cfg["dolthub"].get("options_clone_dir"):
            reader = dolthub_options.local_reader(cfg)
            print(f"reading options from the local clone at {cfg['dolthub']['options_clone_dir']}")
        else:
            reader = dolthub_options.api_reader(cfg, http_json(cfg))
            print("reading options from the DoltHub SQL API (slow; set dolthub.options_clone_dir to use a local clone)")
        out = dolthub_options.run(cfg, root, reader, a.tickers)
    failed = [k for k, v in out["results"].items() if not v["ok"]]
    skipped = [k for k, v in out["results"].items() if v["ok"] and v.get("skipped")]
    print(f"done: {len(out['results']) - len(failed) - len(skipped)} ok, {len(skipped)} skipped (no data there), "
          f"{len(failed)} failed {failed}")
    if failed:
        print("rerun just those: add  --tickers " + " ".join(failed))
