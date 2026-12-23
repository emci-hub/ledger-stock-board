"""Past Results receipts: rebuild the stock move receipts from stored data and push them, plus any options paper-log rows the site has not got yet. $0, no AI.
  python receipts_run.py                # build moves, push moves + unsent option rows
  python receipts_run.py --dry-run      # build and count, push nothing
  python receipts_run.py --resend-all   # push every option row in the log again (the site never changes a grade it already holds)
The token is read from CROWD_SIGNAL_SYNC_TOKEN, never stored or printed."""
import sys
from pathlib import Path

import pandas as pd

from crowd_data import receipts as RC
from crowd_data import today_doc as TD
from crowd_data import universe
from crowd_data import options_gauges as OG
from crowd_data.config import data_root, load_config


def build_moves(cfg: dict, root: Path) -> list[dict]:
    names = sorted(universe.shown(cfg))
    bars = TD._bars(root, names)
    earn = {}
    for t in names:
        ep = root / "store" / "earnings" / f"{t}.parquet"
        if ep.exists():
            earn[t] = pd.read_parquet(ep, columns=["report_date", "when"])
    macro = OG.macro_dates(Path(__file__).resolve().parent / "calendars" / "macro_us.csv")
    gf = root / cfg["league"]["out_dir"] / cfg["league"]["guesses"]["file"]
    g = None
    if gf.exists():
        g = pd.read_parquet(gf)
        if len(g):
            g["stale"] = TD._stale_at_making(g, cfg)
    return RC.move_rows(root, cfg, names, bars, earn, macro, g)


def main(argv: list[str]) -> int:
    cfg = load_config()
    root = data_root(cfg)
    moves = build_moves(cfg, root)
    trades = RC.dirty_trades(root, cfg, everything="--resend-all" in argv)
    kinds = pd.Series([m["kind"] for m in moves]).value_counts().to_dict() if moves else {}
    print(f"move receipts: {len(moves)} rows {kinds}; option rows to send: {len(trades)}")
    if "--dry-run" in argv:
        return 0
    ok, msg = RC.push(cfg, moves, trades)
    print(("pushed: " if ok else "NOT pushed: ") + msg)
    if ok and trades:
        RC.mark_clean(root, cfg, {t["id"] for t in trades})
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
