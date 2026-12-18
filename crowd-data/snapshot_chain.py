"""Daily paper-desk option chain snapshot (Yahoo, free). Run on emci's PC after the close, weekdays.
  python snapshot_chain.py            # all AI-complex tickers, one pull each, 2 s gap (config paper_desk.chain)
  python snapshot_chain.py NVDA AMD   # just these
  python snapshot_chain.py --ledger-file extra_2026-12-14.sqlite   # write to a separate ledger file under <data_root>/paper (ledger untouched)
Only runs inside market hours (config paper_desk.chain.market_window_et, New York clock). Data goes to the paper ledger under data_root, outside git."""
import sys
from datetime import datetime, time as dtime, timezone
from zoneinfo import ZoneInfo

from crowd_data import chain_snapshot as CS
from crowd_data.config import data_root, load_config
from crowd_data.paper_ledger import Ledger

def in_market_window(now: datetime, cfg: dict) -> bool:
    """Only snapshot while the market is open (New York clock, so winter/summer time cannot move it). Before the open most bids are zero and, once
    logged, that bad snapshot would block the good one the same day (one pull per ticker per day)."""
    W = cfg["paper_desk"]["chain"]["market_window_et"]
    et = now.astimezone(ZoneInfo("America/New_York")).time()
    h1, m1 = (int(x) for x in W["start"].split(":"))
    h2, m2 = (int(x) for x in W["end"].split(":"))
    return dtime(h1, m1) <= et <= dtime(h2, m2)


def parse_args(argv: list[str]) -> tuple[list[str], str | None]:
    tickers, ledger_file, i = [], None, 0
    while i < len(argv):
        if argv[i] == "--ledger-file":
            ledger_file, i = argv[i + 1], i + 2
        else:
            tickers.append(argv[i].upper())
            i += 1
    return tickers, ledger_file


if __name__ == "__main__":
    cfg = load_config()
    S = cfg["paper_desk"]["chain"]
    now = datetime.now(timezone.utc)
    if S.get("weekdays_only") and now.weekday() >= 5:
        sys.exit("weekend: no snapshot (markets closed)")
    if not in_market_window(now, cfg):
        print("outside market hours (New York): no snapshot taken, nothing logged")
        sys.exit(0)
    given, ledger_file = parse_args(sys.argv[1:])
    tickers = given or CS.snapshot_tickers(cfg)
    ledger = Ledger(data_root(cfg) / (("paper/" + ledger_file) if ledger_file else cfg["paper_desk"]["ledger_file"]))
    res = CS.run_snapshot(tickers, CS.fetch_yahoo, ledger, S, now=now, store_root=data_root(cfg) / "store")
    print(f"ok {len(res['ok'])}, skipped (already done today) {len(res['skipped'])}, failed {len(res['failed'])}")
    for t, why in res["failed"].items():
        print(f"  FAILED {t}: {why}")
