"""Daily signal run (paper only). Run from the repo root after the day's data is in the store:

    python crowd-data/signal_run.py                   (today)
    python crowd-data/signal_run.py --date 2024-06-10 (a past day, e.g. to rehearse)
    python crowd-data/signal_run.py --close-only      (only close open tickets whose exit is now known)

Writes <data_root>/signals/runs/<date>.json (new tickets) and signals/updates/<date>.json (closes).
Odds come from store/labels.parquet (made by train.py). Then push with push_signals.py.
Also writes reports/calibration.md (says X% -> happened Y%). After 5 straight losing picks or calibration
drift, picks stop (auto-pause) until you review and write signals/resume.json: {"after": "YYYY-MM-DD"}.
"""
import argparse
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pandas as pd  # noqa: E402

from crowd_data.config import data_root, load_config  # noqa: E402
from crowd_data.core import calibration, engine  # noqa: E402
from crowd_data.core.closing import close_ticket  # noqa: E402
from crowd_data.core.ticket import dumps, now_iso  # noqa: E402


def close_open(cfg, root, as_of, log=print) -> list[dict]:
    ledger = engine.load_ledger(root)
    updates = []
    for t in ledger.values():
        if t["status"] != "open" or pd.Timestamp(t["signal_date"]) >= as_of:
            continue
        stock, opts, _ = engine.load_ticker(root, t["ticker"], as_of, cfg)
        u = close_ticket(t, opts, stock, as_of, cfg)
        if u:
            updates.append(u)
            log(f"closed {t['ticker']} {t['call']} {t['signal_date']}: {u['outcome']['result']}")
    return updates


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=str(date.today()))
    ap.add_argument("--close-only", action="store_true")
    a = ap.parse_args()
    cfg = load_config()
    root = data_root(cfg)
    as_of = pd.Timestamp(a.date)
    updates = close_open(cfg, root, as_of)
    if updates:
        d = root / "signals" / "updates"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{as_of.date()}.json").write_text(dumps({"as_of": str(as_of.date()), "created_at": now_iso(),
                                                       "updates": updates}), encoding="utf-8")
    if a.close_only:
        print(f"{len(updates)} tickets closed")
        return
    lp = root / "store" / "labels.parquet"
    labels = pd.read_parquet(lp) if lp.exists() else None
    if labels is None:
        print("no store/labels.parquet yet (run train.py): odds will say 'too few cases', nothing can be picked")
    doc = engine.run_day(cfg, root, as_of, labels)
    ledger = engine.load_ledger(root)
    ledger.update({u["id"]: {**ledger.get(u["id"], {}), **u} for u in updates if u["id"] in ledger})
    pairs = calibration.pairs_from_tickets(list(ledger.values()), cfg)
    rep = root / "reports"
    rep.mkdir(parents=True, exist_ok=True)
    (rep / "calibration.md").write_text(calibration.to_markdown(calibration.table(pairs, cfg),
                                                               calibration.drift(pairs, cfg)), encoding="utf-8")
    doc["updates"] = updates
    p = engine.save_run(doc, root)
    picked = sum(t["judge"]["picked"] for t in doc["tickets"])
    print(f"{len(doc['tickets'])} tickets ({picked} picked), {len(updates)} closed, "
          f"{len(doc['health']['data_problems'])} tickers with data problems -> {p}")


if __name__ == "__main__":
    main()
