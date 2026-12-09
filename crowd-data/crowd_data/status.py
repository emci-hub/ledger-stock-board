"""What's downloaded so far: finished years, half-done years (with the checkpoint date), store file counts
and the newest write. Reads only; touches nothing. Safe to run while a download is going."""
from __future__ import annotations

import json
import time
from pathlib import Path


def _fmt(ts: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts))


def raw_status(raw: Path) -> list[str]:
    lines = []
    if not raw.exists():
        return ["raw: nothing downloaded yet"]
    for src in sorted(p for p in raw.iterdir() if p.is_dir()):
        files = list(src.rglob("*"))
        done = sorted(p.stem for p in src.glob("*.json") if ".partial" not in p.name and p.with_suffix(".parquet").exists())
        partial = []
        for side in sorted(src.glob("*.partial.json")):
            try:
                partial.append(f"{side.name.replace('.partial.json', '')} through {json.loads(side.read_text())['through']}")
            except (ValueError, KeyError):
                partial.append(f"{side.name} (unreadable)")
        newest = max((f.stat().st_mtime for f in files if f.is_file()), default=None)
        lines.append(f"raw/{src.name}: {len(done)} finished ({', '.join(done) or 'none'})"
                     + (f" | in progress: {', '.join(partial)}" if partial else "")
                     + (f" | last write {_fmt(newest)}" if newest else ""))
    return lines


def store_status(store: Path) -> list[str]:
    if not store.exists():
        return ["store: empty"]
    lines = []
    for kind in ("stocks", "earnings", "options"):
        d = store / kind
        if not d.exists():
            lines.append(f"store/{kind}: none yet")
        elif kind == "options":
            for src in sorted(p for p in d.iterdir() if p.is_dir()):
                tickers = [t for t in src.iterdir() if t.is_dir()]
                lines.append(f"store/options/{src.name}: {len(tickers)} tickers")
        else:
            lines.append(f"store/{kind}: {len(list(d.glob('*.parquet')))} tickers")
    return lines


def report(root: Path) -> str:
    return "\n".join([f"data folder: {root}"] + raw_status(root / "raw") + store_status(root / "store"))
