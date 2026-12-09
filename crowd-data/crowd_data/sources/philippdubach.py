"""Source S1: philippdubach/options-data (104 US symbols, 2008-2025, bid/ask/OI/IV/greeks).

Licence: not named by the publisher ("educational and research purposes"). Personal research only.
Raw files: <data_root>/raw/philippdubach/<symbol>/{options,underlying}.parquet (kept untouched).
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from ..clean_options import clean_file
from ..download import Fetcher, download, pause
from ..tickers import build_ticker_table

SOURCE = "philippdubach"


def plan_symbols(cfg: dict, only: list[str] | None = None) -> tuple[list[str], list[str]]:
    """Which S1 symbols to fetch. Returns (symbols, log lines for our tickers S1 does not have)."""
    s = cfg["sources"][SOURCE]
    available = [x.lower() for x in s["symbols"] if x.lower() not in {k.lower() for k in s.get("skip", [])}]
    ours = {t.lower() for t in build_ticker_table(cfg)[0]["ticker"]}
    if only:
        wanted = [t.lower() for t in only]
    elif s.get("download_control_candidates", True):
        wanted = sorted(set(available) | ours)
    else:
        wanted = sorted(ours)
    symbols = [w for w in wanted if w in available]
    missing = [f"{w.upper()}: not in {SOURCE}" for w in wanted if w not in available]
    return symbols, missing


def store_ticker(symbol: str) -> str:
    return symbol.upper().replace(".", "-")      # brk.b -> BRK-B


def run(cfg: dict, data_root: Path, fetch: Fetcher, only: list[str] | None = None,
        force: bool = False, log=print) -> dict:
    raw_root = data_root / "raw"
    store_root = data_root / "store"
    symbols, missing = plan_symbols(cfg, only)
    for line in missing:
        log(line)
    base = cfg["sources"][SOURCE]["base_url"].rstrip("/")
    results: dict[str, dict] = {}
    for i, sym in enumerate(symbols):
        try:
            paths = {}
            for fname in cfg["sources"][SOURCE]["files"]:
                dest = raw_root / SOURCE / sym / fname
                entry = download(f"{base}/{sym}/{fname}", dest, raw_root, fetch, force)
                paths[fname] = dest
                if not entry["skipped"] and i < len(symbols) - 1:
                    pause(cfg)
            underlying = pd.read_parquet(paths["underlying.parquet"])
            counts = clean_file(paths["options.parquet"], store_ticker(sym), SOURCE, store_root, cfg, underlying)
            # Keep S1's underlying (raw + adjusted OHLCV) for the 1c cross-check.
            u_dir = store_root / "underlying" / SOURCE
            u_dir.mkdir(parents=True, exist_ok=True)
            underlying.to_parquet(u_dir / f"{store_ticker(sym)}.parquet", index=False)
            results[sym] = {"ok": True, "years": counts}
            log(f"{store_ticker(sym)}: {sum(counts.values())} option rows, years {list(counts)}")
        except Exception as exc:                  # one bad ticker never stops the run; it is logged
            results[sym] = {"ok": False, "error": str(exc)}
            log(f"{store_ticker(sym)}: FAILED {exc}")
    return {"results": results, "missing": missing}

