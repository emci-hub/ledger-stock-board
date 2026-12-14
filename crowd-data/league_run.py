"""Run the league table on the PC (measurement only). Needs league.enabled true in config.local.yaml.
    python crowd-data\\league_run.py --task direction|size|trust|all [--table path\\to\\day_cells_table.parquet]
direction = question 1 (up or down), size = question 2 (big or quiet), trust = question 3 (when is our lean right).
trust reads the saved direction predictions; `--from-saved` re-scores them without refitting (direction only) (<data_root>/league/league_preds.parquet); `all` runs direction first and hands them over.
Writes league_report.md (direction) or league_report_<task>.md, plus the predictions parquet, under <data_root>/league/ and prints the report."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pandas as pd  # noqa: E402

from crowd_data import league as LG  # noqa: E402
from crowd_data.config import data_root, load_config  # noqa: E402


def _save(res: dict, out: Path, task: str) -> None:
    pred_name = "league_preds.parquet" if task == "direction" else f"league_{task}_preds.parquet"
    rep_name = "league_report.md" if task == "direction" else f"league_report_{task}.md"
    res["preds"].to_parquet(out / pred_name, index=False)
    md = LG.report_md(res)
    (out / rep_name).write_text(md, encoding="utf-8")
    print(md)
    print()


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", choices=["direction", "size", "trust", "all"], default="all")
    ap.add_argument("--table")
    ap.add_argument("--from-saved", action="store_true", help="direction only: re-score the saved league_preds.parquet (no refits), e.g. to add calibration and the sniper check")
    a = ap.parse_args(argv)
    cfg = load_config()
    root = data_root(cfg)
    src = Path(a.table) if a.table else root / cfg["paper_desk"]["day"]["table_file"]
    if not src.exists():
        print(f"no table at {src}: run driver_lab.py event-objects first (writes it)")
        return 2
    out = root / cfg["league"]["out_dir"]
    out.mkdir(parents=True, exist_ok=True)
    table = pd.read_parquet(src)
    tasks = ["direction", "size", "trust"] if a.task == "all" else [a.task]
    dir_preds = None
    try:
        for t in tasks:
            if t == "direction" and a.from_saved:
                f = out / "league_preds.parquet"
                if not f.exists():
                    print(f"no saved direction predictions at {f}")
                    return 4
                LG._gate(cfg["league"], True)
                dir_preds = pd.read_parquet(f)
                res = LG.score(dir_preds, cfg)
                res.update({"task": "direction", "n_rows": int(len(dir_preds)), "preds": dir_preds, "tickers": int(dir_preds["ticker"].nunique()),
                            "window": [str(dir_preds["date"].min())[:10], str(dir_preds["date"].max())[:10]]})
                res["overlap"] = LG.overlap(dir_preds, [e for e in cfg["league"]["engines"] if e != "base_rate"], cfg["paper_desk"]["trader"]["p_call"], cfg["paper_desk"]["trader"]["p_put"])
            elif t == "direction":
                res = LG.run(table, cfg, require_enabled=True)
                dir_preds = res["preds"]
            elif t == "size":
                res = LG.run_size(table, cfg, require_enabled=True)
            else:
                if dir_preds is None:
                    f = out / "league_preds.parquet"
                    if not f.exists():
                        print(f"trust needs the saved direction predictions at {f}: run --task direction first")
                        return 4
                    dir_preds = pd.read_parquet(f)
                res = LG.run_trust(table, dir_preds, cfg, require_enabled=True)
            _save(res, out, t)
    except PermissionError as e:
        print(e)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
