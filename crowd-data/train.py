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
from crowd_data import data_check  # noqa: E402
from crowd_data.strategies import REGISTRY  # noqa: E402
import json  # noqa: E402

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
    checks_path = root / "store" / "checks.json"
    checks = json.loads(checks_path.read_text()) if checks_path.exists() else {}
    window = (pd.Timestamp(cfg["training"]["window_start"]), pd.Timestamp(cfg["training"]["holdout_start"]))
    events = 0
    for tk in tiers[tiers["tier"] == "FULL"]["ticker"]:
        ep = root / "store" / "earnings" / f"{tk}.parquet"
        if ep.exists():
            d = pd.to_datetime(pd.read_parquet(ep)["report_date"])
            events += int(((d >= window[0]) & (d < window[1])).sum())
    map_tickers = list(tiers[tiers["groups"].fillna("").str.contains("map")]["ticker"]) if "groups" in tiers else []
    verdict = data_check.decide(checks, labels, results, tiers, events, map_tickers, cfg)
    placeholder = all(s.startswith(("stub_", "cp_")) for s in cfg["strategies"]["enabled"])
    (reports / "data_check.md").write_text(data_check.to_markdown(verdict, placeholder), encoding="utf-8")
    print(f"{len(labels)} labelled signals -> {reports / 'baseline_results.md'} (trial {key})")
    print(f"data check: {verdict['verdict']} -> {reports / 'data_check.md'}")
