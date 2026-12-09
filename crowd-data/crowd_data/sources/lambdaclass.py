"""Source: lambdaclass/options_portfolio_backtester release data-v1 (SPY, QQQ, IWM, 2008-2025).

The surviving copy of philippdubach's options files, whose original host went offline in 2026
(see the release's data/DATA_NOTICE.md). Redistributed for research and educational use only.
Every raw asset is kept untouched. The options file has no underlying price: it is joined from the
matching <TICKER>_underlying.parquet by date, on the raw close.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd

from ..clean_options import clean_file
from ..download import Fetcher, download, pause

SOURCE = "lambdaclass"
ASSET_RE = re.compile(r"^(?P<ticker>[A-Za-z.]+)_(?P<kind>options|underlying)\.parquet$")


def list_assets(cfg: dict, fetch: Fetcher) -> list[dict]:
    body = b"".join(fetch(cfg["sources"][SOURCE]["release_api"]))
    return [{"name": a["name"], "url": a["browser_download_url"], "size": a.get("size")}
            for a in json.loads(body)["assets"]]


def run(cfg: dict, data_root: Path, fetch: Fetcher, force: bool = False, log=print) -> dict:
    raw_root = data_root / "raw"
    store_root = data_root / "store"
    assets = list_assets(cfg, fetch)
    files: dict[str, dict[str, Path]] = {}
    for i, a in enumerate(assets):              # every asset is kept raw, even ones we do not clean
        dest = raw_root / SOURCE / a["name"]
        entry = download(a["url"], dest, raw_root, fetch, force)
        m = ASSET_RE.match(a["name"])
        if m:
            files.setdefault(m["ticker"].upper(), {})[m["kind"]] = dest
        else:
            log(f"{a['name']}: kept raw, not an options/underlying file")
        if not entry["skipped"] and i < len(assets) - 1:
            pause(cfg)
    results = {}
    for ticker, kinds in sorted(files.items()):
        if "options" not in kinds:
            continue
        try:
            underlying = pd.read_parquet(kinds["underlying"]) if "underlying" in kinds else None
            if underlying is None:
                log(f"{ticker}: no underlying file, underlying_close left null")
            counts = clean_file(kinds["options"], ticker, SOURCE, store_root, cfg, underlying)
            results[ticker] = {"ok": True, "years": counts}
            log(f"{ticker}: {sum(counts.values())} option rows, years {list(counts)}")
        except Exception as exc:
            results[ticker] = {"ok": False, "error": str(exc)}
            log(f"{ticker}: FAILED {exc}")
    return {"results": results}

