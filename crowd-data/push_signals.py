"""Send a signal run (new tickets + closes) to the site's owner-only Signals page. Paper only.

    python crowd-data/push_signals.py --date 2024-06-10            (send that day's run)
    python crowd-data/push_signals.py --date 2024-06-10 --dry-run  (check it, send nothing)
    python crowd-data/push_signals.py --scoreboard                 (send reports/scoreboard.json from train.py)
    python crowd-data/push_signals.py --failed "stock prices" --reason "exit 1"  (daily_run.ps1 on a failure:
        a run with no tickets and health.run_failed, so /signals shows a red banner)

The token is read from the environment variable named in config signals.push.token_env
(CROWD_SIGNAL_SYNC_TOKEN). It is never stored in a file and never printed.
"""
import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import requests  # noqa: E402

from crowd_data.config import data_root, load_config  # noqa: E402
from crowd_data.core.engine import RUN_SCHEMA  # noqa: E402
from crowd_data.core.ticket import validate  # noqa: E402


def build_payload(root: Path, day: str) -> dict:
    run = root / "signals" / "runs" / f"{day}.json"
    upd = root / "signals" / "updates" / f"{day}.json"
    doc = json.loads(run.read_text(encoding="utf-8")) if run.exists() else {"as_of": day, "tickets": [], "updates": []}
    if upd.exists():
        extra = json.loads(upd.read_text(encoding="utf-8")).get("updates", [])
        seen = {u["id"] for u in doc.get("updates", [])}
        doc["updates"] = doc.get("updates", []) + [u for u in extra if u["id"] not in seen]
    return doc


def failure_payload(cfg: dict, day: str, step: str, reason: str) -> dict:
    """A run with no tickets that tells /signals the daily run broke. Never carries a local path."""
    S, P = cfg["signals"], cfg["signals"]["push"]
    cap = P["failure_reason_max_chars"]
    return {"schema": RUN_SCHEMA, "desk": S["desk"], "as_of": day, "model_version": S["model_version"],
            "origin": "paper", "paper_only": True, "tickets": [], "updates": [],
            "health": {"ok": False, "run_failed": {"step": step[:cap], "reason": reason[:cap],
                                                   "log": f"logs/daily_{day}.log"}}}


def send(cfg: dict, doc: dict) -> int:
    P = cfg["signals"]["push"]
    token = os.environ.get(P["token_env"], "")
    if not token:
        sys.exit(f"set {P['token_env']} first (same value as on Render); nothing sent")
    r = requests.post(P["site"].rstrip("/") + P["endpoint"], json=doc, timeout=P["timeout_seconds"],
                      headers={"Authorization": f"Bearer {token}"})
    print(f"site answered {r.status_code}: {r.text[:500]}")
    return r.status_code


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=str(date.today()), help="YYYY-MM-DD, or 'latest' = newest saved run")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--failed", metavar="STEP", help="report that the daily run failed at STEP (no tickets sent)")
    ap.add_argument("--reason", default="")
    ap.add_argument("--scoreboard", action="store_true", help="send the model scoreboard written by train.py")
    a = ap.parse_args()
    cfg = load_config()
    if a.scoreboard:
        p = data_root(cfg) / "reports" / "scoreboard.json"
        if not p.exists():
            sys.exit("no reports/scoreboard.json yet: run train.py first")
        doc = json.loads(p.read_text(encoding="utf-8"))
        print(f"scoreboard {doc.get('settings_id')}: {len(doc.get('specialists', []))} specialists")
        if a.dry_run:
            print("dry run: nothing sent")
            return
        sys.exit(0 if send(cfg, doc) < 300 else 1)
    if a.failed:
        sys.exit(0 if send(cfg, failure_payload(cfg, a.date, a.failed, a.reason)) < 300 else 1)
    if a.date == "latest":                      # the newest run signal_run.py wrote (pairs with --date latest)
        runs = sorted((data_root(cfg) / "signals" / "runs").glob("*.json"))
        if not runs:
            sys.exit("no signal runs yet: run signal_run.py first")
        a.date = runs[-1].stem
    doc = build_payload(data_root(cfg), a.date)
    errs = [f"{t.get('id')}: {e}" for t in doc.get("tickets", []) for e in validate(t)]
    if errs:
        sys.exit("not sent, bad tickets:\n" + "\n".join(errs))
    print(f"{a.date}: {len(doc.get('tickets', []))} tickets, {len(doc.get('updates', []))} updates")
    if a.dry_run:
        print("dry run: nothing sent")
        return
    if send(cfg, doc) >= 300:
        sys.exit(1)


if __name__ == "__main__":
    main()
