"""Run the league table on the PC (measurement only). Needs league.enabled true in config.local.yaml.
    python crowd-data\\league_run.py [path\\to\\day_cells_table.parquet]
Writes <data_root>/league/league_preds.parquet and league_report.md, prints the report."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pandas as pd  # noqa: E402

from crowd_data import league as LG  # noqa: E402
from crowd_data.config import data_root, load_config  # noqa: E402


def main(argv: list[str]) -> int:
    cfg = load_config()
    root = data_root(cfg)
    src = Path(argv[0]) if argv else root / cfg["paper_desk"]["day"]["table_file"]
    if not src.exists():
        print(f"no table at {src}: run driver_lab.py event-objects first (writes it)")
        return 2
    try:
        res = LG.run(pd.read_parquet(src), cfg, require_enabled=True)
    except PermissionError as e:
        print(e)
        return 3
    out = root / cfg["league"]["out_dir"]
    out.mkdir(parents=True, exist_ok=True)
    res["preds"].to_parquet(out / "league_preds.parquet", index=False)
    md = LG.report_md(res)
    (out / "league_report.md").write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
