"""Send a signal run (new tickets + closes) to the site's owner-only Signals page. Paper only.

    python crowd-data/push_signals.py --date 2024-06-10            (send that day's run)
    python crowd-data/push_signals.py --date 2024-06-10 --dry-run  (check it, send nothing)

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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=str(date.today()))
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    cfg = load_config()
    P = cfg["signals"]["push"]
    doc = build_payload(data_root(cfg), a.date)
    errs = [f"{t.get('id')}: {e}" for t in doc.get("tickets", []) for e in validate(t)]
    if errs:
        sys.exit("not sent, bad tickets:\n" + "\n".join(errs))
    print(f"{a.date}: {len(doc.get('tickets', []))} tickets, {len(doc.get('updates', []))} updates")
    if a.dry_run:
        print("dry run: nothing sent")
        return
    token = os.environ.get(P["token_env"], "")
    if not token:
        sys.exit(f"set {P['token_env']} first (same value as on Render); nothing sent")
    r = requests.post(P["site"].rstrip("/") + P["endpoint"], json=doc, timeout=P["timeout_seconds"],
                      headers={"Authorization": f"Bearer {token}"})
    print(f"site answered {r.status_code}: {r.text[:500]}")
    if r.status_code >= 300:
        sys.exit(1)


if __name__ == "__main__":
    main()
