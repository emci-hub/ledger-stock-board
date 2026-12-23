"""Daily paper desk run on emci's PC (after the close, weekdays). Paper only. NOT scheduled: registering it needs emci's yes.
  python paper_desk_day.py [--push]        # snapshot -> settle -> grade -> trade -> govern, then optionally push the page document
  python paper_desk_day.py --seed          # one time: train and freeze the seed + challengers from the day-cell table (refuses a second time)
  python paper_desk_day.py --retest        # the ONE pre-registered retest, on or after 2027-01-08 (refuses a second time)
The cells file (config paper_desk.day.cells_file) is produced by the existing pipeline; with no cells file nothing trades."""
import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pandas as pd  # noqa: E402

from crowd_data import chain_snapshot as CS  # noqa: E402
from crowd_data import paper_day, paper_models as PM, paper_retest  # noqa: E402
from crowd_data.config import data_root, load_config  # noqa: E402
from crowd_data.paper_ledger import Ledger  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--push", action="store_true")
    ap.add_argument("--seed", metavar="TABLE", help="parquet of the day-cell table (date, ticker, y, features) to seed from")
    ap.add_argument("--retest", metavar="TABLE", help="same table; runs the one pre-registered retest")
    a = ap.parse_args()
    cfg = load_config()
    root = data_root(cfg)
    folder = root / PM.settings(cfg)["folder"]
    ledger = Ledger(root / cfg["paper_desk"]["ledger_file"])
    now = datetime.now(timezone.utc)
    if a.seed:
        ms = PM.fit_seed(pd.read_parquet(a.seed), cfg, folder, ledger=ledger, now=now)
        sys.exit(print("seeded and frozen:", ", ".join(f"{m.id}-{m.train_hash}" for m in ms)))
    if a.retest:
        sys.exit(print(paper_retest.run_retest(pd.read_parquet(a.retest), cfg, folder, root, now)))
    if now.weekday() >= 5:
        sys.exit("weekend: no run")
    cells_path = root / cfg["paper_desk"]["day"]["cells_file"]
    cells = pd.read_parquet(cells_path) if cells_path.exists() else pd.DataFrame(columns=["ticker"])
    models = {s["id"]: PM.load_seed(folder, s["id"]) for s in PM.settings(cfg)["specs"]}
    res = paper_day.run_day(ledger, cfg, cells, models, CS.fetch_yahoo, now)
    print({k: (v if k == "governor" else "done") for k, v in res.items()}, "| failed snapshots:", list(res["snapshot"]["failed"]))
    if a.push:
        from crowd_data import paper_desk_doc
        import push_signals
        sys.exit(0 if push_signals.send(cfg, paper_desk_doc.build(ledger, cfg, now.strftime("%Y-%m-%d"))) < 300 else 1)    # 201 is success
