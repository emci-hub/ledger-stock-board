"""Run the timing study on the PC: python timing_run.py hash | run | card NVDA AVGO MU. No admin needed. Reads <data_root>/store, writes <data_root>/league/timing."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from crowd_data import timing_card as TC
from crowd_data import timing_study as TS
from crowd_data.config import data_root, load_config
from crowd_data.league_blind import frozen_universe


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("task", choices=["hash", "run", "card"])
    ap.add_argument("tickers", nargs="*")
    a = ap.parse_args(argv)
    cfg = load_config()
    root = Path(data_root(cfg))
    S = TS.settings(cfg)
    if a.task == "hash":
        print(TS.config_hash(cfg))
        return 0
    names = list(frozen_universe(cfg)["ticker"]) + list(S["macro_instruments"])
    if a.task == "run":
        res = TS.run(root, cfg, names)
        print((root / S["out_dir"] / "timing_report.md").read_text(encoding="utf-8"))
        return 0
    res = json.loads((root / S["out_dir"] / "timing_results.json").read_text())
    tp = root / S["out_dir"] / "timing_trades.parquet"
    trades = pd.read_parquet(tp) if tp.exists() else None
    for t in a.tickers:
        card = TC.build(root, cfg, t, res, trades)
        (root / S["out_dir"] / f"card_{t}.json").write_text(json.dumps(card, indent=1, default=str))
        print(TC.render(card), "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
