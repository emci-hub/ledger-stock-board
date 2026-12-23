"""The daily near-the-close iv30 pull (emci 2026-12-23): 1:35 PM Calgary = 3:35 PM New York, weekdays. $0 (Yahoo via yfinance), one pull per stock, 2 s apart.
  python iv_close.py                 # pull the 39 AI names + SPY, QQQ, IWM, retry failures, write iv30 rows + reports/iv30_health.json
  python iv_close.py --rebuild       # recompute the whole iv30 history (2025-01-01 on) from the stored DoltHub/Yahoo files with the one formula, then print coverage
  python iv_close.py NVDA AMD        # just these
Outside the New York pull window nothing is pulled. Exit 1 when any of the 42 names is missing or blank, so the wrapper leaves a Desktop note that names them."""
import json
import sys
from datetime import datetime, time as dtime, timezone
from zoneinfo import ZoneInfo

import pandas as pd

from crowd_data import chain_snapshot as CS
from crowd_data import iv30 as IV
from crowd_data import receipts as RC
from crowd_data import universe
from crowd_data.config import data_root, load_config


def names(cfg: dict) -> list[str]:
    return sorted(set(universe.shown(cfg)) | set(cfg["iv30"]["extra_names"]))


def in_window(now: datetime, P: dict) -> bool:
    et = now.astimezone(ZoneInfo("America/New_York")).time()
    h1, m1 = (int(x) for x in P["window_et"]["start"].split(":"))
    h2, m2 = (int(x) for x in P["window_et"]["end"].split(":"))
    return dtime(h1, m1) <= et <= dtime(h2, m2)


def run(cfg: dict, tickers: list[str], now: datetime, fetcher=CS.fetch_yahoo, sleep=None) -> dict:
    S = cfg["iv30"]
    root = data_root(cfg)
    day = now.astimezone(ZoneInfo("America/New_York")).date()
    pulled = {}                                                  # the same chains feed the receipts paper log: one Yahoo pull per stock, nothing extra

    def keep(t):
        spot, chain = fetcher(t)
        pulled[t] = (spot, chain)
        return spot, chain

    got = IV.pull_with_retries(tickers, keep, S, day, sleep=sleep, gap_seconds=float(S["close_pull"]["gap_seconds"]))
    for t, (state, val) in got["results"].items():
        if state == "ok":
            IV.upsert_day(root, t, day, val, "yahoo_close", now.isoformat())
    flags = {}
    for t in tickers:
        d = IV.load(root, t)
        flags[t] = {"days": int(min(len(d), int(S["rank_days"]))), "flag": IV.flag_for(min(len(d), int(S["rank_days"])), S)}
    h = IV.health(tickers, got["results"], day, got["passes"], flags)
    IV.write_health(root, h, S["close_pull"]["health_file"])
    ranks = {}
    for t in tickers:
        d = IV.load(root, t)
        g = IV.gauge_for(d, None, S) if len(d) else {}
        ranks[t] = g.get("rank") if g.get("available") else None
    try:                                                         # a receipts problem never fails the IV pull
        h["receipts"] = RC.after_pull(root, cfg, pulled, day, ranks)
    except Exception as e:                                       # noqa: BLE001
        h["receipts"] = {"error": f"{type(e).__name__}: {str(e)[:160]}"}
    return h


def main(argv: list[str]) -> int:
    cfg = load_config()
    S = cfg["iv30"]
    root = data_root(cfg)
    if "--rebuild" in argv:
        rows = [IV.rebuild(root, t, S) for t in names(cfg)]
        cov = pd.DataFrame(rows)
        print(cov.to_string(index=False))
        (root / "reports").mkdir(exist_ok=True)
        (root / "reports" / "iv30_coverage.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
        print("flags:", cov["flag"].value_counts().to_dict())
        return 0
    now = datetime.now(timezone.utc)
    if now.astimezone(ZoneInfo("America/New_York")).weekday() >= 5:
        print("weekend: no pull (markets closed)")
        return 0
    if not in_window(now, S["close_pull"]):
        print("outside the New York pull window: nothing pulled")
        return 0
    given = [a.upper() for a in argv if not a.startswith("--")]
    h = run(cfg, given or names(cfg), now)
    print(f"iv30 close pull {h['day']}: ok {h['ok']} of {h['expected']}, passes {h['passes']}")
    if "receipts" in h:
        print("options paper log:", h["receipts"] if "error" in h["receipts"] else f"{h['receipts']['added']} new contracts, {h['receipts']['graded']} trades graded, {h['receipts']['total']} in the log, {len(h['receipts']['skipped'])} skipped")
    for t, why in h["blank"].items():
        print(f"  BLANK   {t}: {why}")
    for t, why in h["missing"].items():
        print(f"  MISSING {t}: {why}")
    return 0 if h["all_ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
