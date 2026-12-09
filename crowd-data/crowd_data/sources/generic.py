"""Config-driven options source: add a vendor's files in config `extra_sources`, no code needed.

Each file is copied untouched into raw/<name>/, renamed with the entry's `columns` map plus the
standard aliases, cleaned to the one schema, and the underlying joined from the stocks store.
"""
from __future__ import annotations

import shutil
from pathlib import Path

import pandas as pd

from ..clean_options import underlying_closes, write_clean
from ..download import Fetcher, download


def _read(path: Path) -> pd.DataFrame:
    return pd.read_csv(path) if path.suffix.lower() == ".csv" else pd.read_parquet(path)


def run(cfg: dict, data_root: Path, fetch: Fetcher, log=print) -> dict:
    results = {}
    raw_root = data_root / "raw"
    for src in cfg.get("extra_sources") or []:
        name, cols = src["name"], src.get("columns") or {}
        if src.get("kind", "options") != "options":
            log(f"{name}: kind {src.get('kind')!r} not supported yet, skipped")
            continue
        for ticker, where in (src.get("files") or {}).items():
            key = f"{name}:{ticker}"
            try:
                fname = Path(str(where).split("?")[0]).name
                dest = raw_root / name / ticker.upper() / fname
                if str(where).startswith(("http://", "https://")):
                    download(str(where), dest, raw_root, fetch)
                elif not dest.exists():
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(where, dest)
                raw = _read(dest).rename(columns=cols)
                stock = data_root / "store" / "stocks" / f"{ticker.upper()}.parquet"
                closes = underlying_closes(pd.read_parquet(stock)) if stock.exists() else None
                counts = write_clean([raw], ticker, name, data_root / "store", cfg, closes)
                results[key] = {"ok": True, "years": counts}
                log(f"{key}: {sum(counts.values())} option rows")
            except Exception as exc:
                results[key] = {"ok": False, "error": str(exc)}
                log(f"{key}: FAILED {exc}")
    return {"results": results}
