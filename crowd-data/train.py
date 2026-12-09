"""Label rule signals and run the baseline models. Scaffolding: results are not claims.

    python crowd-data/train.py          (needs the store from run_all.py, incl. store/tickers.parquet)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pandas as pd  # noqa: E402

from crowd_data.config import data_root, load_config  # noqa: E402
from crowd_data.labels import build_dataset  # noqa: E402
from crowd_data.train_baseline import evaluate, fire_line, log_trial, to_markdown  # noqa: E402

if __name__ == "__main__":
    cfg = load_config()
    root = data_root(cfg)
    tiers_path = root / "store" / "tickers.parquet"
    if not tiers_path.exists():
        sys.exit("No tier table yet: run `python crowd-data/run_all.py --skip-download` first.")
    tiers = pd.read_parquet(tiers_path)
    usable = list(tiers[tiers["tier"].isin(["FULL", "PARTIAL"])]["ticker"])
    labels = build_dataset(cfg, root, usable)
    reports = root / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    labels.to_parquet(root / "store" / "labels.parquet", index=False)
    results = evaluate(labels, tiers, cfg) if len(labels) else pd.DataFrame()
    fire = fire_line(labels, cfg) if len(labels) else pd.DataFrame()
    key = log_trial(results, cfg, len(labels), reports / "trial_log.csv")
    (reports / "baseline_results.md").write_text(to_markdown(results, fire, key, cfg), encoding="utf-8")
    print(f"{len(labels)} labelled signals -> {reports / 'baseline_results.md'} (trial {key})")
