"""Daily paper-desk option chain snapshot (Yahoo, free). Run on emci's PC after the close, weekdays.
  python snapshot_chain.py            # all AI-complex tickers, one pull each, 2 s gap (config paper_desk.chain)
  python snapshot_chain.py NVDA AMD   # just these
Scheduling this is NOT set up (needs emci's yes). Data goes to the paper ledger under data_root, outside git."""
import sys
from datetime import datetime, timezone

from crowd_data import chain_snapshot as CS
from crowd_data.config import data_root, load_config
from crowd_data.paper_ledger import Ledger

if __name__ == "__main__":
    cfg = load_config()
    S = cfg["paper_desk"]["chain"]
    now = datetime.now(timezone.utc)
    if S.get("weekdays_only") and now.weekday() >= 5:
        sys.exit("weekend: no snapshot (markets closed)")
    tickers = [t.upper() for t in sys.argv[1:]] or CS.snapshot_tickers(cfg)
    ledger = Ledger(data_root(cfg) / cfg["paper_desk"]["ledger_file"])
    res = CS.run_snapshot(tickers, CS.fetch_yahoo, ledger, S, now=now)
    print(f"ok {len(res['ok'])}, skipped (already done today) {len(res['skipped'])}, failed {len(res['failed'])}")
    for t, why in res["failed"].items():
        print(f"  FAILED {t}: {why}")
